"""P3.1/P3.2 mechanism checks for discrete AB requests (A0 vs A1).

These tests cover only the mechanism boundary: configuration delivery, the
three-class request mapping into the existing controller gates, rule/safety
audit records, hybrid policy sampling/log-prob consistency, BC initialization
comparability, checkpoint compatibility and non-zero learning gradients.
"""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch
import yaml

from src.algorithms.mappo_agent import (
    AB_PRIOR_PROBS,
    AB_REQUEST_CLASSES,
    AB_REQUEST_VALUES,
    ContinuousPolicyNetwork,
    HybridPolicyNetwork,
    MAPPOAgent,
    _torch_ab_values_to_indices,
    ab_values_to_class_indices,
)
from src.controllers.multi_loco_controller import MultiLocoController
from src.environments.train_fleet_env import TrainFleetEnv
from src.trainer.interaction import MappoFleetInteraction
from src.trainer.specs.fleet_spec import warm_start_decompose_bc


ROOT = Path(__file__).resolve().parents[1]


def _fleet(ab_request_mode='continuous', **overrides):
    cfg = {
        'num_trains': 1,
        'consist_preset': '10kt_1plus1',
        'grade_profile': 'long_downhill',
        'target_speed': 20.0,
        'max_steps': 5,
        'decompose': 'loco_ed_ab',
        'ab_request_mode': ab_request_mode,
    }
    cfg.update(overrides)
    return TrainFleetEnv(cfg)


def _agent(mode='discrete', num=2, obs=4, **kwargs):
    return MAPPOAgent(num_drones=num, obs_per_drone=obs, act_per_drone=2,
                      ab_request_mode=mode, device='cpu', **kwargs)


# ---------------------------------------------------------------------------
# P3.1 configuration delivery and schema / zero-regression boundary
# ---------------------------------------------------------------------------
def test_ab_request_mode_delivered_to_env_and_every_controller():
    for mode in ('continuous', 'discrete'):
        env = _fleet(mode)
        try:
            assert env.ab_request_mode == mode
            assert len(env.multi_loco_controllers) == env.num_trains
            assert all(c.ab_request_mode == mode
                       for c in env.multi_loco_controllers)
        finally:
            env.close()
    env = _fleet('discrete', formation_relative_speed_obs=True)
    try:
        assert env.obs_dim == 14
        assert env.observation_schema['name'] == 'loco_ed_ab_discrete_relative_speed_v1'
        assert env.observation_schema['ab_request_mode'] == 'discrete'
        assert env.observation_schema['ab_request_classes'] == list(AB_REQUEST_CLASSES)
        assert env.observation_schema['ab_request_values'] == list(AB_REQUEST_VALUES)
    finally:
        env.close()


def test_continuous_default_schema_is_unchanged():
    env = _fleet()
    try:
        assert env.observation_schema['name'] == 'loco_ed_ab_base12'
        assert 'ab_request_mode' not in env.observation_schema
        obs, _ = env.reset(options={'speed': 60.0 / 3.6})
        assert obs.shape == (env.num_agents, 12)
    finally:
        env.close()
    agent = _agent('continuous')
    assert isinstance(agent.policy, ContinuousPolicyNetwork)
    assert not agent._is_discrete_ab


def test_discrete_ab_rejects_incompatible_combinations():
    with pytest.raises(ValueError, match='ab_request_mode'):
        _fleet('invalid')
    with pytest.raises(ValueError, match='action_mode'):
        _fleet('discrete', action_mode='direct_ed_ab')
    with pytest.raises(ValueError, match='rule_param_probe'):
        _fleet('discrete', rule_param_probe=True)
    with pytest.raises(ValueError, match='mask_lever'):
        _fleet('discrete', mask_lever='ab')
    with pytest.raises(ValueError, match='decompose'):
        TrainFleetEnv({
            'num_trains': 1, 'consist_preset': '10kt_1plus1',
            'grade_profile': 'long_downhill', 'decompose': 'loco_notch',
            'ab_request_mode': 'discrete',
        })
    with pytest.raises(ValueError, match='act_per_drone=2'):
        MAPPOAgent(2, 4, 1, ab_request_mode='discrete', device='cpu')


