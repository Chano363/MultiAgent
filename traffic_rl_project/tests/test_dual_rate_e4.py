"""E4 dual-rate F/R offline synthetic acceptance (no env.step / real training)."""
import hashlib
import json
import os
import sys
import threading
import time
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
def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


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


def _write_approval(root, *, approved=True, gate=True):
    (Path(root) / 'owner_approval.json').write_text(json.dumps({
        'owner_approved': bool(approved),
        'criteria_approved': bool(approved),
        'scope': 'synthetic acceptance fixture'}), encoding='utf-8')
    (Path(root) / 'criteria.json').write_text(json.dumps({
        'approved': bool(gate),
        'status': 'APPROVED' if gate else 'DRAFT_PENDING',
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


def _prepare(tmp_path, tag='dual_rate_e_pair_s2_20261220_120000'):
    root = tmp_path / tag
    dp.prepare(root, synthetic=True)
    return root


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
    assert 'dual_rate_e_pair_s2_' in vbs and 'dual_rate_pair.py run' in vbs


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
                     clock=lambda: 1_800_000_000.0)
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
    assert json.loads(anchor)['created_epoch'] == 1_800_000_000.0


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
                     clock=lambda: 1_800_000_000.0)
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
                     clock=lambda: 1_800_000_000.0)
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
                     clock=lambda: 1_800_000_000.0)
    assert out['stage'] == 'bc_eval'
    assert calls_e == [('F', 'fit'), ('R', 'fit')]
    for arm in DUAL_RATE_ARMS:
        assert (root_e / arm / 'eval' / 'bc.json').is_file()
        assert (root_e / f'bc_evaluated.{arm}.json').is_file()
        assert not (root_e / arm / 'eval' / 'fixed_ep05.json').exists()
    assert (root_e / 'STOPPED_AFTER_bc_eval').is_file()

    # Missing approval/criteria refuses update stage and blocks later stages.
    root_a = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120013')
    calls_a = []
    with pytest.raises(RuntimeError, match='approval/criteria'):
        dp.execute(root_a, stop_after='full',
                   worker=_worker_factory(calls_a),
                   clock=lambda: 1_800_000_000.0)
    assert calls_a == [('F', 'fit'), ('R', 'fit')]
    assert (root_a / 'FAILED').is_file()
    for arm in DUAL_RATE_ARMS:
        assert (root_a / arm / 'eval' / 'bc.json').is_file()
        assert not (root_a / arm / 'eval' / 'fixed_ep05.json').exists()
        assert not (root_a / f'arm_update_verified.{arm}.json').exists()
    with pytest.raises(RuntimeError, match='refusing resume after FAILED'):
        dp.execute(root_a, resume=True, worker=_worker_factory([]),
                   clock=lambda: 1_800_000_000.0)


