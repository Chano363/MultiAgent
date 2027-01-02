"""Unit checks for snapshot-local early-stop coverage arithmetic."""

import copy
import random

import numpy as np
import pytest
import torch

from src.algorithms.early_stop_coverage import snapshot_statistics
from src.algorithms.mappo_agent import MAPPOAgent
from src.trainer.early_stop_observer import EarlyStopObserver


def test_short_last_batch_has_element_weight_not_batch_weight():
    old = torch.tensor([[1., 2., 3.], [4., 5., 6.], [10., 11., 12.]])
    new = torch.zeros_like(old)
    indices = np.array([2, 0, 1])
    evaluated = []

    def forward(chunk):
        evaluated.append(chunk.tolist())
        return new[chunk]

    last, whole = snapshot_statistics(old, indices, 2, new[indices[2:]], forward)
    assert evaluated == [[2, 0]]
    assert last == pytest.approx(5.)
    assert whole == pytest.approx(6.)
    assert whole != pytest.approx((5. + 6.5) / 2)


def test_single_batch_uses_existing_forward_without_recomputation():
    old = torch.tensor([[1., 2., 3.]])

    def forbidden(_):
        raise AssertionError('final batch must not be recomputed')

    last, whole = snapshot_statistics(old, np.array([0]), 4, torch.zeros_like(old),
                                      forbidden)
    assert last == whole == 2.


def test_rejects_nonfinite_and_wrong_shape():
    old = torch.zeros((2, 3))
    with pytest.raises(ValueError, match='shape'):
        snapshot_statistics(old, np.arange(2), 1, torch.zeros((1, 2)),
                            lambda chunk: old[chunk])
    with pytest.raises(ValueError, match='non-finite'):
        snapshot_statistics(old, np.arange(2), 1, torch.full((1, 3), float('nan')),
                            lambda chunk: old[chunk])


def test_extra_deterministic_forward_leaves_random_state_unchanged():
    torch.manual_seed(19)
    policy = torch.nn.Linear(2, 3)
    observations = torch.randn(5, 2)
    old = torch.randn(5, 3)
    indices = np.array([4, 3, 2, 1, 0])
    last_new = policy(observations[indices[4:]])
    expected = (old[indices] - policy(observations[indices])).mean().item()
    torch_state = torch.get_rng_state().clone()
    numpy_state = np.random.get_state()
    last, whole = snapshot_statistics(
        old, indices, 2, last_new, lambda chunk: policy(observations[chunk]))
    assert whole == pytest.approx(expected)
    assert last == pytest.approx(
        (old[indices[4:]] - last_new).mean().item())
    assert torch.equal(torch_state, torch.get_rng_state())
    actual_numpy_state = np.random.get_state()
    assert actual_numpy_state[0] == numpy_state[0]
    assert np.array_equal(actual_numpy_state[1], numpy_state[1])
    assert actual_numpy_state[2:] == numpy_state[2:]


def test_random_extra_forward_is_rejected():
    old = torch.zeros((2, 3))
    with pytest.raises(RuntimeError, match='changed random state'):
        snapshot_statistics(old, np.arange(2), 1, old[1:],
                            lambda chunk: torch.rand_like(old[chunk]))


def test_comparison_requires_observer_before_mutating_agent():
    agent = MAPPOAgent(num_drones=3, obs_per_drone=2, act_per_drone=1,
                       batch_size=2, early_stop_coverage='full')
    with pytest.raises(RuntimeError, match='requires an observer'):
        agent.update()


def test_last_coverage_matches_default_synthetic_update():
    class Observer:
        def __init__(self):
            self.before = []
            self.after = []

        def before_last_step(self, **kwargs):
            self.before.append((kwargs['epoch'], kwargs['last_mean'],
                                kwargs['full_mean']))

        def after_epoch(self, **kwargs):
            self.after.append((kwargs['epoch'], kwargs['selected_mean'],
                               kwargs['optimizer_steps']))

    torch.manual_seed(23)
    np.random.seed(23)
    baseline = MAPPOAgent(num_drones=3, obs_per_drone=2, act_per_drone=1,
                          batch_size=4, epochs=2)
    for i in range(9):
        state = np.full(6, i / 10, dtype=np.float32)
        action, logp = baseline.select_actions(state)
        value = baseline.get_value(state)
        baseline.store_transition(state, action, float(i), logp, i == 8, value)
    candidate = copy.deepcopy(baseline)
    candidate.early_stop_coverage = 'last'
    candidate.early_stop_observer = Observer()
    numpy_state = np.random.get_state()
    torch_state = torch.get_rng_state()
    expected = baseline.update()
    np.random.set_state(numpy_state)
    torch.set_rng_state(torch_state)
    actual = candidate.update()
    assert actual == expected
    for name, param in baseline.policy.state_dict().items():
        assert torch.equal(param, candidate.policy.state_dict()[name])
    for name, param in baseline.value.state_dict().items():
        assert torch.equal(param, candidate.value.state_dict()[name])
    assert len(candidate.early_stop_observer.before) == len(
        candidate.early_stop_observer.after) > 0


def test_control_journal_detects_snapshot_mismatch(tmp_path):
    torch.manual_seed(31)
    np.random.seed(31)
    random.seed(31)
    initial = MAPPOAgent(num_drones=3, obs_per_drone=2, act_per_drone=1,
                         batch_size=4, epochs=1)
    for i in range(5):
        state = np.full(6, i / 10, dtype=np.float32)
        action, logp = initial.select_actions(state)
        initial.store_transition(state, action, float(i), logp, i == 4,
                                 initial.get_value(state))
    control, treatment, wrong = (copy.deepcopy(initial) for _ in range(3))
    rng = (np.random.get_state(), torch.get_rng_state(), random.getstate())
    control.early_stop_coverage = 'last'
    control.early_stop_observer = EarlyStopObserver('C', tmp_path / 'control.jsonl')
    control.update()
    control.early_stop_observer.close()

    def reset_rng():
        np.random.set_state(rng[0])
        torch.set_rng_state(rng[1])
        random.setstate(rng[2])

    reset_rng()
    treatment.early_stop_coverage = 'full'
    treatment.early_stop_observer = EarlyStopObserver(
        'E', tmp_path / 'treatment.jsonl', tmp_path / 'control.jsonl')
    treatment.update()
    assert treatment.early_stop_observer.compared == 1
    treatment.early_stop_observer.close()

    reset_rng()
    wrong.early_stop_coverage = 'full'
    wrong.early_stop_observer = EarlyStopObserver(
        'E', tmp_path / 'wrong.jsonl', tmp_path / 'control.jsonl')
    wrong.buffer_rewards[0] += 1.0
    with pytest.raises(RuntimeError, match='control snapshot mismatch'):
        wrong.update()
    wrong.early_stop_observer.close()