def test_discrete_config_key_passes_effectiveness_guard(tmp_path):
    spec = importlib.util.spec_from_file_location(
        'cfg_guard', ROOT / 'scripts' / 'check_env_cfg_effectiveness.py')
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    path = tmp_path / 'a1.yaml'
    path.write_text(yaml.safe_dump({'env_cfg': {
        'num_trains': 1,
        'consist_preset': '10kt_1plus1',
        'grade_profile': 'long_downhill',
        'max_steps': 3,
        'decompose': 'loco_ed_ab',
        'ab_request_mode': 'discrete',
    }}), encoding='utf-8')
    errors, warns, checked = guard.check_one(path)
    assert not any(err[0] == 'ab_request_mode' for err in errors)
    assert checked >= 6


def test_registry_and_interaction_inherit_discrete_mode(monkeypatch):
    from src.trainer.registry import _build_agents, _build_interaction
    env = _fleet('discrete')
    try:
        cfg = SimpleNamespace(algorithm='mappo', interaction='mappo_fleet',
                              decision_interval=10, algo_params={},
                              num_trains=1)
        agent = _build_agents(env, cfg, 'cpu')
        assert agent.ab_request_mode == 'discrete'
        assert isinstance(agent.policy, HybridPolicyNetwork)
        inter = _build_interaction(env, agent, cfg)
        assert inter.ab_request_mode == 'discrete'
        bad = SimpleNamespace(algorithm='mappo', interaction='mappo_fleet',
                              decision_interval=10,
                              algo_params={'ab_request_mode': 'continuous'},
                              num_trains=1)
        with pytest.raises(ValueError, match='conflicts'):
            _build_agents(env, bad, 'cpu')
        with pytest.raises(ValueError, match='conflicts'):
            MappoFleetInteraction(agent, env, num_agents=env.num_agents,
                                  act_dim=2, ab_request_mode='continuous')
    finally:
        env.close()


# ---------------------------------------------------------------------------
# P3.2 request mapping, controller gates, rule/safety audit
# ---------------------------------------------------------------------------
def test_ab_value_mapping_and_validation():
    vals = np.asarray(AB_REQUEST_VALUES, dtype=float)
    classes = ab_values_to_class_indices(vals)
    assert classes.tolist() == [0, 1, 2]
    assert AB_REQUEST_CLASSES == ('follow', 'apply', 'suppress')
    assert _torch_ab_values_to_indices(
        torch.tensor(vals, dtype=torch.float32)).tolist() == [0, 1, 2]
    for bad in ([0.5], [np.nan], [np.inf]):
        with pytest.raises(ValueError):
            ab_values_to_class_indices(bad)
        with pytest.raises(ValueError):
            _torch_ab_values_to_indices(torch.tensor(bad, dtype=torch.float32))


