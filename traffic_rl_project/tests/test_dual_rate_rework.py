"""Acceptance rework regression tests for the dual-rate interface.

Each test corresponds to one rejection item in docs/logs/RESULT.md (2026-12-19).
"""
import copy
import random

import numpy as np
import pytest
import torch

from src.algorithms.fast_chase_agent import (
    FAST_CHASE_OBS_DIM, FastChaseAgent,
)
from src.algorithms.mappo_agent import MAPPOAgent
from src.environments.train_fleet_env import TrainFleetEnv
from src.evaluation import evaluate_decompose
from src.trainer.config_schema import ExperimentConfig
from src.trainer.dual_rate import (
    DualRateFleetAgent, DualRateFleetInteraction, LearnedFastProvider,
    attach_fast_provider,
)
from src.trainer.registry import _build_agents
from src.trainer.specs.fast_chase_spec import (
    compute_fast_chase_input_standardization,
    labels_from_fast_events, split_fast_chase_time_blocks,
)
from src.trainer.specs.fleet_spec import warm_start_decompose_bc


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


def _fleet(max_steps=2, **overrides):
    cfg = {
        'num_trains': 3,
        'consist_preset': '10kt_1plus0',
        'grade_profile': 'long_downhill',
        'target_speed': 20.0,
        'max_steps': max_steps,
        'decompose': 'loco_ed_ab',
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': 'learned',
        'record_ed_audit': True,
    }
    cfg.update(overrides)
    return TrainFleetEnv(cfg)


def _make_bundle(supply='learned', bind_input_standardization=True,
                 **fast_kwargs):
    slow = MAPPOAgent(
        num_drones=3, obs_per_drone=12, act_per_drone=2, device='cpu',
        critic='per_agent', decision_interval=10, physics_dt=0.1,
        learning_rate=1e-4, epochs=1, batch_size=1,
    )
    fast = None
    if supply == 'learned':
        kw = dict(num_followers=2, v_min=11.111, v_max=20.8333,
                  device='cpu', epochs=1, batch_size=1, rng_seed=17)
        kw.update(fast_kwargs)
        fast = (_standardized_fast_agent(**kw) if bind_input_standardization
                else FastChaseAgent(**kw))
    return DualRateFleetAgent(slow, fast, supply)


def _state_snapshot(agent):
    return {
        'policy': {k: v.detach().clone() for k, v in agent.policy.state_dict().items()},
        'value': {k: v.detach().clone() for k, v in agent.value.state_dict().items()},
    }


def _rng_snapshot(bundle=None):
    snap = {
        'torch': torch.get_rng_state().clone(),
        'np': np.random.get_state(),
        'py': random.getstate(),
    }
    if bundle is not None and getattr(bundle, 'fast', None) is not None:
        snap['fast_rng'] = bundle.fast._rng.get_state().clone()
        snap['fast_np'] = copy.deepcopy(bundle.fast._np_rng.get_state())
    return snap


def _assert_rng_equal(a, b):
    assert torch.equal(a['torch'], b['torch'])
    assert np.array_equal(a['np'][1], b['np'][1])
    assert a['np'][2:] == b['np'][2:]
    assert a['py'] == b['py']
    if 'fast_rng' in a:
        assert torch.equal(a['fast_rng'], b['fast_rng'])
        assert np.array_equal(a['fast_np'][1], b['fast_np'][1])
        assert a['fast_np'][2:] == b['fast_np'][2:]


def _assert_state_dicts_equal(a, b):
    assert set(a) == set(b)
    for k in a:
        if torch.is_tensor(a[k]):
            assert a[k].shape == b[k].shape
            assert torch.equal(a[k].cpu(), b[k].cpu()), k
        else:
            assert a[k] == b[k], k


def _flatten(obj, prefix=''):
    out = {}
    if isinstance(obj, torch.Tensor):
        out[prefix] = obj.detach().cpu().double().numpy().reshape(-1)
    elif isinstance(obj, np.ndarray):
        out[prefix] = np.asarray(obj, dtype=np.float64).reshape(-1)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out.update(_flatten(v, f'{prefix}.{k}' if prefix else str(k)))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out.update(_flatten(v, f'{prefix}[{i}]'))
    elif isinstance(obj, (int, float, np.number)) and not isinstance(obj, bool):
        out[prefix] = np.asarray([float(obj)], dtype=np.float64)
    return out


