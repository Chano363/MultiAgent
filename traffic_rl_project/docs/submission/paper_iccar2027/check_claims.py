#!/usr/bin/env python3
"""Verify every claim in CLAIM_EVIDENCE.md against the archived artefacts.

Checks, for each claim in the machine-readable block of `CLAIM_EVIDENCE.md`:

1. the stated value matches the source artefact within tolerance;
2. comparative claims carry a same-protocol baseline, and that baseline also matches;
3. no claim is marked FAIL (a FAIL claim blocks the paper).

Exit code 0 only when all three conditions hold. This is a paper-local check: it
reads the 10 GB archive under `outputs/`, so it is intentionally not part of
`scripts/check_all.sh` (which must run on a fresh clone).

Usage:
    python docs/submission/paper_iccar2027/check_claims.py
"""
from __future__ import annotations

import csv
import json
import re
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LEDGER = Path(__file__).resolve().parent / "CLAIM_EVIDENCE.md"


def load_claims() -> list[dict]:
    text = LEDGER.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)```", text, flags=re.S)
    if not blocks:
        raise SystemExit("no ```json block found in CLAIM_EVIDENCE.md")
    return json.loads(blocks[-1])["claims"]


def resolve(obj, path):
    for seg in path:
        if seg == "*":
            obj = next(iter(obj.values())) if isinstance(obj, dict) else obj[0]
        elif isinstance(obj, dict):
            obj = obj[seg]
        else:
            obj = obj[int(seg)]
    return obj


def csv_metric(path: Path, column: str, metric: str) -> float:
    with path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    xs = [float(r[column]) for r in rows]
    if metric == "cv":
        return st.pstdev(xs) / abs(st.mean(xs))
    if metric == "mean":
        return st.mean(xs)
    raise SystemExit(f"unknown csv metric {metric}")


def npz_metric(path: Path, key: str, metric: str) -> float:
    import numpy as np

    d = np.load(path)
    v = d[key]
    if v.ndim == 1:
        v = v.reshape(-1, 3)
    v = v[:, :3]
    a = np.abs((v[:, 1:] - v[:, :-1]) / (v[:, :-1] + 1e-9))
    if metric == "relative_mean_abs":
        return float(a.mean())
    if metric == "band_2pct":
        return float((a <= 0.02).mean())
    raise SystemExit(f"unknown npz metric {metric}")


def measure(spec: dict) -> float:
    if spec.get("source_glob"):
        files = sorted(ROOT.glob(spec["source_glob"]))
        if not files:
            raise SystemExit(f"no files for {spec['source_glob']}")
        vals = [measure({**spec, "source_glob": None, "source": str(f)}) for f in files]
        agg = spec.get("agg")
        if agg == "mean":
            return st.mean(vals)
        raise SystemExit(f"unknown agg {agg}")

    src = ROOT / spec["source"]
    if not src.exists():
        raise SystemExit(f"missing source {src}")
    path = spec.get("path") or []
    if path and path[0] == "csv":
        return csv_metric(src, path[1], path[2])
    if path and path[0] == "npz":
        return npz_metric(src, path[1], path[2])
    if "literal" in spec:
        if spec["literal"] not in src.read_text(encoding="utf-8", errors="ignore"):
            raise SystemExit(f"literal {spec['literal']} not found in {src}")
        return float(spec["literal"])
    return float(resolve(json.loads(src.read_text(encoding="utf-8")), path))


def check_one(item: dict, role: str) -> list[str]:
    problems = []
    actual = measure(item)
    tol = float(item.get("tol", 1e-6))
    if abs(actual - float(item["value"])) > tol:
        problems.append(
            f"{role} drift: stated {item['value']} vs archive {actual:.6g} (tol {tol})")
    return problems


def main() -> int:
    claims = load_claims()
    problems: list[str] = []
    failed: list[str] = []

    for c in claims:
        cid = c["id"]
        try:
            problems += check_one(c, f"{cid} value")
            if c.get("comparative") and not c.get("baseline"):
                problems.append(f"{cid}: comparative claim without baseline")
            if c.get("baseline"):
                problems += check_one(c["baseline"], f"{cid} baseline")
        except SystemExit as exc:  # missing archive file etc.
            problems.append(f"{cid}: {exc}")
        if c.get("verdict") != "PASS":
            failed.append(cid)

    print(f"claims checked: {len(claims)}  pass: {len(claims) - len(failed)}  "
          f"fail: {len(failed)}")
    if failed:
        print(f"BLOCKED: {', '.join(failed)}")
    for p in problems:
        print(f"  [DRIFT] {p}")
    if problems or failed:
        return 1
    print("OK: all claims match the archive and carry same-protocol baselines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