def test_three_discrete_requests_reach_controller_gates_and_audit():
    env = _fleet('discrete', record_ed_audit=True)
    try:
        env.reset(options={'speed': 60.0 / 3.6})
        ctrl = env.multi_loco_controllers[0]
        n_loco = env.num_agents
        baseline = np.zeros((n_loco, 2), dtype=float)
        baseline[:, 0] = 0.2
        ctrl.get_action_cyclic_braking = lambda *a, **k: baseline.copy()
        for tr in env.trains:
            tr.dynamics.vel[:] = 15.0

        # APPLY: baseline has no AB and safety gates allow the first new source;
        # the second locomotive is refused by the existing concurrent-source gate.
        act = np.zeros((n_loco, 2), dtype=float)
        act[:, 1] = -1.0
        _obs, _r, _term, _trunc, info = env.step(act)
        row = info['ed_audit'][0]
        assert row['ab_request_class'].tolist() == ['apply'] * n_loco
        assert row['ab_request_value'].tolist() == [-1.0] * n_loco
        assert row['ab_branch'][0] == 'apply'
        assert set(row['ab_branch'][1:].tolist()) <= {'concurrent_veto'}
        assert row['env_final_ab'][0] == MultiLocoController.AB_FALLBACK_NOTCH
        assert np.all(row['env_final_ab'][1:] == 0.0)

        # FOLLOW: no AB request, controller stays on the rule baseline.
        env.reset(options={'speed': 60.0 / 3.6})
        ctrl = env.multi_loco_controllers[0]
        baseline_ab = baseline.copy()
        baseline_ab[:, 1] = -0.4
        ctrl.get_action_cyclic_braking = lambda *a, **k: baseline_ab.copy()
        for tr in env.trains:
            tr.dynamics.vel[:] = 15.0
        _obs, _r, _term, _trunc, info = env.step(np.zeros((n_loco, 2)))
        row = info['ed_audit'][0]
        assert row['ab_request_class'].tolist() == ['follow'] * n_loco
        assert row['ab_branch'].tolist() == ['neutral'] * n_loco
        assert row['env_final_ab'][0] == pytest.approx(-0.4)
        assert np.all(row['env_final_ab'][1:] == 0.0)

        # SUPPRESS accepted: baseline AB active, far below the speed ceiling.
        env.reset(options={'speed': 60.0 / 3.6})
        ctrl = env.multi_loco_controllers[0]
        ctrl.get_action_cyclic_braking = lambda *a, **k: baseline_ab.copy()
        for tr in env.trains:
            tr.dynamics.vel[:] = 15.0
        act = np.zeros((n_loco, 2), dtype=float)
        act[:, 1] = 1.0
        _obs, _r, _term, _trunc, info = env.step(act)
        row = info['ed_audit'][0]
        assert row['ab_request_class'].tolist() == ['suppress'] * n_loco
        assert row['ab_branch'].tolist() == ['suppress'] * n_loco
        assert np.all(row['env_final_ab'] == 0.0)

        # SUPPRESS refused: near speed ceiling -> speed_veto keeps baseline AB.
        env.reset(options={'speed': 60.0 / 3.6})
        ctrl = env.multi_loco_controllers[0]
        ctrl.get_action_cyclic_braking = lambda *a, **k: baseline_ab.copy()
        for tr in env.trains:
            tr.dynamics.vel[:] = env.v_max
        act = np.zeros((n_loco, 2), dtype=float)
        act[:, 1] = 1.0
        _obs, _r, _term, _trunc, info = env.step(act)
        row = info['ed_audit'][0]
        assert row['ab_request_class'].tolist() == ['suppress'] * n_loco
        assert row['ab_branch'].tolist() == ['speed_veto'] * n_loco
        # At the line limit the existing emergency bypass admits the baseline AB.
        assert np.allclose(row['env_final_ab'], -0.4)

        # APPLY refused by refill gate -> refill_veto recorded, no new source.
        env.reset(options={'speed': 60.0 / 3.6})
        ctrl = env.multi_loco_controllers[0]
        baseline0 = baseline.copy()
        ctrl.get_action_cyclic_braking = lambda *a, **k: baseline0.copy()
        ctrl._ab_last_release_step = [ctrl._ab_step] * n_loco
        for tr in env.trains:
            tr.dynamics.vel[:] = 15.0
        act = np.zeros((n_loco, 2), dtype=float)
        act[:, 1] = -1.0
        _obs, _r, _term, _trunc, info = env.step(act)
        row = info['ed_audit'][0]
        assert row['ab_request_class'].tolist() == ['apply'] * n_loco
        assert row['ab_branch'].tolist() == ['refill_veto'] * n_loco
        assert np.all(row['env_final_ab'] == baseline0[:, 1])
        assert env.multi_loco_controllers[0].ab_refill_veto_count >= n_loco
    finally:
        env.close()


def test_discrete_env_rejects_noncanonical_ab_action():
    env = _fleet('discrete')
    try:
        env.reset(options={'speed': 60.0 / 3.6})
        for bad in (0.5, np.nan, np.inf):
            act = np.zeros((env.num_agents, 2), dtype=float)
            act[:, 1] = bad
            with pytest.raises(ValueError, match='discrete AB action values'):
                env.step(act)
    finally:
        env.close()


def test_discrete_decision_trace_records_request_class_and_safety_fields():
    from src.trainer.decision_trace import DecisionTrace
    env = _fleet('discrete', record_ed_audit=True, reward_term_log=True)
    try:
        env.reset(options={'speed': 60.0 / 3.6})
        trace = DecisionTrace(env, seed=3)
        act = np.zeros((env.num_agents, 2), dtype=float)
        act[:, 1] = 1.0
        _obs, _r, _term, _trunc, info = env.step(act)
        trace.record(env, info)
        arrays = trace.arrays(interval=1)
        assert arrays['ab_request_class'].shape == (1, env.num_agents)
        assert arrays['ab_request_class'][0, 0] == b'suppress'
        assert arrays['safety_actions_modified'].shape == (1, env.num_agents)
        assert arrays['safety_ab_vetoed'].shape == (1, env.num_agents)
        assert arrays['safety_event_count'].shape == (1, env.num_agents)
        assert arrays['safety_rules'].shape == (1, env.num_trains)
    finally:
        env.close()


