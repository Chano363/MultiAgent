"""Isolated tests for fast-chase eight-field input standardization.

No real environment step, training window, cloud resource or task is used.
Synthetic fixtures are exercised through the production FastChaseAgent,
DualRateFleetAgent, fast_chase_spec and fleet_spec entry points.
"""
import contextlib
import copy
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

from src.algorithms.fast_chase_agent import (
    FAST_CHASE_INPUT_STD_SCALE_FLOOR, FAST_CHASE_INPUT_STD_SCHEMA,
    FAST_CHASE_OBS_DIM, FAST_CHASE_OBS_FIELDS, FastChaseAgent,
    FastChasePolicyNetwork, canonical_fast_chase_input_std_digest,
    validate_fast_chase_input_std_metadata,
)
from src.algorithms.mappo_agent import MAPPOAgent
from src.trainer.dual_rate import DualRateFleetAgent
from src.trainer.specs.fast_chase_spec import (
    compute_fast_chase_input_standardization,
    fast_chase_bc_judge, fast_chase_bc_loss, fit_fast_chase_bc,
    split_fast_chase_time_blocks,
)
from src.trainer.specs.fleet_spec import warm_start_decompose_bc

TRAIN_OBS = np.array([
    [100.0, 5000.0, 15.0, 14.0, 100.0, 1.0, 0.0, 0.0],
    [120.0, 5200.0, 17.0, 16.0, 110.0, 1.0, 1.0, 0.0],
    [140.0, 5400.0, 19.0, 18.0, 120.0, 1.0, 0.0, 0.0],
    [160.0, 5600.0, 21.0, 20.0, 130.0, 1.0, 1.0, 0.0],
], dtype=np.float32)


def _meta(train_obs=None, **kwargs):
    return compute_fast_chase_input_standardization(
        TRAIN_OBS if train_obs is None else train_obs, **kwargs)


def _fast_agent(meta=None, **kwargs):
    agent = FastChaseAgent(num_followers=2, device='cpu', epochs=1,
                           batch_size=2, **kwargs)
    agent.bind_input_standardization(_meta() if meta is None else meta)
    return agent


def _slow_agent():
    return MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,
                      device='cpu', critic='per_agent', decision_interval=10,
                      physics_dt=0.1, epochs=1, batch_size=2)


def _bound_bundle(meta=None):
    return DualRateFleetAgent(_slow_agent(), _fast_agent(meta), 'learned')


def _tamper_meta(meta, mutate):
    out = copy.deepcopy(meta)
    mutate(out)
    out['digest'] = canonical_fast_chase_input_std_digest(out)
    return out


# ---------------------------------------------------------------------------
# Statistics: float64, train-only, constant column, boundaries, digest
# ---------------------------------------------------------------------------
def test_compute_standardization_float64_hand_calc_constant_and_digest():
    meta = _meta()
    arr64 = TRAIN_OBS.astype(np.float64)
    expected_mean = arr64.mean(axis=0)
    expected_std = arr64.std(axis=0, ddof=0)
    expected_scale = np.maximum(expected_std, FAST_CHASE_INPUT_STD_SCALE_FLOOR)
    assert meta['schema'] == FAST_CHASE_INPUT_STD_SCHEMA
    assert meta['fields'] == list(FAST_CHASE_OBS_FIELDS)
    assert meta['obs_dim'] == 8
    assert meta['stat_dtype'] == 'float64'
    assert meta['std_ddof'] == 0
    assert meta['scale_floor'] == 1e-6
    assert meta['n_train_rows'] == 4
    assert meta['train_row_slice'] == [0, 4]
    assert meta['holdout_start_row'] == 4
    assert np.array_equal(np.asarray(meta['mean']), expected_mean)
    assert np.array_equal(np.asarray(meta['std']), expected_std)
    assert np.array_equal(np.asarray(meta['scale']), expected_scale)
    # Columns 5 and 7 are constant in this fixture and get exactly the floor.
    assert meta['constant_columns'] == [
        FAST_CHASE_OBS_FIELDS[5], FAST_CHASE_OBS_FIELDS[7]]
    assert meta['scale_floored_columns'] == meta['constant_columns']
    for j in (5, 7):
        assert meta['std'][j] == 0.0
        assert meta['scale'][j] == 1e-6
    assert len(meta['digest']) == 64
    assert meta['digest'] == canonical_fast_chase_input_std_digest(meta)
    assert validate_fast_chase_input_std_metadata(meta) == meta

    with pytest.raises(ValueError):
        compute_fast_chase_input_standardization(np.zeros((0, 8), np.float64))
    with pytest.raises(ValueError):
        compute_fast_chase_input_standardization(np.zeros((4, 7), np.float64))
    with pytest.raises(ValueError):
        compute_fast_chase_input_standardization(
            np.full((4, 8), np.nan, dtype=np.float64))
    with pytest.raises(ValueError):
        compute_fast_chase_input_standardization(
            np.full((4, 8), np.inf, dtype=np.float32))
    with pytest.raises(ValueError):
        compute_fast_chase_input_standardization(
            TRAIN_OBS, fields=list(reversed(FAST_CHASE_OBS_FIELDS)))
    with pytest.raises(ValueError):
        compute_fast_chase_input_standardization(
            TRAIN_OBS, split_meta={'train_row_slice': [0, 3],
                                   'holdout_start_row': 4})


