#!/usr/bin/env python3
"""Hard gate for review packets.  A FAIL means: do not launch review agents.

Checks
------
* manifest exists and is internally consistent;
* every file is listed once, with matching size and SHA-256;
* no symlink, junction, or hard link; every real path stays inside the packet;
* no forbidden paths/names (ADR, CLAIM_EVIDENCE, docs/logs, outputs, ...);
* no narrative leakage in text payloads;
* required role files exist for the packet kind/stage;
* methodologist design packets use the structured allowlist.

Usage::

    python scripts/review/check_review_packet.py --kind claims --stage 1
    python scripts/review/check_review_packet.py --kind paper
"""
from __future__ import annotations

import argparse
import csv
import fnmatch
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402


def _check_manifest_root(current: Path, manifest: dict) -> list[str]:
    errors: list[str] = []
    for key in ("schema_version", "packet_id", "kind", "stage", "files", "excluded"):
        if key not in manifest:
            errors.append(f"manifest missing key: {key}")
    if manifest.get("schema_version") != "1.0":
        errors.append(f"unsupported manifest schema_version: {manifest.get('schema_version')!r}")
    if not isinstance(manifest.get("files"), list):
        errors.append("manifest.files must be a list")
    if not isinstance(manifest.get("excluded"), list):
        errors.append("manifest.excluded must be a list")
    return errors


def _check_expected_csv(path: Path) -> list[str]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            fields = set(csv.DictReader(handle).fieldnames or [])
    except OSError as exc:
        return [f"cannot read expected.csv: {exc}"]
    missing = {"id", "expected"} - fields
    return [f"expected.csv missing columns: {sorted(missing)}"] if missing else []


def _check_links(current: Path) -> list[str]:
    """Reject symlinks/junctions at any depth, including directory junctions.

    ``Path.rglob`` may follow a junction on Windows; ``os.walk`` with
    ``followlinks=False`` lists the junction but does not descend into it.
    """
    return [
        f"{common.relative_posix(path, current)}: symlink/junction/reparse point is forbidden"
        for path in common.iter_link_like(current)
    ]


def _check_files(current: Path, manifest: dict) -> list[str]:
    errors: list[str] = _check_links(current)
    raw_files = manifest.get("files")
    if not isinstance(raw_files, list):
        return errors + ["manifest.files must be a list"]
    manifest_files = {}
    for entry in raw_files:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            errors.append("manifest.files entries must be objects with a string path")
            continue
        manifest_files[entry["path"]] = entry
    excluded = manifest.get("excluded")
    if not isinstance(excluded, list):
        excluded = []
    actual = {
        common.relative_posix(path, current)
        for path in common.iter_files(current)
        if path.name != "manifest.json"
    }
    for rel in sorted(set(manifest_files) - actual):
        errors.append(f"manifest lists missing file: {rel}")
    for rel in sorted(actual - set(manifest_files)):
        errors.append(f"packet contains unlisted file: {rel}")
        reason = common.forbidden_path_reason(rel)
        if reason:
            errors.append(f"{rel}: {reason}")

    for rel, entry in sorted(manifest_files.items()):
        if rel not in actual:
            continue
        path = current / rel
        if common.is_link_like(path):
            errors.append(f"{rel}: symlink/junction/reparse point is forbidden")
            continue
        if common.has_multiple_links(path):
            errors.append(f"{rel}: hard-linked file is forbidden")
        if not common.is_within(path, current):
            errors.append(f"{rel}: resolves outside the packet root")
            continue
        reason = common.forbidden_path_reason(rel)
        if reason:
            errors.append(f"{rel}: {reason}")
        try:
            actual_hash = common.sha256_file(path)
            actual_size = path.stat().st_size
        except OSError as exc:
            errors.append(f"{rel}: cannot hash: {exc}")
            continue
        if entry.get("sha256") != actual_hash:
            errors.append(f"{rel}: hash mismatch")
        if entry.get("bytes") != actual_size:
            errors.append(f"{rel}: size mismatch ({entry.get('bytes')} != {actual_size})")

    for rel in sorted(actual):
        for pattern in excluded:
            if fnmatch.fnmatch(rel, pattern):
                errors.append(f"{rel}: matches excluded pattern {pattern}")
                break
    return errors