def test_discrete_safety_intervention_is_recorded_in_audit():
    env = _fleet('discrete', record_ed_audit=True)
    try:
        env.reset(options={'speed': 60.0 / 3.6})
        ctrl = env.multi_loco_controllers[0]
        n_loco = env.num_agents
        request = np.zeros((n_loco, 2), dtype=float)
        request[:, 0] = 0.4
        request[:, 1] = -0.4
        mapped_rl = []

        def fake_controller(tr, rl, **kwargs):
            mapped_rl.append(np.asarray(rl, dtype=float).copy())
            ctrl.last_ab_branch = np.full(n_loco, 'apply', dtype='U16')
            ctrl.last_requested_edab = request.copy()
            ctrl.last_final_edab = request.copy()
            ctrl.last_ed_clip_mask = np.zeros(n_loco, dtype=bool)
            return request.copy(), request.copy()

        ctrl.get_action_decomposed = fake_controller
        for tr in env.trains:
            tr.safety.ab_new_source_veto = lambda snap: True
            original_protect = tr.safety.protect

            def protect_and_record(throttle, snap, _tr=tr, _orig=original_protect):
                out = _orig(throttle, snap)
                _tr.safety.last_events.append({'rule': 'test_safety_projection'})
                return out * 0.5

            tr.safety.protect = protect_and_record
        act = np.zeros((n_loco, 2), dtype=float)
        act[:, 1] = -1.0
        _obs, _r, _term, _trunc, info = env.step(act)
        assert mapped_rl and np.allclose(mapped_rl[0][:, 1], -1.0)
        row = info['ed_audit'][0]
        assert row['ab_request_class'].tolist() == ['apply'] * n_loco
        assert row['safety_actions_modified'] is True
        assert row['safety_ab_vetoed'] is True
        assert row['safety_event_count'] >= 1
        assert 'test_safety_projection' in row['safety_rules']
        assert np.all(row['actual_loco_ed'] < row['env_final_ed'])
        assert info['ab_safety_vetoed'] >= 1
    finally:
        env.close()


# ---------------------------------------------------------------------------
# P3.2 hybrid policy sampling / log_prob / update gradient
# ---------------------------------------------------------------------------
def test_discrete_select_actions_matches_get_log_prob_and_manual_density():
    torch.manual_seed(7)
    np.random.seed(7)
    agent = _agent('discrete', num=3, obs=4)
    obs = np.random.RandomState(0).randn(3, 4).astype(np.float32).flatten()
    actions, log_prob = agent.select_actions(obs, deterministic=False)
    act2 = actions.reshape(3, 2)
    assert set(np.unique(act2[:, 1]).tolist()) <= set(AB_REQUEST_VALUES)
    recomputed = agent.get_log_prob(obs, actions)
    np.testing.assert_allclose(recomputed, log_prob, atol=1e-6, rtol=0)

    obs_t = torch.as_tensor(obs.reshape(3, 4))
    act_t = torch.as_tensor(act2)
    with torch.no_grad():
        mean, log_std, ab_logits = agent.policy(obs_t)
        ed_dist = torch.distributions.Normal(mean[:, 0], torch.exp(log_std[:, 0]))
        ab_dist = torch.distributions.Categorical(logits=ab_logits)
        classes = ab_values_to_class_indices(act2[:, 1])
        manual = ed_dist.log_prob(act_t[:, 0]) + ab_dist.log_prob(
            torch.as_tensor(classes))
        np.testing.assert_allclose(manual.numpy(), log_prob, atol=1e-6, rtol=0)
        entropy = ed_dist.entropy() + ab_dist.entropy()
        assert torch.isfinite(entropy).all()
        assert torch.all(ab_dist.entropy() > 0)
        _, _, _, helper_lp, helper_entropy = agent._hybrid_log_prob_and_entropy(
            obs_t, act_t)
        np.testing.assert_allclose(helper_lp.numpy(), log_prob, atol=1e-6, rtol=0)
        np.testing.assert_allclose(helper_entropy.numpy(), entropy.numpy(),
                                   atol=1e-6, rtol=0)


