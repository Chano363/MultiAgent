"""从 Tube MPC 正式行轨迹复算 H1 列距误差与 H2 列间速度差。

用法（仓库 traffic_rl_project/ 下）：
    python scripts/probes/compute_mpc_h1_h2.py \
        --run-dir outputs/results/mpc_baseline/tube_v3_mt2_20261125_recheck

产物写入 --run-dir：h1_gap_table.md / h2_speeddiff_table.md / h1_h2_metrics.json。

口径说明：
- 固定参照：与 evaluate_mpc_tube.py 相同，gap_head - D_DES，先对两对取逐步骤均值，
  再对时间取 |均值| 的平均与峰值；复现值须等于 result.json 的
  gap_err_mean_abs_m / gap_err_peak_abs_m。
- 动态参照：与 TrainFleetEnv._gap_metrics 相同，gap_air - 1.1*d_safe，同样先对两对
  取逐步骤均值，再对时间取 |均值| 的平均与峰值。d_safe 用与 env 构造完全一致的
  EtcsBrakingCurve 离线重放；穿透步 lead_tail<=head 时 d_safe=0（env 语义）；
  制动无效（inf）时退回 metadata 的 d_eff_m（env 的 _fallback_d_safe 结果）。
- MPC 独立入口未接 ATP，动态口径是离线重建，不等于运行时 ATP 生效。
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from train_dynamics.etcs_braking import (  # noqa: E402
    EbdTarget,
    EtcsBrakingCurve,
    G_RAIL,
    braking_build_up_from_train,
)
from train_dynamics.grade_profile import PROFILES  # noqa: E402

N_TRAINS = 3
GAP_EFF_MARGIN = 1.1
BRAKE_WAVE_SPEED_MPS = 250.0


def load_run(run_dir: Path):
    """读取 result.json 与 trajectory.npz，并校验轨迹行结构。"""
    result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    traj = np.load(run_dir / "trajectory.npz")
    t = np.asarray(traj["t"], dtype=float)
    if len(t) % N_TRAINS != 0:
        raise ValueError(f"轨迹长度 {len(t)} 不能被 {N_TRAINS} 整除")
    steps = len(t) // N_TRAINS
    for k in range(N_TRAINS):
        if not np.allclose(t[k::N_TRAINS], t[::N_TRAINS]):
            raise ValueError("每个控制步的三行 t 不一致，行交错假设不成立")

    def matrix(key):
        return np.asarray(traj[key], dtype=float).reshape(steps, N_TRAINS)

    return result, steps, {
        key: matrix(key)
        for key in ("s_head", "v_head", "gap_lead", "gap_air_lead")
    }


def build_curve(meta: dict) -> EtcsBrakingCurve:
    """按 TrainFleetEnv 构造 EtcsBrakingCurve 的同源参数重建曲线。"""
    physics = meta["physics"]
    name = physics["grade_profile"]
    profile = PROFILES[name]()
    train_len = float(physics["train_len_m"])
    build_up = braking_build_up_from_train(train_len, BRAKE_WAVE_SPEED_MPS)
    steepest_down = min(seg.grade_permille for seg in profile.segments)
    return EtcsBrakingCurve(
        speed_profile=[(40.0 / 3.6, 0.426), (60.0 / 3.6, 0.401),
                       (80.0 / 3.6, 0.382)],
        k_dry=1.0,
        brake_build_up_s=build_up,
        assumed_accel_during_buildup=G_RAIL * abs(steepest_down) / 1000.0,
        grade_at=profile.grade_at,
    )


def dynamic_d_eff(traj: dict, curve: EtcsBrakingCurve, fallback_d_eff: float):
    """离线重放每步每对的 d_eff，并返回来源分类计数。"""
    s = traj["s_head"]
    v = traj["v_head"]
    gap_air = traj["gap_air_lead"]
    steps = s.shape[0]
    d_eff = np.zeros((steps, N_TRAINS - 1), dtype=float)
    kinds = np.zeros((steps, N_TRAINS - 1), dtype="<U11")
    for pair, i in enumerate((1, 2)):
        head = s[:, i]
        lead_tail = head + gap_air[:, i]
        for t in range(steps):
            if lead_tail[t] <= head[t]:
                d_eff[t, pair] = 0.0
                kinds[t, pair] = "penetration"
                continue
            d = curve.braking_distance(
                v[t, i], head[t],
                EbdTarget(position_m=lead_tail[t], speed_mps=v[t, i - 1],
                          kind="gap"))
            if not np.isfinite(d):
                d_eff[t, pair] = fallback_d_eff
                kinds[t, pair] = "fallback"
            else:
                d_eff[t, pair] = GAP_EFF_MARGIN * d
                kinds[t, pair] = "etcs"
    counts = {name: int(np.sum(kinds == name))
              for name in ("etcs", "fallback", "penetration")}
    return d_eff, counts


def step_abs_metrics(err: np.ndarray) -> dict:
    """先逐步骤对 pair 取均值，再对时间取 |均值| 均值与峰值。"""
    per_step = np.mean(err, axis=1)
    return {
        "mean_abs": float(np.mean(np.abs(per_step))),
        "peak_abs": float(np.max(np.abs(per_step))),
        "signed_mean": float(np.mean(per_step)),
        "pair_mean_abs": float(np.mean(np.abs(err))),
        "pair_peak_abs": float(np.max(np.abs(err))),
    }


def convergence_read(dv: np.ndarray) -> dict:
    """H2 判读：前后窗均值 + 末值，不用单点下结论。"""
    win = min(500, dv.shape[0] // 4)
    early = float(np.mean(dv[:win]))
    late = float(np.mean(dv[-win:]))
    final = [float(x) for x in dv[-1]]
    converged = bool(late < 0.5 * early and max(final) < 0.5 * early)
    return {
        "early_window_steps": win,
        "early_mean_mps": early,
        "late_mean_mps": late,
        "final_pair_mps": final,
        "verdict": ("收敛" if converged else
                    "未见单调收敛（末窗均值或末值未降到前窗的一半）"),
    }


def render_h1(m: dict, run_tag: str, script: str, counts: dict) -> str:
    fixed = m["fixed"]
    dyn = m["dynamic"]
    return f"""# H1 列距对比表 · {run_tag}

