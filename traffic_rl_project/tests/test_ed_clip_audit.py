"""阶段 0.5 残差 ED 裁剪审计：默认零回归 + 反事实下界 + 逐步记录。"""

import numpy as np
import pytest

from src.environments.train_fleet_env import TrainFleetEnv


def _fleet(**overrides):
    cfg = {
        'num_trains': 1,
        'consist_preset': '10kt_1plus1',
        'grade_profile': 'long_downhill',
        'target_speed': 20.0,
        'max_steps': 5,
        'decompose': 'loco_ed_ab',
    }
    cfg.update(overrides)
    return TrainFleetEnv(cfg)


def test_default_clip_zeroes_negative_residual_request():
    env = _fleet(record_ed_audit=True)
    try:
        env.reset(options={'speed': 60.0 / 3.6})
        ctrl = env.multi_loco_controllers[0]
        # 带内非制动段：规则基线 ED = 0；满幅负调制 = 请求 -0.5（牵引）。
        actions = np.full((env.num_agents, 2), -1.0)
        actions[:, 1] = 0.0
        _obs, _r, _term, _trunc, info = env.step(actions)
        assert np.allclose(ctrl.last_requested_edab[:, 0], -0.5)
        assert np.allclose(ctrl.last_final_edab[:, 0], 0.0)
        assert np.all(ctrl.last_ed_clip_mask)
        assert 'ed_audit' in info
        assert len(info['ed_audit']) == env.num_trains
    finally:
        env.close()


def test_counterfactual_lower_clip_keeps_negative_ed():
    env = _fleet(record_ed_audit=True, ed_lower_clip=-1.0)
    try:
        env.reset(options={'speed': 60.0 / 3.6})
        ctrl = env.multi_loco_controllers[0]
        actions = np.full((env.num_agents, 2), -1.0)
        actions[:, 1] = 0.0
        env.step(actions)
        assert np.allclose(ctrl.last_requested_edab[:, 0], -0.5)
        assert np.allclose(ctrl.last_final_edab[:, 0], -0.5)
        assert not np.any(ctrl.last_ed_clip_mask)
    finally:
        env.close()


def test_audit_off_by_default_has_no_info_key():
    env = _fleet()
    try:
        env.reset(options={'speed': 60.0 / 3.6})
        _obs, _r, _term, _trunc, info = env.step(np.zeros((env.num_agents, 2)))
        assert 'ed_audit' not in info
        assert env.multi_loco_controllers[0].last_requested_edab is None
    finally:
        env.close()


def test_ed_lower_clip_range_is_validated():
    with pytest.raises(ValueError):
        _fleet(ed_lower_clip=0.5)


def test_coordination_overwrite_negative_flag():
    """默认 True 覆盖负 ED；False 只补零，保留 RL 的负 ED。"""
    for flag, expected in ((True, -0.1), (False, -0.5)):
        env = _fleet(num_trains=3, ed_lower_clip=-1.0,
                     coordination_overwrite_negative=flag)
        try:
            env.reset(options={'speed': 60.0 / 3.6})
            for ctrl in env.multi_loco_controllers[1:]:
                ctrl.coordination_adj = lambda *a, **k: (0.0, 0.0, 0.1)
                ctrl._cyclic_braking = False
            actions = np.full((env.num_agents, 2), -1.0)
            actions[:, 1] = 0.0
            env.step(actions)
            # 1+1 编组：每列 2 台机车；index 2 = 第一跟随列的首台机车。
            assert env._executed_actions[2, 0] == pytest.approx(expected)
        finally:
            env.close()