def _max_diff(a, b):
    flat_a, flat_b = _flatten(a), _flatten(b)
    keys = sorted(set(flat_a) | set(flat_b))
    worst, worst_key = 0.0, None
    for k in keys:
        if k not in flat_a or k not in flat_b:
            return float('inf'), k
        va, vb = flat_a[k], flat_b[k]
        if va.shape != vb.shape:
            return float('inf'), k
        if va.size:
            d = float(np.max(np.abs(va - vb)))
            if d > worst:
                worst, worst_key = d, k
    return worst, worst_key


def test_model_source_validation_rejects_mismatches_before_mutation(tmp_path):
    learned = _make_bundle('learned')
    learned_path = tmp_path / 'learned.pt'
    learned.save(str(learned_path), metadata={'kind': 'test'})
    # 1. Old raw MAPPO loader must not silently ignore a learned fast policy.
    raw_slow = learned.slow
    pre = _state_snapshot(raw_slow)
    rng_pre = _rng_snapshot()
    with pytest.raises(ValueError):
        raw_slow.load(str(learned_path))
    for k, v in _state_snapshot(raw_slow)['policy'].items():
        assert torch.equal(v, pre['policy'][k])
    _assert_rng_equal(rng_pre, _rng_snapshot())

    # 2. Removing both signatures must not make a fast-weight package loadable
    #    into either arm, and rejection must precede any state/RNG mutation.
    raw = torch.load(learned_path, map_location='cpu', weights_only=False)
    raw.pop('dual_rate_signature', None)
    raw['fast_chase'].pop('model_signature', None)
    stripped_path = tmp_path / 'stripped.pt'
    torch.save(raw, stripped_path)
    for supply in ('learned', 'rule'):
        target = _make_bundle(supply)
        before = _state_snapshot(target.slow)
        fast_before = (_state_snapshot(target.fast)
                       if target.fast is not None else None)
        rng_before = _rng_snapshot(target)
        with pytest.raises((ValueError, KeyError)):
            target.load(str(stripped_path))
        for k, v in _state_snapshot(target.slow)['policy'].items():
            assert torch.equal(v, before['policy'][k])
        if fast_before is not None:
            for k, v in _state_snapshot(target.fast)['policy'].items():
                assert torch.equal(v, fast_before['policy'][k])
        _assert_rng_equal(rng_before, _rng_snapshot(target))

    # 3. Rule arm must reject a learned checkpoint before mutating slow state.
    rule = _make_bundle('rule')
    before = _state_snapshot(rule.slow)
    rng_before = _rng_snapshot(rule)
    with pytest.raises(ValueError):
        rule.load(str(learned_path))
    for k, v in _state_snapshot(rule.slow)['policy'].items():
        assert torch.equal(v, before['policy'][k])
    _assert_rng_equal(rng_before, _rng_snapshot(rule))

    # 4. Learned loader missing fast payload must reject before mutating slow.
    missing = dict(raw)
    missing.pop('fast_chase', None)
    missing_path = tmp_path / 'missing_fast.pt'
    torch.save(missing, missing_path)
    target = _make_bundle('learned')
    before = _state_snapshot(target.slow)
    rng_before = _rng_snapshot(target)
    with pytest.raises(ValueError):
        target.load(str(missing_path))
    for k, v in _state_snapshot(target.slow)['policy'].items():
        assert torch.equal(v, before['policy'][k])
    _assert_rng_equal(rng_before, _rng_snapshot(target))

    # 5. Attaching a learned bundle to an explicit rule environment must fail.
    env = _fleet(follower_chase_fast_supply='rule')
    try:
        with pytest.raises(ValueError):
            attach_fast_provider(env, learned, deterministic=True, store=False)
        assert env._fast_chase_callback is None
    finally:
        env.close()


