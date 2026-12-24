"""E4 dual-rate F/R offline synthetic acceptance (no env.step / real training)."""
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import torch
import yaml

import run_training as run_training_cli
import scripts.local.dual_rate_pair as dp
from src.trainer import dual_rate_e4 as e4
from src.trainer import train_runner as train_runner_module
from src.trainer.train_runner import TrainRunner
from src.algorithms.fast_chase_agent import FastChaseAgent
from src.algorithms.mappo_agent import MAPPOAgent
from src.environments.train_fleet_env import TrainFleetEnv
from src.trainer import reward_pilot
from src.trainer.config_schema import parse_experiment_yaml
from src.trainer.dual_rate import DualRateFleetAgent
from src.trainer.dual_rate_e4 import (
    DRAFT_ONLY, DUAL_RATE_ARMS, build_paired_summary, canonical_arrays_sha256,
    classify_draft_judgment, verify_dual_rate_bc_group,
)
from src.trainer.reward_pilot import (
    design, input_hashes, require_prior_launch, validate_config,
)
from src.trainer.specs.fast_chase_spec import (
    compute_fast_chase_input_standardization,
    expert_label_from_detail, fast_chase_bc_judge,
    fast_chase_bc_proposed_gate, split_fast_chase_time_blocks,
)
from scripts.probes.paired_reward_collector import Recorder, decision_sums

V_MIN, V_MAX = 11.111, 20.833333333333332
FIXTURE_COMMIT = 'a' * 40
TEST_T0 = time.time() - 60.0


class _ControlledTime:
    def __init__(self, clock):
        self._clock = clock

    def time(self):
        return float(self._clock())

    def __getattr__(self, key):
        return getattr(time, key)


@contextmanager
def _unified_clock(clock):
    """Use one simulated wall clock in coordinator, evaluator and supervisor."""
    proxy = _ControlledTime(clock)
    old_e4_time = e4.time
    old_dp_time = dp.time
    e4.time = proxy
    dp.time = proxy
    try:
        yield
    finally:
        e4.time = old_e4_time
        dp.time = old_dp_time


@pytest.fixture(autouse=True)
def _unify_execute_clock(monkeypatch):
    original = dp.execute

    def execute_with_unified_clock(*args, **kwargs):
        clock = kwargs.get('clock')
        if clock is None:
            return original(*args, **kwargs)
        with _unified_clock(clock):
            return original(*args, **kwargs)

    monkeypatch.setattr(dp, 'execute', execute_with_unified_clock)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture(autouse=True)
def _fixture_runtime_version(monkeypatch):
    """Isolated fixture for version checks; never a production bypass switch."""
    import src.metadata as metadata_mod
    monkeypatch.setattr(e4, '_actual_git_head', lambda _root: FIXTURE_COMMIT)
    monkeypatch.setattr(e4, '_frozen_git_paths_clean', lambda _root: True)
    monkeypatch.setattr(metadata_mod, 'git_commit', lambda _root: FIXTURE_COMMIT)
    return FIXTURE_COMMIT


def _write_fake_collector(tmp_path):
    path = tmp_path / 'fake_collector.py'
    source = Path(__file__).with_name('_fake_dual_rate_collector.py')
    path.write_text(source.read_text(encoding='utf-8'), encoding='utf-8')
    return path


def _make_slow(seed=2):
    torch.manual_seed(seed)
    np.random.seed(seed)
    return MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,
                      device='cpu', critic='per_agent', decision_interval=10,
                      physics_dt=0.1, epochs=1, batch_size=2,
                      learning_rate=2e-5)


def _fast_labels_and_split(fast_agent, *, seed=7):
    rng = np.random.RandomState(seed)
    steps = 1024
    rows = steps * 2
    obs = rng.randn(rows, 8).astype(np.float32)
    boundary_meta = {
        'schema': 'contiguous_time_blocks_v1', 'num_followers': 2,
        'block_steps': 512, 'n_blocks': 2, 'split_block': 1,
        'train_fraction': 0.8, 'total_steps': steps, 'total_rows': rows,
        'holdout_start_step': 512, 'holdout_start_row': 1024,
        'holdout_row_slice': [1024, rows],
    }
    fast_agent.bind_input_standardization(
        compute_fast_chase_input_standardization(
            obs[:1024], split_meta=boundary_meta))
    with torch.no_grad():
        logits, mu, _ = fast_agent.policy(torch.as_tensor(obs))
        b = (logits.numpy() >= 0).astype(np.int64)
        x = torch.sigmoid(mu).numpy().astype(np.float64)
    if b.min() == b.max():
        raise RuntimeError('synthetic fast label fixture needs both switch classes')
    # Keep one top-endpoint label in train only; holdout has zero endpoints.
    train_mask = np.zeros(rows, dtype=bool)
    train_mask[:512 * 2] = True
    active_train = np.where(train_mask & (b == 1))[0]
    if active_train.size == 0:
        raise RuntimeError('synthetic fixture has no active train labels')
    x[active_train[0]] = 1.0
    # Holdout labels must contain no x=1 top endpoint.
    x[512 * 2:] = np.clip(x[512 * 2:], 0.0, 0.99)
    step_ids = np.repeat(np.arange(steps, dtype=np.int64), 2)
    ti = np.tile(np.array([1, 2], dtype=np.int64), steps)
    split = split_fast_chase_time_blocks(
        obs, b, x, num_followers=2, raw_step_ids=step_ids)
    total_top = int(np.sum((x >= 1.0 - 1e-9) & (b > 0)))
    holdout_top = int(split['holdout']['counts']['top_endpoint'])
    assert holdout_top == 0 and total_top >= 1
    split_meta = {
        'schema': split['schema'], 'num_followers': 2,
        'block_steps': split['block_steps'], 'train_fraction': 0.8,
        'n_blocks': int(split['n_blocks']), 'split_block': int(split['split_block']),
        'total_steps': steps, 'total_rows': rows,
        'holdout_start_step': int(len(split['train']['step_indices'])),
        'holdout_start_row': int(len(split['train']['row_indices'])),
        'train_step_slice': [0, 512], 'holdout_step_slice': [512, steps],
        'train_row_slice': [0, 1024], 'holdout_row_slice': [1024, rows],
        'train_counts': dict(split['train']['counts']),
        'holdout_counts': dict(split['holdout']['counts']),
        'endpoint_coverage': {
            'train_top_endpoint': int(split['train']['counts']['top_endpoint']),
            'holdout_top_endpoint': holdout_top,
            'total_top_endpoint': total_top,
            'holdout_endpoint_samples': holdout_top,
            'endpoint_generalization': 'untested',
        },
    }
    payload = {
        'step_id': step_ids, 'ti': ti, 'obs': obs, 'b': b, 'x': x,
        'v_req_mps': V_MIN + (V_MAX - V_MIN) * x,
        'gap_err_m': rng.uniform(0, 40, rows).astype(np.float64),
        'raw_v_req_mps': V_MIN + (V_MAX - V_MIN) * x + 0.01,
        'clipped_high': (x >= 1.0 - 1e-9),
        'clipped_low': np.zeros(rows, dtype=bool),
        'target_valid': np.ones(rows, dtype=bool),
    }
    labels_sha = canonical_arrays_sha256(payload)
    split_meta['fast_labels_sha256'] = labels_sha
    return payload, split_meta, labels_sha


def _write_slow_artifacts(arm_dir, *, obs_offset=0.0, n_samples=96):
    rng = np.random.RandomState(11)
    obs = rng.randn(n_samples, 12).astype(np.float32) + np.float32(obs_offset)
    acts = np.zeros((n_samples, 2), dtype=np.float32)
    weights = np.ones(n_samples, dtype=np.float32)
    arrays = {'obs': obs, 'acts': acts, 'weights': weights}
    np.savez_compressed(Path(arm_dir) / 'bc_slow_data.npz', **arrays)
    slow_hash = canonical_arrays_sha256(arrays)
    weights_hash = canonical_arrays_sha256({'weights': weights})
    (Path(arm_dir) / 'bc_weight_stats.json').write_text(json.dumps({
        'mode': 'none', 'stats': {'mode': 'none'},
        'weights_sha256': weights_hash, 'n_samples': n_samples,
        'obs_dim': 12, 'act_dim': 2}), encoding='utf-8')
    return slow_hash, weights_hash, n_samples


def _write_synthetic_arm(root, arm, *, slow_offset=0.0, r_weight_offset=0.0,
                         fast_agent=None, fast_payload=None, split_meta=None,
                         labels_sha=None):
    root = Path(root)
    arm_dir = root / arm
    arm_dir.mkdir(parents=True, exist_ok=True)
    slow_hash, weights_hash, n_samples = _write_slow_artifacts(
        arm_dir, obs_offset=slow_offset)
    fast_agent = fast_agent or FastChaseAgent(
        num_followers=2, obs_dim=8, v_min=V_MIN, v_max=V_MAX,
        device='cpu', epochs=1, batch_size=2, rng_seed=1000005)
    if arm == 'R':
        slow = _make_slow(2)
        if r_weight_offset:
            with torch.no_grad():
                first = next(iter(slow.policy.parameters()))
                first.add_(float(r_weight_offset))
        bundle = DualRateFleetAgent(slow, None, 'rule')
    else:
        if fast_payload is None or split_meta is None or labels_sha is None:
            fast_payload, split_meta, labels_sha = _fast_labels_and_split(
                fast_agent)
        slow = _make_slow(2)
        bundle = DualRateFleetAgent(slow, fast_agent, 'learned')
    ckpt = arm_dir / 'bc_warmstart.pt'
    bundle.save(str(ckpt), metadata={'kind': 'bc_warmstart'})
    judge = {
        'kind': 'bc_warmstart', 'created_at': 'synthetic',
        'obs_dim': 12, 'act_dim': 2, 'num_agents': 3,
        'episodes': 1, 'max_steps': 31500, 'bc_epochs': 1, 'bc_lr': 5e-3,
        'n_samples': n_samples, 'bc_loss': 0.1, 'bc_fit_mse': 0.01,
        'bc_label_var': 0.1, 'policy_abs_mean': 0.0, 'policy_std_mean': 0.1,
        'policy_mean_abs_threshold': 0.02,
        'label': '[0,0] synthetic',
        'follower_traction_handoff': True,
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': ('learned' if arm == 'F' else 'rule'),
        'bc_slow_data_sha256': slow_hash,
        'bc_slow_n_samples': n_samples,
        'bc_slow_obs_dim': 12, 'bc_slow_act_dim': 2,
        'bc_weight_stats': {'mode': 'none'},
        'bc_weights_sha256': weights_hash,
        'bc_fit_rng': {
            'pre_fit_rng_state': {'torch_global': 'synthetic'},
            'post_fit_rng_state': {'torch_global': 'synthetic'},
            'rng_isolated': True},
        'draft_criteria_only': True,
        'pass': True,
    }
    if arm == 'F':
        np.savez_compressed(arm_dir / 'bc_fast_labels.npz', **fast_payload)
        split_meta = dict(split_meta)
        split_meta['fast_labels_sha256'] = labels_sha
        if not getattr(fast_agent.policy, '_input_norm_ready', False):
            fast_payload_obs = np.asarray(fast_payload['obs'], dtype=np.float32)
            fast_agent.bind_input_standardization(
                compute_fast_chase_input_standardization(
                    fast_payload_obs[:int(split_meta['train_row_slice'][1])],
                    split_meta=split_meta))
        fast_std = fast_agent.require_input_standardization()
        (arm_dir / 'bc_fast_split.json').write_text(
            json.dumps(split_meta), encoding='utf-8')
        with np.load(arm_dir / 'bc_fast_labels.npz') as z:
            obs = np.asarray(z['obs'])
            b = np.asarray(z['b'])
            x = np.asarray(z['x'])
        train_j = fast_chase_bc_judge(
            fast_agent, obs[:1024], b[:1024], x[:1024])
        hold_j = fast_chase_bc_judge(
            fast_agent, obs[1024:], b[1024:], x[1024:])
        fit_meta = {
            'loss': 0.1, 'switch_bce': 0.2, 'active_x_mse': 0.01,
            'active_count': int(train_j['active_count']),
            'top_endpoint_count': int(train_j['top_endpoint_count']),
            'epochs': 1, 'loss_finite': True, 'gradients_finite': True,
            'pre_fit_rng_state': {'torch_global': 'synthetic-fast'},
            'post_fit_rng_state': {'torch_global': 'synthetic-fast'},
            'rng_isolated': True,
        }
        gate = fast_chase_bc_proposed_gate(
            fit_meta, train_j, hold_j,
            {'train': split_meta['train_counts'],
             'holdout': split_meta['holdout_counts']},
            total_top_endpoint=split_meta['endpoint_coverage'][
                'total_top_endpoint'])
        assert gate['pass'] is True, gate
        fast_doc = {
            'kind': 'fast_chase_bc_draft_judgment', 'draft_only': True,
            'approved': False, 'fit': fit_meta, 'train': train_j,
            'holdout': hold_j, 'split': split_meta, 'proposed_gate': gate,
            'fast_chase_input_standardization': fast_std,
            'rng': {'fast_fit_pre': fit_meta['pre_fit_rng_state'],
                    'fast_fit_post': fit_meta['post_fit_rng_state'],
                    'rng_isolated': True,
                    'bc_pre': judge['bc_fit_rng']['pre_fit_rng_state'],
                    'bc_post': judge['bc_fit_rng']['post_fit_rng_state'],
                    'bc_rng_isolated': True},
            'endpoint_generalization': gate['endpoint_generalization'],
            'criterion': 'DRAFT ONLY - synthetic fixture',
        }
        (arm_dir / 'bc_fast_judge.json').write_text(
            json.dumps(fast_doc), encoding='utf-8')
        (arm_dir / 'bc_fit_rng.json').write_text(json.dumps({
            'bc_fit_rng': judge['bc_fit_rng'],
            'fast_chase_bc_fit_rng': {
                'pre_fit_rng_state': fit_meta['pre_fit_rng_state'],
                'post_fit_rng_state': fit_meta['post_fit_rng_state'],
                'rng_isolated': True}}), encoding='utf-8')
        judge.update({
            'fast_chase_bc_fit': fit_meta,
            'fast_chase_bc_judge': train_j,
            'fast_chase_bc_judge_holdout': hold_j,
            'fast_chase_bc_split': split_meta,
            'fast_chase_bc_gate': gate,
            'fast_chase_bc_rng': {
                'pre_fit_rng_state': fit_meta['pre_fit_rng_state'],
                'post_fit_rng_state': fit_meta['post_fit_rng_state'],
                'rng_isolated': True},
            'fast_chase_bc_endpoint_generalization': gate[
                'endpoint_generalization'],
            'fast_chase_input_standardization': fast_std,
            'fast_chase_bc_samples': 2048,
        })
        (arm_dir / 'bc_collect.done.json').write_text(json.dumps({
            'n_samples': n_samples, 'obs_dim': 12, 'act_dim': 2,
            'slow_data_sha256': slow_hash, 'weights_sha256': weights_hash,
            'episodes': 1, 'max_steps': 31500,
            'fast_chase_collected': True,
            'fast_chase_labels_sha256': labels_sha,
            'follower_chase_fast_policy': True,
            'follower_chase_fast_supply': 'learned',
            'fast_chase_input_standardization': fast_std}), encoding='utf-8')
    else:
        (arm_dir / 'bc_collect.done.json').write_text(json.dumps({
            'n_samples': n_samples, 'obs_dim': 12, 'act_dim': 2,
            'slow_data_sha256': slow_hash, 'weights_sha256': weights_hash,
            'episodes': 1, 'max_steps': 31500,
            'fast_chase_collected': False,
            'fast_chase_labels_sha256': None,
            'follower_chase_fast_policy': True,
            'follower_chase_fast_supply': 'rule'}), encoding='utf-8')
    names = ['bc_slow_data.npz', 'bc_weight_stats.json', 'bc_collect.done.json']
    if arm == 'F':
        names += ['bc_fast_labels.npz', 'bc_fast_split.json',
                  'bc_fast_judge.json', 'bc_fit_rng.json']
    judge['bc_artifacts'] = {name: _sha(arm_dir / name) for name in names}
    judge['bc_artifacts_verified'] = True
    judge['checkpoint_path'] = str(ckpt)
    judge['checkpoint_bytes'] = ckpt.stat().st_size
    (arm_dir / 'bc_warmstart_judge.json').write_text(
        json.dumps(judge), encoding='utf-8')
    return arm_dir


def _write_collect_artifacts(root, arm):
    root = Path(root)
    arm_dir = root / arm
    arm_dir.mkdir(parents=True, exist_ok=True)
    slow_hash, weights_hash, n_samples = _write_slow_artifacts(arm_dir)
    fast_sha = None
    fast_std = None
    if arm == 'F':
        fast_agent = FastChaseAgent(
            num_followers=2, obs_dim=8, v_min=V_MIN, v_max=V_MAX,
            device='cpu', epochs=1, batch_size=2, rng_seed=1000005)
        payload, split_meta, labels_sha = _fast_labels_and_split(fast_agent)
        fast_std = fast_agent.require_input_standardization()
        np.savez_compressed(arm_dir / 'bc_fast_labels.npz', **payload)
        (arm_dir / 'bc_fast_split.json').write_text(
            json.dumps(split_meta), encoding='utf-8')
        fast_sha = labels_sha
    collect_doc = {
        'n_samples': n_samples, 'obs_dim': 12, 'act_dim': 2,
        'slow_data_sha256': slow_hash, 'weights_sha256': weights_hash,
        'episodes': 1, 'max_steps': 31500,
        'fast_chase_collected': arm == 'F',
        'fast_chase_labels_sha256': fast_sha,
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': 'learned' if arm == 'F' else 'rule'}
    if fast_std is not None:
        collect_doc['fast_chase_input_standardization'] = fast_std
    (arm_dir / 'bc_collect.done.json').write_text(
        json.dumps(collect_doc), encoding='utf-8')


def _write_update_outputs(root, arm):
    root = Path(root)
    arm_dir = root / arm
    results = arm_dir / 'results'
    results.mkdir(parents=True, exist_ok=True)
    history = results / 'train_history_dec_ad2_cp_seed2.csv'
    lines = ['episode,reward\n'] + [f'{i},0.0\n' for i in range(1, 21)]
    history.write_text(''.join(lines), encoding='utf-8')
    payload = torch.load(arm_dir / 'bc_warmstart.pt', map_location='cpu',
                         weights_only=False)
    for ep in (5, 10, 15, 20):
        clone = dict(payload)
        meta = dict(payload.get('metadata') or {})
        meta['done_ep'] = ep
        clone['metadata'] = meta
        torch.save(clone, arm_dir / f'mappo_fleet_ep{ep}_seed2.pt')


def _worker_factory(calls, *, interrupt=None):
    state = {'interrupted': False}

    def worker(root, arm, stage, log_path):
        calls.append((arm, stage))
        if interrupt and not state['interrupted'] and interrupt(arm, stage):
            state['interrupted'] = True
            raise dp.PairInterrupted(f'simulated interruption at {arm}/{stage}')
        if stage == 'collect':
            _write_collect_artifacts(root, arm)
        elif stage == 'fit':
            _write_synthetic_arm(root, arm)
        elif stage == 'update':
            _write_update_outputs(root, arm)
        else:
            raise AssertionError(stage)
    return worker


def _write_approval(root, *, approved=True, gate=True, stop_after='full',
                    criteria=True, tag=None, arms=None, commit=None,
                    wall_cap_hours=12.0, extra=None):
    root = Path(root)
    doc = {
        'owner_approved': bool(approved),
        'criteria_approved': bool(approved),
        'scope': 'synthetic acceptance fixture',
        'tag': root.name if tag is None else tag,
        'arms': list(DUAL_RATE_ARMS) if arms is None else list(arms),
        'approved_commit': FIXTURE_COMMIT if commit is None else commit,
        'stop_after': stop_after,
        'wall_cap_hours': float(wall_cap_hours),
    }
    if extra:
        doc.update(extra)
    (root / 'owner_approval.json').write_text(json.dumps(doc), encoding='utf-8')
    if criteria:
        (root / 'criteria.json').write_text(json.dumps({
            'approved': bool(gate),
            'status': 'APPROVED' if gate else 'DRAFT_PENDING',
            'tag': doc['tag'],
            'arms': list(DUAL_RATE_ARMS),
            'note': 'synthetic fixture only; judgment remains draft-only',
            'absolute_gate': {
                'approved': True, 'gap_target_max_m': 130.0,
                'peak_not_worse_tol': 0.02, 'viol_cap': 1000.0,
                'pass_fraction': 0.75}}), encoding='utf-8')


@pytest.fixture
def fake_collector(tmp_path, monkeypatch):
    path = _write_fake_collector(tmp_path)
    monkeypatch.setattr(reward_pilot, 'COLLECTOR', path)
    monkeypatch.delenv('DUAL_RATE_FAKE_CONTROL', raising=False)
    return path


def _prepare(tmp_path, tag='dual_rate_e_pair_s2_20261220_120000', *,
             approve='full', write_approval=True, approval_kwargs=None):
    root = tmp_path / tag
    dp.prepare(root, synthetic=True)
    if write_approval:
        kwargs = dict(approval_kwargs or {})
        kwargs.setdefault('stop_after', approve)
        _write_approval(root, **kwargs)
    return root


def _make_real_like_root(tmp_path, tag='dual_rate_e_pair_s2_20261220_120050', *,
                         approve='full', approval_kwargs=None):
    """Prepared non-synthetic deployment fixture for direct-entry checks."""
    root = _prepare(tmp_path, tag, approve=approve,
                    approval_kwargs=approval_kwargs)
    (root / 'synthetic_acceptance.json').unlink()
    prepared = json.loads((root / 'prepared.json').read_text(encoding='utf-8'))
    prepared['synthetic_acceptance'] = False
    prepared['preflight_skipped'] = False
    prepared['scope'] = 'preflight only; isolated direct-entry fixture'
    (root / 'prepared.json').write_text(json.dumps(prepared), encoding='utf-8')
    return root


def _write_launch_fixture(root, *, stop_after=None, wall_cap_hours=None,
                          created_epoch=None, created_at=None, tag=None,
                          write_started=True, write_launched=True,
                          anchor_text=None, anchor_extra=None):
    root = Path(root)
    approval = json.loads((root / 'owner_approval.json').read_text(encoding='utf-8'))
    if stop_after is None:
        stop_after = approval['stop_after']
    if wall_cap_hours is None:
        wall_cap_hours = float(approval['wall_cap_hours'])
    t = time.time() - 30.0 if created_epoch is None else float(created_epoch)
    if created_at is None:
        created_at = dp._now_iso(t)
    doc = {
        'tag': root.name if tag is None else tag,
        'created_at': created_at,
        'created_epoch': t,
        'wall_cap_hours': float(wall_cap_hours),
        'wall_cap_s': float(wall_cap_hours) * 3600.0,
        'immutable': True,
        'arms': list(DUAL_RATE_ARMS),
        'approved_commit': approval['approved_commit'],
        'approved_stop_after': stop_after,
        'deployment_root': e4.collect_runtime_version()['deployment_root'],
    }
    if anchor_extra:
        doc.update(anchor_extra)
    (root / 'launch_anchor.json').write_text(
        anchor_text if anchor_text is not None else json.dumps(doc),
        encoding='utf-8')
    if write_started:
        (root / 'started').write_text('fixture\n', encoding='utf-8')
    if write_launched:
        (root / 'launched').write_text(dp._now_iso(t) + '\n', encoding='utf-8')
    return doc


@contextmanager
def _coordinator_lock(root):
    handle = dp._acquire_lock(Path(root))
    try:
        yield handle
    finally:
        handle.close()


@contextmanager
def _active_dispatch(root, *, kind='worker', arm='F', stage='fit',
                     eval_point=None, ep=None, checkpoint=None, clock=None):
    """Fixture: simulator coordinator lock + persisted dispatch + env token."""
    root = Path(root)
    lock_handle = dp._acquire_lock(root)
    record = None
    old_token = os.environ.get(e4.DISPATCH_ENV)
    try:
        record = e4.begin_dual_dispatch(
            root, kind=kind, arm=arm, stage=stage, eval_point=eval_point,
            ep=ep, checkpoint=checkpoint,
            clock=lambda: TEST_T0 if clock is None else clock())
        os.environ[e4.DISPATCH_ENV] = record['token']
        yield record
    finally:
        if record is not None:
            e4.end_dual_dispatch(root, record['token'])
        if old_token is None:
            os.environ.pop(e4.DISPATCH_ENV, None)
        else:
            os.environ[e4.DISPATCH_ENV] = old_token
        lock_handle.close()


@contextmanager
def _collector_dispatch(root, *, arm, point, ep, checkpoint, clock=None):
    stage = 'bc_eval' if point == 'bc' else 'full'
    with _active_dispatch(
            root, kind='eval', arm=arm, stage=stage, eval_point=point,
            ep=ep, checkpoint=checkpoint, clock=clock) as record:
        derived = e4._collector_dispatch_token(record, arm, point, checkpoint)
        old_token = os.environ.get(e4.DISPATCH_ENV)
        os.environ[e4.DISPATCH_ENV] = derived
        try:
            yield record
        finally:
            if old_token is None:
                os.environ.pop(e4.DISPATCH_ENV, None)
            else:
                os.environ[e4.DISPATCH_ENV] = old_token


# ---------------------------------------------------------------------------
def test_e4_prepare_design_isolation_wrong_arm_and_hashes(tmp_path):
    root = _prepare(tmp_path)
    f_raw = yaml.safe_load((root / 'F' / 'experiment.yaml').read_text())
    r_raw = yaml.safe_load((root / 'R' / 'experiment.yaml').read_text())
    assert f_raw['env_cfg']['follower_chase_fast_policy'] is True
    assert f_raw['env_cfg']['follower_chase_fast_supply'] == 'learned'
    assert r_raw['env_cfg']['follower_chase_fast_supply'] == 'rule'
    assert f_raw['env_cfg']['follower_traction_handoff'] is True
    assert r_raw['env_cfg']['follower_traction_handoff'] is True
    assert f_raw['env_cfg']['formation_relative_speed_obs'] is False
    assert f_raw['n_env'] == 4 and f_raw['n_env_parallel'] is True
    assert r_raw['n_env'] == 4 and r_raw['n_env_parallel'] is True
    assert f_raw['dirs']['checkpoint_dir'].endswith('/F')
    assert r_raw['dirs']['checkpoint_dir'].endswith('/R')
    f_cmp, r_cmp = dict(f_raw), dict(r_raw)
    f_cmp.pop('name'); r_cmp.pop('name')
    f_cmp.pop('dirs'); r_cmp.pop('dirs')
    f_cmp['env_cfg'].pop('follower_chase_fast_supply')
    r_cmp['env_cfg'].pop('follower_chase_fast_supply')
    assert f_cmp == r_cmp
    hashes = input_hashes(root)
    for name in ('scripts/local/dual_rate_pair.py',
                 'scripts/local/dual_rate_pair.ps1',
                 'scripts/local/dual_rate_pair.vbs',
                 'scripts/local/hidden_task.vbs'):
        assert name in hashes
    assert (root / 'gate.ok').is_file()
    assert (root / 'prepared.json').is_file()
    assert (root / 'synthetic_acceptance.json').is_file()
    # Wrong arm: F dir carrying R supply/name is rejected before any run.
    path = root / 'F' / 'experiment.yaml'
    original = path.read_text(encoding='utf-8')
    mutated = yaml.safe_load(original)
    mutated['env_cfg']['follower_chase_fast_supply'] = 'rule'
    path.write_text(yaml.safe_dump(mutated, sort_keys=False), encoding='utf-8')
    with pytest.raises(ValueError):
        validate_config(parse_experiment_yaml(path))
    path.write_text(original, encoding='utf-8')
    with pytest.raises(ValueError):
        design(tmp_path / 'handoff_traction_s2_20261218_120000', 'F',
               parallel=True)
    # Wrapper guards stay explicit: no trigger, IgnoreNew, on-demand only.
    ps1 = (Path(__file__).resolve().parents[1]
           / 'scripts/local/dual_rate_pair.ps1').read_text(encoding='ascii')
    for needle in ('-AllowStartIfOnBatteries', '-DontStopIfGoingOnBatteries',
                   '-StartWhenAvailable', '-RestartCount 3',
                   '-MultipleInstances IgnoreNew', 'dual_rate_pair.vbs',
                   'Owner window approval required', '12h local time cap',
                   'NO trigger'):
        assert needle in ps1
    vbs = (Path(__file__).resolve().parents[1]
           / 'scripts/local/dual_rate_pair.vbs').read_text(encoding='ascii')
    assert 'dual_rate_e_pair_s2_' in vbs
    assert 'dual_rate_pair.py ' in vbs and '--stop-after' in vbs


def test_e4_verification_rejects_weight_data_payload_and_label_tamper(tmp_path):
    root = tmp_path / 'dual_rate_e_pair_s2_20261220_120001'
    fast_a = FastChaseAgent(num_followers=2, obs_dim=8, v_min=V_MIN,
                            v_max=V_MAX, device='cpu', epochs=1,
                            batch_size=2, rng_seed=1000005)
    payload, split_meta, labels_sha = _fast_labels_and_split(fast_a)
    _write_synthetic_arm(root, 'F', fast_agent=fast_a,
                         fast_payload=payload, split_meta=split_meta,
                         labels_sha=labels_sha)
    _write_synthetic_arm(root, 'R')
    info = verify_dual_rate_bc_group(root)
    assert info['slow_weights_bitwise_equal'] is True
    assert info['endpoint_generalization'] == 'untested'
    assert info['holdout_endpoint_samples'] == 0
    assert info['rng_isolated'] == {'F': True, 'R': True}

    # Weight mismatch.
    bad_w = tmp_path / 'dual_rate_e_pair_s2_20261220_120002'
    _write_synthetic_arm(bad_w, 'F', fast_agent=fast_a,
                         fast_payload=payload, split_meta=split_meta,
                         labels_sha=labels_sha)
    _write_synthetic_arm(bad_w, 'R', r_weight_offset=0.5)
    with pytest.raises(RuntimeError, match='weight mismatch'):
        verify_dual_rate_bc_group(bad_w)

    # Slow-data mismatch (single-arm hashes updated so only cross-arm fails).
    bad_d = tmp_path / 'dual_rate_e_pair_s2_20261220_120003'
    _write_synthetic_arm(bad_d, 'F', fast_agent=fast_a,
                         fast_payload=payload, split_meta=split_meta,
                         labels_sha=labels_sha)
    _write_synthetic_arm(bad_d, 'R', slow_offset=1.0)
    with pytest.raises(RuntimeError, match='slow BC data mismatch'):
        verify_dual_rate_bc_group(bad_d)

    # R carrying fast payload is rejected; F missing fast payload rejected.
    bad_r = tmp_path / 'dual_rate_e_pair_s2_20261220_120004'
    _write_synthetic_arm(bad_r, 'F', fast_agent=fast_a,
                         fast_payload=payload, split_meta=split_meta,
                         labels_sha=labels_sha)
    _write_synthetic_arm(bad_r, 'R')
    rpt = bad_r / 'R' / 'bc_warmstart.pt'
    rdata = torch.load(rpt, map_location='cpu', weights_only=False)
    fdata = torch.load(bad_r / 'F' / 'bc_warmstart.pt', map_location='cpu',
                       weights_only=False)
    rdata['fast_chase'] = fdata['fast_chase']
    torch.save(rdata, rpt)
    with pytest.raises(RuntimeError, match='must not carry fast weights'):
        verify_dual_rate_bc_group(bad_r)

    # Wrong arm signature (R checkpoint signed as learned) rejected.
    bad_sig = tmp_path / 'dual_rate_e_pair_s2_20261220_120007'
    _write_synthetic_arm(bad_sig, 'F', fast_agent=fast_a,
                         fast_payload=payload, split_meta=split_meta,
                         labels_sha=labels_sha)
    _write_synthetic_arm(bad_sig, 'R')
    rpt = bad_sig / 'R' / 'bc_warmstart.pt'
    rdata = torch.load(rpt, map_location='cpu', weights_only=False)
    rdata['dual_rate_signature'] = dict(rdata['dual_rate_signature'],
                                         supply='learned')
    torch.save(rdata, rpt)
    with pytest.raises(RuntimeError, match='arm/supply mismatch'):
        verify_dual_rate_bc_group(bad_sig)

    # Missing follower column in fast label artifact.
    bad_col = tmp_path / 'dual_rate_e_pair_s2_20261220_120005'
    _write_synthetic_arm(bad_col, 'F', fast_agent=fast_a,
                         fast_payload=payload, split_meta=split_meta,
                         labels_sha=labels_sha)
    _write_synthetic_arm(bad_col, 'R')
    lab_path = bad_col / 'F' / 'bc_fast_labels.npz'
    with np.load(lab_path, allow_pickle=False) as z:
        labs = {k: np.array(z[k]) for k in z.files}
    labs['ti'][1] = 1  # missing follower column 2 on raw step 0
    np.savez_compressed(lab_path, **labs)
    judge_path = bad_col / 'F' / 'bc_warmstart_judge.json'
    judge = json.loads(judge_path.read_text())
    judge['bc_artifacts']['bc_fast_labels.npz'] = _sha(lab_path)
    judge_path.write_text(json.dumps(judge), encoding='utf-8')
    with pytest.raises(RuntimeError, match='missing follower column|follower'):
        verify_dual_rate_bc_group(bad_col)

    # Cross-segment duplicate step signature.
    bad_dup = tmp_path / 'dual_rate_e_pair_s2_20261220_120006'
    _write_synthetic_arm(bad_dup, 'F', fast_agent=fast_a,
                         fast_payload=payload, split_meta=split_meta,
                         labels_sha=labels_sha)
    _write_synthetic_arm(bad_dup, 'R')
    lab_path = bad_dup / 'F' / 'bc_fast_labels.npz'
    with np.load(lab_path, allow_pickle=False) as z:
        labs = {k: np.array(z[k]) for k in z.files}
    labs['obs'][1024:1026] = labs['obs'][0:2]
    labs['b'][1024:1026] = labs['b'][0:2]
    labs['x'][1024:1026] = labs['x'][0:2]
    np.savez_compressed(lab_path, **labs)
    judge_path = bad_dup / 'F' / 'bc_warmstart_judge.json'
    judge = json.loads(judge_path.read_text())
    judge['bc_artifacts']['bc_fast_labels.npz'] = _sha(lab_path)
    judge_path.write_text(json.dumps(judge), encoding='utf-8')
    with pytest.raises(RuntimeError, match='cross-segment duplicate'):
        verify_dual_rate_bc_group(bad_dup)

    # Missing artifact entirely fails closed.
    (bad_dup / 'F' / 'bc_weight_stats.json').unlink()
    with pytest.raises(RuntimeError, match='artifact missing'):
        verify_dual_rate_bc_group(bad_dup)


def test_e4_rejects_old_and_tampered_input_standardization(tmp_path):
    fast_a = FastChaseAgent(num_followers=2, obs_dim=8, v_min=V_MIN,
                            v_max=V_MAX, device='cpu', epochs=1,
                            batch_size=2, rng_seed=1000005)
    payload, split_meta, labels_sha = _fast_labels_and_split(fast_a)
    tag_i = [0]

    def _root():
        tag_i[0] += 1
        root = tmp_path / f'dual_rate_e_pair_s2_20261220_1300{tag_i[0]:02d}'
        _write_synthetic_arm(root, 'F', fast_agent=fast_a,
                             fast_payload=payload, split_meta=split_meta,
                             labels_sha=labels_sha)
        _write_synthetic_arm(root, 'R')
        return root

    good = _root()
    verify_dual_rate_bc_group(good)

    # Old F checkpoint lacking standardization metadata/buffers is rejected.
    old = _root()
    ckpt = old / 'F' / 'bc_warmstart.pt'
    data = torch.load(ckpt, map_location='cpu', weights_only=False)
    data['fast_chase']['model_signature'].pop('input_standardization')
    data['fast_chase']['fast_policy_state_dict'].pop('input_mean')
    data['fast_chase']['fast_policy_state_dict'].pop('input_scale')
    data['dual_rate_signature'].pop('fast_input_std_schema')
    data['dual_rate_signature'].pop('fast_input_std_digest')
    torch.save(data, ckpt)
    with pytest.raises(RuntimeError, match='input standardization'):
        verify_dual_rate_bc_group(old)

    # Missing metadata in warmstart judge, fast judge or collect record rejects.
    miss = _root()
    judge_path = miss / 'F' / 'bc_warmstart_judge.json'
    judge = json.loads(judge_path.read_text(encoding='utf-8'))
    judge.pop('fast_chase_input_standardization')
    judge_path.write_text(json.dumps(judge), encoding='utf-8')
    with pytest.raises(RuntimeError, match='judge: input standardization metadata missing'):
        verify_dual_rate_bc_group(miss)

    miss = _root()
    fast_doc_path = miss / 'F' / 'bc_fast_judge.json'
    fast_doc = json.loads(fast_doc_path.read_text(encoding='utf-8'))
    fast_doc.pop('fast_chase_input_standardization')
    fast_doc_path.write_text(json.dumps(fast_doc), encoding='utf-8')
    judge_path = miss / 'F' / 'bc_warmstart_judge.json'
    judge = json.loads(judge_path.read_text(encoding='utf-8'))
    judge['bc_artifacts']['bc_fast_judge.json'] = _sha(fast_doc_path)
    judge_path.write_text(json.dumps(judge), encoding='utf-8')
    with pytest.raises(
            RuntimeError, match='fast judge: input standardization metadata missing'):
        verify_dual_rate_bc_group(miss)

    miss = _root()
    collect_path = miss / 'F' / 'bc_collect.done.json'
    collect_doc = json.loads(collect_path.read_text(encoding='utf-8'))
    collect_doc.pop('fast_chase_input_standardization')
    collect_path.write_text(json.dumps(collect_doc), encoding='utf-8')
    judge_path = miss / 'F' / 'bc_warmstart_judge.json'
    judge = json.loads(judge_path.read_text(encoding='utf-8'))
    judge['bc_artifacts']['bc_collect.done.json'] = _sha(collect_path)
    judge_path.write_text(json.dumps(judge), encoding='utf-8')
    with pytest.raises(RuntimeError, match='collect: input standardization metadata missing'):
        verify_dual_rate_bc_group(miss)

    # Internally consistent tamper (full valid alternate metadata + buffers +
    # signature + records) is still caught by independent recomputation from
    # raw training split.
    tam = _root()
    ckpt = tam / 'F' / 'bc_warmstart.pt'
    data = torch.load(ckpt, map_location='cpu', weights_only=False)
    alt_obs = (np.asarray(payload['obs'], dtype=np.float32)[:1024]
               * np.float32(1.25) + np.float32(2.0))
    meta = compute_fast_chase_input_standardization(
        alt_obs, split_meta=split_meta)
    data['fast_chase']['model_signature']['input_standardization'] = meta
    data['fast_chase']['fast_policy_state_dict']['input_mean'] = torch.tensor(
        meta['mean'], dtype=torch.float64)
    data['fast_chase']['fast_policy_state_dict']['input_scale'] = torch.tensor(
        meta['scale'], dtype=torch.float64)
    data['dual_rate_signature']['fast_input_std_schema'] = meta['schema']
    data['dual_rate_signature']['fast_input_std_digest'] = meta['digest']
    torch.save(data, ckpt)
    judge_path = tam / 'F' / 'bc_warmstart_judge.json'
    judge = json.loads(judge_path.read_text(encoding='utf-8'))
    judge['fast_chase_input_standardization'] = meta
    fast_doc_path = tam / 'F' / 'bc_fast_judge.json'
    fast_doc = json.loads(fast_doc_path.read_text(encoding='utf-8'))
    fast_doc['fast_chase_input_standardization'] = meta
    fast_doc_path.write_text(json.dumps(fast_doc), encoding='utf-8')
    judge['bc_artifacts']['bc_fast_judge.json'] = _sha(fast_doc_path)
    collect_path = tam / 'F' / 'bc_collect.done.json'
    collect_doc = json.loads(collect_path.read_text(encoding='utf-8'))
    collect_doc['fast_chase_input_standardization'] = meta
    collect_path.write_text(json.dumps(collect_doc), encoding='utf-8')
    judge['bc_artifacts']['bc_collect.done.json'] = _sha(collect_path)
    judge_path.write_text(json.dumps(judge), encoding='utf-8')
    with pytest.raises(RuntimeError, match='digest mismatch|vs raw training split'):
        verify_dual_rate_bc_group(tam)

    # Buffer tamper alone is rejected against checkpoint metadata.
    buf = _root()
    ckpt = buf / 'F' / 'bc_warmstart.pt'
    data = torch.load(ckpt, map_location='cpu', weights_only=False)
    data['fast_chase']['fast_policy_state_dict']['input_mean'][0] = torch.tensor(
        float(data['fast_chase']['fast_policy_state_dict']['input_mean'][0]) + 0.1,
        dtype=torch.float64)
    torch.save(data, ckpt)
    with pytest.raises(RuntimeError, match='input standardization invalid'):
        verify_dual_rate_bc_group(buf)

    # Mutating raw training observations while updating declared artifact
    # hashes is caught because expected stats are recomputed from raw labels.
    raw = _root()
    labels_path = raw / 'F' / 'bc_fast_labels.npz'
    with np.load(labels_path, allow_pickle=False) as z:
        labs = {k: np.array(z[k]) for k in z.files}
    labs['obs'][0, 0] = np.float32(labs['obs'][0, 0] + 10.0)
    np.savez_compressed(labels_path, **labs)
    required = ('step_id', 'ti', 'obs', 'b', 'x', 'v_req_mps',
                'gap_err_m', 'raw_v_req_mps', 'clipped_high',
                'clipped_low', 'target_valid')
    new_labels_sha = canonical_arrays_sha256({k: labs[k] for k in required})
    split_path = raw / 'F' / 'bc_fast_split.json'
    split_doc = json.loads(split_path.read_text(encoding='utf-8'))
    split_doc['fast_labels_sha256'] = new_labels_sha
    split_path.write_text(json.dumps(split_doc), encoding='utf-8')
    judge_path = raw / 'F' / 'bc_warmstart_judge.json'
    judge = json.loads(judge_path.read_text(encoding='utf-8'))
    judge['fast_chase_bc_split']['fast_labels_sha256'] = new_labels_sha
    judge['bc_artifacts']['bc_fast_labels.npz'] = _sha(labels_path)
    judge['bc_artifacts']['bc_fast_split.json'] = _sha(split_path)
    judge_path.write_text(json.dumps(judge), encoding='utf-8')
    with pytest.raises(RuntimeError, match='digest mismatch|vs raw training split'):
        verify_dual_rate_bc_group(raw)


def test_e4_normal_serial_full_flow_draft_only(tmp_path, fake_collector,
                                                monkeypatch):
    root = _prepare(tmp_path)
    _write_approval(root)
    calls = []
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL',
                       str(tmp_path / 'fake_control.json'))
    (tmp_path / 'fake_control.json').write_text(json.dumps({'mode': 'ok'}),
                                                encoding='utf-8')
    # Prove no real env.step or learning update is invoked in acceptance.
    def _boom(*_a, **_k):
        raise AssertionError('real env.step/update must not run in E4 acceptance')
    monkeypatch.setattr(TrainFleetEnv, 'step', _boom)
    monkeypatch.setattr(MAPPOAgent, 'update', _boom)
    monkeypatch.setattr(FastChaseAgent, 'update', _boom)
    worker = _worker_factory(calls)
    out = dp.execute(root, stop_after='full', worker=worker,
                     clock=lambda: TEST_T0)
    assert out['finished'] is True and out['status'] == DRAFT_ONLY
    # Serial order: F fully fits then R fits; F updates then R updates.
    assert calls == [('F', 'fit'), ('R', 'fit'), ('F', 'update'),
                     ('R', 'update')]
    assert (root / 'FINISHED').is_file()
    for arm in DUAL_RATE_ARMS:
        for name in ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15',
                     'fixed_ep20'):
            report = root / arm / 'eval' / f'{name}.json'
            assert report.is_file(), (arm, name)
            data = json.loads(report.read_text())
            assert data['request_to_output_audit']['ok'] is True
            assert data['protocol']['ok'] is True
            if arm == 'F':
                assert data['request_to_output_audit'][
                    'rule_fallback_count'] == 0
            else:
                assert data['request_to_output_audit'][
                    'learned_output_rows'] == 0
    summary = json.loads((root / 'summary.json').read_text())
    judgment = json.loads((root / 'draft_judgment.json').read_text())
    assert summary['status'] == DRAFT_ONLY and summary['draft_only'] is True
    assert judgment['status'] == DRAFT_ONLY
    assert judgment['approved'] is False
    assert 'not official' in judgment['warning']
    paired = json.loads((root / 'paired_summary.json').read_text())
    assert paired['status'] == DRAFT_ONLY
    for name in ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15',
                 'fixed_ep20'):
        assert paired['points'][name]['coverage']['available'] is True
        assert paired['points'][name]['protocol']['F']['ok'] is True
        assert paired['points'][name]['protocol']['R']['ok'] is True
    assert (root / 'bc_pair_verified.json').is_file()
    group = json.loads((root / 'bc_pair_verified.json').read_text())
    assert group['endpoint_generalization'] == 'untested'
    assert (root / 'update_stage_gate.json').is_file()
    require_prior_launch(root)
    anchor = (root / 'launch_anchor.json').read_text()
    assert json.loads(anchor)['created_epoch'] == TEST_T0


