#!/usr/bin/env python3
"""3-seed robustness summary for the w20 window (seed 0 + s1b + s2b).

Purpose
-------
The paper's main table uses one training seed.  This script aggregates the
fixed-60 deterministic evaluations of three training seeds (seed 0, s1b, s2b)
and reports mean / sample SD / min / max for gap error, peak coupler force,
band coverage, and penetration.  It does not run any simulation.

Evidence boundary
-----------------
- Fixed-60, single deterministic run per seed; the SD is a descriptive
  training-seed spread, not a significance test.
- Seed 0 uses the existing `w20ep15fixed_s0` JSON; s1b/s2b use their best
  checkpoint fixed-60 JSON produced by `tmp_w20_seeds12b_resume.sh`.
- If a seed file is missing, the script prints PENDING and exits 0.

Usage
-----
    python scripts/probes/summarize_w20_seeds.py
"""
from __future__ import annotations

import json
import statistics as st
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DECOMP = ROOT / "outputs/results/decompose"
OUT = DECOMP / "w20_3seed_summary.json"

SEEDS = {
    "seed0": "*w20ep15fixed_s0.json",
    "s1b": "*_w20_s1b_ep15_fixed.json",
    "s2b": "*_w20_s2b_ep15_fixed.json",
}

KEYS = ("gap_err_mean_abs_m", "peak_coupler_kN", "band_rate", "rear_end_steps",
        "viol", "final_speed_kmh")


def load_one(pattern: str) -> tuple[str, dict, str] | None:
    files = sorted(DECOMP.glob(pattern))
    if not files:
        return None
    path = files[-1]
    data = json.loads(path.read_text(encoding="utf-8"))
    result = next(iter(data["results"].values()))
    ckpt = str(data.get("args", {}).get("checkpoint", "unknown"))
    return str(path.relative_to(ROOT)), result, ckpt


def main() -> int:
    rows = {}
    missing = []
    for name, pattern in SEEDS.items():
        got = load_one(pattern)
        if got is None:
            missing.append(name)
            continue
        source, result, ckpt = got
        if "_ep15" not in ckpt:
            print(f"ERROR {name}: checkpoint is not ep15 -> {ckpt}")
            return 2
        rows[name] = {k: float(result[k]) for k in KEYS}
        rows[name]["source"] = source
        rows[name]["checkpoint"] = ckpt

    print("== w20 3-seed fixed-60 summary ==")
    h2_path = DECOMP / "w20_3seed_h2.json"
    h2 = json.loads(h2_path.read_text(encoding="utf-8")) if h2_path.exists() else None
    if h2:
        for name, row in h2["seeds"].items():
            if name in rows:
                rows[name]["h2_rel_mean_abs"] = row["h2_rel_mean_abs"]
                rows[name]["h2_band_2pct"] = row["h2_band_2pct"]
    print(f"{'seed':6s} {'gap(m)':>8s} {'peak(kN)':>9s} {'band':>7s} {'rear':>5s} {'viol':>9s} {'final':>7s}")
    for name in SEEDS:
        if name not in rows:
            print(f"{name:6s} {'PENDING':>8s}")
            continue
        r = rows[name]
        print(f"{name:6s} {r['gap_err_mean_abs_m']:8.2f} {r['peak_coupler_kN']:9.1f} "
              f"{r['band_rate']:7.4f} {r['rear_end_steps']:5.0f} {r['viol']:9.0f} "
              f"{r['final_speed_kmh']:7.1f}")
    if h2:
        print("\nH2 (relative speed error) from saved trajectories:")
        for name in SEEDS:
            if name in rows and "h2_rel_mean_abs" in rows[name]:
                print(f"  {name:6s} H2={rows[name]['h2_rel_mean_abs']:.5f} "
                      f"band±2%={rows[name]['h2_band_2pct']:.4f}")
        print(f"  mean ± sd: {h2['h2_mean']:.5f} ± {h2['h2_sd']:.5f}; "
              f"band {h2['band_mean']:.4f} ± {h2['band_sd']:.4f}")

    if missing:
        print(f"\nPENDING: {', '.join(missing)} (run the resume/eval script first)")
        return 0

    summary = {}
    for key in KEYS:
        xs = [rows[name][key] for name in SEEDS]
        summary[key] = {
            "mean": float(st.mean(xs)),
            "sd": float(st.stdev(xs)),
            "min": float(min(xs)),
            "max": float(max(xs)),
            "values": xs,
        }
    gate_ok = all(
        rows[name]["peak_coupler_kN"] <= 1500.0
        and rows[name]["band_rate"] >= 0.90
        and rows[name]["rear_end_steps"] == 0.0
        for name in SEEDS
    )
    print("\nmean ± sample SD (n=3):")
    for key, v in summary.items():
        print(f"  {key:24s} {v['mean']:.4f} ± {v['sd']:.4f}  "
              f"[{v['min']:.4f}, {v['max']:.4f}]")
    print(f"gate (peak<=1500 / band>=0.90 / rear==0): {'PASS' if gate_ok else 'FAIL'}")

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "protocol": "fixed-60 deterministic, 31500 steps, 49.6 km",
        "seeds": rows,
        "summary": summary,
        "gate_ok": gate_ok,
        "note": "Descriptive training-seed spread; not a significance test.",
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
