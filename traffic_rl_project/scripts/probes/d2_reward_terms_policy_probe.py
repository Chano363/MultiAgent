"""D2 探针：实际策略整程逐分量奖励（ADR-116 更正后）。

与 D2b 的区别：不强制残差，按 ckpt 的确定性策略走全程；用于比较 BC 与
不同训练 seed 的奖励分量结构，判断"回报下降/上升"来自哪些分量。

用法：
    python scripts/probes/d2_reward_terms_policy_probe.py \
        --checkpoint .../bc_warmstart.pt --experiment ... --max_steps 31500 \
        --out outputs/results/diag_20261214/d2_terms_bc.json
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.algorithms.mappo_agent import MAPPOAgent  # noqa: E402
from src.evaluation.evaluate_decompose import make_env, probe_critic_mode  # noqa: E402


def build_env_args(ns):
    from src.trainer.config_schema import parse_experiment_yaml
    a = argparse.Namespace()
    a.num_trains = ns.num_trains
    a.experiment = ns.experiment
    a.grade = parse_experiment_yaml(ns.experiment).env_cfg.get('grade_profile')
    a.max_steps = ns.max_steps
    a.target_speed = None
    a.formation_relative_speed_obs = False
    a.mask_lever = 'none'
    a.hetero = False
    a.hetero_seed = 0
    a.ed_lower_clip = 0.0
    a.record_ed_audit = False
    a.init_speed_kmh = ns.init_speed_kmh
    a.random_init_speed = False
    a.decision_interval = ns.decision_interval
    return a


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--checkpoint', required=True)
    ap.add_argument('--experiment', required=True)
    ap.add_argument('--max_steps', type=int, default=31500)
    ap.add_argument('--decision_interval', type=int, default=10)
    ap.add_argument('--init_speed_kmh', type=float, default=60.0)
    ap.add_argument('--num_trains', type=int, default=3)
    ap.add_argument('--out', required=True)
    ns = ap.parse_args()

    torch.manual_seed(0)
    np.random.seed(0)
    env = make_env('decompose', build_env_args(ns))
    agent = MAPPOAgent(
        num_drones=env.num_agents, obs_per_drone=env.obs_dim,
        act_per_drone=env.act_dim, device='cpu',
        critic=probe_critic_mode(ns.checkpoint),
        decision_interval=ns.decision_interval,
        physics_dt=float(getattr(env, 'dt', 0.1)),
    )
    agent.load(ns.checkpoint)

    obs, _ = env.reset(options={'speed': ns.init_speed_kmh / 3.6})
    n_agents, act_dim = env.num_agents, env.act_dim
    di = ns.decision_interval
    acc = {}
    gap_errs = []
    act = None
    rews = []
    step = 0
    while step < ns.max_steps:
        if step % di == 0:
            flat = env._get_obs_decomposed().flatten()
            act, _ = agent.select_actions(flat, deterministic=True)
            act = act.reshape(n_agents, act_dim)
        obs, r, term, trunc, info = env.step(act)
        step += 1
        rews.append(float(r))
        terms = getattr(env, '_last_reward_terms', None) or {}
        for k, v in terms.items():
            v = float(np.mean(v)) if np.ndim(v) else float(v)
            acc.setdefault(k, []).append(v)
        ge = info.get('gap_err_mean')
        if ge is not None:
            gap_errs.append(abs(float(ge)))
        if term or trunc:
            break

    out = {
        'checkpoint': str(ns.checkpoint),
        'experiment': str(ns.experiment),
        'max_steps': ns.max_steps,
        'steps_done': step,
        'gap_err_mean_abs_m': float(np.mean(gap_errs)) if gap_errs else None,
        'reward_sum': float(np.sum(rews)),
        'terms_per_step': {k: float(np.mean(v)) for k, v in acc.items()},
        'terms_sum': {k: float(np.sum(v)) for k, v in acc.items()},
    }
    p = Path(ns.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding='utf8')
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
