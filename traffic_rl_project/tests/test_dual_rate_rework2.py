"""Second rework acceptance tests: atomic abnormal loading, expert duplicate
detection per raw-step group, and collector rule-only arm rejection.
"""
import copy
import random
import sys
from pathlib import Path

import numpy as np
import pytest
import torch
import yaml

from src.algorithms.fast_chase_agent import FastChaseAgent
from src.algorithms.mappo_agent import MAPPOAgent
from src.trainer.dual_rate import DualRateFleetAgent
from src.trainer.specs.fast_chase_spec import (
    compute_fast_chase_input_standardization,
    split_fast_chase_time_blocks,
)
import scripts.probes.paired_reward_collector as collector


_DEFAULT_FAST_INPUT_TRAIN_OBS = np.array([
    [100.0, 5000.0, 15.0, 14.0, 100.0, 1.0, 0.0, 0.0],
    [120.0, 5200.0, 17.0, 15.0, 110.0, 1.0, 1.0, 1.0],
    [90.0, 4800.0, 13.0, 12.0, 90.0, 0.0, 0.0, 1.0],
    [110.0, 5100.0, 16.0, 16.0, 105.0, 1.0, 1.0, 0.0],
], dtype=np.float32)


def _standardized_fast_agent(**kwargs):
    agent = FastChaseAgent(**kwargs)
    agent.bind_input_standardization(
        compute_fast_chase_input_standardization(_DEFAULT_FAST_INPUT_TRAIN_OBS))
    return agent


def _bundle(supply='learned'):
    slow = MAPPOAgent(
        num_drones=3, obs_per_drone=12, act_per_drone=2, device='cpu',
        critic='per_agent', decision_interval=10, physics_dt=0.1,
        learning_rate=1e-4, epochs=1, batch_size=1,
    )
    fast = None
    if supply == 'learned':
        fast = _standardized_fast_agent(
            num_followers=2, v_min=11.111, v_max=75.0 / 3.6,
            device='cpu', epochs=1, batch_size=1, rng_seed=17,
        )
    return DualRateFleetAgent(slow, fast, supply)


def _capture(bundle):
    return {
        'slow_policy': {k: v.detach().clone() for k, v in bundle.slow.policy.state_dict().items()},
        'slow_value': {k: v.detach().clone() for k, v in bundle.slow.value.state_dict().items()},
        'slow_opt': copy.deepcopy(bundle.slow.optimizer.state_dict()),
        'slow_vn': (bundle.slow.value_norm.mean, bundle.slow.value_norm.std,
                    bundle.slow.value_norm.count),
        'slow_rms': (bundle.slow.reward_rms.mean, bundle.slow.reward_rms.var,
                     bundle.slow.reward_rms.count),
        'slow_step': bundle.slow.training_step,
        'torch': torch.get_rng_state().clone(),
        'np': copy.deepcopy(np.random.get_state()),
        'py': random.getstate(),
    }


def _capture_fast(bundle):
    if bundle.fast is None:
        return None
    f = bundle.fast
    return {
        'policy': {k: v.detach().clone() for k, v in f.policy.state_dict().items()},
        'value': {k: v.detach().clone() for k, v in f.value.state_dict().items()},
        'opt': copy.deepcopy(f.optimizer.state_dict()),
        'vn': (f.value_norm.mean, f.value_norm.std, f.value_norm.count),
        'rms': (f.reward_rms.mean, f.reward_rms.var, f.reward_rms.count),
        'step': f.training_step,
        'rng': f._rng.get_state().clone(),
        'np_rng': copy.deepcopy(f._np_rng.get_state()),
    }


def _equal_nested(a, b, path='root'):
    if isinstance(a, torch.Tensor):
        assert torch.is_tensor(b) and tuple(a.shape) == tuple(b.shape), path
        assert torch.equal(a.detach().cpu(), b.detach().cpu()), path
    elif isinstance(a, np.ndarray):
        assert isinstance(b, np.ndarray), path
        assert np.array_equal(a, b), path
    elif isinstance(a, dict):
        assert isinstance(b, dict) and set(a) == set(b), path
        for k in a:
            _equal_nested(a[k], b[k], f'{path}.{k}')
    elif isinstance(a, (list, tuple)):
        assert type(a) is type(b) and len(a) == len(b), path
        for i, (va, vb) in enumerate(zip(a, b)):
            _equal_nested(va, vb, f'{path}[{i}]')
    else:
        assert a == b, path


