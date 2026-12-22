#!/usr/bin/env python3
"""Build a deterministic review packet for the cross-agent pipeline.

Examples
--------
Paper packet::

    python scripts/review/build_review_packet.py \
        --kind paper --topic iccar2027 \
        --manuscript docs/submission/paper_iccar2027/main.pdf \
        --numbers /tmp/numbers.csv \
        --inventory /tmp/run_inventory.md \
        --protocol /tmp/protocol.md --force

Claims stage 1 (then run verify_numbers.py before the checker)::

    python scripts/review/build_review_packet.py \
        --kind claims --stage 1 --topic adr108 \
        --sources /tmp/sources.json --scope /tmp/scope.md \
        --claims /tmp/claims.md --adversary-numbers /tmp/numbers.csv \
        --adversary-inventory /tmp/inventory.md --force

Claims stage 2 (after the stage-1 verifier report is frozen)::

    python scripts/review/build_review_packet.py \
        --kind claims --stage 2 --topic adr108 --from-current \
        --expected /tmp/expected.csv --stage1-report /tmp/stage1.json --force

The script never copies raw ``outputs/`` data.  ``sources.json`` points at
the archive; the verifier reads it directly under a read-only permission.
"""
from __future__ import annotations

import argparse
import csv
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402


def _require(value: str | None, flag: str) -> Path:
    if not value:
        raise SystemExit(f"[ERROR] missing required argument: {flag}")
    path = Path(value).expanduser()
    if not path.is_file():
        raise SystemExit(f"[ERROR] input file not found: {path}")
    return path


def _validate_json(path: Path, label: str) -> None:
    try:
        common.load_json(path)
    except Exception as exc:  # noqa: BLE001 - user-facing validation
        raise SystemExit(f"[ERROR] {label} is not valid JSON: {path}: {exc}") from exc


def _validate_expected_csv(path: Path) -> None:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
    missing = {"id", "expected"} - fields
    if missing:
        raise SystemExit(f"[ERROR] expected.csv missing columns: {sorted(missing)}")


def _validate_sources(path: Path) -> None:
    _validate_json(path, "sources.json")
    data = common.load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        raise SystemExit("[ERROR] sources.json must be an object with a 'rows' list")
    for row in data["rows"]:
        if not isinstance(row, dict):
            raise SystemExit("[ERROR] sources.json rows must be objects")
        for key in ("source", "sources", "left", "right"):
            value = row.get(key)
            if isinstance(value, dict):
                candidates = [value]
            elif isinstance(value, list):
                candidates = value
            else:
                continue
            for source in candidates:
                if isinstance(source, dict):
                    tier = source.get("tier")
                    if tier is not None and str(tier).lower() != "raw":
                        raise SystemExit(
                            f"[ERROR] sources.json tier must be 'raw', got {tier!r}"
                        )


def _write_packet_meta(
    packet: Path,
    *,
    packet_id: str,
    kind: str,
    stage: int | None,
    topic: str,
    created_at: str,
) -> None:
    meta = {
        "schema_version": "1.0",
        "packet_id": packet_id,
        "kind": kind,
        "stage": stage,
        "topic": topic,
        "created_at": created_at,
    }
    role_dirs = ["paper"] if kind == "paper" else ["replicator", "adversary"]
    if (packet / "methodologist").is_dir():
        role_dirs.append("methodologist")
    for role in role_dirs:
        directory = packet / role
        if directory.is_dir():
            common.write_json(directory / "packet_meta.json", meta)


def _copy_paper(args: argparse.Namespace, packet: Path) -> None:
    manuscript = _require(args.manuscript, "--manuscript")
    suffix = manuscript.suffix.lower()
    if suffix not in {".md", ".tex", ".pdf"}:
        raise SystemExit(f"[ERROR] manuscript must be .md, .tex, or .pdf, got {suffix}")
    common.copy_file(manuscript, packet / "paper" / f"manuscript{suffix}")
    common.copy_file(_require(args.numbers, "--numbers"), packet / "paper" / "numbers.csv")
    common.copy_file(
        _require(args.inventory, "--inventory"), packet / "paper" / "run_inventory.md"
    )
    common.copy_file(_require(args.protocol, "--protocol"), packet / "paper" / "protocol.md")


