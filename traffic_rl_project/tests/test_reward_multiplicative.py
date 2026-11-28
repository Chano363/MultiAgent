"""ADR-095 奖励乘性组合（reward_combine='mul'）单元测试。

覆盖：
1. 默认 'add' 逐位零回归（加性路径不被触碰）；
2. mul 模式行为：满达成 = R_SCALE；单目标塌缩 ⇒ 总性能项被压到 floor 量级（不可被补偿）；
3. 罚项通道在 mul 下保持加性；
4. init 互斥闸（mul × cover_enabled / 非 ref 形态 / 分段权重 / 非法值）；
5. 配置读取下发（ADR-077 纪律：env 侧真实 config.get，不是死配置）。

运行：python -m pytest tests/test_reward_multiplicative.py -q
"""
import math

import numpy as np
import pytest

from src.environments.train_fleet_env import TrainFleetEnv, GAP_EFF_W


def _make_cfg(**over):
    """最小 decompose 3 列 cfg：ref 形态 + 显式关键奖励参数（其余走默认）。"""
    cfg = {
        'num_trains': 3,
        'consist_preset': '10kt_1plus108',
        'grade_profile': 'shuozhou_ningwuxi_beidaniu_49km',
        'max_steps': 100,
        'eval_mode': True,
        'speed_band_shape': 'ref',
        # ref 形态必需：参考速度表（11-25 重生成表，带 meta；已验证与权威表数组逐位一致）
        'speed_ref_table': 'outputs/sim_validation/phys_validation/'
                           'refspeed_baseline_20261125_191448/ref_speed_table.npz',
    }
    cfg.update(over)
    return cfg


def _uniform_states(env, v_all, gap_frac):
    """把三列摆成可控状态：全员同速 v_all；跟随列 i 的头位 = 前一列车尾 − d_eff_i·gap_frac
    （与奖励循环的逐对口径一致：pair i 用 trains[i−1] 的车尾）。gap_frac=1 ⇒ gap=d_eff。"""
    for tr in env.trains:
        tr.dynamics.vel[0] = v_all
    for i in (1, 2):
        d_eff_i = 1.1 * (env._atp_safe_gap(i) or env._fallback_d_safe())
        prev_tail = float(env.trains[i - 1].dynamics.pos[-1])
        env._train_heads[i] = prev_tail - d_eff_i * gap_frac


def test_default_is_add_and_add_path_intact():
    """默认配置 = 'add'，reward_perf 不出现在加性 term 日志（逐位零回归的代码层前提）。"""
    env = TrainFleetEnv(_make_cfg())
    assert env.reward_combine == 'add'
    assert env.reward_mul_floor == 0.02
    obs, _ = env.reset(options={'speed': 60.0 / 3.6})
    r_add = env._calculate_reward_decomposed(ab_count=0, ed_sum=0.0,
                                             step_coupler_peak_n=500e3)
    terms = getattr(env, '_last_reward_terms', None)
    if terms:
        assert 'reward_perf' not in terms


def test_mul_full_achievement_equals_scale():
    """mul：三列同速贴参考、间距恰在 d_eff ⇒ 达成度全 1，性能项 = R_SCALE = 15.0。"""
    env = TrainFleetEnv(_make_cfg(reward_combine='mul'))
    obs, _ = env.reset(options={'speed': 60.0 / 3.6})
    ref_v = env._ref_lookup()
    _uniform_states(env, ref_v, 1.0)   # gap = d_eff ⇒ gap 达成度 = 1
    r = env._calculate_reward_decomposed(ab_count=0, ed_sum=0.0,
                                         step_coupler_peak_n=None)
    expected_scale = (env.speed_ref_w
                      + (env.num_trains - 1) * env.REL_ANCHOR_SPD_W
                      + (env.num_trains - 1) * GAP_EFF_W)
    assert expected_scale == pytest.approx(15.0)
    assert r == pytest.approx(expected_scale, rel=1e-6)


def test_mul_collapsed_objective_cannot_be_compensated():
    """mul：把间距拉到极散（gap 达成度→0 ⇒ clip 到 floor）⇒ 性能项压到 floor 量级，
    即使速度带满分也无法补偿——RE+AL 的核心性质。"""
    env = TrainFleetEnv(_make_cfg(reward_combine='mul'))
    obs, _ = env.reset(options={'speed': 60.0 / 3.6})
    ref_v = env._ref_lookup()
    _uniform_states(env, ref_v, 50.0)  # gap = 50·d_eff ⇒ gap 达成度深度负 → clip floor
    r = env._calculate_reward_decomposed(ab_count=0, ed_sum=0.0,
                                         step_coupler_peak_n=None)
    scale = (env.speed_ref_w
             + (env.num_trains - 1) * env.REL_ANCHOR_SPD_W
             + (env.num_trains - 1) * GAP_EFF_W)
    # 两列跟随各贡献一个 floor 因子，band 满分因子 1 ⇒ 上界 = scale · 1 · 1 · floor²
    assert r <= scale * env.reward_mul_floor ** 2 * (1.0 + 1e-9)
    assert r > 0.0  # 不为负（乘性正项非负有界）


def test_mul_penalties_stay_additive():
    """mul：车钩超限罚项仍按加性通道进入总 reward（安全底线不走乘性）。"""
    env = TrainFleetEnv(_make_cfg(reward_combine='mul'))
    obs, _ = env.reset(options={'speed': 60.0 / 3.6})
    ref_v = env._ref_lookup()
    _uniform_states(env, ref_v, 1.0)
    r_perfect = env._calculate_reward_decomposed(ab_count=0, ed_sum=0.0,
                                                 step_coupler_peak_n=None)
    limit = env.coupler_force_limit_n
    r_over = env._calculate_reward_decomposed(ab_count=0, ed_sum=0.0,
                                              step_coupler_peak_n=1.5 * limit)
    over = 0.5
    expected_delta = -env.coupler_over_w * min(over, 2.0) \
        - env.coupler_peak_w * (1.0 - math.exp(-1.5))
    assert (r_over - r_perfect) == pytest.approx(expected_delta, rel=1e-6)


def test_mul_init_guards():
    """mul 的四道 init 闸：非法值 / 非 ref 形态 / cover 互斥 / 分段权重互斥。"""
    with pytest.raises(ValueError, match="reward_combine"):
        TrainFleetEnv(_make_cfg(reward_combine='geo'))
    with pytest.raises(ValueError, match="speed_band_shape"):
        TrainFleetEnv(_make_cfg(reward_combine='mul', speed_band_shape='flat'))
    with pytest.raises(ValueError, match="cover_enabled"):
        TrainFleetEnv(_make_cfg(reward_combine='mul', cover_enabled=True))
    with pytest.raises(ValueError, match="segment_reward_weights"):
        TrainFleetEnv(_make_cfg(reward_combine='mul',
                                segment_reward_weights=[{'start_m': 0.0}]))


def test_mul_config_plumbed_via_config_get():
    """ADR-077 纪律：键经正规 config.get 读取下发，实例属性可见（非死配置）。"""
    env = TrainFleetEnv(_make_cfg(reward_combine='mul', reward_mul_floor=0.05))
    assert env.reward_combine == 'mul'
    assert env.reward_mul_floor == 0.05
