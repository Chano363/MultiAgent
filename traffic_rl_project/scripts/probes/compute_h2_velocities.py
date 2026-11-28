#!/usr/bin/env python3
"""H2 列间速度差汇总（2026-11-27）：三方（RL / 参照基线 / Tube MPC）同口径读数。

口径（对齐 Hu2026 双层速度误差 + 绝对量纲）：
- 相对层  e_rv_i(t) = (v_i − v_{i−1}) / (v_{i−1} + eps)   —— 对前列（Hu2026 式 6）
- 全局层  e_gv_i(t) = (v_i − v_0)   / (v_0     + eps)     —— 对领航列（Hu2026 式 7）
- 绝对层  Δv_i(t)   = |v_i − v_{i−1}| (m/s)               —— 对标 Song2026 的 0.44 m/s 口径
各层报 mean|·| / RMS / peak|·|；相对层另报 ±2% 达标带占比（Hu2026 `:1234` 口径）。

数据源：
- RL 侧  trajectory_decompose_M1_rl_ms31500_rand_h2traj_rl_ep{0..4}_r0.npz（tmp_h2_recalc.sh 采集）
- 参照侧 trajectory_decompose_M0_rule_ms31500_rand_h2traj_drule_ep{0..4}_r0.npz（同上）
- MPC 侧 outputs/results/mpc_baseline/tube_v3_mt2_20261125_recheck/trajectory.npz
  （每步 3 行按列交错；复用 compute_mpc_h1_h2.py 的行结构校验）

证据边界：
- 单集读数；跨集聚合只报中位数与逐集值，正式结论须走 ADR-088 多集判决器；
- RL/参照侧 dt=0.1 s、MPC 侧 dt=1.0 s：均值/带占比为按步等权统计（时间均匀时等价于
  时间加权），跨侧量级可比；峰值与步数型计数不可跨步长横比。
- 本脚本不改判据、不构成任何过门结论。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RESULTS = PROJECT_ROOT / "outputs/results/decompose"
MPC_DIR = PROJECT_ROOT / "outputs/results/mpc_baseline/tube_v3_mt2_20261125_recheck"
EPS = 1e-9
BAND = 0.02  # Hu2026 velocity error ±2%
N_TRAINS = 3
EPISODES = range(5)

SIDES = {
    "rl": "trajectory_decompose_M1_rl_ms31500_rand_h2traj_rl_ep{ep}_r0.npz",
    "rule_ref": "trajectory_decompose_M0_rule_ms31500_rand_h2traj_drule_ep{ep}_r0.npz",
}


def layer_stats(err: np.ndarray) -> dict:
    """err: (steps, pairs) 有符号误差。报 mean|e| / RMS / peak|e| / ±BAND 带占比。"""
    a = np.abs(err)
    return {
        "mean_abs": float(np.mean(a)),
        "rms": float(np.sqrt(np.mean(err ** 2))),
        "peak_abs": float(np.max(a)),
        "band_ratio": float(np.mean(a <= BAND)),
    }


def episode_metrics(v_head: np.ndarray) -> dict:
    """v_head: (steps, 3)。Hu2026 双层 + 绝对层。"""
    rel = (v_head[:, 1:] - v_head[:, :-1]) / (v_head[:, :-1] + EPS)
    glob = (v_head[:, 1:] - v_head[:, 0:1]) / (v_head[:, 0:1] + EPS)
    absv = np.abs(v_head[:, 1:] - v_head[:, :-1])
    return {
        "relative": layer_stats(rel),
        "global": layer_stats(glob),
        "absolute_mps": {
            "mean": float(np.mean(absv)),
            "peak": float(np.max(absv)),
        },
    }


def load_rl_npz(path: Path) -> np.ndarray:
    z = np.load(path)
    return np.asarray(z["v_head"], dtype=float)


def load_mpc_v_head(path: Path) -> np.ndarray:
    z = np.load(path)
    t = np.asarray(z["t"], dtype=float)
    if len(t) % N_TRAINS != 0:
        raise ValueError(f"MPC 轨迹长度 {len(t)} 不能被 {N_TRAINS} 整除")
    steps = len(t) // N_TRAINS
    for k in range(N_TRAINS):
        if not np.allclose(t[k::N_TRAINS], t[::N_TRAINS]):
            raise ValueError("MPC 轨迹行交错假设不成立")
    return np.asarray(z["v_head"], dtype=float).reshape(steps, N_TRAINS)


def min_gap_air(v_head: np.ndarray, gap_air: np.ndarray | None) -> float | None:
    return None if gap_air is None else float(np.min(gap_air))


def main() -> None:
    out: dict = {"episodes": {}, "medians": {}}
    lines = ["# H2 列间速度差三方汇总（2026-11-27）", "",
             "| 侧 | 集 | 相对 mean|e| | 相对 RMS | 相对 peak | 相对±2%带占比 | "
             "全局 mean|e| | 全局 peak | Δv mean (m/s) | Δv peak (m/s) |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]

    for side, pattern in SIDES.items():
        out["episodes"][side] = {}
        for ep in EPISODES:
            path = RESULTS / pattern.format(ep=ep)
            if not path.exists():
                raise FileNotFoundError(f"缺轨迹 {path}（tmp_h2_recalc.sh 未完成或失败）")
            v = load_rl_npz(path)
            m = episode_metrics(v)
            z = np.load(path)
            m["gap_air_min_m"] = min_gap_air(v, np.asarray(z["gap_air"], dtype=float))
            m["steps"] = int(v.shape[0])
            out["episodes"][side][f"ep{ep}"] = m
            r, g, a = m["relative"], m["global"], m["absolute_mps"]
            lines.append(
                f"| {side} | ep{ep} | {r['mean_abs']:.4f} | {r['rms']:.4f} | "
                f"{r['peak_abs']:.4f} | {r['band_ratio']:.1%} | {g['mean_abs']:.4f} | "
                f"{g['peak_abs']:.4f} | {a['mean']:.4f} | {a['peak']:.4f} |")
        out["medians"][side] = {
            layer: {
                stat: float(np.median([
                    out["episodes"][side][f"ep{ep}"][layer][stat]
                    for ep in EPISODES]))
                for stat in ("mean_abs", "rms", "peak_abs", "band_ratio")
            }
            for layer in ("relative", "global")
        }

    v_mpc = load_mpc_v_head(MPC_DIR / "trajectory.npz")
    m_mpc = episode_metrics(v_mpc)
    out["episodes"]["mpc_tube_recheck"] = m_mpc
    r, g, a = m_mpc["relative"], m_mpc["global"], m_mpc["absolute_mps"]
    lines.append(
        f"| mpc | recheck | {r['mean_abs']:.4f} | {r['rms']:.4f} | {r['peak_abs']:.4f} | "
        f"{r['band_ratio']:.1%} | {g['mean_abs']:.4f} | {g['peak_abs']:.4f} | "
        f"{a['mean']:.4f} | {a['peak']:.4f} |")

    med = out["medians"]
    lines += ["", "## 中位数（跨 5 集聚合，非过门结论）", ""]
    for side in ("rl", "rule_ref"):
        mr, mg = med[side]["relative"], med[side]["global"]
        lines.append(
            f"- **{side}**：相对 mean|e| {mr['mean_abs']:.4f} / peak {mr['peak_abs']:.4f} / "
            f"±2% 带 {mr['band_ratio']:.1%}；全局 mean|e| {mg['mean_abs']:.4f}")
    lines += [
        f"- **mpc_tube_recheck**：相对 mean|e| {r['mean_abs']:.4f} / peak {r['peak_abs']:.4f} / "
        f"±2% 带 {r['band_ratio']:.1%}；全局 mean|e| {g['mean_abs']:.4f}",
        "",
        "**证据边界**：单集读数不进主表；正式对比须按 ADR-088 多集判决器过门；"
        "±2% 带口径借 Hu2026 `:1234`，其场景无长大下坡循环制动，量级差异须写场景注。",
    ]

    (RESULTS / "h2_velocity_summary_20261127.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    (RESULTS / "h2_velocity_summary_20261127.md").write_text(
        "\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
