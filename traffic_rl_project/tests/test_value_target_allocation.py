"""Denominator-only allocation checks, without rollout or optimizer updates."""
import random
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from src.algorithms.mappo_agent import MAPPOAgent
from src.trainer.config_schema import cfg_to_dict, parse_experiment_yaml
from src.trainer.registry import _build_agents


@pytest.fixture(autouse=True)
def forbid_updates(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('optimizer updates are outside offline validation')
    monkeypatch.setattr(torch.optim.Adam, 'step', forbidden)


def agent(mode='legacy', critic='per_agent'):
    return MAPPOAgent(3, 4, 2, critic=critic, value_target_allocation=mode)


def reference(base, dones, candidate=False):
    out = np.array(base, dtype=np.float64, copy=True)
    cuts = np.flatnonzero(dones > 0) + 1
    boundaries = list(zip(np.r_[0, cuts], np.r_[cuts, len(base)]))
    eligible = [(s, e) for s, e in boundaries if e - s >= 4]
    if len(eligible) < 4:
        return out
    totals = [float(base[s:e].sum()) for s, e in eligible]
    q = np.quantile(totals, .02)
    for (s, e), total in zip(eligible, totals):
        if total < q:
            n = base.shape[1] if candidate and base.ndim == 2 else 1
            out[s:e] += (q - total) / ((e - s) * n)
    return out


def batch(lengths, levels, columns=3):
    base = np.concatenate([
        np.full((length, columns), level, dtype=np.float64)
        for length, level in zip(lengths, levels)
    ])
    dones = np.zeros(len(base))
    dones[np.cumsum(lengths) - 1] = 1
    return base, dones


@pytest.mark.parametrize('mode', ['legacy', 'conserve_total'])
@pytest.mark.parametrize('lengths,levels', [
    ([4, 4, 4, 4], [-100, -10, -5, -1]),
    ([4, 5, 7, 9, 11], [-100, -10, -5, -1, 1]),
    ([3, 4, 5, 6, 8], [-1000, -100, -5, -1, 1]),
    ([4, 4, 4], [-100, -10, -1]),
    ([1, 2, 3, 3], [-100, -10, -5, -1]),
    ([4, 4, 4, 4], [-100, -100, -5, -1]),
    ([4, 4, 4, 4], [0, 0, 0, 0]),
    ([4] * 101, list(range(-101, 0))),
])
def test_formula_edges(mode, lengths, levels):
    base, dones = batch(lengths, levels)
    original = base.copy()
    result = agent(mode)._winsorize_by_traj(base, dones)
    np.testing.assert_array_equal(result, reference(base, dones, mode == 'conserve_total'))
    np.testing.assert_array_equal(base, original)


@pytest.mark.parametrize('column_shape', [None, 1])
def test_scalar_output_is_identical(column_shape):
    base, dones = batch([4, 5, 6, 7], [-100, -10, -5, -1], 1)
    if column_shape is None:
        base = base[:, 0]
    old = agent()._winsorize_by_traj(base, dones)
    new = agent('conserve_total')._winsorize_by_traj(base, dones)
    np.testing.assert_array_equal(old, new)


def test_unterminated_final_segment_uses_existing_eligibility():
    base, dones = batch([4, 5, 6, 7], [-10, -5, -1, -100])
    dones[-1] = 0
    new = agent('conserve_total')._winsorize_by_traj(base, dones)
    np.testing.assert_array_equal(new, reference(base, dones, True))
    assert (new[-7:] != base[-7:]).any()


def test_scalar_compute_gae_advantages_and_targets_unchanged():
    rewards, dones = batch([4, 5, 6, 7], [-100, -10, -5, -1], 1)
    rewards = rewards[:, 0]
    values = np.arange(len(rewards), dtype=np.float64)
    old = agent(critic='centralized_scalar').compute_gae(rewards, values, dones)
    new = agent('conserve_total', critic='centralized_scalar').compute_gae(
        rewards, values, dones)
    for left, right in zip(old, new):
        np.testing.assert_array_equal(left, right)


def test_actual_column_count_not_fixed_three_and_no_post_clip():
    base, dones = batch([4] * 4, [-200000, 200000, 200000, 200000], 5)
    base[0] = 200000
    new = agent('conserve_total')._winsorize_by_traj(base, dones)
    np.testing.assert_array_equal(new, reference(base, dones, True))
    assert (new[0] > 200000).all()
    expected = np.quantile([base[i:i + 4].sum() for i in range(0, 16, 4)], .02)
    assert (new[:4] - base[:4]).sum() == pytest.approx(expected - base[:4].sum())


def test_compute_gae_preserves_advantages_rng_and_input():
    rewards, dones = batch([4, 5, 6, 7], [-100, -10, -5, -1])
    values = np.arange(rewards.size, dtype=np.float64).reshape(rewards.shape)
    old, new = agent(), agent('conserve_total')
    old.trace_update, new.trace_update = {}, {}
    state_py, state_np, state_torch = (
        random.getstate(), np.random.get_state(), torch.get_rng_state().clone())
    adv_old, target_old = old.compute_gae(rewards, values, dones)
    adv_new, target_new = new.compute_gae(rewards, values, dones)
    np.testing.assert_array_equal(adv_old, adv_new)
    np.testing.assert_array_equal(old.trace_update['gae_raw'], new.trace_update['gae_raw'])
    base = np.clip(old.trace_update['gae_raw'] + values, -200000, 200000)
    np.testing.assert_array_equal(target_old, reference(base, dones))
    np.testing.assert_array_equal(target_new, reference(base, dones, True))
    assert (target_old != target_new).any()
    assert random.getstate() == state_py
    np.testing.assert_equal(np.random.get_state(), state_np)
    assert torch.equal(torch.get_rng_state(), state_torch)


@pytest.mark.parametrize('bad', ['candidate', '', None, True, 3, [], {}])
def test_invalid_constructor_selector(bad):
    with pytest.raises(ValueError, match='value_target_allocation'):
        agent(bad)


@pytest.mark.parametrize('mode', [None, 'legacy', 'conserve_total'])
def test_real_parser_registry_slow_construction(tmp_path, mode):
    path = tmp_path / 'experiment.yaml'
    path.write_text('algorithm: mappo\ninteraction: mappo_fleet\n'
                    'algo_params:\n  critic: per_agent\n', encoding='utf-8')
    overrides = [] if mode is None else [f'algo_params.value_target_allocation={mode}']
    cfg = parse_experiment_yaml(path, overrides)
    # Unit-level geometry descriptor only; archive verifier also constructs real env.
    env = SimpleNamespace(num_agents=3, num_trains=3, obs_dim=12, act_dim=2, dt=.1,
                          follower_chase_fast_policy=True,
                          follower_chase_fast_supply='rule')
    composite = _build_agents(env, cfg, 'cpu')
    assert composite.slow.value_target_allocation == (mode or 'legacy')
    assert composite.fast is None
    assert cfg_to_dict(cfg)['algo_params'].get(
        'value_target_allocation', 'legacy') == (mode or 'legacy')


@pytest.mark.parametrize('bad', ['wrong', 'null', 'true', '3'])
def test_invalid_parser_override_before_construction(tmp_path, bad):
    path = tmp_path / 'experiment.yaml'
    path.write_text('algorithm: mappo\n', encoding='utf-8')
    with pytest.raises(ValueError, match='value_target_allocation'):
        parse_experiment_yaml(path, [f'algo_params.value_target_allocation={bad}'])


def test_invalid_yaml_selector(tmp_path):
    path = tmp_path / 'experiment.yaml'
    path.write_text('algo_params:\n  value_target_allocation: wrong\n', encoding='utf-8')
    with pytest.raises(ValueError, match='value_target_allocation'):
        parse_experiment_yaml(path)


def test_default_matches_explicit_control():
    base, dones = batch([4, 5, 6, 7], [-100, -10, -5, -1])
    default = MAPPOAgent(3, 4, 2)
    assert default.value_target_allocation == 'legacy'
    np.testing.assert_array_equal(default._winsorize_by_traj(base, dones),
                                  agent()._winsorize_by_traj(base, dones))
