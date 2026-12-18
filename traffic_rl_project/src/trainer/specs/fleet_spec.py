"""fleet decompose（机车级 ED/AB 分工，6 智能体编队）领域符号：BC warm start。

【2026-09-10 新增】针对诊断-2026-09-10：53km 主训练 6 机车编队 MAPPO 在
horizon >=1500 步时 on-policy 随机探索踩进"暴力 AB 吸态"且 value 污染无法回退，
5 个微杠杆（相对锚定/coupler惩罚/回滚/AB门控/curriculum退火）全部失败。

对策 = 行为克隆热启动自**确定性规则基线**（MultiLocoController.get_action_cyclic_braking，
53km 全程车钩力峰值仅 793kN<1000kN，已证明安全）：
- 策略输出 [ed_mod, ab_mod]∈[-1,1]²，输出 [0,0] 时 final=baseline（不调制即复现规则基线，
  get_action_decomposed 定义）。
- 故 BC 采集规则基线 rollout 的 (obs, [0,0])，预训练策略 mean→0、log_std→~-2.3(std~0.1)，
  使 RL 从安全域小扰动出发微调编队协同，避免长时程随机探索破坏安全底线。
- 与 ADR-013 分层（安全规则层确定性执行 + RL 只学编队协同）自洽。
"""

import json
import logging
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import numpy as np

from src.algorithms.mappo_agent import MAPPOAgent

logger = logging.getLogger('FleetSpec')

# 【2026-11-08】BC 均值收敛硬阈值：|mean| 均值必须 < 0.02（≈2% 动作量程）。
# 旧阈值 0.1 太松：0.089 的均值偏差在闭环里等于"比规则基线多 ~9% ED"，3000 步即
# 8.4% 车·步超速（而零动作偏离参考速度仅 0.11 km/h）。判据不过 ⇒ 直接抛错。
BC_MEAN_ABS_TOL = 0.02
# 【2026-11-08】BC 探索方差目标 log_std = -3.0（std ≈ 0.05）。
# 旧目标 -2.3（std 0.1）实测有系统性偏置：`ed_mod` 负半轴被"ED 不能为负"截断、
# 正半轴照常加牵引 ⇒ 对称噪声在闭环里变成**净加牵引**，3000 步就把均速从 ≈65 km/h
# 顶到 74.9 km/h（18% 车·步超速、speed_band −9.82/步、整集 R −26 199，而零动作 +28 227）。
# 故起步方差减半，交由 RL 的熵项自行放大。
BC_LOG_STD_TARGET = -3.0


def _handoff_expert_labels(env, info, ed_mod_coef: float = 0.5) -> np.ndarray:
    """ADR-129：把完整规则专家的追距牵引注入映射为新接口标签。"""
    rows = info.get('ed_audit') if isinstance(info, dict) else None
    if not rows or len(rows) != env.num_trains:
        raise RuntimeError('BC 追距牵引标签需要逐步 ed_audit 记录')
    labels = np.zeros((env.num_agents, 2), dtype=np.float32)
    ai = 0
    for ti, row in enumerate(rows):
        n_loco = len(env.trains[ti].loco_indices)
        env_ed = np.asarray(row['env_final_ed'], dtype=float).reshape(-1)
        if env_ed.size != n_loco:
            raise RuntimeError(f'BC 追距牵引标签列数不符: train{ti}')
        for k in range(n_loco):
            if ti > 0 and env_ed[k] < -1e-9:
                labels[ai, 0] = float(np.clip(env_ed[k] / ed_mod_coef,
                                              -1.0, 0.0))
            ai += 1
    if ai != env.num_agents:
        raise RuntimeError('BC 追距牵引标签智能体数不符')
    return labels


def direct_ab_target_from_rule(ab: float) -> float:
    """ADR-112: map a rule AB notch encoding to a direct-arm a2 target.

    Rule levels: 0.0 RELEASE, -0.05 CYCLIC (50 kPa), -0.20 MIN (70 kPa),
    -0.40 SERVICE (140 kPa). The four-level direct arm keeps all four levels
    (ADR-112), so the mapping is exact (0 kPa discretization error); the
    mapping audit is ``outputs/logs/stage2/direct_ab_mapping_audit.json``.
    """
    if ab >= 0.0:
        return 0.5          # RELEASE (a2 >= 0)
    if ab > -0.1:
        return -0.05        # CYCLIC 50 kPa -> CYCLIC (x=0.05)
    if ab > -0.3:
        return -0.15        # MIN 70 kPa -> MIN (x=0.15)
    return -0.55            # SERVICE 140 kPa -> SERVICE (x=0.55)


