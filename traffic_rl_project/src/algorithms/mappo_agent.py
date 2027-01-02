"""
Multi-Agent Proximal Policy Optimization (MAPPO)
Shared policy + centralized critic for multi-agent control (trains/drones).

复用阶段一验证过的 MAPPO 架构，阶段二迁移到重载列车群组控制：
每节车厢 = 智能体（共享策略），集中式 Critic 观测全列状态。
"""

import torch
import torch.nn as nn
import torch.optim as optim
import numpy as np
from typing import List, Dict, Tuple, Optional
import logging

from .base_agent import (
    BaseRLAgent, validate_adam_state_dict, validate_cuda_rng_state,
    validate_np_rng_state, validate_py_rng_state, validate_state_dict_finite,
    validate_torch_rng_state,
)


# P3 / ADR-116: discrete AB request classes. Class order is fixed by the
# pre-registered prior: FOLLOW, APPLY, SUPPRESS.
AB_REQUEST_MODES = ('continuous', 'discrete')
AB_REQUEST_CLASSES = ('follow', 'apply', 'suppress')
# Mapped to the existing controller's modulation interface (thresholds and
# gates stay untouched): follow=0.0, apply=-1.0, suppress=+1.0.
AB_REQUEST_VALUES = (0.0, -1.0, 1.0)
# D0 (C reward, 12D, seed2) first update training action counts from ADR-119:
# FOLLOW 32874 / APPLY 49 / SUPPRESS 41 in 32,964 agent decisions.
AB_PRIOR_COUNTS = (32874, 49, 41)
AB_PRIOR_PROBS = tuple(float(c) / float(sum(AB_PRIOR_COUNTS)) for c in AB_PRIOR_COUNTS)
AB_PRIORS = {'matched': AB_PRIOR_PROBS, 'explore': (0.80, 0.10, 0.10)}
_AB_REQUEST_VALUES_NP = np.asarray(AB_REQUEST_VALUES, dtype=np.float64)


def ab_values_to_class_indices(values, tol: float = 1e-6) -> np.ndarray:
    """Map canonical AB request values (0/-1/+1) to class indices (0/1/2)."""
    arr = np.asarray(values, dtype=np.float64)
    if arr.size and not np.all(np.isfinite(arr)):
        raise ValueError(
            f"discrete AB action values must be finite and one of {AB_REQUEST_VALUES}, "
            f"got {arr!r}")
    diffs = np.abs(arr[..., None] - _AB_REQUEST_VALUES_NP)
    idx = diffs.argmin(axis=-1)
    selected = np.take_along_axis(diffs, idx[..., None], axis=-1)[..., 0]
    if selected.size and float(np.max(selected)) > tol:
        raise ValueError(
            f"discrete AB action values must be one of {AB_REQUEST_VALUES}, "
            f"got {arr!r}")
    return idx


def _torch_ab_values_to_indices(values: torch.Tensor) -> torch.Tensor:
    if values.numel() and not torch.isfinite(values).all():
        raise ValueError(
            f"discrete AB action values must be finite and one of {AB_REQUEST_VALUES}")
    table = torch.as_tensor(AB_REQUEST_VALUES, dtype=values.dtype,
                            device=values.device)
    diffs = (values.unsqueeze(-1) - table).abs()
    idx = diffs.argmin(dim=-1)
    selected = diffs.gather(-1, idx.unsqueeze(-1)).squeeze(-1)
    if selected.numel() and float(selected.max().item()) > 1e-6:
        raise ValueError(
            f"discrete AB action values must be one of {AB_REQUEST_VALUES}")
    return idx


class RunningMeanStd:
    def __init__(self, shape=()):
        self.mean = np.zeros(shape, dtype=np.float32)
        self.var = np.ones(shape, dtype=np.float32)
        self.count = 0

    def update(self, x):
        batch_mean = np.mean(x, axis=0)
        batch_var = np.var(x, axis=0)
        batch_count = len(x)
        self.mean, self.var, self.count = self._update_mean_var_count(
            self.mean, self.var, self.count, batch_mean, batch_var, batch_count
        )

    @staticmethod
    def _update_mean_var_count(mean, var, count, batch_mean, batch_var, batch_count):
        total_count = count + batch_count
        delta = batch_mean - mean
        new_mean = mean + delta * batch_count / total_count
        m_a = var * count
        m_b = batch_var * batch_count
        M2 = m_a + m_b + delta**2 * count * batch_count / total_count
        new_var = M2 / total_count
        return new_mean, new_var, total_count


class ValueNorm:
    """value 目标归一化（PopArt 简化版）。

    问题：多智能体累计回报 |returns| 可达 1e4~1e5，value 网络初始输出 ~0，
    导致 value_loss ~1e8 量级 → 数值不稳定、梯度被 clip 吞没、Loss 阈值误杀。
    解决：value 网络拟合"归一化 returns"（O(1) 尺度），
    推理/GAE 时用 denormalize 还原为真实尺度，保证与奖励回报同量纲。
    """

    def __init__(self, eps: float = 1e-8, decay: float = 1.0):
        self.mean = 0.0
        self.std = 1.0
        self.count = 0
        self.eps = eps
        # decay < 1 时退化为"指数遗忘"统计：每次 update 先把历史有效样本数乘以 decay，
        # 使归一化尺度跟随**近期**回报而非被早期极端回报永久锁定（诊断-2026-10-03：
        # 全程 Welford 下 ep<50 的暴力 AB 极端负回报把 std 从 ~4k 抬到 ~11.5k 后不再回落，
        # 与"脏回合占比随训练上升"同步）。decay=1.0 = 旧行为（零回归）。
        self.decay = float(decay)

    def update(self, returns: np.ndarray):
        """用一批 returns 增量更新 running mean/std（Welford，可选指数遗忘）。"""
        x = np.asarray(returns, dtype=np.float64)
        n = len(x)
        if n == 0:
            return
        batch_mean = float(np.mean(x))
        batch_var = float(np.var(x))
        batch_count = n
        prior_count = self.count * self.decay
        total_count = prior_count + batch_count
        delta = batch_mean - self.mean
        new_mean = self.mean + delta * batch_count / total_count
        m_a = self.std**2 * prior_count
        m_b = batch_var * batch_count
        M2 = m_a + m_b + delta**2 * prior_count * batch_count / total_count
        new_var = M2 / total_count if total_count > 0 else 1.0
        self.mean = new_mean
        self.std = float(np.sqrt(new_var))
        self.count = total_count

    def normalize(self, x) -> np.ndarray:
        return (np.asarray(x) - self.mean) / (self.std + self.eps)

    def denormalize(self, x) -> np.ndarray:
        return np.asarray(x) * (self.std + self.eps) + self.mean


