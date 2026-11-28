#!/usr/bin/env python3
"""第 13 投 **多集过门判决器**（替代"单集读数过门"，诊断 §19.78 / ADR-088）。

**为什么要有这个脚本**（§19.77 的第三条待做）
    第 12 投的终局判决（ADR-087）暴露：同协议、同配置、**只换集号**的读数本身就会大幅摆动
    （评估态列距极差带：云端口径 54.3% / 本地官方口径 n=7 为 78.5%；超限步 152%）
    ⇒ **单集快评读数不能当判据** ⇒ 下一投的过门判据**必须改为多集**。

    旧判决器 `judge_window_ab.py` 回答的是"A 与 B 的**配对差**方向与幅度"（诊断用），
    它**不**回答"这个窗口能不能过门" ⇒ 两者分工不同，本脚本是**过门**的那一个。

**判决规则（前置写死，数据到手后不得改）**

**判决规则（前置写死，数据到手后不得改）**

- **G0 配对集数 ≥ 3**（`MIN_PAIRED_EPS = 3`）；少于 3 对 ⇒ `INSUFFICIENT_PAIRS`，
  **不得过门**。依据：2 对集时方向可反号（§19.76 实测 ep2 +24.8% / ep4 −34.1%），
  均值会把反号压成一个确定结论。
- **G1 逐集方向一致**：**可区分集**（效应量超过测量地板的集）的 Δ(列距) 同号；
  否则 `UNSTABLE_DIRECTION`（沿用 §19.74 补记的分支）。
  ⚠️ 方向只对"可区分集"判：低于地板的集其正负号是噪声，不是方向。
- **G2 逐集绝对判据**：每集三条同时成立 —— 列距 ≤ `GAP_TARGET_MAX=130 m`、
  峰值不劣于对照（`PEAK_NOT_WORSE_TOL=2%`）、超限步 ≤ `VIOL_CAP=5143`。
- **G3 逐集通过比例 ≥ 75%**：至少 `ceil(0.75·N)` 个配对集同时满足 G2

⚠️ **判据效力边界（读本脚本前必看，防把废止阈值当现行判据）**：
    - `VIOL_CAP=5143` / `GAP_TARGET_MAX=130` 是**第 12 投（ADR-085/087）的前置写死值**，
      保留为默认值仅为第 12 投历史回放的追溯一致性，**不是现行通用判据**。
    - 对 **ed_ab 路线（第 13 投起，ADR-089 R3-fixed）**：`viol` 上限已改为路线内锚
      **19384**（`--viol-cap 19384`），5143 跨 schema 搬运已被 ADR-089 决策一否决；
      `gap≤130 m` 仅作**路线内窗口护栏**仍有效。
    - `gap≤130 m` 作为**跨口径主表准入硬门**（拿它比 MPC 固定 1424.7 参照、据此判"主表无解"）
      已被 **ADR-093 决策二废止**（自造高门槛），不得再用它判主表红灯。
    - 现行判定以命令行覆盖参数为准（见下方 `--viol-cap` 与输出 `viol_cap_source`）。
  ⇒ `PASS_MULTI`；否则 `FAIL_MULTI`。
- **G4 配对效应量超过测量地板**：配对相对差的**中位数**绝对值 > `GAP_NOISE_TOL=5%`
  （1 ULP 实测漂移 1.69% 的 ~3 倍，§19.59 口径）；否则判"无可区分差异"。

**为什么 G4 用"配对差"而不是"集间带"作分母**（口径澄清，防误引）
    · 配对差 A_i − B_i 是**同机、同 seed、同协议、只差干预**的量；第 12 投实测**对照侧逐位复现基线**
      ⇒ 配对差在测量上**没有噪声地板**（不是 0.5% 那种），它的地板是**浮点噪声**（1.69%）
      ⇒ G4 的 5% 门槛沿用 §19.59，是**测量地板**，成立。
    · 而"同协议集间波动带"（54–78%）衡量的是**跨集号的读数摆动** ⇒ 它的作用是
      **禁止用单集读数做判断**（G0/G1/G3），**不是**配对差的分母。
      ⚠️ 两者混用会把"配对差 30% < 集间带 54% ⇒ 不显著"这种**错误**结论写出来
      （配对已消掉集号主效应）。本脚本在输出里**分别列出**两者，不做相除。
    · 集间带在本脚本中**就地重算**：用**对照侧自身各集**（同机、同协议、零差异）
      ⇒ 口径与 §19.77 的定义完全一致，且不跨机、不混口径。

**证据边界**
    · 只做**同机同协议**的 A/B 比较 ⇒ 跨机读数不得参与（§19.42 / 规则第 1 条）；
    · 本脚本**不产出任何峰值/安全判据**，只输出窗口的**过门/不过门**结论与归因；
    · 集间带按极差估计 ⇒ 点少时偏大 ⇒ **量级估计**，不是置信区间；
    · 读数不得直接当论文口径（红线 5：须同 ckpt 同 seed 复跑 20 集、peak 逐位相同）。
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import re
import statistics
from pathlib import Path

# ---------------------------------------------------------------- 前置写死的阈值
MIN_PAIRED_EPS = 3           # G0
GAP_TARGET_MAX = 130.0       # G2：列距均值绝对上限（m）【仅路线内护栏有效；作跨口径主表硬门已由 ADR-093 决策二废止】
PEAK_NOT_WORSE_TOL = 0.02    # G2：峰值容差 2%
VIOL_CAP = 5143.0            # G2：车钩超限步上限【第12投历史回放默认值；ed_ab 路线已由 ADR-089 改为 19384，用 --viol-cap 覆盖】
GAP_NOISE_TOL = 0.05         # G4：配对效应的测量地板（1 ULP 漂移 1.69% 的 ~3 倍）
PASS_EPISODE_FRACTION = 0.75  # G3：逐集通过比例下限

# 复用的单集读数解析（与 judge_window_ab.py 同口径）
from judge_window_ab import _read_metrics  # noqa: E402


def _collect(pat: str) -> dict:
    out = {}
    for f in sorted(glob.glob(pat)):
        m = _read_metrics(f)
        if m and m.get("ep") is not None:
            out[m["ep"]] = m
    return out


def _rel_spread(vals):
    vals = [v for v in vals if isinstance(v, (int, float))]
    if len(vals) < 2:
        return None
    med = statistics.median(vals)
    if not med:
        return None
    return (max(vals) - min(vals)) / abs(med)


def _sign(v):
    if v is None:
        return 0
    return 1 if v > 0 else (-1 if v < 0 else 0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a-glob", required=True, help="干预侧评估产物 glob")
    ap.add_argument("--b-glob", required=True, help="对照侧评估产物 glob")
    ap.add_argument("--out", default=None)
    ap.add_argument("--min-pairs", type=int, default=None,
                    help="覆盖最小配对集数（默认用前置写死的 MIN_PAIRED_EPS；仅供回归测试）")
    ap.add_argument("--viol-cap", type=float, default=None,
                    help=("覆盖超限步上限（默认用前置写死的 VIOL_CAP=5143，第9投 nincr 量级）。"
                          "第 13 投定案 R3-fixed 用路线内锚 19384（ed_ab 族低列距子集历史最好，"
                          "ADR-089 / 诊断 §19.79）——跨 schema 搬 5143 会结构性判死。"))
    args = ap.parse_args()

    min_pairs = args.min_pairs if args.min_pairs is not None else MIN_PAIRED_EPS
    viol_cap = args.viol_cap if args.viol_cap is not None else VIOL_CAP

    A, B = _collect(args.a_glob), _collect(args.b_glob)
    if not A or not B:
        print(f"[judge-ms] ABORT: 需要两侧读数（A={len(A)} B={len(B)}）")
        return 2
    common = sorted(set(A) & set(B))
    if not common:
        print("[judge-ms] ABORT: 两侧无共同集号")
        return 2

    rows = []
    for ep in common:
        a, b = A[ep], B[ep]
        ga, gb = a.get("gap_mean"), b.get("gap_mean")
        pa, pb = a.get("peak_kN"), b.get("peak_kN")
        va, vb = a.get("viol"), b.get("viol")
        rel_gap = ((ga - gb) / gb) if (ga is not None and gb) else None
        rel_peak = ((pa - pb) / pb) if (pa is not None and pb) else None
        ep_pass = (
            ga is not None and ga <= GAP_TARGET_MAX
            and rel_peak is not None and rel_peak <= PEAK_NOT_WORSE_TOL
            and va is not None and va <= viol_cap
        )
        rows.append({
            "ep": ep,
            "A": a, "B": b,
            "rel_gap_mean": rel_gap,
            "rel_peak": rel_peak,
            "A_gap_target_met": ga is not None and ga <= GAP_TARGET_MAX,
            "A_peak_not_worse": rel_peak is not None and rel_peak <= PEAK_NOT_WORSE_TOL,
            "A_viol_within_cap": va is not None and va <= viol_cap,
            "episode_pass": ep_pass,
        })

    n = len(rows)
    rel_gaps = [r["rel_gap_mean"] for r in rows if r["rel_gap_mean"] is not None]
    med_rel = statistics.median(rel_gaps) if rel_gaps else None

    # ---- 方向一致性的判定必须建立在"效应量超过测量地板的集"上 ----
    #   理由：低于地板的集，其正负号是**噪声**，不是方向。
    #   若把它们也算进方向检验，纯噪声会伪装成"方向不稳定"（假警报）；
    #   若只看它们的符号一致性，真正反号的情形又会被中位数掩盖（§19.74 的原陷阱）。
    #   ⇒ 只用"可区分集"判方向，且**绝不**用中位数替代逐集方向（§19.74 补记）。
    distinguishable = [(r["ep"], r["rel_gap_mean"]) for r in rows
                       if r["rel_gap_mean"] is not None
                       and abs(r["rel_gap_mean"]) > GAP_NOISE_TOL]
    signs = {_sign(v) for _e, v in distinguishable}
    signs.discard(0)
    direction_stable = (len(signs) <= 1)
    n_pass = sum(1 for r in rows if r["episode_pass"])
    need_pass = math.ceil(PASS_EPISODE_FRACTION * n) if n else 0
    need_distinguish = math.ceil(PASS_EPISODE_FRACTION * n) if n else 0

    # ---- 集间带：就地用对照侧自身各集重算（同机同协议零差异）----
    ctrl_gaps = [B[ep].get("gap_mean") for ep in common]
    ctrl_peaks = [B[ep].get("peak_kN") for ep in common]
    ctrl_viols = [B[ep].get("viol") for ep in common]
    band = {
        "ctrl_gap_mean_rel_spread": _rel_spread(ctrl_gaps),
        "ctrl_peak_rel_spread": _rel_spread(ctrl_peaks),
        "ctrl_viol_rel_spread": _rel_spread(ctrl_viols),
        "n_eps_used": len(common),
        "source": "对照侧自身各集（同机、同协议、零差异）⇒ 与 §19.77 集间带定义一致",
    }
    _band_txt = (f"{band['ctrl_gap_mean_rel_spread']*100:.1f}%"
                 if band["ctrl_gap_mean_rel_spread"] is not None else "不可算（对照侧集数 <2）")

    # ---- 判决分支（顺序前置写死，见 docstring 的 G0–G4）----
    if n < min_pairs:
        code = "INSUFFICIENT_PAIRS"
        text = (f"配对集数 {n} < {min_pairs} ⇒ **不得过门**（单/双集读数不能当判据："
                f"同协议集间波动带达 {_band_txt}（对照侧列距），"
                f"而第 12 投实测效应量仅 ±24.8%/34.1% ⇒ 方向可反号）")
    elif not distinguishable:
        code = "NO_DISTINGUISHABLE_EFFECT"
        text = (f"{n} 个配对集里**没有任何一集**的列距差异超过测量地板 "
                f"{GAP_NOISE_TOL*100:.0f}% ⇒ **无可区分差异** ⇒ 不得过门")
    elif not direction_stable:
        code = "UNSTABLE_DIRECTION"
        text = ("可区分集的逐集方向不一致（"
                + "、".join(f"ep{e}:{v*100:+.1f}%" for e, v in distinguishable)
                + "）⇒ 中位数会把反号压成一个确定结论 ⇒ **不得过门**")
    elif len(distinguishable) < need_distinguish:
        code = "FAIL_MULTI"
        text = (f"效应量超过测量地板的集只有 {len(distinguishable)}/{n} 集"
                f"（需 ≥{need_distinguish} 集，即 {PASS_EPISODE_FRACTION*100:.0f}%）"
                f"⇒ 效应未在多数集上稳定体现 ⇒ **不得过门**")
    elif med_rel is not None and med_rel > 0:
        code = "REVERSED"
        text = (f"逐集方向一致且效应量可区分，但干预侧列距**更差**"
                f"（中位 {med_rel*100:+.1f}%）⇒ **不得过门**")
    elif n_pass < need_pass:
        code = "FAIL_MULTI"
        text = (f"效应方向正确且可区分，但逐集绝对判据只有 {n_pass}/{n} 集通过"
                f"（需 ≥{need_pass} 集，即 {PASS_EPISODE_FRACTION*100:.0f}%）⇒ **不得过门**")
    else:
        code = "PASS_MULTI"
        text = (f"通过：{n} 个配对集方向一致、效应量中位 {med_rel*100:+.1f}%（超过测量地板 "
                f"{GAP_NOISE_TOL*100:.0f}%）、其中 {n_pass}/{n} 集同时满足三条绝对判据"
                f"（列距 ≤{GAP_TARGET_MAX:.0f} m、峰值不劣 >-{PEAK_NOT_WORSE_TOL*100:.0f}%、"
                f"超限步 ≤{viol_cap:.0f}）⇒ **窗口过门**")

    result = {
        "thresholds": {
            "min_paired_eps": min_pairs,
            "gap_target_max_m": GAP_TARGET_MAX,
            "peak_not_worse_tol": PEAK_NOT_WORSE_TOL,
            "viol_cap": viol_cap,
            "viol_cap_source": ("命令行 --viol-cap（第 13 投 R3-fixed 路线内锚 19384）"
                                if args.viol_cap is not None
                                else "前置写死 VIOL_CAP=5143（第 9 投 nincr 量级）"),
            "gap_noise_tol": GAP_NOISE_TOL,
            "pass_episode_fraction": PASS_EPISODE_FRACTION,
        },
        "paired_episodes": common,
        "n_paired": n,
        "rows": rows,
        "median_rel_gap": med_rel,
        "direction_stable": direction_stable,
        "distinguishable_episodes": [{"ep": e, "rel": v} for e, v in distinguishable],
        "n_distinguishable": len(distinguishable),
        "n_distinguishable_required": need_distinguish,
        "n_episode_pass": n_pass,
        "n_episode_pass_required": need_pass,
        "inter_episode_band": band,
        "verdict": {"code": code, "text": text},
        "caveats": [
            "只做同机同协议 A/B 比较；跨机读数不得参与（§19.42）。",
            "集间带按极差估计 ⇒ 点少时偏大 ⇒ 量级估计，不是置信区间。",
            "集间带与配对效应量**不相除**：配对已消掉集号主效应（对照侧逐位复现基线）。",
            "本脚本不产出任何峰值/安全判据；读数不得直接当论文口径（红线 5）。",
        ],
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                  encoding="utf-8")

    def _pct(v):
        return f"{v*100:.1f}%" if v is not None else "不可算"

    print("[judge-ms] ==== 多集过门判决（阈值前置写死） ====")
    for r in rows:
        print(f"[judge-ms] ep{r['ep']}: A gap={r['A']['gap_mean']:.1f} "
              f"peak={r['A']['peak_kN']:.1f} viol={r['A']['viol']:.0f} | "
              f"B gap={r['B']['gap_mean']:.1f} peak={r['B']['peak_kN']:.1f} "
              f"viol={r['B']['viol']:.0f} | "
              f"Δgap={(r['rel_gap_mean'] or 0)*100:+.1f}% | "
              f"逐集三判据={'过' if r['episode_pass'] else '不过'}")
    print(f"[judge-ms] 对照侧集间带（就地重算，同机同协议）: "
          f"列距 {_pct(band['ctrl_gap_mean_rel_spread'])} / "
          f"峰值 {_pct(band['ctrl_peak_rel_spread'])} / "
          f"超限 {_pct(band['ctrl_viol_rel_spread'])}（n={band['n_eps_used']}）")
    med_txt = f"{med_rel*100:+.1f}%" if med_rel is not None else "不可算"
    print(f"[judge-ms] 配对效应量中位 = {med_txt}（测量地板 "
          f"{GAP_NOISE_TOL*100:.0f}%）| 可区分集 {len(distinguishable)}/{n}（需 {need_distinguish}）"
          f" | 逐集绝对判据通过 {n_pass}/{n}（需 {need_pass}）")
    print(f"[judge-ms] VERDICT = {code}")
    print(f"[judge-ms] {text}")
    if args.out:
        print(f"[judge-ms] wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
