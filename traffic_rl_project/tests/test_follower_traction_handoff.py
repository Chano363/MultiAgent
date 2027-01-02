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


def test_handoff_bc_traction_balance_weights_and_validation(tmp_path, monkeypatch):
    import json

    import src.trainer.specs.fleet_spec as fleet_spec

    env = _fleet(num_trains=2, follower_traction_handoff=True,
                 record_ed_audit=False)
    agent = MAPPOAgent(num_drones=env.num_agents, obs_per_drone=env.obs_dim,
                       act_per_drone=2, device='cpu')
    env_noh = _fleet(num_trains=2)
    try:
        with pytest.raises(ValueError, match='only supported'):
            warm_start_decompose_bc(
                agent, env_noh, episodes=1, bc_epochs=1, max_steps=1,
                init_speed=60.0 / 3.6, bc_weight_mode='traction_balance')
    finally:
        env_noh.close()
    with pytest.raises(ValueError, match='unsupported'):
        warm_start_decompose_bc(
            agent, env, episodes=1, bc_epochs=1, max_steps=1,
            init_speed=60.0 / 3.6, bc_weight_mode='bogus')

    calls = {'n': 0}

    def fake_labels(env_obj, _info, _coef=0.5):
        out = np.zeros((env_obj.num_agents, 2), dtype=np.float32)
        if calls['n'] < 2:
            for ai in list(_followers(env_obj)):
                out[ai, 0] = -0.4
        calls['n'] += 1
        return out

    monkeypatch.setattr(fleet_spec, '_handoff_expert_labels', fake_labels)
    try:
        n = warm_start_decompose_bc(
            agent, env, episodes=1, bc_epochs=1000, max_steps=4,
            init_speed=60.0 / 3.6, save_dir=str(tmp_path),
            bc_weight_mode='traction_balance')
        assert n == 4 * env.num_agents
        judge = json.loads(
            (tmp_path / 'bc_warmstart_judge.json').read_text(encoding='utf-8'))
        assert judge['pass'] is True
        assert judge['bc_weight_mode'] == 'traction_balance'
        stats = judge['bc_weight_stats']
        assert stats['p_traction'] == pytest.approx(1.0 / 4.0)
        assert stats['w_ratio'] == pytest.approx(3.0)
        assert stats['w_mean'] == pytest.approx(1.0)
    finally:
        env.close()


def test_handoff_traction_ablation_only_zeros_hit_commands():
    with pytest.raises(ValueError, match='follower_traction_ablation requires'):
        _fleet(num_trains=2, follower_traction_ablation=True)

    envs = {}
    try:
        for ablate in (False, True):
            env = _fleet(num_trains=2, follower_traction_handoff=True,
                         follower_traction_ablation=ablate,
                         record_ed_audit=True)
            _prime_follower_traction(env, 0.2)
            envs[ablate] = env
        assert 'follower_traction_ablation' not in envs[False].observation_schema
        assert envs[True].observation_schema['follower_traction_ablation'] is True
        for act, expected_ablate in ((-0.2, 0.0), (-1.0, 0.0)):
            rows = {}
            for ablate, env in envs.items():
                actions = np.zeros((env.num_agents, 2), dtype=np.float32)
                actions[list(_followers(env)), 0] = act
                _obs, _r, _term, _trunc, info = env.step(actions)
                row = info['ed_audit'][1]
                rows[ablate] = tuple(np.asarray(row[k], dtype=float) for k in (
                    'baseline_ed', 'requested_ed', 'controller_final_ed',
                    'env_final_ed'))
            np.testing.assert_allclose(rows[False][3], 0.5 * act)
            np.testing.assert_allclose(rows[True][3], expected_ablate)
            for k in range(3):
                np.testing.assert_allclose(rows[True][k], rows[False][k])
    finally:
        for env in envs.values():
            env.close()

    # Non-hit negative residual (cyclic braking window) must be identical.
    rows = {}
    for ablate in (False, True):
        env = _fleet(num_trains=2, follower_traction_handoff=True,
                     follower_traction_ablation=ablate,
                     cyclic_brake_trigger_kmh=50.0, record_ed_audit=True)
        try:
            _prime_follower_traction(env, 0.2)
            actions = np.zeros((env.num_agents, 2), dtype=np.float32)
            actions[list(_followers(env)), 0] = -1.0
            _obs, _r, _term, _trunc, info = env.step(actions)
            row = info['ed_audit'][1]
            rows[ablate] = tuple(np.asarray(row[k], dtype=float) for k in (
                'baseline_ed', 'requested_ed', 'controller_final_ed',
                'env_final_ed')) + (env.multi_loco_controllers[1]._cyclic_braking,)
        finally:
            env.close()
    assert rows[False][4] is True and rows[True][4] is True
    for k in range(4):
        np.testing.assert_allclose(rows[True][k], rows[False][k])
    assert np.all(rows[True][3] > 0.0)