def test_e4_stage_stops_and_missing_approval_blocks_update(tmp_path,
                                                           fake_collector,
                                                           monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL',
                       str(tmp_path / 'ok_control.json'))
    (tmp_path / 'ok_control.json').write_text(json.dumps({'mode': 'ok'}),
                                              encoding='utf-8')
    # Stop after collect.
    root_c = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120010')
    calls_c = []
    out = dp.execute(root_c, stop_after='collect',
                     worker=_worker_factory(calls_c),
                     clock=lambda: TEST_T0)
    assert out['stage'] == 'collect'
    assert calls_c == [('F', 'collect'), ('R', 'collect')]
    for arm in DUAL_RATE_ARMS:
        assert (root_c / arm / 'bc_slow_data.npz').is_file()
        assert not (root_c / arm / 'bc_warmstart.pt').exists()
    assert (root_c / 'F' / 'bc_fast_labels.npz').is_file()
    assert not (root_c / 'F' / 'bc_warmstart_judge.json').exists()
    assert (root_c / 'STOPPED_AFTER_collect').is_file()
    assert not (root_c / 'FINISHED').exists()
    assert not (root_c / 'FAILED').exists()

    # Stop after fit.
    root_f = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120011')
    calls_f = []
    out = dp.execute(root_f, stop_after='fit',
                     worker=_worker_factory(calls_f),
                     clock=lambda: TEST_T0)
    assert out['stage'] == 'fit'
    assert calls_f == [('F', 'fit'), ('R', 'fit')]
    for arm in DUAL_RATE_ARMS:
        assert (root_f / arm / 'bc_warmstart.pt').is_file()
        assert (root_f / f'arm_bc_verified.{arm}.json').is_file()
        assert not (root_f / arm / 'eval' / 'bc.json').exists()
    assert (root_f / 'STOPPED_AFTER_fit').is_file()

    # Stop after frozen BC evaluation.
    root_e = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120012')
    calls_e = []
    out = dp.execute(root_e, stop_after='bc_eval',
                     worker=_worker_factory(calls_e),
                     clock=lambda: TEST_T0)
    assert out['stage'] == 'bc_eval'
    assert calls_e == [('F', 'fit'), ('R', 'fit')]
    for arm in DUAL_RATE_ARMS:
        assert (root_e / arm / 'eval' / 'bc.json').is_file()
        assert (root_e / f'bc_evaluated.{arm}.json').is_file()
        assert not (root_e / arm / 'eval' / 'fixed_ep05.json').exists()
    assert (root_e / 'STOPPED_AFTER_bc_eval').is_file()

    # Missing approval is rejected before any side effect or worker dispatch.
    root_a = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120013',
                      write_approval=False)
    calls_a = []
    before_a = {str(p.relative_to(root_a)): _sha(p)
                for p in sorted(root_a.rglob('*')) if p.is_file()}
    with pytest.raises(e4.DualRateContractError, match='owner_approval.json'):
        dp.execute(root_a, stop_after='full',
                   worker=_worker_factory(calls_a),
                   clock=lambda: TEST_T0)
    assert calls_a == []
    assert not (root_a / 'FAILED').exists() and not (root_a / 'started').exists()
    assert not (root_a / 'launch_anchor.json').exists()
    after_a = {str(p.relative_to(root_a)): _sha(p)
               for p in sorted(root_a.rglob('*')) if p.is_file()}
    assert after_a == before_a
    # Fit-only permission never needs criteria and can never escalate to full.
    root_fit = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120014',
                        approve='fit', approval_kwargs={'criteria': False})
    assert not (root_fit / 'criteria.json').exists()
    calls_fit = []
    with pytest.raises(e4.DualRateContractError, match='exceeds approved stage'):
        dp.execute(root_fit, stop_after='full',
                   worker=_worker_factory(calls_fit),
                   clock=lambda: TEST_T0)
    assert calls_fit == [] and not (root_fit / 'started').exists()
    # The same fit-only approval does allow a fit boundary stop.
    out_fit = dp.execute(root_fit, stop_after='fit',
                         worker=_worker_factory(calls_fit),
                         clock=lambda: TEST_T0)
    assert out_fit['stage'] == 'fit'
    assert calls_fit == [('F', 'fit'), ('R', 'fit')]
    assert (root_fit / 'STOPPED_AFTER_fit').is_file()
    assert not (root_fit / 'criteria.json').exists()


def test_e4_duplicate_trigger_and_cumulative_timeout(tmp_path, fake_collector,
                                                     monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL',
                       str(tmp_path / 'ok_control.json'))
    (tmp_path / 'ok_control.json').write_text(json.dumps({'mode': 'ok'}),
                                              encoding='utf-8')
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120020')
    _write_approval(root)
    calls = []
    t0 = TEST_T0
    out = dp.execute(root, stop_after='full',
                     worker=_worker_factory(calls),
                     clock=lambda: t0)
    assert out['finished'] is True
    assert len(calls) == 4
    # Repeated trigger at same launch fails closed before touching outputs or
    # spawning workers.
    files_before = {
        str(p.relative_to(root)): _sha(p)
        for p in sorted(root.rglob('*')) if p.is_file()}
    with pytest.raises(RuntimeError, match='repeated trigger'):
        dp.execute(root, stop_after='full', worker=_worker_factory([]),
                   clock=lambda: t0)
    assert len(calls) == 4
    files_after = {
        str(p.relative_to(root)): _sha(p)
        for p in sorted(root.rglob('*')) if p.is_file()}
    assert files_after == files_before
    assert _sha(root / 'launch_anchor.json') == files_before['launch_anchor.json']
    assert (root / 'run.lock').is_file()
    # Active exclusive coordinator lock rejects a second coordinator before spawn.
    import fcntl
    root_lock = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120022')
    with open(root_lock / 'run.lock', 'a+', encoding='utf-8') as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match='already active'):
            dp.execute(root_lock, stop_after='full', worker=_worker_factory([]),
                       clock=lambda: t0)
    assert not (root_lock / 'started').exists()
    assert not (root_lock / 'FAILED').exists()

    # Cumulative timeout: anchor never resets; resume beyond cap writes STOP.
    root2 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120021')
    _write_approval(root2)
    calls2 = []
    worker_interrupt = _worker_factory(
        calls2, interrupt=lambda arm, stage: arm == 'R' and stage == 'fit')
    with pytest.raises(dp.PairInterrupted):
        dp.execute(root2, stop_after='full', worker=worker_interrupt,
                   clock=lambda: t0)
    assert (root2 / 'INTERRUPTED').is_file()
    assert not (root2 / 'FAILED').exists()
    anchor_before = _sha(root2 / 'launch_anchor.json')
    t_late = t0 + 12 * 3600 + 5
    with pytest.raises(RuntimeError, match='cumulative wall time cap exceeded'):
        dp.execute(root2, resume=True, stop_after='full',
                   worker=_worker_factory(calls2), clock=lambda: t_late)
    assert (root2 / 'STOP').is_file()
    assert _sha(root2 / 'launch_anchor.json') == anchor_before
    elapsed = json.loads((root2 / 'elapsed_cumulative.json').read_text())
    assert elapsed['exceeded'] is True
    assert elapsed['anchor_created_epoch'] == t0
    assert elapsed['elapsed_s'] == pytest.approx(t_late - t0)
    with pytest.raises(RuntimeError, match='STOP present'):
        dp.execute(root2, resume=True, stop_after='full',
                   worker=_worker_factory([]), clock=lambda: t0 + 10)


def test_e4_resume_preserves_verified_artifacts_and_cumulative_clock(
        tmp_path, fake_collector, monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL',
                       str(tmp_path / 'ok_control.json'))
    (tmp_path / 'ok_control.json').write_text(json.dumps({'mode': 'ok'}),
                                              encoding='utf-8')
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120030')
    _write_approval(root)
    calls = []
    t0 = TEST_T0
    # Interrupt during R fit after F BC is already verified.
    with pytest.raises(dp.PairInterrupted):
        dp.execute(root, stop_after='full',
                   worker=_worker_factory(
                       calls, interrupt=lambda arm, stage:
                       arm == 'R' and stage == 'fit'),
                   clock=lambda: t0)
    assert calls == [('F', 'fit'), ('R', 'fit')]
    assert (root / 'arm_bc_verified.F.json').is_file()
    f_hashes = {
        name: _sha(root / 'F' / name)
        for name in ('bc_warmstart.pt', 'bc_warmstart_judge.json',
                     'bc_slow_data.npz', 'bc_fast_labels.npz',
                     'bc_fast_split.json')}
    anchor_before = _sha(root / 'launch_anchor.json')
    # Also interrupt during F update after frozen BC evaluations exist.
    t1 = t0 + 1800.0
    with pytest.raises(dp.PairInterrupted):
        dp.execute(root, resume=True, stop_after='full',
                   worker=_worker_factory(
                       calls, interrupt=lambda arm, stage:
                       arm == 'F' and stage == 'update'),
                   clock=lambda: t1)
    for arm in DUAL_RATE_ARMS:
        assert (root / arm / 'eval' / 'bc.json').is_file()
    verified_hashes = {
        'bc_pair_verified.json': _sha(root / 'bc_pair_verified.json'),
        'F/eval/bc.json': _sha(root / 'F' / 'eval' / 'bc.json'),
        'R/eval/bc.json': _sha(root / 'R' / 'eval' / 'bc.json'),
        'arm_bc_verified.R.json': _sha(root / 'arm_bc_verified.R.json'),
    }
    calls_before_resume = len(calls)
    t2 = t0 + 3600.0
    out = dp.execute(root, resume=True, stop_after='full',
                     worker=_worker_factory(calls), clock=lambda: t2)
    assert out['finished'] is True
    # Resume did not rerun fit/eval workers; only update stages ran.
    new_calls = calls[calls_before_resume:]
    assert new_calls == [('F', 'update'), ('R', 'update')]
    for name, digest in f_hashes.items():
        assert _sha(root / 'F' / name) == digest, name
    for name, digest in verified_hashes.items():
        assert _sha(root / name) == digest, name
    assert _sha(root / 'launch_anchor.json') == anchor_before
    elapsed = json.loads((root / 'elapsed_cumulative.json').read_text())
    assert elapsed['anchor_created_epoch'] == t0
    assert elapsed['elapsed_s'] == pytest.approx(t2 - t0)
    assert elapsed['exceeded'] is False
    history = json.loads((root / 'resume_history.json').read_text())
    assert len(history['resumes']) == 2


@pytest.mark.parametrize('mode,needle', [
    ('peak_fail', 'safety/completion stop'),
    ('incomplete', 'safety/completion stop'),
])
def test_e4_safety_or_completion_failure_blocks_later_stages(
        tmp_path, fake_collector, monkeypatch, mode, needle):
    control = tmp_path / f'control_{mode}.json'
    control.write_text(json.dumps({'mode': mode}), encoding='utf-8')
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', str(control))
    root = _prepare(tmp_path, f'dual_rate_e_pair_s2_20261220_12004{len(mode)%10}')
    _write_approval(root)
    calls = []
    with pytest.raises(RuntimeError, match=needle):
        dp.execute(root, stop_after='full',
                   worker=_worker_factory(calls),
                   clock=lambda: TEST_T0)
    assert calls == [('F', 'fit'), ('R', 'fit')]
    assert (root / 'FAILED').is_file()
    for arm in DUAL_RATE_ARMS:
        assert not (root / arm / 'eval' / 'fixed_ep05.json').exists()
        assert not (root / arm / 'eval' / 'fixed_ep20.json').exists()
        assert not (root / f'arm_update_verified.{arm}.json').exists()
    assert not (root / 'FINISHED').exists()
    with pytest.raises(RuntimeError, match='refusing resume after FAILED'):
        dp.execute(root, resume=True, stop_after='full',
                   worker=_worker_factory([]),
                   clock=lambda: TEST_T0)


def _production_fast_arrays(n, *, supply, actions_modified=False,
                            ab_vetoed=False, safety_events='[]'):
    v_min, v_max = V_MIN, V_MAX
    b = np.tile((np.arange(n) % 2).astype(np.int64)[:, None], (1, 2))
    ti = np.tile(np.array([1, 2], dtype=np.int64), (n, 1))
    step = np.tile(np.arange(n, dtype=np.int64)[:, None], (1, 2))
    target_gap = 128.0
    self_pos = 2875.0
    self_speed = 16.0
    obs_fast = np.zeros((n, 2, 8), dtype=np.float32)
    detail_cells = [['' for _ in range(2)] for _ in range(n)]
    v_req = np.zeros((n, 2), dtype=np.float64)
    for i in range(n):
        for j in range(2):
            gap_delta = target_gap + (25.5 if int(b[i, j]) == 1 else 25.0)
            lead_speed = 14.3 if int(b[i, j]) == 1 else 14.2
            detail = {
                'lead_tail_minus_self_head_m': gap_delta,
                'lead_tail_position_m': self_pos + gap_delta,
                'lead_head_speed_mps': lead_speed,
                'self_head_position_m': self_pos,
                'self_head_speed_mps': self_speed,
                'target_effective_gap_m': target_gap,
                'target_valid_bool': True,
                'cyclic_before_bool': False,
                'follower_role_is_tail': bool(j == 1),
                'gap_err_control_m': gap_delta - target_gap,
            }
            detail_cells[i][j] = json.dumps(
                detail, ensure_ascii=True, separators=(',', ':'))
            obs_fast[i, j] = np.asarray([
                gap_delta, self_pos, lead_speed, self_speed, target_gap,
                1.0, 0.0, float(j == 1)], dtype=np.float32)
            v_req[i, j] = float(np.clip(lead_speed + 0.8, v_min, v_max))
    coords = np.full((n, 2), -0.23, dtype=np.float64)
    decoded = np.where(b == 0, coords, np.maximum(coords, v_req - v_min))
    if supply == 'rule':
        log_prob = np.full((n, 2), np.nan, dtype=np.float64)
        z = np.full((n, 2), np.nan, dtype=np.float64)
        x_arr = np.full((n, 2), np.nan, dtype=np.float64)
    else:
        log_prob = np.full((n, 2), -0.5, dtype=np.float64)
        z = np.zeros((n, 2), dtype=np.float64)
        x_arr = (v_req - v_min) / (v_max - v_min)
    return {
        'fast_chase_event_count': np.full((n,), 2, dtype=np.int64),
        'fast_b': b, 'fast_ti': ti, 'fast_step': step,
        'fast_obs': obs_fast,
        'fast_obs_detail_json': np.asarray(detail_cells),
        'fast_v_req_mps': v_req, 'fast_x': x_arr,
        'fast_log_prob': log_prob, 'fast_z': z,
        'fast_decoded_v_bound_min': decoded,
        'fast_coord_vmin_adj': coords,
        'fast_controller_baseline_ed': np.zeros((n, 2, 1)),
        'fast_controller_baseline_ab': np.zeros((n, 2, 1)),
        'fast_controller_final_ed': np.zeros((n, 2, 1)),
        'fast_env_final_ed': np.zeros((n, 2, 1)),
        'fast_env_final_ab': np.zeros((n, 2, 1)),
        'fast_actual_loco_ed': np.zeros((n, 2, 1)),
        'fast_actions_modified': np.full((n, 2), bool(actions_modified),
                                         dtype=bool),
        'fast_ab_safety_vetoed': np.full((n, 2), bool(ab_vetoed), dtype=bool),
        'fast_safety_events': np.full((n, 2), str(safety_events)),
        'fast_actual_tractive_n': np.zeros((n, 2, 2)),
        'fast_actual_ed_n': np.zeros((n, 2, 2)),
        'fast_actual_air_n': np.zeros((n, 2, 2)),
        'fast_actual_coupler_interface_n': np.zeros((n, 2, 2)),
    }


def _write_eval_fixture(root, arm, name, *, gap, pair_mae=None,
                        pair_missing=None, peak=800.0, viol=0.0,
                        step=60, supply=None, actions_modified=False,
                        ab_vetoed=False, safety_events='[]'):
    """Write production-format raw + summary + markers for one eval point."""
    root = Path(root)
    arm_dir = root / arm
    folder = arm_dir / 'eval' / name
    folder.mkdir(parents=True, exist_ok=True)
    n = int(step)
    pair_mae = list(pair_mae) if pair_mae is not None else [gap, gap]
    pair_missing = list(pair_missing) if pair_missing is not None else [0, 0]
    supplied = supply or ('learned' if arm == 'F' else 'rule')
    safe = np.full((n, 2), 100.0, dtype=np.float64)
    for i, miss in enumerate(pair_missing):
        if int(miss) > 0:
            safe[:int(miss), i] = np.nan
    gap_air = 1.1 * 100.0 + np.asarray(pair_mae, dtype=np.float64)[None, :]
    gap_air = gap_air + np.zeros((n, 2), dtype=np.float64)
    terms = np.zeros((n, 2), dtype=np.float64)
    terms[:, 0] = 1.0
    traj = {
        'reward': np.ones(n), 'reward_terms': terms,
        'reward_term_names': np.array(['gap', 'speed']),
        'decision_reward_terms': decision_sums(terms, 10),
        'gap_air': gap_air, 'safe_gap_m': safe,
        'actions': np.zeros((n, 3, 2)),
        'executed_actions': np.zeros((n, 3, 2)),
        'baseline_actions': np.zeros((n, 3, 2)),
        'ab_safety_vetoed_count': np.zeros((n,), dtype=np.int64),
    }
    traj.update(_production_fast_arrays(
        n, supply=supplied, actions_modified=actions_modified,
        ab_vetoed=ab_vetoed, safety_events=safety_events))
    for i in range(3):
        traj[f'train{i}_velocity_mps'] = np.full((n, 1), 15.0)
        traj[f'train{i}_safety_events'] = np.full((n,), '[]')
        traj[f'train{i}_tractive_n'] = np.zeros((n, 2))
    np.savez_compressed(folder / 'trajectory.npz', **traj)
    (folder / 'intervals.json').write_text(json.dumps({
        'decision_interval': 10, 'step_count': n,
        'decision_count': (n + 9) // 10,
        'last_interval_steps': ((n - 1) % 10 + 1)}), encoding='utf-8')
    env_cfg = parse_experiment_yaml(arm_dir / 'experiment.yaml').env_cfg
    if name == 'bc':
        ckpt = arm_dir / 'bc_warmstart.pt'
    else:
        ep = int(name[8:])
        ckpt = dp.checkpoint_for_ep(arm_dir, ep)
        if ckpt is None:
            raise RuntimeError(f'missing checkpoint for {arm}/{name}')
    runtime = {k: env_cfg[k] for k in (
        'speed_band_shape', 'speed_ref_w', 'speed_under_w', 'gap_eff_shape',
        'gap_eff_w', 'gap_eff_scale_m', 'reward_combine')}
    args = {'eval_seed': 0, 'init_speed_kmh': 60.0, 'max_steps': 45000,
            'n_seed': 1, 'random_init_speed': False,
            'decision_interval': 10}
    valid = np.isfinite(safe)
    err = np.where(valid, gap_air - 1.1 * safe, 0.0)
    counts = valid.sum(axis=1)
    metric_gap = float(np.mean(np.abs(err.sum(axis=1)) / np.maximum(counts, 1)))
    raw = {
        'metadata': {
            'reward_runtime': runtime,
            'checkpoint_sha256': _sha(ckpt),
            'policy_mode': 'deterministic',
            'fast_chase_supply': supplied,
            'eval_args': dict(args),
        },
        'args': args,
        'result': {
            'gap_err_mean_abs_m': metric_gap,
            'peak_coupler_kN': float(peak), 'band_rate': 0.95,
            'rear_end_steps': 0, 'gap_min_m': 100.0,
            'viol': float(viol), 'reward': float(n)},
        'endpoint_m': 49650.0, 'route_end_m': 49600.0, 'smoke': False,
    }
    (folder / 'result.json').write_text(json.dumps(raw), encoding='utf-8')
    summary = reward_pilot.summarize(folder, env_cfg)
    summary['protocol'] = reward_pilot.check_eval_protocol(
        folder / 'result.json', arm, env_cfg=env_cfg)
    summary['request_to_output_audit'] = reward_pilot.audit_dual_rate_eval(
        folder, arm, v_min=float(env_cfg['v_min']),
        v_max=float(env_cfg['v_max']))
    (arm_dir / 'eval' / f'{name}.json').write_text(
        json.dumps(summary, ensure_ascii=False, allow_nan=False),
        encoding='utf-8')
    evidence = reward_pilot.verify_dual_rate_eval(
        root, arm, name, env_cfg=env_cfg, require_marker=False)
    reward_pilot.write_eval_markers(root, arm, name, evidence)


def _setup_eval_series(tmp_path, suffix, f_gaps, r_gaps, *, f_mae=None,
                       r_mae=None, f_missing=None, r_missing=None,
                       drop=None):
    root = tmp_path / f'dual_rate_e_pair_s2_20261220_{150000 + int(suffix):06d}'
    dp.prepare(root, synthetic=True)
    _write_synthetic_arm(root, 'F')
    _write_synthetic_arm(root, 'R')
    _write_update_outputs(root, 'F')
    _write_update_outputs(root, 'R')
    names = ['bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15', 'fixed_ep20']
    for i, name in enumerate(names):
        if drop and (('F', name) in drop or (name,) in drop):
            continue
        _write_eval_fixture(
            root, 'F', name, gap=f_gaps[i],
            pair_mae=None if f_mae is None else f_mae[i],
            pair_missing=None if f_missing is None else f_missing[i])
        if drop and ('R', name) in drop:
            continue
        _write_eval_fixture(
            root, 'R', name, gap=r_gaps[i],
            pair_mae=None if r_mae is None else r_mae[i],
            pair_missing=None if r_missing is None else r_missing[i])
    return root


def test_e4_negative_judgment_classifications_draft_only(tmp_path):
    criteria = {
        'approved': True, 'status': 'APPROVED',
        'absolute_gate': {
            'approved': True, 'gap_target_max_m': 130.0,
            'peak_not_worse_tol': 0.02, 'viol_cap': 1000.0,
            'pass_fraction': 0.75}}

    # F beats only its own BC; R is far better so F does not beat R.
    own_only = _setup_eval_series(
        tmp_path, 1,
        [100.0, 95.0, 92.0, 90.0, 88.0],
        [100.0, 95.0, 90.0, 82.0, 78.0])
    j = classify_draft_judgment(own_only, criteria=criteria)
    assert j['status'] == DRAFT_ONLY and j['approved'] is False
    assert j['own_bc']['F']['pass'] is True
    assert j['F_vs_R']['draft_cue'] is False
    assert 'beats_only_own_bc' in j['classifications']
    assert 'beats only own BC' in j['classification_labels']
    assert j['F_vs_R_at_BC']['available'] is True

    # F beats only R (positive supply contrast) but not its own frozen BC.
    only_r = _setup_eval_series(
        tmp_path, 2,
        [100.0, 100.0, 100.0, 100.0, 100.0],
        [150.0, 150.0, 150.0, 150.0, 150.0])
    j = classify_draft_judgment(only_r, criteria=criteria)
    assert j['own_bc']['F']['pass'] is False
    assert j['F_vs_R']['available'] is True
    assert j['F_vs_R']['positive_cue'] is True
    assert 'beats_only_R' in j['classifications']
    assert 'beats only R' in j['classification_labels']

    # Too few distinguishable points (<3/4 with |delta|>5%).
    insuff = _setup_eval_series(
        tmp_path, 3,
        [100.0, 99.5, 99.0, 98.5, 98.0],
        [100.2, 99.7, 99.2, 98.7, 98.2])
    j = classify_draft_judgment(insuff, criteria=criteria)
    assert j['F_vs_R']['available'] is True
    assert j['F_vs_R']['n_distinguishable'] < 3
    assert 'insufficient_distinguishable_points' in j['classifications']
    assert 'insufficient distinguishable points' in j['classification_labels']

    # Missing measurement blocks any positive decision.
    missing = _setup_eval_series(
        tmp_path, 4,
        [100.0, 90.0, 90.0, 88.0, 85.0],
        [120.0, 118.0, 115.0, 112.0, 110.0],
        drop=[('R', 'fixed_ep15')])
    j = classify_draft_judgment(missing, criteria=criteria)
    assert 'missing_measurement' in j['classifications']
    assert j['classification'] == 'missing_measurement'
    assert j['classification_text'] == 'missing measurement'
    assert j['F_vs_R']['positive_cue'] is False
    assert 'R/fixed_ep15' in j['missing_measurements']
    summary = build_paired_summary(missing)
    assert summary['points']['fixed_ep15']['R'] is None
    assert summary['points']['fixed_ep15']['coverage']['available'] is False

    # Without approved criteria the absolute gate is not silently borrowed.
    no_gate = _setup_eval_series(
        tmp_path, 5,
        [100.0, 95.0, 92.0, 90.0, 88.0],
        [100.0, 95.0, 90.0, 82.0, 78.0])
    j = classify_draft_judgment(no_gate, criteria=None)
    assert j['F_vs_R']['absolute_gate']['met'] is None
    assert j['F_vs_R']['absolute_gate']['status'] == (
        'absolute_gate_not_preapproved_D6')
    assert j['status'] == DRAFT_ONLY and j['approved'] is False


def test_e4_zero_holdout_endpoint_marked_untested_and_missing_holdout_fails():
    fast = FastChaseAgent(num_followers=2, obs_dim=8, v_min=V_MIN,
                          v_max=V_MAX, device='cpu', epochs=1,
                          batch_size=2, rng_seed=1000005)
    obs = np.random.RandomState(5).randn(64, 8).astype(np.float32)
    fast.bind_input_standardization(
        compute_fast_chase_input_standardization(obs[:32]))
    with torch.no_grad():
        logits, mu, _ = fast.policy(torch.as_tensor(obs))
        b = (logits.numpy() >= 0).astype(np.int64)
        x = torch.sigmoid(mu).numpy().astype(np.float64)
    if b.min() == b.max():
        b[::2] = 1 - b[::2]
    judge = fast_chase_bc_judge(fast, obs, b, x)
    assert judge['draft_only'] is True and judge['approved'] is False
    assert judge['endpoint_generalization'] == 'untested'
    fit = {'loss': 0.2, 'gradients_finite': True, 'rng_isolated': True,
           'pre_fit_rng_state': {'x': 1}, 'post_fit_rng_state': {'x': 1}}
    counts = {
        'train': {'rows': 32, 'top_endpoint': 0},
        'holdout': {'rows': 32, 'top_endpoint': 0},
    }
    gate = fast_chase_bc_proposed_gate(fit, judge, judge, counts,
                                       total_top_endpoint=0)
    assert gate['draft_only'] is True and gate['approved'] is False
    assert gate['endpoint_generalization'] == 'untested'
    # Missing holdout fails closed.
    gate_missing = fast_chase_bc_proposed_gate(
        fit, judge, None, {'train': {'rows': 32, 'top_endpoint': 0},
                           'holdout': {'rows': 0, 'top_endpoint': 0}},
        total_top_endpoint=0)
    assert gate_missing['pass'] is False


# ---------------------------------------------------------------------------
# Regression tests for the three owner-requested repair groups
# ---------------------------------------------------------------------------
def _valid_criteria():
    return {
        'approved': True, 'status': 'APPROVED',
        'absolute_gate': {
            'approved': True, 'gap_target_max_m': 130.0,
            'peak_not_worse_tol': 0.02, 'viol_cap': 1000.0,
            'pass_fraction': 0.75}}


