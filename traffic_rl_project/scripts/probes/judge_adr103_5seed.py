#!/usr/bin/env python3
"""ADR-103/ADR-104 5-seed adjudicator for the A arm.

Reads the fixed-60 ep15 evaluations of seeds 0-4:
  seeds 0-2: outputs/results/decompose/*_adr103_repin_s{0,1,2}.json
  seeds 3-4: outputs/results/decompose/*_w20_5seed_s{3,4}_fixed.json

Applies ADR-103 revision 1: PASS iff mean gap <= 22.84 m (BC 23.84 - 1.0 m
MDE) and every seed passes the safety gate. Reports the per-seed sign count
against BC (diagnostic, not a gate) and the multiset-confirmation requirement.
No simulation is run.
"""
from __future__ import annotations

import argparse
import json
import statistics as st
from pathlib import Path


def load_one(decomp: Path, pattern: str) -> tuple[str, dict] | None:
    files = sorted(decomp.glob(pattern))
    if not files:
        return None
    data = json.loads(files[-1].read_text(encoding="utf-8"))
    result = next(iter(data["results"].values()))
    return str(files[-1].relative_to(decomp.parents[1])), result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="outputs/results/decompose/adr103_5seed_summary.json")
    args = ap.parse_args()
    root = Path(__file__).resolve().parents[2]
    decomp = root / "outputs/results/decompose"

    patterns = {
        0: "*_adr103_repin_s0.json",
        1: "*_adr103_repin_s1.json",
        2: "*_adr103_repin_s2.json",
        3: "*_w20_5seed_s3_fixed.json",
        4: "*_w20_5seed_s4_fixed.json",
    }
    rows = {}
    missing = []
    for seed, pattern in patterns.items():
        got = load_one(decomp, pattern)
        if got is None:
            missing.append(seed)
            continue
        source, result = got
        rows[seed] = {
            "gap_err_mean_abs_m": float(result["gap_err_mean_abs_m"]),
            "peak_coupler_kN": float(result["peak_coupler_kN"]),
            "band_rate": float(result["band_rate"]),
            "rear_end_steps": float(result["rear_end_steps"]),
            "source": source,
        }

    print("== ADR-103/104 A-arm 5-seed adjudication ==")
    for seed in sorted(rows):
        r = rows[seed]
        print(f"seed {seed}: gap={r['gap_err_mean_abs_m']:.4f} m  "
              f"peak={r['peak_coupler_kN']:.1f} kN  band={r['band_rate']:.4f}  "
              f"rear={r['rear_end_steps']:.0f}")
    if missing:
        print(f"PENDING seeds: {missing}")
        return 0

    gaps = [rows[s]["gap_err_mean_abs_m"] for s in sorted(rows)]
    mu = float(st.mean(gaps))
    sd = float(st.stdev(gaps))
    gate_ok = all(
        rows[s]["peak_coupler_kN"] <= 1500.0
        and rows[s]["band_rate"] >= 0.90
        and rows[s]["rear_end_steps"] == 0.0
        for s in rows
    )
    below_bc = sum(1 for g in gaps if g < 23.84)
    passed = bool(mu <= 22.84 and gate_ok)
    summary = {
        "criterion": "ADR-103 rev1: mu5 <= 22.84 m (BC 23.84 - 1.0 MDE) and every seed passes the safety gate",
        "mu_gap_m": mu,
        "sd_gap_m": sd,
        "mean_peak_kN": float(st.mean(rows[s]["peak_coupler_kN"] for s in rows)),
        "sd_peak_kN": float(st.stdev(rows[s]["peak_coupler_kN"] for s in rows)),
        "seeds_below_BC_23_84": below_bc,
        "gate_ok": gate_ok,
        "verdict": "PASS" if passed else "NO_DETECTABLE_GAIN",
        "multiset_confirmation_required": passed,
        "per_seed": {str(s): rows[s] for s in sorted(rows)},
        "scoped_conclusion": (
            "learning layer improved >=1.0 m over its BC initialization"
            if passed else
            "no >=1.0 m gap improvement over the BC initialization at this reward surface and 20-update budget"
        ),
    }
    out = root / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nmu={mu:.4f} m, sd={sd:.4f} m, seeds<BC={below_bc}/5, gate_ok={gate_ok}")
    print(f"VERDICT: {summary['verdict']}")
    print(f"wrote {out.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