def _check_packet_meta(current: Path, manifest: dict) -> list[str]:
    errors: list[str] = []
    for rel in (
        "paper/packet_meta.json",
        "replicator/packet_meta.json",
        "adversary/packet_meta.json",
        "methodologist/packet_meta.json",
    ):
        path = current / rel
        if not path.is_file():
            continue
        try:
            meta = common.load_json(path)
        except Exception as exc:  # noqa: BLE001 - user-facing validation
            errors.append(f"{rel}: not valid JSON: {exc}")
            continue
        for key in ("packet_id", "kind", "stage"):
            if meta.get(key) != manifest.get(key):
                errors.append(f"{rel}: {key} does not match manifest")
    return errors


def _check_required(current: Path, kind: str, stage: int | None) -> list[str]:
    errors: list[str] = []
    for rel in common.required_files(kind, stage):
        if not (current / rel).is_file():
            errors.append(f"missing required file: {rel}")
    if kind == "paper" and common.manuscript_path(current) is None:
        errors.append("missing required file: paper/manuscript.{md,tex,pdf}")
    if kind == "claims" and stage == 2:
        errors.extend(_check_expected_csv(current / "replicator" / "expected.csv"))
        try:
            common.load_json(current / "replicator" / "stage1_report.json")
        except Exception as exc:  # noqa: BLE001 - user-facing validation
            errors.append(f"stage1_report.json is not valid JSON: {exc}")
    design = current / "methodologist" / "design.yaml"
    if design.is_file():
        errors.extend(common.check_design_file(design))
    return errors


def check(kind: str, stage: int | None, packet_root: Path, strict_text: bool = False) -> list[str]:
    current = common.packet_dir(kind, packet_root)
    if not current.is_dir():
        return [f"packet not found: {current}"]
    manifest_path = current / "manifest.json"
    if not manifest_path.is_file():
        return [f"manifest not found: {manifest_path}"]
    try:
        manifest = common.load_json(manifest_path)
    except Exception as exc:  # noqa: BLE001 - user-facing validation
        return [f"manifest is not valid JSON: {exc}"]
    if not isinstance(manifest, dict):
        return ["manifest must be a JSON object"]

    errors = _check_manifest_root(current, manifest)
    if manifest.get("kind") != kind:
        errors.append(f"manifest kind mismatch: {manifest.get('kind')!r} != {kind!r}")
    if manifest.get("stage") != stage:
        errors.append(f"manifest stage mismatch: {manifest.get('stage')!r} != {stage!r}")
    if kind == "claims" and stage == 2:
        stage1_path = current / "replicator" / "stage1_report.json"
        if stage1_path.is_file():
            try:
                stage1 = common.load_json(stage1_path)
            except Exception as exc:  # noqa: BLE001 - user-facing validation
                errors.append(f"stage1_report.json is not valid JSON: {exc}")
            else:
                if stage1.get("packet_id") != manifest.get("packet_id"):
                    errors.append(
                        "stage1_report.packet_id does not match the current packet identity"
                    )
    errors.extend(_check_files(current, manifest))
    errors.extend(_check_packet_meta(current, manifest))
    errors.extend(_check_required(current, kind, stage))
    text_errors, warnings = common.scan_packet_text(current)
    errors.extend(text_errors)
    if strict_text:
        errors.extend(f"strict text: {w}" for w in warnings)
    else:
        for warning in warnings:
            print(f"[WARN] {warning}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a review packet before launching agents")
    parser.add_argument("--kind", choices=("paper", "claims"), required=True)
    parser.add_argument("--stage", type=int, choices=(1, 2), default=None)
    parser.add_argument("--packet-root", default=None)
    parser.add_argument("--strict-text", action="store_true")
    args = parser.parse_args(argv)
    if args.kind == "paper" and args.stage is not None:
        parser.error("--stage is only valid for claims packets")
    if args.kind == "claims" and args.stage not in (1, 2):
        parser.error("claims packets require --stage 1 or --stage 2")

    root = common.resolve_packet_root(args.packet_root)
    errors = check(args.kind, args.stage, root, args.strict_text)
    if errors:
        print(f"[FAIL] {len(errors)} packet error(s):")
        for error in errors:
            print(f"  - {error}")
        return 1
    print(f"[OK] {args.kind} packet passed the hard gate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