def test_discrete_select_actions_clamp_log_prob_consistency():
    agent = _agent('discrete', num=2, obs=4)
    mean = torch.full((2, 2), 2.0)
    log_std = torch.zeros((2, 2))
    logits = torch.zeros((2, 3))
    agent.policy = lambda _x: (mean, log_std, logits)
    obs = np.zeros(2 * 4, dtype=np.float32)
    actions, log_prob = agent.select_actions(obs, deterministic=False)
    act2 = actions.reshape(2, 2)
    assert np.allclose(act2[:, 0], 1.0)  # sampled ED is clamped to [-1, 1]
    recomputed = agent.get_log_prob(obs, actions)
    np.testing.assert_allclose(recomputed, log_prob, atol=1e-6, rtol=0)
    with torch.no_grad():
        classes = torch.as_tensor(ab_values_to_class_indices(act2[:, 1]))
        manual = (torch.distributions.Normal(torch.tensor(2.0), torch.tensor(1.0))
                  .log_prob(torch.tensor(1.0)) +
                  torch.distributions.Categorical(logits=logits).log_prob(classes))
        np.testing.assert_allclose(manual.numpy(), log_prob, atol=1e-5, rtol=0)
    det, _ = agent.select_actions(obs, deterministic=True)
    assert np.allclose(det.reshape(2, 2)[:, 0], 1.0)
    assert np.allclose(det.reshape(2, 2)[:, 1], 0.0)  # prior argmax = FOLLOW


def test_discrete_sampling_produces_all_classes_and_nonzero_ab_gradient():
    torch.manual_seed(3)
    agent = _agent('discrete', num=16, obs=4)
    obs = np.random.RandomState(1).randn(16, 4).astype(np.float32).flatten()
    counts = np.zeros(3, dtype=np.int64)
    for _ in range(400):
        acts, _ = agent.select_actions(obs, deterministic=False)
        classes = ab_values_to_class_indices(acts.reshape(16, 2)[:, 1])
        counts += np.bincount(classes, minlength=3)
    assert counts.min() > 0, f'no exploration of all three classes: {counts}'
    probs = counts / counts.sum()
    np.testing.assert_allclose(probs, np.asarray(AB_PRIOR_PROBS), atol=0.02, rtol=0)

    torch.manual_seed(11)
    np.random.seed(11)
    train_agent = _agent('discrete', num=2, obs=4, batch_size=4, epochs=1,
                         critic='centralized_scalar', learning_rate=1e-2)
    rng = np.random.RandomState(2)
    initial_w = train_agent.policy.ab_head.weight.detach().clone()
    initial_b = train_agent.policy.ab_head.bias.detach().clone()
    for step in range(4):
        flat = rng.randn(2 * 4).astype(np.float32)
        act = np.zeros((2, 2), dtype=np.float32)
        act[:, 0] = rng.uniform(-0.2, 0.2, size=2)
        act[:, 1] = [-1.0, 1.0] if step % 2 == 0 else [0.0, -1.0]
        flat_act = act.reshape(-1)
        log_prob = train_agent.get_log_prob(flat, flat_act)
        value = float(train_agent.get_value(flat))
        train_agent.store_transition(flat, flat_act, reward=float(step) - 1.5,
                                     log_probs=log_prob, done=(step == 3), value=value)
    metrics = train_agent.update()
    assert np.isfinite(metrics['total_loss'])
    assert np.isfinite(metrics['entropy'])
    assert train_agent.policy.ab_head.weight.grad is not None
    assert float(train_agent.policy.ab_head.weight.grad.abs().sum()) > 0
    assert not torch.equal(train_agent.policy.ab_head.weight.detach(), initial_w)
    assert not torch.equal(train_agent.policy.ab_head.bias.detach(), initial_b)
    state = train_agent.optimizer.state[train_agent.policy.ab_head.weight]
    assert 'exp_avg' in state
    assert float(state['exp_avg'].abs().sum()) > 0