def test_split_metadata_boundary_is_recorded_and_holdout_is_not_used():
    n_steps, followers = 10, 2
    obs = np.random.RandomState(8).randn(n_steps * followers, 8).astype(np.float32)
    obs[:, 5] = 0.25
    b = np.zeros(n_steps * followers, dtype=np.int64)
    x = np.zeros(n_steps * followers, dtype=np.float64)
    ids = np.repeat(np.arange(n_steps), followers)
    split = split_fast_chase_time_blocks(
        obs, b, x, num_followers=followers, raw_step_ids=ids,
        block_steps=4, train_fraction=0.8)
    split_meta = {
        'schema': split['schema'], 'num_followers': followers,
        'block_steps': split['block_steps'], 'n_blocks': split['n_blocks'],
        'split_block': split['split_block'], 'train_fraction': 0.8,
        'total_steps': n_steps, 'total_rows': n_steps * followers,
        'holdout_start_step': len(split['train']['step_indices']),
        'holdout_start_row': len(split['train']['row_indices']),
        'train_row_slice': [0, len(split['train']['row_indices'])],
        'holdout_row_slice': [len(split['train']['row_indices']),
                              n_steps * followers],
    }
    meta = compute_fast_chase_input_standardization(
        split['train']['obs'], split_meta=split_meta)
    assert meta['n_train_rows'] == len(split['train']['row_indices']) == 16
    assert meta['train_row_slice'] == [0, 16]
    assert meta['holdout_start_row'] == 16
    assert meta['holdout_start_step'] == 8
    assert meta['total_rows'] == 20
    assert meta['holdout_row_slice'] == [16, 20]
    assert meta['split_schema'] == 'contiguous_time_blocks_v1'
    assert meta['constant_columns'] == ['target_valid']

    # Changing only holdout rows leaves train statistics and train outputs equal.
    obs_hold_changed = obs.copy()
    obs_hold_changed[split_meta['holdout_row_slice'][0]:] += 1.0e5
    split2 = split_fast_chase_time_blocks(
        obs_hold_changed, b, x, num_followers=followers, raw_step_ids=ids,
        block_steps=4, train_fraction=0.8)
    assert np.array_equal(split2['train']['obs'], split['train']['obs'])
    meta2 = compute_fast_chase_input_standardization(
        split2['train']['obs'], split_meta=split_meta)
    assert meta2 == meta
    a1 = _fast_agent(meta)
    a2 = _fast_agent(meta2)
    train_x = split['train']['obs']
    out1 = a1.act(train_x, deterministic=True)
    out2 = a2.act(train_x, deterministic=True)
    for key in ('b', 'z', 'x', 'v_req_mps', 'log_prob', 'entropy', 'value'):
        assert np.array_equal(out1[key], out2[key]), key

    # Changing training rows changes statistics and digest as expected.
    obs_train_changed = obs.copy()
    obs_train_changed[:split_meta['holdout_start_row'], 1] += 1000.0
    split3 = split_fast_chase_time_blocks(
        obs_train_changed, b, x, num_followers=followers, raw_step_ids=ids,
        block_steps=4, train_fraction=0.8)
    meta3 = compute_fast_chase_input_standardization(
        split3['train']['obs'], split_meta=split_meta)
    assert meta3['mean'][1] != pytest.approx(meta['mean'][1], abs=1e-6)
    assert meta3['digest'] != meta['digest']
    # Holdout values remain extreme in a finite forward and never leak into stats.
    a3 = _fast_agent(meta3)
    out3 = a3.act(np.repeat(obs_hold_changed[split_meta['holdout_row_slice'][0]:][:2],
                            repeats=2, axis=0), deterministic=True)
    assert np.isfinite(out3['v_req_mps']).all()
    assert np.isfinite(out3['log_prob']).all()


# ---------------------------------------------------------------------------
# Forward normalization, hooks, unbound failure, buffers, BC fit path
# ---------------------------------------------------------------------------
def test_metadata_validation_rejects_missing_fields_bad_shapes_and_digest():
    meta = _meta()
    bad_cases = []
    missing = copy.deepcopy(meta)
    missing.pop('mean')
    bad_cases.append(('missing field', missing))
    reordered = copy.deepcopy(meta)
    reordered['fields'] = list(reversed(FAST_CHASE_OBS_FIELDS))
    bad_cases.append(('field order', reordered))
    wrong_shape = _tamper_meta(meta, lambda m: m.__setitem__('mean', m['mean'][:7]))
    bad_cases.append(('shape', wrong_shape))
    nan_mean = copy.deepcopy(meta)
    nan_mean['mean'][0] = float('nan')
    bad_cases.append(('non-finite', nan_mean))
    negative_scale = _tamper_meta(
        meta, lambda m: m['scale'].__setitem__(0, -1.0))
    bad_cases.append(('scale', negative_scale))
    below_floor = _tamper_meta(
        meta, lambda m: m['scale'].__setitem__(0, 1e-7))
    bad_cases.append(('floor', below_floor))
    wrong_digest = copy.deepcopy(meta)
    wrong_digest['digest'] = '0' * 64
    bad_cases.append(('digest', wrong_digest))
    for label, bad in bad_cases:
        with pytest.raises(ValueError):
            validate_fast_chase_input_std_metadata(bad)
        with pytest.raises(ValueError):
            FastChasePolicyNetwork(input_standardization=bad)

    # Non-finite observations and labels fail closed in the BC path too.
    agent = _fast_agent()
    bad_obs = TRAIN_OBS[:2].copy()
    bad_obs[0, 3] = np.nan
    with pytest.raises(ValueError, match='non-finite'):
        fast_chase_bc_loss(agent, bad_obs, np.array([0, 1], np.int64),
                           np.array([0.0, 0.5], np.float64))
    with pytest.raises(ValueError, match='non-finite'):
        fast_chase_bc_loss(agent, TRAIN_OBS[:2], np.array([0, 1], np.int64),
                           np.array([0.0, np.nan], np.float64))


def test_unbound_policy_fails_closed_and_hook_sees_one_transform():
    policy = FastChasePolicyNetwork()
    assert policy.input_mean.dtype == torch.float64
    assert policy.input_scale.dtype == torch.float64
    assert policy.input_mean.shape == (FAST_CHASE_OBS_DIM,)
    assert not policy._input_norm_ready
    assert 'input_mean' not in dict(policy.named_parameters())
    assert 'input_scale' not in dict(policy.named_parameters())
    obs_t = torch.tensor(TRAIN_OBS[:2], dtype=torch.float32)
    with pytest.raises(RuntimeError, match='not bound'):
        policy(obs_t)

    unbound = FastChaseAgent(num_followers=2, device='cpu', epochs=1, batch_size=2)
    with pytest.raises(RuntimeError, match='not bound'):
        unbound.act(TRAIN_OBS[:2], deterministic=True)
    with pytest.raises(RuntimeError, match='not bound'):
        unbound.get_log_prob_and_entropy(
            TRAIN_OBS[:2], np.array([0, 1], np.int64), np.zeros(2, np.float32))
    with pytest.raises(RuntimeError, match='not bound'):
        fast_chase_bc_loss(unbound, TRAIN_OBS[:2], np.zeros(2, np.int64),
                           np.zeros(2, np.float64))
    with pytest.raises(RuntimeError, match='not bound'):
        fit_fast_chase_bc(unbound, TRAIN_OBS[:2], np.zeros(2, np.int64),
                          np.zeros(2, np.float64), epochs=1)
    with pytest.raises(RuntimeError, match='not bound'):
        fast_chase_bc_judge(unbound, TRAIN_OBS[:2], np.zeros(2, np.int64),
                            np.zeros(2, np.float64))
    with pytest.raises(RuntimeError, match='not bound'):
        DualRateFleetAgent(_slow_agent(), unbound, 'learned').weights_payload()
    with tempfile_path() as path:
        with pytest.raises(RuntimeError, match='not bound'):
            unbound.save(str(path))
        assert not path.exists()

    meta = _meta()
    policy.set_input_standardization(meta)
    assert policy._input_norm_ready
    assert torch.equal(
        policy.input_mean,
        torch.tensor(meta['mean'], dtype=torch.float64))
    assert torch.equal(
        policy.input_scale,
        torch.tensor(meta['scale'], dtype=torch.float64))
    captured = []
    hook = policy.backbone[0].register_forward_hook(
        lambda module, inputs, output: captured.append(inputs[0].detach().clone()))
    try:
        with torch.no_grad():
            policy(obs_t)
    finally:
        hook.remove()
    assert len(captured) == 1
    expected = ((TRAIN_OBS[:2].astype(np.float64)
                 - np.asarray(meta['mean'], dtype=np.float64))
                / np.asarray(meta['scale'], dtype=np.float64)).astype(np.float32)
    assert np.array_equal(captured[0].numpy(), expected)
    assert not np.array_equal(captured[0].numpy(), TRAIN_OBS[:2])

    # Value network input stays raw (value network is not standardized).
    agent = _fast_agent(meta)
    value_inputs = []
    vhook = agent.value.net[0].register_forward_hook(
        lambda module, inputs, output: value_inputs.append(
            inputs[0].detach().clone()))
    try:
        out = agent.act(TRAIN_OBS[:2], deterministic=True)
    finally:
        vhook.remove()
    assert len(value_inputs) == 1
    assert np.array_equal(value_inputs[0].numpy(), TRAIN_OBS[:2])
    assert np.isfinite(out['v_req_mps']).all()

    # Exact one-transform hook count for normal action path as well.
    captured.clear()
    hook = agent.policy.backbone[0].register_forward_hook(
        lambda module, inputs, output: captured.append(inputs[0].detach().clone()))
    try:
        agent.act(TRAIN_OBS[:2], deterministic=False)
    finally:
        hook.remove()
    assert len(captured) == 1
    assert np.array_equal(captured[0].numpy(), expected)

    with pytest.raises(ValueError, match='non-finite'):
        agent.policy(torch.tensor(
            [[np.nan] + [0.0] * 7, [0.0] * 8], dtype=torch.float32))
    with pytest.raises(ValueError, match='non-finite'):
        agent.act(np.array([[np.inf] + [0.0] * 7], dtype=np.float32))