def _three_train_condition_env(**overrides):
    return _fleet(num_trains=3, follower_traction_handoff=True, **overrides)


def _prime_condition_state(env, leader_pos_m=30500.0, tail_minus_mid_mps=0.5):
    _prime_follower_traction(env, 0.2)
    # Shift the whole formation rigidly (keeps starting relative gaps/grade
    # context for controller baseline) so train0 head starts at leader_pos_m.
    for i, tr in enumerate(env.trains):
        tr.dynamics.pos[:] = tr.dynamics.pos[:] + float(leader_pos_m)
        env._train_heads[i] = float(tr.dynamics.pos[0])
    env.trains[2].dynamics.vel[0] = (
        float(env.trains[1].dynamics.vel[0]) + float(tail_minus_mid_mps))


def test_condition_ablation_config_validation_and_schema():
    with pytest.raises(ValueError, match='condition_ablation requires'):
        _fleet(num_trains=3, follower_traction_condition_ablation=True)
    with pytest.raises(ValueError, match='cannot be combined'):
        _three_train_condition_env(follower_traction_ablation=True,
                                   follower_traction_condition_ablation=True)
    with pytest.raises(ValueError, match='num_trains >= 3'):
        _fleet(num_trains=2, follower_traction_handoff=True,
               follower_traction_condition_ablation=True)
    env = _three_train_condition_env(follower_traction_condition_ablation=True)
    try:
        assert env.follower_traction_condition_ablation is True
        assert env.observation_schema['follower_traction_condition_ablation'] is True
        assert 'tail-only-hit-mapped-ed-zero' in (
            env.observation_schema['follower_traction_condition_ablation_scope'])
        assert env.observation_schema['follower_traction_handoff'] is True
    finally:
        env.close()
    env = _three_train_condition_env()
    try:
        assert env.follower_traction_condition_ablation is False
        assert 'follower_traction_condition_ablation' not in env.observation_schema
    finally:
        env.close()


def test_condition_ablation_only_masks_tail_hit_and_preserves_rest():
    envs = {}
    rows = {}
    try:
        for flag in (False, True):
            env = _three_train_condition_env(
                follower_traction_condition_ablation=flag, record_ed_audit=True)
            _prime_condition_state(env)
            for tr in env.trains[1:]:
                tr.dynamics.trace_forces = True
            snap = env._tail_traction_condition_snapshot_pre()
            assert snap['active'] is True
            assert snap['leader_pos_m'] == pytest.approx(30500.0)
            assert snap['tail_gap_error_m'] > 0.0
            assert snap['tail_rel_speed_mps'] > 0.0
            envs[flag] = env
        assert 'follower_traction_condition_ablation' not in (
            envs[False].observation_schema)
        # Same input actions across both envs; compare all pre-mapping fields.
        n_loco = len(envs[False].trains[0].loco_indices)
        mid_slice = slice(n_loco, 2 * n_loco)
        tail_slice = slice(2 * n_loco, 3 * n_loco)
        for flag, env in envs.items():
            actions = np.zeros((env.num_agents, 2), dtype=np.float32)
            actions[mid_slice, 0] = -0.4   # middle keeps mapped negative ED
            actions[tail_slice, 0] = -0.8  # tail conditional mask
            _obs, _r, _term, _trunc, info = env.step(actions)
            rows[flag] = {
                k: tuple(np.asarray(row[k], dtype=float).copy()
                         for row in info['ed_audit'])
                for k in ('baseline_ed', 'requested_ed', 'controller_final_ed',
                          'env_final_ed', 'env_final_ab')
            }
        for k in ('baseline_ed', 'requested_ed', 'controller_final_ed',
                  'env_final_ab'):
            np.testing.assert_allclose(rows[True][k], rows[False][k])
        # Middle follower unchanged: mapped negative ED retained per loco.
        np.testing.assert_allclose(rows[True]['env_final_ed'][1], -0.2)
        np.testing.assert_allclose(rows[False]['env_final_ed'][1], -0.2)
        # Tail: unchanged switch retains 0.5 * -0.8 = -0.4; condition masks to 0.
        np.testing.assert_allclose(rows[False]['env_final_ed'][2], -0.4)
        np.testing.assert_allclose(rows[True]['env_final_ed'][2], 0.0)
        # Physical traction: middle still pulls; masked tail emits <= 1 N.
        assert envs[False].trains[1].dynamics._force_breakdown['tractive_n'].max() > 1.0
        assert envs[True].trains[1].dynamics._force_breakdown['tractive_n'].max() > 1.0
        assert envs[False].trains[2].dynamics._force_breakdown['tractive_n'].max() > 1.0
        assert envs[True].trains[2].dynamics._force_breakdown['tractive_n'].max() <= 1.0
        assert envs[True]._tail_traction_condition_pre is True
    finally:
        for env in envs.values():
            env.close()