def test_e4_approval_and_evidence_gate_rejects_all_tamper(
        tmp_path, fake_collector, monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', '')
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_150101',
                    approve='bc_eval', approval_kwargs={'criteria': False})
    assert not (root / 'criteria.json').exists()
    calls = []
    t0 = TEST_T0
    dp.execute(root, stop_after='bc_eval', worker=_worker_factory(calls),
               clock=lambda: t0)

    def gate():
        return e4.assert_update_stage_allowed(root)

    with pytest.raises(RuntimeError, match='approval/criteria'):
        gate()
    _write_approval(root)
    assert gate()['approved_criteria'] is True

    criteria_path = root / 'criteria.json'
    good_criteria = _valid_criteria()
    criteria_path.write_text(json.dumps(good_criteria), encoding='utf-8')
    bad_criteria = [
        {'approved': True},
        {'approved': True, 'status': 'DRAFT', 'absolute_gate': good_criteria['absolute_gate']},
        dict(good_criteria, draft_only=True),
        dict(good_criteria, status='DRAFT_PENDING'),
        dict(good_criteria, status='PENDING'),
        dict(good_criteria, tag='wrong_tag'),
        dict(good_criteria, arms=['F']),
        dict(good_criteria, absolute_gate={'approved': True}),
        dict(good_criteria, absolute_gate=dict(
            good_criteria['absolute_gate'], approved=False)),
        dict(good_criteria, absolute_gate=dict(
            good_criteria['absolute_gate'], draft_only=True)),
        dict(good_criteria, absolute_gate=dict(
            good_criteria['absolute_gate'], gap_target_max_m=True)),
        dict(good_criteria, absolute_gate=dict(
            good_criteria['absolute_gate'], gap_target_max_m=0.0)),
        dict(good_criteria, absolute_gate=dict(
            good_criteria['absolute_gate'], peak_not_worse_tol=2.0)),
        dict(good_criteria, absolute_gate=dict(
            good_criteria['absolute_gate'], viol_cap=-1.0)),
        dict(good_criteria, absolute_gate=dict(
            good_criteria['absolute_gate'], pass_fraction=0.0)),
        dict(good_criteria, absolute_gate=dict(
            good_criteria['absolute_gate'], pass_fraction=1.5)),
    ]
    for bad in bad_criteria:
        criteria_path.write_text(json.dumps(bad), encoding='utf-8')
        with pytest.raises(RuntimeError, match='approval/criteria'):
            gate()
    criteria_path.write_text(json.dumps(good_criteria), encoding='utf-8')
    assert gate()['approved_criteria'] is True

    approval_path = root / 'owner_approval.json'
    good_approval = json.loads(approval_path.read_text(encoding='utf-8'))
    for bad in (
            dict(good_approval, tag='wrong_tag'),
            dict(good_approval, arms=['R']),
            dict(good_approval, draft_only=True),
            dict(good_approval, status='DRAFT'),
            dict(good_approval, owner_approved=False),
            dict(good_approval, criteria_approved=False)):
        approval_path.write_text(json.dumps(bad), encoding='utf-8')
        with pytest.raises(RuntimeError, match='approval/criteria'):
            gate()
    approval_path.write_text(json.dumps(good_approval), encoding='utf-8')
    assert gate()['approved_criteria'] is True

    folder = root / 'F' / 'eval' / 'bc'
    report = folder.with_suffix('.json')
    bc_marker = root / 'bc_evaluated.F.json'
    eval_marker = root / 'eval_verified.F.bc.json'
    originals = {
        folder / 'trajectory.npz': (folder / 'trajectory.npz').read_bytes(),
        folder / 'result.json': (folder / 'result.json').read_bytes(),
        bc_marker: bc_marker.read_bytes(),
        eval_marker: eval_marker.read_bytes(),
        report: report.read_bytes(),
    }
    tamper_cases = [
        (folder / 'trajectory.npz', b'corrupt'),
        (folder / 'result.json', b'{}'),
        (bc_marker, b'{"arm":"R"}'),
        (eval_marker, b'{"arm":"F","point":"bc","evidence_sha256":"bad"}'),
    ]
    for path, data in tamper_cases:
        path.write_bytes(data)
        with pytest.raises(RuntimeError):
            gate()
        path.write_bytes(originals[path])
        assert gate()['approved_criteria'] is True
    base_report = json.loads(originals[report])
    report_mutations = [
        {'checkpoint_sha256': '0' * 64},
        {'protocol': {'ok': False}},
        {'request_to_output_audit': {'ok': False}},
        {'results': {'decompose_M1_rl': {
            'gap_err_mean_abs_m': 1.0, 'peak_coupler_kN': 800.0,
            'band_rate': 0.95, 'rear_end_steps': 0, 'gap_min_m': 100.0,
            'viol': 0.0, 'reward': 60.0}}},
        {'pair_mae_m': [1.0, 1.0]},
    ]
    for mutation in report_mutations:
        report.write_text(json.dumps(dict(base_report, **mutation)),
                          encoding='utf-8')
        with pytest.raises(RuntimeError):
            gate()
        report.write_bytes(originals[report])
    # Fixpoint restoration passes every time.
    assert gate()['approved_criteria'] is True


def test_e4_audit_contract_and_safety_veto_permitted(tmp_path, fake_collector,
                                                     monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', '')
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_150102')
    dp.execute(root, stop_after='bc_eval', worker=_worker_factory([]),
               clock=lambda: TEST_T0)
    traj_path = root / 'F' / 'eval' / 'bc' / 'trajectory.npz'
    with np.load(traj_path, allow_pickle=False) as z:
        base = {k: np.array(z[k], copy=True) for k in z.files}
    bad_out = tmp_path / 'audit_bad'
    bad_out.mkdir()

    def check_bad(arrays, needle):
        np.savez_compressed(bad_out / 'trajectory.npz', **arrays)
        with pytest.raises(RuntimeError, match=needle):
            e4.audit_dual_rate_eval(bad_out, 'F', raw_steps=60)

    check_bad(dict(base, fast_step=base['fast_step'] * 0), 'repeated|step')
    check_bad(dict(base, fast_x=base['fast_x'] + 2.0), 'fast_x|outside')
    check_bad(dict(base, fast_v_req_mps=base['fast_v_req_mps'] + 100.0),
              'outside')
    check_bad(dict(base, fast_decoded_v_bound_min=base['fast_b'] + 999.0),
              'decoded')
    missing_safety = {k: v for k, v in base.items()
                      if k != 'fast_safety_events'}
    check_bad(missing_safety, 'missing fields')
    missing_output = {k: v for k, v in base.items()
                      if k != 'fast_actual_tractive_n'}
    check_bad(missing_output, 'missing fields')
    nan_output = dict(base)
    nan_output['fast_actual_ed_n'] = np.array(base['fast_actual_ed_n'],
                                              dtype=float)
    nan_output['fast_actual_ed_n'][0, 0, 0] = np.nan
    check_bad(nan_output, 'non-finite')

    # Legal safety veto/modification and actual-output differences are allowed.
    veto = {k: np.array(v, copy=True) for k, v in base.items()}
    veto['fast_actions_modified'][0, :] = True
    veto['fast_ab_safety_vetoed'][1, :] = True
    veto['fast_safety_events'] = np.array(
        [['["etcs_ebi"]', '[]'] if i == 0 else ['[]', '[]']
         for i in range(veto['fast_safety_events'].shape[0])])
    veto['fast_env_final_ed'] = np.ones_like(veto['fast_env_final_ed']) * -0.5
    veto['fast_actual_ed_n'] = np.ones_like(veto['fast_actual_ed_n']) * 1234.0
    np.savez_compressed(bad_out / 'trajectory.npz', **veto)
    audit = e4.audit_dual_rate_eval(bad_out, 'F', raw_steps=60)
    assert audit['ok'] is True
    assert audit['actions_modified_rows'] > 0
    assert audit['ab_safety_vetoed_rows'] > 0
    assert audit['safety_event_rows'] > 0
    assert audit['safety_veto_allowed'] is True


def test_e4_train_entry_guards_and_resume_update_gate(tmp_path, monkeypatch):
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_150103')
    cfg_path = root / 'F' / 'experiment.yaml'

    # Unknown stage rejected before any side effect.
    monkeypatch.setenv('DUAL_RATE_STAGE', 'bogus')
    with pytest.raises(ValueError, match='unknown DUAL_RATE_STAGE'):
        TrainRunner(parse_experiment_yaml(cfg_path)).run()
    assert not (root / 'F' / 'results').exists()
    monkeypatch.setattr(sys, 'argv',
                        ['run_training.py', '--experiment', str(cfg_path)])
    with pytest.raises(ValueError, match='unknown DUAL_RATE_STAGE'):
        run_training_cli.main()
    assert not (root / 'F' / 'results').exists()
    monkeypatch.setenv('DUAL_RATE_STAGE', '')
    with pytest.raises(RuntimeError, match='synthetic acceptance directory'):
        run_training_cli.main()
    assert not (root / 'F' / 'results').exists()

    # Contradictory --resume + collect/fit rejected before any side effect.
    for stage in ('collect', 'fit'):
        monkeypatch.setenv('DUAL_RATE_STAGE', stage)
        cfg = parse_experiment_yaml(cfg_path)
        cfg.resume = str(root / 'F' / 'bc_warmstart.pt')
        with pytest.raises(ValueError, match='contradictory'):
            TrainRunner(cfg).run()
    assert not (root / 'F' / 'results').exists()

    # Synthetic acceptance directory cannot enter real execution.
    for stage in ('', 'collect', 'fit'):
        monkeypatch.setenv('DUAL_RATE_STAGE', stage)
        with pytest.raises(RuntimeError, match='synthetic acceptance directory'):
            TrainRunner(parse_experiment_yaml(cfg_path)).run()
    assert not (root / 'F' / 'results').exists()

    # Synthetic resume+update still calls the same update gate before side effects.
    monkeypatch.setenv('DUAL_RATE_STAGE', '')
    cfg = parse_experiment_yaml(cfg_path)
    cfg.resume = str(root / 'F' / 'bc_warmstart.pt')
    with patch.object(e4, 'assert_update_stage_allowed',
                      side_effect=RuntimeError('gate sentinel')) as gate:
        with pytest.raises(RuntimeError, match='gate sentinel'):
            TrainRunner(cfg).run()
        assert gate.call_count == 1
    assert not (root / 'F' / 'results').exists()

    # Non-synthetic temp regression: resume update reaches the shared gate once
    # before curriculum parsing (truncated there; no env.step/training loop).
    root2 = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261220_150104')
    _write_launch_fixture(root2)
    torch.save({'metadata': {}}, root2 / 'F' / 'bc_warmstart.pt')
    cfg = parse_experiment_yaml(root2 / 'F' / 'experiment.yaml')
    cfg.resume = str(root2 / 'F' / 'bc_warmstart.pt')
    cfg.resume_weights_only = True
    monkeypatch.setenv('DUAL_RATE_STAGE', '')
    env = SimpleNamespace(
        num_agents=3, num_trains=3, act_dim=2, obs_dim=12,
        observation_schema={'name': 'loco_ed_ab_base12', 'dimension': 12},
        reward_schema={}, speed_band_shape='ref', speed_ref_w=0.0,
        speed_under_w=10.0, gap_eff_shape='valid_l1', gap_eff_w=24.0,
        gap_eff_scale_m=150.0, reward_combine='add',
        follower_chase_fast_policy=True, follower_chase_fast_supply='learned',
        decompose='loco_ed_ab', ab_request_mode='continuous', max_steps=31500,
        trains=[])
    agents = MagicMock()
    hb = MagicMock()
    hb.start.return_value = hb
    monkeypatch.setattr(train_runner_module.Registry, 'build',
                        lambda _cfg, _dev: (env, agents, None))
    monkeypatch.setattr('src.trainer.heartbeat.Heartbeat',
                        lambda *a, **k: hb)
    boundary = MagicMock(side_effect=RuntimeError('curriculum boundary'))
    monkeypatch.setattr(TrainRunner, '_parse_curriculum', boundary)
    with _active_dispatch(root2, kind='worker', arm='F', stage='update'):
        with patch.object(e4, 'assert_update_stage_allowed',
                          side_effect=RuntimeError('gate sentinel')) as gate:
            with pytest.raises(RuntimeError, match='gate sentinel'):
                TrainRunner(cfg).run()
            assert gate.call_count == 1
    assert boundary.call_count == 0
    args, kwargs = agents.load.call_args
    assert Path(args[0]) == root2 / 'F' / 'bc_warmstart.pt'
    assert kwargs.get('weights_only') is True


def test_e4_duplicate_stop_preserves_files_and_stop_blocks_peer(
        tmp_path, fake_collector, monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', '')
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_150105')
    _write_approval(root)
    calls = []
    t0 = TEST_T0
    dp.execute(root, stop_after='bc_eval', worker=_worker_factory(calls),
               clock=lambda: t0)
    snapshot = {str(p.relative_to(root)): _sha(p)
                for p in sorted(root.rglob('*')) if p.is_file()}
    with pytest.raises(RuntimeError, match='repeated trigger'):
        dp.execute(root, stop_after='bc_eval', worker=_worker_factory([]),
                   clock=lambda: t0)
    after = {str(p.relative_to(root)): _sha(p)
             for p in sorted(root.rglob('*')) if p.is_file()}
    assert after == snapshot
    assert not (root / 'FAILED').exists()
    verified_before = {
        p: _sha(p) for p in (
            root / 'F' / 'eval' / 'bc.json',
            root / 'F' / 'eval' / 'bc' / 'trajectory.npz',
            root / 'R' / 'eval' / 'bc.json',
            root / 'eval_verified.F.bc.json',
            root / 'bc_evaluated.F.json',
            root / 'bc_pair_verified.json')}
    # Legitimate resume still works after the rejected duplicate trigger.
    out = dp.execute(root, resume=True, stop_after='bc_eval',
                     worker=_worker_factory([]), clock=lambda: t0 + 30.0)
    assert out['stage'] == 'bc_eval'
    assert not (root / 'FAILED').exists()
    for path, digest in verified_before.items():
        assert _sha(path) == digest
    history = json.loads((root / 'resume_history.json').read_text())
    assert len(history['resumes']) == 1

    # STOP during F fit blocks R dispatch.
    root2 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_150106')
    calls2 = []

    def send_stop(root_path, arm, stage, log_path):
        calls2.append((arm, stage))
        _worker_factory([])(root_path, arm, stage, log_path)
        (Path(root_path) / 'STOP').write_text('owner stop\n', encoding='utf-8')

    with pytest.raises(RuntimeError, match='STOP'):
        dp.execute(root2, stop_after='fit', worker=send_stop,
                   clock=lambda: t0)
    assert calls2 == [('F', 'fit')]
    assert (root2 / 'STOP').is_file()
    assert (root2 / 'F' / 'bc_warmstart.pt').is_file()
    assert not (root2 / 'R' / 'bc_warmstart.pt').exists()


def test_e4_update_resume_strict_and_missing_eval_repair_only(
        tmp_path, fake_collector, monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', '')
    t0 = TEST_T0
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_150107')
    dp.execute(root, stop_after='bc_eval', worker=_worker_factory([]),
               clock=lambda: t0)
    _write_update_outputs(root, 'F')
    fdir = root / 'F'
    assert dp.latest_completed_ep(fdir) == 20
    assert dp.history_rows(fdir) == 20
    # 20 updates with 19 history rows: must reject, never fall back to BC weights.
    csv_path, = (fdir / 'results').glob('train_history*.csv')
    full_csv = csv_path.read_text(encoding='utf-8')
    csv_path.write_text('\n'.join(full_csv.splitlines()[:-1]) + '\n',
                        encoding='utf-8')
    with pytest.raises(RuntimeError, match='does not match|mismatch'):
        dp._update_resume_args(fdir)
    csv_path.write_text(full_csv, encoding='utf-8')
    with pytest.raises(RuntimeError, match='already completed 20'):
        dp._update_resume_args(fdir)

    # Final update done but fixed-point evaluations missing: repair only missing
    # points from their verified checkpoints, never dispatch worker or overwrite.
    bc_before = _sha(root / 'F' / 'eval' / 'bc.json')
    worker_calls = []

    def no_worker(*args, **kwargs):
        worker_calls.append(args)
        raise AssertionError('worker must not be dispatched for finished ep20')

    eval_clock = lambda: t0 + 100.0
    with _coordinator_lock(root), _unified_clock(eval_clock):
        dp._ensure_update_arm(
            root, 'F', no_worker, eval_clock, reward_pilot.evaluate_checkpoint)
    assert worker_calls == []
    assert _sha(root / 'F' / 'eval' / 'bc.json') == bc_before
    for ep in (5, 10, 15, 20):
        assert (root / 'F' / 'eval' / f'fixed_ep{ep:02d}.json').is_file()
        assert (root / 'eval_verified.F.fixed_ep{ep:02d}.json'.format(ep=ep)).is_file()
    assert (root / 'arm_update_verified.F.json').is_file()
    fixed_hashes = {
        name: _sha(root / 'F' / 'eval' / f'{name}.json')
        for name in ('bc', 'fixed_ep05', 'fixed_ep10', 'fixed_ep15',
                     'fixed_ep20')}
    # Second call is an idempotent verified reuse (no worker, same files).
    eval_clock2 = lambda: t0 + 200.0
    with _coordinator_lock(root), _unified_clock(eval_clock2):
        dp._ensure_update_arm(
            root, 'F', no_worker, eval_clock2, reward_pilot.evaluate_checkpoint)
    for name, digest in fixed_hashes.items():
        assert _sha(root / 'F' / 'eval' / f'{name}.json') == digest
    # Fixed-point evidence also uses the shared verifier and rejects tamper.
    fixed_traj = root / 'F' / 'eval' / 'fixed_ep05' / 'trajectory.npz'
    original_traj = fixed_traj.read_bytes()
    fixed_traj.write_bytes(b'corrupt')
    with pytest.raises(RuntimeError):
        e4.verify_dual_rate_eval(root, 'F', 'fixed_ep05', require_marker=True)
    fixed_traj.write_bytes(original_traj)
    e4.verify_dual_rate_eval(root, 'F', 'fixed_ep05', require_marker=True)


def test_e4_collect_stop_resume_fails_closed_preserves_data(tmp_path,
                                                            fake_collector,
                                                            monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', '')
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_150108')
    dp.execute(root, stop_after='collect', worker=_worker_factory([]),
               clock=lambda: TEST_T0)
    before = {str(p.relative_to(root)): _sha(p)
              for p in sorted(root.rglob('*')) if p.is_file()
              and p.name in ('bc_slow_data.npz', 'bc_fast_labels.npz',
                             'bc_fast_split.json', 'bc_weight_stats.json',
                             'bc_collect.done.json')}
    with pytest.raises(RuntimeError, match='collect-stage stop'):
        dp.execute(root, resume=True, stop_after='fit',
                   worker=_worker_factory([]), clock=lambda: TEST_T0)
    for rel, digest in before.items():
        assert _sha(root / rel) == digest
    assert not (root / 'F' / 'bc_warmstart.pt').exists()
    assert not (root / 'R' / 'bc_warmstart.pt').exists()


def test_e4_supervise_process_reclaims_child_on_stop_and_timeout(tmp_path):
    root = tmp_path / 'run_stop'
    root.mkdir()
    (root / 'launch_anchor.json').write_text(json.dumps({
        'created_epoch': time.time(), 'wall_cap_s': 3600.0}),
        encoding='utf-8')
    pidfile = tmp_path / 'child.pid'
    code = (
        "import os, time\n"
        f"open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
        "time.sleep(30)\n")
    stop_thread = threading.Thread(
        target=lambda: (
            time.sleep(0.1),
            (root / 'STOP').write_text('stop during child\n', encoding='utf-8')),
        daemon=True)
    stop_thread.start()
    with pytest.raises(RuntimeError, match='STOP received.*terminated process group rc='):
        e4.supervise_process(
            [sys.executable, '-c', code], root=root, poll_interval=0.02,
            write_exit_code=tmp_path / 'stop_exit_code.txt')
    stop_thread.join(timeout=2)
    if pidfile.is_file():
        pid = int(pidfile.read_text())
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    assert (tmp_path / 'stop_exit_code.txt').is_file()
    int((tmp_path / 'stop_exit_code.txt').read_text().strip())

    root2 = tmp_path / 'run_timeout'
    root2.mkdir()
    (root2 / 'launch_anchor.json').write_text(json.dumps({
        'created_epoch': time.time() - 13 * 3600.0,
        'wall_cap_s': 12 * 3600.0}), encoding='utf-8')
    pidfile2 = tmp_path / 'child2.pid'
    code2 = (
        "import os, time\n"
        f"open({str(pidfile2)!r}, 'w').write(str(os.getpid()))\n"
        "time.sleep(30)\n")
    with pytest.raises(RuntimeError, match='cap exceeded.*terminated process group rc='):
        e4.supervise_process(
            [sys.executable, '-c', code2], root=root2, poll_interval=0.02,
            write_exit_code=tmp_path / 'timeout_exit_code.txt')
    if pidfile2.is_file():
        pid2 = int(pidfile2.read_text())
        with pytest.raises(ProcessLookupError):
            os.kill(pid2, 0)
    assert (root2 / 'STOP').is_file()
    assert (root2 / 'elapsed_cumulative.json').is_file()


def test_e4_wrappers_resume_mode_and_exit_code_propagation():
    root = Path(__file__).resolve().parents[1]
    ps1 = (root / 'scripts/local/dual_rate_pair.ps1').read_text(encoding='ascii')
    vbs = (root / 'scripts/local/dual_rate_pair.vbs').read_text(encoding='ascii')
    # Outer hidden launcher returns immediately; inner wrapper keeps sync VBS and
    # records a per-attempt receipt keyed by tag/mode/stop/attempt.
    assert 'hidden_task.vbs' in ps1
    assert '//B //Nologo `"$hidden`" powershell.exe $launchArg' in ps1
    assert '-Mode launch -InnerMode $ActionMode -StopAfter $StopStage -AttemptId $Attempt' in ps1
    assert 'New-LaunchAction \'resume\' $StopAfter $resumeAttempt' in ps1
    assert 'New-LaunchAction \'run\' $StopAfter $runAttempt' in ps1
    assert 'dual_rate_launch_receipt_v1' in ps1
    assert 'Join-Path $PSScriptRoot \'dual_rate_pair.vbs\'' in ps1
    assert '$psi.Arguments = "//B //Nologo `"$vbs`" $Tag $InnerMode $StopAfter"' in ps1
    assert 'ValidateSet(\'collect\',\'fit\',\'bc_eval\',\'full\')' in ps1
    assert 'Set-ScheduledTask -TaskName $task -Action $resumeAction' in ps1
    assert 'Set-ScheduledTask -TaskName $task -Action $runAction' in ps1
    assert 'LaunchApproved' in ps1 and 'Owner window approval required' in ps1
    assert 'STOP present; refusing start/resume/register' in ps1
    assert 'rc = sh.Run(' in vbs
    assert 'WScript.Arguments.Count <> 3' in vbs
    assert 'dual_rate_pair.py ' in vbs
    assert '" --stop-after " & stopAfter' in vbs
    assert 'sh.Run(cmd, 0, True)' in vbs
    assert ', 0, False)' not in vbs
    assert 'WScript.Quit rc' in vbs
    assert '/mnt/d/Code/MultiAgent' not in vbs
    assert 'WScript.ScriptFullName' in vbs


def test_e4_entry_rejects_actual_dual_config_bypass_and_requires_resume(
        tmp_path, monkeypatch):
    root = _make_real_like_root(tmp_path, 'dual_rate_e_pair_s2_20261220_160001')
    _write_launch_fixture(root)
    own_ckpt = root / 'F' / 'bc_warmstart.pt'
    torch.save({'metadata': {}}, own_ckpt)
    other_ckpt = root / 'R' / 'bc_warmstart.pt'
    torch.save({'metadata': {}}, other_ckpt)
    cfg_path = root / 'F' / 'experiment.yaml'

    def snapshot():
        return {str(p.relative_to(root)): _sha(p)
                for p in sorted(root.rglob('*')) if p.is_file()}

    before = snapshot()
    build = MagicMock(side_effect=AssertionError('env build must not run'))
    boundary = MagicMock(side_effect=AssertionError('curriculum must not run'))
    warm = MagicMock(side_effect=AssertionError('warm start must not run'))
    monkeypatch.setattr(train_runner_module.Registry, 'build', build)
    monkeypatch.setattr(TrainRunner, '_parse_curriculum', boundary)
    monkeypatch.setattr('src.trainer.specs.fleet_spec.warm_start_decompose_bc',
                        warm)
    monkeypatch.setattr('src.trainer.heartbeat.Heartbeat', MagicMock())

    # reward_pilot=false plus own-arm resume bypassed the shared gate before.
    for stage in ('', 'update'):
        cfg = parse_experiment_yaml(
            cfg_path, overrides=['reward_pilot=false'])
        cfg.resume = str(own_ckpt)
        cfg.resume_weights_only = True
        with patch.dict(os.environ, DUAL_RATE_STAGE=stage):
            with pytest.raises(ValueError, match='reward_pilot'):
                TrainRunner(cfg).run()
        # Same rejection at the CLI entry before any results/log mkdir.
        monkeypatch.setattr(
            sys, 'argv',
            ['run_training.py', '--experiment', str(cfg_path),
             '--override', 'reward_pilot=false',
             '--resume', str(own_ckpt), '--resume-weights-only'])
        runner_cls = MagicMock(side_effect=AssertionError(
            'CLI must reject before constructing TrainRunner'))
        monkeypatch.setattr(run_training_cli, 'TrainRunner', runner_cls)
        with pytest.raises(ValueError, match='reward_pilot'):
            run_training_cli.main()
        assert runner_cls.call_count == 0
        assert not (root / 'F' / 'results').exists()
        assert snapshot() == before
    assert build.call_count == 0 and boundary.call_count == 0
    assert warm.call_count == 0

    # Update without own-arm resume is rejected before side effects.
    cfg = parse_experiment_yaml(cfg_path)
    with patch.dict(os.environ, DUAL_RATE_STAGE=''):
        with pytest.raises(ValueError, match='own-arm --resume'):
            TrainRunner(cfg).run()
    assert snapshot() == before
    assert not (root / 'F' / 'results').exists()
    assert boundary.call_count == 0 and warm.call_count == 0

    # Wrong-arm resume source and disabled fast flag/path mismatch reject.
    cfg = parse_experiment_yaml(cfg_path)
    cfg.resume = str(other_ckpt)
    cfg.resume_weights_only = True
    with patch.dict(os.environ, DUAL_RATE_STAGE=''):
        with pytest.raises(ValueError):
            TrainRunner(cfg).run()
    cfg_bad_switch = parse_experiment_yaml(
        cfg_path, overrides=['env_cfg.follower_chase_fast_policy=false'])
    with patch.dict(os.environ, DUAL_RATE_STAGE=''):
        with pytest.raises(ValueError, match='follower_chase_fast_policy'):
            TrainRunner(cfg_bad_switch).run()
    cfg_offtag = parse_experiment_yaml(cfg_path)
    plain = tmp_path / 'not_dual_tag' / 'F'
    cfg_offtag.dirs.checkpoint_dir = str(plain)
    cfg_offtag.dirs.results_dir = str(plain / 'results')
    cfg_offtag.dirs.figures_dir = str(plain / 'figures')
    cfg_offtag.name = f'{plain.parent.name}_F'
    with patch.dict(os.environ, DUAL_RATE_STAGE=''):
        with pytest.raises(ValueError, match='dual_rate_e_pair_s2'):
            TrainRunner(cfg_offtag).run()
    assert snapshot() == before
    assert build.call_count == 0 and boundary.call_count == 0

    # Positive control: legal own-arm resume passes the common entry guard
    # when the active scheduler dispatch matches this arm/stage
    # (the fuller TrainRunner/gate path is exercised by the next test).
    legal = parse_experiment_yaml(cfg_path)
    legal.resume = str(own_ckpt)
    legal.resume_weights_only = True
    with _active_dispatch(root, kind='worker', arm='F', stage='update'):
        with patch.dict(os.environ, DUAL_RATE_STAGE=''):
            assert e4.dual_rate_entry_guard(legal) == ('', True, False)
    fresh = _make_real_like_root(tmp_path, 'dual_rate_e_pair_s2_20261220_160004')
    _write_launch_fixture(fresh)
    with _active_dispatch(fresh, kind='worker', arm='F', stage='collect'):
        with patch.dict(os.environ, DUAL_RATE_STAGE='collect'):
            assert e4.dual_rate_entry_guard(
                parse_experiment_yaml(fresh / 'F' / 'experiment.yaml')) == (
                'collect', True, False)


def test_e4_slow_decision_interval_63_step_and_counterexamples(
        tmp_path, fake_collector, monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', '')
    tag = 'dual_rate_e_pair_s2_20261220_160002'
    root = _prepare(tmp_path, tag)
    _write_synthetic_arm(root, 'F')
    _write_eval_fixture(root, 'F', 'bc', gap=55.0, step=63)
    folder = root / 'F' / 'eval' / 'bc'
    report = root / 'F' / 'eval' / 'bc.json'
    marker = root / 'eval_verified.F.bc.json'
    bc_marker = root / 'bc_evaluated.F.json'
    originals = {p: p.read_bytes() for p in (
        folder / 'result.json', folder / 'intervals.json',
        folder / 'trajectory.npz', report)}

    def clear_markers():
        for p in (marker, bc_marker):
            if p.exists():
                p.unlink()

    def restore():
        for p, data in originals.items():
            p.write_bytes(data)
        clear_markers()

    clear_markers()
    ev = e4.verify_dual_rate_eval(root, 'F', 'bc', require_marker=False)
    iv = json.loads((folder / 'intervals.json').read_text())
    assert iv['decision_interval'] == 10
    assert iv['step_count'] == 63
    assert iv['decision_count'] == 7
    assert iv['last_interval_steps'] == 3
    assert ev['audit']['ok'] is True

    def expect_reject(needle):
        with pytest.raises(RuntimeError, match=needle):
            e4.verify_dual_rate_eval(root, 'F', 'bc', require_marker=False)

    # five crosscheck.json counterexamples before any marker can exist
    restore()
    iv = json.loads((folder / 'intervals.json').read_text())
    iv['decision_interval'] = 1
    (folder / 'intervals.json').write_text(json.dumps(iv), encoding='utf-8')
    expect_reject('decision_interval')

    restore()
    iv = json.loads((folder / 'intervals.json').read_text())
    iv['decision_count'] = 63
    (folder / 'intervals.json').write_text(json.dumps(iv), encoding='utf-8')
    expect_reject('decision_count')

    restore()
    iv = json.loads((folder / 'intervals.json').read_text())
    iv['last_interval_steps'] = 10
    (folder / 'intervals.json').write_text(json.dumps(iv), encoding='utf-8')
    expect_reject('last_interval_steps')

    restore()
    raw = json.loads((folder / 'result.json').read_text())
    raw['args']['decision_interval'] = 1
    raw['metadata']['eval_args']['decision_interval'] = 1
    (folder / 'result.json').write_text(json.dumps(raw), encoding='utf-8')
    expect_reject('decision_interval')

    restore()
    iv = json.loads((folder / 'intervals.json').read_text())
    iv.update(decision_interval=1, decision_count=63,
              last_interval_steps=1)
    (folder / 'intervals.json').write_text(json.dumps(iv), encoding='utf-8')
    raw = json.loads((folder / 'result.json').read_text())
    raw['args']['decision_interval'] = 1
    raw['metadata']['eval_args']['decision_interval'] = 1
    (folder / 'result.json').write_text(json.dumps(raw), encoding='utf-8')
    with np.load(folder / 'trajectory.npz', allow_pickle=False) as z:
        traj = {k: np.array(z[k], copy=True) for k in z.files}
    traj['decision_reward_terms'] = decision_sums(
        traj['reward_terms'], 1)
    np.savez_compressed(folder / 'trajectory.npz', **traj)
    expect_reject('decision_interval|decision_count|last_interval_steps')

    # Missing segmented terms is rejected; resume adoption uses same verifier.
    restore()
    with np.load(folder / 'trajectory.npz', allow_pickle=False) as z:
        traj = {k: np.array(z[k], copy=True) for k in z.files
                if k != 'decision_reward_terms'}
    np.savez_compressed(folder / 'trajectory.npz', **traj)
    expect_reject('decision_reward_terms')
    evaluator = MagicMock(side_effect=AssertionError(
        'unverified complete evidence must not be overwritten'))
    with pytest.raises(RuntimeError, match='decision_reward_terms'):
        dp._verify_or_adopt_eval(
            root, 'F', 'bc', evaluator, lambda: TEST_T0)
    assert evaluator.call_count == 0
    restore()
    assert e4.verify_dual_rate_eval(root, 'F', 'bc', require_marker=False)

    # New evaluation rejects the same wrong period before writing markers.
    root2 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_160003')
    _write_synthetic_arm(root2, 'F')
    _write_synthetic_arm(root2, 'R')
    (root2 / 'bc_pair_verified.json').write_text(
        json.dumps(e4.verify_dual_rate_bc_group(root2)), encoding='utf-8')
    _write_launch_fixture(root2)
    control = tmp_path / 'control_wrong_interval.json'
    control.write_text(json.dumps({'mode': 'ok', 'steps': 63,
                                   'decision_interval': 1}),
                       encoding='utf-8')
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', str(control))
    cfg_f = parse_experiment_yaml(root2 / 'F' / 'experiment.yaml')
    with _active_dispatch(root2, kind='eval', arm='F', stage='bc_eval',
                          eval_point='bc', ep=0,
                          checkpoint='bc_warmstart.pt'):
        with pytest.raises(RuntimeError, match='decision_interval'):
            reward_pilot.evaluate_checkpoint(cfg_f, 0, 'bc_warmstart.pt')
    assert not (root2 / 'eval_verified.F.bc.json').exists()
    assert not (root2 / 'bc_evaluated.F.json').exists()


def _set_rule_row(arrays, i, *, gap_err, lead_speed, coord=-0.23):
    target = 128.0
    gap_delta = target + float(gap_err)
    self_pos = 2875.0
    self_speed = 16.0
    details = arrays['fast_obs_detail_json'].tolist()
    for j in range(2):
        detail = {
            'lead_tail_minus_self_head_m': gap_delta,
            'lead_tail_position_m': self_pos + gap_delta,
            'lead_head_speed_mps': float(lead_speed),
            'self_head_position_m': self_pos,
            'self_head_speed_mps': self_speed,
            'target_effective_gap_m': target,
            'target_valid_bool': True,
            'cyclic_before_bool': False,
            'follower_role_is_tail': bool(j == 1),
            'gap_err_control_m': gap_delta - target,
        }
        lab = expert_label_from_detail(detail, V_MIN, V_MAX)
        arrays['fast_b'][i, j] = lab['b']
        arrays['fast_v_req_mps'][i, j] = lab['v_req_mps']
        arrays['fast_obs'][i, j] = np.asarray([
            gap_delta, self_pos, float(lead_speed), self_speed, target,
            1.0, 0.0, float(j == 1)], dtype=np.float32)
        details[i][j] = json.dumps(
            detail, ensure_ascii=True, separators=(',', ':'))
        arrays['fast_coord_vmin_adj'][i, j] = coord
        arrays['fast_decoded_v_bound_min'][i, j] = float(
            coord if lab['b'] == 0 else max(coord, lab['v_req_mps'] - V_MIN))
    arrays['fast_obs_detail_json'] = np.asarray(details)


def test_e4_rule_supply_threshold_clipping_tamper_and_legal_veto(tmp_path):
    arrays = _production_fast_arrays(8, supply='rule')
    _set_rule_row(arrays, 0, gap_err=25.0, lead_speed=14.2)      # exact deadband
    _set_rule_row(arrays, 1, gap_err=25.0 + 1e-6, lead_speed=14.2)
    _set_rule_row(arrays, 2, gap_err=30.0, lead_speed=float(V_MAX))
    _set_rule_row(arrays, 3, gap_err=30.0, lead_speed=9.0)
    assert arrays['fast_b'][0, 0] == 0
    assert arrays['fast_b'][1, 0] == 1
    assert arrays['fast_v_req_mps'][2, 0] == pytest.approx(V_MAX)
    assert arrays['fast_v_req_mps'][3, 0] == pytest.approx(V_MIN)
    out = tmp_path / 'audit_rule'
    out.mkdir()

    def audit_case(data, arm='R'):
        np.savez_compressed(out / 'trajectory.npz', **data)
        return e4.audit_dual_rate_eval(out, arm, raw_steps=8)

    info = audit_case(arrays)
    assert info['ok'] is True
    assert info['rule_supply_verified'] is True
    assert info['rule_supply_recomputed_rows'] == 16
    assert info['obs_detail_consistency_verified'] is True
    assert info['obs_detail_rows'] == 16
    # Legal safety veto/modification may change actual outputs; rule label and
    # actual control-time observation still verify.
    veto = {k: np.array(v, copy=True) for k, v in arrays.items()}
    veto['fast_actions_modified'][0, :] = True
    veto['fast_ab_safety_vetoed'][1, :] = True
    safety = [['[]', '[]'] for _ in range(8)]
    safety[0][0] = json.dumps(['etcs_ebi'])
    veto['fast_safety_events'] = np.asarray(safety)
    veto['fast_env_final_ed'] = np.ones_like(veto['fast_env_final_ed']) * -0.5
    veto['fast_actual_ed_n'] = np.ones_like(veto['fast_actual_ed_n']) * 1234.0
    veto_info = audit_case(veto)
    assert veto_info['ok'] is True
    assert veto_info['rule_supply_verified'] is True
    assert veto_info['actions_modified_rows'] > 0
    assert veto_info['ab_safety_vetoed_rows'] > 0
    assert veto_info['safety_veto_allowed'] is True

    # Flip switch while synchronizing decoded bound -> still rule mismatch.
    flip = {k: np.array(v, copy=True) for k, v in arrays.items()}
    flip['fast_b'][0, 0] = 1
    flip['fast_decoded_v_bound_min'][0, 0] = max(
        float(flip['fast_coord_vmin_adj'][0, 0]),
        float(flip['fast_v_req_mps'][0, 0]) - V_MIN)
    with pytest.raises(RuntimeError, match='R rule switch mismatch'):
        audit_case(flip)

    # Replace requested speed and synchronize decoded bound -> rule mismatch.
    replaced = {k: np.array(v, copy=True) for k, v in arrays.items()}
    replaced['fast_v_req_mps'][1, 1] = 14.0
    replaced['fast_decoded_v_bound_min'][1, 1] = max(
        float(replaced['fast_coord_vmin_adj'][1, 1]), 14.0 - V_MIN)
    with pytest.raises(RuntimeError, match='R rule v_req mismatch'):
        audit_case(replaced)

    # Observation must agree with obs_detail; detail itself is required for R.
    bad_obs = {k: np.array(v, copy=True) for k, v in arrays.items()}
    bad_obs['fast_obs'][4, 0, 0] += 1.0
    with pytest.raises(RuntimeError, match='obs differs from obs_detail'):
        audit_case(bad_obs)
    missing_detail = {k: np.array(v, copy=True) for k, v in arrays.items()
                      if k != 'fast_obs_detail_json'}
    with pytest.raises(RuntimeError, match='fast_obs_detail_json'):
        audit_case(missing_detail)


def _replay_d4_archive(path):
    with np.load(path, allow_pickle=False) as z:
        events = {k: np.asarray(z[k]) for k in z.files}
    n = int(events['step'].shape[0])
    rec = Recorder(SimpleNamespace(num_trains=3, trains=[], step=None))
    rec.term_names = ('fixture',)
    dummy = dict(reward=0.0, terms=[0.0], gap=[0.0, 0.0],
                 safe=[0.0, 0.0], action=0.0, executed=0.0, veto=0,
                 baseline=0.0, trains=[{}, {}, {}])
    keys = [k for k in events if k not in (
        'step', 'ti', 'safety_events_json', 'obs_detail_json')]
    for i in range(n):
        rows = []
        for j in range(2):
            ev = {k: events[k][i, j] for k in keys}
            ev['step'] = int(events['step'][i])
            ev['ti'] = int(events['ti'][i, j])
            ev['safety_events'] = json.loads(
                events['safety_events_json'][i, j])
            ev['obs_detail'] = json.loads(events['obs_detail_json'][i, j])
            rows.append(ev)
        rec.rows.append(dict(dummy, fast_events=rows))
    return rec.arrays(10)


@pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / 'outputs/logs/review/'
         'chase_dual_rate_d4_d5_20261220/d4_rule_events.npz').is_file(),
    reason='D4 archival events not present')
def test_e4_d4_archive_replay_rule_supply_through_recorder(tmp_path):
    base = (Path(__file__).resolve().parents[1] / 'outputs/logs/review/'
            'chase_dual_rate_d4_d5_20261220')
    arrays = {}
    for arm, filename in (('F', 'd4_learned_events.npz'),
                          ('R', 'd4_rule_events.npz')):
        arr = _replay_d4_archive(base / filename)
        assert arr['fast_obs_detail_json'].shape == (3000, 2)
        folder = tmp_path / arm
        folder.mkdir()
        np.savez_compressed(folder / 'trajectory.npz', **arr)
        info = e4.audit_dual_rate_eval(folder, arm, raw_steps=3000)
        assert info['ok'] is True
        assert info['fast_events'] == 6000
        if arm == 'R':
            assert info['rule_supply_verified'] is True
            assert info['rule_supply_recomputed_rows'] == 6000
            assert info['obs_detail_consistency_verified'] is True
            arrays['R'] = arr
    assert int(np.sum(arrays['R']['fast_b'][:, 1] == 1)) > 0
    assert arrays['R']['fast_v_req_mps'][235, 1] == pytest.approx(
        17.514331035929725)
    bad = {k: np.array(v, copy=True) for k, v in arrays['R'].items()}
    bad['fast_v_req_mps'][235, 1] = 14.0
    bad['fast_decoded_v_bound_min'][235, 1] = max(
        float(bad['fast_coord_vmin_adj'][235, 1]), 14.0 - V_MIN)
    bad_folder = tmp_path / 'R_bad'
    bad_folder.mkdir()
    np.savez_compressed(bad_folder / 'trajectory.npz', **bad)
    with pytest.raises(RuntimeError, match='R rule v_req mismatch'):
        e4.audit_dual_rate_eval(bad_folder, 'R', raw_steps=3000)
def _tree_snapshot(root):
    root = Path(root)
    return {str(p.relative_to(root)): _sha(p)
            for p in sorted(root.rglob('*')) if p.is_file()}


def test_e4_version_and_frozen_input_guard(tmp_path, monkeypatch):
    import src.metadata as metadata_mod
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000101')
    stored = json.loads((root / 'inputs.json').read_text(encoding='utf-8'))
    for key in ('scripts/local/dual_rate_pair.py',
                'scripts/local/dual_rate_pair.ps1',
                'scripts/local/dual_rate_pair.vbs',
                'scripts/local/hidden_task.vbs',
                'scripts/check_start_conditions.py',
                'scripts/check_env_cfg_effectiveness.py',
                'scripts/probes/collect_env_fingerprint.py'):
        assert key in stored
    assert any(k.endswith('/ref_speed_meta.json') for k in stored)
    assert any(k.endswith('/F/experiment.yaml') for k in stored)
    assert any(k.endswith('/R/experiment.yaml') for k in stored)
    assert ('.git_commit' in stored) == Path('.git_commit').is_file()
    assert dp.input_hashes(root) == stored
    prepared = json.loads((root / 'prepared.json').read_text(encoding='utf-8'))
    assert prepared['runtime_version'] == e4.collect_runtime_version()
    assert e4.runtime_version_problem(
        e4.collect_runtime_version(), expected_commit='b' * 40) is not None

    bad_tag = 'dual_rate_e_pair_s2_20261221_000102'
    for patch_fn, needle in (
            (lambda m: m.setattr(metadata_mod, 'git_commit', lambda _r: 'b' * 40),
             'does not match actual Git HEAD'),
            (lambda m: m.setattr(e4, '_actual_git_head', lambda _r: ''),
             'Git HEAD commit is empty'),
            (lambda m: m.setattr(e4, '_actual_git_head', lambda _r: 'xyz'),
             'actual Git HEAD commit invalid'),
            (lambda m: m.setattr(e4, '_frozen_git_paths_clean', lambda _r: False),
             'uncommitted or untracked changes')):
        with monkeypatch.context() as m:
            patch_fn(m)
            with pytest.raises(e4.DualRateContractError, match=needle):
                dp.prepare(tmp_path / bad_tag, synthetic=True)
        assert not (tmp_path / bad_tag).exists()

    # Version mismatch after prepare is rejected read-only before any dispatch.
    calls = []
    snap = _tree_snapshot(root)
    with monkeypatch.context() as m:
        m.setattr(metadata_mod, 'git_commit', lambda _r: 'b' * 40)
        with pytest.raises(e4.DualRateContractError,
                           match='runtime version check failed'):
            dp.execute(root, stop_after='fit', worker=_worker_factory(calls),
                       clock=lambda: TEST_T0)
    assert calls == [] and _tree_snapshot(root) == snap

    # Approval commit mismatch is likewise rejected read-only.
    _write_approval(root, stop_after='fit', criteria=False, commit='b' * 40)
    snap2 = _tree_snapshot(root)
    with pytest.raises(e4.DualRateContractError, match='approved commit does not match'):
        dp.execute(root, stop_after='fit', worker=_worker_factory(calls),
                   clock=lambda: TEST_T0)
    assert calls == [] and _tree_snapshot(root) == snap2

    # Drifted frozen input (arm config) is rejected before side effects.
    drift = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000103')
    cfg_path = drift / 'F' / 'experiment.yaml'
    cfg_path.write_text(cfg_path.read_text(encoding='utf-8') + '\n# drift\n',
                        encoding='utf-8')
    snap3 = _tree_snapshot(drift)
    with pytest.raises(e4.DualRateContractError,
                       match='frozen pilot inputs changed since prepare'):
        dp.execute(drift, stop_after='collect', worker=_worker_factory(calls),
                   clock=lambda: TEST_T0)
    assert calls == []
    assert _tree_snapshot(drift) == snap3
    assert not (drift / 'started').exists() and not (drift / 'FAILED').exists()


def test_e4_approval_schema_stage_and_missing_stage_rejections(tmp_path,
                                                               monkeypatch):
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000111',
                    approve='collect', approval_kwargs={'criteria': False})
    base = {
        'owner_approved': True, 'criteria_approved': False,
        'scope': 'fixture', 'tag': root.name, 'arms': ['F', 'R'],
        'approved_commit': FIXTURE_COMMIT, 'stop_after': 'collect',
        'wall_cap_hours': 12.0,
    }
    bad_docs = []
    for mutation in (
            {'tag': 'wrong_tag'}, {'arms': ['R', 'F']}, {'arms': ['F']},
            {'owner_approved': False}, {'draft_only': True}, {'status': 'DRAFT'},
            {'approved_commit': 'short'}, {'approved_commit': 'b' * 40},
            {'stop_after': 'bogus'},
            {'stop_after': 'fit', 'stage': 'collect'},
            {'stop_after': 'collect', 'approved_stages': ['collect', 'fit']},
            {'wall_cap_hours': 0.0}, {'wall_cap_hours': -1.0},
            {'wall_cap_hours': True}, {'wall_cap_s': 3600.0}):
        doc = dict(base, **mutation)
        bad_docs.append(doc)
    for key in ('stop_after', 'wall_cap_hours'):
        doc = dict(base)
        doc.pop(key)
        bad_docs.append(doc)
    calls = []
    for doc in bad_docs:
        (root / 'owner_approval.json').write_text(json.dumps(doc), encoding='utf-8')
        snap = _tree_snapshot(root)
        with pytest.raises(e4.DualRateContractError):
            dp.execute(root, stop_after='collect', worker=_worker_factory(calls),
                       clock=lambda: TEST_T0)
        assert calls == [] and _tree_snapshot(root) == snap
        assert not (root / 'started').exists() and not (root / 'FAILED').exists()

    # Restore valid approval; explicit stop is mandatory; STOP refuses read-only.
    _write_approval(root, stop_after='collect', criteria=False)
    snap = _tree_snapshot(root)
    with pytest.raises(e4.DualRateContractError, match='explicit --stop-after'):
        dp.execute(root, worker=_worker_factory(calls),
                   clock=lambda: TEST_T0)
    monkeypatch.setenv('DUAL_RATE_ROOT_BASE', str(tmp_path))
    assert dp.main(['run', root.name]) == dp.EXIT_USAGE
    with pytest.raises(SystemExit) as exc_info:
        dp.main(['run', root.name, '--stop-after', 'bogus'])
    assert exc_info.value.code == 2
    assert calls == [] and _tree_snapshot(root) == snap

    (root / 'STOP').write_text('owner stop\n', encoding='utf-8')
    snap_stop = _tree_snapshot(root)
    with pytest.raises(e4.DualRateStopError, match='STOP present'):
        dp.execute(root, stop_after='collect', worker=_worker_factory(calls),
                   clock=lambda: TEST_T0)
    assert dp.main(['run', root.name, '--stop-after', 'collect']) == dp.EXIT_STOP
    assert calls == [] and _tree_snapshot(root) == snap_stop


def test_e4_direct_entry_checks_version_inputs_and_fit_scope(tmp_path,
                                                             monkeypatch):
    import src.metadata as metadata_mod
    root = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_000121',
        approve='fit', approval_kwargs={'criteria': False})
    _write_launch_fixture(root)
    cfg_path = root / 'F' / 'experiment.yaml'
    for stage in ('collect', 'fit'):
        with _active_dispatch(root, kind='worker', arm='F', stage=stage):
            with patch.dict(os.environ, DUAL_RATE_STAGE=stage):
                assert e4.dual_rate_entry_guard(
                    parse_experiment_yaml(cfg_path)) == (stage, True, False)

    ckpt = root / 'F' / 'bc_warmstart.pt'
    torch.save({'metadata': {}}, ckpt)
    legal = parse_experiment_yaml(cfg_path)
    legal.resume = str(ckpt)
    legal.resume_weights_only = True
    for stage in ('', 'update'):
        with patch.dict(os.environ, DUAL_RATE_STAGE=stage):
            with pytest.raises(e4.DualRateContractError,
                               match='exceeds approved stage'):
                e4.dual_rate_entry_guard(legal)
    build = MagicMock(side_effect=AssertionError('env build must not run'))
    monkeypatch.setattr(train_runner_module.Registry, 'build', build)
    with patch.dict(os.environ, DUAL_RATE_STAGE=''):
        with pytest.raises(e4.DualRateContractError,
                           match='exceeds approved stage'):
            TrainRunner(legal).run()
    assert build.call_count == 0 and not (root / 'F' / 'results').exists()

    # Missing approval, wrong commit and drifted inputs reject read-only.
    approval = root / 'owner_approval.json'
    backup = approval.read_text(encoding='utf-8')
    approval.unlink()
    with patch.dict(os.environ, DUAL_RATE_STAGE='fit'):
        with pytest.raises(e4.DualRateContractError, match='owner_approval.json'):
            e4.dual_rate_entry_guard(parse_experiment_yaml(cfg_path))
    _write_approval(root, stop_after='fit', criteria=False, commit='b' * 40)
    with patch.dict(os.environ, DUAL_RATE_STAGE='fit'):
        with pytest.raises(e4.DualRateContractError,
                           match='approved commit does not match'):
            e4.dual_rate_entry_guard(parse_experiment_yaml(cfg_path))
    approval.write_text(backup, encoding='utf-8')
    stored = json.loads((root / 'inputs.json').read_text(encoding='utf-8'))
    with monkeypatch.context() as m:
        m.setattr(e4, 'collected_input_hashes',
                  lambda _r: dict(stored, drifted='x'))
        with patch.dict(os.environ, DUAL_RATE_STAGE='fit'):
            with pytest.raises(e4.DualRateContractError,
                               match='frozen pilot inputs changed'):
                e4.dual_rate_entry_guard(parse_experiment_yaml(cfg_path))
    with monkeypatch.context() as m:
        m.setattr(metadata_mod, 'git_commit', lambda _r: 'b' * 40)
        with patch.dict(os.environ, DUAL_RATE_STAGE='fit'):
            with pytest.raises(e4.DualRateContractError,
                               match='runtime version check failed'):
                e4.dual_rate_entry_guard(parse_experiment_yaml(cfg_path))
    assert build.call_count == 0 and not (root / 'F' / 'results').exists()


def test_e4_fit_boundary_group_verification_and_markers(tmp_path):
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000131',
                    approve='fit', approval_kwargs={'criteria': False})
    calls = []
    out = dp.execute(root, stop_after='fit', worker=_worker_factory(calls),
                     clock=lambda: TEST_T0)
    assert out['stage'] == 'fit'
    assert calls == [('F', 'fit'), ('R', 'fit')]
    group = json.loads((root / 'bc_pair_verified.json').read_text(encoding='utf-8'))
    assert group['slow_weights_bitwise_equal'] is True
    assert group['digests'] == dp.verify_dual_rate_bc_group(root)['digests']
    assert (root / 'STOPPED_AFTER_fit').is_file()
    for arm in DUAL_RATE_ARMS:
        assert (root / f'arm_bc_verified.{arm}.json').is_file()
        assert not (root / arm / 'eval' / 'bc.json').exists()
    assert not (root / 'criteria.json').exists()
    assert not (root / 'FINISHED').exists()