@contextlib.contextmanager
def tempfile_path():
    import tempfile
    td = tempfile.TemporaryDirectory()
    try:
        yield Path(td.name) / 'fast.pt'
    finally:
        td.cleanup()


def test_bc_fit_and_judge_use_bound_buffers_and_do_not_optimize_them():
    agent = _fast_agent()
    obs = TRAIN_OBS[:2]
    b = np.array([0, 1], dtype=np.int64)
    x = np.array([0.0, 0.5], dtype=np.float64)
    before_mean = agent.policy.input_mean.clone()
    before_scale = agent.policy.input_scale.clone()
    n_params_before = len(list(agent.policy.parameters()))
    fit = fit_fast_chase_bc(agent, obs, b, x, epochs=2, lr=1e-3, seed=3)
    assert fit['loss_finite'] and fit['gradients_finite'] and fit['rng_isolated']
    judge = fast_chase_bc_judge(agent, obs, b, x)
    assert judge['finite'] and judge['active_count'] == 1
    # Non-trainable buffers stay fixed and are not optimizer parameters.
    assert torch.equal(agent.policy.input_mean, before_mean)
    assert torch.equal(agent.policy.input_scale, before_scale)
    assert len(list(agent.policy.parameters())) == n_params_before
    assert all('input_mean' not in name and 'input_scale' not in name
               for name, _ in agent.policy.named_parameters())
    # Probability recomputation after fit matches stochastic sample.
    sample = agent.act(obs, deterministic=False)
    lp, _ = agent.get_log_prob_and_entropy(obs, sample['b'], sample['z'])
    assert np.allclose(lp, sample['log_prob'], atol=1e-6, rtol=1e-6)


# ---------------------------------------------------------------------------
# Save/reload, weights_only, worker payload, rule/default/legacy paths
# ---------------------------------------------------------------------------
def test_full_and_weights_only_and_worker_payload_roundtrip(tmp_path):
    meta = _meta()
    bundle = _bound_bundle(meta)
    fast = bundle.fast
    # Give both fast optimizer and value norm real state.
    obs = TRAIN_OBS[:2]
    for i in range(2):
        out = fast.act(obs, deterministic=False)
        fast.store_transition(obs, out['b'], out['z'], 1.0, out['log_prob'],
                              False, out['value'])
    fast.update()
    assert fast.optimizer.state and fast.value_norm.count > 0
    expected = fast.act(obs, deterministic=True)
    expected_lp, _ = fast.get_log_prob_and_entropy(obs, expected['b'], expected['z'])
    assert np.allclose(expected_lp, expected['log_prob'], atol=1e-5, rtol=1e-5)
    ckpt = tmp_path / 'bundle.pt'
    bundle.save(str(ckpt), metadata={'kind': 'test'})
    raw = torch.load(ckpt, map_location='cpu', weights_only=False)
    sig = raw['fast_chase']['model_signature']['input_standardization']
    assert sig == meta
    assert raw['fast_chase']['fast_policy_state_dict']['input_mean'].dtype == torch.float64

    for weights_only in (False, True):
        fresh = DualRateFleetAgent(_slow_agent(), FastChaseAgent(
            num_followers=2, device='cpu', epochs=1, batch_size=2), 'learned')
        assert not fresh.fast.policy._input_norm_ready
        fresh.load(str(ckpt), weights_only=weights_only)
        assert fresh.fast.policy._input_norm_ready
        got = fresh.fast.act(obs, deterministic=True)
        assert np.array_equal(got['v_req_mps'], expected['v_req_mps'])
        assert np.array_equal(got['log_prob'], expected['log_prob'])
        assert fresh.fast.require_input_standardization() == meta
        if weights_only:
            assert not fresh.fast.optimizer.state
            assert fresh.fast.value_norm.count == 0

    # Evaluation loader path and standalone FastChaseAgent load.
    eval_bundle = DualRateFleetAgent(_slow_agent(), FastChaseAgent(
        num_followers=2, device='cpu', epochs=1, batch_size=2), 'learned')
    eval_bundle.load_for_evaluation(str(ckpt))
    assert np.array_equal(
        eval_bundle.fast.act(obs, deterministic=True)['log_prob'],
        expected['log_prob'])
    fast_single = FastChaseAgent(num_followers=2, device='cpu', epochs=1, batch_size=2)
    fast_single.bind_input_standardization(meta)
    single_path = tmp_path / 'fast_single.pt'
    fast_single.save(str(single_path), metadata={'kind': 'test'})
    loaded_single = FastChaseAgent(num_followers=2, device='cpu', epochs=1, batch_size=2)
    loaded_single.load(str(single_path), weights_only=True)
    assert loaded_single.require_input_standardization() == meta
    assert np.array_equal(loaded_single.act(obs, deterministic=True)['v_req_mps'],
                          fast_single.act(obs, deterministic=True)['v_req_mps'])

    # Parallel worker payload distribution and loading into unbound worker.
    payload = bundle.weights_payload()
    assert payload['fast']['input_standardization'] == meta
    assert payload['model_signature']['fast_input_std_schema'] == meta['schema']
    assert payload['model_signature']['fast_input_std_digest'] == meta['digest']
    worker = DualRateFleetAgent(_slow_agent(), FastChaseAgent(
        num_followers=2, device='cpu', epochs=1, batch_size=2), 'learned')
    assert not worker.fast.policy._input_norm_ready
    worker.load_weights_payload(payload)
    assert worker.fast.policy._input_norm_ready
    got = worker.fast.act(obs, deterministic=True)
    assert np.array_equal(got['v_req_mps'], expected['v_req_mps'])
    assert np.array_equal(got['log_prob'], expected['log_prob'])

    # Rule arm has no standardization requirement and keeps its old-shaped path.
    rule = DualRateFleetAgent(_slow_agent(), None, 'rule')
    rule_path = tmp_path / 'rule.pt'
    rule.save(str(rule_path), metadata={'kind': 'rule'})
    rule_raw = torch.load(rule_path, map_location='cpu', weights_only=False)
    assert rule_raw.get('fast_chase') is None
    assert 'fast_input_std_schema' not in rule_raw['dual_rate_signature']
    rule2 = DualRateFleetAgent(_slow_agent(), None, 'rule')
    rule2.load(str(rule_path))
    rule_payload = rule.weights_payload()
    assert 'fast' not in rule_payload
    rule3 = DualRateFleetAgent(_slow_agent(), None, 'rule')
    rule3.load_weights_payload(rule_payload)
    assert rule3.fast is None


