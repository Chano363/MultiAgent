#!/usr/bin/env python3
"""Refresh a packet manifest after a generated artifact is added.

The stage-1 flow is: build packet -> run verify_numbers.py (writes
replicator/recomputed.json) -> refresh manifest -> check packet.  The
refresh step is explicit so the hash gate stays meaningful: the checker must
see every generated file in the manifest.

Usage::

    python scripts/review/refresh_packet_manifest.py --kind claims --stage 1
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402


def refresh(kind: str, stage: int | None, packet_root: Path) -> Path:
    current = common.packet_dir(kind, packet_root)
    manifest_path = current / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"[ERROR] manifest not found: {manifest_path}")
    manifest = common.load_json(manifest_path)
    if not isinstance(manifest, dict):
        raise SystemExit("[ERROR] manifest must be a JSON object")
    if manifest.get("kind") != kind or manifest.get("stage") != stage:
        raise SystemExit("[ERROR] manifest kind/stage does not match the requested packet")

    for link in common.iter_link_like(current):
        rel = common.relative_posix(link, current)
        raise SystemExit(f"[ERROR] refusing to refresh with a symlink/junction: {rel}")

    files = []
    for path in sorted(common.iter_files(current)):
        if path.name == "manifest.json":
            continue
        rel = common.relative_posix(path, current)
        reason = common.forbidden_path_reason(rel)
        if reason:
            raise SystemExit(f"[ERROR] refusing to add {rel}: {reason}")
        if not common.is_within(path, current):
            raise SystemExit(f"[ERROR] refusing to add {rel}: outside packet root")
        files.append(
            {
                "path": rel,
                "sha256": common.sha256_file(path),
                "bytes": path.stat().st_size,
            }
        )
    manifest["files"] = files
    common.write_json(manifest_path, manifest)
    return current


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh a review packet manifest")
    parser.add_argument("--kind", choices=("paper", "claims"), required=True)
    parser.add_argument("--stage", type=int, choices=(1, 2), default=None)
    parser.add_argument("--packet-root", default=None)
    args = parser.parse_args(argv)
    if args.kind == "paper" and args.stage is not None:
        parser.error("--stage is only valid for claims packets")
    if args.kind == "claims" and args.stage not in (1, 2):
        parser.error("claims packets require --stage 1 or --stage 2")
    root = common.resolve_packet_root(args.packet_root)
    try:
        target = refresh(args.kind, args.stage, root)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    print(f"[OK] refreshed manifest: {target / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