@pytest.mark.parametrize('kind,needle', [
    ('slow', 'slow BC data mismatch'),
    ('weight', 'weight mismatch'),
])
def test_e4_fit_mismatch_blocks_pair_record_and_stop_marker(
        tmp_path, kind, needle):
    root = _prepare(tmp_path, f'dual_rate_e_pair_s2_20261221_00014{len(kind) % 10}',
                    approve='fit', approval_kwargs={'criteria': False})
    calls = []

    def worker(root_path, arm, stage, log_path):
        calls.append((arm, stage))
        if arm == 'R' and kind == 'slow':
            _write_synthetic_arm(root_path, arm, slow_offset=1.0)
        elif arm == 'R' and kind == 'weight':
            _write_synthetic_arm(root_path, arm, r_weight_offset=1.0)
        else:
            _write_synthetic_arm(root_path, arm)

    with pytest.raises(RuntimeError, match=needle):
        dp.execute(root, stop_after='fit', worker=worker,
                   clock=lambda: TEST_T0)
    assert calls == [('F', 'fit'), ('R', 'fit')]
    assert not (root / 'bc_pair_verified.json').exists()
    assert not (root / 'STOPPED_AFTER_fit').exists()
    assert not (root / 'arm_bc_verified.R.json').exists()
    assert (root / 'FAILED').is_file()
    snap = _tree_snapshot(root)
    with pytest.raises(RuntimeError, match='refusing resume after FAILED'):
        dp.execute(root, resume=True, stop_after='fit',
                   worker=lambda *a: pytest.fail('no dispatch after FAILED'),
                   clock=lambda: TEST_T0)
    assert _tree_snapshot(root) == snap


def test_e4_interruption_positions_adopt_and_partial_reject(tmp_path):
    t0 = TEST_T0
    # (1) F complete, R not started: resume dispatches only R.
    root1 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000151',
                     approve='fit', approval_kwargs={'criteria': False})
    calls1 = []
    state1 = {'hit': False}

    def worker1(root_path, arm, stage, log_path):
        calls1.append((arm, stage))
        if arm == 'F':
            _write_synthetic_arm(root_path, arm)
        elif not state1['hit']:
            state1['hit'] = True
            raise dp.PairInterrupted('R not started')
        else:
            _write_synthetic_arm(root_path, arm)

    with pytest.raises(dp.PairInterrupted):
        dp.execute(root1, stop_after='fit', worker=worker1, clock=lambda: t0)
    assert calls1 == [('F', 'fit'), ('R', 'fit')]
    assert (root1 / 'arm_bc_verified.F.json').is_file()
    assert not (root1 / 'R' / 'bc_warmstart.pt').exists()
    assert not (root1 / 'bc_pair_verified.json').exists()
    assert not (root1 / 'STOPPED_AFTER_fit').exists()
    f_before = {str(p.relative_to(root1)): _sha(p)
                for p in sorted((root1 / 'F').glob('bc*')) if p.is_file()}
    out1 = dp.execute(root1, resume=True, stop_after='fit', worker=worker1,
                      clock=lambda: t0 + 5)
    assert out1['stage'] == 'fit'
    assert calls1 == [('F', 'fit'), ('R', 'fit'), ('R', 'fit')]
    for rel, digest in f_before.items():
        assert _sha(root1 / rel) == digest, rel
    assert (root1 / 'bc_pair_verified.json').is_file()
    assert (root1 / 'STOPPED_AFTER_fit').is_file()
    assert (root1 / 'arm_bc_verified.R.json').is_file()

    # (2) R complete but unsynchronized: resume adopts both with zero workers.
    root2 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000152',
                     approve='fit', approval_kwargs={'criteria': False})
    calls2 = []
    state2 = {'hit': False}

    def worker2(root_path, arm, stage, log_path):
        calls2.append((arm, stage))
        _write_synthetic_arm(root_path, arm)
        if arm == 'R' and not state2['hit']:
            state2['hit'] = True
            raise dp.PairInterrupted('R complete unsynchronized')

    with pytest.raises(dp.PairInterrupted):
        dp.execute(root2, stop_after='fit', worker=worker2, clock=lambda: t0)
    assert calls2 == [('F', 'fit'), ('R', 'fit')]
    assert not (root2 / 'arm_bc_verified.R.json').exists()
    art_before = {str(p.relative_to(root2)): _sha(p)
                  for arm in DUAL_RATE_ARMS
                  for p in sorted((root2 / arm).glob('bc*')) if p.is_file()}
    out2 = dp.execute(root2, resume=True, stop_after='fit',
                      worker=lambda *a: pytest.fail('no refit after complete R'),
                      clock=lambda: t0 + 5)
    assert out2['stage'] == 'fit' and calls2 == [('F', 'fit'), ('R', 'fit')]
    assert (root2 / 'arm_bc_verified.R.json').is_file()
    assert (root2 / 'bc_pair_verified.json').is_file()
    assert (root2 / 'STOPPED_AFTER_fit').is_file()
    for rel, digest in art_before.items():
        assert _sha(root2 / rel) == digest, rel

    # (3) R incomplete artifact: reject explicitly and preserve bytes.
    root3 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000153',
                     approve='fit', approval_kwargs={'criteria': False})
    calls3 = []

    def worker3(root_path, arm, stage, log_path):
        calls3.append((arm, stage))
        if arm == 'F':
            _write_synthetic_arm(root_path, arm)
        else:
            raise dp.PairInterrupted('R interrupted before artifacts')

    with pytest.raises(dp.PairInterrupted):
        dp.execute(root3, stop_after='fit', worker=worker3, clock=lambda: t0)
    assert calls3 == [('F', 'fit'), ('R', 'fit')]
    partial = root3 / 'R' / 'bc_slow_data.npz'
    partial.write_bytes(b'interrupted partial bytes')
    f_hashes3 = {str(p.relative_to(root3)): _sha(p)
                 for p in sorted((root3 / 'F').glob('bc*')) if p.is_file()}
    with pytest.raises(RuntimeError, match='partial/incomplete'):
        dp.execute(root3, resume=True, stop_after='fit',
                   worker=lambda *a: pytest.fail('no dispatch with partial R'),
                   clock=lambda: t0 + 5)
    assert calls3 == [('F', 'fit'), ('R', 'fit')]
    assert partial.read_bytes() == b'interrupted partial bytes'
    for rel, digest in f_hashes3.items():
        assert _sha(root3 / rel) == digest, rel
    assert not (root3 / 'R' / 'bc_warmstart.pt').exists()
    assert not (root3 / 'arm_bc_verified.R.json').exists()
    assert not (root3 / 'bc_pair_verified.json').exists()
    assert not (root3 / 'STOPPED_AFTER_fit').exists()

    # (4) Tampered single-arm marker: reject without writing success markers.
    root4 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000154',
                     approve='fit', approval_kwargs={'criteria': False})
    calls4 = []

    def worker4(root_path, arm, stage, log_path):
        calls4.append((arm, stage))
        if arm == 'F':
            _write_synthetic_arm(root_path, arm)
        else:
            raise dp.PairInterrupted('R interrupted before marker')

    with pytest.raises(dp.PairInterrupted):
        dp.execute(root4, stop_after='fit', worker=worker4, clock=lambda: t0)
    marker = root4 / 'arm_bc_verified.F.json'
    marker_doc = json.loads(marker.read_text(encoding='utf-8'))
    marker_doc['files']['bc_warmstart.pt'] = '0' * 64
    marker.write_text(json.dumps(marker_doc), encoding='utf-8')
    f_hashes4 = {str(p.relative_to(root4)): _sha(p)
                 for p in sorted((root4 / 'F').glob('bc*')) if p.is_file()}
    with pytest.raises(RuntimeError, match='verified artifact changed'):
        dp.execute(root4, resume=True, stop_after='fit',
                   worker=lambda *a: pytest.fail('no dispatch on bad marker'),
                   clock=lambda: t0 + 5)
    assert calls4 == [('F', 'fit'), ('R', 'fit')]
    for rel, digest in f_hashes4.items():
        assert _sha(root4 / rel) == digest, rel
    assert not (root4 / 'bc_pair_verified.json').exists()
    assert not (root4 / 'STOPPED_AFTER_fit').exists()


def test_e4_clock_boundaries_forged_anchor_and_exit_codes(tmp_path,
                                                          monkeypatch):
    monkeypatch.setenv('DUAL_RATE_ROOT_BASE', str(tmp_path))
    t0 = TEST_T0
    cap_s = 12 * 3600.0

    # Before the cap; exactly at the cap.
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000161',
                    approve='fit', approval_kwargs={'criteria': False})
    dp.execute(root, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: t0)
    anchor_sha = _sha(root / 'launch_anchor.json')
    out = dp.execute(root, resume=True, stop_after='fit',
                     worker=lambda *a: pytest.fail('no worker'),
                     clock=lambda: t0 + cap_s - 1)
    assert out['stage'] == 'fit'
    assert not (root / 'STOP').exists()
    assert _sha(root / 'launch_anchor.json') == anchor_sha
    elapsed = json.loads((root / 'elapsed_cumulative.json').read_text())
    assert elapsed['elapsed_s'] == pytest.approx(cap_s - 1)
    assert elapsed['exceeded'] is False

    root_exact = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000162',
                          approve='fit', approval_kwargs={'criteria': False})
    dp.execute(root_exact, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: t0)
    anchor_exact = _sha(root_exact / 'launch_anchor.json')
    calls_exact = []
    with pytest.raises(e4.DualRateTimeoutError,
                       match='cumulative wall time cap exceeded'):
        dp.execute(root_exact, resume=True, stop_after='fit',
                   worker=_worker_factory(calls_exact),
                   clock=lambda: t0 + cap_s)
    assert calls_exact == []
    assert (root_exact / 'STOP').is_file()
    assert not (root_exact / 'FAILED').exists()
    assert _sha(root_exact / 'launch_anchor.json') == anchor_exact
    exact_elapsed = json.loads(
        (root_exact / 'elapsed_cumulative.json').read_text())
    assert exact_elapsed['exceeded'] is True
    assert exact_elapsed['elapsed_s'] == pytest.approx(cap_s)

    # Timeout via CLI returns exit code 4 without dispatching workers.
    root_timeout = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000163',
                            approve='fit', approval_kwargs={'criteria': False})
    t_past = time.time() - cap_s - 10.0
    dp.execute(root_timeout, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: t_past)
    assert dp.main(['resume', root_timeout.name, '--stop-after', 'fit']) == \
        dp.EXIT_TIMEOUT
    assert (root_timeout / 'STOP').is_file()

    # Forged anchor time (created_epoch moved ahead) and backward clock reject.
    root_forged = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000164',
                           approve='fit', approval_kwargs={'criteria': False})
    dp.execute(root_forged, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: t0)
    anchor_path = root_forged / 'launch_anchor.json'
    anchor_doc = json.loads(anchor_path.read_text(encoding='utf-8'))
    anchor_doc['created_epoch'] = float(anchor_doc['created_epoch']) + 3600.0
    anchor_path.write_text(json.dumps(anchor_doc), encoding='utf-8')
    snap_forged = _tree_snapshot(root_forged)
    calls_forged = []
    with pytest.raises(e4.DualRateContractError,
                       match='created_at/created_epoch inconsistent'):
        dp.execute(root_forged, resume=True, stop_after='fit',
                   worker=_worker_factory(calls_forged),
                   clock=lambda: t0 + 100.0)
    assert calls_forged == [] and _tree_snapshot(root_forged) == snap_forged

    root_back = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000165',
                         approve='fit', approval_kwargs={'criteria': False})
    dp.execute(root_back, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: t0)
    snap_back = _tree_snapshot(root_back)
    with pytest.raises(e4.DualRateContractError,
                       match='clock is earlier than immutable launch_anchor'):
        dp.execute(root_back, resume=True, stop_after='fit',
                   worker=_worker_factory([]), clock=lambda: t0 - 5.0)
    assert _tree_snapshot(root_back) == snap_back

    # Changed/expanded approval on an existing anchor rejects read-only.
    root_expand = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000166',
                           approve='fit', approval_kwargs={'criteria': False})
    dp.execute(root_expand, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: t0)
    _write_approval(root_expand, stop_after='full')
    snap_expand = _tree_snapshot(root_expand)
    calls_expand = []
    with pytest.raises(e4.DualRateContractError,
                       match='changed/expanded approved stage'):
        dp.execute(root_expand, resume=True, stop_after='bc_eval',
                   worker=_worker_factory(calls_expand),
                   clock=lambda: t0 + 5.0)
    assert calls_expand == [] and _tree_snapshot(root_expand) == snap_expand

    root_cap = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000167',
                        approve='fit', approval_kwargs={'criteria': False})
    dp.execute(root_cap, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: t0)
    _write_approval(root_cap, stop_after='fit', criteria=False,
                    wall_cap_hours=24.0)
    snap_cap = _tree_snapshot(root_cap)
    with pytest.raises(e4.DualRateContractError,
                       match='changed/expanded wall-time cap'):
        dp.execute(root_cap, resume=True, stop_after='fit',
                   worker=_worker_factory([]), clock=lambda: t0 + 5.0)
    assert _tree_snapshot(root_cap) == snap_cap

    # CLI failure classes: STOP=3 (read-only), worker failure=1,
    # interruption=1 then resumable, STOP during work=3.
    root_stop = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000168',
                         approve='fit', approval_kwargs={'criteria': False})
    (root_stop / 'STOP').write_text('owner stop\n', encoding='utf-8')
    snap_stop = _tree_snapshot(root_stop)
    assert dp.main(['run', root_stop.name, '--stop-after', 'fit']) == dp.EXIT_STOP
    assert _tree_snapshot(root_stop) == snap_stop

    root_fail = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000169',
                         approve='fit', approval_kwargs={'criteria': False})
    calls_fail = []

    def boom(root_path, arm, stage, log_path):
        calls_fail.append((arm, stage))
        raise RuntimeError('worker boom')

    monkeypatch.setattr(dp, 'run_training_stage', boom)
    assert dp.main(['run', root_fail.name, '--stop-after', 'fit']) == dp.EXIT_FAILED
    assert calls_fail == [('F', 'fit')]
    assert (root_fail / 'FAILED').is_file()

    root_int = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000170',
                        approve='fit', approval_kwargs={'criteria': False})
    state_int = {'hit': False}
    calls_int = []

    def interrupt_once(root_path, arm, stage, log_path):
        calls_int.append((arm, stage))
        if arm == 'R' and not state_int['hit']:
            state_int['hit'] = True
            raise dp.PairInterrupted('interrupted once')
        _worker_factory([])(root_path, arm, stage, log_path)

    monkeypatch.setattr(dp, 'run_training_stage', interrupt_once)
    assert dp.main(['run', root_int.name, '--stop-after', 'fit']) == dp.EXIT_FAILED
    assert (root_int / 'INTERRUPTED').is_file()
    assert not (root_int / 'FAILED').exists()
    assert dp.main(['resume', root_int.name, '--stop-after', 'fit']) == dp.EXIT_OK
    assert (root_int / 'STOPPED_AFTER_fit').is_file()
    assert calls_int == [('F', 'fit'), ('R', 'fit'), ('R', 'fit')]

    root_work_stop = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_000171',
                              approve='fit', approval_kwargs={'criteria': False})
    calls_ws = []

    def stop_worker(root_path, arm, stage, log_path):
        calls_ws.append((arm, stage))
        (Path(root_path) / 'STOP').write_text('stop during child\n',
                                             encoding='utf-8')
        raise e4.DualRateStopError('STOP received during child')

    monkeypatch.setattr(dp, 'run_training_stage', stop_worker)
    assert dp.main(['run', root_work_stop.name, '--stop-after', 'fit']) == \
        dp.EXIT_STOP
    assert calls_ws == [('F', 'fit')]
    assert not (root_work_stop / 'R' / 'bc_warmstart.pt').exists()
    assert (root_work_stop / 'FAILED').is_file()


def test_e4_wrapper_relative_deployment_and_explicit_stop_contract():
    root = Path(__file__).resolve().parents[1]
    ps1 = (root / 'scripts/local/dual_rate_pair.ps1').read_text(encoding='ascii')
    vbs = (root / 'scripts/local/dual_rate_pair.vbs').read_text(encoding='ascii')
    assert 'D:\\Code' not in ps1 and 'D:\\Code' not in vbs
    assert '/mnt/d/Code/MultiAgent' not in ps1
    assert '/mnt/d/Code/MultiAgent' not in vbs
    assert "(Join-Path $PSScriptRoot '..\\..')" in ps1
    assert 'WScript.ScriptFullName' in vbs
    assert "ValidateSet('collect','fit','bc_eval','full')" in ps1
    assert 'New-LaunchAction \'run\' $StopAfter $runAttempt' in ps1
    assert 'New-LaunchAction \'resume\' $StopAfter $resumeAttempt' in ps1
    assert '-Mode launch -InnerMode $ActionMode -StopAfter $StopStage -AttemptId $Attempt' in ps1
    assert 'hidden_task.vbs' in ps1
    assert 'Register-ScheduledTask' in ps1
    assert 'rev-parse --verify HEAD' in ps1
    assert '.git_commit' in ps1 and 'wall_cap_hours' in ps1
    assert 'status --porcelain' in ps1
    assert 'owner_approval.json' in ps1 and 'criteria.json' in ps1
    assert 'STOP present; refusing start/resume/register' in ps1
    assert "Join-Path $root 'STOP'" in ps1
    assert 'launch_anchor wall cap differs from current approval/version' in ps1
    assert '[Math]::Abs($anchorHours' in ps1
    assert 'WScript.Arguments.Count <> 3' in vbs
    assert 'If mode <> "run" And mode <> "resume" Then WScript.Quit 2' in vbs
    assert 'stopAfter <> "full"' in vbs
    assert '--stop-after' in vbs and 'sh.Run(cmd, 0, True)' in vbs


def test_e4_direct_entry_requires_launch_credentials_stop_time_and_arm_state(
        tmp_path, monkeypatch):
    # Missing launch credentials: direct CLI and TrainRunner reject read-only
    # before run.log/results dirs or BC hooks.
    root = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_070001',
        approve='fit', approval_kwargs={'criteria': False})
    cfg_path = root / 'F' / 'experiment.yaml'
    bc_hook = MagicMock(side_effect=AssertionError('BC must not run'))
    monkeypatch.setattr('src.trainer.specs.fleet_spec.warm_start_decompose_bc',
                        bc_hook)
    for invoke in (
            lambda: TrainRunner(parse_experiment_yaml(cfg_path)).run(),
            lambda: run_training_cli.main()):
        before = _tree_snapshot(root)
        with patch.dict(os.environ, DUAL_RATE_STAGE='fit'), patch.object(
                sys, 'argv', ['run_training.py', '--experiment', str(cfg_path)]):
            with pytest.raises(e4.DualRateContractError,
                               match='missing launch credential'):
                invoke()
        assert _tree_snapshot(root) == before
        assert not (root / 'F' / 'results').exists()
    assert bc_hook.call_count == 0

    # Valid launch credentials plus matching active scheduler dispatch allow
    # clean collect/fit direct entry guards for both arms.
    _write_launch_fixture(root)
    for stage in ('collect', 'fit'):
        for arm in DUAL_RATE_ARMS:
            with _active_dispatch(root, kind='worker', arm=arm, stage=stage):
                with patch.dict(os.environ, DUAL_RATE_STAGE=stage):
                    assert e4.dual_rate_entry_guard(
                        parse_experiment_yaml(root / arm / 'experiment.yaml')) == (
                        stage, True, False)

    # STOP blocks direct entry read-only before any results/log/BC side effect.
    (root / 'STOP').write_text('owner stop\n', encoding='utf-8')
    before_stop = _tree_snapshot(root)
    with patch.dict(os.environ, DUAL_RATE_STAGE='fit'), patch.object(
            sys, 'argv', ['run_training.py', '--experiment', str(cfg_path)]):
        with pytest.raises(e4.DualRateStopError, match='STOP'):
            run_training_cli.main()
    assert _tree_snapshot(root) == before_stop
    assert not (root / 'F' / 'results').exists()

    # Expired anchor and rolled-back clock reject before logs/results.
    expired = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_070002',
        approve='fit', approval_kwargs={'criteria': False,
                                        'wall_cap_hours': 1.0})
    _write_launch_fixture(expired, wall_cap_hours=1.0,
                          created_epoch=time.time() - 3700.0)
    before_exp = _tree_snapshot(expired)
    with patch.dict(os.environ, DUAL_RATE_STAGE='fit'), patch.object(
            sys, 'argv', ['run_training.py', '--experiment',
                          str(expired / 'F' / 'experiment.yaml')]):
        with pytest.raises(e4.DualRateTimeoutError,
                           match='cumulative wall time cap exceeded'):
            run_training_cli.main()
    assert _tree_snapshot(expired) == before_exp
    assert not (expired / 'F' / 'results').exists()

    rollback = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_070003',
        approve='fit', approval_kwargs={'criteria': False,
                                        'wall_cap_hours': 1.0})
    _write_launch_fixture(rollback, wall_cap_hours=1.0,
                          created_epoch=time.time() + 60.0)
    before_rb = _tree_snapshot(rollback)
    with patch.dict(os.environ, DUAL_RATE_STAGE='fit'), patch.object(
            sys, 'argv', ['run_training.py', '--experiment',
                          str(rollback / 'F' / 'experiment.yaml')]):
        with pytest.raises(e4.DualRateContractError, match='rollback|earlier'):
            run_training_cli.main()
    assert _tree_snapshot(rollback) == before_rb
    assert not (rollback / 'F' / 'results').exists()

    # Existing fit stop and partial/collect-marked arm artifacts cannot be
    # re-dispatched through direct training entry.
    stopped = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_070004',
        approve='fit', approval_kwargs={'criteria': False})
    dp.execute(stopped, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: TEST_T0)
    before_done = _tree_snapshot(stopped)
    with patch.dict(os.environ, DUAL_RATE_STAGE='fit'), patch.object(
            sys, 'argv', ['run_training.py', '--experiment',
                          str(stopped / 'F' / 'experiment.yaml')]):
        with pytest.raises(e4.DualRateContractError,
                           match='stage stop marker present'):
            run_training_cli.main()
    assert _tree_snapshot(stopped) == before_done
    assert not (stopped / 'F' / 'results').exists()

    partial = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_070005',
        approve='fit', approval_kwargs={'criteria': False})
    _write_launch_fixture(partial)
    (partial / 'F' / 'bc_slow_data.npz').write_bytes(b'partial evidence')
    before_partial = _tree_snapshot(partial)
    with patch.dict(os.environ, DUAL_RATE_STAGE='fit'), patch.object(
            sys, 'argv', ['run_training.py', '--experiment',
                          str(partial / 'F' / 'experiment.yaml')]):
        with pytest.raises(e4.DualRateContractError, match='partial arm state'):
            run_training_cli.main()
    assert _tree_snapshot(partial) == before_partial
    assert (partial / 'F' / 'bc_slow_data.npz').read_bytes() == b'partial evidence'
    assert not (partial / 'F' / 'results').exists()

    collect_only = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_070006',
        approve='fit', approval_kwargs={'criteria': False})
    _write_launch_fixture(collect_only)
    (collect_only / 'arm_collect_done.F.json').write_text(
        json.dumps({'arm': 'F', 'stage': 'collect', 'files': {}}),
        encoding='utf-8')
    before_collect = _tree_snapshot(collect_only)
    with patch.dict(os.environ, DUAL_RATE_STAGE='fit'), patch.object(
            sys, 'argv', ['run_training.py', '--experiment',
                          str(collect_only / 'F' / 'experiment.yaml')]):
        with pytest.raises(e4.DualRateContractError,
                           match='collect-stage stop cannot fit'):
            run_training_cli.main()
    assert _tree_snapshot(collect_only) == before_collect
    assert not (collect_only / 'F' / 'results').exists()