## 数据来源

- run_tag：`{run_tag}`（`result.json` + `trajectory.npz`）
- 计算脚本：`{script}`
- 轨迹：{m['steps']} 个控制步，每步 3 行按列 0/1/2 交错；两对 = (列0→列1)、(列1→列2)

## 四项必填

| 项 | 口径 | `gap_err_mean` (m) | `gap_err_peak` (m) |
|:--|:--|--:|--:|
| ① | 固定参照 `gap_head − D_DES(1424.7)` | **{fixed['mean_abs']:.6f}** | **{fixed['peak_abs']:.6f}** |
| ② | 动态参照 `gap_air − d_eff`，`d_eff = 1.1·d_safe` | **{dyn['mean_abs']:.6f}** | **{dyn['peak_abs']:.6f}** |
| ③ | 差异（动态 − 固定） | {dyn['mean_abs'] - fixed['mean_abs']:+.6f} | {dyn['peak_abs'] - fixed['peak_abs']:+.6f} |
| ④ | 参照口径说明 | 见下 | 见下 |

**① 复现校验**：与 `result.json` 的 `gap_err_mean_abs_m = {m['reported']['gap_err_mean_abs_m']}` /
`gap_err_peak_abs_m = {m['reported']['gap_err_peak_abs_m']}` 逐位比对，差
`{abs(fixed['mean_abs'] - m['reported']['gap_err_mean_abs_m']):.3e}` /
`{abs(fixed['peak_abs'] - m['reported']['gap_err_peak_abs_m']):.3e}`。

**② 动态口径实现**：`d_safe` 用与 `TrainFleetEnv` 构造完全一致的 `EtcsBrakingCurve`
（紧急减速度速度步进 + 干轨系数 + 5.184 s 建立期 + 剖面坡度分量）离线重放轨迹；
穿透步（`lead_tail ≤ head`）按 env 语义取 `d_safe = 0`；制动无效（`inf`）时退回
metadata 的 `d_eff_m = {m['fallback_d_eff']:.6f}`。来源计数：
ETCS 曲线 {counts['etcs']} / fallback {counts['fallback']} / 穿透 {counts['penetration']}（共 {m['steps'] * 2} 个样本）。
MPC 独立入口未接 ATP，此处是**离线重建的同源参照**，不代表运行时 ATP 生效。

**④ 参照口径**：固定口径对**头对头 1424.7 m**；动态口径对**净空 1.1·d_safe**（与 RL/规则侧
`TrainFleetEnv._gap_metrics` 同源）。统计口径均为「先对两对取逐步骤均值，再对时间取
|均值| 的平均/峰值」，与 `evaluate_decompose.py` 的 `gap_err_mean_abs_m` 一致。
MPC 每步 1.0 s、RL 每步 0.1 s，步数型计数不可直接横比；本表是时间加权的每步量，可比。