def test_old_and_tampered_checkpoint_load_rejected_atomically(tmp_path):
    meta = _meta()
    source = _bound_bundle(meta)
    p = tmp_path / 'good.pt'
    source.save(str(p), metadata={'kind': 'test'})
    raw = torch.load(p, map_location='cpu', weights_only=False)

    def _bad(name, mutate):
        ck = copy.deepcopy(raw)
        mutate(ck)
        path = tmp_path / f'{name}.pt'
        torch.save(ck, path)
        target = _bound_bundle(meta)
        snapshots = {}
        for name, module in (
                ('slow_policy', target.slow.policy),
                ('slow_value', target.slow.value),
                ('fast_policy', target.fast.policy),
                ('fast_value', target.fast.value)):
            snapshots[name] = {
                k: v.detach().clone() for k, v in module.state_dict().items()}
        with pytest.raises((ValueError, RuntimeError)):
            target.load(str(path))
        for name, module in (
                ('slow_policy', target.slow.policy),
                ('slow_value', target.slow.value),
                ('fast_policy', target.fast.policy),
                ('fast_value', target.fast.value)):
            for k, v in snapshots[name].items():
                assert torch.equal(module.state_dict()[k], v), (name, k)
        fresh = DualRateFleetAgent(_slow_agent(), FastChaseAgent(
            num_followers=2, device='cpu', epochs=1, batch_size=2), 'learned')
        with pytest.raises((ValueError, RuntimeError)):
            fresh.load(str(path))
        assert not fresh.fast.policy._input_norm_ready

    _bad('missing_std_meta',
         lambda ck: ck['fast_chase']['model_signature'].pop('input_standardization'))
    _bad('missing_buffers',
         lambda ck: [ck['fast_chase']['fast_policy_state_dict'].pop(k, None)
                     for k in ('input_mean', 'input_scale')])
    _bad('wrong_fields',
         lambda ck: ck['fast_chase']['model_signature']['input_standardization'].update(
             fields=list(reversed(FAST_CHASE_OBS_FIELDS))))
    _bad('wrong_digest',
         lambda ck: ck['fast_chase']['model_signature']['input_standardization'].update(
             digest='0' * 64))
    _bad('nan_mean',
         lambda ck: ck['fast_chase']['model_signature']['input_standardization']['mean'].__setitem__(0, float('nan')))
    _bad('zero_scale',
         lambda ck: ck['fast_chase']['model_signature']['input_standardization'].__setitem__(
             'scale', [0.0] + list(ck['fast_chase']['model_signature']['input_standardization']['scale'][1:])))
    _bad('scale_below_floor',
         lambda ck: ck['fast_chase']['model_signature']['input_standardization'].__setitem__(
             'scale', [1e-7] + list(ck['fast_chase']['model_signature']['input_standardization']['scale'][1:])))
    _bad('digest_recomputed_bad_scale',
         lambda ck: ck['fast_chase']['model_signature'].__setitem__(
             'input_standardization',
             _tamper_meta(ck['fast_chase']['model_signature']['input_standardization'],
                          lambda m: m['scale'].__setitem__(0, 0.0))))
    _bad('buffer_mismatch',
         lambda ck: ck['fast_chase']['fast_policy_state_dict']['input_mean'].__setitem__(
             0, ck['fast_chase']['fast_policy_state_dict']['input_mean'][0] + 1.0))
    _bad('buffer_dtype',
         lambda ck: ck['fast_chase']['fast_policy_state_dict'].__setitem__(
             'input_mean',
             ck['fast_chase']['fast_policy_state_dict']['input_mean'].to(torch.float32)))
    _bad('signature_digest_mismatch',
         lambda ck: ck['dual_rate_signature'].__setitem__('fast_input_std_digest', 'f' * 64))

    # Explicit old-style F checkpoint: metadata and buffers absent.
    old = copy.deepcopy(raw)
    old['fast_chase']['model_signature'].pop('input_standardization', None)
    old['fast_chase']['fast_policy_state_dict'].pop('input_mean', None)
    old['fast_chase']['fast_policy_state_dict'].pop('input_scale', None)
    old['dual_rate_signature'].pop('fast_input_std_schema', None)
    old['dual_rate_signature'].pop('fast_input_std_digest', None)
    old_path = tmp_path / 'old.pt'
    torch.save(old, old_path)
    fresh = DualRateFleetAgent(_slow_agent(), FastChaseAgent(
        num_followers=2, device='cpu', epochs=1, batch_size=2), 'learned')
    with pytest.raises(ValueError):
        fresh.load(str(old_path))
    assert not fresh.fast.policy._input_norm_ready
    # Rule arm also rejects a learned payload before mutating slow state.
    rule = DualRateFleetAgent(_slow_agent(), None, 'rule')
    with pytest.raises(ValueError):
        rule.load(str(p))

    # Worker payload tamper rejected atomically and unbound worker stays unbound.
    payload = source.weights_payload()
    for mutate in (
        lambda pl: pl['fast'].pop('input_standardization'),
        lambda pl: pl['fast']['input_standardization'].__setitem__('digest', '0' * 64),
        lambda pl: pl['fast']['input_standardization']['scale'].__setitem__(0, 0.0),
        lambda pl: pl['fast']['policy']['input_scale'].__setitem__(0, 0.0),
        lambda pl: pl['model_signature'].__setitem__('fast_input_std_digest', '0' * 64),
        lambda pl: pl['dual_rate_signature'].pop('fast_input_std_schema'),
        lambda pl: pl['dual_rate_signature'].__setitem__('fast_input_std_digest', '0' * 64),
    ):
        bad = copy.deepcopy(payload)
        mutate(bad)
        worker = DualRateFleetAgent(_slow_agent(), FastChaseAgent(
            num_followers=2, device='cpu', epochs=1, batch_size=2), 'learned')
        slow_snapshot = {k: v.detach().clone()
                         for k, v in worker.slow.policy.state_dict().items()}
        with pytest.raises((ValueError, RuntimeError, KeyError)):
            worker.load_weights_payload(bad)
        assert not worker.fast.policy._input_norm_ready
        for k, v in slow_snapshot.items():
            assert torch.equal(worker.slow.policy.state_dict()[k], v)