def test_e4_direct_eval_and_collector_require_eval_authorization(
        tmp_path, fake_collector, monkeypatch):
    from scripts.probes import paired_reward_collector as pc
    # Fit-only approval: direct evaluate_checkpoint and collector CLI reject
    # before dispatch or mkdir.
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_070011',
                    approve='fit', approval_kwargs={'criteria': False})
    dp.execute(root, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: TEST_T0)
    cfg_f = parse_experiment_yaml(root / 'F' / 'experiment.yaml')
    sup_sentinel = MagicMock(side_effect=AssertionError('no collector dispatch'))
    monkeypatch.setattr(reward_pilot, 'supervise_process', sup_sentinel)
    before = _tree_snapshot(root)
    with pytest.raises(e4.DualRateContractError,
                       match="exceeds approved stage 'fit'"):
        reward_pilot.evaluate_checkpoint(cfg_f, 0, 'bc_warmstart.pt')
    assert sup_sentinel.call_count == 0
    assert _tree_snapshot(root) == before
    assert not (root / 'F' / 'eval' / 'bc').exists()

    out_dir = root / 'F' / 'eval' / 'bc'
    make_env_sentinel = MagicMock(side_effect=RuntimeError('collector env sentinel'))
    monkeypatch.setattr(pc.evaluation, 'make_env', make_env_sentinel)
    monkeypatch.setattr(pc, 'official_entry_guard', lambda *a, **k: None)
    monkeypatch.setattr(pc, 'assert_active_solver', lambda *a, **k: None)
    monkeypatch.setattr(
        sys, 'argv',
        ['paired_reward_collector.py', '--experiment',
         str(root / 'F' / 'experiment.yaml'), '--checkpoint',
         str(root / 'F' / 'bc_warmstart.pt'), '--eval-seed', '0',
         '--out-dir', str(out_dir), '--max-steps', '45000',
         '--fixed-speed', '60'])
    with pytest.raises(e4.DualRateContractError,
                       match="exceeds approved stage 'fit'"):
        pc.main()
    assert make_env_sentinel.call_count == 0
    assert not out_dir.exists()
    assert _tree_snapshot(root) == before

    # Stopped at fit without resuming: direct evaluation and collector CLI
    # reject before dispatch/mkdir even when the approval stage permits bc_eval.
    root2 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_070012',
                     approve='bc_eval', approval_kwargs={'criteria': False})
    dp.execute(root2, stop_after='fit', worker=_worker_factory([]),
               clock=lambda: TEST_T0)
    cfg2 = parse_experiment_yaml(root2 / 'F' / 'experiment.yaml')
    called = []

    def fake_supervise(cmd, **kwargs):
        called.append(cmd)
        raise RuntimeError('collector dispatch sentinel')

    monkeypatch.setattr(reward_pilot, 'supervise_process', fake_supervise)
    before_stop = _tree_snapshot(root2)
    with pytest.raises(e4.DualRateContractError,
                       match='missing active dispatch credential'):
        reward_pilot.evaluate_checkpoint(cfg2, 0, 'bc_warmstart.pt')
    assert called == []
    assert not (root2 / 'F' / 'eval' / 'bc').exists()
    assert _tree_snapshot(root2) == before_stop
    monkeypatch.setattr(reward_pilot, 'supervise_process', e4.supervise_process)

    # Actual resume from the fit stop re-binds dispatch and passes through the
    # real evaluate_checkpoint/fake collector path for both arms.
    resume_calls = []
    out2 = dp.execute(
        root2, resume=True, stop_after='bc_eval',
        worker=_worker_factory(resume_calls), clock=lambda: TEST_T0 + 5.0)
    assert out2['stage'] == 'bc_eval' and resume_calls == []
    for arm in DUAL_RATE_ARMS:
        assert (root2 / arm / 'eval' / 'bc.json').is_file()
        assert (root2 / f'eval_verified.{arm}.bc.json').is_file()
    assert (root2 / 'STOPPED_AFTER_bc_eval').is_file()

    # Collector CLI positive path reaches evaluation.make_env only inside a
    # matching collector-scoped dispatch credential + coordinator lock.
    root3 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_070013',
                     approve='bc_eval', approval_kwargs={'criteria': False})
    _write_synthetic_arm(root3, 'F')
    _write_synthetic_arm(root3, 'R')
    (root3 / 'bc_pair_verified.json').write_text(
        json.dumps(e4.verify_dual_rate_bc_group(root3)), encoding='utf-8')
    _write_launch_fixture(root3)
    out_dir3 = root3 / 'F' / 'eval' / 'bc'
    monkeypatch.setattr(pc, 'official_entry_guard', lambda *a, **k: None)
    monkeypatch.setattr(pc, 'assert_active_solver', lambda *a, **k: None)
    monkeypatch.setattr(
        pc.evaluation, 'resolve_policy_environment', lambda *a, **k: None)
    monkeypatch.setattr(
        pc.evaluation, 'resolve_grade_profile', lambda *a, **k: None)
    monkeypatch.setattr(
        pc.evaluation, 'resolve_start_conditions', lambda *a, **k: None)
    monkeypatch.setattr(
        pc.evaluation, 'resolve_decision_interval', lambda *a, **k: 10)
    monkeypatch.setattr(pc, 'source_hashes', lambda: {})
    make_env_sentinel2 = MagicMock(side_effect=RuntimeError('collector env sentinel'))
    monkeypatch.setattr(pc.evaluation, 'make_env', make_env_sentinel2)
    monkeypatch.setattr(
        sys, 'argv',
        ['paired_reward_collector.py', '--experiment',
         str(root3 / 'F' / 'experiment.yaml'), '--checkpoint',
         str(root3 / 'F' / 'bc_warmstart.pt'), '--eval-seed', '0',
         '--out-dir', str(out_dir3), '--max-steps', '45000',
         '--fixed-speed', '60'])
    with _collector_dispatch(root3, arm='F', point='bc', ep=0,
                             checkpoint='bc_warmstart.pt'):
        with pytest.raises(RuntimeError, match='collector env sentinel'):
            pc.main()
    assert make_env_sentinel2.call_count == 1
    assert out_dir3.is_dir()


def test_e4_partial_recovery_rejects_same_and_downgrade_without_writes(
        tmp_path):
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_070021',
                    approve='fit', approval_kwargs={'criteria': False})
    calls = []

    def worker(root_path, arm, stage, log_path):
        calls.append((arm, stage))
        if arm == 'R':
            (Path(root_path) / 'R' / 'bc_slow_data.npz').write_bytes(
                b'partial R evidence')
            raise dp.PairInterrupted('partial R before marker')
        _write_synthetic_arm(root_path, arm)

    with pytest.raises(dp.PairInterrupted):
        dp.execute(root, stop_after='fit', worker=worker,
                   clock=lambda: TEST_T0)
    assert calls == [('F', 'fit'), ('R', 'fit')]
    before = _tree_snapshot(root)
    for target in ('fit', 'collect'):
        with pytest.raises(RuntimeError,
                           match='partial/incomplete.*refusing resume'):
            dp.execute(root, resume=True, stop_after=target,
                       worker=lambda *a: pytest.fail('must not dispatch'),
                       clock=lambda: TEST_T0 + 5.0)
        assert _tree_snapshot(root) == before
    assert (root / 'R' / 'bc_slow_data.npz').read_bytes() == b'partial R evidence'
    assert not (root / 'bc_pair_verified.json').exists()
    assert not (root / 'STOPPED_AFTER_fit').exists()


@pytest.mark.parametrize('mode', ['stop', 'exact', 'over'])
def test_e4_fit_verification_stop_or_timeout_blocks_success_markers(
        tmp_path, mode):
    root = _prepare(tmp_path, f'dual_rate_e_pair_s2_20261221_07003{len(mode) % 10}',
                    approve='fit',
                    approval_kwargs={'criteria': False, 'wall_cap_hours': 1.0})
    now = [TEST_T0]
    true_group = dp.verify_dual_rate_bc_group
    calls = []

    def worker(root_path, arm, stage, log_path):
        calls.append((arm, stage))
        _write_synthetic_arm(root_path, arm)

    def verify(root_path):
        group = true_group(root_path)
        if mode == 'stop':
            (Path(root_path) / 'STOP').write_text('stop during verify\n',
                                                 encoding='utf-8')
        elif mode == 'exact':
            now[0] += 3600.0
        else:
            now[0] += 3601.0
        return group

    expected = (e4.DualRateStopError if mode == 'stop'
                else e4.DualRateTimeoutError)
    match = 'STOP' if mode == 'stop' else 'cumulative wall time cap exceeded'
    with patch.object(dp, 'verify_dual_rate_bc_group', side_effect=verify):
        with pytest.raises(expected, match=match):
            dp.execute(root, stop_after='fit', worker=worker,
                       clock=lambda: now[0])
    assert calls == [('F', 'fit'), ('R', 'fit')]
    assert not (root / 'STOPPED_AFTER_fit').exists()
    assert not (root / 'bc_pair_verified.json').exists()
    assert not (root / 'arm_bc_verified.R.json').exists()
    if mode != 'stop':
        assert (root / 'STOP').is_file()


@pytest.mark.parametrize('mutation', ['flag', 'missing', 'samples'])
def test_e4_pair_marker_must_equal_full_recomputed_group(tmp_path,
                                                         mutation):
    root = _prepare(tmp_path, f'dual_rate_e_pair_s2_20261221_07004{len(mutation) % 10}',
                    approve='fit', approval_kwargs={'criteria': False})
    true_group = dp.verify_dual_rate_bc_group
    calls = []
    saved_mutated = {}

    def worker(root_path, arm, stage, log_path):
        calls.append((arm, stage))
        _write_synthetic_arm(root_path, arm)
        if arm == 'R':
            doc = dict(true_group(root_path))
            if mutation == 'flag':
                doc['slow_weights_bitwise_equal'] = False
            elif mutation == 'missing':
                doc.pop('slow_n_samples')
            else:
                doc['slow_n_samples'] = int(doc['slow_n_samples']) + 1
            path = Path(root_path) / 'bc_pair_verified.json'
            path.write_text(json.dumps(doc), encoding='utf-8')
            saved_mutated['data'] = path.read_bytes()

    with pytest.raises(RuntimeError,
                       match='does not match recomputed full BC group'):
        dp.execute(root, stop_after='fit', worker=worker,
                   clock=lambda: TEST_T0)
    assert calls == [('F', 'fit'), ('R', 'fit')]
    assert not (root / 'STOPPED_AFTER_fit').exists()
    assert not (root / 'arm_bc_verified.R.json').exists()
    assert (root / 'bc_pair_verified.json').read_bytes() == saved_mutated['data']

    # assert_update_stage_allowed also requires the full equality check.
    root2 = _prepare(tmp_path, f'dual_rate_e_pair_s2_20261221_07101{len(mutation) % 10}')
    _write_synthetic_arm(root2, 'F')
    _write_synthetic_arm(root2, 'R')
    doc = dict(e4.verify_dual_rate_bc_group(root2))
    doc['slow_weights_bitwise_equal'] = False
    (root2 / 'bc_pair_verified.json').write_text(json.dumps(doc), encoding='utf-8')
    _write_launch_fixture(root2)
    with pytest.raises(RuntimeError,
                       match='does not match recomputed full BC group'):
        e4.assert_update_stage_allowed(root2)


def test_e4_existing_valid_pair_marker_is_accepted(tmp_path):
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_070051',
                    approve='fit', approval_kwargs={'criteria': False})
    true_group = dp.verify_dual_rate_bc_group
    calls = []

    def worker(root_path, arm, stage, log_path):
        calls.append((arm, stage))
        _write_synthetic_arm(root_path, arm)
        if arm == 'R':
            (Path(root_path) / 'bc_pair_verified.json').write_text(
                json.dumps(true_group(root_path)), encoding='utf-8')

    out = dp.execute(root, stop_after='fit', worker=worker,
                     clock=lambda: TEST_T0)
    assert out['stage'] == 'fit'
    assert calls == [('F', 'fit'), ('R', 'fit')]
    assert (root / 'STOPPED_AFTER_fit').is_file()
    saved = json.loads((root / 'bc_pair_verified.json').read_text(encoding='utf-8'))
    assert saved == e4.verify_dual_rate_bc_group(root)


def test_e4_supervise_and_guard_fail_closed_on_bad_timing_evidence(tmp_path):
    def write_valid(root, created_epoch=None):
        t = time.time() - 10.0 if created_epoch is None else float(created_epoch)
        (root / 'launch_anchor.json').write_text(json.dumps({
            'created_at': dp._now_iso(t), 'created_epoch': t,
            'wall_cap_hours': 1.0, 'wall_cap_s': 3600.0,
            'immutable': True}), encoding='utf-8')

    for kind in ('missing', 'corrupt', 'rollback'):
        root = tmp_path / f'anchor_{kind}'
        root.mkdir()
        if kind == 'corrupt':
            (root / 'launch_anchor.json').write_text('{', encoding='utf-8')
        elif kind == 'rollback':
            write_valid(root, created_epoch=time.time() + 3600.0)
        proc = MagicMock()
        proc.poll.return_value = None
        with patch.object(e4.subprocess, 'Popen', return_value=proc) as popen:
            with pytest.raises(e4.DualRateContractError):
                e4.supervise_process(['stub'], root=root, clock=None,
                                     poll_interval=0)
            assert popen.call_count == 0
        with pytest.raises(e4.DualRateContractError):
            e4.guard_dispatch(root, clock=None)
        assert not (root / 'elapsed_cumulative.json').exists()

    # Anchor lost/corrupted/rolled back while a child is running: terminate
    # process group and fail instead of treating elapsed as infinite.
    for kind in ('delete', 'corrupt', 'rollback'):
        root = tmp_path / f'midrun_{kind}'
        root.mkdir()
        t0 = time.time() - 5.0
        write_valid(root, created_epoch=t0)
        clock_t = [time.time()]

        def poll_side_effect(root=root, kind=kind, t0=t0, clock_t=clock_t):
            if kind == 'delete':
                (root / 'launch_anchor.json').unlink()
            elif kind == 'corrupt':
                (root / 'launch_anchor.json').write_text('{', encoding='utf-8')
            else:
                clock_t[0] = t0 - 5.0
            return None

        proc = MagicMock()
        proc.poll.side_effect = poll_side_effect
        terminate = MagicMock(return_value=7)
        with patch.object(e4.subprocess, 'Popen', return_value=proc), patch.object(
                e4, '_terminate_process_group', terminate):
            with pytest.raises(e4.DualRateContractError,
                               match='terminated process group rc=7'):
                e4.supervise_process(
                    ['stub'], root=root, clock=lambda: clock_t[0],
                    poll_interval=0)
        assert terminate.call_count == 1


def test_e4_fit_marker_incomplete_fields_rejected(tmp_path):
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261221_070061',
                    approve='fit', approval_kwargs={'criteria': False})
    calls = []
    dp.execute(root, stop_after='fit', worker=_worker_factory(calls),
               clock=lambda: TEST_T0)
    marker = root / 'arm_bc_verified.F.json'
    doc = json.loads(marker.read_text(encoding='utf-8'))
    doc.pop('at')
    marker.write_text(json.dumps(doc), encoding='utf-8')
    before = _tree_snapshot(root)
    with pytest.raises(RuntimeError, match='marker fields incomplete'):
        dp.execute(root, resume=True, stop_after='fit',
                   worker=lambda *a: pytest.fail('must not dispatch'),
                   clock=lambda: TEST_T0 + 5.0)
    assert _tree_snapshot(root) == before


def test_e4_dispatch_binding_rejects_wrong_arm_stage_duplicate_and_stale(
        tmp_path, monkeypatch):
    root = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_071001',
        approve='fit', approval_kwargs={'criteria': False})
    _write_launch_fixture(root)
    f_cfg = parse_experiment_yaml(root / 'F' / 'experiment.yaml')
    r_cfg = parse_experiment_yaml(root / 'R' / 'experiment.yaml')
    no_build = MagicMock(side_effect=AssertionError('env build must not run'))
    monkeypatch.setattr(train_runner_module.Registry, 'build', no_build)

    with _active_dispatch(root, kind='worker', arm='F', stage='fit') as rec:
        before = _tree_snapshot(root)
        # fit:F active: R fit CLI and F collect CLI reject before logs/dirs.
        with patch.dict(os.environ, DUAL_RATE_STAGE='fit'), patch.object(
                sys, 'argv', ['run_training.py', '--experiment',
                              str(root / 'R' / 'experiment.yaml')]):
            with pytest.raises(e4.DualRateContractError,
                               match='does not authorize'):
                run_training_cli.main()
        with patch.dict(os.environ, DUAL_RATE_STAGE='collect'), patch.object(
                sys, 'argv', ['run_training.py', '--experiment',
                              str(root / 'F' / 'experiment.yaml')]):
            with pytest.raises(e4.DualRateContractError,
                               match='does not authorize'):
                run_training_cli.main()
        assert _tree_snapshot(root) == before
        assert not (root / 'R' / 'results').exists()
        assert not (root / 'F' / 'results').exists()
        assert no_build.call_count == 0
        # Same process: distinct legal layers pass once; duplicate layer fails.
        with patch.dict(os.environ, DUAL_RATE_STAGE='fit'):
            assert e4.dual_rate_entry_guard(f_cfg, entry='cli') == (
                'fit', True, False)
            assert e4.dual_rate_entry_guard(f_cfg, entry='runner') == (
                'fit', True, False)
            claimed = _tree_snapshot(root)
            with pytest.raises(e4.DualRateContractError,
                               match='duplicate dispatch entry'):
                e4.dual_rate_entry_guard(f_cfg, entry='cli')
            assert _tree_snapshot(root) == claimed
        old_token = rec['token']
    assert not (root / 'dispatch.json').exists()

    # Old token replay against a new R fit dispatch and after dispatch end.
    with _active_dispatch(root, kind='worker', arm='R', stage='fit'):
        with patch.dict(os.environ, {e4.DISPATCH_ENV: old_token,
                                     'DUAL_RATE_STAGE': 'fit'}):
            with pytest.raises(e4.DualRateContractError,
                               match='stale/mismatched dispatch credential'):
                e4.dual_rate_entry_guard(r_cfg, entry='guard')
        with patch.dict(os.environ, DUAL_RATE_STAGE='fit'):
            assert e4.dual_rate_entry_guard(r_cfg, entry='guard') == (
                'fit', True, False)
    with patch.dict(os.environ, {e4.DISPATCH_ENV: old_token,
                                 'DUAL_RATE_STAGE': 'fit'}):
        with pytest.raises(e4.DualRateContractError,
                           match='missing active dispatch credential'):
            e4.dual_rate_entry_guard(r_cfg, entry='guard')

    # Repeated same-arm CLI entry in one process is rejected before new logs.
    with _active_dispatch(root, kind='worker', arm='F', stage='fit'):
        class ReachedRunner:
            def __init__(self, _cfg):
                raise RuntimeError('runner sentinel after legal entry')

        monkeypatch.setattr(run_training_cli, 'TrainRunner', ReachedRunner)
        with patch.dict(os.environ, DUAL_RATE_STAGE='fit'), patch.object(
                sys, 'argv', ['run_training.py', '--experiment',
                              str(root / 'F' / 'experiment.yaml')]):
            with pytest.raises(RuntimeError, match='runner sentinel'):
                run_training_cli.main()
            after_first = _tree_snapshot(root)
            with pytest.raises(e4.DualRateContractError,
                               match='duplicate dispatch entry'):
                run_training_cli.main()
            assert _tree_snapshot(root) == after_first
        assert (root / 'F' / 'results' / 'run.log').is_file()

    # Real parent->child env passing and cross-process duplicate rejection.
    child_root = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_071002',
        approve='fit', approval_kwargs={'criteria': False})
    _write_launch_fixture(child_root)
    captured = {}

    def capture_supervise(cmd, **kwargs):
        captured['cmd'] = list(cmd)
        captured['env'] = dict(kwargs.get('env') or {})
        return 0

    monkeypatch.setattr(dp, 'supervise_process', capture_supervise)
    with _active_dispatch(child_root, kind='worker', arm='F', stage='fit') as rec:
        log_path = child_root / 'F' / 'console_probe.log'
        dp.run_training_stage(child_root, 'F', 'fit', log_path)
        assert captured['env'][e4.DISPATCH_ENV] == rec['token']
        snippet = (
            "import json,sys\n"
            "import src.metadata as m\n"
            "from src.trainer import dual_rate_e4 as e\n"
            "from src.trainer.config_schema import parse_experiment_yaml as p\n"
            f"e._actual_git_head=lambda _r: {FIXTURE_COMMIT!r}\n"
            "e._frozen_git_paths_clean=lambda _r: True\n"
            f"m.git_commit=lambda _r: {FIXTURE_COMMIT!r}\n"
            "cfg=p(sys.argv[1])\n"
            "a=e.dual_rate_entry_guard(cfg, entry='cli')\n"
            "b=e.dual_rate_entry_guard(cfg, entry='runner')\n"
            "print(json.dumps([list(a), list(b)]))\n"
        )
        env = captured['env']
        first = subprocess.run(
            [sys.executable, '-c', snippet,
             str(child_root / 'F' / 'experiment.yaml')],
            capture_output=True, text=True, env=env)
        assert first.returncode == 0, first.stderr
        assert json.loads(first.stdout) == [
            ['fit', True, False], ['fit', True, False]]
        second = subprocess.run(
            [sys.executable, '-c', snippet,
             str(child_root / 'F' / 'experiment.yaml')],
            capture_output=True, text=True, env=env)
        assert second.returncode != 0
        assert 'duplicate dispatch entry rejected' in second.stderr
    assert not (child_root / 'F' / 'results').exists()


def test_e4_dispatch_eval_and_collector_reject_wrong_binding(
        tmp_path, monkeypatch):
    from scripts.probes import paired_reward_collector as pc
    root = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_071003', approve='full')
    _write_synthetic_arm(root, 'F')
    _write_synthetic_arm(root, 'R')
    (root / 'bc_pair_verified.json').write_text(
        json.dumps(e4.verify_dual_rate_bc_group(root)), encoding='utf-8')
    _write_launch_fixture(root)
    f_cfg = parse_experiment_yaml(root / 'F' / 'experiment.yaml')
    sup = MagicMock(side_effect=AssertionError('no collector dispatch'))
    monkeypatch.setattr(reward_pilot, 'supervise_process', sup)
    with _active_dispatch(root, kind='worker', arm='F', stage='fit'):
        before = _tree_snapshot(root)
        with pytest.raises(e4.DualRateContractError,
                           match='does not authorize evaluation'):
            reward_pilot.evaluate_checkpoint(f_cfg, 0, 'bc_warmstart.pt')
        assert sup.call_count == 0
        assert not (root / 'F' / 'eval' / 'bc').exists()
        assert _tree_snapshot(root) == before

    out_dir = root / 'F' / 'eval' / 'bc'
    monkeypatch.setattr(pc.evaluation, 'make_env',
                        MagicMock(side_effect=AssertionError('no env')))
    monkeypatch.setattr(
        sys, 'argv',
        ['paired_reward_collector.py', '--experiment',
         str(root / 'F' / 'experiment.yaml'), '--checkpoint',
         str(root / 'F' / 'bc_warmstart.pt'), '--eval-seed', '0',
         '--out-dir', str(out_dir), '--max-steps', '45000',
         '--fixed-speed', '60'])
    with _active_dispatch(root, kind='eval', arm='R', stage='bc_eval',
                          eval_point='bc', ep=0,
                          checkpoint='bc_warmstart.pt'):
        before = _tree_snapshot(root)
        with pytest.raises(e4.DualRateContractError,
                           match='collector dispatch credential'):
            pc.main()
        assert not out_dir.exists()
        assert _tree_snapshot(root) == before
    assert sup.call_count == 0


def test_e4_runtime_loaded_periodic_eval_and_config_rejections(
        tmp_path, fake_collector, monkeypatch):
    from src.trainer.ckpt_policy import FleetCkptNamer
    root = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_071004', approve='full')
    fit_calls = []
    dp.execute(root, stop_after='fit', worker=_worker_factory(fit_calls),
               clock=lambda: TEST_T0)
    assert fit_calls == [('F', 'fit'), ('R', 'fit')]
    runtime_cfgs = {}
    initial_cfgs = {}
    class Reached(Exception):
        pass

    def worker_update(path, arm, stage, log):
        assert stage == 'update'
        ad = Path(path) / arm
        c = parse_experiment_yaml(ad / 'experiment.yaml')
        args = dp._update_resume_args(ad)
        c.resume = args[1]
        c.resume_weights_only = '--resume-weights-only' in args
        assert c.warm_start is True
        assert 'seed' not in c.env_cfg.get('start_randomization', {})
        initial_cfgs[arm] = copy.deepcopy(c)

        def gate(_p):
            raise Reached('before PPO')

        with patch.object(TrainFleetEnv, 'step',
                          side_effect=AssertionError('no step')), \
             patch('src.trainer.specs.fleet_spec.warm_start_decompose_bc',
                   side_effect=AssertionError('no BC')), \
             patch.object(torch.optim.Adam, 'step',
                          side_effect=AssertionError('no fit')), \
             patch.object(e4, 'assert_update_stage_allowed',
                          side_effect=gate), \
             patch('src.trainer.heartbeat.Heartbeat', MagicMock()):
            with pytest.raises(Reached, match='before PPO'):
                TrainRunner(c).run()
        assert c.warm_start is False
        assert c.env_cfg['start_randomization']['seed'] == c.seed == 2
        assert c._dual_resume_loaded['kind'] == 'dual_resume_load'
        assert c._dual_resume_loaded['source'] == c.resume
        runtime_cfgs[arm] = copy.deepcopy(c)
        _write_update_outputs(path, arm)
        namer = FleetCkptNamer(c, 2)
        files = {}
        for ep in (5, 10, 15, 20):
            fn = namer.periodic_path(ep - 1, c.seed)
            found = dp.checkpoint_for_ep(ad, ep)
            assert found is not None
            if found.name != fn:
                found.rename(ad / fn)
            assert dp.checkpoint_for_ep(ad, ep) is not None
            files[ep] = fn
        for ep, fn in files.items():
            reward_pilot.evaluate_checkpoint(c, ep, fn)

    out = dp.execute(root, resume=True, stop_after='full',
                     worker=worker_update, clock=lambda: TEST_T0 + 5.0)
    assert out['finished'] is True and out['status'] == DRAFT_ONLY
    for arm in DUAL_RATE_ARMS:
        for ep in (5, 10, 15, 20):
            name = f'fixed_ep{ep:02d}'
            e4.verify_dual_rate_eval(root, arm, name, require_marker=True)

    # Negative cases: all reject before any collector dispatch call.
    sup = MagicMock(side_effect=AssertionError('no collector dispatch'))
    monkeypatch.setattr(reward_pilot, 'supervise_process', sup)
    f_runtime = runtime_cfgs['F']
    ep5_name = Path(dp.checkpoint_for_ep(root / 'F', 5)).name
    eppath = root / 'F' / ep5_name

    def rejected(cc, ep, filename, pattern):
        with pytest.raises(Exception, match=pattern):
            reward_pilot.evaluate_checkpoint(cc, ep, filename)
        assert sup.call_count == 0

    cc = copy.deepcopy(f_runtime)
    cc.env_cfg['start_randomization']['seed'] = 3
    rejected(cc, 5, ep5_name, 'seed')
    cc = copy.deepcopy(f_runtime)
    cc.env_cfg['start_randomization'].pop('seed')
    rejected(cc, 5, ep5_name, 'seed')
    cc = copy.deepcopy(initial_cfgs['F'])
    cc.warm_start = False
    rejected(cc, 5, ep5_name, 'without a legal own-arm load')
    cc = copy.deepcopy(f_runtime)
    delattr(cc, '_dual_resume_loaded')
    cc.warm_start = False
    rejected(cc, 5, ep5_name, 'without a legal own-arm load')
    cc = copy.deepcopy(f_runtime)
    cc.warm_start = True
    rejected(cc, 5, ep5_name, 'reopen BC')
    cc = copy.deepcopy(f_runtime)
    cc.env_cfg['max_steps'] = 30000
    rejected(cc, 5, ep5_name, 'frozen design without overrides')

    # Checkpoint/permission rejections need a live (non-FINISHED) tag state.
    neg = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_071006', approve='full')
    _write_synthetic_arm(neg, 'F')
    _write_synthetic_arm(neg, 'R')
    (neg / 'bc_pair_verified.json').write_text(
        json.dumps(e4.verify_dual_rate_bc_group(neg)), encoding='utf-8')
    _write_launch_fixture(neg)
    for arm in DUAL_RATE_ARMS:
        _write_update_outputs(neg, arm)
    f_neg = parse_experiment_yaml(neg / 'F' / 'experiment.yaml')
    r_neg = parse_experiment_yaml(neg / 'R' / 'experiment.yaml')
    ep5_neg_name = Path(dp.checkpoint_for_ep(neg / 'F', 5)).name
    ep5_neg_path = neg / 'F' / ep5_neg_name
    rejected(r_neg, 5, str(ep5_neg_path), 'own arm dir')
    rejected(f_neg, 10, ep5_neg_name, 'does not match ep10')
    ep10_neg_path = Path(dp.checkpoint_for_ep(neg / 'F', 10))
    saved_ep10 = ep10_neg_path.read_bytes()
    try:
        payload = torch.load(ep10_neg_path, map_location='cpu',
                             weights_only=False)
        payload['metadata']['done_ep'] = 15
        torch.save(payload, ep10_neg_path)
        rejected(f_neg, 10, ep10_neg_path.name,
                 'not the completed own-arm ep10')
    finally:
        ep10_neg_path.write_bytes(saved_ep10)
    approval_path = neg / 'owner_approval.json'
    saved_approval = approval_path.read_bytes()
    try:
        _write_approval(neg, stop_after='fit', criteria=False)
        rejected(f_neg, 5, ep5_neg_name, "exceeds approved stage 'fit'")
    finally:
        approval_path.write_bytes(saved_approval)
    assert sup.call_count == 0


def test_e4_finished_update_resume_repairs_fixed_evals_via_dispatch(
        tmp_path, fake_collector, monkeypatch):
    root = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_071005', approve='full')
    calls = []
    dp.execute(root, stop_after='fit', worker=_worker_factory(calls),
               clock=lambda: TEST_T0)
    for arm in DUAL_RATE_ARMS:
        _write_update_outputs(root, arm)
    worker_dispatch = []

    def no_worker(*args, **kwargs):
        worker_dispatch.append((args, kwargs))
        raise AssertionError('completed-update resume must not dispatch worker')

    out = dp.execute(root, resume=True, stop_after='full',
                     worker=no_worker, clock=lambda: TEST_T0 + 10.0)
    assert out['finished'] is True and worker_dispatch == []
    for arm in DUAL_RATE_ARMS:
        assert (root / f'arm_update_verified.{arm}.json').is_file()
        for name in e4.DUAL_RATE_EVAL_POINTS:
            assert (root / arm / 'eval' / f'{name}.json').is_file()
            e4.verify_dual_rate_eval(root, arm, name, require_marker=True)


# ---------------------------------------------------------------------------
# Cross-label BC handoff (fit-stop source -> fresh bc_eval target)
# ---------------------------------------------------------------------------
def _write_handoff_fingerprint(root, **overrides):
    doc = {
        'hostname': 'fixture-host', 'machine': 'x86_64',
        'platform': 'Linux-fixture', 'executable': sys.executable,
        'python': sys.version.split()[0],
        'collected_at': '2026-12-21T00:00:00+08:00',
    }
    doc.update(overrides)
    (Path(root) / 'fingerprint.json').write_text(
        json.dumps(doc), encoding='utf-8')


def _make_fit_stopped_source(tmp_path, tag, *, elapsed_s=0.0,
                             wall_cap_hours=4.0, t0=None):
    root = _prepare(tmp_path, tag, approve='fit',
                    approval_kwargs={'criteria': False,
                                     'wall_cap_hours': float(wall_cap_hours)})
    _write_handoff_fingerprint(root)
    start_t0 = TEST_T0 if t0 is None else float(t0)
    now = [start_t0]

    def clock():
        return now[0]

    def worker(root_path, arm, stage, log_path):
        assert stage == 'fit'
        _write_synthetic_arm(root_path, arm)
        if arm == 'R' and elapsed_s:
            now[0] = start_t0 + float(elapsed_s)

    dp.execute(root, stop_after='fit', worker=worker, clock=clock)
    return root


def _handoff_approval_doc(source, target, *, policy='counted',
                          cumulative_total_hours=4.0,
                          target_wall_cap_hours=2.0,
                          source_stop_epoch=None,
                          artifact_digests=None,
                          source_inputs_sha256=None,
                          target_inputs_sha256=None,
                          source_commit=FIXTURE_COMMIT,
                          handoff_updates=None, approval_updates=None):
    source = Path(source)
    target = Path(target)
    stop_data = json.loads((source / 'stage_stop.json').read_text(
        encoding='utf-8'))
    stop_epoch = e4._iso_utc_epoch(stop_data['stopped_at'],
                                   'fixture source stop')
    if source_stop_epoch is not None:
        stop_epoch = float(source_stop_epoch)
    digests = artifact_digests
    if digests is None:
        digests = {
            arm: {name: _sha(source / arm / name)
                  for name in e4.handoff_artifact_names(arm)}
            for arm in DUAL_RATE_ARMS
        }
    if source_inputs_sha256 is None:
        source_inputs_sha256 = e4.canonical_json_sha256(json.loads(
            (source / 'inputs.json').read_text(encoding='utf-8')))
    if target_inputs_sha256 is None:
        target_inputs_sha256 = e4.canonical_json_sha256(json.loads(
            (target / 'inputs.json').read_text(encoding='utf-8')))
    handoff = {
        'source_tag': source.name,
        'source_commit': source_commit,
        'source_inputs_sha256': source_inputs_sha256,
        'target_inputs_sha256': target_inputs_sha256,
        'source_stop_sha256': _sha(source / 'stage_stop.json'),
        'source_anchor_sha256': _sha(source / 'launch_anchor.json'),
        'source_stop_epoch': stop_epoch,
        'artifact_digests': digests,
        'cumulative_total_hours': float(cumulative_total_hours),
        'inter_stage_wait_policy': policy,
    }
    if handoff_updates:
        handoff.update(handoff_updates)
    doc = {
        'owner_approved': True,
        'criteria_approved': False,
        'scope': 'synthetic handoff fixture',
        'tag': target.name,
        'arms': list(DUAL_RATE_ARMS),
        'approved_commit': FIXTURE_COMMIT,
        'stop_after': 'bc_eval',
        'wall_cap_hours': float(target_wall_cap_hours),
        'handoff': handoff,
    }
    if approval_updates:
        doc.update(approval_updates)
    return doc


def _write_handoff_approval(target, doc):
    (Path(target) / 'owner_approval.json').write_text(
        json.dumps(doc), encoding='utf-8')


def _make_handoff_target(tmp_path, source, tag, **approval_kwargs):
    target = _prepare(tmp_path, tag, write_approval=False)
    _write_handoff_fingerprint(target)
    doc = _handoff_approval_doc(source, target, **approval_kwargs)
    _write_handoff_approval(target, doc)
    return target


def _setup_ok_collector(tmp_path, monkeypatch):
    control = tmp_path / 'ok_control.json'
    control.write_text(json.dumps({'mode': 'ok'}), encoding='utf-8')
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', str(control))


def _install_unified_collector_guard(monkeypatch, epoch):
    """Run the real collector authorization in a fake collector child.

    The child reads the same controlled epoch as the coordinator and evaluator
    instead of mixing the system clock with the test simulated clock.
    """
    original_supervise = reward_pilot.supervise_process
    fake = Path(reward_pilot.COLLECTOR).resolve()
    guard = r'''
import os, runpy, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
import src.metadata as metadata_mod
from src.trainer import dual_rate_e4 as e4_mod
e4_mod._actual_git_head = lambda _root: __FIXTURE_COMMIT__
e4_mod._frozen_git_paths_clean = lambda _root: True
metadata_mod.git_commit = lambda _root: __FIXTURE_COMMIT__
from src.trainer import reward_pilot as rp_mod
from src.trainer.dual_rate_e4 import validate_dual_evaluation_authorization
target = sys.argv[1]
args = sys.argv[2:]
rp_mod.COLLECTOR = Path(target)
def val(flag):
    return args[args.index(flag) + 1]
validate_dual_evaluation_authorization(
    experiment=val('--experiment'), checkpoint=val('--checkpoint'),
    out_dir=val('--out-dir'),
    clock=lambda: float(os.environ['UNIFIED_TEST_EPOCH']),
    dispatch_role='collector')
sys.argv = [target] + args
runpy.run_path(target, run_name='__main__')
'''.replace('__FIXTURE_COMMIT__', repr(FIXTURE_COMMIT))

    def wrapper(cmd, **kwargs):
        cmd = list(cmd)
        assert Path(cmd[1]).resolve() == fake
        env = dict(kwargs.get('env') or os.environ)
        env['UNIFIED_TEST_EPOCH'] = str(float(epoch()))
        kwargs = dict(kwargs, env=env)
        return original_supervise(
            [cmd[0], '-c', guard, str(fake), *cmd[2:]], **kwargs)

    monkeypatch.setattr(reward_pilot, 'supervise_process', wrapper)


def _tree_hashes(root):
    root = Path(root)
    return {p.relative_to(root).as_posix(): _sha(p)
            for p in sorted(root.rglob('*')) if p.is_file()}