def test_condition_ablation_boundaries_velocity_gap_and_pre_state(monkeypatch):
    env = _three_train_condition_env(
        follower_traction_condition_ablation=True, record_ed_audit=True)
    n_loco = len(env.trains[0].loco_indices)
    tail_slice = slice(2 * n_loco, 3 * n_loco)
    try:
        cases = [
            ('in_window_low', 30000.0, 0.5, True),
            ('in_window_high', 34999.999, 0.5, True),
            ('at_upper_bound_excluded', 35000.0, 0.5, False),
            ('below_lower_bound', 29999.999, 0.5, False),
            ('speed_equal', 30500.0, 0.0, False),
            ('speed_slower', 30500.0, -0.5, False),
        ]
        for name, leader_pos, rel_mps, expected in cases:
            _prime_condition_state(env, leader_pos, rel_mps)
            snap = env._tail_traction_condition_snapshot_pre()
            assert snap['active'] is expected, name
            actions = np.zeros((env.num_agents, 2), dtype=np.float32)
            actions[tail_slice, 0] = -0.6
            _obs, _r, _term, _trunc, info = env.step(actions)
            envf_tail = float(np.asarray(info['ed_audit'][2]['env_final_ed'])[0])
            if expected:
                assert envf_tail == pytest.approx(0.0), name
            else:
                assert envf_tail == pytest.approx(-0.3), name

        # Gap error boundary: target exactly at actual gap -> not "超目标".
        _prime_condition_state(env, 30500.0, 0.5)
        tail_gap = (float(env.trains[1].dynamics.pos[-1])
                    - float(env._train_heads[2]))
        monkeypatch.setattr(env, '_formation_ref_gap', lambda ti=None: tail_gap)
        snap = env._tail_traction_condition_snapshot_pre()
        assert snap['tail_gap_error_m'] == pytest.approx(0.0)
        assert snap['active'] is False
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        actions[tail_slice, 0] = -0.6
        _obs, _r, _term, _trunc, info = env.step(actions)
        assert float(np.asarray(info['ed_audit'][2]['env_final_ed'])[0]) == pytest.approx(-0.3)
        monkeypatch.undo()

        # Pre-decision snapshot: leader crosses 35 km only after the step, but
        # the step starts at 34999.9 m -> condition is true for this step.
        _prime_condition_state(env, 34999.9, 0.5)
        actions = np.zeros((env.num_agents, 2), dtype=np.float32)
        actions[tail_slice, 0] = -0.6
        _obs, _r, _term, _trunc, info = env.step(actions)
        assert env._tail_traction_condition_pre is True
        assert float(env._train_heads[0]) >= 35000.0
        assert float(np.asarray(info['ed_audit'][2]['env_final_ed'])[0]) == pytest.approx(0.0)
    finally:
        env.close()