def warm_start_decompose_bc(
    agent: MAPPOAgent,
    env,
    episodes: int = 3,
    bc_epochs: int = 5,
    lr: float = 5e-3,
    max_steps: int = 1500,
    init_speed: float = 80.0 / 3.6,
    save_dir: str = None,
    metadata: dict = None,
):
    """用规则基线 rollout 采集 (obs, [0,0]) 并预训练策略：mean→0 + std→~0.1。

    参数约定：env 为 decompose 模式的 TrainFleetEnv（每 agent = 一台机车，obs 12 维、
    act 2 维）。采集时以全零调制 step（复现规则基线，含列内规则循环制动 + 车钩力
    安全层 + 列间协调偏置），标签即零调制 → 学成"复现安全规则基线"。

    【2026-11-08 产物落盘】save_dir 非空时，训练完立刻把**完整 agent checkpoint**
    （policy + value + model_signature，走 BaseRLAgent.save 协议）落到
    `<save_dir>/bc_warmstart.pt`，并写判据文件 `<save_dir>/bc_warmstart_judge.json`。
    落"完整"而非"仅 policy"是硬要求：`--resume-weights-only` 走
    `MAPPOAgent._restore_checkpoint`，那里必然读 `value_state_dict`，只存 policy 会直接
    KeyError。10-21 那轮的教训是 BC/RL 全程没有 `.pt`（ADR-058），故此处把
    "文件存在 + 字节非 0 + loss 有限" 作为硬判据写进 json，供交接时验证。
    """
    import torch

    # 【ADR-074】loco_notch_incr 模式：零动作 = 级位保持（惰行），不是规则基线。
    # 教师 = **级位跟踪规则基线**：每决策步增量标签把级位 n 推向规则基线 ED 深度
    # （get_action_cyclic_braking，53km 全程 peak 793 kN 安全），AB 由级位越限
    # 派生隐式跟随。BC 拟合目标 = 标签分布（非零），均值收敛判据不适用。
    _incr_mode = getattr(env, 'decompose', None) == 'loco_notch_incr'
    _direct_mode = getattr(env, 'action_mode', None) == 'direct_ed_ab'
    _env_ab_mode = getattr(env, 'ab_request_mode', 'continuous')
    _agent_ab_mode = getattr(agent, 'ab_request_mode', 'continuous')
    if _env_ab_mode != _agent_ab_mode:
        raise ValueError(
            f"BC ab_request_mode mismatch: env={_env_ab_mode!r}, "
            f"agent={_agent_ab_mode!r}")
    _discrete_mode = _agent_ab_mode == 'discrete'
    if _discrete_mode and not getattr(agent, '_is_discrete_ab', False):
        raise ValueError(
            "ab_request_mode='discrete' requires a hybrid MAPPOAgent policy")
    if _discrete_mode and _direct_mode:
        raise ValueError(
            "ab_request_mode='discrete' is only supported for residual "
            "action_mode='modulate'")
    _handoff_mode = bool(getattr(env, 'follower_traction_handoff', False))
    if _handoff_mode and (_incr_mode or _direct_mode):
        raise ValueError(
            'follower_traction_handoff BC is only supported for residual modulate mode')
    _act_dim = int(getattr(env, 'act_dim', 2)) if getattr(env, 'decompose', None) else 1
    if _incr_mode:
        _rate = float(getattr(env.multi_loco_controllers[0],
                              'notch_incr_rate_notches', 0.0) or 0.0)
        if not (_rate > 0):
            raise ValueError('BC for loco_notch_incr requires notch_incr_rate_notches > 0')
        _max_d = _rate / 20.0
    if episodes <= 0:
        return
    env.max_steps = max(env.max_steps, max_steps)
    # 【2026-10-21 治本｜静默训练】BC 采集阶段此前全程无日志（单核前台），
    # 每次都要几分钟到十几分钟，与"卡死"无法区分。此处开跑即打印，并逐集回报进度。
    t_bc = time.time()
    logger.info(f"[BC] 规则基线演示采集开始：{episodes} 集 × ≤{max_steps} 步/集"
                f"（采集期间无进度条属正常，下面逐集打印）")
    bc_obs, bc_acts = [], []
    _saved_audit = []
    if _handoff_mode:
        # 专家轨迹在完整规则模式下采集（规则正常注入牵引），标签从其
        # env_final_ed 映射到新接口；采集后恢复运行时 handoff 状态。
        env._bc_saved_handoff = env.follower_traction_handoff
        _saved_audit = [getattr(env, 'record_ed_audit', False),
                        [getattr(c, 'audit_ed_requests', False)
                         for c in getattr(env, 'multi_loco_controllers', [])]]
        env.follower_traction_handoff = False
        env.record_ed_audit = True
        for c in getattr(env, 'multi_loco_controllers', []):
            c.audit_ed_requests = True
    try:
        for ep in range(episodes):
            obs, _ = env.reset(options={'speed': init_speed})   # (num_agents, obs_per_drone)
            # ADR-111/112 direct teacher: persistent rule controllers for this episode.
            _teachers = ([deepcopy(c) for c in env.multi_loco_controllers]
                         if _direct_mode else None)
            done = False
            step = 0
            while not done and step < max_steps:
                if _incr_mode:
                    # 教师 = 级位跟踪规则基线（deepcopy 隔离，不推控制器时钟——
                    # 与 _get_obs_decomposed 的预览同口径）
                    action = np.zeros((env.num_agents, _act_dim), dtype=np.float32)
                    _ai = 0
                    for ti, _ctrl in enumerate(env.multi_loco_controllers):
                        _tr = env.trains[ti]
                        _base_ed = deepcopy(_ctrl).get_action_cyclic_braking(
                            _tr, v_max=env.v_max, v_min=env.v_min)
                        _n = len(_tr.loco_indices)
                        _nl = (_ctrl._notch_level if _ctrl._notch_level is not None
                               else [0.0] * _n)
                        for _k in range(_n):
                            _tgt = float(np.clip(_base_ed[_k, 0], 0.0, 1.0))
                            action[_ai, 0] = float(np.clip(
                                (_tgt - _nl[_k]) / _max_d, -1.0, 1.0))
                            _ai += 1
                elif _direct_mode:
                    # ADR-111 direct-arm BC target: rule ED depth -> a1 in [0,1];
                    # rule AB notch -> nearest three-level a2. The rule is evaluated
                    # on a deepcopy so its clock is not advanced.
                    action = np.zeros((env.num_agents, 2), dtype=np.float32)
                    _ai = 0
                    for ti, _ctrl in enumerate(env.multi_loco_controllers):
                        _tr = env.trains[ti]
                        _base = _teachers[ti].get_action_cyclic_braking(
                            _tr, v_max=env.v_max, v_min=env.v_min)
                        for _k in range(len(_tr.loco_indices)):
                            action[_ai, 0] = float(np.clip(_base[_k, 0], 0.0, 1.0))
                            action[_ai, 1] = direct_ab_target_from_rule(
                                float(_base[_k, 1]))
                            _ai += 1
                else:
                    action = np.zeros((env.num_agents, 2), dtype=np.float32)  # [0,0]=复现规则基线
                obs_row = np.asarray(obs, dtype=np.float32).reshape(env.num_agents, -1)
                next_obs, r, term, trunc, info = env.step(action)
                if _handoff_mode:
                    label = _handoff_expert_labels(
                        env, info, float(env.follower_traction_handoff_coef))
                    bc_obs.append(obs_row)
                    bc_acts.append(label.reshape(-1))
                else:
                    bc_obs.append(obs_row)
                    bc_acts.append(action.reshape(-1))
                done = bool(term or trunc)
                obs = next_obs
                step += 1
            logger.info(f"[BC] 采集 {ep + 1}/{episodes} 集完成：本集 {step} 步，"
                        f"累计 {len(bc_obs)} 步，已耗时 {time.time() - t_bc:.0f}s")
    finally:
        if _handoff_mode:
            env.follower_traction_handoff = bool(
                getattr(env, '_bc_saved_handoff', True))
            env.record_ed_audit = bool(_saved_audit[0])
            for c, flag in zip(getattr(env, 'multi_loco_controllers', []),
                               _saved_audit[1]):
                c.audit_ed_requests = bool(flag)

    num_agents = int(env.num_agents)
    obs_arr = np.asarray(bc_obs, dtype=np.float32).reshape(-1, agent.obs_per_drone)
    act_arr = np.asarray(bc_acts, dtype=np.float32).reshape(-1, agent.act_per_drone)
    if _handoff_mode:
        assert act_arr.shape[1] >= 2
        assert np.all(act_arr[:, 1] == 0), '追距牵引移交的 AB 标签必须为 0/FOLLOW'
        assert np.all(np.isfinite(act_arr)) and act_arr.min() >= -1.0
        assert act_arr.max() <= 1.0
    elif not _incr_mode and not _direct_mode:
        assert not np.any(act_arr), 'BC 标签必须全零调制（否则不再是"复现规则基线"）'
    logger.info(
        f"Fleet BC warm start: 采集 {obs_arr.shape[0]} 条 (obs, "
        + ('级位增量标签' if _incr_mode
           else ('direct 规则目标' if _direct_mode
                 else ('追随牵引 handoff 规则专家目标' if _handoff_mode
                       else '[0,0]')))
        + f"），预训练 {bc_epochs} epochs"
    )
    obs_t = torch.as_tensor(obs_arr, dtype=torch.float32, device=agent.device)
    act_t = torch.as_tensor(act_arr, dtype=torch.float32, device=agent.device)

    # BC has its own learning rate and policy-only optimizer. Leave the RL
    # optimizer's learning rate and moment estimates untouched.
    opt = torch.optim.Adam(agent.policy.parameters(), lr=lr)
    for epoch in range(bc_epochs):
        if _discrete_mode:
            # A1: the AB head is intentionally excluded from the BC loss so the
            # pre-registered FOLLOW/APPLY/SUPPRESS prior is preserved. The shared
            # backbone/mean/log_std loss stays identical to A0 (two-column zero
            # target) so the same BC seed produces identical shared weights.
            mean, log_std, _ab_logits_bc = agent.policy(obs_t)
        else:
            mean, log_std = agent.policy(obs_t)                # [N*6, 2]
        # 【2026-11-08 修订】标签是**确定性**动作（全零调制），故 BC 用"确定性回归 + 方差整形"，
        # 不用高斯 NLL：NLL 对均值的梯度 ∝ 1/std²，σ 一旦收小就与 std_reg 互相拉扯，
        # 实测 30/200 epochs 后 |mean| 仍 0.046/0.052（且 σ 被拉低到 0.04，偏离目标 0.1）。
        # 改成 MSE 后梯度尺度恒定，均值能真正收敛（BC 常用做法：对动作头做 L2 回归）。
        # 【2026-11-18 修复｜ADR-074】回归目标必须是**标签本身**（act_t）：原实现
        # mean.pow(2).mean() 恒回归全零——对非 incr 模式（标签全零）恰好等价，但对
        # loco_notch_incr 的级位增量标签（非零分布）等于把策略预热成"永远不动"，
        # 且旧判据（loss 有限）静默放行。统一为对标签回归：非 incr 时 act_t 全零，
        # 数值上与旧行为逐位一致（零回归保证）。
        mean_mse = (mean - act_t).pow(2).mean()
        std_reg = (log_std - BC_LOG_STD_TARGET).pow(2).mean()   # 拉 log_std→-3.0 (std≈0.05)
        loss = mean_mse + 0.5 * std_reg
        opt.zero_grad()
        loss.backward()
        # clip_grad_norm_ skips the A1 ab_head (its grad is None), leaving its
        # zero weights and prior bias untouched.
        torch.nn.utils.clip_grad_norm_(agent.policy.parameters(), 0.5)
        opt.step()
    logger.info(f"Fleet BC warm start 完成，BC loss={loss.item():.3f}")
    ab_head_preserved = None
    ab_probs_mean = None
    with torch.no_grad():
        if _discrete_mode:
            mean_s, log_std_s, ab_logits_s = agent.policy(obs_t)
            _ab_head = agent.policy.ab_head
            _prior = torch.as_tensor(
                agent.policy.ab_prior_probs, dtype=ab_logits_s.dtype, device=ab_logits_s.device)
            _probs = torch.softmax(ab_logits_s, dim=-1)
            _weight_zero = bool(torch.all(_ab_head.weight == 0).item())
            _probs_match = bool(torch.allclose(
                _probs, _prior.expand_as(_probs), atol=1e-6, rtol=1e-6))
            ab_head_preserved = bool(_weight_zero and _probs_match)
            ab_probs_mean = [float(x) for x in _probs.mean(dim=0).cpu().tolist()]
        else:
            mean_s, log_std_s = agent.policy(obs_t)
    std_mean = float(log_std_s.mean().exp())
    # 【ADR-074】incr 模式判据量：拟合 MSE 与"平凡基线"（恒预测标签均值，MSE=标签方差）
    # 对比——拟合必须**优于**平凡基线（fit_mse < label_var），否则 BC 等于没学到增量。
    fit_mse = float(((mean_s - act_t).pow(2).mean()).item())
    label_var = float(act_arr.var())
    if _incr_mode or _handoff_mode:
        logger.info(f"[BC] 拟合结果（{'incr' if _incr_mode else 'handoff'}）："
                    f"fit_mse={fit_mse:.4f} vs 标签方差={label_var:.4f}"
                    f"（须严格小于，= 优于恒均值平凡基线），std 均值 {std_mean:.4f}")
    else:
        logger.info(f"[BC] 拟合结果：|mean| 均值 {float(mean_s.abs().mean()):.4f}"
                    f"（目标 0），std 均值 {std_mean:.4f}（目标 ≈0.10）")
    if _discrete_mode:
        logger.info(f"[BC] A1 离散 AB 头保持先验={ab_head_preserved}，"
                    f"概率均值 {ab_probs_mean}（目标 {agent.policy.ab_prior_probs}）")

    if save_dir:
        out = Path(save_dir)
        out.mkdir(parents=True, exist_ok=True)
        pt = out / 'bc_warmstart.pt'
        meta = {
            'kind': 'bc_warmstart',
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'obs_dim': int(agent.obs_per_drone),
            'act_dim': int(agent.act_per_drone),
            'num_agents': int(env.num_agents),
            'episodes': int(episodes),
            'max_steps': int(max_steps),
            'bc_epochs': int(bc_epochs),
            'bc_lr': float(lr),
            'n_samples': int(obs_arr.shape[0]),
            'bc_loss': float(loss.item()),
            'bc_fit_mse': fit_mse,
            'bc_label_var': label_var,
            'policy_abs_mean': float(mean_s.abs().mean()),
            'policy_std_mean': std_mean,
            'policy_mean_abs_threshold': float(BC_MEAN_ABS_TOL),
            'label': ('direct 规则目标（ED + AB）'
                      if _direct_mode else
                      (f'级位增量跟踪规则基线（rate={_rate} notches/20级，目标 = 规则基线 ED）'
                       if _incr_mode else
                       ('追随列追距牵引 handoff：规则专家 env_final_ed<0 步映射到 '
                        'ed_mod=-traction/0.5，其余 [0,0]'
                        if _handoff_mode else
                        ('[0,0]，其中 AB 列 = FOLLOW；共享主干/ED 零残差回归，'
                         'AB 头不做硬蒸馏并保持预注册先验'
                         if _discrete_mode else
                         '[0,0]（零调制 = 复现规则基线）')))),
        }
        if _handoff_mode:
            meta.update({'follower_traction_handoff': True,
                         'follower_traction_handoff_coef': float(
                             getattr(env, 'follower_traction_handoff_coef', 0.5))})
        if _discrete_mode:
            meta.update({
                'ab_request_mode': 'discrete',
                'ab_prior_probs': list(agent.policy.ab_prior_probs),
                'ab_head_probs': ab_probs_mean,
                'ab_head_preserved': bool(ab_head_preserved),
            })
        if metadata:
            meta.update(metadata)
        agent.save(str(pt), metadata=meta)
        judge = dict(meta)
        judge.update({
            'checkpoint_path': str(pt),
            'checkpoint_bytes': int(pt.stat().st_size),
            # 判据：文件存在且非 0、样本充足、loss 有限；incr 模式标签非零，
            # 均值收敛判据不适用——改验"拟合优于恒均值平凡基线"（fit_mse < label_var，
            # 【2026-11-18 补】fail-closed：原判据只验 loss 有限，回归全零也放行，
            # 静默把策略预热成"永远不动"）；label_var==0（标签退化全零）时退回
            # loss 有限。非 incr 模式保留原判据；A1 额外要求离散 AB 头未被
            # BC 改动（保持预注册先验）。
            'pass': bool(pt.is_file() and pt.stat().st_size > 0
                         and obs_arr.shape[0] > 0
                         and np.isfinite(loss.item())
                         and (label_var == 0.0 or fit_mse < label_var)
                         and (_incr_mode or _direct_mode or _handoff_mode
                              or float(mean_s.abs().mean()) < BC_MEAN_ABS_TOL)
                         and (not _discrete_mode or bool(ab_head_preserved))),
            'reuse': f"python run_training.py --experiment <yaml> --resume {pt} "
                     f"--resume-weights-only",
        })
        (out / 'bc_warmstart_judge.json').write_text(
            json.dumps(judge, ensure_ascii=False, indent=2), encoding='utf-8')
        logger.info(f"[BC] checkpoint 落盘 {pt}（{pt.stat().st_size} B），判据 "
                    f"{out / 'bc_warmstart_judge.json'}，pass={judge['pass']}")
        if not judge['pass']:
            raise RuntimeError(f'BC warm start 判据未通过，详见 {out / "bc_warmstart_judge.json"}')

    return obs_arr.shape[0]
