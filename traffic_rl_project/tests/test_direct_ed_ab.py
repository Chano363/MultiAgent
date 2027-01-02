"""ADR-103 pure-MARL direct ED/AB action path tests."""
from types import SimpleNamespace

import numpy as np
import pytest

from src.controllers.multi_loco_controller import MultiLocoController
from src.environments.train_fleet_env import TrainFleetEnv
from src.trainer.config_schema import parse_experiment_yaml


V_MAX = 75.0 / 3.6
V_MIN = 40.0 / 3.6


def _env(vel=60.0 / 3.6):
    return SimpleNamespace(dynamics=SimpleNamespace(vel=np.array([vel])))


def _fleet():
    return TrainFleetEnv({
        "num_trains": 1,
        "consist_preset": "10kt_1plus1",
        "grade_profile": "long_downhill",
        "target_speed": 20.0,
        "max_steps": 5,
        "decompose": "loco_ed_ab",
        "action_mode": "direct_ed_ab",
    })


def test_direct_mapping_and_binary_ab():
    ctrl = MultiLocoController(num_vehicles=3, loco_indices=[0, 1, 2])
    out = ctrl.get_action_direct_ed_ab(
        _env(), np.array([[-1.0, -1.0], [0.0, 0.0], [1.0, -1.0]]),
        v_max=V_MAX, v_min=V_MIN,
    )
    assert out[:, 0] == pytest.approx([-1.0, 0.0, 1.0])
    assert out[0, 1] == ctrl.AB_NOTCH_LEVELS[2]
    assert out[1, 1] == 0.0
    assert out[2, 1] == ctrl.AB_NOTCH_LEVELS[2]


def test_refill_interlock_blocks_new_ab_until_elapsed():
    ctrl = MultiLocoController(num_vehicles=1, loco_indices=[0], ab_min_refill_s=1.0)
    ctrl.dt = 0.1
    env = _env()
    on = np.array([[0.0, -1.0]])
    off = np.array([[0.0, 1.0]])

    assert ctrl.get_action_direct_ed_ab(env, on, v_max=V_MAX, v_min=V_MIN)[0, 1] < 0
    assert ctrl.get_action_direct_ed_ab(env, off, v_max=V_MAX, v_min=V_MIN)[0, 1] == 0.0
    # Only 0.1 s since release: a new source must be rejected.
    assert ctrl.get_action_direct_ed_ab(env, on, v_max=V_MAX, v_min=V_MIN)[0, 1] == 0.0
    for _ in range(9):
        ctrl.get_action_direct_ed_ab(env, off, v_max=V_MAX, v_min=V_MIN)
    # 1.0 s since release: the new source is allowed.
    assert ctrl.get_action_direct_ed_ab(env, on, v_max=V_MAX, v_min=V_MIN)[0, 1] < 0


def test_low_speed_release_and_overspeed_service():
    ctrl = MultiLocoController(num_vehicles=1, loco_indices=[0])
    ctrl.ab_low_speed_release = True
    low = ctrl.get_action_direct_ed_ab(
        _env(vel=35.0 / 3.6), np.array([[0.0, -1.0]]), v_max=V_MAX, v_min=V_MIN,
    )
    assert low[0, 1] == 0.0
    high = ctrl.get_action_direct_ed_ab(
        _env(vel=76.0 / 3.6), np.array([[0.0, 1.0]]), v_max=V_MAX, v_min=V_MIN,
    )
    assert high[0, 1] == ctrl.AB_NOTCH_LEVELS[2]


def test_env_direct_mode_zeroes_rule_preview_and_never_calls_rule(monkeypatch):
    env = _fleet()
    try:
        obs, _ = env.reset(options={"speed": 60.0 / 3.6})
        assert env.action_mode == "direct_ed_ab"
        assert np.all(obs[:, 3] == 0.0)
        assert np.all(obs[:, 4] == 0.0)

        def _forbidden(*_args, **_kwargs):
            raise AssertionError("direct mode must not call the rule baseline")

        for ctrl in env.multi_loco_controllers:
            monkeypatch.setattr(ctrl, "get_action_cyclic_braking", _forbidden)
        obs2, reward, _term, _trunc, _info = env.step(
            np.zeros((env.num_agents, env.act_dim), dtype=np.float32)
        )
        assert np.all(np.isfinite(obs2))
        assert np.isfinite(reward)
        assert np.all(obs2[:, 3] == 0.0)
        assert np.all(obs2[:, 4] == 0.0)
    finally:
        env.close()