def test_deterministic_interaction_and_slow_only_replay_refusal():
    bundle = _make_bundle('learned')
    env = _fleet(max_steps=2)
    try:
        inter = DualRateFleetInteraction(
            bundle, env, num_agents=env.num_agents, act_dim=env.act_dim,
            decision_interval=10, deterministic_eval=True, store_fast=False,
        )
        obs, _ = env.reset(options={'speed': 60.0 / 3.6})
        rng_before = _rng_snapshot(bundle)
        out1 = inter.act(obs)
        out2 = inter.act(obs)
        assert np.array_equal(out1[0], out2[0])
        assert np.array_equal(np.asarray(out1[1]), np.asarray(out2[1]))
        assert np.array_equal(out1[2][1], out2[2][1])
        assert np.array_equal(out1[2][2], out2[2][2])
        _assert_rng_equal(rng_before, _rng_snapshot(bundle))
        # Fast deterministic provider also repeats without consuming streams.
        fast_obs = np.zeros(FAST_CHASE_OBS_DIM, dtype=np.float32)
        f1 = inter.provider(env, 1, fast_obs, {}, 0)
        f2 = inter.provider(env, 1, fast_obs, {}, 0)
        assert f1['b'] == f2['b'] and f1['v_req_mps'] == f2['v_req_mps']
        _assert_rng_equal(rng_before, _rng_snapshot(bundle))
    finally:
        env.close()

    class _Args:
        replay_actions = 'recorded.npz'
        experiment = None

    # A slow-only replay stream cannot represent the dual-rate fast channel.
    with pytest.raises(SystemExit):
        evaluate_decompose._reject_slow_only_replay(
            _Args(), {'follower_chase_fast_policy': True})
    # Legacy/rule replay stays allowed.
    evaluate_decompose._reject_slow_only_replay(
        _Args(), {'follower_chase_fast_policy': False})


def test_registry_passes_fast_learning_rate_without_breaking_slow_agent():
    env_cfg = {
        'num_trains': 3, 'consist_preset': '10kt_1plus0',
        'grade_profile': 'long_downhill', 'target_speed': 20.0,
        'max_steps': 2, 'decompose': 'loco_ed_ab',
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': 'learned',
    }
    cfg = ExperimentConfig(
        env_type='fleet', algorithm='mappo', action='continuous',
        interaction='mappo_fleet', num_trains=3, decision_interval=10,
        env_cfg=env_cfg,
        algo_params={'critic': 'per_agent', 'learning_rate': 2e-4,
                     'fast_learning_rate': 1e-5, 'epochs': 1, 'batch_size': 1},
    )
    env = TrainFleetEnv(env_cfg)
    try:
        agent = _build_agents(env, cfg, 'cpu')
        assert agent.slow.optimizer.param_groups[0]['lr'] == pytest.approx(2e-4)
        assert agent.fast.optimizer.param_groups[0]['lr'] == pytest.approx(1e-5)
        # Rule arm uses the same regular config; no fast optimizer exists.
        env_rule = TrainFleetEnv(dict(
            env_cfg, follower_chase_fast_supply='rule'))
        try:
            rule_agent = _build_agents(env_rule, cfg, 'cpu')
            assert rule_agent.fast is None
            assert rule_agent.slow.optimizer.param_groups[0]['lr'] == pytest.approx(2e-4)
        finally:
            env_rule.close()
    finally:
        env.close()