def test_e4_duplicate_trigger_and_cumulative_timeout(tmp_path, fake_collector,
                                                     monkeypatch):
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL',
                       str(tmp_path / 'ok_control.json'))
    (tmp_path / 'ok_control.json').write_text(json.dumps({'mode': 'ok'}),
                                              encoding='utf-8')
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_120020')
    _write_approval(root)
    calls = []
    t0 = 1_800_000_000.0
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
    t0 = 1_800_000_000.0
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
                   clock=lambda: 1_800_000_000.0)
    assert calls == [('F', 'fit'), ('R', 'fit')]
    assert (root / 'FAILED').is_file()
    for arm in DUAL_RATE_ARMS:
        assert not (root / arm / 'eval' / 'fixed_ep05.json').exists()
        assert not (root / arm / 'eval' / 'fixed_ep20.json').exists()
        assert not (root / f'arm_update_verified.{arm}.json').exists()
    assert not (root / 'FINISHED').exists()
    with pytest.raises(RuntimeError, match='refusing resume after FAILED'):
        dp.execute(root, resume=True, worker=_worker_factory([]),
                   clock=lambda: 1_800_000_000.0)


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
    root = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_150101')
    calls = []
    t0 = 1_800_000_000.0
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
               clock=lambda: 1_800_000_000.0)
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
    root2 = tmp_path / 'dual_rate_e_pair_s2_20261220_150104'
    root2.mkdir()
    for arm in DUAL_RATE_ARMS:
        p = root2 / arm / 'experiment.yaml'
        p.parent.mkdir(parents=True)
        p.write_text(yaml.safe_dump(design(root2, arm, parallel=True),
                                    sort_keys=False), encoding='utf-8')
    for flag in ('gate.ok', 'launched', 'launch_anchor.json'):
        (root2 / flag).write_text('{}\n', encoding='utf-8')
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
    t0 = 1_800_000_000.0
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
    t0 = 1_800_000_000.0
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
               clock=lambda: 1_800_000_000.0)
    before = {str(p.relative_to(root)): _sha(p)
              for p in sorted(root.rglob('*')) if p.is_file()
              and p.name in ('bc_slow_data.npz', 'bc_fast_labels.npz',
                             'bc_fast_split.json', 'bc_weight_stats.json',
                             'bc_collect.done.json')}
    with pytest.raises(RuntimeError, match='collect-stage stop'):
        dp.execute(root, resume=True, stop_after='fit',
                   worker=_worker_factory([]), clock=lambda: 1_800_000_000.0)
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
    assert 'dual_rate_pair.vbs`" $Tag resume' in ps1
    assert 'Set-ScheduledTask -TaskName $task -Action $resumeAction' in ps1
    assert 'Set-ScheduledTask -TaskName $task -Action $runAction' in ps1
    assert 'rc = sh.Run(' in vbs
    assert 'dual_rate_pair.py resume ' in vbs
    assert ', 0, True)' in vbs
    assert ', 0, False)' not in vbs
    assert 'WScript.Quit rc' in vbs


def test_e4_entry_rejects_actual_dual_config_bypass_and_requires_resume(
        tmp_path, monkeypatch):
    root = tmp_path / 'dual_rate_e_pair_s2_20261220_160001'
    for arm in DUAL_RATE_ARMS:
        p = root / arm / 'experiment.yaml'
        p.parent.mkdir(parents=True)
        p.write_text(yaml.safe_dump(design(root, arm, parallel=True),
                                    sort_keys=False), encoding='utf-8')
    for flag in ('gate.ok', 'launched', 'launch_anchor.json'):
        (root / flag).write_text('{}\n', encoding='utf-8')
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
    # (the fuller TrainRunner/gate path is exercised by the next test).
    legal = parse_experiment_yaml(cfg_path)
    legal.resume = str(own_ckpt)
    legal.resume_weights_only = True
    with patch.dict(os.environ, DUAL_RATE_STAGE=''):
        assert e4.dual_rate_entry_guard(legal) == ('', True, False)
    with patch.dict(os.environ, DUAL_RATE_STAGE='collect'):
        assert e4.dual_rate_entry_guard(parse_experiment_yaml(cfg_path)) == (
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
            root, 'F', 'bc', evaluator, lambda: 1_800_000_000.0)
    assert evaluator.call_count == 0
    restore()
    assert e4.verify_dual_rate_eval(root, 'F', 'bc', require_marker=False)

    # New evaluation rejects the same wrong period before writing markers.
    root2 = _prepare(tmp_path, 'dual_rate_e_pair_s2_20261220_160003')
    _write_synthetic_arm(root2, 'F')
    _write_synthetic_arm(root2, 'R')
    control = tmp_path / 'control_wrong_interval.json'
    control.write_text(json.dumps({'mode': 'ok', 'steps': 63,
                                   'decision_interval': 1}),
                       encoding='utf-8')
    monkeypatch.setenv('DUAL_RATE_FAKE_CONTROL', str(control))
    cfg_f = parse_experiment_yaml(root2 / 'F' / 'experiment.yaml')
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
