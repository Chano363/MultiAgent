"""统一训练框架：Registry —— 算法/环境/交互 构建注册表。

集中 import + 按 ExperimentConfig 构建 (env, agents, interaction)，
避免各脚本四处散落 import；后续新算法/环境只需 register 一项。
"""
import numpy as np

from src.environments.train_env import TrainFormationEnv
from src.environments.train_fleet_env import TrainFleetEnv
from src.algorithms.mappo_agent import MAPPOAgent
from src.algorithms.dqn_agent import DQNAgent
from src.algorithms.coor_dqn_agent import CoorDQNAgent

from src.trainer.interaction import (
    MappoSingleInteraction, MappoFleetInteraction,
    DqnSingleInteraction, CoorDqnFleetInteraction,
)


def _build_env(cfg):
    if cfg.env_type == 'single':
        return TrainFormationEnv(cfg.env_cfg)
    if cfg.env_type == 'fleet':
        return TrainFleetEnv(cfg.env_cfg)
    raise KeyError(f"[registry] 未支持 env_type: {cfg.env_type}")


def _build_agents(env, cfg, device):
    p = dict(cfg.algo_params or {})
    # 【COVER】agent 侧控制器开关强制与 env 对齐（以 env_cfg.cover_enabled 为唯一真源），
    # 防"agent 调权但 env 不记信号 / env 记信号但 agent 不调"的静默不一致。
    # 用户只需在 env_cfg 写 cover_enabled + cover_* 参数；algo_params 同名键被覆盖。
    _cover = bool(getattr(env, 'cover_enabled', False))
    p['cover_enabled'] = _cover
    if _cover:
        p.setdefault('cover_target_cov', 0.0)
        p.setdefault('cover_up_factor', 1.05)
        p.setdefault('cover_weight_max', 4.0)
    if cfg.algorithm == 'mappo':
        # 【ADR-021 方向 B】decision_interval 透传进 agent，供其计算有效信用视界（秒）。
        # 视界换算须 (原始步数 × dt)：dt 从 env 注入（环境物理步长，默认 0.1 s）。
        di = int(getattr(cfg, 'decision_interval', 1) or 1)
        dt = float(getattr(env, 'dt', 0.1))
        if cfg.interaction == 'mappo_single':
            params = dict(num_drones=1, obs_per_drone=4, act_per_drone=1,
                          learning_rate=5e-5, decision_interval=di, physics_dt=dt)
            params.update(p)
            return MAPPOAgent(device=device, **params)
        # mappo_fleet / decompose
        act_dim = int(getattr(env, 'act_dim', 1))
        od = int(getattr(env, 'obs_dim', 11))
        # agent 数：decompose 模式 = 每列机车总和（num_agents），否则 = 列车数（num_trains）
        nt = int(getattr(env, 'num_agents', 0)) or int(getattr(env, 'num_trains', cfg.num_trains))
        params = dict(num_drones=nt, obs_per_drone=od, act_per_drone=act_dim,
                      learning_rate=3e-4, decision_interval=di, physics_dt=dt)
        _ab_mode = getattr(env, 'ab_request_mode', None)
        if _ab_mode is not None:
            if 'ab_request_mode' in p and p['ab_request_mode'] != _ab_mode:
                raise ValueError(
                    f"algo_params.ab_request_mode={p['ab_request_mode']!r} conflicts "
                    f"with env ab_request_mode={_ab_mode!r}")
            p['ab_request_mode'] = _ab_mode
        # fast_learning_rate / fast_entropy_coef are dual-rate-only parameters;
        # never pass them to MAPPOAgent (which has no such constructor args).
        # fast_entropy_coef defaults to slow entropy_coef for zero regression;
        # only the fast agent receives it.
        _fast_learning_rate = p.get('fast_learning_rate', None)
        _slow_params = {k: v for k, v in p.items()
                        if k not in ('fast_learning_rate', 'fast_entropy_coef')}
        params.update(_slow_params)
        fast_lr = (_fast_learning_rate if _fast_learning_rate is not None
                   else p.get('learning_rate', 3e-4))
        slow = MAPPOAgent(device=device, **params)
        if getattr(env, 'follower_chase_fast_policy', False):
            from src.algorithms.fast_chase_agent import (
                FastChaseAgent, derive_fast_discounts,
            )
            from src.trainer.dual_rate import DualRateFleetAgent
            supply = str(getattr(env, 'follower_chase_fast_supply', 'learned'))
            if supply == 'learned':
                disc = derive_fast_discounts(
                    float(slow.gamma), float(slow.gae_lambda), int(di),
                    float(dt), fast_dt=float(getattr(env, 'dt', dt)))
                _fast_entropy = p.get('fast_entropy_coef', None)
                if _fast_entropy is None:
                    _fast_entropy = p.get('entropy_coef', 0.005)
                if isinstance(_fast_entropy, (bool, np.bool_)) or not isinstance(
                        _fast_entropy, (int, float, np.integer, np.floating)):
                    raise ValueError(
                        'algo_params.fast_entropy_coef must be numeric, '
                        f'got {_fast_entropy!r}')
                _fast_entropy = float(_fast_entropy)
                if not np.isfinite(_fast_entropy) or _fast_entropy < 0.0:
                    raise ValueError(
                        'algo_params.fast_entropy_coef must be finite and >= 0, '
                        f'got {p.get("fast_entropy_coef")!r}')
                fast = FastChaseAgent(
                    num_followers=int(getattr(env, 'num_trains', 2)) - 1,
                    obs_dim=8, v_min=float(env.v_min), v_max=float(env.v_max),
                    gamma=float(disc['fast_gamma']),
                    gae_lambda=float(disc['fast_gae_lambda']),
                    learning_rate=float(fast_lr),
                    epochs=int(p.get('epochs', 10)),
                    batch_size=int(p.get('batch_size', 128)),
                    clip_epsilon=float(p.get('clip_epsilon', 0.15)),
                    entropy_coef=_fast_entropy,
                    value_coef=float(p.get('value_coef', 0.5)),
                    max_grad_norm=float(p.get('max_grad_norm', 0.5)),
                    device=device, decision_interval=1, physics_dt=float(dt),
                    rng_seed=int(getattr(cfg, 'seed', 0) or 0) + 1000003)
                if bool(getattr(cfg, 'probe_online_diag', False)):
                    fast._probe_capture = True
            else:
                fast = None
            return DualRateFleetAgent(slow, fast, supply=supply)
        return slow
    if cfg.algorithm == 'dqn':
        params = dict(obs_dim=4, num_actions=4)
        params.update(p)
        return DQNAgent(device=device, **params)
    if cfg.algorithm == 'coor_dqn':
        od = int(getattr(env, 'obs_dim', 11))
        nt = int(getattr(env, 'num_trains', cfg.num_trains))
        params = dict(obs_dim=od)
        params.update(p)
        return [CoorDQNAgent(device=device, **params) for _ in range(nt)]
    raise KeyError(f"[registry] 未支持 algorithm: {cfg.algorithm}")