def _assert_bundle_unchanged(before, before_fast, bundle):
    _equal_nested(before, _capture(bundle), 'slow')
    _equal_nested(before_fast, _capture_fast(bundle), 'fast')


def _mutate_missing_slow_sig(ck):
    ck.pop('model_signature', None)


def _mutate_missing_fast_opt(ck):
    ck['fast_chase'].pop('fast_optimizer_state_dict', None)


def _mutate_missing_fast_torch_rng(ck):
    ck['fast_chase'].pop('fast_torch_rng_state', None)


def _mutate_missing_fast_np_rng(ck):
    ck['fast_chase'].pop('fast_np_rng_state', None)


def _mutate_fast_vmin_nan(ck):
    ck['fast_chase']['model_signature']['v_min'] = float('nan')


def _mutate_fast_weight_none(ck):
    key = next(iter(ck['fast_chase']['fast_policy_state_dict']))
    ck['fast_chase']['fast_policy_state_dict'][key] = None


def _mutate_fast_opt_empty_groups(ck):
    ck['fast_chase']['fast_optimizer_state_dict']['param_groups'] = []


def _mutate_fast_rng_bad(ck):
    ck['fast_chase']['fast_torch_rng_state'] = torch.zeros(1, dtype=torch.uint8)


def _mutate_slow_weight_none(ck):
    key = next(iter(ck['policy_state_dict']))
    ck['policy_state_dict'][key] = None


@pytest.mark.parametrize('case,mutator', [
    ('missing_slow_signature', _mutate_missing_slow_sig),
    ('missing_fast_optimizer', _mutate_missing_fast_opt),
    ('missing_fast_torch_rng', _mutate_missing_fast_torch_rng),
    ('missing_fast_np_rng', _mutate_missing_fast_np_rng),
    ('fast_vmin_nan', _mutate_fast_vmin_nan),
    ('fast_weight_none', _mutate_fast_weight_none),
    ('fast_opt_empty_groups', _mutate_fast_opt_empty_groups),
    ('fast_rng_bad', _mutate_fast_rng_bad),
    ('slow_weight_none', _mutate_slow_weight_none),
])
def test_abnormal_full_load_rejected_without_partial_write(tmp_path, case, mutator):
    source = _bundle('learned')
    cfg_path = tmp_path / 'base.pt'
    source.save(str(cfg_path), metadata={'kind': 'test'})
    raw = torch.load(cfg_path, map_location='cpu', weights_only=False)
    mutator(raw)
    bad_path = tmp_path / f'{case}.pt'
    torch.save(raw, bad_path)

    target = _bundle('learned')
    before = _capture(target)
    before_fast = _capture_fast(target)
    with pytest.raises(Exception):
        target.load(str(bad_path))
    _assert_bundle_unchanged(before, before_fast, target)


def test_weights_only_legacy_and_rule_composite_positives(tmp_path):
    learned = _bundle('learned')
    p = tmp_path / 'learned.pt'
    learned.save(str(p), metadata={'kind': 'test'})
    wo = _bundle('learned')
    wo.load(str(p), weights_only=True)
    assert not wo.slow.optimizer.state and not wo.fast.optimizer.state
    _equal_nested({k: v.detach() for k, v in learned.slow.policy.state_dict().items()},
                  wo.slow.policy.state_dict(), 'wo.slow')
    _equal_nested({k: v.detach() for k, v in learned.fast.policy.state_dict().items()},
                  wo.fast.policy.state_dict(), 'wo.fast')

    old = _bundle('rule')
    old_slow = old.slow
    old_path = tmp_path / 'old_slow.pt'
    old_slow.save(str(old_path), metadata={'kind': 'test'})
    raw_old = MAPPOAgent(
        num_drones=3, obs_per_drone=12, act_per_drone=2, device='cpu',
        critic='per_agent', decision_interval=10, physics_dt=0.1,
    )
    raw_old.load(str(old_path))
    rule = _bundle('rule')
    rule.load(str(old_path))
    _equal_nested(old_slow.policy.state_dict(), rule.slow.policy.state_dict(), 'old')

    rule_ckpt = tmp_path / 'rule.pt'
    old.save(str(rule_ckpt), metadata={'kind': 'test'})
    rule2 = _bundle('rule')
    rule2.load(str(rule_ckpt))
    _equal_nested(old_slow.policy.state_dict(), rule2.slow.policy.state_dict(), 'rule')

    # Pure legacy slow package without a model signature remains loadable by
    # both raw MAPPO and explicit rule arm.
    legacy_raw = old_slow._checkpoint_payload()
    legacy_raw.pop('model_signature', None)
    legacy_path = tmp_path / 'legacy_no_sig.pt'
    torch.save(legacy_raw, legacy_path)
    raw_old2 = MAPPOAgent(
        num_drones=3, obs_per_drone=12, act_per_drone=2, device='cpu',
        critic='per_agent', decision_interval=10, physics_dt=0.1,
    )
    raw_old2.load(str(legacy_path))
    rule3 = _bundle('rule')
    rule3.load(str(legacy_path))
    _equal_nested(old_slow.policy.state_dict(), rule3.slow.policy.state_dict(), 'legacy')


