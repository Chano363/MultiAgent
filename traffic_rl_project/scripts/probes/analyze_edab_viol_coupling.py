"""第 13 投前置核查（零机时零费用）：ed_ab 路线"小列距 ⇒ 高车钩超限"是否结构性。

**要回答的问题**（第 13 投 = 干预面①，回 `ed_ab` 观测方案）：

§19.60 的同机同协议对照读数是

    ed_ab_v10_ep13    gap_err_mean 25.24 m   viol 19384   peak 1273.57   band 1.000
    notchincr_w4_ep4  gap_err_mean 612.49 m  viol 2649    peak 1168.79   band 0.906

⇒ ed_ab 路线拿到了 24 倍好的列距，**代价是车钩超限步 7.3 倍**。

现行多集判据（ADR-088 / `judge_window_multiset.py`）的 G2 里有**绝对**上限
`VIOL_CAP = 5143` ⇒ **ed_ab 路线若照此判据跑，必然被判失败**（19384 ≫ 5143）。

⇒ **开窗前必须先查清**：`viol` 高是
  (a) **结构性耦合**——`ed_ab` 的动作空间（绝对 ED/AB 调制）天然导致车钩频繁擦线，
      任何该路线的策略都逃不掉 ⇒ 绝对上限判据对该路线不适用，判据须改为"相对不劣化"；
  还是
  (b) **策略性**——该读数只是那一个 ckpt 的策略选择不佳，换个策略/训练轮次就能压下去
      ⇒ 绝对上限判据照用即可，ed_ab 路线有希望同时拿到小列距 + 低超限。

**判定方法**（全部用仓内既有产物，零仿真零机时）：

把全库**同源筛选**的官方整程快评按 `observation_schema` 分层，看
**ed_ab 族内部** `viol` 的分布与 `gap_err_mean` 的关系：
  - 若 ed_ab 族**所有**读数的 viol 都在同一高位（且与列距好/坏无关）⇒ (a) 结构性；
  - 若 ed_ab 族内部存在 "列距好 **且** viol 低" 的样本 ⇒ (b) 策略性 ⇒ 路线可救。

⚠️ **口径纪律**：
  - 只用 `consist_preset=10kt_1plus108` + `physics_version=c9de4f9f7903` + `max_steps=31500`
    + 零穿透 + 字段齐备的**同源**官方整程快评（与 §19.51 的 n=44 口径一致）；
  - `observation_schema` 优先从**快评产物自身的 metadata** 读（本轮实测：同源筛选后的
    产物 metadata 普遍带该字段，无需回退 ckpt）；缺失时才回退 ckpt metadata，
    两者都没有则**报缺失、不得用启发式补齐**（§19.51.3b 的选择性丢失教训）；
  - 本核查**不产出任何峰值/安全判据**，读数不得直接当论文口径（红线 5）。

用法：
    python scripts/probes/analyze_edab_viol_coupling.py
产物：
    outputs/logs/adr089_edab_viol_coupling/edab_viol_coupling.json
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DECOMPOSE_DIR = ROOT / "outputs" / "results" / "decompose"
CKPT_ROOT = ROOT / "outputs" / "checkpoints" / "formation_10kt_1plus108"
OUT_DIR = ROOT / "outputs" / "logs" / "adr089_edab_viol_coupling"

# 同源筛选口径（与 §19.51 的 n=44 完全一致）
REQ_CONSIST = "10kt_1plus108"
REQ_PHYSICS = "c9de4f9f7903"
REQ_STEPS = 31500

# 指标键（与 evaluate_decompose.py 的 out 键同名）
M_KEYS = ("gap_err_mean_abs_m", "gap_err_peak_abs_m", "gap_min_m",
          "viol", "peak_coupler_kN", "band_rate", "rear_end_steps")


def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def _iter_rows():
    """遍历全库分解评估产物，产出同源筛选后的行。"""
    rows = []
    for p in sorted(DECOMPOSE_DIR.glob("*.json")):
        d = _read_json(p)
        if not isinstance(d, dict):
            continue
        meta = d.get("metadata") or {}
        sim = str(meta.get("simulator_model") or "")
        if REQ_CONSIST not in sim:
            continue
        if str(meta.get("physics_version") or "") != REQ_PHYSICS:
            continue
        # max_steps：优先 metadata.eval_args.max_steps，其次文件名标记
        eval_args = meta.get("eval_args") or {}
        steps = eval_args.get("max_steps")
        if steps is None:
            steps = meta.get("max_steps")
        if steps is None and f"ms{REQ_STEPS}" not in p.name:
            continue
        if steps is not None and int(steps) != REQ_STEPS:
            continue
        res = d.get("results") or {}
        m = res.get("decompose_M1_rl")
        if not isinstance(m, dict):
            continue
        if not all(k in m for k in M_KEYS):
            continue
        if float(m.get("rear_end_steps") or 0) > 0:
            continue  # 零穿透门槛（与 §19.51 一致）
        rows.append({"artifact": p.name, "metadata": meta, "metrics": m})
    return rows


def _schema_of(meta: dict):
    """取 observation_schema 名（优先产物 metadata，回退 ckpt metadata）。"""
    sch = meta.get("observation_schema")
    if isinstance(sch, dict) and sch.get("name"):
        return sch["name"], None
    if isinstance(sch, str) and sch:
        return sch, None
    return _schema_from_ckpt(meta)


def _schema_from_ckpt(meta: dict):
    """回退路径：从 ckpt metadata 反查 observation_schema（产物 metadata 缺失时才用）。"""
    ck = meta.get("checkpoint") or meta.get("ckpt_path") or ""
    if not ck:
        return None, "metadata 无 checkpoint 字段"
    p = Path(ck)
    if not p.is_absolute():
        p = ROOT / ck
    if not p.exists():
        return None, "ckpt 不在磁盘上"
    m = _read_json(p.with_suffix(".json")) if p.with_suffix(".json").exists() else None
    if isinstance(m, dict):
        sch = (m.get("observation_schema") or {})
        if isinstance(sch, dict) and sch.get("name"):
            return sch["name"], None
        if isinstance(sch, str) and sch:
            return sch, None
    # metadata.json 旁路
    for cand in (p.parent / "metadata.json", p.parent.parent / "metadata.json"):
        mm = _read_json(cand)
        if isinstance(mm, dict):
            sch = (mm.get("observation_schema") or {})
            if isinstance(sch, dict) and sch.get("name"):
                return sch["name"], None
    return None, "ckpt metadata 无 observation_schema"


def _stats(vals):
    vals = sorted(v for v in vals if v is not None)
    n = len(vals)
    if n == 0:
        return None
    med = vals[n // 2] if n % 2 else 0.5 * (vals[n // 2 - 1] + vals[n // 2])
    return {
        "n": n,
        "min": round(vals[0], 4),
        "median": round(med, 4),
        "max": round(vals[-1], 4),
        "rel_spread": round((vals[-1] - vals[0]) / abs(med), 4) if med else None,
    }


def main() -> int:
    rows = _iter_rows()
    buckets: dict[str, list] = {}
    schema_missing = []
    for r in rows:
        sch, why = _schema_of(r["metadata"])
        if sch is None:
            schema_missing.append({"artifact": r["artifact"], "reason": why})
            continue
        buckets.setdefault(sch, []).append(r)

    out_rows = []
    for sch, rs in sorted(buckets.items()):
        entry = {"schema": sch, "n": len(rs), "metrics": {}}
        for k in M_KEYS:
            entry["metrics"][k] = _stats([float(x["metrics"][k]) for x in rs])
        # 族内"列距好且超限低"的样本是否存在（区分策略性 vs 结构性）
        good = [x for x in rs if float(x["metrics"]["gap_err_mean_abs_m"]) <= 150.0]
        if good:
            entry["low_gap_subset"] = {
                "definition": "族内 gap_err_mean_abs_m <= 150 m",
                "n": len(good),
                "viol": _stats([float(x["metrics"]["viol"]) for x in good]),
                "peak_coupler_kN": _stats([float(x["metrics"]["peak_coupler_kN"]) for x in good]),
                "gap_min_m": _stats([float(x["metrics"]["gap_min_m"]) for x in good]),
            }
        else:
            entry["low_gap_subset"] = None
        out_rows.append(entry)

    # 判读
    edab = next((e for e in out_rows if e["schema"] == "loco_ed_ab_base12"), None)
    verdict = None
    if edab is None:
        verdict = {"code": "NO_EDAB_ROWS", "text": "全库同源读数里没有 schema=loco_ed_ab_base12 的样本"}
    else:
        low = edab.get("low_gap_subset")
        viol_all = edab["metrics"].get("viol")
        if low is None or low.get("n", 0) == 0:
            verdict = {
                "code": "STRUCTURAL_LOWGAP_UNAVAILABLE",
                "text": ("ed_ab 族同源读数里**没有** gap_err_mean<=150 m 的样本"
                         "⇒ 无法在本族内直接比较'列距好'与'超限低'的组合"),
            }
        else:
            v = low["viol"]
            # 绝对上限判据 5143 与族内低超限分位
            verdict = {
                "code": "CHECKED",
                "text": (f"ed_ab 族列距好子集 n={low['n']}，viol 中位 {v['median']:.0f}"
                         f"（min {v['min']:.0f} / max {v['max']:.0f}）"),
                "edab_lowgap_viol": v,
                "edab_all_viol": viol_all,
                "absolute_cap_5143_covers_all_lowgap": bool(v and v["max"] <= 5143),
            }

    # ── 可行域下探：ed_ab 路线是否存在"列距好 且 峰值不越 1500 安全线"的样本 ──
    # 动机：现行判据 G2 的 viol 绝对上限 5143 来自第 9 投 nincr 窗口量级（**同路线内**可比量）；
    # 若 ed_ab 路线的 viol 天生高一个量级，则该上限跨路线不可套用 ⇒ 须改判据（ADR-071 D 类闸）。
    # 本节只查"有没有这样的样本"（存在性），不产出门槛值。
    SAFE_PEAK_KN = 1500.0
    edab_rows = []
    for r in rows:
        sch, _ = _schema_of(r["metadata"])
        if sch != "loco_ed_ab_base12":
            continue
        m = r["metrics"]
        edab_rows.append({
            "artifact": r["artifact"],
            "git_commit": str(r["metadata"].get("git_commit") or "")[:12],
            "gap_err_mean_abs_m": round(float(m["gap_err_mean_abs_m"]), 2),
            "viol": float(m["viol"]),
            "peak_coupler_kN": round(float(m["peak_coupler_kN"]), 2),
            "gap_min_m": round(float(m["gap_min_m"]), 2),
            "band_rate": float(m["band_rate"]),
            "reward_schema": str(r["metadata"].get("reward_schema") or ""),
        })
    edab_rows.sort(key=lambda x: x["viol"])
    feasible = [x for x in edab_rows
                if x["gap_err_mean_abs_m"] <= 150.0 and x["peak_coupler_kN"] <= SAFE_PEAK_KN]

    payload = {
        "generated_at": "2026-11-22",
        "purpose": ("第13投（干预面① 回 ed_ab 观测方案）前置核查："
                    "ed_ab 路线的高车钩超限是结构性耦合还是策略性"
                    "⇒ 决定 G2 的 viol 判据能否用绝对上限"),
        "screening": {
            "consist_preset": REQ_CONSIST,
            "physics_version": REQ_PHYSICS,
            "max_steps": REQ_STEPS,
            "zero_penetration_required": True,
            "note": "与 §19.51 的 n=44 同源筛选口径一致",
        },
        "rows_total_screened": len(rows),
        "rows_with_schema": sum(len(v) for v in buckets.values()),
        "rows_schema_missing": schema_missing,
        "by_schema": out_rows,
        "edab_rows_detail": edab_rows,
        "feasible_subset": {
            "definition": ("ed_ab 族内 gap_err_mean_abs_m<=150 m（列距好）"
                           " 且 peak_coupler_kN<=1500（不越安全线）"),
            "n": len(feasible),
            "rows": feasible,
            "meaning": ("n=0 ⇒ ed_ab 路线在现代码下**没有**同时'列距好且峰值不越线'的样本"
                        "⇒ 该路线被结构性排除，第13投不应开窗；"
                        "n>0 ⇒ 存在可行域，开窗有意义"),
        },
        "verdict": verdict,
        "boundary": ("机制层核查，不构成任何峰值/安全判据；样本缺失即缺失、不得补齐；"
                     "读数不得直接当论文口径（红线 5）；零机时零费用"),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "edab_viol_coupling.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # 终端摘要
    print(f"[coupling] 同源读数 {len(rows)} 行，可读 schema {sum(len(v) for v in buckets.values())} 行，"
          f"schema 缺失 {len(schema_missing)} 行")
    for e in out_rows:
        m = e["metrics"]

        def med(key):
            return m[key]["median"] if m[key] else float("nan")

        print(f"[coupling] {e['schema']:<28} n={e['n']:<3} "
              f"gapMean中位 {med('gap_err_mean_abs_m'):.1f} m | "
              f"viol中位 {med('viol'):.0f} | "
              f"gapMin中位 {med('gap_min_m'):.1f} m | "
              f"peak中位 {med('peak_coupler_kN'):.0f} kN")
        lg = e.get("low_gap_subset")
        if lg:
            print(f"[coupling]    └ 低列距子集 n={lg['n']}: viol 中位 {lg['viol']['median']:.0f} "
                  f"(min {lg['viol']['min']:.0f} / max {lg['viol']['max']:.0f}) | "
                  f"gapMin 中位 {lg['gap_min_m']['median']:.1f} m")
    print(f"[coupling] 判读: {verdict['code']} — {verdict['text']}")
    print(f"[coupling] ed_ab 族逐行（按 viol 升序）:")
    for x in edab_rows:
        flag = "  <=可行域" if (x["gap_err_mean_abs_m"] <= 150.0
                                and x["peak_coupler_kN"] <= SAFE_PEAK_KN) else ""
        print(f"[coupling]   viol={x['viol']:>9.0f} gap={x['gap_err_mean_abs_m']:>7.2f} m "
              f"peak={x['peak_coupler_kN']:>8.2f} kN gapMin={x['gap_min_m']:>7.2f} m "
              f"band={x['band_rate']:.4f} {x['artifact'][:58]}{flag}")
    print(f"[coupling] 可行域（列距好 + peak<=1500）: n={len(feasible)}")
    print(f"[coupling] 产物: {OUT_DIR / 'edab_viol_coupling.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
