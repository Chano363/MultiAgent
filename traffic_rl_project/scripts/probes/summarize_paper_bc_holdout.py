#!/usr/bin/env python3
"""Summarize the one-off BC-initialization holdout (5 initial speeds).

Reads the archived eval JSONs only; writes a small derived JSON for the paper
revision. This is a paper-local analysis, not a training/eval entry point.
"""
from __future__ import annotations

import json
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "outputs" / "results" / "decompose"
OUT = ROOT / "outputs" / "logs" / "local" / "paper_bc_holdout_summary_20261211.json"


def load(pattern: str, mode_key: str) -> list[dict]:
    rows = []
    for path in sorted(RESULTS.glob(pattern)):
        data = json.loads(path.read_text())
        result = data["results"][mode_key]
        rows.append(
            {
                "file": path.name,
                "init_speed_kmh": data.get("metadata", {}).get("eval_args", {}).get("init_speed_kmh"),
                "gap_m": result.get("gap_err_mean_abs_m"),
                "peak_kN": result.get("peak_coupler_kN"),
                "band": result.get("band_rate"),
                "gap_min_m": result.get("gap_min_m"),
                "rear_end_steps": result.get("rear_end_steps"),
                "below_steps": result.get("below_d_safe_steps"),
                "max_deficit_m": result.get("below_max_deficit_m"),
            }
        )
    return rows


def summary(rows: list[dict]) -> dict:
    gaps = [r["gap_m"] for r in rows if r["gap_m"] is not None]
    peaks = [r["peak_kN"] for r in rows if r["peak_kN"] is not None]
    mins = [r["gap_min_m"] for r in rows if r["gap_min_m"] is not None]
    return {
        "n": len(rows),
        "mean_gap_m": st.mean(gaps) if gaps else None,
        "worst_peak_kN": max(peaks) if peaks else None,
        "margin_kN": (1500.0 - max(peaks)) if peaks else None,
        "min_gap_min_m": min(mins) if mins else None,
        "min_gap_max_m": max(mins) if mins else None,
        "band_min": min((r["band"] for r in rows if r["band"] is not None), default=None),
        "penetration": sum(int(r["rear_end_steps"] or 0) for r in rows),
        "below_steps_min": min((r["below_steps"] for r in rows if r["below_steps"] is not None), default=None),
        "below_steps_max": max((r["below_steps"] for r in rows if r["below_steps"] is not None), default=None),
        "max_deficit_m": max((r["max_deficit_m"] for r in rows if r["max_deficit_m"] is not None), default=None),
    }


bc = load("eval_decompose_decompose_m1_ms31500_rand_w20_5x5_holdout_bc_e*.json", "decompose_M1_rl")
rule = load("eval_decompose_decompose_m0_ms31500_rand_p1_holdout_m0_ep*.json", "decompose_M0_rule")
learned = load("eval_decompose_decompose_m1_ms31500_rand_w20ep15_holdout_ep*.json", "decompose_M1_rl")

out = {
    "date": "2026-12-11",
    "purpose": "BC-initialization holdout (5 speeds) for the paper revision.",
    "bc": {"runs": bc, "summary": summary(bc)},
    "rule": {"summary": summary(rule)},
    "learned": {"summary": summary(learned)},
}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out["bc"]["summary"], indent=1))
print(f"wrote {OUT}")


if __name__ == "__main__":
    pass
