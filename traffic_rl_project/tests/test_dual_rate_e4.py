"""E4 dual-rate F/R offline synthetic acceptance (no env.step / real training)."""
import copy
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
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
    expert_label_from_detail, fast_chase_bc_judge,
    fast_chase_bc_proposed_gate, split_fast_chase_time_blocks,
)
from scripts.probes.paired_reward_collector import Recorder, decision_sums

V_MIN, V_MAX = 11.111, 20.833333333333332
FIXTURE_COMMIT = 'a' * 40
TEST_T0 = time.time() - 60.0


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
            'fast_chase_bc_samples': 2048,
        })
        (arm_dir / 'bc_collect.done.json').write_text(json.dumps({
            'n_samples': n_samples, 'obs_dim': 12, 'act_dim': 2,
            'slow_data_sha256': slow_hash, 'weights_sha256': weights_hash,
            'episodes': 1, 'max_steps': 31500,
            'fast_chase_collected': True,
            'fast_chase_labels_sha256': labels_sha,
            'follower_chase_fast_policy': True,
            'follower_chase_fast_supply': 'learned'}), encoding='utf-8')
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
    if arm == 'F':
        fast_agent = FastChaseAgent(
            num_followers=2, obs_dim=8, v_min=V_MIN, v_max=V_MAX,
            device='cpu', epochs=1, batch_size=2, rng_seed=1000005)
        payload, split_meta, labels_sha = _fast_labels_and_split(fast_agent)
        np.savez_compressed(arm_dir / 'bc_fast_labels.npz', **payload)
        (arm_dir / 'bc_fast_split.json').write_text(
            json.dumps(split_meta), encoding='utf-8')
        fast_sha = labels_sha
    (arm_dir / 'bc_collect.done.json').write_text(json.dumps({
        'n_samples': n_samples, 'obs_dim': 12, 'act_dim': 2,
        'slow_data_sha256': slow_hash, 'weights_sha256': weights_hash,
        'episodes': 1, 'max_steps': 31500,
        'fast_chase_collected': arm == 'F',
        'fast_chase_labels_sha256': fast_sha,
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': 'learned' if arm == 'F' else 'rule'}),
        encoding='utf-8')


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

    with _coordinator_lock(root):
        dp._ensure_update_arm(
            root, 'F', no_worker, lambda: t0 + 100.0,
            reward_pilot.evaluate_checkpoint)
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
    with _coordinator_lock(root):
        dp._ensure_update_arm(
            root, 'F', no_worker, lambda: t0 + 200.0,
            reward_pilot.evaluate_checkpoint)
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
    # Explicit stop-after is threaded from PS1 into VBS and Python.
    assert "dual_rate_pair.vbs`\" $Tag resume $StopAfter" in ps1
    assert "dual_rate_pair.vbs`\" $Tag run $StopAfter" in ps1
    assert "ValidateSet('collect','fit','bc_eval','full')" in ps1
    assert 'Set-ScheduledTask -TaskName $task -Action $resumeAction' in ps1
    assert 'Set-ScheduledTask -TaskName $task -Action $runAction' in ps1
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
    assert 'vbs`" $Tag run $StopAfter' in ps1
    assert 'vbs`" $Tag resume $StopAfter' in ps1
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