def _build_interaction(env, agents, cfg):
    # agent 数：decompose 模式 = 每列机车总和（num_agents），否则 = 列车数（num_trains）
    nt = int(getattr(env, 'num_agents', 0)) or int(getattr(env, 'num_trains', cfg.num_trains))
    if cfg.interaction == 'mappo_single':
        return MappoSingleInteraction(agents, env, num_vehicles=env.num_vehicles,
                                      action_kind=cfg.action)
    if cfg.interaction == 'mappo_fleet':
        act_dim = int(getattr(env, 'act_dim', 1))
        if getattr(env, 'follower_chase_fast_policy', False):
            from src.trainer.dual_rate import DualRateFleetInteraction
            return DualRateFleetInteraction(
                agents, env, num_agents=nt, act_dim=act_dim,
                decision_interval=cfg.decision_interval,
                probe_online_diag=bool(
                    getattr(cfg, 'probe_online_diag', False)))
        return MappoFleetInteraction(
            agents, env, num_agents=nt, act_dim=act_dim,
            decision_interval=cfg.decision_interval,
            ab_request_mode=getattr(env, 'ab_request_mode', 'continuous'))
    if cfg.interaction == 'dqn_single':
        return DqnSingleInteraction(agents, num_vehicles=env.num_vehicles)
    if cfg.interaction == 'coor_dqn_fleet':
        return CoorDqnFleetInteraction(agents, env, num_trains=nt)
    raise KeyError(f"[registry] 未支持 interaction: {cfg.interaction}")


class Registry:
    """统一构建入口。"""

    @staticmethod
    def build(cfg, device: str):
        env = _build_env(cfg)
        agents = _build_agents(env, cfg, device)
        inter = _build_interaction(env, agents, cfg)
        return env, agents, inter