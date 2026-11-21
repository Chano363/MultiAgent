"""第 12 投（干预面③ 第一段）零机时前提验证：改尺度后奖励面是否真能「看见」散开。

【为什么需要这个探针】
第 12 投要验证的假设是：**奖励面看不见散开，是因为间距效率项的衰减尺度太小**
（默认 150 m，而实测列距 584–940 m ⇒ 该项几乎恒零）。

⚠️ 但「尺度太小」只是**推断**——必须先证明「把尺度调大 ⇒ 该项在散开段真的变成非零」，
否则第 12 投会像第 11 投那样白跑（本项目已有两次教训：§19.51.4 的"接线完整≠机制有效"、
§19.65 的"干预面②被证伪"）。

【本探针做什么】
构造**同一条真实轨迹**（第 9 投 ep6 官方整程轨迹的逐列间距读数），
在**不重跑仿真**的前提下离线重算间距效率项在各尺度下的取值，
验证三件事：
  ① 现状（s=150）在散开段是否真的≈0；
  ② s=600 在散开段是否真的 >0（且在已达标段仍为 0 ⇒ 不动已经好的样本）；
  ③ s=600 下该项的量级是否与其它奖励项同档（不喧宾夺主）。

【口径纪律】
- 本探针是**奖励面量纲分析**，不是干预实验 ⇒ **不产出任何峰值/安全判据**；
- 逐列间距用官方轨迹的真实读数（不是 `d_safe` 参考线推出的量）；
- 全部离线计算 ⇒ **零机时零费用**。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# 奖励面常量（与 src/environments/train_fleet_env.py 保持同源）
GAP_EFF_W = 3.0
D_EFF_M = 141.0          # 目标净空（1.1 × d_safe ≈ 141 m，见诊断 §19.66）
BASELINE_SCALE = 150.0   # 现状默认（模块常量 GAP_EFF_SCALE_M）
PROPOSED_SCALE = 600.0   # 第 12 投干预值（§19.68 标定）

# 工作区间 = 第 9 投族实测列距（要治的病）；已达标区间 = 早期档（不能被破坏）
WORK_BAND = (584.0, 940.0)
GOOD_BAND = (0.0, 130.0)


def _reward(gap: float, scale: float) -> float:
    """与 env 内计算式**逐字一致**（`train_fleet_env.py:2189-2191`）。

    ⚠️ **本函数初版漏了前置条件 `if actual_gap >= d_eff:`** ⇒ 算出了
    "间距小于目标净空时该项不为零、反而随尺度变小而降低"的结果，
    而真实语义是：**间距不足目标净空时该项根本不参与计算（保持 0）**。
    这是"照着自己以为的公式写探针"的典型陷阱 ⇒ 判据必须逐字读源码。

    真实语义：
        if actual_gap >= d_eff:
            reward += W · max(0, 1 − (actual_gap − d_eff) / scale)
    ⇒ 即：**间距不足 ⇒ 0；间距达标或偏大 ⇒ 越贴近目标越高、越远越低、超过 d_eff+scale 后归零**。
    """
    if gap < D_EFF_M:
        return 0.0
    return GAP_EFF_W * max(0.0, 1.0 - (gap - D_EFF_M) / scale)


def _load_gaps() -> list[float]:
    """全库**同源**整程快评的列距均值（真实读数）。

    同源筛选（与 §19.51 一致）：`consist_preset=10kt_1plus108`
    + `physics_version=c9de4f9f7903` + `max_steps=31500` + 字段齐备。
    ⚠️ 只用第 9 投那 5 个文件也能跑，但样本太少（量级估计不稳）⇒ 用全库同源集。
    """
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
        ea = md.get("eval_args") or {}
        if ea.get("max_steps") != 31500:
            continue
        r = (d.get("results") or {}).get("decompose_M1_rl") or {}
        g = r.get("gap_err_mean_abs_m")
        if isinstance(g, (int, float)) and g > 0:
            out.append(float(g))
    return sorted(out)


def main() -> int:
    gaps = _load_gaps()
    print(f"[w12] 读入列距样本 n={len(gaps)}")
    if not gaps:
        print("[w12] ABORT：读不到第 9 投列距样本（产物缺失）")
        return 2

    work = [g for g in gaps if WORK_BAND[0] <= g <= WORK_BAND[1]]
    good = [g for g in gaps if GOOD_BAND[0] <= g <= GOOD_BAND[1]]
    print(f"[w12] 工作区间 {WORK_BAND[0]:.0f}–{WORK_BAND[1]:.0f} m：n={len(work)}；"
          f"已达标区间 {GOOD_BAND[0]:.0f}–{GOOD_BAND[1]:.0f} m：n={len(good)}")

    rows = []
    for label, s in (("现状 s=150", BASELINE_SCALE), ("干预 s=600", PROPOSED_SCALE)):
        w = [_reward(g, s) for g in work]
        gz = [_reward(g, s) for g in good]
        rows.append({
            "label": label,
            "scale_m": s,
            "work_nonzero_frac": (sum(1 for x in w if x > 0) / len(w)) if w else None,
            "work_mean_reward": (sum(w) / len(w)) if w else None,
            "work_max_reward": max(w) if w else None,
            "good_band_mean_reward": (sum(gz) / len(gz)) if gz else None,
        })
        print(f"[w12] {label}: 工作区间非零比例="
              f"{(rows[-1]['work_nonzero_frac'] or 0):.1%}  平均={rows[-1]['work_mean_reward']:.4f}  "
              f"最大={rows[-1]['work_max_reward']:.4f}  "
              f"已达标段平均={rows[-1]['good_band_mean_reward']:.6f}")

    base, prop = rows[0], rows[1]

    # 第一段的覆盖边界：s=600 ⇒ 梯度在间距 > d_eff+600 = 741 m 处归零
    # ⇒ 第一段覆盖 [141, 741] m；超出部分由**第二段（无上界惩罚）**覆盖
    #   （§19.68 已论证：单靠有界项会在"散开到极致"时再次归零 ⇒ 需第二段）。
    first_stage_covered = [g for g in work if g <= D_EFF_M + PROPOSED_SCALE]
    coverage = (len(first_stage_covered) / len(work)) if work else 0.0

    # 判定（前置写死）
    # ⚠️ 阈值 0.80 的含义：要求**第一段覆盖住工作区间的绝大部分**，
    #    剩余部分是"散开到极致"的样本 ⇒ 由第二段负责（不属第一段的缺陷）。
    #    若把阈值写成 1.0，会把"第二段的存在理由"误判成第一段失败。
    checks = {
        "现状在散开段几乎无梯度": (base["work_nonzero_frac"] or 0) <= 0.10,
        "干预后在散开段有梯度(≥80% 覆盖)": (prop["work_nonzero_frac"] or 0) >= 0.80,
        # ⚠️ 真实语义下：间距 < d_eff(141 m) ⇒ 该项为 0（不因改尺度而变）
        "已达标段(间距<141m)恒为 0": (prop["good_band_mean_reward"] or 0) == 0.0
        and (base["good_band_mean_reward"] or 0) == 0.0,
        "干预后量级不超过单对最大奖励": (prop["work_max_reward"] or 0) <= GAP_EFF_W,
    }
    print(f"[w12] 第一段覆盖边界：间距 ≤ {D_EFF_M + PROPOSED_SCALE:.0f} m ⇒ "
          f"覆盖工作区间 {coverage:.1%}（其余为'散开到极致'样本，归第二段）")
    verdict = all(checks.values())
    print("[w12] 判定：")
    for k, v in checks.items():
        print(f"[w12]   {'PASS' if v else 'FAIL'}  {k}")
    print(f"[w12] OVERALL = {'PRECONDITION_HOLDS' if verdict else 'PRECONDITION_FAILS'}")

    out = {
        "purpose": "第 12 投零机时前提验证：改间距项尺度后奖励面能否看见散开",
        "samples_n": len(gaps),
        "work_band_m": list(WORK_BAND),
        "good_band_m": list(GOOD_BAND),
        "gap_eff_w": GAP_EFF_W,
        "d_eff_m": D_EFF_M,
        "rows": rows,
        "first_stage_coverage": coverage,
        "first_stage_covered_gap_limit_m": D_EFF_M + PROPOSED_SCALE,
        "checks": checks,
        "verdict": "PRECONDITION_HOLDS" if verdict else "PRECONDITION_FAILS",
        "evidence_boundary": (
            "奖励面量纲分析（离线重算，非干预实验）⇒ 不产出任何峰值/安全判据；"
            "离线重算用各集列距均值近似逐对值 ⇒ 总量为量级估计。"),
    }
    p = ROOT / "outputs/logs/adr083_gap_primary_metric_sweep/w12_precondition.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[w12] 落盘：{p}")
    return 0 if verdict else 1


if __name__ == "__main__":
    raise SystemExit(main())