def test_compute_gae_masked_rows_do_not_leak():
    agent = _standardized_fast_agent(num_followers=1, device='cpu')
    for v in (0.0, 1000.0):
        vals = np.array([[0.0], [v]], dtype=float)
        adv, _ret = agent.compute_gae(
            np.array([0.0, 0.0]), vals, np.array([0.0, 1.0]),
            np.array([[True], [False]]))
        assert adv[0, 0] == 0.0
    # Variable length / cross-episode / per-column masks: masked row values
    # and rewards must not guide or recurse into adjacent active rows.
    agent2 = _standardized_fast_agent(num_followers=2, device='cpu')
    masks = np.array([[1, 1], [1, 1], [0, 1], [1, 0], [1, 1]], dtype=bool)
    dones = np.array([0.0, 0.0, 0.0, 1.0, 1.0])
    vals = np.arange(10, dtype=float).reshape(5, 2) + 1.0
    rewards = np.array([1.0, 2.0, 0.5, 1.5, 2.5])
    adv, ret = agent2.compute_gae(rewards, vals, dones, masks)
    vals_bad = vals.copy()
    vals_bad[~masks] = 9999.0
    adv_bad, ret_bad = agent2.compute_gae(rewards, vals_bad, dones, masks)
    # Masked-row values in either column must not affect active advantages/returns.
    assert np.allclose(adv[masks], adv_bad[masks], atol=0, rtol=0)
    assert np.allclose(ret[masks], ret_bad[masks], atol=0, rtol=0)
    rewards_bad = rewards.copy()
    rewards_bad[2] = -500.0  # role is masked for col 0, active for col 1
    adv_rw, ret_rw = agent2.compute_gae(rewards_bad, vals, dones, masks)
    # Column 0 active rows ignore the masked-row reward; column 1 sees it.
    assert np.allclose(adv[masks[:, 0], 0], adv_rw[masks[:, 0], 0], atol=0, rtol=0)
    assert np.allclose(ret[masks[:, 0], 0], ret_rw[masks[:, 0], 0], atol=0, rtol=0)
    assert not np.allclose(adv[masks[:, 1], 1], adv_rw[masks[:, 1], 1])
    # Masked-row values do not leak into the preceding active step's advantage.
    vals_one = np.array([[0.0], [0.0], [0.0], [1000.0]])
    adv_one = agent2.compute_gae(
        np.zeros(4), vals_one, np.array([0.0, 0.0, 1.0, 1.0]),
        np.array([[1], [1], [1], [0]], dtype=bool))[0]
    assert adv_one[2, 0] == 0.0
    # b=0 is an active switch action; only the target amplitude is masked.
    agent3 = _standardized_fast_agent(num_followers=2, device='cpu', epochs=1,
                                  batch_size=2, rng_seed=3)
    obs = np.zeros((2, FAST_CHASE_OBS_DIM), dtype=np.float32)
    lp, _ = agent3.get_log_prob_and_entropy(
        obs, np.array([0, 0]), np.zeros(2, dtype=np.float32))
    for i in range(3):
        agent3.store_transition(obs, np.array([0, 0]), np.zeros(2),
                                1.0, lp, False, np.zeros(2))
    metrics = agent3.update()
    assert metrics['fast_active_fraction'] == pytest.approx(1.0)
    assert metrics['fast_switch_rate'] == 0.0
    assert np.isfinite(metrics['total_loss'])


def _event(ti, step=0):
    return {
        'ti': ti, 'step': step, 'obs': [0.0] * FAST_CHASE_OBS_DIM,
        'obs_detail': {
            'lead_tail_minus_self_head_m': 100.0,
            'lead_tail_position_m': 500.0,
            'self_head_position_m': 400.0,
            'lead_head_speed_mps': 15.0,
            'self_head_speed_mps': 14.0,
            'target_effective_gap_m': 90.0,
            'target_valid_bool': True,
            'cyclic_before_bool': False,
            'follower_role_is_tail': bool(ti == 2),
        },
    }