def test_e4_handoff_copy_and_bc_eval_enters_collector_once(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)
    source = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160001')
    target = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160002')
    source_before = _tree_hashes(source)
    eval_calls = []

    def evaluator(cfg, ep, filename):
        eval_calls.append((Path(cfg.checkpoint_dir).name, ep, filename))
        return reward_pilot.evaluate_checkpoint(cfg, ep, filename)

    def no_worker(*args, **kwargs):
        raise AssertionError('handoff target must never dispatch collect/fit')

    t_start = TEST_T0 + 30.0
    out = dp.execute(target, stop_after='bc_eval', worker=no_worker,
                     evaluator=evaluator, clock=lambda: t_start)
    assert out['stage'] == 'bc_eval'
    assert eval_calls == [('F', 0, 'bc_warmstart.pt'),
                          ('R', 0, 'bc_warmstart.pt')]
    assert _tree_hashes(source) == source_before
    assert (target / 'handoff_verified.json').is_file()
    assert (target / 'bc_pair_verified.json').is_file()
    for arm in DUAL_RATE_ARMS:
        assert (target / f'arm_bc_verified.{arm}.json').is_file()
        e4.validate_bc_arm_marker(target, arm)
        assert (target / arm / 'eval' / 'bc.json').is_file()
        assert (target / f'bc_evaluated.{arm}.json').is_file()
        assert (target / f'eval_verified.{arm}.bc.json').is_file()
        for name in e4.handoff_artifact_names(arm):
            assert _sha(target / arm / name) == _sha(source / arm / name)
    assert not (target / 'STOPPED_AFTER_fit').exists()
    assert not (target / 'arm_collect_done.F.json').exists()
    assert (target / 'STOPPED_AFTER_bc_eval').is_file()
    assert not (target / 'FAILED').exists()
    assert not (target / 'FINISHED').exists()
    assert json.loads((target / 'stage_stop.json').read_text())['stage'] \
        == 'bc_eval'
    info = e4.validate_stage_authorization(target, 'bc_eval')['handoff']
    receipt = e4.validate_handoff_receipt(target, info)
    assert receipt['target_tag'] == target.name
    assert receipt['source_tag'] == source.name
    anchor = json.loads((target / 'launch_anchor.json').read_text())
    eff = anchor['handoff']['effective_wall_cap_s']
    assert eff == pytest.approx(2 * 3600.0)
    assert anchor['handoff']['limited_by'] == 'stage'
    assert abs(anchor['handoff']['source_elapsed_s']) < 1e-3
    assert anchor['handoff']['inter_stage_wait_s'] == pytest.approx(30.0)
    elapsed = json.loads((target / 'elapsed_cumulative.json').read_text())
    assert elapsed['cap_s'] == pytest.approx(2 * 3600.0)


def test_e4_handoff_timing_policy_min_cap_and_exhaustion(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)
    base_t0 = time.time() - 5000.0
    source = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160010', elapsed_s=3600.0,
        wall_cap_hours=4.0, t0=base_t0)
    # source stop is at base+3600; cumulative total 1.5h => 5400s.
    counted = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160011',
        cumulative_total_hours=1.5, target_wall_cap_hours=2.0,
        policy='counted')
    excluded = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160012',
        cumulative_total_hours=1.5, target_wall_cap_hours=2.0,
        policy='excluded_authorized_review')

    def evaluator(cfg, ep, filename):
        return reward_pilot.evaluate_checkpoint(cfg, ep, filename)

    def no_worker(*args, **kwargs):
        raise AssertionError('no worker in handoff')

    t_start = base_t0 + 3600.0 + 600.0
    dp.execute(counted, stop_after='bc_eval', worker=no_worker,
               evaluator=evaluator, clock=lambda: t_start)
    anchor_c = json.loads((counted / 'launch_anchor.json').read_text())
    assert anchor_c['handoff']['inter_stage_wait_s'] == pytest.approx(600.0)
    assert anchor_c['handoff']['effective_wall_cap_s'] == pytest.approx(1200.0)
    assert anchor_c['handoff']['limited_by'] == 'cumulative'

    dp.execute(excluded, stop_after='bc_eval', worker=no_worker,
               evaluator=evaluator, clock=lambda: t_start)
    anchor_e = json.loads((excluded / 'launch_anchor.json').read_text())
    assert anchor_e['handoff']['inter_stage_wait_s'] == pytest.approx(600.0)
    assert anchor_e['handoff']['effective_wall_cap_s'] == pytest.approx(1800.0)
    assert anchor_e['handoff']['inter_stage_wait_policy'] == \
        'excluded_authorized_review'

    # Resume beyond effective cumulative cap writes STOP/TIMEOUT, anchor stays.
    anchor_sha = _sha(counted / 'launch_anchor.json')
    receipt_sha = _sha(counted / 'handoff_verified.json')
    with pytest.raises(e4.DualRateTimeoutError,
                       match='cumulative wall time cap exceeded'):
        dp.execute(counted, resume=True, stop_after='bc_eval',
                   worker=no_worker, evaluator=evaluator,
                   clock=lambda: t_start + 1200.0)
    assert (counted / 'STOP').is_file()
    assert _sha(counted / 'launch_anchor.json') == anchor_sha
    assert _sha(counted / 'handoff_verified.json') == receipt_sha
    paid = json.loads((counted / 'elapsed_cumulative.json').read_text())
    assert paid['cap_s'] == pytest.approx(1200.0)
    assert paid['exceeded'] is True

    # Budget already consumed by source elapsed: fresh rejection read-only.
    exhausted = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160013',
        cumulative_total_hours=1.0, target_wall_cap_hours=2.0,
        policy='counted')
    before = _tree_hashes(exhausted)
    with pytest.raises(e4.DualRateTimeoutError,
                       match='budget exhausted'):
        dp.execute(exhausted, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: t_start)
    assert _tree_hashes(exhausted) == before
    assert not (exhausted / 'FAILED').exists()


def test_e4_handoff_resume_after_eval_interrupt_no_reimport(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)
    source = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160020')
    target = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160021')
    source_before = _tree_hashes(source)
    calls = []
    interrupted = {'done': False}

    def first_eval(cfg, ep, filename):
        arm = Path(cfg.checkpoint_dir).name
        calls.append((arm, ep, filename))
        if arm == 'R' and not interrupted['done']:
            interrupted['done'] = True
            raise dp.PairInterrupted('fixture interrupt in R BC eval')
        return reward_pilot.evaluate_checkpoint(cfg, ep, filename)

    def no_worker(*args, **kwargs):
        raise AssertionError('no worker in handoff')

    t_start = TEST_T0 + 30.0
    now = [t_start]
    _install_unified_collector_guard(monkeypatch, lambda: now[0])
    with pytest.raises(dp.PairInterrupted):
        dp.execute(target, stop_after='bc_eval', worker=no_worker,
                   evaluator=first_eval, clock=lambda: now[0])
    assert calls == [('F', 0, 'bc_warmstart.pt'),
                     ('R', 0, 'bc_warmstart.pt')]
    assert (target / 'handoff_verified.json').is_file()
    assert (target / 'INTERRUPTED').is_file()
    assert not (target / 'FAILED').exists()
    assert (target / 'F' / 'eval' / 'bc.json').is_file()
    assert not (target / 'R' / 'eval' / 'bc.json').exists()
    assert not (target / 'STOPPED_AFTER_bc_eval').exists()
    anchor_sha = _sha(target / 'launch_anchor.json')
    receipt_sha = _sha(target / 'handoff_verified.json')
    f_eval_sha = _sha(target / 'F' / 'eval' / 'bc.json')
    target_artifacts = {
        f'{arm}/{name}': _sha(target / arm / name)
        for arm in DUAL_RATE_ARMS
        for name in e4.handoff_artifact_names(arm)
    }

    def no_copy(*args, **kwargs):
        raise AssertionError('resume must not re-import handoff artifacts')

    monkeypatch.setattr(dp, '_copy_handoff_file', no_copy)
    resume_calls = []

    def second_eval(cfg, ep, filename):
        arm = Path(cfg.checkpoint_dir).name
        resume_calls.append((arm, ep, filename))
        return reward_pilot.evaluate_checkpoint(cfg, ep, filename)

    now[0] = t_start + 60.0
    out = dp.execute(target, resume=True, stop_after='bc_eval',
                     worker=no_worker, evaluator=second_eval,
                     clock=lambda: now[0])
    assert out['stage'] == 'bc_eval'
    assert json.loads((target / 'elapsed_cumulative.json').read_text(
        encoding='utf-8'))['elapsed_s'] == pytest.approx(60.0)
    assert resume_calls == [('R', 0, 'bc_warmstart.pt')]
    assert (target / 'R' / 'eval' / 'bc.json').is_file()
    assert (target / 'STOPPED_AFTER_bc_eval').is_file()
    assert not (target / 'INTERRUPTED').exists()
    assert not (target / 'FAILED').exists()
    assert _sha(target / 'launch_anchor.json') == anchor_sha
    assert _sha(target / 'handoff_verified.json') == receipt_sha
    assert _sha(target / 'F' / 'eval' / 'bc.json') == f_eval_sha
    assert {k: _sha(target / k) for k in target_artifacts} == target_artifacts
    assert _tree_hashes(source) == source_before


def test_e4_handoff_rejects_fake_stop_source_tamper_and_missing_files(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)

    def evaluator(cfg, ep, filename):
        raise AssertionError('rejected handoff must not evaluate')

    def no_worker(*args, **kwargs):
        raise AssertionError('rejected handoff must not dispatch worker')

    # Fake stop stage with matching approval digest still rejected.
    source_a = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160030')
    target_a = _make_handoff_target(
        tmp_path, source_a, 'dual_rate_e_pair_s2_20261221_160031')
    stop_path = source_a / 'stage_stop.json'
    stop_doc = json.loads(stop_path.read_text(encoding='utf-8'))
    stop_doc['stage'] = 'bc_eval'
    stop_path.write_text(json.dumps(stop_doc), encoding='utf-8')
    _write_handoff_approval(
        target_a, _handoff_approval_doc(source_a, target_a))
    before_a = _tree_hashes(target_a)
    with pytest.raises(e4.DualRateContractError,
                       match='stage_stop must be a fit stop'):
        dp.execute(target_a, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: TEST_T0 + 10.0)
    assert _tree_hashes(target_a) == before_a
    assert not (target_a / 'FAILED').exists()

    # Source artifact changed after approval is rejected.
    source_b = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160032')
    target_b = _make_handoff_target(
        tmp_path, source_b, 'dual_rate_e_pair_s2_20261221_160033')
    (source_b / 'F' / 'bc_warmstart.pt').write_bytes(b'changed weight bytes')
    before_b = _tree_hashes(target_b)
    with pytest.raises(e4.DualRateContractError, match='handoff source'):
        dp.execute(target_b, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: TEST_T0 + 10.0)
    assert _tree_hashes(target_b) == before_b
    assert not (target_b / 'started').exists()

    # Missing required source artifact is rejected without target writes.
    source_c = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160034')
    target_c = _make_handoff_target(
        tmp_path, source_c, 'dual_rate_e_pair_s2_20261221_160035')
    (source_c / 'R' / 'bc_slow_data.npz').unlink()
    before_c = _tree_hashes(target_c)
    with pytest.raises((e4.DualRateContractError, RuntimeError)):
        dp.execute(target_c, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: TEST_T0 + 10.0)
    assert _tree_hashes(target_c) == before_c
    assert not (target_c / 'FAILED').exists()


def test_e4_handoff_rejects_config_drift_dir_alias_and_preplaced(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)

    def evaluator(cfg, ep, filename):
        raise AssertionError('rejected handoff must not evaluate')

    def no_worker(*args, **kwargs):
        raise AssertionError('rejected handoff must not dispatch worker')

    # Config drift with consistent inputs/approval still rejected.
    source_a = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160040')
    target_a = _make_handoff_target(
        tmp_path, source_a, 'dual_rate_e_pair_s2_20261221_160041')
    cfg_path = target_a / 'F' / 'experiment.yaml'
    raw = yaml.safe_load(cfg_path.read_text(encoding='utf-8'))
    raw['seed'] = 3
    cfg_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding='utf-8')
    (target_a / 'inputs.json').write_text(
        json.dumps(e4.collected_input_hashes(target_a)), encoding='utf-8')
    _write_handoff_approval(
        target_a, _handoff_approval_doc(source_a, target_a))
    before_a = _tree_hashes(target_a)
    with pytest.raises(e4.DualRateContractError,
                       match='frozen config invalid'):
        dp.execute(target_a, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: TEST_T0 + 10.0)
    assert _tree_hashes(target_a) == before_a
    assert not (target_a / 'FAILED').exists()

    # Directory alias (F symlink to source F) rejected before writes.
    source_b = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160042')
    target_b = _make_handoff_target(
        tmp_path, source_b, 'dual_rate_e_pair_s2_20261221_160043')
    backup_f = tmp_path / 'F_alias_backup'
    (target_b / 'F').rename(backup_f)
    os.symlink(source_b / 'F', target_b / 'F', target_is_directory=True)
    (target_b / 'inputs.json').write_text(
        json.dumps(e4.collected_input_hashes(target_b)), encoding='utf-8')
    _write_handoff_approval(
        target_b, _handoff_approval_doc(source_b, target_b))
    source_before_b = _tree_hashes(source_b)
    with pytest.raises(e4.DualRateContractError,
                       match='symlink|alias|directory'):
        dp.execute(target_b, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: TEST_T0 + 10.0)
    assert not (target_b / 'started').exists()
    assert not (target_b / 'FAILED').exists()
    assert _tree_hashes(source_b) == source_before_b

    # Pre-placed/partial target artifact rejected with zero writes.
    source_c = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160044')
    target_c = _make_handoff_target(
        tmp_path, source_c, 'dual_rate_e_pair_s2_20261221_160045')
    pre = target_c / 'F' / 'bc_slow_data.npz'
    pre.write_bytes(b'preplaced partial copy')
    before_c = _tree_hashes(target_c)
    with pytest.raises((e4.DualRateContractError, RuntimeError),
                       match='not clean|existing'):
        dp.execute(target_c, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: TEST_T0 + 10.0)
    assert _tree_hashes(target_c) == before_c
    assert not (target_c / 'FAILED').exists()


def test_e4_handoff_rejects_missing_fields_stage_and_downgrade(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)
    source = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160050')

    def evaluator(cfg, ep, filename):
        raise AssertionError('rejected handoff must not evaluate')

    def no_worker(*args, **kwargs):
        raise AssertionError('rejected handoff must not dispatch worker')

    # Missing timing policy / cumulative total and unknown policy reject.
    for suffix, kwargs, needle in (
            ('160051', {'handoff_updates': {'_delete': 'inter_stage_wait_policy'}},
             'missing/extra'),
            ('160052', {'handoff_updates': {'_delete': 'cumulative_total_hours'}},
             'missing/extra'),
            ('160053', {'policy': 'free_for_all'}, 'inter_stage_wait_policy')):
        target = _make_handoff_target(
            tmp_path, source, f'dual_rate_e_pair_s2_20261221_{suffix}',
            **{})
        doc = _handoff_approval_doc(source, target, **{
            k: v for k, v in kwargs.items() if k != 'handoff_updates'})
        for key in (kwargs.get('handoff_updates') or {}):
            if key == '_delete':
                doc['handoff'].pop(
                    kwargs['handoff_updates'][key], None)
        _write_handoff_approval(target, doc)
        before = _tree_hashes(target)
        with pytest.raises(e4.DualRateContractError, match=needle):
            dp.execute(target, stop_after='bc_eval', worker=no_worker,
                       evaluator=evaluator, clock=lambda: TEST_T0 + 10.0)
        assert _tree_hashes(target) == before
        assert not (target / 'FAILED').exists()

    # Wrong approval stage (full/fit) rejected; target stage only bc_eval.
    for suffix, stage in (('160054', 'full'), ('160055', 'fit')):
        target = _make_handoff_target(
            tmp_path, source, f'dual_rate_e_pair_s2_20261221_{suffix}',
            approval_updates={'stop_after': stage})
        before = _tree_hashes(target)
        with pytest.raises(e4.DualRateContractError,
                           match='bc_eval|handoff target approval'):
            dp.execute(target, stop_after=stage, worker=no_worker,
                       evaluator=evaluator, clock=lambda: TEST_T0 + 10.0)
        assert _tree_hashes(target) == before

    # Valid handoff approval executed with lower stage is rejected.
    target = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160056')
    before = _tree_hashes(target)
    with pytest.raises(e4.DualRateContractError,
                       match='handoff target only authorizes bc_eval'):
        dp.execute(target, stop_after='fit', worker=no_worker,
                   evaluator=evaluator, clock=lambda: TEST_T0 + 10.0)
    assert _tree_hashes(target) == before
    assert not (target / 'started').exists()


def test_e4_handoff_source_timeout_and_clock_rollback(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)

    def evaluator(cfg, ep, filename):
        raise AssertionError('rejected handoff must not evaluate')

    def no_worker(*args, **kwargs):
        raise AssertionError('rejected handoff must not dispatch worker')

    # Source stop beyond source approved cap is rejected as timeout.
    source_a = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160060',
        wall_cap_hours=2.0)
    target_a = _make_handoff_target(
        tmp_path, source_a, 'dual_rate_e_pair_s2_20261221_160061')
    anchor = json.loads((source_a / 'launch_anchor.json').read_text(
        encoding='utf-8'))
    late = float(anchor['created_epoch']) + 2.0 * 3600.0 + 1.0
    stop = json.loads((source_a / 'stage_stop.json').read_text(
        encoding='utf-8'))
    stop['stopped_at'] = dp._now_iso(late)
    (source_a / 'stage_stop.json').write_text(
        json.dumps(stop), encoding='utf-8')
    _write_handoff_approval(
        target_a, _handoff_approval_doc(source_a, target_a))
    before_a = _tree_hashes(target_a)
    with pytest.raises(e4.DualRateTimeoutError,
                       match='source fit stop reached/exceeded'):
        dp.execute(target_a, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: late + 10.0)
    assert _tree_hashes(target_a) == before_a
    assert not (target_a / 'FAILED').exists()

    # Target clock before source stop is a rollback rejection.
    source_b = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160062', elapsed_s=3600.0)
    target_b = _make_handoff_target(
        tmp_path, source_b, 'dual_rate_e_pair_s2_20261221_160063')
    before_b = _tree_hashes(target_b)
    with pytest.raises(e4.DualRateContractError,
                       match='precedes source fit stop|rollback'):
        dp.execute(target_b, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator,
                   clock=lambda: TEST_T0 + 1800.0)
    assert _tree_hashes(target_b) == before_b
    assert not (target_b / 'started').exists()


def test_e4_handoff_partial_copy_preserves_site_and_no_auto_retry(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)
    source = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160070')
    target = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160071')
    source_before = _tree_hashes(source)
    original_copy = dp._copy_handoff_file
    state = {'calls': 0}

    def flaky_copy(src, dst, expected_sha):
        state['calls'] += 1
        if state['calls'] >= 3:
            raise RuntimeError('fixture partial copy failure')
        return original_copy(src, dst, expected_sha)

    monkeypatch.setattr(dp, '_copy_handoff_file', flaky_copy)
    eval_calls = []

    def evaluator(cfg, ep, filename):
        eval_calls.append((cfg, ep, filename))
        raise AssertionError('partial import must not evaluate')

    def no_worker(*args, **kwargs):
        raise AssertionError('partial import must not dispatch worker')

    with pytest.raises(RuntimeError, match='partial copy failure'):
        dp.execute(target, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: TEST_T0 + 20.0)
    assert eval_calls == []
    assert state['calls'] == 3
    assert (target / 'FAILED').is_file()
    assert not (target / 'handoff_verified.json').exists()
    assert not (target / 'bc_pair_verified.json').exists()
    for arm in DUAL_RATE_ARMS:
        assert not (target / f'arm_bc_verified.{arm}.json').exists()
        assert not (target / arm / 'eval').exists()
    copied = [p for p in target.rglob('*')
              if p.is_file() and p.relative_to(target).as_posix().startswith(
                  ('F/', 'R/')) and p.name != 'experiment.yaml'
              and not p.name.startswith('.')]
    assert len(copied) == 2
    assert _tree_hashes(source) == source_before
    before_resume = _tree_hashes(target)

    def must_not_copy(*args, **kwargs):
        raise AssertionError('FAILED handoff must not retry copy')

    monkeypatch.setattr(dp, '_copy_handoff_file', must_not_copy)
    with pytest.raises(RuntimeError, match='refusing resume after FAILED'):
        dp.execute(target, resume=True, stop_after='bc_eval',
                   worker=no_worker, evaluator=evaluator,
                   clock=lambda: TEST_T0 + 30.0)
    assert _tree_hashes(target) == before_resume


def test_e4_handoff_direct_eval_requires_target_receipt(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)
    source = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160080')
    target = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160081')

    def evaluator(cfg, ep, filename):
        return reward_pilot.evaluate_checkpoint(cfg, ep, filename)

    dp.execute(target, stop_after='bc_eval', worker=lambda *a, **k: None,
               evaluator=evaluator, clock=lambda: TEST_T0 + 30.0)
    receipt = target / 'handoff_verified.json'
    receipt.unlink()
    before = _tree_hashes(target)
    with pytest.raises(e4.DualRateContractError,
                       match='missing handoff_verified.json'):
        reward_pilot.evaluate_checkpoint(
            parse_experiment_yaml(target / 'F' / 'experiment.yaml'), 0,
            'bc_warmstart.pt')
    assert _tree_hashes(target) == before


def test_e4_handoff_machine_fingerprint_mismatch_rejected(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)
    source = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160090')
    target = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160091')
    fp_path = target / 'fingerprint.json'
    fp = json.loads(fp_path.read_text(encoding='utf-8'))
    fp['hostname'] = 'different-machine'
    fp_path.write_text(json.dumps(fp), encoding='utf-8')
    before = _tree_hashes(target)
    with pytest.raises(e4.DualRateContractError,
                       match='machine/environment fingerprint mismatch'):
        dp.execute(target, stop_after='bc_eval', worker=lambda *a, **k: None,
                   evaluator=lambda *a, **k: None,
                   clock=lambda: TEST_T0 + 10.0)
    assert _tree_hashes(target) == before
    assert not (target / 'FAILED').exists()


def test_e4_handoff_copy_time_counts_and_blocks_partial_import(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)
    source = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_160092')
    target = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_160093',
        target_wall_cap_hours=10.0 / 3600.0, cumulative_total_hours=1.0,
        policy='counted')
    source_before = _tree_hashes(source)
    original_copy = dp._copy_handoff_file
    now = [TEST_T0 + 5.0]

    def slow_first_copy(src, dst, expected_sha):
        result = original_copy(src, dst, expected_sha)
        now[0] += 11.0
        return result

    monkeypatch.setattr(dp, '_copy_handoff_file', slow_first_copy)
    eval_calls = []

    def evaluator(cfg, ep, filename):
        eval_calls.append((cfg, ep, filename))
        raise AssertionError('timeout during copy must not evaluate')

    def no_worker(*args, **kwargs):
        raise AssertionError('timeout during copy must not dispatch worker')

    with pytest.raises(e4.DualRateTimeoutError,
                       match='cumulative wall time cap exceeded'):
        dp.execute(target, stop_after='bc_eval', worker=no_worker,
                   evaluator=evaluator, clock=lambda: now[0])
    assert eval_calls == []
    assert (target / 'FAILED').is_file()
    assert (target / 'STOP').is_file()
    assert not (target / 'handoff_verified.json').exists()
    assert not (target / 'bc_pair_verified.json').exists()
    assert not (target / 'F' / 'eval').exists()
    assert _tree_hashes(source) == source_before
    elapsed = json.loads((target / 'elapsed_cumulative.json').read_text(
        encoding='utf-8'))
    assert elapsed['exceeded'] is True
    assert elapsed['cap_s'] == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# Recovery/source-integrity blocker closure
# ---------------------------------------------------------------------------
_SOURCE_TAG = 'dual_rate_e_pair_s2_20261221_180001'
_TARGET_TAG = 'dual_rate_e_pair_s2_20261221_180002'


def _no_dispatch(*args, **kwargs):
    raise AssertionError('rejected handoff must not dispatch worker')


def _reject_evaluator(calls):
    def evaluator(cfg, ep, filename):
        calls.append((Path(cfg.checkpoint_dir).name, ep, filename))
        raise AssertionError('rejected handoff must not evaluate')
    return evaluator


def _make_interrupted_handoff(tmp_path, suffix):
    source = _make_fit_stopped_source(
        tmp_path, f'dual_rate_e_pair_s2_20261221_1810{suffix}')
    target = _make_handoff_target(
        tmp_path, source, f'dual_rate_e_pair_s2_20261221_1820{suffix}')
    calls = []

    def evaluator(cfg, ep, filename):
        calls.append((Path(cfg.checkpoint_dir).name, ep, filename))
        raise dp.PairInterrupted('initial handoff eval interrupt')

    with pytest.raises(dp.PairInterrupted):
        dp.execute(target, stop_after='bc_eval', worker=_no_dispatch,
                   evaluator=evaluator, clock=lambda: TEST_T0)
    assert calls == [('F', 0, 'bc_warmstart.pt')]
    assert (target / 'handoff_verified.json').is_file()
    return source, target


@pytest.mark.parametrize('case', [
    'missing_gate', 'missing_elapsed', 'exceeded_true', 'elapsed_at_cap',
    'wrong_tag', 'wrong_anchor', 'wrong_cap', 'stop_before_last_rebound',
    'update_history_json',
])
def test_e4_handoff_source_integrity_rejects_before_dispatch(
        tmp_path, case):
    source = _make_fit_stopped_source(
        tmp_path, _SOURCE_TAG, elapsed_s=5.0)
    target = _make_handoff_target(tmp_path, source, _TARGET_TAG)
    anchor = json.loads((source / 'launch_anchor.json').read_text(
        encoding='utf-8'))
    anchor_epoch = float(anchor['created_epoch'])
    elapsed_path = source / 'elapsed_cumulative.json'
    elapsed_doc = json.loads(elapsed_path.read_text(encoding='utf-8'))
    if case == 'missing_gate':
        (source / 'gate.ok').unlink()
        needle = 'gate.ok'
    elif case == 'missing_elapsed':
        elapsed_path.unlink()
        needle = 'missing elapsed_cumulative'
    elif case == 'exceeded_true':
        elapsed_doc.update({
            'now_epoch': anchor_epoch + float(elapsed_doc['cap_s']),
            'elapsed_s': float(elapsed_doc['cap_s']),
            'exceeded': True,
        })
        elapsed_path.write_text(json.dumps(elapsed_doc), encoding='utf-8')
        needle = 'last cumulative timing reached/exceeded|exceeded'
    elif case == 'elapsed_at_cap':
        elapsed_doc.update({
            'now_epoch': anchor_epoch + float(elapsed_doc['cap_s']),
            'elapsed_s': float(elapsed_doc['cap_s']),
            'exceeded': False,
        })
        elapsed_path.write_text(json.dumps(elapsed_doc), encoding='utf-8')
        needle = 'exceeded/cap inconsistent'
    elif case == 'wrong_tag':
        elapsed_doc['tag'] = 'dual_rate_e_pair_s2_20260101_000000'
        elapsed_path.write_text(json.dumps(elapsed_doc), encoding='utf-8')
        needle = 'elapsed_cumulative.json tag mismatch'
    elif case == 'wrong_anchor':
        elapsed_doc['anchor_created_epoch'] = anchor_epoch + 1.0
        elapsed_path.write_text(json.dumps(elapsed_doc), encoding='utf-8')
        needle = 'anchor_created_epoch differs'
    elif case == 'wrong_cap':
        elapsed_doc['cap_s'] = float(elapsed_doc['cap_s']) + 10.0
        elapsed_path.write_text(json.dumps(elapsed_doc), encoding='utf-8')
        needle = 'cap_s differs'
    elif case == 'stop_before_last_rebound':
        stop_path = source / 'stage_stop.json'
        stop_doc = json.loads(stop_path.read_text(encoding='utf-8'))
        stop_doc['stopped_at'] = dp._now_iso(anchor_epoch + 2.0)
        stop_path.write_text(json.dumps(stop_doc), encoding='utf-8')
        # Re-bind the source stop digest/epoch in the target approval.
        _write_handoff_approval(
            target, _handoff_approval_doc(source, target))
        needle = 'precedes last cumulative timing check'
    else:
        results = source / 'F' / 'results'
        results.mkdir(parents=True, exist_ok=True)
        (results / 'train_history_fleet_seed2.json').write_text(
            json.dumps({'episode': 1}), encoding='utf-8')
        needle = 'update history traces'
    source_before = _tree_hashes(source)
    target_before = _tree_hashes(target)
    eval_calls = []
    expected = (e4.DualRateTimeoutError if case == 'exceeded_true'
                else e4.DualRateContractError)
    with pytest.raises(expected, match=needle):
        dp.execute(target, stop_after='bc_eval', worker=_no_dispatch,
                   evaluator=_reject_evaluator(eval_calls),
                   clock=lambda: TEST_T0 + 30.0)
    assert eval_calls == []
    assert _tree_hashes(target) == target_before
    assert _tree_hashes(source) == source_before
    assert not (target / 'started').exists()
    assert not (target / 'FAILED').exists()


def test_e4_handoff_source_elapsed_uses_fit_stop_not_last_check(tmp_path):
    source = _make_fit_stopped_source(
        tmp_path, _SOURCE_TAG, elapsed_s=5.0)
    anchor = json.loads((source / 'launch_anchor.json').read_text(
        encoding='utf-8'))
    anchor_epoch = float(anchor['created_epoch'])
    elapsed_path = source / 'elapsed_cumulative.json'
    doc = json.loads(elapsed_path.read_text(encoding='utf-8'))
    # Last timing check is slightly earlier than the formal fit stop.
    doc['now_epoch'] = anchor_epoch + 4.0
    doc['elapsed_s'] = 4.0
    elapsed_path.write_text(json.dumps(doc), encoding='utf-8')
    target = _make_handoff_target(tmp_path, source, _TARGET_TAG)
    info = e4.validate_stage_authorization(target, 'bc_eval')['handoff']
    assert info['source_elapsed_s'] == pytest.approx(5.0)
    assert info['source_elapsed_s'] > doc['elapsed_s']


@pytest.mark.parametrize('case', [
    'rewind_120_to_10', 'hardlink_R', 'conflict_full_marker',
    'orphan_marker', 'missing_marker',
])
def test_e4_handoff_recovery_rejects_before_timing_or_dispatch(
        tmp_path, case):
    suffix = f'{sum(map(ord, case)) % 100:02d}'
    source, target = _make_interrupted_handoff(tmp_path, suffix)
    state = {'clock': TEST_T0}
    if case == 'rewind_120_to_10':
        # A valid resume at +120 records the elapsed timing, then a later
        # request at +10 (still after launch) must not rewind it.
        with pytest.raises(dp.PairInterrupted):
            dp.execute(
                target, resume=True, stop_after='bc_eval',
                worker=_no_dispatch,
                evaluator=lambda cfg, ep, fn: (
                    (_ for _ in ()).throw(dp.PairInterrupted('valid +120'))),
                clock=lambda: state['clock'] + 120.0)
        recorded = json.loads((target / 'elapsed_cumulative.json').read_text(
            encoding='utf-8'))
        assert recorded['elapsed_s'] == pytest.approx(120.0)
        attempt_clock = state['clock'] + 10.0
        needle = 'rollback'
    elif case == 'hardlink_R':
        path = target / 'R' / 'bc_warmstart.pt'
        path.unlink()
        os.link(source / 'R' / 'bc_warmstart.pt', path)
        assert os.path.samefile(path, source / 'R' / 'bc_warmstart.pt')
        attempt_clock = state['clock'] + 130.0
        needle = 'hardlink|independent copy'
    elif case == 'conflict_full_marker':
        (target / 'stage_stop.json').write_text(json.dumps({
            'tag': target.name, 'stage': 'bc_eval',
            'stopped_at': dp._now_iso(TEST_T0 + 1.0),
            'scope': 'intentional stage stop; resume with mode=resume',
            'detail': 'conflict fixture'}), encoding='utf-8')
        (target / 'STOPPED_AFTER_full').write_text(
            'stage stop requested\n', encoding='utf-8')
        attempt_clock = state['clock'] + 135.0
        needle = 'conflicting stage stop markers|conflicting.*stop'
    elif case == 'orphan_marker':
        (target / 'STOPPED_AFTER_full').write_text(
            'stage stop requested\n', encoding='utf-8')
        attempt_clock = state['clock'] + 136.0
        needle = 'incomplete/conflicting stage stop state'
    else:
        (target / 'stage_stop.json').write_text(json.dumps({
            'tag': target.name, 'stage': 'bc_eval',
            'stopped_at': dp._now_iso(TEST_T0 + 1.0),
            'scope': 'intentional stage stop; resume with mode=resume',
            'detail': 'missing marker fixture'}), encoding='utf-8')
        attempt_clock = state['clock'] + 137.0
        needle = 'incomplete/conflicting stage stop markers'
    before = _tree_hashes(target)
    source_before = _tree_hashes(source)
    eval_calls = []
    with pytest.raises(e4.DualRateContractError, match=needle):
        dp.execute(target, resume=True, stop_after='bc_eval',
                   worker=_no_dispatch,
                   evaluator=_reject_evaluator(eval_calls),
                   clock=lambda: attempt_clock)
    assert eval_calls == []
    assert _tree_hashes(target) == before
    assert _tree_hashes(source) == source_before
    if case == 'rewind_120_to_10':
        elapsed = json.loads((target / 'elapsed_cumulative.json').read_text(
            encoding='utf-8'))
        assert elapsed['elapsed_s'] == pytest.approx(120.0)
    assert not (target / 'FAILED').exists()


@pytest.mark.parametrize('case', ['hardlink_R', 'rollback_elapsed'])
def test_e4_handoff_eval_entry_checks_independence_and_elapsed(
        tmp_path, fake_collector, monkeypatch, case):
    _setup_ok_collector(tmp_path, monkeypatch)
    suffix = f'{sum(map(ord, case)) % 100:02d}'
    source = _make_fit_stopped_source(
        tmp_path, f'dual_rate_e_pair_s2_20261221_1830{suffix}')
    target = _make_handoff_target(
        tmp_path, source, f'dual_rate_e_pair_s2_20261221_1840{suffix}')
    dp.execute(
        target, stop_after='bc_eval', worker=_no_dispatch,
        evaluator=lambda cfg, ep, fn: reward_pilot.evaluate_checkpoint(
            cfg, ep, fn),
        clock=lambda: TEST_T0)
    assert (target / 'handoff_verified.json').is_file()
    assert (target / 'STOPPED_AFTER_bc_eval').is_file()
    assert not (target / 'INTERRUPTED').exists()
    if case == 'hardlink_R':
        path = target / 'R' / 'bc_warmstart.pt'
        path.unlink()
        os.link(source / 'R' / 'bc_warmstart.pt', path)
        check_clock = TEST_T0 + 130.0
        needle = 'hardlink|independent copy'
    else:
        anchor = json.loads((target / 'launch_anchor.json').read_text(
            encoding='utf-8'))
        anchor_epoch = float(anchor['created_epoch'])
        elapsed_path = target / 'elapsed_cumulative.json'
        doc = json.loads(elapsed_path.read_text(encoding='utf-8'))
        doc['now_epoch'] = anchor_epoch + 120.0
        doc['elapsed_s'] = 120.0
        doc['exceeded'] = False
        elapsed_path.write_text(json.dumps(doc), encoding='utf-8')
        check_clock = TEST_T0 + 10.0
        needle = 'rollback'
    cfg = parse_experiment_yaml(target / 'R' / 'experiment.yaml')
    before = _tree_hashes(target)
    with pytest.raises(e4.DualRateContractError, match=needle):
        e4.validate_dual_evaluation_authorization(
            cfg=cfg, ep=0, checkpoint=target / 'R' / 'bc_warmstart.pt',
            out_dir=target / 'R' / 'eval' / 'bc', clock=lambda: check_clock)
    assert _tree_hashes(target) == before


# ---------------------------------------------------------------------------
# Runtime cumulative timing: shared monotonic watermark and unified clocks
# ---------------------------------------------------------------------------
def _timing_anchor(root, t0, *, cap_s=3600.0):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / 'launch_anchor.json').write_text(json.dumps({
        'tag': root.name,
        'created_at': dp._now_iso(t0),
        'created_epoch': float(t0),
        'wall_cap_hours': float(cap_s) / 3600.0,
        'wall_cap_s': float(cap_s),
        'immutable': True,
    }), encoding='utf-8')
    return root


def test_e4_shared_timing_writeback_and_direct_entry_reject_rollback(
        tmp_path):
    t0 = TEST_T0
    root = _timing_anchor(tmp_path / 'timing_shared', t0)
    elapsed_path = root / 'elapsed_cumulative.json'
    # First legal ledger write (no prior record).
    assert not elapsed_path.exists()
    first = e4.check_cumulative_timeout(root, clock=lambda: t0 + 10.0)
    assert first['elapsed_s'] == pytest.approx(10.0)
    saved = elapsed_path.read_bytes()
    # A clock after the anchor but earlier than the persisted reading is a
    # rollback: reject before overwrite, never lower the stored value.
    with pytest.raises(e4.DualRateContractError, match='rollback'):
        e4.check_cumulative_timeout(root, clock=lambda: t0 + 5.0)
    assert elapsed_path.read_bytes() == saved
    with pytest.raises(e4.DualRateContractError, match='rollback'):
        e4.guard_dispatch(root, clock=lambda: t0 + 4.0)
    assert elapsed_path.read_bytes() == saved
    assert not (root / 'STOP').exists()
    # Direct-entry wall clock (clock=None) also validates the watermark.
    direct = _make_real_like_root(
        tmp_path, 'dual_rate_e_pair_s2_20261221_190201', approve='fit',
        approval_kwargs={'criteria': False, 'wall_cap_hours': 1.0})
    _write_handoff_fingerprint(direct)
    _write_launch_fixture(direct, created_epoch=t0, wall_cap_hours=1.0)
    auth = e4.validate_stage_authorization(direct, 'fit')
    e4.check_cumulative_timeout(direct, clock=lambda: t0 + 10.0)
    direct_saved = (direct / 'elapsed_cumulative.json').read_bytes()
    with _unified_clock(lambda: t0 + 5.0):
        with pytest.raises(e4.DualRateContractError, match='rollback'):
            e4.validate_launch_credentials(direct, auth)
    assert (direct / 'elapsed_cumulative.json').read_bytes() == direct_saved
    # Normal advance and genuine cap breach still write the timeout receipt.
    later = e4.check_cumulative_timeout(root, clock=lambda: t0 + 20.0)
    assert later['elapsed_s'] == pytest.approx(20.0)
    with pytest.raises(e4.DualRateTimeoutError,
                       match='cumulative wall time cap exceeded'):
        e4.check_cumulative_timeout(root, clock=lambda: t0 + 3600.0)
    assert (root / 'STOP').is_file()
    final = json.loads(elapsed_path.read_text(encoding='utf-8'))
    assert final['elapsed_s'] == pytest.approx(3600.0)
    assert final['exceeded'] is True


