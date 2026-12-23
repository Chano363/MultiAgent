"""Third rework acceptance tests: checkpoint restore on CPU/CUDA, corrupt
optimizer momentum / non-finite weights, and weights-only isolation.
"""
import copy
import random

import numpy as np
import pytest
import torch

from src.algorithms.fast_chase_agent import FastChaseAgent
from src.algorithms.mappo_agent import MAPPOAgent
from src.trainer.dual_rate import DualRateFleetAgent
from src.trainer.specs.fast_chase_spec import (
    compute_fast_chase_input_standardization,
)
from test_dual_rate_rework2 import (
    _assert_bundle_unchanged, _bundle, _capture, _capture_fast,
    _equal_nested,
)
from test_dual_rate_rework import _feed_bundle


def _updated():
    agent = _bundle('learned')
    _feed_bundle(agent)
    agent.slow.update()
    agent.fast.update()
    return agent


def _cuda_bundle(arm):
    slow = MAPPOAgent(
        num_drones=3, obs_per_drone=12, act_per_drone=2, device='cuda',
        critic='per_agent', decision_interval=10, physics_dt=0.1,
    )
    if arm == 'learned':
        fast = FastChaseAgent(num_followers=2, device='cuda')
        meta = compute_fast_chase_input_standardization(
            np.array([
                [100.0, 5000.0, 15.0, 14.0, 100.0, 1.0, 0.0, 0.0],
                [120.0, 5200.0, 17.0, 15.0, 110.0, 1.0, 1.0, 1.0],
                [90.0, 4800.0, 13.0, 12.0, 90.0, 0.0, 0.0, 1.0],
                [110.0, 5100.0, 16.0, 16.0, 105.0, 1.0, 1.0, 0.0],
            ], dtype=np.float32))
        fast.bind_input_standardization(meta)
    else:
        fast = None
    return DualRateFleetAgent(slow, fast, arm)


@pytest.mark.skipif(not torch.cuda.is_available(), reason='CUDA required')
@pytest.mark.parametrize('arm', ['rule', 'learned'])
def test_cuda_roundtrip_restores_device_and_private_rng(tmp_path, arm):
    torch.manual_seed(27)
    src = _cuda_bundle(arm)
    path = tmp_path / f'{arm}.pt'
    src.save(str(path))
    cuda_state = torch.cuda.get_rng_state().clone()
    obs = np.ones(36, np.float32)
    expected_slow = src.slow.select_actions(obs)[0]
    expected_fast = (src.fast.act(np.ones((2, 8), np.float32))['z']
                     if src.fast is not None else None)

    torch.manual_seed(849)
    dst = _cuda_bundle(arm)
    if dst.fast is not None:
        dst.fast._rng.manual_seed(12345)
    dst.load(str(path))

    assert torch.equal(cuda_state, torch.cuda.get_rng_state())
    assert np.array_equal(expected_slow, dst.slow.select_actions(obs)[0])
    if dst.fast is not None:
        got_fast = dst.fast.act(np.ones((2, 8), np.float32))['z']
        assert np.array_equal(expected_fast, got_fast)


@pytest.mark.parametrize('side,mutation', [
    ('fast', 'shape'), ('fast', 'nan'), ('slow', 'shape'), ('slow', 'nan'),
])
def test_corrupt_optimizer_momentum_rejected_atomically(
        tmp_path, side, mutation):
    src = _updated()
    ck = copy.deepcopy(src._checkpoint_payload())
    opt = ck['fast_chase']['fast_optimizer_state_dict'] \
        if side == 'fast' else ck['optimizer_state_dict']
    item = next(iter(opt['state'].values()))
    if mutation == 'shape':
        item['exp_avg'] = torch.zeros(3)
    else:
        item['exp_avg'].fill_(float('nan'))
    path = tmp_path / f'{side}_{mutation}.pt'
    torch.save(ck, path)

    dst = _updated()
    before = _capture(dst)
    before_fast = _capture_fast(dst)
    with pytest.raises((ValueError, RuntimeError)):
        dst.load(str(path))
    _assert_bundle_unchanged(before, before_fast, dst)


