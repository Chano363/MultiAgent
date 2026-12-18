"""ADR-129 mechanism tests: follower chase traction handed to the policy.

The first single-factor transfer removes the rule/env traction injection for
follower columns and lets a negative ``ed_mod`` residual command traction in
the same eligible window (no cyclic braking, controller ED final <= 1e-9).
"""
import numpy as np
import pytest

from src.algorithms.mappo_agent import MAPPOAgent
from src.environments.train_fleet_env import TrainFleetEnv
from src.trainer.specs.fleet_spec import (
    _handoff_expert_labels,
    warm_start_decompose_bc,
)


def _fleet(num_trains=2, **overrides):
    cfg = {
        'num_trains': num_trains,
        'consist_preset': '10kt_1plus1',
        'grade_profile': 'long_downhill',
        'target_speed': 20.0,
        'max_steps': 5,
        'decompose': 'loco_ed_ab',
        'record_ed_audit': True,
    }
    cfg.update(overrides)
    return TrainFleetEnv(cfg)


def _followers(env):
    n0 = len(env.trains[0].loco_indices)
    return range(n0, env.num_agents)


def _prime_follower_traction(env, traction=0.2):
    for ctrl in env.multi_loco_controllers[1:]:
        ctrl.coordination_adj = lambda *a, **k: (0.0, 0.0, traction)
    env.reset(options={'speed': 60.0 / 3.6})
    for ctrl in env.multi_loco_controllers[1:]:
        assert ctrl._cyclic_braking is False


def test_default_rule_injection_still_applies_when_handoff_off():
    env = _fleet(num_trains=2)
    try:
        _prime_follower_traction(env, 0.2)
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        env.step(actions)
        for ai in _followers(env):
            assert env._executed_actions[ai, 0] == pytest.approx(-0.2)
        assert env._executed_actions[0, 0] >= 0.0
    finally:
        env.close()


def test_handoff_rule_no_longer_injects_and_policy_controls_traction():
    env = _fleet(num_trains=2, follower_traction_handoff=True)
    try:
        assert env.follower_traction_handoff is True
        assert env.observation_schema['follower_traction_handoff'] is True
        assert env.observation_schema['follower_traction_handoff_coef'] == 0.5
        _prime_follower_traction(env, 0.2)
        env.trains[1].dynamics.trace_forces = True
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        # Zero action: rule suggestion exists (coord_traction > 0 in audit)
        # but no traction is injected any more.
        _obs, _r, _term, _trunc, info = env.step(actions)
        for ai in _followers(env):
            assert env._executed_actions[ai, 0] == pytest.approx(0.0)
        assert np.allclose(info['ed_audit'][1]['coord_traction'], 0.2)
        assert env.trains[1].dynamics._force_breakdown['tractive_n'].max() <= 1.0

        # Policy commands traction, adjusts magnitude, and revokes it.
        for mod, expected in ((-1.0, -0.5), (-0.4, -0.2), (0.0, 0.0)):
            actions = np.zeros((env.num_agents, 2), dtype=np.float32)
            actions[list(_followers(env)), 0] = mod
            env.step(actions)
            for ai in _followers(env):
                assert env._executed_actions[ai, 0] == pytest.approx(expected)
            if mod < 0:
                assert env.trains[1].dynamics._force_breakdown['tractive_n'].max() > 1.0
            else:
                assert env.trains[1].dynamics._force_breakdown['tractive_n'].max() <= 1.0
        # Leader never gains traction authority from follower handoff.
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        actions[0, 0] = -1.0
        env.step(actions)
        assert env._executed_actions[0, 0] >= 0.0
    finally:
        env.close()