@pytest.mark.parametrize('case', [
    'fast_policy_none', 'fast_rng_bad', 'fast_rng_missing', 'slow_policy_none',
])
def test_worker_payload_rejected_atomically(case):
    parent = _bundle('learned')
    payload = copy.deepcopy(parent.weights_payload())
    if case == 'fast_policy_none':
        key = next(iter(payload['fast']['policy']))
        payload['fast']['policy'][key] = None
    elif case == 'fast_rng_bad':
        payload['fast']['torch_rng_state'] = torch.zeros(1, dtype=torch.uint8)
    elif case == 'fast_rng_missing':
        payload['fast'].pop('torch_rng_state')
    else:
        key = next(iter(payload['slow']['policy']))
        payload['slow']['policy'][key] = None
    worker = _bundle('learned')
    before = _capture(worker)
    before_fast = _capture_fast(worker)
    with pytest.raises(Exception):
        worker.load_weights_payload(payload)
    _assert_bundle_unchanged(before, before_fast, worker)


def _dup_fixture(n):
    step = np.repeat(np.tile(np.arange(n), 2), 2)
    obs = np.zeros((len(step), 8), dtype=np.float32)
    obs[:, 0] = step
    obs[:, 7] = np.arange(len(step)) % 2
    return obs, (step % 2).astype(np.int64), (step % 7) / 7.0, np.arange(len(step)) // 2


@pytest.mark.parametrize('n', [512, 513, 1024, 1280])
def test_split_rejects_repeated_trajectory_per_raw_step_group(n):
    obs, b, x, ids = _dup_fixture(n)
    with pytest.raises(ValueError, match='repeat|duplicat|trajectory'):
        split_fast_chase_time_blocks(obs, b, x, raw_step_ids=ids)


def test_split_single_group_overlap_and_no_overlap_positive():
    n_steps, followers = 7, 2
    step_ids = np.repeat(np.arange(n_steps), followers)
    follower_ids = np.tile(np.arange(followers), n_steps)
    obs = np.stack([
        step_ids.astype(float), follower_ids.astype(float),
        np.zeros(n_steps * followers), np.zeros(n_steps * followers),
        np.zeros(n_steps * followers), np.zeros(n_steps * followers),
        np.zeros(n_steps * followers), np.zeros(n_steps * followers),
    ], axis=1).astype(np.float32)
    b = np.zeros(n_steps * followers, dtype=np.int64)
    x = np.zeros(n_steps * followers, dtype=np.float64)
    ids = np.repeat(np.arange(n_steps), followers)
    # Copy raw step 2 content into holdout raw step 6 (unequal split 6/1).
    obs[6 * followers:7 * followers] = obs[2 * followers:3 * followers]
    with pytest.raises(ValueError, match='repeat|duplicat|trajectory'):
        split_fast_chase_time_blocks(
            obs, b, x, num_followers=followers,
            raw_step_ids=ids, block_steps=2, train_fraction=0.8)
    # No-overlap positive: unequal 8/2 raw-step split is returned with counts.
    n_steps2 = 10
    code = np.repeat(np.arange(n_steps2), followers)
    fol = np.tile(np.arange(followers), n_steps2)
    obs2 = np.stack([code.astype(float), fol.astype(float)] + [
        np.zeros(n_steps2 * followers)] * 6, axis=1).astype(np.float32)
    b2 = np.zeros(n_steps2 * followers, dtype=np.int64)
    x2 = np.zeros(n_steps2 * followers, dtype=np.float64)
    out = split_fast_chase_time_blocks(
        obs2, b2, x2, num_followers=followers,
        raw_step_ids=np.repeat(np.arange(n_steps2), followers),
        block_steps=4, train_fraction=0.8)
    assert out['train']['counts']['steps'] == 8
    assert out['holdout']['counts']['steps'] == 2
    assert out['train']['counts']['rows'] == 16
    assert out['holdout']['counts']['rows'] == 4