def test_interprocess_worker_payload_transfer_matches(tmp_path):
    project_root = Path(__file__).resolve().parents[1]
    meta = _meta()
    source = _bound_bundle(meta)
    obs = TRAIN_OBS[:2]
    expected = source.fast.act(obs, deterministic=True)
    payload_path = tmp_path / 'payload.pt'
    torch.save(source.weights_payload(), payload_path)
    obs_path = tmp_path / 'obs.npy'
    np.save(obs_path, obs)
    out_path = tmp_path / 'child_out.npz'
    child = tmp_path / 'child_transfer.py'
    child.write_text(
        'import sys\n'
        'import numpy as np\n'
        'import torch\n'
        'from src.algorithms.fast_chase_agent import FastChaseAgent\n'
        'from src.algorithms.mappo_agent import MAPPOAgent\n'
        'from src.trainer.dual_rate import DualRateFleetAgent\n'
        'payload = torch.load(sys.argv[1], map_location="cpu", weights_only=False)\n'
        'slow = MAPPOAgent(num_drones=3, obs_per_drone=12, act_per_drone=2,\n'
        '                  device="cpu", critic="per_agent", decision_interval=10,\n'
        '                  physics_dt=0.1, epochs=1, batch_size=2)\n'
        'fast = FastChaseAgent(num_followers=2, device="cpu", epochs=1, batch_size=2)\n'
        'assert not fast.policy._input_norm_ready\n'
        'bundle = DualRateFleetAgent(slow, fast, "learned")\n'
        'bundle.load_weights_payload(payload)\n'
        'assert fast.policy._input_norm_ready\n'
        'obs = np.load(sys.argv[2])\n'
        'out = fast.act(obs, deterministic=True)\n'
        'np.savez(sys.argv[3], v_req_mps=out["v_req_mps"],\n'
        '         log_prob=out["log_prob"])\n',
        encoding='utf-8')
    env = dict(os.environ)
    env.update({
        'PYTHONPATH': str(project_root),
        'OMP_NUM_THREADS': '1',
        'MKL_NUM_THREADS': '1',
    })
    proc = subprocess.run(
        [sys.executable, '-B', str(child), str(payload_path), str(obs_path),
         str(out_path)],
        cwd=str(project_root), env=env, capture_output=True, text=True,
        timeout=60)
    assert proc.returncode == 0, proc.stderr
    with np.load(out_path, allow_pickle=False) as z:
        assert np.array_equal(z['v_req_mps'], expected['v_req_mps'])
        assert np.array_equal(z['log_prob'], expected['log_prob'])


def _exercise_fast(fast):
    obs = TRAIN_OBS[:2]
    for _ in range(2):
        out = fast.act(obs, deterministic=False)
        fast.store_transition(obs, out['b'], out['z'], 0.5, out['log_prob'],
                              False, out['value'])
    fast.update()


def _exercise_slow(slow):
    obs = np.zeros(slow.num_drones * slow.obs_per_drone, dtype=np.float32)
    actions, log_prob = slow.select_actions(obs, deterministic=False)
    value = slow.get_value(obs)
    slow.store_transition(obs, actions, 0.0, log_prob, False, value)
    slow.update()