def test_time_block_split_groups_raw_steps_and_rejects_duplicate_trajectory():
    n_steps, followers = 1024, 2
    step_ids = np.repeat(np.arange(n_steps), followers)
    follower_ids = np.tile(np.arange(followers), n_steps)
    obs = np.stack([
        step_ids.astype(float), follower_ids.astype(float),
        np.zeros(n_steps * followers), np.zeros(n_steps * followers),
        np.zeros(n_steps * followers), np.zeros(n_steps * followers),
        np.zeros(n_steps * followers), np.zeros(n_steps * followers),
    ], axis=1).astype(np.float32)
    b = (step_ids % 2).astype(np.int64)
    x = np.zeros(n_steps * followers, dtype=np.float64)
    split = split_fast_chase_time_blocks(obs, b, x)
    assert split['block_steps'] == 512
    assert split['train']['counts']['steps'] == 512
    assert split['holdout']['counts']['steps'] == 512
    assert split['train']['counts']['rows'] == 1024
    assert split['holdout']['counts']['rows'] == 1024
    assert int(split['holdout']['row_indices'][0]) == 1024
    # Incomplete follower column group must reject explicitly.
    with pytest.raises(ValueError):
        split_fast_chase_time_blocks(obs[:-1], b[:-1], x[:-1])
    # Repeated trajectory fixture: identical groups appear in both halves.
    rows = np.tile(np.arange(1024), 2)
    dup_obs = np.tile(rows[:, None], (1, FAST_CHASE_OBS_DIM)).astype(np.float32)
    dup_b = (rows % 2).astype(np.int64)
    dup_x = np.zeros(rows.size, dtype=np.float64)
    with pytest.raises(ValueError, match='repeat|duplicat|trajectory'):
        split_fast_chase_time_blocks(dup_obs, dup_b, dup_x)
    # Learned event labels require complete, unique follower columns.
    vmin, vmax = 11.111, 20.8333
    with pytest.raises(ValueError):
        labels_from_fast_events([], vmin, vmax, expected_followers=2)
    with pytest.raises(ValueError):
        labels_from_fast_events([_event(1)], vmin, vmax, expected_followers=2)
    with pytest.raises(ValueError):
        labels_from_fast_events([_event(1), _event(1)], vmin, vmax,
                                expected_followers=2)
    ok = labels_from_fast_events([_event(1), _event(2)], vmin, vmax,
                                 expected_followers=2)
    assert ok['obs'].shape == (2, FAST_CHASE_OBS_DIM)


@pytest.mark.parametrize('bad_mode', ['missing', 'fewer', 'duplicate'])
def test_warm_start_learned_fast_events_fail_closed_and_restore_provider(
        tmp_path, bad_mode):
    env = _fleet(max_steps=2)
    bundle = _make_bundle('learned')
    original_provider = LearnedFastProvider(
        bundle.fast, env, deterministic=False, store=True)
    env.set_fast_chase_provider(original_provider)
    orig_step = env.step

    def _bad_step(action):
        obs, reward, term, trunc, info = orig_step(action)
        info = dict(info)
        evs = list(info.get('fast_chase_events') or [])
        if bad_mode == 'missing':
            evs = []
        elif bad_mode == 'fewer':
            evs = evs[:1]
        else:
            evs = [evs[0], evs[0]]
        info['fast_chase_events'] = evs
        return obs, reward, term, trunc, info

    env.step = _bad_step
    try:
        with pytest.raises((RuntimeError, ValueError)):
            warm_start_decompose_bc(
                bundle, env, episodes=1, bc_epochs=1, max_steps=2,
                init_speed=60.0 / 3.6, save_dir=None)
        assert env.follower_chase_fast_supply == 'learned'
        assert env._fast_chase_callback is original_provider
    finally:
        env.close()


def test_worker_payload_mismatch_rejected_before_mutation():
    parent = _make_bundle('learned')
    payload = parent.weights_payload()
    worker = _make_bundle('learned')
    before_slow = _state_snapshot(worker.slow)
    before_fast = _state_snapshot(worker.fast)
    rng_before = _rng_snapshot(worker)
    bad_payloads = []
    p = copy.deepcopy(payload)
    p.pop('fast')
    bad_payloads.append(p)
    p = copy.deepcopy(payload)
    p['supply'] = 'rule'
    bad_payloads.append(p)
    p = copy.deepcopy(payload)
    p.pop('dual_rate_signature')
    bad_payloads.append(p)
    p = copy.deepcopy(payload)
    p['model_signature']['fast_num_followers'] = 3
    bad_payloads.append(p)
    p = copy.deepcopy(payload)
    p['fast']['policy'] = {}
    bad_payloads.append(p)
    for bad in bad_payloads:
        with pytest.raises((ValueError, RuntimeError, KeyError)):
            worker.load_weights_payload(bad)
        for k, v in _state_snapshot(worker.slow)['policy'].items():
            assert torch.equal(v, before_slow['policy'][k])
        for k, v in _state_snapshot(worker.fast)['policy'].items():
            assert torch.equal(v, before_fast['policy'][k])
        _assert_rng_equal(rng_before, _rng_snapshot(worker))
    # The valid payload still loads.
    worker.load_weights_payload(payload)
    assert _max_diff(worker.fast.policy.state_dict(),
                     parent.fast.policy.state_dict())[0] == 0.0