**判读边界**：动态口径 {dyn['mean_abs']:.1f} m 与规则基线 24.5 m、D-RL 早期档 457–495 m
不可只挑有利数引用；H1 是否成立须按 ADR-088 多集判决器过门，本表只提供 MPC 侧口径统一的读数。
"""


def render_h2(m: dict, run_tag: str, script: str) -> str:
    h2 = m["h2"]
    c = h2["convergence"]
    return f"""# H2 速度差表 · {run_tag}

## 数据来源

- run_tag：`{run_tag}`（`trajectory.npz` 的 `v_head`，{m['steps']} 个控制步 × 3 列）
- 计算脚本：`{script}`
- 定义：`d_i(t) = |v_i(t) − v_(i−1)(t)|`，i=1,2；MPC 每步 1.0 s，全程 49.6 km

| 统计量 | pair1 (列0→列1) | pair2 (列1→列2) | 两对合并 |
|:--|--:|--:|--:|
| 列间速度差均值 (m/s) | {h2['mean'][0]:.6f} | {h2['mean'][1]:.6f} | {h2['mean_all']:.6f} |
| 列间速度差峰值 (m/s) | {h2['peak'][0]:.6f} | {h2['peak'][1]:.6f} | {h2['peak_all']:.6f} |
| 列间速度差末值 (m/s) | {h2['final'][0]:.6f} | {h2['final'][1]:.6f} | — |

**收敛判读**：前 {c['early_window_steps']} 步均值 {c['early_mean_mps']:.6f} m/s，
末 {c['early_window_steps']} 步均值 {c['late_mean_mps']:.6f} m/s，末值
{c['final_pair_mps'][0]:.6f} / {c['final_pair_mps'][1]:.6f} m/s ⇒ **{c['verdict']}**。
判读规则前置写死：末窗均值与末值同时降到前窗一半以下才标「收敛」，否则只报数不贴收敛标签。

**口径与边界**：与 RL 侧同为三列队首速度、同一 49.6 km 剖面；MPC 步长为 1.0 s（RL 为
0.1 s），本表统计量均为按步等权的时间平均，可直接比较均值量级。H2 主张是否成立仍须
按 ADR-088 多集判决器过门，本表只提供 MPC 对照行读数。
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-dir",
        type=Path,
        default=(PROJECT_ROOT /
                 "outputs/results/mpc_baseline/tube_v3_mt2_20261125_recheck"),
        help="MPC 正式行目录（含 result.json 与 trajectory.npz）",
    )
    args = parser.parse_args()
    run_dir = args.run_dir.resolve()
    result, steps, traj = load_run(run_dir)
    meta = result["metadata"]
    summary = result["summary"]
    script = "scripts/probes/compute_mpc_h1_h2.py"

    d_des = float(meta["physics"]["d_des_m"])
    fallback_d_eff = float(meta["physics"]["d_eff_m"])
    fixed_err = traj["gap_lead"][:, 1:] - d_des
    if np.isnan(fixed_err).any():
        raise ValueError("gap_lead 出现意外 NaN（列0 之外）")
    fixed = step_abs_metrics(fixed_err)

    curve = build_curve(meta)
    d_eff, counts = dynamic_d_eff(traj, curve, fallback_d_eff)
    dyn_err = traj["gap_air_lead"][:, 1:] - d_eff
    dynamic = step_abs_metrics(dyn_err)

    dv = np.abs(traj["v_head"][:, 1:] - traj["v_head"][:, :-1])
    h2 = {
        "mean": [float(x) for x in np.mean(dv, axis=0)],
        "peak": [float(x) for x in np.max(dv, axis=0)],
        "final": [float(x) for x in dv[-1]],
        "mean_all": float(np.mean(dv)),
        "peak_all": float(np.max(dv)),
        "convergence": convergence_read(dv),
    }

    metrics = {
        "run_dir": str(run_dir.relative_to(PROJECT_ROOT)),
        "steps": steps,
        "reported": {
            "gap_err_mean_abs_m": summary["gap_err_mean_abs_m"],
            "gap_err_peak_abs_m": summary["gap_err_peak_abs_m"],
        },
        "fallback_d_eff": fallback_d_eff,
        "d_eff_sources": counts,
        "fixed": fixed,
        "dynamic": dynamic,
        "h2": h2,
    }
    (run_dir / "h1_h2_metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "h1_gap_table.md").write_text(
        render_h1(metrics, run_dir.name, script, counts), encoding="utf-8")
    (run_dir / "h2_speeddiff_table.md").write_text(
        render_h2(metrics, run_dir.name, script), encoding="utf-8")
    print(json.dumps({
        "fixed": fixed, "dynamic": dynamic, "d_eff_sources": counts,
        "h2_mean": h2["mean"], "h2_peak": h2["peak"],
        "verdict": h2["convergence"]["verdict"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