def _copy_claims_stage1(args: argparse.Namespace, packet: Path) -> None:
    sources = _require(args.sources, "--sources")
    _validate_sources(sources)
    common.copy_file(sources, packet / "replicator" / "sources.json")
    common.copy_file(_require(args.scope, "--scope"), packet / "replicator" / "scope.md")
    common.copy_file(
        _require(args.claims, "--claims"), packet / "adversary" / "claims.md"
    )
    common.copy_file(
        _require(args.adversary_numbers, "--adversary-numbers"),
        packet / "adversary" / "numbers.csv",
    )
    common.copy_file(
        _require(args.adversary_inventory, "--adversary-inventory"),
        packet / "adversary" / "inventory.md",
    )
    if args.recomputed:
        _validate_json(Path(args.recomputed).expanduser(), "recomputed.json")
        common.copy_file(
            Path(args.recomputed).expanduser(), packet / "replicator" / "recomputed.json"
        )
    if args.adversary_design:
        common.copy_file(
            _require(args.adversary_design, "--adversary-design"),
            packet / "adversary" / "design.md",
        )
    if args.methodologist_design:
        design = _require(args.methodologist_design, "--methodologist-design")
        target = packet / "methodologist" / "design.yaml"
        common.copy_file(design, target)
        errors = common.check_design_file(target)
        if errors:
            raise SystemExit("[ERROR] design packet rejected:\n" + "\n".join(errors))


def _copy_claims_stage2(args: argparse.Namespace, packet: Path, current: Path) -> None:
    if not current.is_dir():
        raise SystemExit(f"[ERROR] --from-current requires an existing packet: {current}")
    manifest = current / "manifest.json"
    if not manifest.is_file():
        raise SystemExit(f"[ERROR] current packet has no manifest: {current}")
    data = common.load_json(manifest)
    if data.get("kind") != "claims" or data.get("stage") != 1:
        raise SystemExit("[ERROR] --from-current requires a claims stage-1 packet")

    for rel in (
        "replicator/sources.json",
        "replicator/scope.md",
        "replicator/recomputed.json",
        "adversary/claims.md",
        "adversary/numbers.csv",
        "adversary/inventory.md",
    ):
        common.copy_file(current / rel, packet / rel)
    for rel in ("adversary/design.md", "methodologist/design.yaml"):
        if (current / rel).is_file():
            common.copy_file(current / rel, packet / rel)

    if args.recomputed:
        _validate_json(Path(args.recomputed).expanduser(), "recomputed.json")
        common.copy_file(
            Path(args.recomputed).expanduser(), packet / "replicator" / "recomputed.json"
        )
    expected = _require(args.expected, "--expected")
    _validate_expected_csv(expected)
    common.copy_file(expected, packet / "replicator" / "expected.csv")
    stage1 = _require(args.stage1_report, "--stage1-report")
    _validate_json(stage1, "stage1_report.json")
    stage1_data = common.load_json(stage1)
    if stage1_data.get("packet_id") not in (None, data.get("packet_id")):
        raise SystemExit(
            "[ERROR] stage1_report.packet_id does not match the current stage-1 packet; "
            "refusing to build a mixed-stage packet"
        )
    common.copy_file(stage1, packet / "replicator" / "stage1_report.json")


