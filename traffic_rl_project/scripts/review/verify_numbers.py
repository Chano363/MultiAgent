#!/usr/bin/env python3
"""Deterministic number extraction for the cross-agent review pipeline.

The script reads only ``outputs/`` and ``configs/``.  It never reads a
``*_summary.json`` or any other derived table: every value must be traceable
to a raw archive field (or a text log) listed in ``sources.json``.

Spec (``sources.json``) shape::

    {
      "schema_version": "1.0",
      "rows": [
        {
          "id": "R1",
          "description": "w20 seed0 fixed-60 gap",
          "unit": "m",
          "tolerance": 0.01,
          "source": {
            "format": "json",
            "path": "outputs/results/.../result.json",
            "field": "metrics.gap_err_mean_abs_m",
            "op": "value"
          }
        },
        {
          "id": "R2",
          "sources": [
            {"path": ".../s0/result.json", "field": "peak_kN"},
            {"path": ".../s1/result.json", "field": "peak_kN"}
          ],
          "op": "mean"
        }
      ]
    }

Supported ops: value, mean, median, max, min, sum, count, first, last, std.
Supported source formats: json, csv, npz, text.
Optional ``source.tier`` must be ``raw``; explicitly marked ``derived`` sources are rejected.
Text sources accept optional ``encoding`` (default ``utf-8``; logs may be ``gbk``).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

_PATH_TOKEN = re.compile(r"[^.\[\]]+|\[-?\d+\]")


class SpecError(ValueError):
    """Invalid or unsafe verification spec."""


def get_json_path(data: Any, field: str | None) -> Any:
    if not field:
        return data
    current = data
    for token in _PATH_TOKEN.findall(field):
        try:
            if token.startswith("["):
                current = current[int(token[1:-1])]
            else:
                current = current[token]
        except (KeyError, IndexError, TypeError) as exc:
            raise SpecError(f"field {field!r} not found at {token!r}") from exc
    return current


def flatten(value: Any) -> list[Any]:
    if value is None:
        raise SpecError("value is null")
    if isinstance(value, dict):
        raise SpecError("value is an object, expected a scalar or list")
    if isinstance(value, (list, tuple)):
        out: list[Any] = []
        for item in value:
            out.extend(flatten(item))
        return out
    # numpy arrays and scalars are handled without importing numpy at module level
    if hasattr(value, "tolist"):
        converted = value.tolist()
        return flatten(converted) if isinstance(converted, (list, tuple)) else [converted]
    return [value]


def to_float(value: Any) -> float:
    if isinstance(value, bool):
        raise SpecError("boolean is not a numeric value")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text:
            raise SpecError("empty numeric string")
        try:
            return float(text)
        except ValueError as exc:
            raise SpecError(f"not a number: {value!r}") from exc
    raise SpecError(f"not a numeric value: {value!r}")


def resolve_source_path(project_root: Path, raw_path: str) -> Path:
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = project_root / path
    path = path.resolve()
    allowed = (project_root / "outputs", project_root / "configs")
    if not any(common.is_within(path, root) for root in allowed):
        raise SpecError(f"source path outside outputs/ or configs/: {raw_path}")
    if common.is_link_like(path):
        raise SpecError(f"source path is a symlink/junction: {raw_path}")
    if not path.is_file():
        raise SpecError(f"source file not found: {raw_path}")
    return path


def _source_values(source: dict[str, Any], project_root: Path) -> list[float]:
    tier = source.get("tier")
    if tier is not None and str(tier).lower() != "raw":
        raise SpecError(f"source tier must be 'raw', got {tier!r}")
    raw_path = source.get("path")
    if not raw_path:
        raise SpecError("source.path is required")
    path = resolve_source_path(project_root, str(raw_path))
    fmt = str(source.get("format") or path.suffix.lower().lstrip(".")).lower()
    if fmt in {"json", "js"}:
        try:
            data = common.load_json(path)
        except Exception as exc:  # noqa: BLE001 - user-facing spec error
            raise SpecError(f"cannot parse JSON {path}: {exc}") from exc
        value = get_json_path(data, source.get("field"))
        return [to_float(item) for item in flatten(value)]
    if fmt in {"csv", "tsv"}:
        column = source.get("column")
        if not column:
            raise SpecError(f"csv source requires column: {path}")
        delimiter = "\t" if fmt == "tsv" else source.get("delimiter", ",")
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle, delimiter=delimiter))
        except OSError as exc:
            raise SpecError(f"cannot read CSV {path}: {exc}") from exc
        where = source.get("where") or {}
        if not isinstance(where, dict):
            raise SpecError("csv source.where must be an object")
        values = []
        for row in rows:
            if any(str(row.get(key)) != str(value) for key, value in where.items()):
                continue
            values.append(to_float(row.get(column)))
        if not values:
            raise SpecError(f"csv column {column!r} produced no values in {path}")
        return values
    if fmt == "npz":
        key = source.get("key")
        if not key:
            raise SpecError(f"npz source requires key: {path}")
        try:
            import numpy as np
        except ImportError as exc:
            raise SpecError("numpy is required for npz sources") from exc
        try:
            with np.load(path, allow_pickle=False) as data:
                value = data[key]
        except Exception as exc:  # noqa: BLE001 - user-facing spec error
            raise SpecError(f"cannot read npz key {key!r} from {path}: {exc}") from exc
        return [to_float(item) for item in flatten(value)]
    if fmt in {"text", "log", "txt"}:
        pattern = source.get("regex")
        if not pattern:
            raise SpecError(f"text source requires regex: {path}")
        encoding = str(source.get("encoding") or "utf-8")
        try:
            text = path.read_text(encoding=encoding, errors="replace")
        except (LookupError, OSError) as exc:
            raise SpecError(f"cannot read text {path} as {encoding}: {exc}") from exc
        group = int(source.get("group", 1))
        matches = re.findall(pattern, text, flags=re.MULTILINE)
        if not matches:
            raise SpecError(f"regex {pattern!r} found no match in {path}")
        values = []
        for match in matches:
            if isinstance(match, tuple):
                if group >= len(match):
                    raise SpecError(f"regex group {group} out of range for {path}")
                values.append(to_float(match[group]))
            else:
                if group not in (0, 1):
                    raise SpecError(f"regex has no group {group}: {path}")
                values.append(to_float(match))
        return values
    raise SpecError(f"unsupported source format: {fmt!r}")


def aggregate(values: list[float], op: str) -> float:
    if not values:
        raise SpecError("no values to aggregate")
    if op == "value":
        if len(values) != 1:
            raise SpecError(f"op=value requires exactly one value, got {len(values)}")
        return values[0]
    if op == "mean":
        return statistics.fmean(values)
    if op == "median":
        return statistics.median(values)
    if op == "max":
        return max(values)
    if op == "min":
        return min(values)
    if op == "sum":
        return math.fsum(values)
    if op == "count":
        return float(len(values))
    if op == "first":
        return values[0]
    if op == "last":
        return values[-1]
    if op == "std":
        return statistics.stdev(values) if len(values) > 1 else 0.0
    raise SpecError(f"unsupported op: {op!r}")


def _source_meta(source: dict[str, Any], project_root: Path, hash_sources: bool) -> dict[str, Any]:
    raw_path = str(source.get("path", ""))
    path = resolve_source_path(project_root, raw_path)
    try:
        rel = path.relative_to(project_root).as_posix()
    except ValueError:
        rel = str(path)
    meta: dict[str, Any] = {
        "path": rel,
        "tier": source.get("tier"),
        "format": source.get("format"),
        "field": source.get("field"),
        "column": source.get("column"),
        "key": source.get("key"),
    }
    if hash_sources:
        meta["sha256"] = common.sha256_file(path)
    return meta


def evaluate_row(
    row: dict[str, Any],
    index: int,
    project_root: Path,
    expected_map: dict[str, dict[str, Any]],
    hash_sources: bool,
) -> dict[str, Any]:
    row_id = str(row.get("id") or f"row{index}")
    result: dict[str, Any] = {
        "id": row_id,
        "description": row.get("description"),
        "unit": row.get("unit"),
        "op": row.get("op"),
    }
    try:
        if "left" in row and "right" in row:
            left_sources = row["left"] if isinstance(row["left"], list) else [row["left"]]
            right_sources = row["right"] if isinstance(row["right"], list) else [row["right"]]
            left_values = [
                value
                for source in left_sources
                for value in _source_values(source, project_root)
            ]
            right_values = [
                value
                for source in right_sources
                for value in _source_values(source, project_root)
            ]
            op = row.get("op", "mean_diff")
            left_mean = statistics.fmean(left_values)
            right_mean = statistics.fmean(right_values)
            if op == "mean_diff":
                value = left_mean - right_mean
            elif op == "ratio":
                value = left_mean / right_mean
            else:
                raise SpecError(f"unsupported left/right op: {op!r}")
            result["op"] = op
            result["sources"] = [
                _source_meta(source, project_root, hash_sources)
                for source in [*left_sources, *right_sources]
            ]
        elif "sources" in row:
            sources = row["sources"]
            if not isinstance(sources, list) or not sources:
                raise SpecError("sources must be a non-empty list")
            values = [
                value
                for source in sources
                for value in _source_values(source, project_root)
            ]
            op = row.get("op", "value")
            value = aggregate(values, op)
            result["op"] = op
            result["sources"] = [
                _source_meta(source, project_root, hash_sources) for source in sources
            ]
        elif "source" in row:
            source = row["source"]
            if not isinstance(source, dict):
                raise SpecError("source must be an object")
            values = _source_values(source, project_root)
            op = row.get("op", source.get("op", "value"))
            value = aggregate(values, op)
            result["op"] = op
            result["sources"] = [_source_meta(source, project_root, hash_sources)]
        else:
            raise SpecError("row needs source, sources, or left/right")

        result["value"] = value
        expected = row.get("expected")
        tolerance = row.get("tolerance")
        if row_id in expected_map:
            expected = expected_map[row_id].get("expected", expected)
            tolerance = expected_map[row_id].get("tolerance", tolerance)
            result["unit"] = expected_map[row_id].get("unit", result["unit"])
        if expected is not None:
            expected_value = to_float(expected)
            tol = 0.0 if tolerance is None else to_float(tolerance)
            delta = value - expected_value
            result.update(
                {
                    "expected": expected_value,
                    "delta": delta,
                    "tolerance": tol,
                    "verdict": "MATCH" if abs(delta) <= tol else "MISMATCH",
                }
            )
        else:
            result["verdict"] = "COMPUTED"
        return result
    except Exception as exc:  # noqa: BLE001 - per-row failure is data, not a crash
        result.update({"value": None, "verdict": "UNTRACEABLE", "error": str(exc)})
        return result


def _load_expected(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not {"id", "expected"}.issubset(reader.fieldnames):
            raise SpecError("expected CSV must contain id and expected columns")
        for row in reader:
            row_id = str(row.get("id", "")).strip()
            if not row_id:
                continue
            out[row_id] = {
                "expected": row.get("expected"),
                "tolerance": row.get("tolerance"),
                "unit": row.get("unit"),
            }
    return out


def verify(
    spec_path: Path,
    project_root: Path,
    expected_path: Path | None,
    hash_sources: bool,
) -> dict[str, Any]:
    try:
        spec = common.load_json(spec_path)
    except Exception as exc:  # noqa: BLE001 - user-facing spec error
        raise SpecError(f"cannot parse spec {spec_path}: {exc}") from exc
    if not isinstance(spec, dict) or not isinstance(spec.get("rows"), list):
        raise SpecError("spec must be an object with a rows list")
    expected_map = _load_expected(expected_path) if expected_path else {}
    rows = [
        evaluate_row(row, index, project_root, expected_map, hash_sources)
        for index, row in enumerate(spec["rows"], start=1)
    ]
    ids = [row["id"] for row in rows]
    duplicates = sorted({row_id for row_id in ids if ids.count(row_id) > 1})
    if duplicates:
        raise SpecError(f"duplicate row ids: {duplicates}")
    rows.sort(key=lambda row: row["id"])
    resolved = sum(1 for row in rows if row["verdict"] != "UNTRACEABLE")
    mismatches = [row["id"] for row in rows if row["verdict"] == "MISMATCH"]
    unresolved = [row["id"] for row in rows if row["verdict"] == "UNTRACEABLE"]
    return {
        "schema_version": "1.0",
        "spec_path": str(spec_path),
        "spec_sha256": common.sha256_file(spec_path),
        "project_root": str(project_root.resolve()),
        "environment": {**common.env_info(), **common.git_info(project_root)},
        "rows": rows,
        "coverage": f"{resolved}/{len(rows)}",
        "mismatches": mismatches,
        "unresolved": unresolved,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic number extraction for review packets")
    parser.add_argument("--spec", required=True, help="sources.json")
    parser.add_argument("--project-root", default=None)
    parser.add_argument("--expected", default=None, help="optional expected.csv for stage 2")
    parser.add_argument("--out", default=None, help="write JSON here (default: stdout)")
    parser.add_argument("--no-hash", action="store_true", help="skip source SHA-256 (large files)")
    parser.add_argument("--strict", action="store_true", help="exit 1 on MISMATCH as well as UNTRACEABLE")
    args = parser.parse_args(argv)

    project_root = Path(args.project_root).expanduser().resolve() if args.project_root else common.PROJECT_ROOT
    spec_path = Path(args.spec).expanduser().resolve()
    expected_path = Path(args.expected).expanduser().resolve() if args.expected else None
    try:
        report = verify(spec_path, project_root, expected_path, not args.no_hash)
    except SpecError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload, encoding="utf-8")
        print(f"[OK] wrote {out}")
    else:
        sys.stdout.write(payload)
    print(
        f"[SUMMARY] coverage={report['coverage']}  mismatches={len(report['mismatches'])}  "
        f"unresolved={len(report['unresolved'])}",
        file=sys.stderr,
    )
    if report["unresolved"]:
        return 1
    if args.strict and report["mismatches"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