def test_default_action_mode_is_modulate():
    env = TrainFleetEnv({
        "num_trains": 1,
        "consist_preset": "10kt_1plus1",
        "grade_profile": "long_downhill",
        "max_steps": 2,
        "decompose": "loco_ed_ab",
    })
    try:
        assert env.action_mode == "modulate"
    finally:
        env.close()


def test_direct_experiment_config_is_wired():
    cfg = parse_experiment_yaml(
        "configs/experiments/formation_ed_ab_3train_1plus108_w20_direct.yaml"
    )
    assert cfg.env_cfg["action_mode"] == "direct_ed_ab"
    assert cfg.bc_episodes == 0


def test_direct_three_level_ab_mapping():
    ctrl = MultiLocoController(num_vehicles=1, loco_indices=[0])
    ctrl.direct_ab_levels = 3
    assert ctrl._direct_ab_from_action(0.5) == pytest.approx(0.0)
    assert ctrl._direct_ab_from_action(-0.1) == pytest.approx(ctrl.AB_NOTCH_LEVELS[2])
    assert ctrl._direct_ab_from_action(-0.5) == pytest.approx(ctrl.AB_NOTCH_LEVELS[3])
    # EMERGENCY is downgraded to SERVICE.
    assert ctrl._direct_ab_from_action(-1.0) == pytest.approx(ctrl.AB_NOTCH_LEVELS[3])


def test_direct_three_level_near_limit_service():
    ctrl = MultiLocoController(num_vehicles=1, loco_indices=[0])
    ctrl.direct_ab_levels = 3
    out = ctrl.get_action_direct_ed_ab(
        _env(vel=76.0 / 3.6), np.array([[0.0, 1.0]]), v_max=V_MAX, v_min=V_MIN,
    )
    assert out[0, 1] == pytest.approx(ctrl.AB_NOTCH_LEVELS[3])


def test_direct_four_level_ab_mapping():
    ctrl = MultiLocoController(num_vehicles=1, loco_indices=[0])
    ctrl.direct_ab_levels = 4
    assert ctrl._direct_ab_from_action(0.5) == pytest.approx(ctrl.AB_NOTCH_LEVELS[0])
    assert ctrl._direct_ab_from_action(-0.05) == pytest.approx(ctrl.AB_NOTCH_LEVELS[1])
    assert ctrl._direct_ab_from_action(-0.15) == pytest.approx(ctrl.AB_NOTCH_LEVELS[2])
    assert ctrl._direct_ab_from_action(-0.55) == pytest.approx(ctrl.AB_NOTCH_LEVELS[3])
    assert ctrl._direct_ab_from_action(-1.0) == pytest.approx(ctrl.AB_NOTCH_LEVELS[3])


def test_direct_bc_target_mapping():
    from src.trainer.specs.fleet_spec import direct_ab_target_from_rule

    assert direct_ab_target_from_rule(0.0) == pytest.approx(0.5)
    assert direct_ab_target_from_rule(-0.05) == pytest.approx(-0.05)  # CYCLIC
    assert direct_ab_target_from_rule(-0.20) == pytest.approx(-0.15)
    assert direct_ab_target_from_rule(-0.40) == pytest.approx(-0.55)


@pytest.mark.parametrize("cfg_name,bc_episodes,warm_start", [
    ("formation_ed_ab_3train_1plus108_stage2_direct_bc.yaml", 1, True),
    ("formation_ed_ab_3train_1plus108_stage2_direct_scratch.yaml", 0, False),
])
def test_stage2_direct_configs(cfg_name, bc_episodes, warm_start):
    cfg = parse_experiment_yaml("configs/experiments/" + cfg_name)
    assert cfg.env_cfg["action_mode"] == "direct_ed_ab"
    assert cfg.env_cfg["direct_ab_levels"] == 4
    assert cfg.bc_episodes == bc_episodes
    assert cfg.warm_start is warm_start


@pytest.mark.parametrize("cfg_name,bc_episodes,warm_start", [
    ("formation_ed_ab_3train_1plus108_stage2_residual_bc.yaml", 1, True),
    ("formation_ed_ab_3train_1plus108_stage2_residual_scratch.yaml", 0, False),
])
def test_stage2_residual_configs(cfg_name, bc_episodes, warm_start):
    cfg = parse_experiment_yaml("configs/experiments/" + cfg_name)
    assert cfg.env_cfg.get("action_mode", "modulate") == "modulate"
    assert cfg.bc_episodes == bc_episodes
    assert cfg.warm_start is warm_start
