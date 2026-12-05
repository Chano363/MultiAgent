#!/usr/bin/env python3
"""ADR-106: holdout 5 training seeds x 5 initial speeds (eval_seed 0-4)."""
from __future__ import annotations

import json
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEC = ROOT / "outputs/results/decompose"
OUT = DEC / "w20_5x5_holdout_summary.json"


def result(path: Path) -> dict:
    return next(iter(json.loads(path.read_text(encoding="utf-8"))["results"].values()))


def find(seed: int, es: int) -> Path:
    if seed == 0:
        pat = f"*_rand_w20ep15_holdout_ep{es}.json"
    else:
        pat = f"*_rand_w20_5x5_holdout_rl_s{seed}_e{es}.json"
    files = sorted(DEC.glob(pat))
    if not files:
        raise SystemExit(f"missing {pat}")
    return files[-1]


def find_kind(kind: str, es: int) -> Path:
    files = sorted(DEC.glob(f"*_rand_w20_5x5_holdout_{kind}_e{es}.json"))
    if not files:
        raise SystemExit(f"missing {kind} e{es}")
    return files[-1]


rows = {}
for seed in range(5):
    rows[seed] = {}
    for es in range(5):
        r = result(find(seed, es))
        rows[seed][es] = {
            "gap": float(r["gap_err_mean_abs_m"]),
            "peak": float(r["peak_coupler_kN"]),
            "band": float(r["band_rate"]),
            "rear": float(r["rear_end_steps"]),
        }

bc = {es: result(find_kind("bc", es)) for es in range(5)}
m0 = {es: result(find_kind("m0", es)) for es in range(5)}

per_seed = {}
for seed in range(5):
    gaps = [rows[seed][es]["gap"] for es in range(5)]
    peaks = [rows[seed][es]["peak"] for es in range(5)]
    per_seed[str(seed)] = {
        "gap_mean": st.mean(gaps),
        "gap_sd": st.stdev(gaps),
        "peak_mean": st.mean(peaks),
        "values": gaps,
    }
    print(f"seed {seed}: gap {st.mean(gaps):.3f} ± {st.stdev(gaps):.3f} m; "
          f"peak {st.mean(peaks):.1f} kN")

all_gaps = [rows[s][e]["gap"] for s in range(5) for e in range(5)]
all_peaks = [rows[s][e]["peak"] for s in range(5) for e in range(5)]
diffs = [rows[s][e]["gap"] - float(bc[e]["gap_err_mean_abs_m"])
         for s in range(5) for e in range(5)]
mean_diff = st.mean(diffs)
sd_diff = st.stdev(diffs)
t_stat = mean_diff / (sd_diff / (len(diffs) ** 0.5))
gate_ok = all(rows[s][e]["peak"] <= 1500 and rows[s][e]["band"] >= 0.90
              and rows[s][e]["rear"] == 0 for s in range(5) for e in range(5))
bc_mean = st.mean(float(v["gap_err_mean_abs_m"]) for v in bc.values())
m0_mean = st.mean(float(v["gap_err_mean_abs_m"]) for v in m0.values())
print(f"overall gap: {st.mean(all_gaps):.3f} ± {st.stdev(all_gaps):.3f} m")
print(f"overall peak: {st.mean(all_peaks):.1f} kN; gate_ok={gate_ok}")
print(f"BC mean: {bc_mean:.3f} m; M0 mean: {m0_mean:.3f} m")
print(f"BC paired diff: {mean_diff:+.3f} ± {sd_diff:.3f} m; t={t_stat:.2f}")

summary = {
    "n_pairs": len(diffs),
    "per_seed": per_seed,
    "overall_gap_mean": st.mean(all_gaps),
    "overall_gap_sd": st.stdev(all_gaps),
    "overall_peak_mean": st.mean(all_peaks),
    "overall_peak_sd": st.stdev(all_peaks),
    "gate_ok": gate_ok,
    "bc_mean": bc_mean,
    "m0_mean": m0_mean,
    "bc_paired_diff_mean": mean_diff,
    "bc_paired_diff_sd": sd_diff,
    "bc_paired_t": t_stat,
}
OUT.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)}")