# ---------------------------------------------------------------------------
# P3.2 BC initialization and deterministic behavior comparability
# ---------------------------------------------------------------------------
def test_hybrid_initialization_matches_continuous_shared_weights_and_value():
    torch.manual_seed(123)
    a0 = MAPPOAgent(2, 4, 2, device='cpu')
    torch.manual_seed(123)
    a1 = MAPPOAgent(2, 4, 2, ab_request_mode='discrete', device='cpu')
    s0, s1 = a0.policy.state_dict(), a1.policy.state_dict()
    for key in s0:
        assert key in s1
        torch.testing.assert_close(s0[key], s1[key], rtol=0, atol=0)
    v0, v1 = a0.value.state_dict(), a1.value.state_dict()
    assert v0.keys() == v1.keys()
    for key in v0:
        torch.testing.assert_close(v0[key], v1[key], rtol=0, atol=0)
    assert torch.all(a1.policy.ab_head.weight == 0)
    probs = torch.softmax(a1.policy.ab_head.bias, dim=-1).detach()
    np.testing.assert_allclose(probs.numpy(), np.asarray(AB_PRIOR_PROBS),
                               atol=1e-7, rtol=0)


def test_bc_a0_a1_shared_weights_prior_and_deterministic_behavior(tmp_path):
    env0 = _fleet('continuous')
    env1 = _fleet('discrete')
    try:
        torch.manual_seed(5)
        a0 = MAPPOAgent(env0.num_agents, env0.obs_dim, env0.act_dim, device='cpu')
        torch.manual_seed(5)
        a1 = MAPPOAgent(env1.num_agents, env1.obs_dim, env1.act_dim,
                        ab_request_mode='discrete', device='cpu')
        # BC's own trainer is deterministic (full batch, no dropout/sampling).
        n0 = warm_start_decompose_bc(a0, env0, episodes=1, bc_epochs=500,
                                     max_steps=8, init_speed=60.0 / 3.6)
        n1 = warm_start_decompose_bc(a1, env1, episodes=1, bc_epochs=500,
                                     max_steps=8, init_speed=60.0 / 3.6)
        assert n0 == n1 and n0 > 0
        s0, s1 = a0.policy.state_dict(), a1.policy.state_dict()
        for key in s0:
            torch.testing.assert_close(s0[key], s1[key], rtol=0, atol=0)
        # A1 adds only the discrete head and keeps the pre-registered prior.
        assert set(s1) - set(s0) == {'ab_head.weight', 'ab_head.bias'}
        assert torch.all(s1['ab_head.weight'] == 0)
        np.testing.assert_allclose(
            torch.softmax(s1['ab_head.bias'], dim=-1).numpy(),
            np.asarray(AB_PRIOR_PROBS), atol=1e-6, rtol=0)

        # Deterministic behavior after BC is comparable: A0's tiny continuous AB
        # residual stays in the controller's neutral band, matching A1 FOLLOW=0.
        obs0, _ = env0.reset(options={'speed': 60.0 / 3.6})
        obs1, _ = env1.reset(options={'speed': 60.0 / 3.6})
        np.testing.assert_array_equal(obs0, obs1)
        act0, _ = a0.select_actions(obs0.flatten(), deterministic=True)
        act1, _ = a1.select_actions(obs1.flatten(), deterministic=True)
        act0 = act0.reshape(env0.num_agents, 2)
        act1 = act1.reshape(env1.num_agents, 2)
        np.testing.assert_array_equal(act0[:, 0], act1[:, 0])
        assert np.all(np.abs(act0[:, 1]) <= 0.15)
        assert np.all(act1[:, 1] == 0.0)
        obs0n, r0, _, _, i0 = env0.step(act0)
        obs1n, r1, _, _, i1 = env1.step(act1)
        np.testing.assert_array_equal(obs0n, obs1n)
        assert r0 == r1
        np.testing.assert_array_equal(i0['executed_actions'], i1['executed_actions'])

        # Saved A1 BC checkpoint judge metadata carries the discrete marker.
        out = tmp_path / 'a1_bc'
        torch.manual_seed(5)
        a1_save = MAPPOAgent(env1.num_agents, env1.obs_dim, env1.act_dim,
                             ab_request_mode='discrete', device='cpu')
        warm_start_decompose_bc(a1_save, env1, episodes=1, bc_epochs=500,
                                max_steps=5, init_speed=60.0 / 3.6,
                                save_dir=str(out))
        ckpt = torch.load(out / 'bc_warmstart.pt', weights_only=False,
                          map_location='cpu')
        assert ckpt['metadata']['ab_request_mode'] == 'discrete'
        assert ckpt['metadata']['ab_head_preserved'] is True
        assert ckpt['model_signature']['ab_request_mode'] == 'discrete'
        judge = yaml.safe_load((out / 'bc_warmstart_judge.json').read_text(
            encoding='utf-8'))
        assert judge['pass'] is True
        assert judge['ab_head_preserved'] is True
    finally:
        env0.close()
        env1.close()