def test_warm_start_success_restores_learned_provider():
    env = _fleet(max_steps=2)
    # Production warm start begins with an unbound fast policy; the train-split
    # statistics are computed and bound once during collection.
    bundle = _make_bundle('learned', bind_input_standardization=False)
    original_provider = LearnedFastProvider(
        bundle.fast, env, deterministic=False, store=True)
    env.set_fast_chase_provider(original_provider)
    seen_supplies = []
    orig_step = env.step

    def _spy_step(action):
        out = orig_step(action)
        info = out[4]
        for ev in (info.get('fast_chase_events') or []):
            aux = ev.get('fast_aux') or {}
            seen_supplies.append(aux.get('supply'))
        return out

    env.step = _spy_step
    try:
        warm_start_decompose_bc(
            bundle, env, episodes=1, bc_epochs=1, max_steps=1,
            init_speed=60.0 / 3.6, save_dir=None)
        assert seen_supplies and set(seen_supplies) == {'rule'}
        assert env.follower_chase_fast_supply == 'learned'
        assert env._fast_chase_callback is original_provider
    finally:
        env.close()


def _feed_bundle(bundle):
    # Fixed synthetic slow batch (3 agents, 12 obs, 2 actions), no RNG.
    slow_obs = np.linspace(-0.2, 0.2, 3 * 12, dtype=np.float32)
    slow_act = np.array([0.1, -0.2, 0.05, 0.0, -0.1, 0.2], dtype=np.float32)
    slow_lp = bundle.slow.get_log_prob(slow_obs, slow_act)
    slow_val = bundle.slow.get_value(slow_obs)
    for i in range(4):
        bundle.slow.store_transition(
            slow_obs, slow_act, 1.0 + 0.1 * i, slow_lp,
            bool(i == 3), slow_val)
    # Fixed synthetic fast batch (2 followers, 8 obs).
    fast_obs = np.zeros((2, FAST_CHASE_OBS_DIM), dtype=np.float32)
    fast_b = np.array([1, 0], dtype=np.int64)
    fast_z = np.array([0.3, -0.4], dtype=np.float32)
    fast_lp, _ = bundle.fast.get_log_prob_and_entropy(fast_obs, fast_b, fast_z)
    fast_val = bundle.fast.get_value(fast_obs)
    for i in range(4):
        bundle.fast.store_transition(
            fast_obs, fast_b, fast_z, 1.0 + 0.1 * i, fast_lp,
            bool(i == 3), fast_val)