def _clone_value(value):
    if torch.is_tensor(value):
        return value.detach().cpu().clone()
    if isinstance(value, np.ndarray):
        return value.copy()
    if isinstance(value, dict):
        return {k: _clone_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clone_value(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_clone_value(v) for v in value)
    return copy.deepcopy(value)


def _assert_value_equal(left, right, label=''):
    if torch.is_tensor(left):
        assert torch.is_tensor(right), label
        assert torch.equal(left, right), label
        return
    if isinstance(left, np.ndarray):
        assert isinstance(right, np.ndarray), label
        assert np.array_equal(left, right), label
        return
    if isinstance(left, dict):
        assert isinstance(right, dict) and set(left) == set(right), label
        for key in left:
            _assert_value_equal(left[key], right[key], f'{label}.{key}')
        return
    if isinstance(left, (list, tuple)):
        assert isinstance(right, type(left)) and len(left) == len(right), label
        for i, (a, b) in enumerate(zip(left, right)):
            _assert_value_equal(a, b, f'{label}[{i}]')
        return
    assert left == right, (label, left, right)


def _policy_snapshot(policy):
    return {
        'state': _clone_value(policy.state_dict()),
        'metadata': copy.deepcopy(policy._input_standardization),
        'ready': bool(policy._input_norm_ready),
    }


def _fast_snapshot(agent):
    return {
        'policy': _clone_value(agent.policy.state_dict()),
        'value': _clone_value(agent.value.state_dict()),
        'optimizer': _clone_value(agent.optimizer.state_dict()),
        'input_metadata': copy.deepcopy(agent.policy._input_standardization),
        'input_ready': bool(agent.policy._input_norm_ready),
        'input_mean': agent.policy.input_mean.detach().cpu().clone(),
        'input_scale': agent.policy.input_scale.detach().cpu().clone(),
        'value_norm': (float(agent.value_norm.mean),
                       float(agent.value_norm.std),
                       int(agent.value_norm.count)),
        'reward_rms': (float(agent.reward_rms.mean),
                       float(agent.reward_rms.var),
                       int(agent.reward_rms.count)),
        'training_step': int(agent.training_step),
        'private_torch_rng': agent._rng.get_state().detach().cpu().clone(),
        'private_np_rng': _clone_value(agent._np_rng.get_state()),
        'global_torch_rng': torch.get_rng_state().detach().cpu().clone(),
        'global_np_rng': _clone_value(np.random.get_state()),
        'global_py_rng': copy.deepcopy(random.getstate()),
    }


def _bundle_snapshot(bundle):
    return {
        'slow_policy': _clone_value(bundle.slow.policy.state_dict()),
        'slow_value': _clone_value(bundle.slow.value.state_dict()),
        'slow_optimizer': _clone_value(bundle.slow.optimizer.state_dict()),
        'slow_value_norm': (float(bundle.slow.value_norm.mean),
                            float(bundle.slow.value_norm.std),
                            int(bundle.slow.value_norm.count)),
        'slow_reward_rms': (float(bundle.slow.reward_rms.mean),
                            float(bundle.slow.reward_rms.var),
                            int(bundle.slow.reward_rms.count)),
        'slow_training_step': int(bundle.slow.training_step),
        'fast': _fast_snapshot(bundle.fast),
    }


def _assert_snapshot_equal(left, right, label='snapshot'):
    _assert_value_equal(left, right, label)


def test_binding_conflict_rejects_before_writes_and_same_value_is_idempotent():
    meta1 = _meta()
    meta2 = _meta(TRAIN_OBS + np.float32(5.0))

    policy = FastChasePolicyNetwork()
    initial = _policy_snapshot(policy)
    assert not policy._input_norm_ready
    assert policy.set_input_standardization(meta1) == meta1
    bound = _policy_snapshot(policy)
    assert bound['ready']
    obs_t = torch.tensor(TRAIN_OBS[:2], dtype=torch.float32)
    out1 = policy(obs_t)
    assert policy.set_input_standardization(copy.deepcopy(meta1)) == meta1
    _assert_snapshot_equal(_policy_snapshot(policy), bound, 'policy idempotent')
    with pytest.raises(ValueError, match='already bound'):
        policy.set_input_standardization(meta2)
    _assert_snapshot_equal(_policy_snapshot(policy), bound, 'policy conflict')
    out2 = policy(obs_t)
    for a, b in zip(out1, out2):
        assert torch.equal(a, b)
    assert initial['ready'] is False

    agent = _fast_agent(meta1)
    _exercise_fast(agent)
    snap = _fast_snapshot(agent)
    assert agent.bind_input_standardization(copy.deepcopy(meta1)) == meta1
    _assert_snapshot_equal(_fast_snapshot(agent), snap, 'agent idempotent')
    with pytest.raises(ValueError, match='already bound'):
        agent.bind_input_standardization(meta2)
    _assert_snapshot_equal(_fast_snapshot(agent), snap, 'agent conflict')
    fresh = FastChaseAgent(num_followers=2, device='cpu', epochs=1,
                           batch_size=2, input_standardization=meta2)
    assert fresh.require_input_standardization() == meta2


def test_checkpoint_conflict_rejects_atomically_across_all_load_paths(tmp_path):
    meta1 = _meta()
    meta2 = _meta(TRAIN_OBS + np.float32(5.0))

    def _new_bundle(meta, seed=0):
        slow = _slow_agent()
        fast = FastChaseAgent(num_followers=2, device='cpu', epochs=1,
                              batch_size=2, rng_seed=seed)
        fast.bind_input_standardization(meta)
        return DualRateFleetAgent(slow, fast, 'learned')

    source = _new_bundle(meta1, seed=11)
    _exercise_slow(source.slow)
    _exercise_fast(source.fast)
    assert source.fast.optimizer.state
    full_path = tmp_path / 'full.pt'
    source.save(str(full_path), metadata={'kind': 'test'})
    fast_path = tmp_path / 'fast.pt'
    source.fast.save(str(fast_path), metadata={'kind': 'test'})
    payload = source.weights_payload()
    obs = TRAIN_OBS[:2]
    expected = source.fast.act(obs, deterministic=True)

    # Fresh/unbound objects can first-bind via every load path.
    fresh = _new_bundle(meta1, seed=21)
    fresh.load(str(full_path))
    got = fresh.fast.act(obs, deterministic=True)
    assert np.array_equal(got['v_req_mps'], expected['v_req_mps'])
    assert np.array_equal(got['log_prob'], expected['log_prob'])
    assert np.array_equal(got['value'], expected['value'])
    fresh_weight = _new_bundle(meta1, seed=22)
    fresh_weight.load(str(full_path), weights_only=True)
    got_w = fresh_weight.fast.act(obs, deterministic=True)
    assert np.array_equal(got_w['v_req_mps'], expected['v_req_mps'])
    assert np.array_equal(got_w['log_prob'], expected['log_prob'])
    fresh_eval = _new_bundle(meta1, seed=23)
    fresh_eval.load_for_evaluation(str(full_path))
    assert np.array_equal(
        fresh_eval.fast.act(obs, deterministic=True)['log_prob'],
        expected['log_prob'])
    fresh_worker = _new_bundle(meta1, seed=24)
    fresh_worker.load_weights_payload(copy.deepcopy(payload))
    assert np.array_equal(
        fresh_worker.fast.act(obs, deterministic=True)['log_prob'],
        expected['log_prob'])
    fresh_fast = FastChaseAgent(num_followers=2, device='cpu', epochs=1,
                                batch_size=2)
    fresh_fast.load(str(fast_path))
    assert fresh_fast.require_input_standardization() == meta1
    fresh_bound_policy = FastChasePolicyNetwork()
    fresh_bound_policy.set_input_standardization(meta1)
    assert fresh_bound_policy.input_standardization_payload() == meta1

    # Same statistic is idempotent (accepted with unchanged outputs).
    same = _new_bundle(meta1, seed=31)
    _exercise_fast(same.fast)
    same.load(str(full_path))
    first_outputs = same.fast.act(obs, deterministic=True)
    same.load(str(full_path))
    same_loaded = same.fast.act(obs, deterministic=True)
    for key in first_outputs:
        assert np.array_equal(first_outputs[key], same_loaded[key]), key
    same.load(str(full_path), weights_only=True)
    same.load_for_evaluation(str(full_path))
    same.load_weights_payload(copy.deepcopy(payload))
    same_snapshot = _bundle_snapshot(same)
    same.load_weights_payload(copy.deepcopy(payload))
    _assert_snapshot_equal(_bundle_snapshot(same), same_snapshot,
                           'worker same payload')

    # Conflicting statistic rejects before any write in every path.
    target = _new_bundle(meta2, seed=41)
    _exercise_fast(target.fast)
    _exercise_slow(target.slow)
    for label, action in (
        ('full', lambda t, s=target: t.load(str(full_path))),
        ('weights_only', lambda t, s=target: t.load(str(full_path),
                                                    weights_only=True)),
        ('eval', lambda t, s=target: t.load_for_evaluation(str(full_path))),
        ('worker', lambda t, s=target: t.load_weights_payload(
            copy.deepcopy(payload))),
        ('bind', lambda t, s=target: t.fast.bind_input_standardization(meta1)),
    ):
        snap = _bundle_snapshot(target)
        with pytest.raises((ValueError, RuntimeError)):
            action(target)
        _assert_snapshot_equal(_bundle_snapshot(target), snap, label)
        assert target.fast.require_input_standardization() == meta2

    # Standalone single fast agent conflict rejects atomically too.
    single = FastChaseAgent(num_followers=2, device='cpu', epochs=1,
                            batch_size=2, rng_seed=51)
    single.bind_input_standardization(meta2)
    _exercise_fast(single)
    single_snap = _fast_snapshot(single)
    for action in (
        lambda: single.load(str(fast_path)),
        lambda: single.load(str(fast_path), weights_only=True),
        lambda: single.bind_input_standardization(meta1),
        lambda: single.policy.set_input_standardization(meta1),
    ):
        with pytest.raises((ValueError, RuntimeError)):
            action()
        _assert_snapshot_equal(_fast_snapshot(single), single_snap, 'single')


def test_same_signature_buffer_swap_late_payload_and_self_consistent_swap(tmp_path):
    meta1 = _meta()
    alt_obs = (TRAIN_OBS.astype(np.float32) * np.float32(1.25)
               + np.float32(2.0))
    other_meta = _meta(alt_obs.astype(np.float32))
    source = _bound_bundle(meta1)
    source.fast.bind_input_standardization(meta1)
    _exercise_slow(source.slow)
    _exercise_fast(source.fast)
    full = tmp_path / 'source.pt'
    source.save(str(full), metadata={'kind': 'test'})
    raw = torch.load(full, map_location='cpu', weights_only=False)
    obs = TRAIN_OBS[:2]

    def _load_bad(name, mutate, *, weights_only=False, target_bound=True):
        data = copy.deepcopy(raw)
        mutate(data)
        path = tmp_path / f'{name}.pt'
        torch.save(data, path)
        if target_bound:
            target = _bound_bundle(meta1)
            _exercise_fast(target.fast)
            _exercise_slow(target.slow)
        else:
            target = DualRateFleetAgent(_slow_agent(), FastChaseAgent(
                num_followers=2, device='cpu', epochs=1, batch_size=2),
                'learned')
        snap = _bundle_snapshot(target)
        with pytest.raises((ValueError, RuntimeError)):
            target.load(str(path), weights_only=weights_only)
        _assert_snapshot_equal(_bundle_snapshot(target), snap, name)
        assert target.fast.policy._input_norm_ready is target_bound
        return path

    # Same signature but swapped standardization buffer.
    def _swap_buffer(data):
        data['fast_chase']['fast_policy_state_dict']['input_mean'][0] += 0.125
    _load_bad('same_sig_buffer_swap', _swap_buffer)

    # Corrupted later payload fields (value, optimizer, ValueNorm, RNG) reject
    # before any slow/fast state is written.
    def _first_tensor_key(state):
        return next(k for k, v in state.items() if torch.is_tensor(v)
                    and v.is_floating_point())

    _load_bad('value_state_nan', lambda d: d['fast_chase'][
        'fast_value_state_dict'][_first_tensor_key(
            d['fast_chase']['fast_value_state_dict'])].fill_(float('nan')))
    _load_bad('fast_optimizer_nan', lambda d: next(iter(
        d['fast_chase']['fast_optimizer_state_dict']['state'].values()))[
            'exp_avg'].fill_(float('nan')))
    _load_bad('value_norm_nan',
              lambda d: d['fast_chase'].__setitem__('fast_value_norm_mean',
                                                     float('nan')))
    _load_bad('reward_rms_inf',
              lambda d: d['fast_chase'].__setitem__('fast_reward_rms_var',
                                                     float('inf')))
    _load_bad('torch_rng_bad', lambda d: d['fast_chase'].__setitem__(
        'fast_torch_rng_state', torch.zeros(3, dtype=torch.uint8)))
    _load_bad('np_rng_bad', lambda d: d['fast_chase'].__setitem__(
        'fast_np_rng_state', ('bad',)))
    _load_bad('slow_value_nan', lambda d: d['value_state_dict'][
        _first_tensor_key(d['value_state_dict'])].fill_(float('nan')))
    _load_bad('slow_optimizer_bad', lambda d: d[
        'optimizer_state_dict'].__setitem__('param_groups', []))
    _load_bad('slow_torch_rng_bad', lambda d: d.__setitem__(
        'torch_rng_state', torch.zeros(3, dtype=torch.uint8)))
    # Later retained payload corruption must reject weights_only loads too.
    _load_bad('weights_only_fast_value_nan', lambda d: d['fast_chase'][
        'fast_value_state_dict'][_first_tensor_key(
            d['fast_chase']['fast_value_state_dict'])].fill_(float('nan')),
        weights_only=True)
    _load_bad('weights_only_slow_value_nan', lambda d: d['value_state_dict'][
        _first_tensor_key(d['value_state_dict'])].fill_(float('nan')),
        weights_only=True)
    # Fresh/unbound targets also stay unbound and untouched on late-payload failure.
    _load_bad('unbound_corrupt_late', lambda d: next(iter(
        d['fast_chase']['fast_optimizer_state_dict']['state'].values()))[
            'exp_avg'].fill_(float('nan')), target_bound=False)

    # Self-consistent full-statistic swap: all signatures/buffers/metadata are
    # internally valid for other_meta. A bound target still rejects atomically;
    # a fresh object may accept it by construction, while E4 raw-split
    # recomputation is the independent guard (tested in test_dual_rate_e4.py).
    def _swap_everything(data):
        data['fast_chase']['model_signature']['input_standardization'] = (
            copy.deepcopy(other_meta))
        data['fast_chase']['fast_policy_state_dict']['input_mean'] = (
            torch.tensor(other_meta['mean'], dtype=torch.float64))
        data['fast_chase']['fast_policy_state_dict']['input_scale'] = (
            torch.tensor(other_meta['scale'], dtype=torch.float64))
        data['dual_rate_signature']['fast_input_std_schema'] = (
            other_meta['schema'])
        data['dual_rate_signature']['fast_input_std_digest'] = (
            other_meta['digest'])

    _load_bad('self_consistent_swap_bound', _swap_everything)
    swapped = copy.deepcopy(raw)
    _swap_everything(swapped)
    swapped_path = tmp_path / 'self_consistent_fresh.pt'
    torch.save(swapped, swapped_path)
    fresh = DualRateFleetAgent(_slow_agent(), FastChaseAgent(
        num_followers=2, device='cpu', epochs=1, batch_size=2), 'learned')
    fresh.load(str(swapped_path))
    assert fresh.fast.require_input_standardization() == other_meta
    assert not np.array_equal(
        fresh.fast.act(obs, deterministic=True)['v_req_mps'],
        source.fast.act(obs, deterministic=True)['v_req_mps'])


# ---------------------------------------------------------------------------
# Real production warm_start_decompose_bc entry with a stub environment
# ---------------------------------------------------------------------------
class _StubFastEnv:
    """Minimal deterministic environment for production BC entry testing."""

    follower_chase_fast_policy = True
    follower_chase_fast_supply = 'learned'
    follower_traction_handoff = False
    decompose = 'loco_ed_ab'
    ab_request_mode = 'continuous'
    num_trains = 3
    num_agents = 3
    act_dim = 2
    v_min = 11.111
    v_max = 20.833333333333332
    seed = 2

    def __init__(self, steps):
        self.max_steps = int(steps)
        self._target_steps = int(steps)
        self._step = 0
        self._fast_chase_callback = None

    def set_fast_chase_provider(self, provider):
        self._fast_chase_callback = provider

    def reset(self, options=None):
        self._step = 0
        return np.zeros((self.num_agents, 12), dtype=np.float32), {}

    def close(self):
        pass

    def step(self, action):
        step = self._step
        events = []
        for ti in (1, 2):
            self_pos = 1500.0 + step * 20.0 + ti * 7.0
            lead_speed = 14.0 + (step % 7) * 0.7 + ti * 0.1
            self_speed = 14.2 + ((step + ti) % 5) * 0.5
            target = 80.0 + ti * 10.0 + (step % 3) * 2.0
            gap_delta = target + (28.0 if ((step // 2 + ti) % 2 == 0) else 10.0)
            cyclic = float(((step + ti) % 11) == 0)
            valid = 1.0 if (step % 13 != 0) else 0.0
            obs = np.array(
                [gap_delta, self_pos, lead_speed, self_speed, target, valid,
                 cyclic, float(ti == 2)], dtype=np.float32)
            detail = {
                'lead_tail_minus_self_head_m': float(gap_delta),
                'self_head_position_m': float(self_pos),
                'lead_head_speed_mps': float(lead_speed),
                'self_head_speed_mps': float(self_speed),
                'target_effective_gap_m': float(target),
                'target_valid_bool': bool(valid),
                'cyclic_before_bool': bool(cyclic),
                'follower_role_is_tail': bool(ti == 2),
                'lead_tail_position_m': float(self_pos + gap_delta),
            }
            events.append({'ti': ti, 'step': step, 'raw_step': step,
                           'obs': obs, 'obs_detail': detail})
        self._step += 1
        done = self._step >= self._target_steps
        return (np.zeros((self.num_agents, 12), dtype=np.float32),
                0.0, bool(done), False, {'fast_chase_events': events})


def test_warm_start_decompose_bc_binds_from_saved_train_split(tmp_path,
                                                               monkeypatch):
    env = _StubFastEnv(steps=600)
    fast = FastChaseAgent(num_followers=2, device='cpu', epochs=1,
                          batch_size=2, rng_seed=17)
    assert not fast.policy._input_norm_ready
    bundle = DualRateFleetAgent(_slow_agent(), fast, 'learned')
    out_dir = tmp_path / 'bc'
    try:
        warm_start_decompose_bc(
            bundle, env, episodes=1, bc_epochs=500, lr=5e-3, max_steps=600,
            init_speed=60.0 / 3.6, save_dir=str(out_dir),
            metadata={'kind': 'bc_warmstart'})
    finally:
        env.close()
    assert fast.policy._input_norm_ready
    pt = out_dir / 'bc_warmstart.pt'
    assert pt.is_file()
    raw_ckpt = torch.load(pt, map_location='cpu', weights_only=False)
    ck_sig = raw_ckpt['fast_chase']['model_signature']['input_standardization']
    judge = json.loads((out_dir / 'bc_warmstart_judge.json').read_text(
        encoding='utf-8'))
    split_meta = json.loads((out_dir / 'bc_fast_split.json').read_text(
        encoding='utf-8'))
    with np.load(out_dir / 'bc_fast_labels.npz', allow_pickle=False) as z:
        obs = np.asarray(z['obs'])
    expected = compute_fast_chase_input_standardization(
        obs[:split_meta['train_row_slice'][1]], split_meta=split_meta)
    assert ck_sig == expected
    assert judge['fast_chase_input_standardization'] == expected
    assert judge['pass'] is True
    fast_doc = json.loads((out_dir / 'bc_fast_judge.json').read_text(
        encoding='utf-8'))
    assert fast_doc['fast_chase_input_standardization'] == expected
    assert torch.equal(
        raw_ckpt['fast_chase']['fast_policy_state_dict']['input_mean'],
        torch.tensor(expected['mean'], dtype=torch.float64))
    # Raw labels artifact still contains unstandardized raw observations and the
    # stats equal train rows only (holdout values differ and were excluded).
    assert np.array_equal(
        obs.astype(np.float64)[:split_meta['train_row_slice'][1]].mean(axis=0),
        np.asarray(expected['mean'], dtype=np.float64))
    hold_mask = np.arange(len(obs)) >= split_meta['holdout_start_row']
    assert hold_mask.any()
    assert split_meta['train_row_slice'] == [0, split_meta['holdout_start_row']]

    # Collect-stage entry: raw data and metadata retained, no checkpoint/fit.
    monkeypatch.setenv('DUAL_RATE_STAGE', 'collect')
    env2 = _StubFastEnv(steps=8)
    fast2 = FastChaseAgent(num_followers=2, device='cpu', epochs=1,
                           batch_size=2, rng_seed=19)
    bundle2 = DualRateFleetAgent(_slow_agent(), fast2, 'learned')
    out2 = tmp_path / 'collect'
    warm_start_decompose_bc(
        bundle2, env2, episodes=1, bc_epochs=1, lr=1e-3, max_steps=8,
        init_speed=60.0 / 3.6, save_dir=str(out2))
    assert fast2.policy._input_norm_ready
    assert (out2 / 'bc_fast_labels.npz').is_file()
    assert not (out2 / 'bc_warmstart.pt').exists()
    collect_doc = json.loads((out2 / 'bc_collect.done.json').read_text(
        encoding='utf-8'))
    assert collect_doc['fast_chase_input_standardization']['schema'] == (
        FAST_CHASE_INPUT_STD_SCHEMA)
    assert collect_doc['fast_chase_input_standardization']['n_train_rows'] == 16


def test_real_first_f_train_split_recompute_only():
    """Read-only check using the real F labels/split; never loads old weights."""
    real_dir = Path(os.environ.get(
        'DUAL_RATE_REAL_F_DIR',
        '/mnt/d/Code/MultiAgent_dual_rate_run/traffic_rl_project/outputs/'
        'checkpoints/formation_10kt_1plus108/'
        'dual_rate_e_pair_s2_20261223_004405/F'))
    labels_path = real_dir / 'bc_fast_labels.npz'
    split_path = real_dir / 'bc_fast_split.json'
    if not labels_path.is_file() or not split_path.is_file():
        pytest.skip('real first-F labels/split not mounted in this test root')
    with np.load(labels_path, allow_pickle=False) as z:
        obs = np.asarray(z['obs'])
        b = np.asarray(z['b'])
    split_meta = json.loads(split_path.read_text(encoding='utf-8'))
    cut = int(split_meta['holdout_start_row'])
    assert cut == split_meta['train_row_slice'][1]
    meta = compute_fast_chase_input_standardization(
        obs[:cut], split_meta=split_meta)
    assert meta['n_train_rows'] == cut == int((b[:cut] >= 0).sum())
    # All follower columns and switch-off rows are included in the statistics.
    assert meta['n_train_rows'] % 2 == 0
    # Independent float64 recomputation from the saved raw training split.
    arr = obs[:cut].astype(np.float64)
    assert np.array_equal(np.asarray(meta['mean']), arr.mean(axis=0))
    assert np.array_equal(np.asarray(meta['std']), arr.std(axis=0, ddof=0))
    # Holdout rows were not used: recomputing from all rows gives a different
    # mean/digest, and the stored meta must equal train-only stats.
    full_meta = compute_fast_chase_input_standardization(obs)
    assert full_meta['mean'] != meta['mean']
    assert full_meta['digest'] != meta['digest']
    assert meta['holdout_row_slice'] == [cut, len(obs)]