def build(args: argparse.Namespace) -> Path:
    if args.kind == "paper" and args.stage is not None:
        raise SystemExit("[ERROR] --stage is only valid for claims packets")
    if args.kind == "claims" and args.stage not in (1, 2):
        raise SystemExit("[ERROR] claims packets require --stage 1 or --stage 2")

    project_root = Path(args.project_root).expanduser().resolve() if args.project_root else common.PROJECT_ROOT
    packet_root = common.resolve_packet_root(args.packet_root)
    current = common.packet_dir(args.kind, packet_root)
    if current.exists() and not args.force:
        raise SystemExit(f"[ERROR] current packet exists; pass --force to replace: {current}")

    parent_manifest: dict | None = None
    if args.kind == "claims" and args.stage == 2 and args.from_current:
        manifest_path = current / "manifest.json"
        if not manifest_path.is_file():
            raise SystemExit(f"[ERROR] --from-current requires an existing manifest: {manifest_path}")
        parent_manifest = common.load_json(manifest_path)
        if not isinstance(parent_manifest, dict) or parent_manifest.get("stage") != 1:
            raise SystemExit("[ERROR] --from-current requires a claims stage-1 manifest")

    lock_path = packet_root / f"review_{args.kind}.lock"
    staging = common.make_staging(packet_root, args.kind)
    try:
        with common.packet_lock(lock_path):
            if args.kind == "paper":
                _copy_paper(args, staging)
            elif args.stage == 1:
                if args.expected or args.stage1_report:
                    raise SystemExit("[ERROR] stage 1 must not contain expected/stage1-report files")
                _copy_claims_stage1(args, staging)
            else:
                _copy_claims_stage2(args, staging, current)

            if parent_manifest:
                topic = str(parent_manifest.get("topic") or args.topic)
                created_at = str(parent_manifest.get("created_at") or args.created_at or common.now_utc())
                packet_id = str(
                    parent_manifest.get("packet_id")
                    or common.packet_identity(args.kind, topic, created_at)
                )
            else:
                topic = args.topic
                created_at = args.created_at or common.now_utc()
                packet_id = common.packet_identity(args.kind, topic, created_at)
            _write_packet_meta(
                staging,
                packet_id=packet_id,
                kind=args.kind,
                stage=args.stage,
                topic=topic,
                created_at=created_at,
            )

            errors, warnings = common.scan_packet_text(staging)
            for warning in warnings:
                print(f"[WARN] {warning}")
            if errors:
                raise SystemExit("[ERROR] packet contains forbidden material:\n" + "\n".join(errors))

            manifest = common.build_manifest(
                kind=args.kind,
                stage=args.stage,
                topic=topic,
                created_at=created_at,
                project_root=project_root,
                packet_root=packet_root,
                packet=staging,
                packet_id=packet_id,
            )
            common.write_json(staging / "manifest.json", manifest)
            common.replace_current(staging, current)
        return current
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a cross-agent review packet")
    parser.add_argument("--kind", choices=("paper", "claims"), required=True)
    parser.add_argument("--topic", required=True, help="short topic id, e.g. adr108")
    parser.add_argument("--stage", type=int, choices=(1, 2), default=None)
    parser.add_argument("--packet-root", default=None)
    parser.add_argument("--project-root", default=None)
    parser.add_argument("--created-at", default=None, help="deterministic timestamp for tests")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--from-current", action="store_true")

    paper = parser.add_argument_group("paper inputs")
    paper.add_argument("--manuscript")
    paper.add_argument("--numbers")
    paper.add_argument("--inventory")
    paper.add_argument("--protocol")

    claims = parser.add_argument_group("claims inputs")
    claims.add_argument("--sources")
    claims.add_argument("--scope")
    claims.add_argument("--recomputed")
    claims.add_argument("--expected")
    claims.add_argument("--stage1-report")
    claims.add_argument("--claims")
    claims.add_argument("--adversary-numbers")
    claims.add_argument("--adversary-inventory")
    claims.add_argument("--adversary-design")
    claims.add_argument("--methodologist-design")

    args = parser.parse_args(argv)
    try:
        target = build(args)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    print(f"[OK] built {target}")
    manifest = common.load_json(target / "manifest.json")
    print(f"     packet_id={manifest['packet_id']}")
    print(f"     files={len(manifest['files'])}  stage={manifest['stage']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