def test_resume_same_synthetic_batch_update_matches_continuous(tmp_path):
    continuous = _make_bundle('learned')
    _feed_bundle(continuous)
    continuous.slow.update()
    continuous.fast.update()
    assert continuous.slow.optimizer.state
    assert continuous.fast.optimizer.state
    ckpt = tmp_path / 'resume.pt'
    continuous.save(str(ckpt), metadata={'kind': 'test'})
    resumed = _make_bundle('learned')
    resumed.load(str(ckpt))
    # Same checkpoint state before any new batch.
    assert _max_diff(continuous.slow.policy.state_dict(),
                     resumed.slow.policy.state_dict())[0] == 0.0
    assert _max_diff(continuous.fast.policy.state_dict(),
                     resumed.fast.policy.state_dict())[0] == 0.0
    _assert_rng_equal(_rng_snapshot(continuous), _rng_snapshot(resumed))
    # Feed the same synthetic batch to both independent instances. Slow
    # updates consume process-global RNG, so rewind it to the same restored
    # state before each independent update; fast instances own private streams.
    _feed_bundle(continuous)
    _feed_bundle(resumed)
    pre_slow = _rng_snapshot(continuous)

    def _restore_global(snap):
        torch.set_rng_state(snap['torch'].clone())
        np.random.set_state(copy.deepcopy(snap['np']))
        random.setstate(snap['py'])

    _restore_global(pre_slow)
    m_c_slow = continuous.slow.update()
    post_c_global = _rng_snapshot()
    _restore_global(pre_slow)
    m_r_slow = resumed.slow.update()
    post_r_global = _rng_snapshot()
    m_c_fast = continuous.fast.update()
    m_r_fast = resumed.fast.update()
    assert m_c_slow['total_loss'] == pytest.approx(m_r_slow['total_loss'], abs=0.0)
    assert m_c_fast['total_loss'] == pytest.approx(m_r_fast['total_loss'], abs=0.0)
    _assert_rng_equal(post_c_global, post_r_global)
    checks = {
        'slow.policy': (continuous.slow.policy.state_dict(),
                        resumed.slow.policy.state_dict()),
        'slow.value': (continuous.slow.value.state_dict(),
                       resumed.slow.value.state_dict()),
        'slow.optimizer': (continuous.slow.optimizer.state_dict(),
                           resumed.slow.optimizer.state_dict()),
        'fast.policy': (continuous.fast.policy.state_dict(),
                        resumed.fast.policy.state_dict()),
        'fast.value': (continuous.fast.value.state_dict(),
                       resumed.fast.value.state_dict()),
        'fast.optimizer': (continuous.fast.optimizer.state_dict(),
                           resumed.fast.optimizer.state_dict()),
    }
    diffs = {}
    for name, (a, b) in checks.items():
        d, key = _max_diff(a, b)
        diffs[name] = (d, key)
        assert d < 1e-8, f'{name} max diff {d} at {key}'
    assert continuous.slow.value_norm.mean == pytest.approx(
        resumed.slow.value_norm.mean, abs=1e-12)
    assert continuous.slow.value_norm.std == pytest.approx(
        resumed.slow.value_norm.std, abs=1e-12)
    assert continuous.slow.value_norm.count == resumed.slow.value_norm.count
    assert continuous.fast.value_norm.mean == pytest.approx(
        resumed.fast.value_norm.mean, abs=1e-12)
    assert continuous.fast.value_norm.std == pytest.approx(
        resumed.fast.value_norm.std, abs=1e-12)
    assert continuous.fast.value_norm.count == resumed.fast.value_norm.count
    assert continuous.fast.reward_rms.mean == pytest.approx(
        resumed.fast.reward_rms.mean, abs=1e-12)
    assert continuous.fast.reward_rms.var == pytest.approx(
        resumed.fast.reward_rms.var, abs=1e-12)
    assert continuous.fast.reward_rms.count == resumed.fast.reward_rms.count
    assert continuous.slow.training_step == resumed.slow.training_step
    assert continuous.fast.training_step == resumed.fast.training_step
    _assert_rng_equal(_rng_snapshot(continuous), _rng_snapshot(resumed))
    # Follow-up stochastic and deterministic actions must match after update.
    s_obs = np.zeros(3 * 12, dtype=np.float32)
    f_obs = np.zeros((2, FAST_CHASE_OBS_DIM), dtype=np.float32)
    pre_action = _rng_snapshot(continuous)
    _restore_global(pre_action)
    s_c = continuous.slow.select_actions(s_obs, deterministic=False)[0]
    _restore_global(pre_action)
    s_r = resumed.slow.select_actions(s_obs, deterministic=False)[0]
    assert np.array_equal(s_c, s_r)
    f_c = continuous.fast.act(f_obs, deterministic=False)
    f_r = resumed.fast.act(f_obs, deterministic=False)
    for key in ('b', 'z', 'log_prob', 'v_req_mps', 'value'):
        assert np.array_equal(f_c[key], f_r[key]), key
    assert np.array_equal(
        continuous.slow.select_actions(s_obs, deterministic=True)[0],
        resumed.slow.select_actions(s_obs, deterministic=True)[0])
    assert np.array_equal(
        continuous.fast.act(f_obs, deterministic=True)['v_req_mps'],
        resumed.fast.act(f_obs, deterministic=True)['v_req_mps'])