def test_handoff_keeps_cyclic_braking_guard():
    env = _fleet(num_trains=2, follower_traction_handoff=True,
                 cyclic_brake_trigger_kmh=50.0)
    try:
        _prime_follower_traction(env, 0.2)
        for ctrl in env.multi_loco_controllers[1:]:
            ctrl._cyclic_braking = False
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        actions[list(_followers(env)), 0] = -1.0
        env.step(actions)
        for ti in (1,):
            ctrl = env.multi_loco_controllers[ti]
            assert ctrl._cyclic_braking is True
        for ai in _followers(env):
            assert env._executed_actions[ai, 0] >= 0.0
    finally:
        env.close()


def test_handoff_safety_layer_retains_final_traction_authority():
    env = _fleet(num_trains=2, follower_traction_handoff=True)
    try:
        _prime_follower_traction(env, 0.2)
        env.trains[1].dynamics.trace_forces = True
        # Safety layer cancels torque requests: signed traction (positive
        # throttle) must be zeroed while braking requests are preserved.
        tr = env.trains[1]
        tr.safety.protect = lambda throttle, state: np.minimum(
            np.asarray(throttle, dtype=float), 0.0)
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        actions[list(_followers(env)), 0] = -1.0
        _obs, _r, _term, _trunc, info = env.step(actions)
        assert env._executed_actions[list(_followers(env))[0], 0] == pytest.approx(-0.5)
        # Safety projection cancelled the traction before physics.
        assert tr.dynamics._force_breakdown['tractive_n'].max() <= 1.0
    finally:
        env.close()


def test_handoff_config_validation():
    with pytest.raises(ValueError, match='follower_traction_handoff'):
        _fleet(follower_traction_handoff=True, action_mode='direct_ed_ab')
    with pytest.raises(ValueError, match='rule_param_probe'):
        _fleet(follower_traction_handoff=True, rule_param_probe=True)
    with pytest.raises(ValueError, match='mask_lever'):
        _fleet(follower_traction_handoff=True, mask_lever='ed')
    env = _fleet(num_trains=2)
    try:
        assert env.follower_traction_handoff is False
        assert 'follower_traction_handoff' not in env.observation_schema
    finally:
        env.close()


def test_handoff_expert_labels_and_bc_warmstart(tmp_path):
    env = _fleet(num_trains=2, follower_traction_handoff=True,
                 record_ed_audit=False)
    try:
        _prime_follower_traction(env, 0.2)
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        # In runtime handoff the rule does not inject, so use expert mode to
        # obtain the rule expert's env_final_ed and verify label mapping.
        env.follower_traction_handoff = False
        env.record_ed_audit = True
        for c in env.multi_loco_controllers:
            c.audit_ed_requests = True
        _obs, _r, _term, _trunc, info = env.step(actions)
        labels = _handoff_expert_labels(env, info, 0.5)
        for ai in _followers(env):
            assert labels[ai, 0] == pytest.approx(-0.4)
            assert labels[ai, 1] == pytest.approx(0.0)
        assert labels[0, 0] == pytest.approx(0.0)
        env.follower_traction_handoff = True
        env.record_ed_audit = False
        for c in env.multi_loco_controllers:
            c.audit_ed_requests = False
    finally:
        env.close()

    env = _fleet(num_trains=2, follower_traction_handoff=True,
                 record_ed_audit=False)
    try:
        _prime_follower_traction(env, 0.2)
        agent = MAPPOAgent(num_drones=env.num_agents,
                           obs_per_drone=env.obs_dim,
                           act_per_drone=2, device='cpu')
        n = warm_start_decompose_bc(
            agent, env, episodes=1, bc_epochs=500, max_steps=4,
            init_speed=60.0 / 3.6, save_dir=str(tmp_path))
        assert n == 4 * env.num_agents
        assert env.follower_traction_handoff is True
        assert env.record_ed_audit is False
        judge = (tmp_path / 'bc_warmstart_judge.json').read_text(encoding='utf-8')
        assert '"follower_traction_handoff": true' in judge
        assert '追距牵引 handoff' in judge
        assert '"pass": true' in judge
    finally:
        env.close()
