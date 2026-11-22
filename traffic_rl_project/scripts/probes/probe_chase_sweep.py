"""ADR-091 零机时整程探针：扫描追距通道 chase 强弱对 (列距, 车钩超限) 的交换曲线。

**要回答的问题**（第13投 §19.80 留下的唯一可操作杠杆）
    ed_ab 路线列距 25 m 稳固，但车钩超限 20693/20397 全超路线内锚，
    且超限逐列 `[0, 8131, 12562]` —— 头列恒 0、全在中尾列。
    §19.79 源码核实：追距通道 `v_min_adj`（follower 落后时抬高缓解门去缩距）
    只在 loco_ed_ab 路径生效；chase 过强 ⇒ 后列持续追及 ⇒ 压缩波擦车钩线。
    本探针把 chase 的两个参数（幅度 delta / 死区 deadband）做成可配键后，
    用**回传的 ep2 ckpt** 跑整程，扫描几档，看 viol 是否随 chase 减弱而下降、
    列距是否仍能守住 ~25 m 量级。

**口径与近似**
    · 用本地机、ep2 ckpt（确定性策略），**同机同参内部对比** ⇒ 比例/方向可用；
    · 本地绝对量级不可搬到云端（§19.49 跨机漂移）⇒ **只作方向筛选、不作判据**；
    · 每档一次整程（31500 步）⇒ 属长跑，须用 schtasks 独立进程树启动（红线 2）；
    · **不产出任何峰值/安全判据**。

用法（conda env traffic_rl，项目根）：
    python scripts/probes/probe_chase_sweep.py \
        --checkpoint outputs/checkpoints/formation_10kt_1plus108/w7edab_20261122_cloud/mappo_fleet_ep2_dec_ad2_cp_seed0.pt \
        --experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab.yaml
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# 第一组（§19.81 已跑完）：只改 chase 强度 —— 结论 = 二值交换，无甜点。
# 第二组（ADR-091 续）：**换收敛载体** —— 关 follower chase（不压缩车钩），
#   改靠 leader 迁就压速去等后列（车钩受拉，MT-2 拉钩限值高于压钩）⇒
#   验证 §19.7.2 "几何收敛靠 leader 让、不靠 follower 追" 能否拿到
#   "小列距 + 低 viol" 的组合。leader_tail_offset ≤0 ⇒ 领航压速收敛。
CANDIDATES = [
    {"name": "baseline", "lean_chase_delta_mps": 0.8, "lean_chase_deadband_m": 25.0,
     "leader_tail_offset_mps": 5.0, "follower_chase_offset_mps": 5.0},
    {"name": "chase_off_lead5", "lean_chase_delta_mps": 0.0, "lean_chase_deadband_m": 1e9,
     "leader_tail_offset_mps": 5.0, "follower_chase_offset_mps": 5.0},
    {"name": "lead2_chaseoff", "lean_chase_delta_mps": 0.0, "lean_chase_deadband_m": 1e9,
     "leader_tail_offset_mps": 2.0, "follower_chase_offset_mps": 2.0},
    {"name": "lead0_chaseoff", "lean_chase_delta_mps": 0.0, "lean_chase_deadband_m": 1e9,
     "leader_tail_offset_mps": 0.0, "follower_chase_offset_mps": 0.0},
    {"name": "leadneg_chaseoff", "lean_chase_delta_mps": 0.0, "lean_chase_deadband_m": 1e9,
     "leader_tail_offset_mps": -1.0, "follower_chase_offset_mps": 0.0},
]


def run_one(cfg0, ckpt, dec_int, max_steps, cand):
    """跑一档整程，返回该档的 (gap, viol, peak, 逐列viol)。"""
    from src.evaluation.evaluate_decompose import probe_critic_mode  # noqa: F401
    from src.environments.train_fleet_env import TrainFleetEnv
    from src.algorithms.mappo_agent import MAPPOAgent

    cfg = dict(cfg0)
    cfg["lean_chase_delta_mps"] = cand["lean_chase_delta_mps"]
    cfg["lean_chase_deadband_m"] = cand["lean_chase_deadband_m"]
    cfg["leader_tail_offset_mps"] = cand["leader_tail_offset_mps"]
    cfg["follower_chase_offset_mps"] = cand["follower_chase_offset_mps"]
    env = TrainFleetEnv(cfg)
    a = MAPPOAgent(num_drones=env.num_agents, obs_per_drone=env.obs_dim,
                   act_per_drone=env.act_dim, device="cpu",
                   critic=probe_critic_mode(str(ROOT / ckpt)),
                   decision_interval=dec_int,
                   physics_dt=float(getattr(env, "dt", 0.1)))
    a.load(str(ROOT / ckpt))
    env.reset(options={"speed": 60.0 / 3.6})
    gaps, acts, band_hits = [], None, 0
    v_lo, v_hi = float(env.v_min), float(env.v_max)
    for i in range(max_steps):
        if acts is None or i % dec_int == 0:
            flat = env._get_obs_decomposed().flatten().astype("float32")
            x, _ = a.select_actions(flat, deterministic=True)
            acts = x.reshape(env.num_agents, env.act_dim)
        _o, _r, term, trunc, info = env.step(acts)
        g = info.get("gap_err_mean")
        if g is not None:
            gaps.append(abs(float(g)))
        v0 = float(env.trains[0].dynamics.vel[0])
        if v_lo <= v0 <= v_hi:
            band_hits += 1
        if term or trunc:
            break
    viol = int(round(float(env._coupler_limit_violations)))
    peak = float(env._peak_coupler_n) / 1000.0
    # band：leader 压速可能掉出绝对速度带（§19.7.3 已警示）⇒ 必须一并看
    band = band_hits / max(len(gaps), 1)
    return {
        "name": cand["name"],
        "params": {k: cand[k] for k in (
            "lean_chase_delta_mps", "lean_chase_deadband_m",
            "leader_tail_offset_mps", "follower_chase_offset_mps")},
        "steps": len(gaps),
        "gap_mean_abs_m": (sum(gaps) / len(gaps)) if gaps else None,
        "viol": viol,
        "peak_coupler_kN": round(peak, 2),
        "band_rate": band,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", default=("configs/experiments/"
                                             "formation_ed_ab_3train_1plus108_w7edab.yaml"))
    ap.add_argument("--checkpoint", default=("outputs/checkpoints/formation_10kt_1plus108/"
                                             "w7edab_20261122_cloud/"
                                             "mappo_fleet_ep2_dec_ad2_cp_seed0.pt"))
    ap.add_argument("--max-steps", type=int, default=31500)
    ap.add_argument("--decision-interval", type=int, default=10)
    ap.add_argument("--grade", default="shuozhou_ningwuxi_beidaniu_49km")
    ap.add_argument("--only", default="", help="只跑指定 name（逗号分隔），用于分批")
    ap.add_argument("--out", default=str(ROOT / "outputs/logs/adr091_chase_sweep"
                                         / "chase_sweep.json"))
    args = ap.parse_args()

    from src.trainer.config_schema import parse_experiment_yaml
    cfg = dict(parse_experiment_yaml(ROOT / args.experiment).env_cfg)
    cfg["grade_profile"] = args.grade
    cfg["max_steps"] = args.max_steps
    cfg["eval_mode"] = True

    cands = CANDIDATES
    if args.only:
        names = set(args.only.split(","))
        cands = [c for c in CANDIDATES if c["name"] in names]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    results = []
    for c in cands:
        t0 = time.time()
        r = run_one(cfg, args.checkpoint, args.decision_interval, args.max_steps, c)
        r["wall_s"] = round(time.time() - t0, 1)
        results.append(r)
        print(f"[chase] {c['name']:<12} gap={r['gap_mean_abs_m']:.1f}m "
              f"viol={r['viol']:>6} peak={r['peak_coupler_kN']:.1f}kN "
              f"wall={r['wall_s']}s", flush=True)
        # 增量落盘，长跑中断也有部分结果
        out_path.write_text(json.dumps({
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "checkpoint": args.checkpoint,
            "experiment": args.experiment,
            "note": "本地机同机同参方向筛选；绝对量级不可搬云端（§19.49）；不产出峰值/安全判据（红线5）",
            "results": results,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
