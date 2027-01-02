"""D1 探针（修订版）：AB 学习通道逐列、逐决策审计（ADR-116 更正后）。

修正上一版三处错误：
  1. 按 `ed_audit` 行内的 `ti` 对齐到列（旧版取 aud[-1] 再广播给三列）；
  2. 充风就绪度用**该智能体自己**的 obs[11]（旧版取全队最小值）；
  3. 车钩门用**该列**断面力比值（旧版用全队峰值，且 N/kN 单位混用）。
请求按**独立决策**计数，动作保持的 10 个原始步只作同一决策的窗口。

用法（traffic_rl_project 根目录）：
    python scripts/probes/d1_ab_channel_probe.py \
        --checkpoint outputs/checkpoints/.../mappo_fleet_ep15_dec_ad2_cp_seed0.pt \
        --experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml \
        --max_steps 3000 --out outputs/results/diag_20261214/d1_ab_channel_seed0.json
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

THRESH = 0.15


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
    a.record_ed_audit = True
    a.init_speed_kmh = ns.init_speed_kmh
    a.random_init_speed = False
    a.decision_interval = ns.decision_interval
    return a


def agent_train_map(env):
    """智能体索引 → (列号, 该列内机车序号)。"""
    m = []
    for ti, tr in enumerate(env.trains):
        for k in range(len(tr.loco_indices)):
            m.append((ti, k))
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--checkpoint', required=True)
    ap.add_argument('--experiment', required=True)
    ap.add_argument('--max_steps', type=int, default=3000)
    ap.add_argument('--decision_interval', type=int, default=10)
    ap.add_argument('--init_speed_kmh', type=float, default=60.0)
    ap.add_argument('--num_trains', type=int, default=3)
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--out', required=True)
    ns = ap.parse_args()

    torch.manual_seed(ns.seed)
    np.random.seed(ns.seed)

    env = make_env('decompose', build_env_args(ns))
    agent = MAPPOAgent(
        num_drones=env.num_agents, obs_per_drone=env.obs_dim,
        act_per_drone=env.act_dim, device='cpu',
        critic=probe_critic_mode(ns.checkpoint),
        decision_interval=ns.decision_interval,
        physics_dt=float(getattr(env, 'dt', 0.1)),
    )
    agent.load(ns.checkpoint)

    n_agents, act_dim = env.num_agents, env.act_dim
    di = ns.decision_interval
    amap = agent_train_map(env)
    assert len(amap) == n_agents, (len(amap), n_agents)
    limit_n = float(getattr(env, 'coupler_force_limit_n', 1.0e6))
    suppress_ceiling = float(getattr(env, 'v_max', 75.0 / 3.6))

    obs, _ = env.reset(options={'speed': ns.init_speed_kmh / 3.6})
    mu_all, sd_all, sample_all = [], [], []
    dec_rows = []          # 每个决策一行（逐智能体列表）
    step = 0
    act = None
    dec = -1
    cur = None
    audit_mismatch = 0
    while step < ns.max_steps:
        if step % di == 0:
            flat = env._get_obs_decomposed().flatten()
            obs_mat = np.asarray(flat, dtype=np.float32).reshape(n_agents, -1)
            with torch.no_grad():
                mean, log_std = agent.policy(torch.as_tensor(obs_mat))
                std = torch.exp(log_std)
            sampled, _ = agent.select_actions(flat, deterministic=False)
            act = sampled.reshape(n_agents, act_dim)
            dec += 1
            cur = {
                'dec': dec,
                'mu': mean[:, 1].numpy().copy(),
                'sd': std[:, 1].numpy().copy(),
                'sample': act[:, 1].copy(),
                'refill': obs_mat[:, 11].copy(),
                'trl': {ti: {
                    'max_vel': float(np.max(tr.dynamics.vel)),
                    'coupler_ratio': float(np.max(np.abs(
                        tr.dynamics.coupler_interface_forces_per_vehicle()))) / limit_n,
                } for ti, tr in enumerate(env.trains)},
                'sup_req': np.zeros(n_agents, dtype=bool),
                'sup_pass': np.zeros(n_agents, dtype=bool),
                'tri_req': np.zeros(n_agents, dtype=bool),
                'tri_pass': np.zeros(n_agents, dtype=bool),
                'cause': [None] * n_agents,
            }
            dec_rows.append(cur)
            mu_all.append(mean[:, 1].numpy().copy())
            sd_all.append(std[:, 1].numpy().copy())
            sample_all.append(act[:, 1].copy())

        obs, reward, term, trunc, info = env.step(act)
        step += 1
        all_rows = info.get('ed_audit') or []
        if len(all_rows) != env.num_trains:
            audit_mismatch += 1
        rows = all_rows
        if rows and cur is not None:
            if set(int(r['ti']) for r in rows) != set(range(env.num_trains)):
                audit_mismatch += 1
            by_ti = {int(r['ti']): r for r in rows}
            for a, (ti, k) in enumerate(amap):
                r = by_ti.get(ti)
                if r is None:
                    continue
                base = float(np.atleast_1d(r['baseline_ab'])[k])
                final = float(np.atleast_1d(r['env_final_ab'])[k])
                ab = float(act[a, 1])
                sup = base < 0 and ab > THRESH
                tri = base >= 0 and ab < -THRESH
                if sup:
                    cur['sup_req'][a] = True
                    if final >= 0:
                        cur['sup_pass'][a] = True
                    elif cur['cause'][a] is None:
                        st = cur['trl'][ti]
                        if st['max_vel'] >= suppress_ceiling - 0.5:
                            cur['cause'][a] = 'suppress_speed_ceiling'
                        else:
                            cur['cause'][a] = 'suppress_hold_or_other'
                if tri:
                    cur['tri_req'][a] = True
                    if final < 0:
                        cur['tri_pass'][a] = True
                    elif cur['cause'][a] is None:
                        st = cur['trl'][ti]
                        if st['coupler_ratio'] >= 0.6:
                            cur['cause'][a] = 'coupler_veto'
                        elif cur['refill'][a] < 0.999:
                            cur['cause'][a] = 'refill_gate'
                        else:
                            cur['cause'][a] = 'safety_or_concurrency_veto'
        if term or trunc:
            break

    mu_all = np.asarray(mu_all)
    sd_all = np.asarray(sd_all)
    sample_all = np.asarray(sample_all)
    n_dec = len(dec_rows)

    def cnt(key):
        return int(sum(np.count_nonzero(r[key]) for r in dec_rows))

    causes = {}
    for r in dec_rows:
        for c in r['cause']:
            if c:
                causes[c] = causes.get(c, 0) + 1

    # 独立决策层面：该决策内任一智能体越阈 / 任一请求放行
    dec_any_over = sum(int(np.any(np.abs(r['sample']) > THRESH)) for r in dec_rows)
    dec_any_sup_req = sum(int(np.any(r['sup_req'])) for r in dec_rows)
    dec_any_sup_pass = sum(int(np.any(r['sup_pass'])) for r in dec_rows)
    dec_any_tri_req = sum(int(np.any(r['tri_req'])) for r in dec_rows)
    dec_any_tri_pass = sum(int(np.any(r['tri_pass'])) for r in dec_rows)

    out = {
        'checkpoint': str(ns.checkpoint),
        'experiment': str(ns.experiment),
        'max_steps': ns.max_steps,
        'decision_interval': di,
        'n_decisions': n_dec,
        'n_agents': n_agents,
        'threshold': THRESH,
        'mu_ab': {'mean': float(mu_all.mean()), 'absmax': float(np.abs(mu_all).max())},
        'sd_ab': {'mean': float(sd_all.mean()), 'min': float(sd_all.min()),
                  'max': float(sd_all.max())},
        'sample_ab': {'absmax': float(np.abs(sample_all).max()),
                      'n_agent_decisions_gt_thresh': int(np.count_nonzero(
                          np.abs(sample_all) > THRESH)),
                      'n_agent_decisions': int(sample_all.size)},
        'decisions_with_any_over': dec_any_over,
        'decisions_with_suppress_request': dec_any_sup_req,
        'decisions_with_suppress_pass': dec_any_sup_pass,
        'decisions_with_trigger_request': dec_any_tri_req,
        'decisions_with_trigger_pass': dec_any_tri_pass,
        'agent_decision_suppress_requests': cnt('sup_req'),
        'agent_decision_suppress_passed': cnt('sup_pass'),
        'agent_decision_trigger_requests': cnt('tri_req'),
        'agent_decision_trigger_passed': cnt('tri_pass'),
        'denial_causes': causes,
        'audit_alignment_mismatches': audit_mismatch,
    }
    p = Path(ns.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding='utf8')
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