def _capture_chase_calls(env):
    caps = {ti: {} for ti in range(env.num_trains)}
    for ti, ctrl in enumerate(env.multi_loco_controllers):
        orig_coord = ctrl.coordination_adj
        orig_decomp = ctrl.get_action_decomposed

        def wrap_coord(*args, _ti=ti, _orig=orig_coord, **kwargs):
            out = _orig(*args, **kwargs)
            caps[_ti]['coord'] = out
            caps[_ti]['gap_err'] = kwargs.get('gap_err', args[0] if args else None)
            caps[_ti]['rel_speed'] = kwargs.get('rel_speed', args[1] if len(args) > 1 else None)
            return out

        def wrap_decomp(train_env, rl_actions, _ti=ti, _orig=orig_decomp, **kwargs):
            lead_speed = (float(env.trains[_ti - 1].dynamics.vel[0])
                          if _ti > 0 else None)
            caps[_ti]['decomp'] = dict(kwargs)
            caps[_ti]['lead_speed'] = lead_speed
            return _orig(train_env, rl_actions, **kwargs)

        ctrl.coordination_adj = wrap_coord
        ctrl.get_action_decomposed = wrap_decomp
    return caps


def test_follower_chase_lift_ablation_schema_default():
    env = _fleet(num_trains=3)
    try:
        assert env.follower_chase_lift_ablation is False
        assert 'follower_chase_lift_ablation' not in env.observation_schema
    finally:
        env.close()
    env = _fleet(num_trains=3, follower_chase_lift_ablation=True)
    try:
        assert env.follower_chase_lift_ablation is True
        assert env.observation_schema['follower_chase_lift_ablation'] is True
        assert 'skip-follower-chase-vmin-lift' in (
            env.observation_schema['follower_chase_lift_ablation_scope'])
    finally:
        env.close()


def test_follower_chase_lift_ablation_hit_skips_only_lift():
    envs = {}
    caps = {}
    try:
        for flag in (False, True):
            env = _fleet(num_trains=3, follower_chase_lift_ablation=flag)
            env.reset(options={'speed': 60.0 / 3.6})
            caps[flag] = _capture_chase_calls(env)
            envs[flag] = env
        for flag, env in envs.items():
            env.step(np.zeros((env.num_agents, 2), dtype=np.float32))
        # Leader is untouched; followers hit the chase deadband at reset.
        for ti in (1, 2):
            gap_err = caps[False][ti]['gap_err']
            assert gap_err > envs[False].lean_chase_deadband_m
            coord = caps[False][ti]['coord']
            assert caps[True][ti]['coord'][1] == pytest.approx(coord[1])
            for key in ('v_max', 'v_min', 'v_max_adj'):
                assert caps[True][ti]['decomp'][key] == pytest.approx(
                    caps[False][ti]['decomp'][key])
            # Skip arm passes the original coordination lower bound exactly.
            assert caps[True][ti]['decomp']['v_min_adj'] == pytest.approx(coord[1])
            chase_v = float(np.clip(
                caps[True][ti]['lead_speed'] + envs[True].lean_chase_delta_mps,
                envs[True].v_min, envs[True].v_max))
            expected_orig = max(coord[1], chase_v - envs[True].v_min)
            assert caps[False][ti]['decomp']['v_min_adj'] == pytest.approx(expected_orig)
            assert caps[False][ti]['decomp']['v_min_adj'] > coord[1]
        for key in ('v_max', 'v_min', 'v_max_adj', 'v_min_adj'):
            assert caps[True][0]['decomp'][key] == pytest.approx(
                caps[False][0]['decomp'][key])
    finally:
        for env in envs.values():
            env.close()


def test_follower_chase_lift_ablation_nonhit_is_identical(monkeypatch):
    envs = {}
    caps = {}
    try:
        for flag in (False, True):
            env = _fleet(num_trains=3, follower_chase_lift_ablation=flag)
            env.reset(options={'speed': 60.0 / 3.6})
            monkeypatch.setattr(env, '_formation_ref_gap', lambda ti=None: 1.0e9)
            caps[flag] = _capture_chase_calls(env)
            envs[flag] = env
        for flag, env in envs.items():
            env.step(np.zeros((env.num_agents, 2), dtype=np.float32))
        for ti in range(3):
            for key in ('v_max', 'v_min', 'v_max_adj', 'v_min_adj'):
                assert caps[True][ti]['decomp'][key] == pytest.approx(
                    caps[False][ti]['decomp'][key])
            if ti > 0:
                assert caps[True][ti]['gap_err'] <= envs[True].lean_chase_deadband_m
                assert caps[True][ti]['decomp']['v_min_adj'] == pytest.approx(
                    caps[True][ti]['coord'][1])
    finally:
        for env in envs.values():
            env.close()
