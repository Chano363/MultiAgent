"""第 12 投两段式奖励面：量级标定（零机时，离线重算）。

【为什么需要这个脚本】
第 12 投 = 干预面③ 两段式：
  - 第一段：有界归一（`gap_eff_scale_m`，纯配置）
  - 第二段：严重散开的**无上界**惩罚（`gap_spread_w`，新增奖励项）

⚠️ **权重不能凭感觉给**。第二段的量级必须与其它奖励项同档，否则：
  - 太小 ⇒ 散开段仍没有有效梯度（= 第一段白做）
  - 太大 ⇒ 喧宾夺主，训练被单一信号主导 ⇒ **又一次"用一个问题换另一个问题"**
    （本项目已有两次教训：§19.51.3d 的"恒零奖励项"、第 11 投的"干预面②反向"）。

【标定口径】
- 用全库**同源**整程快评的列距均值（`consist_preset` + `physics_version` +
  `max_steps=31500` 三重筛选，n=48）；
- 逐集列距均值**近似**逐对值 ⇒ 总量为**量级估计**（不是精确值）；
- 对照量级取 §19.68 的实测整程分量（speed_band −86509 / coupler_peak −43752 /
  rel_anchor +69399，除以 24953 步得单步量级）。

【输出】
`outputs/logs/adr083_gap_primary_metric_sweep/w12_two_stage_calibration.json`
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# ---- 奖励面常量（与 src/environments/train_fleet_env.py 同源）----
GAP_EFF_W = 3.0
GAP_EFF_MARGIN = 1.1
D_SAFE_M = 128.7            # d_safe（ATP 同源，ADR-068 口径）
D_EFF_M = GAP_EFF_MARGIN * D_SAFE_M   # ≈ 141.6 m
PROPOSED_SCALE = 600.0      # 第一段尺度（第 12 投干预值）

# §19.68 实测整程分量（用于量级对照）
MEASURED_TOTAL = {
    "speed_band": -86508.5,
    "rel_anchor": 69399.2,
    "coupler_peak": -43751.8,
    "gap_eff": 9490.8,
    "gap_danger": -0.0,
}
MEASURED_STEPS = 24953

# 工作区间（第 9 投族实测列距）/ 已达标区间（早期档）
WORK_BAND = (584.0, 940.0)
GOOD_BAND = (0.0, 130.0)

CANDIDATE_W = (0.1, 0.3, 0.5, 1.0, 2.0, 3.0)


def _load_gaps() -> list[float]:
    import glob

    out: list[float] = []
    for f in glob.glob(str(ROOT / "outputs/results/decompose/eval_decompose_*.json")):
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        md = d.get("metadata") or {}
        if md.get("physics_version") != "c9de4f9f7903":
            continue
        ph = ((md.get("physics") or {}).get("physics") or {})
        if ph.get("consist_preset") != "10kt_1plus108":
            continue
        if (md.get("eval_args") or {}).get("max_steps") != 31500:
            continue
        r = (d.get("results") or {}).get("decompose_M1_rl") or {}
        g = r.get("gap_err_mean_abs_m")
        if isinstance(g, (int, float)) and g > 0:
            out.append(float(g))
    return sorted(out)


def stage1(gap: float, scale: float) -> float:
    """第一段（有界归一）：env 内语义 = `if gap >= d_eff: W·max(0,1−(gap−d_eff)/scale)`。"""
    if gap < D_EFF_M:
        return 0.0
    return GAP_EFF_W * max(0.0, 1.0 - (gap - D_EFF_M) / scale)


def stage2(gap: float, thr: float, w: float) -> float:
    """第二段（无上界惩罚，线性）：env 内语义 = `-w·(gap−thr)/thr`，gap > thr 时。"""
    if w <= 0.0 or thr <= 1.0 or gap <= thr:
        return 0.0
    return -w * (gap - thr) / thr


def main() -> int:
    gaps = _load_gaps()
    print(f"[w12-cal] 同源列距样本 n={len(gaps)}")
    if not gaps:
        print("[w12-cal] ABORT：无样本")
        return 2

    thr = D_EFF_M + PROPOSED_SCALE
    work = [g for g in gaps if WORK_BAND[0] <= g <= WORK_BAND[1]]
    good = [g for g in gaps if GOOD_BAND[0] <= g <= GOOD_BAND[1]]
    far = [g for g in gaps if g > thr]
    print(f"[w12-cal] d_eff={D_EFF_M:.1f} m，第二段阈值={thr:.0f} m（第一段覆盖边界）")
    print(f"[w12-cal] 工作区间 n={len(work)}；已达标区间 n={len(good)}；"
          f"第二段覆盖区 n={len(far)}（间距 {min(far):.0f}–{max(far):.0f} m）" if far
          else "[w12-cal] 第二段覆盖区为空")

    rows = []
    for w in CANDIDATE_W:
        s1 = [stage1(g, PROPOSED_SCALE) for g in gaps]
        s2 = [stage2(g, thr, w) for g in gaps]
        worst = max((abs(x) for x in s2), default=0.0)
        far_mean = (sum(abs(x) for x in s2 if x != 0.0) / max(1, sum(1 for x in s2 if x != 0.0)))
        rows.append({
            "gap_spread_w": w,
            "max_abs_per_pair": worst,
            "covered_area_mean_abs": far_mean,
            "work_band_mean_abs_stage1": sum(stage1(g, PROPOSED_SCALE) for g in work) / max(1, len(work)),
            "good_band_mean_abs_stage2": sum(abs(stage2(g, thr, w)) for g in good) / max(1, len(good)),
            "total_abs_stage1": sum(abs(x) for x in s1),
            "total_abs_stage2": sum(abs(x) for x in s2),
        })
        print(f"[w12-cal]   W={w:<5} 单对最大罚={worst:8.3f}  覆盖区平均={far_mean:8.3f}  "
              f"已达标段第二段均值={rows[-1]['good_band_mean_abs_stage2']:.6f}")

    per_step = {k: abs(v) / MEASURED_STEPS for k, v in MEASURED_TOTAL.items()}
    print("[w12-cal] 对照单步量级：" +
          "  ".join(f"{k}={v:.3f}" for k, v in per_step.items() if v > 0))

    # 推荐：单对最大罚不超过 speed_band 单步量级的 2 倍（不喧宾夺主）
    cap = 2.0 * per_step["speed_band"]
    ok = [r for r in rows if r["max_abs_per_pair"] <= cap]
    rec = min(ok, key=lambda r: r["max_abs_per_pair"]) if ok else None
    print(f"[w12-cal] 不喧宾夺主上限（2×speed_band 单步）= {cap:.3f} ⇒ "
          f"可选 W = {[r['gap_spread_w'] for r in ok]}")

    verdict = {
        "n_samples": len(gaps),
        "d_eff_m": D_EFF_M,
        "stage1_scale_m": PROPOSED_SCALE,
        "stage2_threshold_m": thr,
        "measured_total_reference": MEASURED_TOTAL,
        "measured_steps": MEASURED_STEPS,
        "per_step_reference": per_step,
        "no_dominance_cap": cap,
        "rows": rows,
        "recommended_w": (rec["gap_spread_w"] if rec else None),
        "recommended_max_abs_per_pair": (rec["max_abs_per_pair"] if rec else None),
        "evidence_boundary": (
            "奖励面量纲标定（离线重算，同源 48 条集级读数近似逐对值）⇒ 总量为量级估计；"
            "**不产出任何峰值/安全判据**，也不能推出「改奖励就能拉回列距」"
            "（那只能由云端 A/B 窗口回答）。"),
    }
    p = (ROOT / "outputs/logs/adr083_gap_primary_metric_sweep"
         / "w12_two_stage_calibration.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(verdict, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[w12-cal] 落盘：{p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