@pytest.mark.parametrize('case', [
    'fast_policy_nan', 'fast_value_nan', 'slow_policy_nan', 'slow_value_nan',
    'worker_fast_policy_nan', 'worker_slow_value_nan',
])
def test_nonfinite_weights_rejected_atomically(tmp_path, case):
    src = _updated()
    worker = case.startswith('worker_')
    payload = copy.deepcopy(src.weights_payload() if worker
                            else src._checkpoint_payload())
    if case in ('fast_policy_nan', 'worker_fast_policy_nan'):
        sd = payload['fast']['policy'] if worker \
            else payload['fast_chase']['fast_policy_state_dict']
    elif case == 'fast_value_nan':
        sd = payload['fast_chase']['fast_value_state_dict']
    elif case == 'slow_policy_nan':
        sd = payload['policy_state_dict']
    elif case == 'worker_slow_value_nan':
        sd = payload['slow']['value']
    else:
        sd = payload['value_state_dict']
    next(iter(sd.values())).flatten()[0] = float('nan')
    path = tmp_path / f'{case}.pt'
    if not worker:
        torch.save(payload, path)

    dst = _updated()
    before = _capture(dst)
    before_fast = _capture_fast(dst)
    with pytest.raises((ValueError, RuntimeError)):
        dst.load_weights_payload(payload) if worker else dst.load(str(path))
    _assert_bundle_unchanged(before, before_fast, dst)


def test_weights_only_ignores_invalid_training_counts_but_full_rejects(tmp_path):
    src = _updated()
    ck = copy.deepcopy(src._checkpoint_payload())
    ck['training_step'] = None
    ck['fast_chase']['fast_training_step'] = None
    path = tmp_path / 'bad_counts.pt'
    torch.save(ck, path)

    dst = _bundle('learned')
    dst.load(str(path), weights_only=True)
    for side in ('slow', 'fast'):
        a, b = getattr(src, side), getattr(dst, side)
        _equal_nested(a.policy.state_dict(), b.policy.state_dict(),
                      f'{side}.policy')
        _equal_nested(a.value.state_dict(), b.value.state_dict(),
                      f'{side}.value')
        assert b.training_step == 0
        assert not b.optimizer.state

    full = _bundle('learned')
    before = _capture(full)
    before_fast = _capture_fast(full)
    with pytest.raises(ValueError):
        full.load(str(path))
    _assert_bundle_unchanged(before, before_fast, full)


def test_initial_package_without_momentum_is_valid_and_loadable(tmp_path):
    src = _bundle('learned')
    assert not src.slow.optimizer.state and not src.fast.optimizer.state
    path = tmp_path / 'initial.pt'
    src.save(str(path))
    dst = _bundle('learned')
    dst.load(str(path))
    assert not dst.slow.optimizer.state and not dst.fast.optimizer.state
    _equal_nested(src.slow.policy.state_dict(), dst.slow.policy.state_dict(),
                  'slow.policy')
    _equal_nested(src.fast.policy.state_dict(), dst.fast.policy.state_dict(),
                  'fast.policy')


@pytest.mark.skipif(not torch.cuda.is_available(), reason='CUDA required')
def test_cuda_corrupt_rng_state_rejected_atomically(tmp_path):
    torch.manual_seed(31)
    src = _cuda_bundle('rule')
    ck = copy.deepcopy(src._checkpoint_payload())
    ck['torch_cuda_rng_state'] = torch.zeros(1, dtype=torch.uint8)
    path = tmp_path / 'bad_cuda_rng.pt'
    torch.save(ck, path)

    dst = _cuda_bundle('rule')
    before = _capture(dst)
    cuda_before = torch.cuda.get_rng_state().clone()
    with pytest.raises((ValueError, RuntimeError)):
        dst.load(str(path))
    _assert_bundle_unchanged(before, None, dst)
    assert torch.equal(cuda_before, torch.cuda.get_rng_state())