def test_e4_supervise_rollback_reclaims_child_and_preserves_watermark(tmp_path):
    t0 = TEST_T0
    root = _timing_anchor(tmp_path / 'timing_supervise', t0)
    e4.check_cumulative_timeout(root, clock=lambda: t0 + 10.0)
    elapsed_path = root / 'elapsed_cumulative.json'
    saved = elapsed_path.read_bytes()
    # Pre-spawn rollback after the anchor relative to persisted elapsed.
    with patch.object(e4.subprocess, 'Popen') as popen:
        with pytest.raises(e4.DualRateContractError, match='rollback'):
            e4.supervise_process(
                ['stub'], root=root, clock=lambda: t0 + 5.0,
                poll_interval=0)
        assert popen.call_count == 0
    assert elapsed_path.read_bytes() == saved
    assert not (root / 'STOP').exists()
    # Mid-child rollback (still after anchor) terminates and reaps the child.
    proc = MagicMock()
    proc.poll.return_value = None
    clock_t = [t0 + 10.0]

    def popen_and_rewind(*args, **kwargs):
        clock_t[0] = t0 + 5.0
        return proc

    terminate = MagicMock(return_value=7)
    with patch.object(e4.subprocess, 'Popen',
                      side_effect=popen_and_rewind), patch.object(
            e4, '_terminate_process_group', terminate):
        with pytest.raises(
                e4.DualRateContractError,
                match='rolled back during child.*terminated process group rc=7'):
            e4.supervise_process(
                ['stub'], root=root, clock=lambda: clock_t[0],
                poll_interval=0)
    assert terminate.call_count == 1
    assert elapsed_path.read_bytes() == saved
    assert not (root / 'STOP').exists()