class ContinuousPolicyNetwork(nn.Module):
    def __init__(
        self,
        state_dim: int,
        action_dim: int,
        hidden_sizes: List[int] = [256, 128],
        use_layer_norm: bool = True,
        log_std_min: float = -4.0,
        log_std_max: float = 2.0,
    ):
        super(ContinuousPolicyNetwork, self).__init__()
        self.use_layer_norm = use_layer_norm
        # 【2026-10-07 治熵失控】log_std 上下限改为可配（默认 -4.0/2.0 = 旧行为，零回归）。
        # 旧上限 2.0 ⇒ σ=e²≈7.39，对 clip 到 [-1,1] 的动作等于近似均匀噪声 ⇒ 策略无法收敛。
        self.log_std_min = float(log_std_min)
        self.log_std_max = float(log_std_max)
        layers = []
        input_dim = state_dim

        for hidden_size in hidden_sizes:
            layers.append(nn.Linear(input_dim, hidden_size))
            if use_layer_norm:
                layers.append(nn.LayerNorm(hidden_size))
            layers.append(nn.Tanh())
            input_dim = hidden_size

        self.backbone = nn.Sequential(*layers)
        self.mean_layer = nn.Linear(input_dim, action_dim)
        self.log_std_layer = nn.Linear(input_dim, action_dim)
        self._initialize_weights()

    def _initialize_weights(self):
        for m in self.modules():
            if isinstance(m, nn.Linear):
                nn.init.orthogonal_(m.weight, gain=np.sqrt(2))
                nn.init.constant_(m.bias, 0)

    def forward(self, state: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        features = self.backbone(state)
        mean = torch.tanh(self.mean_layer(features))
        log_std = self.log_std_layer(features)
        # log_std 下限收紧到 -4（std≈0.018）：
        # E4 诊断——log_prob 重算（安全层修正动作后）时，若 log_std 崩到 -20（std~2e-9），
        # 任何动作 log_prob 极端负值，`(new_log_probs - old_log_probs)²` KL 爆炸到 7e4（观测到 27174/74261），
        # 破坏策略更新。收紧下限保证 std 有合理下限，避免确定性崩塌导致的数值不稳定。
        # 只影响训练，不影响推理（deterministic 用 mean）。
        log_std = torch.clamp(log_std, min=self.log_std_min, max=self.log_std_max)
        return mean, log_std


class HybridPolicyNetwork(nn.Module):
    """P3/A1 policy: shared backbone + continuous ED head + discrete AB head.

    The shared backbone/mean/log_std modules intentionally keep the same
    layout, initialization order and RNG consumption as
    ``ContinuousPolicyNetwork`` so that after the same BC warm start A0 and A1
    share bit-identical backbone and ED weights. ``mean_layer``/``log_std_layer``
    retain two output columns (A0 state-dict compatibility); A1 uses column 0
    for the continuous ED residual only. The new ``ab_head`` is initialized to
    the pre-registered FOLLOW/APPLY/SUPPRESS prior with zero weights, without
    consuming additional RNG.
    """

    def __init__(
        self,
        state_dim: int,
        action_dim: int,
        hidden_sizes: List[int] = [256, 128],
        use_layer_norm: bool = True,
        log_std_min: float = -4.0,
        log_std_max: float = 2.0,
        ab_prior: str = 'matched',
    ):
        super(HybridPolicyNetwork, self).__init__()
        if ab_prior not in AB_PRIORS:
            raise ValueError(f'unknown ab_prior: {ab_prior!r}')
        # Initialization only. Inference always uses the saved weight and bias.
        self.ab_prior_probs = AB_PRIORS[ab_prior]
        if action_dim != 2:
            raise ValueError(
                f"discrete AB hybrid policy requires action_dim=2, got {action_dim}")
        self.use_layer_norm = use_layer_norm
        self.log_std_min = float(log_std_min)
        self.log_std_max = float(log_std_max)
        layers = []
        input_dim = state_dim
        for hidden_size in hidden_sizes:
            layers.append(nn.Linear(input_dim, hidden_size))
            if use_layer_norm:
                layers.append(nn.LayerNorm(hidden_size))
            layers.append(nn.Tanh())
            input_dim = hidden_size

        self.backbone = nn.Sequential(*layers)
        self.mean_layer = nn.Linear(input_dim, action_dim)
        self.log_std_layer = nn.Linear(input_dim, action_dim)
        # Match ContinuousPolicyNetwork initialization order exactly.
        for module in (self.backbone, self.mean_layer, self.log_std_layer):
            for m in module.modules():
                if isinstance(m, nn.Linear):
                    nn.init.orthogonal_(m.weight, gain=np.sqrt(2))
                    nn.init.constant_(m.bias, 0)
        # Adding the AB head must not consume RNG: the value network built
        # afterwards must match the continuous arm under the same seed.
        _rng_state = torch.get_rng_state()
        try:
            self.ab_head = nn.Linear(input_dim, len(AB_REQUEST_CLASSES))
        finally:
            torch.set_rng_state(_rng_state)
        with torch.no_grad():
            self.ab_head.weight.zero_()
            self.ab_head.bias.copy_(torch.log(torch.tensor(
                self.ab_prior_probs, dtype=self.ab_head.bias.dtype,
                device=self.ab_head.bias.device)))

    def forward(self, state: torch.Tensor):
        features = self.backbone(state)
        mean = torch.tanh(self.mean_layer(features))
        log_std = torch.clamp(self.log_std_layer(features),
                              min=self.log_std_min, max=self.log_std_max)
        ab_logits = self.ab_head(features)
        return mean, log_std, ab_logits


class CentralizedValueNetwork(nn.Module):
    def __init__(
        self,
        state_dim: int,
        hidden_sizes: List[int] = [512, 256, 128],
        use_layer_norm: bool = True,
        output_dim: int = 1
    ):
        super(CentralizedValueNetwork, self).__init__()
        self.use_layer_norm = use_layer_norm
        # 【ADR-021 方向 B】output_dim>1 时输出 per-agent 价值头（每 agent 一个标量），
        # 默认 1 完全等价旧行为/旧 checkpoint（末层形状不变）。
        self.output_dim = output_dim
        layers = []
        input_dim = state_dim

        for hidden_size in hidden_sizes:
            layers.append(nn.Linear(input_dim, hidden_size))
            if use_layer_norm:
                layers.append(nn.LayerNorm(hidden_size))
            layers.append(nn.Tanh())
            input_dim = hidden_size

        layers.append(nn.Linear(input_dim, output_dim))
        self.network = nn.Sequential(*layers)
        self._initialize_weights()

    def _initialize_weights(self):
        for m in self.modules():
            if isinstance(m, nn.Linear):
                nn.init.orthogonal_(m.weight, gain=np.sqrt(2))
                nn.init.constant_(m.bias, 0)

    def forward(self, state: torch.Tensor) -> torch.Tensor:
        return self.network(state)


class MAPPOAgent(BaseRLAgent):
    """Multi-Agent PPO with shared policy and centralized critic."""

    def __init__(
        self,
        num_drones: int,
        obs_per_drone: int,
        act_per_drone: int,
        learning_rate: float = 3e-4,
        gamma: float = 0.99,
        gae_lambda: float = 0.95,
        clip_epsilon: float = 0.15,
        entropy_coef: float = 0.001,
        value_coef: float = 0.5,
        epochs: int = 10,
        batch_size: int = 128,
        max_grad_norm: float = 0.5,
        device: str = 'cpu',
        use_gae: bool = True,
        use_clipped_value_loss: bool = True,
        critic: str = 'centralized_scalar',
        decision_interval: int = 1,
        physics_dt: float = 0.1,
        value_norm_decay: float = 0.98,
        log_std_min: float = -4.0,
        log_std_max: float = 2.0,
        cover_enabled: bool = False,
        cover_target_cov: float = 0.0,
        cover_up_factor: float = 1.05,
        cover_weight_max: float = 4.0,
        ab_request_mode: str = 'continuous',
        ab_prior: str = 'matched',
        early_stop_coverage: Optional[str] = None,
        value_target_allocation: str = 'legacy',
    ):
        if value_target_allocation not in ('legacy', 'conserve_total'):
            raise ValueError('value_target_allocation must be legacy or conserve_total')
        self.value_target_allocation = value_target_allocation
        if early_stop_coverage not in (None, 'last', 'full'):
            raise ValueError('early_stop_coverage must be None, last, or full')
        # A comparison run must install its fail-closed recorder before update.
        # None keeps the existing training path and its early-stop rule intact.
        self.early_stop_coverage = early_stop_coverage
        self.early_stop_observer = None
        if ab_request_mode not in AB_REQUEST_MODES:
            raise ValueError(
                f"ab_request_mode must be one of {AB_REQUEST_MODES}, "
                f"got {ab_request_mode!r}")
        if ab_request_mode == 'discrete' and int(act_per_drone) != 2:
            raise ValueError(
                "ab_request_mode='discrete' requires act_per_drone=2 "
                f"(continuous ED + discrete AB), got {act_per_drone}")
        self.ab_request_mode = ab_request_mode
        self._is_discrete_ab = ab_request_mode == 'discrete'
        if not self._is_discrete_ab and ab_prior != 'matched':
            raise ValueError('ab_prior override requires discrete AB requests')
        # 【ADR-021 方向 B】critic 必须为枚举字符串（禁止布尔开关）：
        #   'centralized_scalar' = 集中式单标量价值头（旧行为，零回归）
        #   'per_agent'          = 每 agent 一个价值头 → per-agent advantage（修复信用分配断裂）
        if critic not in ('centralized_scalar', 'per_agent'):
            raise ValueError(
                f"critic 必须为 'centralized_scalar' 或 'per_agent'，实际为 {critic!r}")
        self.num_drones = num_drones
        self.obs_per_drone = obs_per_drone
        self.act_per_drone = act_per_drone
        self.total_obs_dim = num_drones * obs_per_drone
        self.total_act_dim = num_drones * act_per_drone
        self.gamma = gamma
        self.gae_lambda = gae_lambda
        self.critic_mode = critic
        # 决策间隔 = 每个 RL 决策步对应的**原始环境步数**（由 registry 从 cfg.decision_interval
        # 注入）。注意：它是"步数"而非"秒"——物理秒数须再乘 `physics_dt`。
        self.decision_interval = int(decision_interval)
        # 环境物理步长（秒）；由 registry 从 env.dt 注入，用于把 RL 决策步换算成物理秒。
        self.physics_dt = float(physics_dt)
        self.decision_interval_s = self.decision_interval * self.physics_dt
        self.clip_epsilon = clip_epsilon
        self.entropy_coef = entropy_coef
        self.value_coef = value_coef
        self.epochs = epochs
        self.batch_size = batch_size
        self.max_grad_norm = max_grad_norm
        self.use_gae = use_gae
        self.use_clipped_value_loss = use_clipped_value_loss
        self.target_kl = 0.01

        self.device = torch.device(device)
        logging.info(f"MAPPO设备: {self.device}")

        # 【COVER / Lu 2026】协方差单边提权控制器（默认关 = 零回归）。
        # 关闭时不 import / 不实例化 / 不调用，主链路上无任何额外运算。
        self.cover_enabled = bool(cover_enabled)
        self.cover_controller = None
        if self.cover_enabled:
            from src.algorithms.cover_controller import CoverController
            self.cover_controller = CoverController(
                target_cov=cover_target_cov,
                up_factor=cover_up_factor,
                weight_max=cover_weight_max,
            )
            logging.info(f"[COVER] 已启用：target_cov={cover_target_cov} "
                         f"up_factor={cover_up_factor} weight_max={cover_weight_max} "
                         f"正项={self.cover_controller.terms}")

        _policy_cls = (HybridPolicyNetwork if self._is_discrete_ab
                       else ContinuousPolicyNetwork)
        self.policy = _policy_cls(
            obs_per_drone, act_per_drone,
            hidden_sizes=[256, 128],
            log_std_min=log_std_min,
            log_std_max=log_std_max,
            **({'ab_prior': ab_prior} if self._is_discrete_ab else {}),
        ).to(self.device)

        self.value = CentralizedValueNetwork(
            self.total_obs_dim,
            hidden_sizes=[512, 256, 128],
            output_dim=(self.num_drones if self.critic_mode == 'per_agent' else 1),
        ).to(self.device)

        # 【ADR-021 方向 B / 信用视界对齐】有效信用视界 = 1/(1-γλ) 个 **RL 决策步**；
        # 换算物理秒 = 决策步数 × decision_interval(原始步) × physics_dt(秒/步)。
        # 诊断-2026-09-30：AB 首现 → 车钩力首破远期 ≈90 s 物理滞后，训练默认
        # γ=0.99/λ=0.95（≈17 决策步 × 10 步 × 0.1 s = 16.8 s）远不足以覆盖；
        # 须 γ=0.999/λ=0.99（≈91 决策步 ≈91 s）才能对齐。打印对照便于选型。
        self.effective_horizon_steps = 1.0 / max(1e-9, 1.0 - self.gamma * self.gae_lambda)
        self.effective_horizon_s = self.effective_horizon_steps * self.decision_interval_s
        _physical_lag_s = 90.0
        _covered = self.effective_horizon_s >= _physical_lag_s
        logging.info(
            f"[信用视界] gamma={self.gamma} gae_lambda={self.gae_lambda} | "
            f"1/(1-γλ)={self.effective_horizon_steps:.1f} 决策步 | "
            f"决策间隔 {self.decision_interval} 原始步 × dt={self.physics_dt}s "
            f"= {self.decision_interval_s:.2f}s/决策步 → "
            f"有效视界 {self.effective_horizon_s:.1f}s | "
            f"对照物理滞后≈{_physical_lag_s:.0f}s → "
            f"{'覆盖' if _covered else '不足：未覆盖'}"
        )

        self.optimizer = optim.Adam(
            list(self.policy.parameters()) + list(self.value.parameters()),
            lr=learning_rate,
            betas=(0.9, 0.999),
            weight_decay=1e-5
        )

        self.buffer_states = None
        self.buffer_actions = None
        self.buffer_log_probs = None
        self.buffer_rewards = None
        self.buffer_dones = None
        self.buffer_values = None
        self.buffer_terms = None  # 【COVER】per-step 正项 reward；默认 None（零回归）

        # value 目标归一化（解决多智能体累计回报量级过大导致的 value_loss 爆炸）
        self.value_norm = ValueNorm(decay=value_norm_decay)
        # reward running 统计（保留字段以兼容旧 checkpoint，更新逻辑已迁移至 value_norm）
        self.reward_rms = RunningMeanStd()
        self.training_step = 0

    def _batch_obs(self, global_state: np.ndarray) -> torch.Tensor:
        """把 flatten 的全局状态 reshape 成 [num_drones, obs_per_drone] 张量。

        共享策略下每车 obs 维度相同，整批一次前向替代 N 次 batch=1 循环，
        GPU 利用率从 ~5% 提升到 ~80%+（性能优化核心）。
        """
        obs = np.asarray(global_state, dtype=np.float32).reshape(self.num_drones, self.obs_per_drone)
        return torch.FloatTensor(obs).to(self.device)

    def _batch_actions(self, actions: np.ndarray) -> torch.Tensor:
        """把 flatten 动作 reshape 成 [num_drones, act_per_drone] 张量。"""
        act = np.asarray(actions, dtype=np.float32).reshape(self.num_drones, self.act_per_drone)
        return torch.FloatTensor(act).to(self.device)

    def _hybrid_log_prob_and_entropy(self, flat_obs: torch.Tensor,
                                     flat_act: torch.Tensor = None):
        """A1 shared forward for hybrid ED/AB policy.

        Returns ``(mean_ed, log_std_ed, ab_logits, log_prob, entropy)``.
        When ``flat_act`` is given, the joint per-agent log-prob is
        ``Normal(ed).log_prob + Categorical(ab).log_prob``. Entropy is the sum
        of both component entropies (per agent). The stored AB action is its
        canonical value in {0, -1, +1}; it is converted back to class index
        exactly before evaluating the categorical log-prob.
        """
        mean, log_std, ab_logits = self.policy(flat_obs)
        mean_ed = mean[:, :1]
        log_std_ed = log_std[:, :1]
        ed_dist = torch.distributions.Normal(mean_ed, torch.exp(log_std_ed))
        ab_dist = torch.distributions.Categorical(logits=ab_logits)
        log_prob = None
        if flat_act is not None:
            ed_act = flat_act[:, :1]
            ab_idx = _torch_ab_values_to_indices(flat_act[:, 1])
            log_prob = (ed_dist.log_prob(ed_act).squeeze(-1)
                        + ab_dist.log_prob(ab_idx))
        entropy = (ed_dist.entropy().squeeze(-1) + ab_dist.entropy())
        return mean_ed, log_std_ed, ab_logits, log_prob, entropy

    def select_actions(self, global_state: np.ndarray, deterministic: bool = False) -> Tuple[np.ndarray, np.ndarray]:
        # 整批一次前向（[num_drones, obs_per_drone]），替代 101 次 batch=1 循环
        obs_batch = self._batch_obs(global_state)
        if self._is_discrete_ab:
            mean, log_std, ab_logits = self.policy(obs_batch)
            ed_mean = mean[:, :1]
            ed_std = torch.exp(log_std[:, :1])
            ed_dist = torch.distributions.Normal(ed_mean, ed_std)
            ab_dist = torch.distributions.Categorical(logits=ab_logits)
            if deterministic:
                ed_action = torch.clamp(ed_mean, -1.0, 1.0)
                ab_class = torch.argmax(ab_logits, dim=-1)
            else:
                ed_action = torch.clamp(ed_dist.sample(), -1.0, 1.0)
                ab_class = ab_dist.sample()
            # Keep the stored log_prob identical to get_log_prob/update semantics:
            # ED log_prob is evaluated at the clamped action, AB at the sampled class.
            log_prob = (ed_dist.log_prob(ed_action).squeeze(-1)
                        + ab_dist.log_prob(ab_class))
            ab_values = torch.as_tensor(
                AB_REQUEST_VALUES, dtype=ed_action.dtype,
                device=ed_action.device)[ab_class]
            action = torch.cat([ed_action, ab_values.unsqueeze(-1)], dim=-1)
            return (action.detach().cpu().numpy().flatten(),
                    log_prob.detach().cpu().numpy().astype(np.float32))

        mean, log_std = self.policy(obs_batch)  # [num_drones, act_per_drone]

        if deterministic:
            action = mean
        else:
            std = torch.exp(log_std)
            dist = torch.distributions.Normal(mean, std)
            action = dist.sample()
        action = torch.clamp(action, -1.0, 1.0)

        # per-agent log_prob（shape=[num_drones]），
        # 更新时逐 agent 算 ratio，避免 N 大时联合 log_prob 求和/平均导致的
        # ratio 压缩（平均→exp^(1/N)≈1→policy_loss≈0）或 KL 爆炸（求和→×N）
        log_prob = torch.distributions.Normal(mean, torch.exp(log_std)).log_prob(action).sum(dim=-1)

        return action.detach().cpu().numpy().flatten(), log_prob.detach().cpu().numpy().astype(np.float32)

    def get_log_prob(self, global_state: np.ndarray, actions: np.ndarray) -> np.ndarray:
        """用"实际执行动作"重算 per-agent log_prob（shape=[num_drones]）。

        安全层（SafetyLayer）可能修正动作后才喂给动力学，若仍存修正前动作的
        log_prob，则 实际执行策略 ≠ 学习策略，重要性采样失效 → 策略发散。
        必须在 step 后用 info['executed_actions'] 重算。
        """
        obs_batch = self._batch_obs(global_state)
        act_batch = self._batch_actions(actions)
        with torch.no_grad():
            if self._is_discrete_ab:
                _mean_ed, _log_std_ed, _ab_logits, log_prob, _entropy = (
                    self._hybrid_log_prob_and_entropy(obs_batch, act_batch))
            else:
                mean, log_std = self.policy(obs_batch)
                std = torch.exp(log_std)
                dist = torch.distributions.Normal(mean, std)
                log_prob = dist.log_prob(act_batch).sum(dim=-1)
        return log_prob.cpu().numpy().astype(np.float32)

    def get_value(self, global_state: np.ndarray) -> "float | np.ndarray":
        """状态价值。

        centralized_scalar → float（旧行为）；per_agent → [num_drones] 数组，
        作为 GAE 的 per-agent 价值基线（buffer_values 堆叠为 [T, N]）。
        """
        with torch.no_grad():
            state_tensor = torch.FloatTensor(global_state).unsqueeze(0).to(self.device)
            raw = self.value(state_tensor)  # [1, output_dim]
            if self.critic_mode == 'per_agent':
                # 归一化尺度 → 反归一化为真实回报尺度（与 GAE 中 rewards 同量纲）
                flat = raw.squeeze(0).cpu().numpy()
                return self.value_norm.denormalize(flat).astype(np.float32)
            # value 网络输出为归一化尺度，反归一化为真实回报尺度（与 GAE 中 rewards 同量纲）
            norm_value = raw.item()
            return float(self.value_norm.denormalize(np.array([norm_value]))[0])

    def store_transition(
        self,
        global_state: np.ndarray,
        actions: np.ndarray,
        reward: float,
        log_probs: np.ndarray,
        done: bool,
        value: "float | np.ndarray",
        step_terms: "dict | None" = None,
    ):
        """log_probs 为 per-agent 数组（shape=[num_drones]）。
        value：centralized_scalar 为 float，per_agent 为 [num_drones] 数组（buffer 堆叠为 [T,N]）。
        step_terms：【COVER】本 decision 步的 3 正项 reward dict；None 时记空 dict（零回归）。
        """
        if self.buffer_states is None:
            self.buffer_states = [global_state]
            self.buffer_actions = [actions]
            self.buffer_log_probs = [np.asarray(log_probs, dtype=np.float32)]
            self.buffer_rewards = [reward]
            self.buffer_dones = [done]
            self.buffer_values = [value]
            self.buffer_terms = [step_terms]
        else:
            self.buffer_states.append(global_state)
            self.buffer_actions.append(actions)
            self.buffer_log_probs.append(np.asarray(log_probs, dtype=np.float32))
            self.buffer_rewards.append(reward)
            self.buffer_dones.append(done)
            self.buffer_values.append(value)
            self.buffer_terms.append(step_terms)

    def compute_gae(
        self,
        rewards: np.ndarray,
        values: np.ndarray,
        dones: np.ndarray
    ) -> Tuple[np.ndarray, np.ndarray]:
        advantages = []
        last_gae = 0

        for t in reversed(range(len(rewards))):
            if t == len(rewards) - 1:
                next_value = 0
            else:
                next_value = values[t + 1]

            delta = rewards[t] + self.gamma * next_value * (1 - dones[t]) - values[t]
            last_gae = delta + self.gamma * self.gae_lambda * (1 - dones[t]) * last_gae
            advantages.insert(0, last_gae)

        advantages = np.array(advantages)
        if getattr(self, 'trace_update', None) is not None:
            self.trace_update['gae_raw'] = advantages.copy()
        returns = advantages + values
        # E22 长轨迹数值稳定：returns 可能巨大（3000步累积），clip 防 value_loss 爆炸
        # （实测长距离多列 loss 4.7e12）。clip 到合理范围，保留正常 returns，只限极端。
        # 【2026-09-19 治本】①硬 clip 仅兜底数值，加 ②per-trajectory winsorization：
        # 按 done=1 切分轨迹，对每条轨迹内 returns 分位裁剪，抑制单条极端轨迹（爆发期
        # 谓深负的暴力 AB 轨迹）污染 value 网络——非单点突变，而是按轨迹粒度治理。
        returns = np.clip(returns, -2e5, 2e5)
        returns = self._winsorize_by_traj(returns, dones, lo_q=0.02, hi_q=0.98)
        # 【ADR-021 方向 B】per_agent：按 agent 维度各自标准化（每 agent 减自身均值除自身标准差），
        # advantage / returns 均为 [T, N]；centralized_scalar：与改造前完全一致，全局标准化 [T] 标量。
        if self.critic_mode == 'per_agent' and advantages.ndim == 2:
            advantages = ((advantages - advantages.mean(axis=0, keepdims=True))
                          / (advantages.std(axis=0, keepdims=True) + 1e-8))
        else:
            advantages = (advantages - advantages.mean()) / (advantages.std() + 1e-8)
        return advantages, returns

    def _winsorize_by_traj(
        self,
        returns: np.ndarray,
        dones: np.ndarray,
        lo_q: float = 0.02,
        hi_q: float = 0.98,
    ) -> np.ndarray:
        """按 done=1 划轨迹边界，抑制单条极端轨迹对 value 目标的污染。

        n_env 并行轨迹在 buffer 里是"轨迹1全部步 + 轨迹2全部步 + ..."连续 append，
        轨迹结束步 done=1（该轨迹最后一步），故以 done>0 为切点分段。

        语义（精确治理"单条极端轨迹"）：对每条轨迹用其**累计 return** sample 判定是否
        为异常轨迹（超出全部轨迹累计 return 的 [lo_q, hi_q] 分位）。仅对异常轨迹整体
        用累计分位上限 clip，正常轨迹**完全不动**——这正是"抑制破线深负轨迹污染 value、
        不误伤正常梯度"的意图。段长 <4 视为样本太少跳过。
        """
        out = np.array(returns, dtype=np.float64, copy=True)
        traj_ends = np.where(np.asarray(dones) > 0)[0]
        starts = np.concatenate(([0], traj_ends + 1))
        ends = np.concatenate((traj_ends + 1, [len(returns)]))
        segs = [(s, e) for s, e in zip(starts, ends) if e - s >= 4]
        if len(segs) < 4:
            return out  # 轨迹太少，分位不稳，跳过
        cum = np.array([np.sum(out[s:e]) for s, e in segs], dtype=np.float64)
        lo = float(np.quantile(cum, lo_q))
        hi = float(np.quantile(cum, hi_q))
        # Default keeps the historical per-head repetition exactly. The candidate
        # spreads the same aggregate correction over time AND actual value heads.
        columns = out.shape[1] if out.ndim > 1 else 1
        divisor = columns if self.value_target_allocation == 'conserve_total' else 1
        for (s, e), c in zip(segs, cum):
            if c < lo:  # 异常深负累计（暴力AB破线轨迹）→ 均摊抬升到 lo 分位累计，
                out[s:e] += (lo - c) / ((e - s) * divisor)
        return out

    def update(self) -> Dict[str, float]:
        if (self.early_stop_coverage is not None
                and self.early_stop_observer is None):
            raise RuntimeError('early-stop comparison requires an observer')
        if self.buffer_states is None or len(self.buffer_states) < self.batch_size:
            if self.early_stop_coverage is not None:
                raise RuntimeError('early-stop comparison has insufficient samples')
            # 【2026-10-07 非静默】样本不足时原本直接 return 0 → 日志里只表现为“该集 loss=0”，
            # 无法区分“训练正常但指标接近 0”与“本集根本没更新”。改为显式记录：
            # DI×短窗导致 buffer<batch_size 时（如 DI=25×窗500×n_env4=80<128），
            # 本集跳过更新，样本**累积**到下次（buffer 不清空）→ 实测表现为“每两集更新一次”。
            n_buf = 0 if self.buffer_states is None else len(self.buffer_states)
            logging.info(
                f"[update 跳过] buffer 样本 {n_buf} < batch_size {self.batch_size}；"
                f"本集不更新，样本累积至下次")
            return {'total_loss': 0.0}

        states = torch.FloatTensor(np.array(self.buffer_states)).to(self.device)
        actions = torch.FloatTensor(np.array(self.buffer_actions)).to(self.device)
        # buffer_log_probs 是 per-agent 数组列表，先 np.array 堆叠成 [batch, num_drones]，
        # 避免 torch 直接对 list 构造触发 UserWarning + 慢路径
        old_log_probs = torch.FloatTensor(np.array(self.buffer_log_probs)).to(self.device)
        rewards = np.array(self.buffer_rewards)
        dones = np.array(self.buffer_dones)
        values = np.array(self.buffer_values)
        allocation_observer = (
            self.early_stop_observer
            if hasattr(self.early_stop_observer, 'begin_update') else None)
        if allocation_observer is not None:
            allocation_observer.begin_update(self, states, actions, old_log_probs)

        # 用原始奖励计算 GAE：advantages 内部已标准化（尺度无关），
        # returns = advantages + values 为真实回报尺度，供 value_norm 归一化。
        # E4 稳健性防御：若 rewards/returns 含 inf/NaN（reward 或 value 数值发散），
        # 跳过本次 update 保留旧策略，防止策略权重被推到 NaN（观测到 Ep60 后
        # Normal 分布 loc 变 NaN 崩溃）。
        if not np.all(np.isfinite(rewards)):
            if self.early_stop_coverage is not None:
                raise RuntimeError('early-stop comparison has non-finite rewards')
            logging.warning("rewards 含 inf/NaN，跳过本次更新")
            self._clear_buffer()
            return self._zero_stats()
        if not np.all(np.isfinite(values)):
            if self.early_stop_coverage is not None:
                raise RuntimeError('early-stop comparison has non-finite values')
            logging.warning("values 含 inf/NaN，跳过本次更新")
            self._clear_buffer()
            return self._zero_stats()
        self.reward_rms.update(rewards)
        advantages, returns = self.compute_gae(rewards, values, dones)
        if not np.all(np.isfinite(advantages)) or not np.all(np.isfinite(returns)):
            if self.early_stop_coverage is not None:
                raise RuntimeError('early-stop comparison has non-finite targets')
            logging.warning("advantages/returns 含 inf/NaN，跳过本次更新")
            self._clear_buffer()
            return self._zero_stats()
        # value 目标归一化（PopArt 简化版）：value 网络拟合 O(1) 尺度的 returns，
        # 避免 |returns| ~ 1e4~1e5 时 value_loss ~1e8 导致数值爆炸 / 阈值误杀 / 梯度被 clip 吞没
        if getattr(self, 'trace_update', None) is not None:
            self.trace_update.update(value=values, advantage=advantages, target=returns,
                                     reward=rewards, done=dones, action=np.array(self.buffer_actions))
        self.value_norm.update(returns)
        returns_norm = self.value_norm.normalize(returns)

        advantages = torch.FloatTensor(advantages).to(self.device)
        returns_norm = torch.FloatTensor(returns_norm).to(self.device)
        if allocation_observer is not None:
            allocation_observer.targets_ready(
                self, returns, advantages, returns_norm, values, dones)

        total_policy_loss = 0.0
        total_value_loss = 0.0
        total_entropy = 0.0
        total_grad_norm = 0.0
        approx_kl = 0.0  # 【2026-09-30 X2】末轮 KL（epochs=0/早停不触发时保持 0）
        # 【2026-10-08 修复】真实优化器 step 计数：旧分母 = epochs×ceil(len/batch)，
        # 与实际步数不符——KL 早停触发时实际步数更小 → 上报 loss/entropy/grad_norm
        # 被稀释（均值口径失真，PIPELINE 并行零碎项）。改为逐 step 计数，早停/尾批天然正确。
        num_minibatch_steps = 0

        for epoch in range(self.epochs):
            indices = np.random.permutation(len(states))
            coverage_stats = None

            for start in range(0, len(states), self.batch_size):
                end = start + self.batch_size
                batch_indices = indices[start:end]

                batch_states = states[batch_indices]
                batch_actions = actions[batch_indices]
                batch_old_log_probs = old_log_probs[batch_indices]
                batch_advantages = advantages[batch_indices]
                batch_returns = returns_norm[batch_indices]  # 归一化 returns 作为 value 训练目标

                # per-agent log_prob（shape [batch, num_drones]）→ per-agent ratio，
                # 避免联合 log_prob 求和(×N)/平均(exp^(1/N))导致 ratio 爆炸或坍缩。
                # 整批一次前向：把 [batch, num_drones*obs_per_drone] reshape 成
                # [batch*num_drones, obs_per_drone] 送入共享策略（替代 N 次逐车循环）
                flat_obs = batch_states.view(-1, self.obs_per_drone)       # [batch*N, obs_dim]
                flat_act = batch_actions.view(-1, self.act_per_drone)     # [batch*N, act_dim]

                if self._is_discrete_ab:
                    (mean_ed, log_std_ed, ab_logits,
                     log_prob_flat, entropy_flat) = self._hybrid_log_prob_and_entropy(
                        flat_obs, flat_act)
                    # E4 稳健性防御：任一策略头输出 NaN 时跳过。
                    if (not torch.isfinite(mean_ed).all()
                            or not torch.isfinite(log_std_ed).all()
                            or not torch.isfinite(ab_logits).all()):
                        if self.early_stop_coverage is not None:
                            raise RuntimeError('early-stop comparison has non-finite policy')
                        logging.warning("策略输出含 NaN，跳过本次更新")
                        self._clear_buffer()
                        return self._zero_stats()
                else:
                    mean, log_std = self.policy(flat_obs)                      # [batch*N, act_dim]
                    # E4 稳健性防御：策略输出 NaN 时跳过（防止权重被推到 NaN 后崩溃，
                    # 观测到 Ep60 后 policy 输出全部 NaN）
                    if not torch.isfinite(mean).all() or not torch.isfinite(log_std).all():
                        if self.early_stop_coverage is not None:
                            raise RuntimeError('early-stop comparison has non-finite policy')
                        logging.warning("策略输出含 NaN，跳过本次更新")
                        self._clear_buffer()
                        return self._zero_stats()
                    std = torch.exp(log_std)
                    dist = torch.distributions.Normal(mean, std)

                    log_prob_flat = dist.log_prob(flat_act).sum(dim=-1)        # [batch*N]
                    entropy_flat = dist.entropy().sum(dim=-1)                  # [batch*N]

                new_log_probs = log_prob_flat.view(len(batch_indices), self.num_drones)  # [batch, N]
                entropy = entropy_flat.mean()

                ratio = torch.exp(new_log_probs - batch_old_log_probs)  # [batch, num_drones]

                # 【ADR-021 方向 B】advantage 形状：
                #   per_agent → [batch, N]，每 agent 各自信用，直接相乘（不广播）；
                #   centralized_scalar → [batch] 标量，unsqueeze(-1) 广播到每个 agent（旧行为）。
                if self.critic_mode == 'per_agent' and batch_advantages.ndim == 2:
                    adv_term = batch_advantages  # [batch, N]
                else:
                    adv_term = batch_advantages.unsqueeze(-1)  # [batch, 1] → 广播
                surr1 = ratio * adv_term
                surr2 = torch.clamp(ratio, 1 - self.clip_epsilon, 1 + self.clip_epsilon) * adv_term
                # 在 batch × agents 上平均（per-agent surrogate，MAPPO 共享策略标准做法）
                policy_loss = -torch.min(surr1, surr2).mean()

                # 【COVER / Lu 2026】协方差单边提权：用本 minibatch 的
                # (per-step 正项 reward, clipped advantage weight) 算协方差，低于地板则提权。
                # 逐 minibatch = 逐优化 step（忠实 COVER 的 per-update 语义）。
                # 关闭 / 无 signal 时整段跳过 ⇒ 零回归。
                if self.cover_enabled and self.buffer_terms is not None:
                    with torch.no_grad():
                        # clipped adv weight：COVER 原文锚的量 = clamp(ratio,1±ε)*adv。
                        # per-agent [batch,N] → 对 agent 维取均值成 [batch] 每条轨迹一个信号。
                        clipped_adv_w = surr2.detach()
                        if clipped_adv_w.ndim == 2:
                            clipped_adv_w = clipped_adv_w.mean(dim=-1)
                        clipped_adv_np = clipped_adv_w.cpu().numpy()
                        # 用未打乱的 batch_indices 取对应 transition 的正项 dict
                        terms_batch = [self.buffer_terms[i] for i in batch_indices]
                        term_seq = {}
                        for _k in ('speed_band', 'rel_anchor', 'gap_eff'):
                            _vals = [float((t or {}).get(_k, 0.0)) for t in terms_batch]
                            if any(v != 0.0 for v in _vals):  # 全零（关/无信号）跳过
                                term_seq[_k] = _vals
                        if term_seq:
                            self.cover_controller.observe(term_seq, clipped_adv_np)

                # 【ADR-021 方向 B】价值输出形状显式对齐（不用 .squeeze()：batch=1 时
                # squeeze 会把 [1,N] 压成 [N]，与 returns 广播出错）：
                #   per_agent → [batch, N]；centralized_scalar → [batch]。
                _raw_v = self.value(batch_states)
                if self.critic_mode == 'per_agent':
                    new_values = _raw_v.view(len(batch_indices), self.num_drones)
                else:
                    new_values = _raw_v.view(len(batch_indices))

                if self.use_clipped_value_loss:
                    clipped_values = batch_returns + torch.clamp(
                        new_values - batch_returns,
                        -self.clip_epsilon,
                        self.clip_epsilon
                    )
                    value_loss = 0.5 * torch.max(
                        (new_values - batch_returns) ** 2,
                        (clipped_values - batch_returns) ** 2
                    ).mean()
                else:
                    value_loss = 0.5 * (new_values - batch_returns).pow(2).mean()

                total_loss = policy_loss + self.value_coef * value_loss - self.entropy_coef * entropy

                if not torch.isfinite(total_loss):
                    if self.early_stop_coverage is not None:
                        raise RuntimeError('early-stop comparison has non-finite loss')
                    logging.warning(f"Loss非有限值 ({total_loss.item():.2f})，跳过本次更新")
                    self._clear_buffer()
                    return self._zero_stats()

                if self.early_stop_coverage is not None and end >= len(states):
                    from .early_stop_coverage import snapshot_statistics

                    def _evaluate_log_probs(chunk):
                        obs = states[chunk].view(-1, self.obs_per_drone)
                        act = actions[chunk].view(-1, self.act_per_drone)
                        if self._is_discrete_ab:
                            logp = self._hybrid_log_prob_and_entropy(obs, act)[3]
                        else:
                            mean, log_std = self.policy(obs)
                            logp = torch.distributions.Normal(
                                mean, torch.exp(log_std)).log_prob(act).sum(dim=-1)
                        return logp.view(len(chunk), self.num_drones)

                    coverage_stats = snapshot_statistics(
                        old_log_probs, indices, self.batch_size, new_log_probs,
                        _evaluate_log_probs)
                    self.early_stop_observer.before_last_step(
                        agent=self, epoch=epoch + 1, indices=indices,
                        states=states, actions=actions, old_log_probs=old_log_probs,
                        last_mean=coverage_stats[0], full_mean=coverage_stats[1],
                        optimizer_steps=num_minibatch_steps)

                self.optimizer.zero_grad()
                total_loss.backward()

                # E4 稳健性防御：梯度含 NaN/inf 时跳过 step（clip_grad_norm_ 对 NaN 无效，
                # 会把 grad clip 成 NaN 再写回权重 → 策略崩溃。观测到 Ep60 后权重 NaN）。
                grad_ok = True
                for p in list(self.policy.parameters()) + list(self.value.parameters()):
                    if p.grad is not None and not torch.isfinite(p.grad).all():
                        grad_ok = False
                        break
                if not grad_ok:
                    if self.early_stop_coverage is not None:
                        raise RuntimeError('early-stop comparison has non-finite gradient')
                    logging.warning("梯度含 NaN/inf，跳过本次 step")
                    self.optimizer.zero_grad()
                    self._clear_buffer()
                    return {'total_loss': 0.0}

                # 【2026-09-19 治本②】value 与 policy 梯度分离约束：
                # 先对 value 网络独立 clip 到更紧上限（max_grad_norm*0.5），再对整体 clip，
                # 防止单条极端 returns 让 value 大步漂移（终段 loss 爆 1.283 的直接源头）。
                value_sep_norm = torch.nn.utils.clip_grad_norm_(
                    list(self.value.parameters()), self.max_grad_norm * 0.5
                )
                grad_norm = torch.nn.utils.clip_grad_norm_(
                    list(self.policy.parameters()) + list(self.value.parameters()),
                    self.max_grad_norm
                )
                total_grad_norm += grad_norm.item()
                if allocation_observer is not None:
                    allocation_observer.before_optimizer(
                        self, num_minibatch_steps + 1, batch_indices, batch_returns)
                self.optimizer.step()
                if allocation_observer is not None:
                    allocation_observer.after_optimizer(self)

                total_policy_loss += policy_loss.item()
                total_value_loss += value_loss.item()
                total_entropy += entropy.item()
                num_minibatch_steps += 1

            # per-agent KL（batch × agents 平均），避免联合 log_prob 求和导致 KL 被 N 倍放大
            # 【2026-09-19 治本②】收紧早停阈值：1.5→1.2（0.015→0.012），终段不再放任
            # epoch 滑到 7~10 才触发，抑制 value 被极端轨迹带偏后的连波策略漂移。
            # 【诊断-2026-10-03 尺度解耦】原判据 `mean((Δlogp)²)` 是**平方差**而非 KL：
            # 量纲随 log-prob 尺度（受动作 std / 维度）漂移，同一次策略变化会因尺度不同
            # 判定不同 → 早停触发与否与"真实分布位移"脱钩。改用标准 PPO 一阶 KL 估计
            # `mean(Δlogp)`（近似 KL(π_old‖π_new)，尺度可比），阈值语义保持 target_kl。
            approx_kl = (batch_old_log_probs - new_log_probs).mean().item()
            if self.early_stop_coverage is not None:
                if coverage_stats is None or approx_kl != coverage_stats[0]:
                    raise RuntimeError('final-minibatch statistic changed')
                approx_kl = coverage_stats[0 if self.early_stop_coverage == 'last' else 1]
                self.early_stop_observer.after_epoch(
                    agent=self, epoch=epoch + 1, last_mean=coverage_stats[0],
                    full_mean=coverage_stats[1], selected_mean=approx_kl,
                    stop=approx_kl > self.target_kl * 1.2,
                    optimizer_steps=num_minibatch_steps)
            if approx_kl > self.target_kl * 1.2:
                logging.info(f"KL早停: {approx_kl:.4f} > {self.target_kl * 1.2:.4f} (epoch {epoch + 1}/{self.epochs})")
                break

        if allocation_observer is not None:
            allocation_observer.end_update(self, num_minibatch_steps)
        self.training_step += 1
        self._clear_buffer()

        num_updates = max(num_minibatch_steps, 1)
        return {
            'total_loss': (total_policy_loss + total_value_loss) / num_updates,
            'policy_loss': total_policy_loss / num_updates,
            'value_loss': total_value_loss / num_updates,
            'entropy': total_entropy / num_updates,
            'grad_norm': total_grad_norm / num_updates,
            # 【2026-09-30 X2】补落盘：让"训练后期 value 发散"可证伪/可证真。
            # approx_kl = 末轮 per-agent KL（早停阈值 target_kl*1.2 的判定量）；
            # value_norm_std = PopArt 归一化尺度，其异常收缩 = 价值尺度漂移的直接证据。
            'approx_kl': float(approx_kl),
            'value_norm_mean': float(self.value_norm.mean),
            'value_norm_std': float(self.value_norm.std),
        }

    @staticmethod
    def _zero_stats() -> dict:
        """跳过更新时的零值统计（字段与正常返回一致，避免下游 CSV/日志缺列）。"""
        return {'total_loss': 0.0, 'policy_loss': 0.0, 'value_loss': 0.0,
                'entropy': 0.0, 'grad_norm': 0.0, 'approx_kl': 0.0,
                'value_norm_mean': 0.0, 'value_norm_std': 1.0}

    def _clear_buffer(self):
        self.buffer_states = None
        self.buffer_actions = None
        self.buffer_log_probs = None
        self.buffer_rewards = None
        self.buffer_dones = None
        self.buffer_values = None
        self.buffer_terms = None

    # -- checkpoint 钩子（save/load 协议在 BaseRLAgent） ------------------
    def _checkpoint_payload(self) -> dict:
        import random as _random
        payload = {
            'model_signature': {'num_agents': self.num_drones,
                                'obs_dim': self.obs_per_drone,
                                'act_dim': self.act_per_drone,
                                'ab_request_mode': self.ab_request_mode},
            'policy_state_dict': self.policy.state_dict(),
            'value_state_dict': self.value.state_dict(),
            'optimizer_state_dict': self.optimizer.state_dict(),
            'training_step': self.training_step,
            # value 归一化统计量（重要：推理时反归一化依赖它）
            'value_norm_mean': self.value_norm.mean,
            'value_norm_std': self.value_norm.std,
            'value_norm_count': self.value_norm.count,
            'reward_rms_mean': self.reward_rms.mean,
            'reward_rms_var': self.reward_rms.var,
            'reward_rms_count': self.reward_rms.count,
            # 【续训】RNG 状态：完整续训时恢复，使确定性 env 下续训可复现
            'np_rng_state': np.random.get_state(),
            'py_rng_state': _random.getstate(),
            'torch_rng_state': torch.get_rng_state(),
            'torch_rng_device': self.device.type,
        }
        if self.device.type == 'cuda':
            # Slow sampling draws from the policy-device CUDA generator, not
            # the CPU global generator.  Store the actual sampling stream so a
            # CUDA resume reproduces the next stochastic action.
            payload['torch_cuda_rng_state'] = torch.cuda.get_rng_state(self.device)
        return payload

    def _validate_checkpoint(self, checkpoint: dict, *,
                             weights_only: bool = False,
                             require_complete: bool = False,
                             require_signature: bool = False) -> None:
        """Validate a checkpoint without mutating weights, optimizers or RNG."""
        if not isinstance(checkpoint, dict):
            raise ValueError('checkpoint payload must be a dict')
        if (checkpoint.get('fast_chase') is not None
                or checkpoint.get('dual_rate_signature') is not None):
            raise ValueError(
                'dual-rate composite checkpoint must be loaded with '
                'DualRateFleetAgent; refusing to ignore fast policy payload')
        if 'policy_state_dict' not in checkpoint or 'value_state_dict' not in checkpoint:
            raise ValueError('checkpoint missing required policy_state_dict/value_state_dict')
        signature = checkpoint.get('model_signature')
        if signature is None:
            if require_signature:
                raise ValueError('checkpoint missing required model_signature')
            signature = {}
        if not isinstance(signature, dict):
            raise ValueError('checkpoint model_signature must be a dict')
        if require_signature:
            for key in ('num_agents', 'obs_dim', 'act_dim', 'ab_request_mode'):
                if key not in signature:
                    raise ValueError(f'checkpoint model_signature missing field {key}')
        expected = {'num_agents': self.num_drones, 'obs_dim': self.obs_per_drone,
                    'act_dim': self.act_per_drone}
        for key, value in expected.items():
            if key in signature and signature[key] != value:
                raise ValueError(f'Checkpoint {key}={signature[key]} does not match '
                                 f'environment {key}={value}; use the matching observation '
                                 'configuration or train a new model; no automatic padding')
        signature_mode = signature.get('ab_request_mode')
        if signature_mode is not None and signature_mode != self.ab_request_mode:
            raise ValueError(
                f"Checkpoint ab_request_mode={signature_mode!r} does not match "
                f"agent ab_request_mode={self.ab_request_mode!r}; use the matching "
                "action representation")
        policy_state = checkpoint['policy_state_dict']
        value_state = checkpoint['value_state_dict']
        if not isinstance(policy_state, dict) or not isinstance(value_state, dict):
            raise ValueError('checkpoint policy/value state must be dicts')
        has_ab_head = any(k.startswith('ab_head.') for k in policy_state.keys())
        if self._is_discrete_ab and not has_ab_head:
            raise ValueError(
                "Checkpoint policies have no discrete AB head; load it with "
                "ab_request_mode='continuous' or train a discrete (A1) checkpoint")
        if (not self._is_discrete_ab) and has_ab_head:
            raise ValueError(
                "Checkpoint policy contains a discrete AB head; load it with "
                "ab_request_mode='discrete'")
        first_weight = policy_state.get('backbone.0.weight')
        if first_weight is not None:
            if not torch.is_tensor(first_weight):
                raise ValueError('checkpoint policy first weight must be a tensor')
            if first_weight.shape[1] != self.obs_per_drone:
                raise ValueError(f'Checkpoint obs_dim={first_weight.shape[1]} does not match '
                                 f'environment obs_dim={self.obs_per_drone}; no automatic padding')
        for label, module, state in (
            ('policy', self.policy, policy_state),
            ('value', self.value, value_state),
        ):
            current = module.state_dict()
            if set(current.keys()) != set(state.keys()):
                raise ValueError(f'checkpoint {label} state keys do not match model')
            for key, ref in current.items():
                val = state[key]
                if not torch.is_tensor(val):
                    raise ValueError(f'checkpoint {label}.{key} must be a tensor')
                if tuple(val.shape) != tuple(ref.shape):
                    raise ValueError(
                        f'checkpoint {label}.{key} shape {tuple(val.shape)} '
                        f'does not match model shape {tuple(ref.shape)}')
            validate_state_dict_finite(state, f'checkpoint {label} state')
        if any(k in checkpoint for k in ('value_norm_mean', 'value_norm_std')):
            if not all(k in checkpoint for k in ('value_norm_mean', 'value_norm_std')):
                raise ValueError('checkpoint has incomplete value_norm fields')
        if any(k in checkpoint for k in ('reward_rms_mean', 'reward_rms_var')):
            if not all(k in checkpoint for k in ('reward_rms_mean', 'reward_rms_var')):
                raise ValueError('checkpoint has incomplete reward_rms fields')
        if not weights_only:
            if any(k in checkpoint for k in
                   ('value_norm_mean', 'value_norm_std')):
                for key in ('value_norm_mean', 'value_norm_std',
                            'reward_rms_mean', 'reward_rms_var'):
                    if key not in checkpoint:
                        continue
                    try:
                        val = float(checkpoint[key])
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f'{key} must be numeric') from exc
                    if not np.isfinite(val):
                        raise ValueError(f'{key} must be finite')
            if 'training_step' in checkpoint:
                try:
                    int(checkpoint['training_step'])
                except (TypeError, ValueError) as exc:
                    raise ValueError('training_step must be an integer') from exc
            for key in ('value_norm_count', 'reward_rms_count'):
                if key in checkpoint:
                    try:
                        int(checkpoint[key])
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f'{key} must be an integer') from exc
            if 'optimizer_state_dict' in checkpoint:
                validate_adam_state_dict(
                    checkpoint['optimizer_state_dict'], self.optimizer,
                    list(self.policy.parameters()) + list(self.value.parameters()),
                    'optimizer_state_dict')
            if 'np_rng_state' in checkpoint:
                validate_np_rng_state(checkpoint['np_rng_state'], 'np_rng_state')
            if 'py_rng_state' in checkpoint:
                validate_py_rng_state(checkpoint['py_rng_state'], 'py_rng_state')
            if 'torch_rng_state' in checkpoint:
                validate_torch_rng_state(
                    checkpoint['torch_rng_state'], 'torch_rng_state')
            rng_device = checkpoint.get('torch_rng_device')
            if rng_device is not None and rng_device not in ('cpu', 'cuda'):
                raise ValueError('checkpoint torch_rng_device invalid')
            if 'torch_cuda_rng_state' in checkpoint:
                if self.device.type == 'cuda':
                    validate_cuda_rng_state(
                        checkpoint['torch_cuda_rng_state'], self.device,
                        'torch_cuda_rng_state')
                else:
                    st = checkpoint['torch_cuda_rng_state']
                    if not torch.is_tensor(st) or \
                            st.detach().cpu().dtype != torch.uint8 or \
                            st.detach().cpu().ndim != 1:
                        raise ValueError(
                            'torch_cuda_rng_state must be a 1-D uint8 tensor')
            if require_complete:
                required = (
                    'optimizer_state_dict', 'training_step', 'value_norm_mean',
                    'value_norm_std', 'value_norm_count', 'reward_rms_mean',
                    'reward_rms_var', 'reward_rms_count', 'np_rng_state',
                    'py_rng_state', 'torch_rng_state',
                )
                missing = [k for k in required if k not in checkpoint]
                if missing:
                    raise ValueError(f'complete checkpoint missing fields: {missing}')
                if self.device.type == 'cuda' and rng_device == 'cuda' and \
                        'torch_cuda_rng_state' not in checkpoint:
                    raise ValueError(
                        'complete CUDA checkpoint missing torch_cuda_rng_state')

    def _restore_checkpoint(self, checkpoint: dict, *,
                            weights_only: bool = False,
                            require_complete: bool = False,
                            require_signature: bool = False) -> None:
        import random as _random
        self._validate_checkpoint(
            checkpoint, weights_only=weights_only,
            require_complete=require_complete,
            require_signature=require_signature)
        self.policy.load_state_dict(checkpoint['policy_state_dict'])
        self.value.load_state_dict(checkpoint['value_state_dict'])
        if weights_only:
            self.training_step = 0
            return
        # weights_only 续训时不含优化器状态（见 BaseRLAgent._WEIGHTS_ONLY_STRIP）
        if 'optimizer_state_dict' in checkpoint:
            self.optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
        self.training_step = int(checkpoint.get('training_step', 0))
        if 'value_norm_mean' in checkpoint:
            self.value_norm.mean = checkpoint['value_norm_mean']
            self.value_norm.std = checkpoint['value_norm_std']
            self.value_norm.count = checkpoint.get('value_norm_count', 0)
        if 'reward_rms_mean' in checkpoint:
            self.reward_rms.mean = checkpoint['reward_rms_mean']
            self.reward_rms.var = checkpoint['reward_rms_var']
            self.reward_rms.count = checkpoint.get('reward_rms_count', 0)
        # RNG 状态恢复（旧版 checkpoint 无此键 → 跳过，保持 set_seed 后的状态）
        if 'np_rng_state' in checkpoint:
            np.random.set_state(validate_np_rng_state(
                checkpoint['np_rng_state'], 'np_rng_state'))
        if 'py_rng_state' in checkpoint:
            _random.setstate(validate_py_rng_state(
                checkpoint['py_rng_state'], 'py_rng_state'))
        if 'torch_rng_state' in checkpoint:
            # torch.load(map_location=device) 会把该 ByteTensor 也搬到 GPU，
            # 而 set_rng_state 只接受 CPU ByteTensor → 统一写入 CPU 克隆。
            st = validate_torch_rng_state(
                checkpoint['torch_rng_state'], 'torch_rng_state')
            torch.set_rng_state(st)
        if 'torch_cuda_rng_state' in checkpoint and self.device.type == 'cuda':
            st = validate_cuda_rng_state(
                checkpoint['torch_cuda_rng_state'], self.device,
                'torch_cuda_rng_state')
            torch.cuda.set_rng_state(st, self.device)