# ---------------------------------------------------------------------------
# P3.1 checkpoint compatibility and evaluation metadata resolution
# ---------------------------------------------------------------------------
def test_checkpoint_roundtrip_mode_guard_and_weights_only(tmp_path):
    torch.manual_seed(9)
    a1 = _agent('discrete', num=2, obs=4)
    path = tmp_path / 'a1.pt'
    a1.save(str(path), metadata={'ab_request_mode': 'discrete'})
    ck = torch.load(path, weights_only=False, map_location='cpu')
    assert ck['model_signature']['ab_request_mode'] == 'discrete'
    assert any(k.startswith('ab_head.') for k in ck['policy_state_dict'])
    loaded = _agent('discrete', num=2, obs=4)
    loaded.load(str(path))
    for (ka, va), (kb, vb) in zip(a1.policy.state_dict().items(),
                                  loaded.policy.state_dict().items()):
        assert ka == kb
        torch.testing.assert_close(va, vb, rtol=0, atol=0)
    for va, vb in zip(a1.value.state_dict().values(),
                      loaded.value.state_dict().values()):
        torch.testing.assert_close(va, vb, rtol=0, atol=0)
    with pytest.raises(ValueError, match='ab_request_mode'):
        _agent('continuous', num=2, obs=4).load(str(path))
    with pytest.raises(ValueError, match='ab_head|discrete AB head|ab_request_mode'):
        _agent('continuous', num=2, obs=4).load(str(path), weights_only=True)

    a0 = _agent('continuous', num=2, obs=4)
    path0 = tmp_path / 'a0.pt'
    a0.save(str(path0))
    with pytest.raises(ValueError, match='ab_request_mode|discrete AB head'):
        _agent('discrete', num=2, obs=4).load(str(path0))
    # weights_only strips optimizer state but keeps the hybrid head.
    loaded_w = _agent('discrete', num=2, obs=4)
    loaded.load(str(path), weights_only=True)
    assert loaded.optimizer.state == {}
    assert torch.equal(loaded.policy.ab_head.bias, a1.policy.ab_head.bias)

    # Legacy A0 payload without a model_signature still loads into A0.
    legacy = a0._checkpoint_payload()
    legacy.pop('model_signature')
    _agent('continuous', num=2, obs=4)._restore_checkpoint(legacy)
    with pytest.raises(ValueError, match='discrete AB head|ab_request_mode'):
        _agent('discrete', num=2, obs=4)._restore_checkpoint(legacy)


def test_evaluation_resolves_discrete_schema_and_rejects_conflict(tmp_path):
    from src.evaluation.evaluate_decompose import (
        make_env, resolve_policy_environment)
    agent = _agent('discrete', num=2, obs=12)
    path = tmp_path / 'a1.pt'
    agent.save(str(path), metadata={
        'ab_request_mode': 'discrete',
        'observation_schema': {
            'name': 'loco_ed_ab_discrete_base12', 'dimension': 12,
            'ab_request_mode': 'discrete',
        },
        'hyperparameters': {'env_cfg': {
            'consist_preset': '10kt_1plus1',
            'formation_relative_speed_obs': False,
            'ab_request_mode': 'discrete'}},
    })
    args = SimpleNamespace(
        mode='decompose_m1', checkpoint=str(path),
        formation_relative_speed_obs=None, ab_request_mode=None,
        consist_preset=None, grade='long_downhill', max_steps=2,
        num_trains=1, mask_lever='none', hetero=False)
    resolve_policy_environment(args)
    assert args.ab_request_mode == 'discrete'
    env = make_env('decompose', args)
    try:
        assert env.ab_request_mode == 'discrete'
        assert env.observation_schema['name'] == 'loco_ed_ab_discrete_base12'
        assert env.obs_dim == 12
    finally:
        env.close()
    args.ab_request_mode = 'continuous'
    with pytest.raises(ValueError, match='AB request mode'):
        resolve_policy_environment(args)