def test_e4_timing_ledger_cross_process_no_false_rollback(tmp_path):
    root = _timing_anchor(tmp_path / 'timing_cross_process',
                          time.time() - 30.0, cap_s=3600.0)
    e4.check_cumulative_timeout(root)
    project = Path(__file__).resolve().parents[1]
    child_code = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from src.trainer import dual_rate_e4 as e4\n"
        "root = Path(sys.argv[1])\n"
        "for _ in range(120):\n"
        "    e4.check_cumulative_timeout(root)\n"
        "    e4.timing_ledger_guard(root)\n"
        "    time.sleep(0.0005)\n"
    )
    before = sorted(p.name for p in root.iterdir())
    proc = subprocess.Popen(
        [sys.executable, '-c', child_code, str(root)],
        cwd=str(project), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True)
    try:
        for _ in range(140):
            e4.timing_ledger_guard(root)
            e4.check_cumulative_timeout(root)
            time.sleep(0.0005)
        stdout, stderr = proc.communicate(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
    assert proc.returncode == 0, f'{stdout}\n{stderr}'
    assert sorted(p.name for p in root.iterdir()) == before
    elapsed_path = root / 'elapsed_cumulative.json'
    doc = json.loads(elapsed_path.read_text(encoding='utf-8'))
    anchor = json.loads((root / 'launch_anchor.json').read_text(encoding='utf-8'))
    assert doc['elapsed_s'] == pytest.approx(
        doc['now_epoch'] - anchor['created_epoch'], abs=1e-3)


def _run_clock_fit(tmp_path, tag, end_s):
    root = _prepare(tmp_path, tag, approve='fit',
                    approval_kwargs={'criteria': False,
                                     'wall_cap_hours': 1.0})
    _write_handoff_fingerprint(root)
    t0 = TEST_T0
    now = [t0]
    calls = []

    def worker(root_path, arm, stage, log_path):
        calls.append((arm, stage, float(now[0] - t0)))
        if arm == 'F':
            now[0] = t0 + 120.0
        else:
            now[0] = t0 + float(end_s)
        _write_synthetic_arm(root_path, arm)

    return root, calls, now, t0, worker


def test_e4_runtime_fit_rollback_at_R_return_no_success_stop(tmp_path):
    root, calls, now, t0, worker = _run_clock_fit(
        tmp_path, 'dual_rate_e_pair_s2_20261221_190101', 10.0)
    with pytest.raises(e4.DualRateContractError, match='rollback'):
        dp.execute(root, stop_after='fit', worker=worker,
                   clock=lambda: now[0])
    assert calls == [('F', 'fit', 0.0), ('R', 'fit', 120.0)]
    elapsed = json.loads((root / 'elapsed_cumulative.json').read_text(
        encoding='utf-8'))
    assert elapsed['elapsed_s'] == pytest.approx(120.0)
    assert elapsed['now_epoch'] == pytest.approx(t0 + 120.0)
    assert (root / 'arm_bc_verified.F.json').is_file()
    assert not (root / 'arm_bc_verified.R.json').exists()
    assert not (root / 'bc_pair_verified.json').exists()
    assert not (root / 'stage_stop.json').exists()
    assert not (root / 'STOPPED_AFTER_fit').exists()
    assert (root / 'FAILED').is_file()
    assert not (root / 'STOP').exists()


def test_e4_runtime_fit_normal_180_charges_formal_stop(tmp_path):
    root, calls, now, t0, worker = _run_clock_fit(
        tmp_path, 'dual_rate_e_pair_s2_20261221_190102', 180.0)
    out = dp.execute(root, stop_after='fit', worker=worker,
                     clock=lambda: now[0])
    assert out['stage'] == 'fit'
    assert calls == [('F', 'fit', 0.0), ('R', 'fit', 120.0)]
    elapsed = json.loads((root / 'elapsed_cumulative.json').read_text(
        encoding='utf-8'))
    assert elapsed['elapsed_s'] == pytest.approx(180.0)
    assert elapsed['now_epoch'] == pytest.approx(t0 + 180.0)
    assert elapsed['exceeded'] is False
    assert (root / 'STOPPED_AFTER_fit').is_file()
    stop = json.loads((root / 'stage_stop.json').read_text(encoding='utf-8'))
    stop_epoch = e4._iso_utc_epoch(stop['stopped_at'], 'fit stop')
    assert stop_epoch == pytest.approx(t0 + 180.0)
    f_marker = json.loads((root / 'arm_bc_verified.F.json').read_text(
        encoding='utf-8'))
    assert e4._iso_utc_epoch(f_marker['at'], 'F marker') == pytest.approx(
        t0 + 120.0)
    target = _make_handoff_target(
        tmp_path, root, 'dual_rate_e_pair_s2_20261221_190103',
        policy='excluded_authorized_review', cumulative_total_hours=1.0,
        target_wall_cap_hours=0.5)
    info = e4.validate_stage_authorization(target, 'bc_eval')['handoff']
    assert info['source_elapsed_s'] == pytest.approx(180.0)


def test_e4_handoff_runtime_rollback_after_F_eval_stops_before_R(
        tmp_path, fake_collector, monkeypatch):
    _setup_ok_collector(tmp_path, monkeypatch)
    source = _make_fit_stopped_source(
        tmp_path, 'dual_rate_e_pair_s2_20261221_190111')
    target = _make_handoff_target(
        tmp_path, source, 'dual_rate_e_pair_s2_20261221_190112')
    source_before = _tree_hashes(source)
    t_start = TEST_T0 + 30.0
    now = [t_start]
    _install_unified_collector_guard(monkeypatch, lambda: now[0])
    seen = []

    def evaluator(cfg, ep, filename):
        arm = Path(cfg.checkpoint_dir).name
        seen.append((arm, float(now[0] - t_start)))
        if len(seen) == 1:
            raise dp.PairInterrupted('pause before first F evaluation')
        result = reward_pilot.evaluate_checkpoint(cfg, ep, filename)
        if arm == 'F':
            prior = json.loads((target / 'elapsed_cumulative.json').read_text(
                encoding='utf-8'))
            assert prior['elapsed_s'] == pytest.approx(120.0)
            now[0] = t_start + 10.0
        return result

    with pytest.raises(dp.PairInterrupted):
        dp.execute(target, stop_after='bc_eval', worker=_no_dispatch,
                   evaluator=evaluator, clock=lambda: now[0])
    assert seen == [('F', 0.0)]
    assert (target / 'handoff_verified.json').is_file()
    assert (target / 'INTERRUPTED').is_file()
    immutable = [target / 'handoff_verified.json',
                 target / 'launch_anchor.json']
    immutable += [target / arm / name for arm in DUAL_RATE_ARMS
                  for name in e4.handoff_artifact_names(arm)]
    before = {p.relative_to(target).as_posix(): _sha(p) for p in immutable}
    now[0] = t_start + 120.0

    def no_copy(*args, **kwargs):
        raise AssertionError('resume must not re-import handoff artifacts')

    monkeypatch.setattr(dp, '_copy_handoff_file', no_copy)
    with pytest.raises(e4.DualRateContractError, match='rollback'):
        dp.execute(target, resume=True, stop_after='bc_eval',
                   worker=_no_dispatch, evaluator=evaluator,
                   clock=lambda: now[0])
    assert seen == [('F', 0.0), ('F', 120.0)]
    elapsed = json.loads((target / 'elapsed_cumulative.json').read_text(
        encoding='utf-8'))
    assert elapsed['elapsed_s'] == pytest.approx(120.0)
    assert (target / 'F' / 'eval' / 'bc.json').is_file()
    assert not (target / 'R' / 'eval').exists()
    assert not (target / 'STOPPED_AFTER_bc_eval').exists()
    assert not (target / 'stage_stop.json').exists()
    assert (target / 'FAILED').is_file()
    assert not (target / 'STOP').exists()
    assert {p.relative_to(target).as_posix(): _sha(p)
            for p in immutable} == before
    assert _tree_hashes(source) == source_before


# ---------------------------------------------------------------------------
# Windows scheduled-task/outer-hidden-launch stubs (no real task registration)
_STUB_VBS = r'''Option Explicit
Dim fso, sh, tag, mode, stopAfter, markerDir, sleepMs, rc, f, waitFile, loops
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
If WScript.Arguments.Count <> 3 Then WScript.Quit 2
tag = WScript.Arguments(0)
mode = WScript.Arguments(1)
stopAfter = WScript.Arguments(2)
markerDir = sh.Environment("PROCESS")("DR_TEST_MARKER_DIR")
If markerDir = "" Then WScript.Quit 3
sleepMs = CLng(sh.Environment("PROCESS")("DR_TEST_SLEEP_MS"))
If sleepMs < 0 Then sleepMs = 0
rc = CInt(sh.Environment("PROCESS")("DR_TEST_RC"))
waitFile = sh.Environment("PROCESS")("DR_TEST_WAIT_FILE")
Set f = fso.CreateTextFile(markerDir & "\started.txt", True)
f.WriteLine tag & "|" & mode & "|" & stopAfter
f.Close
If waitFile <> "" Then
    loops = 0
    Do While Not fso.FileExists(waitFile) And loops < 1200
        WScript.Sleep 50
        loops = loops + 1
    Loop
End If
If sleepMs > 0 Then WScript.Sleep sleepMs
Set f = fso.CreateTextFile(markerDir & "\finished.txt", True)
f.WriteLine CStr(rc)
f.Close
WScript.Quit rc
'''

_PS_HARNESS = r"""$ErrorActionPreference = 'Stop'
$global:StubTaskExists = ($env:STUB_TASK_EXISTS -eq '1')
function Get-ScheduledTask {
    param([string]$TaskName)
    if ($global:StubTaskExists) {
        return [pscustomobject]@{
            TaskName = $TaskName
            Settings = [pscustomobject]@{ MultipleInstances = 'IgnoreNew' }
            Triggers = @()
        }
    }
    return $null
}
function New-ScheduledTaskSettingsSet {
    param([switch]$AllowStartIfOnBatteries, [switch]$DontStopIfGoingOnBatteries,
          [switch]$StartWhenAvailable, [int]$RestartCount, [TimeSpan]$RestartInterval,
          [string]$MultipleInstances, [TimeSpan]$ExecutionTimeLimit)
    return [pscustomobject]@{ MultipleInstances = $MultipleInstances; RestartCount = $RestartCount }
}
function New-ScheduledTaskPrincipal {
    param([string]$UserId, [string]$LogonType)
    return [pscustomobject]@{ UserId = $UserId; LogonType = $LogonType }
}
function New-ScheduledTaskAction {
    param([string]$Execute, [string]$Argument)
    return [pscustomobject]@{ Execute = $Execute; Arguments = $Argument }
}
function Register-ScheduledTask {
    param([string]$TaskName, $Settings, $Principal, $Action)
    $doc = [pscustomobject]@{ verb = 'register'; task = $TaskName; execute = $Action.Execute; arguments = $Action.Arguments }
    [IO.File]::WriteAllText($env:STUB_ACTION_FILE, ($doc | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding($false)))
    return [pscustomobject]@{ TaskName = $TaskName }
}
function Set-ScheduledTask {
    param([string]$TaskName, $Action)
    $doc = [pscustomobject]@{ verb = 'set'; task = $TaskName; execute = $Action.Execute; arguments = $Action.Arguments }
    [IO.File]::WriteAllText($env:STUB_ACTION_FILE, ($doc | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding($false)))
    return [pscustomobject]@{ TaskName = $TaskName }
}
function Start-ScheduledTask {
    param([string]$TaskName)
    if ($env:STUB_START_FILE) {
        [IO.File]::WriteAllText($env:STUB_START_FILE, $TaskName, (New-Object System.Text.UTF8Encoding($false)))
    }
}
function Get-CimInstance { param($Filter) return $null }
$cmdArgs = @{}
if ($env:STUB_TAG) { $cmdArgs['Tag'] = $env:STUB_TAG }
if ($env:STUB_MODE) { $cmdArgs['Mode'] = $env:STUB_MODE }
if ($env:STUB_STOP) { $cmdArgs['StopAfter'] = $env:STUB_STOP }
if ($env:STUB_LAUNCH_APPROVED -eq '1') { $cmdArgs['LaunchApproved'] = $true }
& $env:STUB_PS1 @cmdArgs
exit $LASTEXITCODE
"""

_PS_BATCH_HARNESS = _PS_HARNESS.split('$cmdArgs = @{}')[0] + r"""
$jobs = Get-Content -LiteralPath $args[0] -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($job in @($jobs)) {
    $env:STUB_PS1 = [string]$job.ps1
    $env:STUB_TAG = [string]$job.tag
    $env:STUB_MODE = [string]$job.mode
    $env:STUB_ACTION_FILE = [string]$job.action_file
    $env:STUB_START_FILE = [string]$job.start_file
    $env:STUB_TASK_EXISTS = if ($job.task_exists) { '1' } else { '0' }
    $env:STUB_LAUNCH_APPROVED = if ($job.launch_approved) { '1' } else { '0' }
    if ($job.stop) { $env:STUB_STOP = [string]$job.stop }
    else { Remove-Item Env:STUB_STOP -ErrorAction SilentlyContinue }
    $global:StubTaskExists = [bool]$job.task_exists
    $cmdArgs = @{}
    $cmdArgs['Tag'] = [string]$job.tag
    $cmdArgs['Mode'] = [string]$job.mode
    if ($job.stop) { $cmdArgs['StopAfter'] = [string]$job.stop }
    if ($job.launch_approved) { $cmdArgs['LaunchApproved'] = $true }
    $out = & $env:STUB_PS1 @cmdArgs 2>&1 | Out-String
    $code = $LASTEXITCODE
    $text = "RC=$code`n$out"
    [IO.File]::WriteAllText([string]$job.log_file, $text, (New-Object System.Text.UTF8Encoding($false)))
}
"""

_RUN_ACTION_PS1 = r"""$ErrorActionPreference = 'Stop'
$action = Get-Content -LiteralPath $env:TEST_ACTION_FILE -Raw -Encoding UTF8 | ConvertFrom-Json
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$p = [System.Diagnostics.Process]::Start($action.execute, $action.arguments)
$p.WaitForExit()
$sw.Stop()
$line = 'OUTER_RC=' + $p.ExitCode + ' OUTER_S=' + $sw.Elapsed.TotalSeconds.ToString('0.000')
Write-Output $line
exit $p.ExitCode
"""


def _ps_tool(name):
    found = shutil.which(name)
    if found:
        return found
    if os.name == 'nt':
        return shutil.which(name.replace('.exe', ''))
    return None


def _ps_temp_base():
    ps = _ps_tool('powershell.exe')
    wscript = _ps_tool('wscript.exe')
    if not (ps and wscript):
        pytest.skip('Windows PowerShell/WScript interop not available')
    if os.name == 'nt':
        base = Path(tempfile.mkdtemp(prefix='dual_rate_ps_wrap_'))
        return base, str(base)
    wslpath = _ps_tool('wslpath')
    if not wslpath:
        pytest.skip('wslpath unavailable')
    out = subprocess.run(
        [ps, '-NoProfile', '-Command', '[IO.Path]::GetTempPath()'],
        capture_output=True, text=True, timeout=20, check=True)
    win_temp = out.stdout.strip().replace('\r', '').replace('\n', '')
    uni = subprocess.run([wslpath, '-u', win_temp], capture_output=True,
                         text=True, timeout=20, check=True).stdout.strip()
    base = Path(uni) / ('dual_rate_ps_wrap_' + uuid.uuid4().hex[:8] + ' spaces')
    base.mkdir(parents=True, exist_ok=False)
    win = subprocess.run([wslpath, '-w', str(base)], capture_output=True,
                         text=True, timeout=20, check=True).stdout.strip()
    return base, win


def _win_for(win_base, local_base, local_path):
    rel = Path(local_path).relative_to(Path(local_base)).parts
    sep = '\\' if '\\' in str(win_base) else '/'
    return sep.join([str(win_base).rstrip('\\/')] + [str(x) for x in rel])


def _win_env(extra):
    env = os.environ.copy()
    env.update(extra)
    if os.name != 'nt':
        current = [x for x in env.get('WSLENV', '').split(':') if x]
        names = [x.split('/')[0] for x in current]
        for key in extra:
            if key not in names and key != 'WSLENV':
                current.append(key)
                names.append(key)
        env['WSLENV'] = ':'.join(current)
    return env


def _ps_project(base, win_base):
    project = Path(__file__).resolve().parents[1]
    proj_dir = base / 'project with spaces'
    scripts = proj_dir / 'scripts' / 'local'
    scripts.mkdir(parents=True)
    shutil.copyfile(project / 'scripts/local/dual_rate_pair.ps1',
                    scripts / 'dual_rate_pair.ps1')
    shutil.copyfile(project / 'scripts/local/hidden_task.vbs',
                    scripts / 'hidden_task.vbs')
    (scripts / 'dual_rate_pair.vbs').write_text(_STUB_VBS, encoding='ascii')
    subprocess.run(['git', '-C', str(proj_dir), 'init', '-q'], check=True)
    subprocess.run(['git', '-C', str(proj_dir), 'config', 'core.autocrlf', 'false'],
                   check=True)
    subprocess.run(['git', '-C', str(proj_dir), 'config', 'user.email',
                    'fixture@example.invalid'], check=True)
    subprocess.run(['git', '-C', str(proj_dir), 'config', 'user.name',
                    'fixture'], check=True)
    subprocess.run(['git', '-C', str(proj_dir), 'add', 'scripts'], check=True)
    subprocess.run(['git', '-C', str(proj_dir), 'commit', '-q', '-m', 'fixture'],
                   check=True)
    head = subprocess.run(['git', '-C', str(proj_dir), 'rev-parse', 'HEAD'],
                          capture_output=True, text=True, check=True).stdout.strip()
    harness = base / 'task_stub_harness.ps1'
    harness.write_text(_PS_HARNESS, encoding='ascii')
    batch = base / 'task_batch_harness.ps1'
    batch.write_text(_PS_BATCH_HARNESS, encoding='ascii')
    runner = base / 'run_action.ps1'
    runner.write_text(_RUN_ACTION_PS1, encoding='ascii')
    return {
        'base': base,
        'win_base': win_base,
        'local_proj': proj_dir,
        'win_proj': _win_for(win_base, base, proj_dir),
        'ps1': scripts / 'dual_rate_pair.ps1',
        'win_ps1': _win_for(win_base, base, scripts / 'dual_rate_pair.ps1'),
        'harness_win': _win_for(win_base, base, harness),
        'batch_harness_win': _win_for(win_base, base, batch),
        'runner_win': _win_for(win_base, base, runner),
        'head': head,
    }


def _ps_fixture(project, tag, *, launch_state=False):
    base = project['base']
    win_base = project['win_base']
    root = project['local_proj'] / 'outputs' / 'checkpoints' / 'formation_10kt_1plus108' / tag
    root.mkdir(parents=True)
    (root / 'inputs.json').write_text('{}\n', encoding='utf-8')
    (root / 'gate.ok').write_text('ok\n', encoding='utf-8')
    approval = {
        'owner_approved': True, 'tag': tag, 'arms': ['F', 'R'],
        'approved_commit': project['head'], 'stop_after': 'full',
        'wall_cap_hours': 4.0,
    }
    (root / 'owner_approval.json').write_text(json.dumps(approval), encoding='utf-8')
    (root / 'criteria.json').write_text(
        json.dumps({'approved': True, 'status': 'APPROVED',
                    'tag': tag, 'arms': ['F', 'R'],
                    'absolute_gate': {'approved': True}},
                   separators=(',', ':')),
        encoding='utf-8')
    (root / 'prepared.json').write_text(
        json.dumps({'tag': tag, 'synthetic_acceptance': True,
                    'preflight_skipped': True}), encoding='utf-8')
    (root / 'fingerprint.json').write_text('{}\n', encoding='utf-8')
    (root / 'synthetic_acceptance.json').write_text('{}\n', encoding='utf-8')
    for arm in 'FR':
        (root / arm).mkdir()
        (root / arm / 'experiment.yaml').write_text('{}\n', encoding='utf-8')
    if launch_state:
        created = time.time() - 2.0
        (root / 'started').write_text('12345\n', encoding='utf-8')
        (root / 'launched').write_text(dp._now_iso(created) + '\n', encoding='utf-8')
        (root / 'launch_anchor.json').write_text(json.dumps({
            'tag': tag, 'created_epoch': created,
            'created_at': dp._now_iso(created),
            'wall_cap_hours': 4.0, 'wall_cap_s': 14400.0,
            'approved_commit': project['head'], 'approved_stop_after': 'full',
            'arms': ['F', 'R'], 'deployment_root': project['win_proj'],
        }), encoding='utf-8')
    return {
        'local': root,
        'win': _win_for(win_base, base, root),
    }


def _state_base(project):
    return (project['local_proj'] / 'outputs' / 'checkpoints' /
            'formation_10kt_1plus108' / '.dual_rate_launch_state')


def _deployment_key(project):
    norm = project['win_proj'].replace('/', '\\').rstrip('\\').lower()
    return hashlib.sha256(norm.encode('utf-8')).hexdigest()[:16]


def _state_tag_dir(project, tag):
    return _state_base(project) / _deployment_key(project) / tag


def _attempt_dir(project, tag, attempt):
    return _state_tag_dir(project, tag) / 'attempts' / attempt


def _receipt_path(project, tag, attempt):
    return _attempt_dir(project, tag, attempt) / 'receipt.json'


def _claim_path(project, tag, attempt):
    return _attempt_dir(project, tag, attempt) / 'claim.json'


def _grant_path(project, tag, attempt):
    return _state_tag_dir(project, tag) / 'dispatches' / f'{attempt}.json'


def _active_lock_path(project, tag):
    return _state_tag_dir(project, tag) / 'active.lock'


def _launch_state_files(project, tag):
    tag_dir = _state_tag_dir(project, tag)
    if not tag_dir.exists():
        return []
    return sorted(p for p in tag_dir.rglob('*') if p.is_file())


def _run_ps_stub(project, fixture, tag, mode, stop, *, task_exists=False,
                 launch_approved=False):
    base = project['base']
    action_local = base / f'action_{uuid.uuid4().hex}.json'
    start_local = base / f'start_{uuid.uuid4().hex}.txt'
    extra = {
        'STUB_PS1': project['win_ps1'],
        'STUB_TAG': tag,
        'STUB_MODE': mode,
        'STUB_TASK_EXISTS': '1' if task_exists else '0',
        'STUB_LAUNCH_APPROVED': '1' if launch_approved else '0',
        'STUB_ACTION_FILE': _win_for(project['win_base'], base, action_local),
        'STUB_START_FILE': _win_for(project['win_base'], base, start_local),
    }
    if stop is not None:
        extra['STUB_STOP'] = stop
    env = _win_env(extra)
    result = subprocess.run(
        [_ps_tool('powershell.exe'), '-NoProfile', '-ExecutionPolicy', 'Bypass',
         '-File', project['harness_win']],
        env=env, capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=30)
    action = (json.loads(action_local.read_text(encoding='utf-8'))
              if action_local.is_file() else None)
    return result, action, action_local, start_local.exists()


def _run_outer_action(project, action_file_local, *, sleep_ms=0, rc=0,
                      wait_file_local=None):
    base = project['base']
    marker = base / f'marker_{uuid.uuid4().hex}'
    marker.mkdir()
    extra = {
        'TEST_ACTION_FILE': _win_for(project['win_base'], base, action_file_local),
        'DR_TEST_MARKER_DIR': _win_for(project['win_base'], base, marker),
        'DR_TEST_SLEEP_MS': str(int(sleep_ms)),
        'DR_TEST_RC': str(int(rc)),
    }
    if wait_file_local is not None:
        extra['DR_TEST_WAIT_FILE'] = _win_for(
            project['win_base'], base, wait_file_local)
    env = _win_env(extra)
    started = time.monotonic()
    result = subprocess.run(
        [_ps_tool('powershell.exe'), '-NoProfile', '-ExecutionPolicy', 'Bypass',
         '-File', project['runner_win']],
        env=env, capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=30)
    return result, time.monotonic() - started, marker


def _run_launch_direct(project, tag, inner_mode, stop, attempt, *,
                       sleep_ms=0, rc=0, timeout=30):
    base = project['base']
    marker = base / f'marker_{uuid.uuid4().hex}'
    marker.mkdir()
    env = _win_env({
        'DR_TEST_MARKER_DIR': _win_for(project['win_base'], base, marker),
        'DR_TEST_SLEEP_MS': str(int(sleep_ms)),
        'DR_TEST_RC': str(int(rc)),
    })
    result = subprocess.run(
        [_ps_tool('powershell.exe'), '-NoProfile', '-NonInteractive',
         '-ExecutionPolicy', 'Bypass', '-File', project['win_ps1'],
         '-Tag', tag, '-Mode', 'launch', '-InnerMode', inner_mode,
         '-StopAfter', stop, '-AttemptId', attempt],
        env=env, capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=timeout)
    return result, marker


def _wait_file(path, timeout=12.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if Path(path).is_file():
            return True
        time.sleep(0.05)
    return False


def _run_verify(project, tag, mode, stop, attempt):
    return subprocess.run(
        [_ps_tool('powershell.exe'), '-NoProfile', '-ExecutionPolicy', 'Bypass',
         '-File', project['win_ps1'], '-Tag', tag, '-Mode', 'verify',
         '-InnerMode', mode, '-StopAfter', stop, '-AttemptId', attempt],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=30)


def _parse_outer_elapsed(text):
    m = re.search(r'OUTER_RC=(-?\d+) OUTER_S=([0-9.]+)', text)
    return (int(m.group(1)), float(m.group(2))) if m else (None, None)


def _attempt_from_action(action):
    m = re.search(r'-AttemptId ([A-Za-z0-9_.-]+)', action['arguments'])
    assert m, action['arguments']
    return m.group(1)


def test_e4_ps1_hidden_launch_actions_keep_all_stops_and_modes():
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    jobs = []
    specs = []
    for idx, (mode, task_exists, launch_state, approved, inner_mode) in enumerate((
            ('register', False, False, False, 'run'),
            ('start', True, False, True, 'run'),
            ('resume', True, True, False, 'resume'))):
        tag = f'dual_rate_e_pair_s2_20261222_15100{idx}'
        fixture = _ps_fixture(project, tag, launch_state=launch_state)
        for stop in ('collect', 'fit', 'bc_eval', 'full'):
            action_local = base / f'action_{uuid.uuid4().hex}.json'
            start_local = base / f'start_{uuid.uuid4().hex}.txt'
            log_local = base / f'log_{uuid.uuid4().hex}.txt'
            jobs.append({
                'ps1': project['win_ps1'], 'tag': tag, 'mode': mode, 'stop': stop,
                'task_exists': task_exists, 'launch_approved': approved,
                'action_file': _win_for(win_base, base, action_local),
                'start_file': _win_for(win_base, base, start_local),
                'log_file': _win_for(win_base, base, log_local),
            })
            specs.append((mode, stop, inner_mode, action_local, start_local, log_local))
    jobs_file = base / 'action_jobs.json'
    jobs_file.write_text(json.dumps(jobs), encoding='utf-8')
    batch = subprocess.run(
        [_ps_tool('powershell.exe'), '-NoProfile', '-ExecutionPolicy', 'Bypass',
         '-File', project['batch_harness_win'],
         _win_for(win_base, base, jobs_file)],
        env=_win_env({}), capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=60)
    assert batch.returncode == 0, (batch.stdout, batch.stderr)
    for job, (mode, stop, inner_mode, action_local, start_local, log_local) in zip(jobs, specs):
        text = log_local.read_text(encoding='utf-8')
        assert text.startswith('RC=0\n'), (mode, stop, text)
        assert action_local.is_file(), (mode, stop, text)
        action = json.loads(action_local.read_text(encoding='utf-8'))
        assert action['verb'] == ('register' if mode == 'register' else 'set')
        assert action['execute'] == 'wscript.exe'
        args = action['arguments']
        assert 'hidden_task.vbs' in args
        assert 'powershell.exe' in args
        assert '-Mode launch' in args
        assert f'-InnerMode {inner_mode}' in args
        assert f'-StopAfter {stop}' in args
        assert 'dual_rate_pair.vbs' not in args
        assert project['win_ps1'] in args
        attempt = _attempt_from_action(action)
        if mode == 'register':
            assert not start_local.exists()
        else:
            assert start_local.exists()
            assert f'LAUNCH_ATTEMPT={attempt}' in text
            assert _grant_path(project, job['tag'], attempt).is_file()


def test_e4_ps1_hidden_outer_returns_before_inner_and_receipt_records_real_rc():
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    tag = 'dual_rate_e_pair_s2_20261222_152001'
    fixture = _ps_fixture(project, tag)
    result, action, action_file, start_called = _run_ps_stub(
        project, fixture, tag, 'start', 'fit', task_exists=True, launch_approved=True)
    assert result.returncode == 0 and action is not None and start_called
    attempt = _attempt_from_action(action)
    outer_result, outer_s, marker = _run_outer_action(
        project, action_file, sleep_ms=2000, rc=0)
    assert outer_result.returncode == 0, outer_result.stderr
    outer_rc, outer_process_s = _parse_outer_elapsed(outer_result.stdout)
    assert outer_rc == 0 and outer_process_s is not None and outer_process_s < 1.5
    assert not (marker / 'finished.txt').exists(), 'outer action must return before inner exits'
    assert _wait_file(marker / 'started.txt', timeout=10), 'inner stub did not start'
    assert (marker / 'started.txt').read_text(encoding='ascii').strip() == f'{tag}|run|fit'
    assert not (marker / 'finished.txt').exists(), 'inner stub must still be alive after outer return'
    receipt_path = _receipt_path(project, tag, attempt)
    assert not receipt_path.is_relative_to(fixture['local'])
    assert _wait_file(receipt_path, timeout=12), 'per-attempt receipt not written'
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    assert receipt['schema'] == 'dual_rate_launch_receipt_v1'
    assert receipt['completion_scope'] == 'launch_receipt_only_not_experiment_completion'
    assert receipt['tag'] == tag and receipt['mode'] == 'run'
    assert receipt['stop_after'] == 'fit' and receipt['attempt_id'] == attempt
    assert receipt['inner_returncode'] == 0
    assert receipt['inner_error'] in (None, '')
    assert receipt['inner_pid'] and receipt['wrapper_pid']
    assert receipt['outer_launcher'] == 'hidden_task.vbs'
    assert receipt['inner_script'] == 'dual_rate_pair.vbs'
    assert receipt['deployment_root'].lower() == project['win_proj'].lower()
    assert receipt['owner_approval_sha256'] == _sha(fixture['local'] / 'owner_approval.json')
    assert receipt['dispatch_grant_sha256'] == _sha(_grant_path(project, tag, attempt))
    verify = _run_verify(project, tag, 'run', 'fit', attempt)
    assert verify.returncode == 0 and f'LAUNCH_RECEIPT_OK attempt={attempt}' in verify.stdout
    assert 'EXPERIMENT_COMPLETE=false' in verify.stdout


def test_e4_ps1_nonzero_missing_stale_receipts_and_duplicate_trigger_not_success():
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    tag = 'dual_rate_e_pair_s2_20261222_153001'
    fixture = _ps_fixture(project, tag)
    result, action, action_file, _ = _run_ps_stub(
        project, fixture, tag, 'start', 'fit', task_exists=True, launch_approved=True)
    assert result.returncode == 0 and action is not None
    attempt_a = _attempt_from_action(action)
    outer, _, marker = _run_outer_action(project, action_file, sleep_ms=200, rc=7)
    assert outer.returncode == 0, 'outer wrapper exit must not represent inner failure'
    assert _parse_outer_elapsed(outer.stdout)[0] == 0
    receipt_a = _receipt_path(project, tag, attempt_a)
    assert _wait_file(receipt_a, timeout=12)
    rec_a = json.loads(receipt_a.read_text(encoding='utf-8'))
    assert rec_a['inner_returncode'] == 7
    verify_a = _run_verify(project, tag, 'run', 'fit', attempt_a)
    assert verify_a.returncode == 7
    assert 'LAUNCH_RECEIPT_FAILED' in verify_a.stdout
    assert 'LAUNCH_RECEIPT_OK' not in verify_a.stdout
    assert 'EXPERIMENT_COMPLETE=false' in verify_a.stdout

    # Missing receipt is not success even if another old receipt is valid.
    missing = _run_verify(project, tag, 'run', 'fit', 'missing_attempt_0001')
    assert missing.returncode == 5 and 'missing launch receipt' in missing.stderr
    wrong_stop = _run_verify(project, tag, 'run', 'full', attempt_a)
    assert wrong_stop.returncode == 5 and 'stop_after_mismatch' in wrong_stop.stderr
    wrong_mode = _run_verify(project, tag, 'resume', 'fit', attempt_a)
    assert wrong_mode.returncode == 5 and 'mode_mismatch' in wrong_mode.stderr

    # A new attempt with an outer success but not-yet-written receipt must not
    # reuse attempt A's old receipt.
    result_b, action_b, action_file_b, _ = _run_ps_stub(
        project, fixture, tag, 'start', 'fit', task_exists=True, launch_approved=True)
    assert result_b.returncode == 0 and action_b is not None
    attempt_b = _attempt_from_action(action_b)
    assert attempt_b != attempt_a
    outer_b, _, marker_b = _run_outer_action(project, action_file_b, sleep_ms=1800, rc=0)
    assert outer_b.returncode == 0
    assert not (marker_b / 'finished.txt').exists()
    assert _wait_file(_claim_path(project, tag, attempt_b), timeout=12)
    early = _run_verify(project, tag, 'run', 'fit', attempt_b)
    assert early.returncode == 5 and 'incomplete launch' in early.stderr
    receipt_b = _receipt_path(project, tag, attempt_b)
    assert _wait_file(receipt_b, timeout=12)
    verify_b = _run_verify(project, tag, 'run', 'fit', attempt_b)
    assert verify_b.returncode == 0 and f'LAUNCH_RECEIPT_OK attempt={attempt_b}' in verify_b.stdout
    assert rec_a['inner_returncode'] == 7

    # Duplicate trigger (existing started marker) and duplicate launch attempt
    # are rejected without overwriting receipt A.
    dup_tag = 'dual_rate_e_pair_s2_20261222_153002'
    dup_fixture = _ps_fixture(project, dup_tag)
    (dup_fixture['local'] / 'started').write_text('1\n', encoding='utf-8')
    dup_res, dup_action, dup_file, _ = _run_ps_stub(
        project, dup_fixture, dup_tag, 'start', 'fit',
        task_exists=True, launch_approved=True)
    assert dup_res.returncode == 5
    assert 'Repeated trigger rejected' in dup_res.stderr
    assert dup_action is None and not dup_file.exists()
    before = receipt_a.read_bytes()
    dup_launch, dup_marker = _run_launch_direct(project, tag, 'run', 'fit', attempt_a)
    assert dup_launch.returncode == 5
    assert 'already exists' in dup_launch.stderr
    assert not (dup_marker / 'started.txt').exists()
    assert receipt_a.read_bytes() == before


def test_e4_ps1_launch_state_outside_tag_and_synthetic_handoff_flow(
        tmp_path, fake_collector, monkeypatch):
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    monkeypatch.setattr(sys.modules[__name__], 'FIXTURE_COMMIT', project['head'])
    parent = (project['local_proj'] / 'outputs' / 'checkpoints' /
              'formation_10kt_1plus108')
    parent.mkdir(parents=True, exist_ok=True)
    _setup_ok_collector(tmp_path, monkeypatch)
    source = _make_fit_stopped_source(
        parent, 'dual_rate_e_pair_s2_20261222_180001')
    target = _make_handoff_target(
        parent, source, 'dual_rate_e_pair_s2_20261222_180002',
        source_commit=project['head'])
    tag = target.name
    source_before = _tree_hashes(source)
    target_before = _tree_hashes(target)

    def preflight():
        with _unified_clock(lambda: TEST_T0 + 30):
            return dp._preflight_execute(
                target, False, 'bc_eval', lambda: TEST_T0 + 30)

    assert preflight()['handoff']
    result, action, action_file, start_called = _run_ps_stub(
        project, {'local': target}, tag, 'start', 'bc_eval',
        task_exists=True, launch_approved=True)
    assert result.returncode == 0 and action is not None and start_called
    attempt = _attempt_from_action(action)
    release = base / f'release_{uuid.uuid4().hex}.txt'
    outer, _, marker = _run_outer_action(
        project, action_file, wait_file_local=release)
    assert outer.returncode == 0
    assert _parse_outer_elapsed(outer.stdout)[0] == 0
    assert _wait_file(marker / 'started.txt', timeout=10)
    assert (marker / 'started.txt').read_text(encoding='ascii').strip() == \
        f'{tag}|run|bc_eval'
    # During the live stub: state is outside tag/arms, preflight still clean.
    assert not (marker / 'finished.txt').exists()
    assert _active_lock_path(project, tag).is_file()
    assert preflight()['handoff']
    assert _tree_hashes(target) == target_before
    state_files = _launch_state_files(project, tag)
    assert state_files
    for path in state_files:
        assert not path.is_relative_to(target)
        assert not path.is_relative_to(source)
    assert _grant_path(project, tag, attempt).is_file()
    assert _claim_path(project, tag, attempt).is_file()
    assert not _receipt_path(project, tag, attempt).exists()
    assert not (marker / 'finished.txt').exists()
    release.write_text('go\n', encoding='ascii')
    # After the inner stub exits: receipt outside tag, preflight still clean.
    receipt_path = _receipt_path(project, tag, attempt)
    assert _wait_file(receipt_path, timeout=15)
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    assert receipt['inner_returncode'] == 0
    assert _tree_hashes(target) == target_before
    assert preflight()['handoff']
    assert not _active_lock_path(project, tag).exists()
    verify = _run_verify(project, tag, 'run', 'bc_eval', attempt)
    assert verify.returncode == 0 and 'EXPERIMENT_COMPLETE=false' in verify.stdout

    # Complete synthetic fit -> bc_eval handoff via the existing fake collector
    # in the same directory layout: one evaluation per arm, source unchanged,
    # and no collect/fit worker dispatch.
    eval_calls = []

    def evaluator(cfg, ep, filename):
        eval_calls.append((Path(cfg.checkpoint_dir).name, ep, filename))
        return reward_pilot.evaluate_checkpoint(cfg, ep, filename)

    def no_worker(*args, **kwargs):
        raise AssertionError('handoff target must never dispatch collect/fit')

    out = dp.execute(target, stop_after='bc_eval', worker=no_worker,
                     evaluator=evaluator, clock=lambda: TEST_T0 + 30)
    assert out['stage'] == 'bc_eval'
    assert eval_calls == [('F', 0, 'bc_warmstart.pt'),
                          ('R', 0, 'bc_warmstart.pt')]
    assert _tree_hashes(source) == source_before
    assert (target / 'handoff_verified.json').is_file()
    assert (target / 'bc_pair_verified.json').is_file()
    for arm in DUAL_RATE_ARMS:
        assert (target / f'arm_bc_verified.{arm}.json').is_file()
        e4.validate_bc_arm_marker(target, arm)
        assert (target / arm / 'eval' / 'bc.json').is_file()
        for name in e4.handoff_artifact_names(arm):
            assert _sha(target / arm / name) == _sha(source / arm / name)
    assert (target / 'STOPPED_AFTER_bc_eval').is_file()
    assert not (target / 'FAILED').exists()
    assert not (target / 'FINISHED').exists()
    assert all(not p.is_relative_to(target)
               for p in _launch_state_files(project, tag))


@pytest.mark.parametrize('rc', [0, 7])
def test_e4_ps1_same_attempt_duplicate_and_overlap_single_dispatch(rc):
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    tag = f'dual_rate_e_pair_s2_20261222_18100{rc % 10}'
    fixture = _ps_fixture(project, tag)
    res_a, action_a, action_file_a, _ = _run_ps_stub(
        project, fixture, tag, 'start', 'fit',
        task_exists=True, launch_approved=True)
    assert res_a.returncode == 0 and action_a is not None
    attempt_a = _attempt_from_action(action_a)
    res_b, action_b, action_file_b, _ = _run_ps_stub(
        project, fixture, tag, 'start', 'fit',
        task_exists=True, launch_approved=True)
    assert res_b.returncode == 0 and action_b is not None
    attempt_b = _attempt_from_action(action_b)
    assert attempt_b != attempt_a

    release_a = base / f'release_{uuid.uuid4().hex}.txt'
    outer, _, marker_a = _run_outer_action(
        project, action_file_a, wait_file_local=release_a, rc=rc)
    assert outer.returncode == 0
    outer_rc, outer_s = _parse_outer_elapsed(outer.stdout)
    assert outer_rc == 0 and outer_s is not None and outer_s < 1.5
    assert _wait_file(marker_a / 'started.txt', timeout=10)
    assert not (marker_a / 'finished.txt').exists()
    receipt_a = _receipt_path(project, tag, attempt_a)
    assert not receipt_a.exists()
    assert _active_lock_path(project, tag).is_file()

    dup, marker_dup = _run_launch_direct(
        project, tag, 'run', 'fit', attempt_a, sleep_ms=200, rc=99)
    assert dup.returncode == 5
    assert 'attempt already claimed' in dup.stderr
    assert not (marker_dup / 'started.txt').exists()
    overlap, marker_b = _run_launch_direct(
        project, tag, 'run', 'fit', attempt_b, sleep_ms=200, rc=88)
    assert overlap.returncode == 5
    assert 'overlapping active launch for tag' in overlap.stderr
    assert f'attempt={attempt_a}' in overlap.stderr
    assert not (marker_b / 'started.txt').exists()
    assert not _receipt_path(project, tag, attempt_b).exists()
    assert not (marker_a / 'finished.txt').exists()
    release_a.write_text('go\n', encoding='ascii')

    assert _wait_file(receipt_a, timeout=15)
    receipt = json.loads(receipt_a.read_text(encoding='utf-8'))
    assert receipt['inner_returncode'] == rc
    assert _wait_file(marker_a / 'finished.txt', timeout=5)
    assert int((marker_a / 'finished.txt').read_text(encoding='ascii').strip()) == rc
    verify_a = _run_verify(project, tag, 'run', 'fit', attempt_a)
    assert verify_a.returncode == rc
    if rc:
        assert 'LAUNCH_RECEIPT_FAILED' in verify_a.stdout
    else:
        assert 'LAUNCH_RECEIPT_OK' in verify_a.stdout
    verify_b = _run_verify(project, tag, 'run', 'fit', attempt_b)
    assert verify_b.returncode == 5 and 'missing launch receipt' in verify_b.stderr
    assert 'LAUNCH_RECEIPT_OK' not in verify_b.stdout
    assert not _receipt_path(project, tag, attempt_b).exists()

    before = receipt_a.read_bytes()
    replay, marker_replay = _run_launch_direct(
        project, tag, 'run', 'fit', attempt_a, sleep_ms=200, rc=55)
    assert replay.returncode == 5
    assert 'already exists' in replay.stderr
    assert not (marker_replay / 'started.txt').exists()
    assert receipt_a.read_bytes() == before


def test_e4_ps1_interrupted_claim_without_receipt_reports_incomplete():
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    tag = 'dual_rate_e_pair_s2_20261222_182001'
    fixture = _ps_fixture(project, tag)
    res_a, action_a, _, _ = _run_ps_stub(
        project, fixture, tag, 'start', 'fit',
        task_exists=True, launch_approved=True)
    assert res_a.returncode == 0 and action_a is not None
    attempt_a = _attempt_from_action(action_a)
    res_b, action_b, _, _ = _run_ps_stub(
        project, fixture, tag, 'start', 'fit',
        task_exists=True, launch_approved=True)
    assert res_b.returncode == 0 and action_b is not None
    attempt_b = _attempt_from_action(action_b)
    marker = base / f'marker_{uuid.uuid4().hex}'
    marker.mkdir()
    env = _win_env({
        'DR_TEST_MARKER_DIR': _win_for(project['win_base'], base, marker),
        'DR_TEST_SLEEP_MS': '2500',
        'DR_TEST_RC': '0',
    })
    proc = subprocess.Popen(
        [_ps_tool('powershell.exe'), '-NoProfile', '-NonInteractive',
         '-ExecutionPolicy', 'Bypass', '-File', project['win_ps1'],
         '-Tag', tag, '-Mode', 'launch', '-InnerMode', 'run',
         '-StopAfter', 'fit', '-AttemptId', attempt_a],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding='utf-8', errors='replace')
    try:
        assert _wait_file(marker / 'started.txt', timeout=12)
        assert _wait_file(_claim_path(project, tag, attempt_a), timeout=12)
        assert _wait_file(_active_lock_path(project, tag), timeout=12)
        assert not _receipt_path(project, tag, attempt_a).exists()
        proc.kill()
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
    assert _wait_file(marker / 'finished.txt', timeout=10)
    receipt_a = _receipt_path(project, tag, attempt_a)
    assert not receipt_a.exists()
    assert _claim_path(project, tag, attempt_a).is_file()
    assert _active_lock_path(project, tag).is_file()

    verify_a = _run_verify(project, tag, 'run', 'fit', attempt_a)
    assert verify_a.returncode == 5
    assert 'incomplete launch (claim exists without receipt)' in verify_a.stderr
    assert 'LAUNCH_RECEIPT_OK' not in verify_a.stdout
    retry_a, marker_retry = _run_launch_direct(
        project, tag, 'run', 'fit', attempt_a, sleep_ms=200, rc=0)
    assert retry_a.returncode == 5
    assert 'attempt already claimed' in retry_a.stderr
    assert not (marker_retry / 'started.txt').exists()
    overlap_b, marker_b = _run_launch_direct(
        project, tag, 'run', 'fit', attempt_b, sleep_ms=200, rc=0)
    assert overlap_b.returncode == 5
    assert 'overlapping active launch for tag' in overlap_b.stderr
    assert not (marker_b / 'started.txt').exists()
    assert not receipt_a.exists()
    verify_b = _run_verify(project, tag, 'run', 'fit', attempt_b)
    assert verify_b.returncode == 5 and 'missing launch receipt' in verify_b.stderr


def test_e4_ps1_launch_requires_grant_approval_anchor_and_unexpired():
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)

    # Register alone creates an action but no dispatch grant and no launch.
    tag_reg = 'dual_rate_e_pair_s2_20261222_183001'
    fx_reg = _ps_fixture(project, tag_reg)
    r_reg, a_reg, _, _ = _run_ps_stub(
        project, fx_reg, tag_reg, 'register', 'fit',
        task_exists=False, launch_approved=False)
    assert r_reg.returncode == 0 and a_reg is not None
    att_reg = _attempt_from_action(a_reg)
    assert not _grant_path(project, tag_reg, att_reg).exists()
    launch_reg, marker_reg = _run_launch_direct(
        project, tag_reg, 'run', 'fit', att_reg)
    assert launch_reg.returncode == 5
    assert 'missing dispatch grant' in launch_reg.stderr
    assert not (marker_reg / 'started.txt').exists()
    assert not _receipt_path(project, tag_reg, att_reg).exists()

    # Invalid approval rejected even when the grant exists.
    tag_appr = 'dual_rate_e_pair_s2_20261222_183002'
    fx_appr = _ps_fixture(project, tag_appr)
    r_appr, a_appr, _, _ = _run_ps_stub(
        project, fx_appr, tag_appr, 'start', 'fit',
        task_exists=True, launch_approved=True)
    assert r_appr.returncode == 0 and a_appr is not None
    att_appr = _attempt_from_action(a_appr)
    approval_path = fx_appr['local'] / 'owner_approval.json'
    doc = json.loads(approval_path.read_text(encoding='utf-8'))
    doc['owner_approved'] = False
    approval_path.write_text(json.dumps(doc), encoding='utf-8')
    launch_appr, marker_appr = _run_launch_direct(
        project, tag_appr, 'run', 'fit', att_appr)
    assert launch_appr.returncode == 5
    assert 'owner_approved is not true' in launch_appr.stderr
    assert not (marker_appr / 'started.txt').exists()

    # Missing recovery anchor rejected for resume.
    tag_anchor = 'dual_rate_e_pair_s2_20261222_183003'
    fx_anchor = _ps_fixture(project, tag_anchor, launch_state=True)
    r_anchor, a_anchor, _, _ = _run_ps_stub(
        project, fx_anchor, tag_anchor, 'resume', 'fit',
        task_exists=True, launch_approved=False)
    assert r_anchor.returncode == 0 and a_anchor is not None
    att_anchor = _attempt_from_action(a_anchor)
    (fx_anchor['local'] / 'launch_anchor.json').unlink()
    launch_anchor, marker_anchor = _run_launch_direct(
        project, tag_anchor, 'resume', 'fit', att_anchor)
    assert launch_anchor.returncode == 5
    assert 'recovery anchor missing' in launch_anchor.stderr
    assert not (marker_anchor / 'started.txt').exists()

    # Expired dispatch grant rejected.
    tag_grant = 'dual_rate_e_pair_s2_20261222_183004'
    fx_grant = _ps_fixture(project, tag_grant, launch_state=True)
    r_grant, a_grant, _, _ = _run_ps_stub(
        project, fx_grant, tag_grant, 'resume', 'fit',
        task_exists=True, launch_approved=False)
    assert r_grant.returncode == 0 and a_grant is not None
    att_grant = _attempt_from_action(a_grant)
    grant_path = _grant_path(project, tag_grant, att_grant)
    grant = json.loads(grant_path.read_text(encoding='utf-8'))
    now = time.time()
    grant['dispatched_at'] = dp._now_iso(now - 120.0)
    grant['expires_at'] = dp._now_iso(now - 60.0)
    grant_path.write_text(json.dumps(grant), encoding='utf-8')
    launch_grant, marker_grant = _run_launch_direct(
        project, tag_grant, 'resume', 'fit', att_grant)
    assert launch_grant.returncode == 5
    assert 'dispatch_grant_expired' in launch_grant.stderr
    assert not (marker_grant / 'started.txt').exists()

    # Expired wall-cap anchor rejected read-only (no STOP mutation, no stub).
    tag_cap = 'dual_rate_e_pair_s2_20261222_183005'
    fx_cap = _ps_fixture(project, tag_cap, launch_state=True)
    r_cap, a_cap, _, _ = _run_ps_stub(
        project, fx_cap, tag_cap, 'resume', 'fit',
        task_exists=True, launch_approved=False)
    assert r_cap.returncode == 0 and a_cap is not None
    att_cap = _attempt_from_action(a_cap)
    anchor_path = fx_cap['local'] / 'launch_anchor.json'
    anchor = json.loads(anchor_path.read_text(encoding='utf-8'))
    old = time.time() - 4 * 3600.0 - 10.0
    anchor['created_epoch'] = old
    anchor['created_at'] = dp._now_iso(old)
    anchor_path.write_text(json.dumps(anchor), encoding='utf-8')
    launch_cap, marker_cap = _run_launch_direct(
        project, tag_cap, 'resume', 'fit', att_cap)
    assert launch_cap.returncode == 5
    assert 'wall_cap_expired' in launch_cap.stderr
    assert not (marker_cap / 'started.txt').exists()
    assert not (fx_cap['local'] / 'STOP').exists()

    # Mode/stop/current-version identity mismatches rejected before stub start.
    tag_id = 'dual_rate_e_pair_s2_20261222_183006'
    fx_id = _ps_fixture(project, tag_id)
    r_id, a_id, _, _ = _run_ps_stub(
        project, fx_id, tag_id, 'start', 'fit',
        task_exists=True, launch_approved=True)
    assert r_id.returncode == 0 and a_id is not None
    att_id = _attempt_from_action(a_id)
    launch_stop, marker_stop = _run_launch_direct(
        project, tag_id, 'run', 'full', att_id)
    assert launch_stop.returncode == 5 and 'stop_after_mismatch' in launch_stop.stderr
    assert not (marker_stop / 'started.txt').exists()
    launch_mode, marker_mode = _run_launch_direct(
        project, tag_id, 'resume', 'fit', att_id)
    assert launch_mode.returncode == 5 and 'mode_mismatch' in launch_mode.stderr
    assert not (marker_mode / 'started.txt').exists()
    (project['local_proj'] / '.git_commit').write_text('b' * 40 + '\n', encoding='utf-8')
    try:
        launch_ver, marker_ver = _run_launch_direct(
            project, tag_id, 'run', 'fit', att_id)
        assert launch_ver.returncode == 5
        assert 'does not match actual HEAD' in launch_ver.stderr
        assert not (marker_ver / 'started.txt').exists()
    finally:
        (project['local_proj'] / '.git_commit').unlink()


def test_e4_ps1_verify_rejects_malformed_receipts_and_preserves_rc():
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    tag = 'dual_rate_e_pair_s2_20261222_184001'
    fixture = _ps_fixture(project, tag)
    result, action, action_file, _ = _run_ps_stub(
        project, fixture, tag, 'start', 'fit',
        task_exists=True, launch_approved=True)
    assert result.returncode == 0 and action is not None
    attempt = _attempt_from_action(action)
    outer, _, _ = _run_outer_action(project, action_file, sleep_ms=100, rc=0)
    assert outer.returncode == 0
    receipt_path = _receipt_path(project, tag, attempt)
    assert _wait_file(receipt_path, timeout=12)
    valid_bytes = receipt_path.read_bytes()
    valid = json.loads(valid_bytes.decode('utf-8'))
    ok = _run_verify(project, tag, 'run', 'fit', attempt)
    assert ok.returncode == 0 and 'LAUNCH_RECEIPT_OK' in ok.stdout

    def partial(doc):
        for key in ('inner_pid', 'wrapper_pid', 'completion_scope', 'inner_error'):
            doc.pop(key, None)

    def wrong_tag(doc):
        doc['tag'] = 'dual_rate_e_pair_s2_20000101_000001'

    def wrong_mode(doc):
        doc['mode'] = 'resume'

    def wrong_stop(doc):
        doc['stop_after'] = 'full'

    def wrong_script(doc):
        doc['inner_script'] = 'direct'

    def extra_field(doc):
        doc['unexpected'] = True

    def invert_end(doc):
        doc['inner_ended_at'] = '2000-01-01T00:00:00+00:00'

    def invert_receipt(doc):
        doc['receipt_written_at'] = '2000-01-01T00:00:00+00:00'

    def success_with_error(doc):
        doc['inner_returncode'] = 0
        doc['inner_error'] = 'simulated failure'
        doc['inner_pid'] = valid['inner_pid'] or 1234

    def success_without_pid(doc):
        doc['inner_returncode'] = 0
        doc['inner_error'] = None
        doc['inner_pid'] = None

    def approval_hash_mismatch(doc):
        doc['owner_approval_sha256'] = '0' * 64

    cases = (
        ('partial', partial, 'missing:'),
        ('wrong_tag', wrong_tag, 'tag_mismatch'),
        ('wrong_mode', wrong_mode, 'mode_mismatch'),
        ('wrong_stop', wrong_stop, 'stop_after_mismatch'),
        ('wrong_script', wrong_script, 'inner_script_mismatch'),
        ('extra_field', extra_field, 'extra:unexpected'),
        ('invert_end', invert_end, 'time_inversion_inner'),
        ('invert_receipt', invert_receipt, 'time_inversion_receipt'),
        ('success_with_error', success_with_error, 'success_with_error'),
        ('success_without_pid', success_without_pid, 'success_without_inner_pid'),
        ('approval_hash', approval_hash_mismatch, 'owner_approval_sha256_mismatch'),
    )
    try:
        for name, mutate, expected in cases:
            doc = json.loads(valid_bytes.decode('utf-8'))
            mutate(doc)
            receipt_path.write_text(json.dumps(doc), encoding='utf-8')
            bad = _run_verify(project, tag, 'run', 'fit', attempt)
            assert bad.returncode == 5, (name, bad.stdout, bad.stderr)
            assert expected in bad.stderr, (name, bad.stderr)
            assert 'LAUNCH_RECEIPT_OK' not in bad.stdout
    finally:
        receipt_path.write_bytes(valid_bytes)
    assert _run_verify(project, tag, 'run', 'fit', attempt).returncode == 0

def test_e4_ps1_resume_launch_checks_anchor_and_records_receipt():
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    tag = 'dual_rate_e_pair_s2_20261222_185001'
    fixture = _ps_fixture(project, tag, launch_state=True)
    res, action, _, start_called = _run_ps_stub(
        project, fixture, tag, 'resume', 'bc_eval',
        task_exists=True, launch_approved=False)
    assert res.returncode == 0 and action is not None and start_called
    attempt = _attempt_from_action(action)
    grant = json.loads(_grant_path(project, tag, attempt).read_text(encoding='utf-8'))
    assert grant['mode'] == 'resume' and grant['stop_after'] == 'bc_eval'
    launch, marker = _run_launch_direct(
        project, tag, 'resume', 'bc_eval', attempt, sleep_ms=100, rc=0)
    assert launch.returncode == 0, launch.stderr
    started = marker / 'started.txt'
    assert started.is_file()
    assert started.read_text(encoding='ascii').strip() == f'{tag}|resume|bc_eval'
    receipt_path = _receipt_path(project, tag, attempt)
    assert _wait_file(receipt_path, timeout=12)
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    assert receipt['mode'] == 'resume' and receipt['stop_after'] == 'bc_eval'
    assert receipt['inner_returncode'] == 0
    assert not _active_lock_path(project, tag).exists()
    verify = _run_verify(project, tag, 'resume', 'bc_eval', attempt)
    assert verify.returncode == 0 and 'EXPERIMENT_COMPLETE=false' in verify.stdout


def _wsl_runtime_for_project(project):
    runtime = e4.collect_runtime_version(project['local_proj'])
    assert runtime['deployment_root'] == str(project['local_proj'].resolve())
    assert runtime['git_commit'] == project['head']
    assert runtime['metadata_git_commit'] == project['head']
    assert runtime['frozen_source_clean'] is True
    return runtime


def _rewrite_anchor_fields(root, **fields):
    path = Path(root) / 'launch_anchor.json'
    doc = json.loads(path.read_text(encoding='utf-8'))
    doc.update(fields)
    path.write_text(json.dumps(doc), encoding='utf-8')
    return path


def _make_wsl_resume_fixture(project, tag, *, stop_after='fit',
                             wall_cap_hours=4.0, created_epoch=None):
    fixture = _ps_fixture(project, tag, launch_state=False)
    root = fixture['local']
    approval_path = root / 'owner_approval.json'
    approval = json.loads(approval_path.read_text(encoding='utf-8'))
    approval['stop_after'] = stop_after
    approval['wall_cap_hours'] = float(wall_cap_hours)
    approval_path.write_text(json.dumps(approval), encoding='utf-8')
    runtime = _wsl_runtime_for_project(project)
    auth = {
        'approval': approval,
        'approved_commit': runtime['git_commit'],
        'approved_stop_after': stop_after,
        'wall_cap_hours': float(wall_cap_hours),
        'runtime_version': runtime,
    }
    created = time.time() - 5.0 if created_epoch is None else float(created_epoch)
    anchor = dp._ensure_launch_anchor(root, lambda: created, auth=auth)
    assert e4.validate_anchor_authorization(anchor, auth)
    assert anchor['deployment_root'] == str(project['local_proj'].resolve())
    (root / 'started').write_text('12345\n', encoding='utf-8')
    (root / 'launched').write_text(dp._now_iso(created) + '\n', encoding='utf-8')
    return fixture, anchor


def _make_wsl_handoff_resume_fixture(project, source_tag, target_tag, *,
                                     anchor_age_s=60.0, wait_s=600.0,
                                     source_elapsed_s=3600.0):
    parent = (project['local_proj'] / 'outputs' / 'checkpoints' /
              'formation_10kt_1plus108')
    parent.mkdir(parents=True, exist_ok=True)
    now = time.time()
    t_anchor = now - float(anchor_age_s)
    source_stop = t_anchor - float(wait_s)
    base_t0 = source_stop - float(source_elapsed_s)
    source = _make_fit_stopped_source(
        parent, source_tag, elapsed_s=source_elapsed_s,
        wall_cap_hours=4.0, t0=base_t0)
    target = _make_handoff_target(
        parent, source, target_tag, cumulative_total_hours=1.5,
        target_wall_cap_hours=2.0, policy='counted',
        source_commit=project['head'])
    with _unified_clock(lambda: t_anchor):
        auth = dp._preflight_execute(
            target, False, 'bc_eval', lambda: t_anchor)
        runtime = dict(auth['runtime_version'])
        runtime['deployment_root'] = str(project['local_proj'].resolve())
        auth = dict(auth, runtime_version=runtime)
        anchor = dp._ensure_launch_anchor(target, lambda: t_anchor, auth=auth)
    assert e4.validate_anchor_authorization(anchor, auth)
    assert anchor['deployment_root'] == str(project['local_proj'].resolve())
    assert anchor['handoff']['effective_wall_cap_s'] == pytest.approx(1200.0)
    (target / 'started').write_text('12345\n', encoding='utf-8')
    (target / 'launched').write_text(dp._now_iso(t_anchor) + '\n', encoding='utf-8')
    fixture = {
        'local': target,
        'win': _win_for(project['win_base'], project['base'], target),
    }
    return fixture, source, target, anchor


def test_e4_ps1_wsl_anchor_fit_resume_and_path_negatives(monkeypatch):
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    monkeypatch.setattr(sys.modules[__name__], 'FIXTURE_COMMIT', project['head'])

    # 1) Raw WSL anchor in the same space-containing deployment starts once and verifies.
    tag_ok = 'dual_rate_e_pair_s2_20261222_200001'
    fx_ok, _ = _make_wsl_resume_fixture(
        project, tag_ok, stop_after='fit', wall_cap_hours=4.0)
    anchor_ok = fx_ok['local'] / 'launch_anchor.json'
    before_ok = anchor_ok.read_bytes()
    assert json.loads(before_ok)['deployment_root'] == \
        str(project['local_proj'].resolve())
    res, action, _, start_called = _run_ps_stub(
        project, fx_ok, tag_ok, 'resume', 'fit',
        task_exists=True, launch_approved=False)
    assert res.returncode == 0 and action is not None and start_called
    attempt = _attempt_from_action(action)
    launch, marker = _run_launch_direct(
        project, tag_ok, 'resume', 'fit', attempt, sleep_ms=100, rc=0)
    assert launch.returncode == 0, launch.stderr
    started = marker / 'started.txt'
    assert started.is_file()
    assert started.read_text(encoding='ascii').strip() == \
        f'{tag_ok}|resume|fit'
    receipt_path = _receipt_path(project, tag_ok, attempt)
    assert _wait_file(receipt_path, timeout=12)
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    assert receipt['mode'] == 'resume' and receipt['stop_after'] == 'fit'
    assert receipt['inner_returncode'] == 0
    verify = _run_verify(project, tag_ok, 'resume', 'fit', attempt)
    assert verify.returncode == 0
    assert 'EXPERIMENT_COMPLETE=false' in verify.stdout
    assert anchor_ok.read_bytes() == before_ok

    # 2) Windows-native path control is preserved.
    tag_win = 'dual_rate_e_pair_s2_20261222_200002'
    fx_win = _ps_fixture(project, tag_win, launch_state=True)
    anchor_win = fx_win['local'] / 'launch_anchor.json'
    before_win = anchor_win.read_bytes()
    assert json.loads(before_win)['deployment_root'] == project['win_proj']
    res_w, action_w, _, start_w = _run_ps_stub(
        project, fx_win, tag_win, 'resume', 'fit',
        task_exists=True, launch_approved=False)
    assert res_w.returncode == 0 and action_w is not None and start_w
    attempt_w = _attempt_from_action(action_w)
    launch_w, marker_w = _run_launch_direct(
        project, tag_win, 'resume', 'fit', attempt_w, sleep_ms=100, rc=0)
    assert launch_w.returncode == 0, launch_w.stderr
    assert (marker_w / 'started.txt').is_file()
    assert _wait_file(_receipt_path(project, tag_win, attempt_w), timeout=12)
    verify_w = _run_verify(project, tag_win, 'resume', 'fit', attempt_w)
    assert verify_w.returncode == 0
    assert anchor_win.read_bytes() == before_win

    # 3) A different real directory with the same tail basename is rejected.
    tag_other = 'dual_rate_e_pair_s2_20261222_200003'
    fx_other, _ = _make_wsl_resume_fixture(project, tag_other, stop_after='fit')
    other_root = base / 'other existing' / 'project with spaces'
    other_root.mkdir(parents=True, exist_ok=True)
    anchor_other = _rewrite_anchor_fields(
        fx_other['local'], deployment_root=str(other_root.resolve()))
    before_other = anchor_other.read_bytes()
    assert other_root.name == project['local_proj'].name
    res_o, action_o, _, start_o = _run_ps_stub(
        project, fx_other, tag_other, 'resume', 'fit',
        task_exists=True, launch_approved=False)
    assert res_o.returncode == 0 and action_o is not None and start_o
    attempt_o = _attempt_from_action(action_o)
    launch_o, marker_o = _run_launch_direct(
        project, tag_other, 'resume', 'fit', attempt_o, sleep_ms=100, rc=0)
    assert launch_o.returncode == 5
    assert 'deployment_root_mismatch' in launch_o.stderr
    assert not (marker_o / 'started.txt').exists()
    assert not _receipt_path(project, tag_other, attempt_o).exists()
    assert anchor_other.read_bytes() == before_other

    # 4) Missing deployment directory is rejected.
    tag_missing = 'dual_rate_e_pair_s2_20261222_200004'
    fx_missing, _ = _make_wsl_resume_fixture(
        project, tag_missing, stop_after='fit')
    missing = str(project['local_proj'].resolve()) + '-missing'
    assert not Path(missing).exists()
    anchor_missing = _rewrite_anchor_fields(
        fx_missing['local'], deployment_root=missing)
    before_missing = anchor_missing.read_bytes()
    res_m, action_m, _, start_m = _run_ps_stub(
        project, fx_missing, tag_missing, 'resume', 'fit',
        task_exists=True, launch_approved=False)
    assert res_m.returncode == 0 and action_m is not None and start_m
    attempt_m = _attempt_from_action(action_m)
    launch_m, marker_m = _run_launch_direct(
        project, tag_missing, 'resume', 'fit', attempt_m, sleep_ms=100, rc=0)
    assert launch_m.returncode == 5
    assert 'deployment_root_mismatch' in launch_m.stderr
    assert not (marker_m / 'started.txt').exists()
    assert not _receipt_path(project, tag_missing, attempt_m).exists()
    assert anchor_missing.read_bytes() == before_missing

    # 5) Expired WSL anchor is rejected at resume dispatch without touching anchor bytes.
    tag_exp = 'dual_rate_e_pair_s2_20261222_200005'
    expired_created = time.time() - 4 * 3600.0 - 10.0
    fx_exp, _ = _make_wsl_resume_fixture(
        project, tag_exp, stop_after='fit', wall_cap_hours=4.0,
        created_epoch=expired_created)
    anchor_exp = fx_exp['local'] / 'launch_anchor.json'
    before_exp = anchor_exp.read_bytes()
    res_e, action_e, _, start_e = _run_ps_stub(
        project, fx_exp, tag_exp, 'resume', 'fit',
        task_exists=True, launch_approved=False)
    assert res_e.returncode == 4
    assert action_e is None and not start_e
    assert anchor_exp.read_bytes() == before_exp

    # 6) Expired WSL anchor at launch is rejected read-only after a valid dispatch.
    tag_lexp = 'dual_rate_e_pair_s2_20261222_200006'
    fx_lexp, _ = _make_wsl_resume_fixture(
        project, tag_lexp, stop_after='fit', wall_cap_hours=4.0)
    res_l, action_l, _, start_l = _run_ps_stub(
        project, fx_lexp, tag_lexp, 'resume', 'fit',
        task_exists=True, launch_approved=False)
    assert res_l.returncode == 0 and action_l is not None and start_l
    attempt_l = _attempt_from_action(action_l)
    old = time.time() - 4 * 3600.0 - 10.0
    anchor_lexp = _rewrite_anchor_fields(
        fx_lexp['local'], created_epoch=old, created_at=dp._now_iso(old))
    before_lexp = anchor_lexp.read_bytes()
    launch_l, marker_l = _run_launch_direct(
        project, tag_lexp, 'resume', 'fit', attempt_l, sleep_ms=100, rc=0)
    assert launch_l.returncode == 5
    assert 'wall_cap_expired' in launch_l.stderr
    assert not (marker_l / 'started.txt').exists()
    assert not _receipt_path(project, tag_lexp, attempt_l).exists()
    assert anchor_lexp.read_bytes() == before_lexp
    assert not (fx_lexp['local'] / 'STOP').exists()


def test_e4_ps1_wsl_anchor_handoff_bc_eval_resume(monkeypatch):
    base, win_base = _ps_temp_base()
    project = _ps_project(base, win_base)
    monkeypatch.setattr(sys.modules[__name__], 'FIXTURE_COMMIT', project['head'])

    # Positive cross-label bc_eval resume keeps consumed time and effective cap.
    tag_src = 'dual_rate_e_pair_s2_20261222_201001'
    tag_tgt = 'dual_rate_e_pair_s2_20261222_201002'
    fx_t, source, target, anchor = _make_wsl_handoff_resume_fixture(
        project, tag_src, tag_tgt, anchor_age_s=60.0, wait_s=600.0,
        source_elapsed_s=3600.0)
    anchor_path = target / 'launch_anchor.json'
    before = anchor_path.read_bytes()
    assert anchor['deployment_root'] == str(project['local_proj'].resolve())
    assert anchor['handoff']['source_elapsed_s'] == pytest.approx(3600.0)
    assert anchor['handoff']['inter_stage_wait_s'] == pytest.approx(600.0)
    assert anchor['handoff']['inter_stage_wait_policy'] == 'counted'
    assert anchor['handoff']['cumulative_total_s'] == pytest.approx(5400.0)
    assert anchor['handoff']['target_stage_cap_s'] == pytest.approx(7200.0)
    assert anchor['handoff']['effective_wall_cap_s'] == pytest.approx(1200.0)
    res, action, _, start_called = _run_ps_stub(
        project, fx_t, tag_tgt, 'resume', 'bc_eval',
        task_exists=True, launch_approved=False)
    assert res.returncode == 0 and action is not None and start_called
    attempt = _attempt_from_action(action)
    launch, marker = _run_launch_direct(
        project, tag_tgt, 'resume', 'bc_eval', attempt, sleep_ms=100, rc=0)
    assert launch.returncode == 0, launch.stderr
    started = marker / 'started.txt'
    assert started.is_file()
    assert started.read_text(encoding='ascii').strip() == \
        f'{tag_tgt}|resume|bc_eval'
    receipt_path = _receipt_path(project, tag_tgt, attempt)
    assert _wait_file(receipt_path, timeout=12)
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    assert receipt['mode'] == 'resume' and receipt['stop_after'] == 'bc_eval'
    assert receipt['inner_returncode'] == 0
    verify = _run_verify(project, tag_tgt, 'resume', 'bc_eval', attempt)
    assert verify.returncode == 0
    assert 'EXPERIMENT_COMPLETE=false' in verify.stdout
    assert anchor_path.read_bytes() == before
    kept = json.loads(anchor_path.read_text(encoding='utf-8'))
    assert kept['handoff']['effective_wall_cap_s'] == pytest.approx(1200.0)
    assert kept['handoff']['source_elapsed_s'] == pytest.approx(3600.0)
    assert kept['handoff']['inter_stage_wait_s'] == pytest.approx(600.0)

    # Expired effective cap (below stage cap) is rejected using effective cap.
    tag_src2 = 'dual_rate_e_pair_s2_20261222_201003'
    tag_tgt2 = 'dual_rate_e_pair_s2_20261222_201004'
    fx_t2, source2, target2, anchor2 = _make_wsl_handoff_resume_fixture(
        project, tag_src2, tag_tgt2, anchor_age_s=1300.0, wait_s=600.0,
        source_elapsed_s=3600.0)
    anchor_path2 = target2 / 'launch_anchor.json'
    before2 = anchor_path2.read_bytes()
    assert anchor2['handoff']['effective_wall_cap_s'] == pytest.approx(1200.0)
    assert anchor2['wall_cap_s'] == pytest.approx(7200.0)
    res2, action2, _, start2 = _run_ps_stub(
        project, fx_t2, tag_tgt2, 'resume', 'bc_eval',
        task_exists=True, launch_approved=False)
    assert res2.returncode == 4
    assert action2 is None and not start2
    assert anchor_path2.read_bytes() == before2
    assert (target2 / 'STOP').is_file()