def _write_exp(path, fast_policy, supply):
    base = Path('outputs/checkpoints/formation_10kt_1plus108/'
                'handoff_traction_s2_20261218_100404/H1/experiment.yaml')
    raw = yaml.safe_load(base.read_text(encoding='utf-8'))
    raw['env_cfg']['follower_chase_fast_policy'] = bool(fast_policy)
    raw['env_cfg']['follower_chase_fast_supply'] = supply
    raw['env_cfg']['record_ed_audit'] = True
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding='utf-8')
    return path


class _ReachedRollout(Exception):
    pass


def _run_collector_entry(monkeypatch, tmp_path, tag, fast_policy, supply,
                         ckpt_path, rule_only):
    yaml_path = _write_exp(tmp_path / f'{tag}.yaml', fast_policy, supply)
    out = tmp_path / f'out_{tag}'
    argv = [
        'scripts/probes/paired_reward_collector.py',
        '--checkpoint', str(ckpt_path), '--experiment', str(yaml_path),
        '--eval-seed', '0', '--out-dir', str(out), '--max-steps', '1',
        '--fixed-speed', '60', '--smoke',
    ]
    if rule_only:
        argv.append('--rule-only')
    monkeypatch.setattr(sys, 'argv', argv)
    monkeypatch.setattr(collector, 'source_hashes', lambda: {})
    seen = {}

    def fake_rollout(env, policy, args, rng, act_interval=1):
        seen['callback'] = type(getattr(env, '_fast_chase_callback', None)).__name__
        seen['supply'] = getattr(env, 'follower_chase_fast_supply', None)
        seen['action'] = np.asarray(policy(env)).copy()
        raise _ReachedRollout()

    monkeypatch.setattr(collector.evaluation, 'rollout', fake_rollout)
    monkeypatch.setattr(collector.evaluation, 'RESULTS_DIR',
                        collector.evaluation.RESULTS_DIR)
    exc = None
    try:
        collector.main()
    except Exception as exc_:
        exc = exc_
    return exc, seen, out


def test_collector_rule_only_entry_rejects_learned_and_allows_other_arms(
        monkeypatch, tmp_path):
    learned = _bundle('learned')
    learned_ckpt = tmp_path / 'learned.pt'
    learned.save(str(learned_ckpt), metadata={'kind': 'test'})
    rule_bundle = _bundle('rule')
    rule_ckpt = tmp_path / 'rule.pt'
    rule_bundle.save(str(rule_ckpt), metadata={'kind': 'test'})
    old_slow = _bundle('rule').slow
    old_ckpt = tmp_path / 'old.pt'
    old_slow.save(str(old_ckpt), metadata={'kind': 'test'})

    # 1. --rule-only plus learned fast supply must refuse before rollout and
    #    record the reason in the interruption marker.
    exc, seen, out = _run_collector_entry(
        monkeypatch, tmp_path, 'mismatch', True, 'learned', learned_ckpt, True)
    assert isinstance(exc, (ValueError, SystemExit)), type(exc)
    assert not seen, 'mismatch must fail before rollout callback'
    msg = str(exc)
    assert '--rule-only' in msg and 'learned' in msg.lower()
    marker = out / 'ABORTED_BY_INTERRUPTION.txt'
    assert marker.is_file() and '--rule-only' in marker.read_text(encoding='utf-8')

    # 2. Legacy rule path (fast disabled) remains allowed.
    exc, seen, _ = _run_collector_entry(
        monkeypatch, tmp_path, 'legacy', False, 'rule', old_ckpt, True)
    assert isinstance(exc, _ReachedRollout)
    assert seen['callback'] == 'NoneType'
    assert np.all(seen['action'] == 0)

    # 3. Explicit rule arm remains allowed with rule provider.
    exc, seen, _ = _run_collector_entry(
        monkeypatch, tmp_path, 'rule', True, 'rule', rule_ckpt, True)
    assert isinstance(exc, _ReachedRollout)
    assert seen['callback'] == 'RuleFastProvider'
    assert np.all(seen['action'] == 0)

    # 4. Normal learned arm without --rule-only remains allowed.
    exc, seen, _ = _run_collector_entry(
        monkeypatch, tmp_path, 'learned', True, 'learned', learned_ckpt, False)
    assert isinstance(exc, _ReachedRollout)
    assert seen['callback'] == 'LearnedFastProvider'
