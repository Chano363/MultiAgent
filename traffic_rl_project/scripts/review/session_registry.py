#!/usr/bin/env python3
"""Collect actual agent/model/cost for review sessions into one registry file.

Usage::

    python scripts/review/session_registry.py --ids ses_a ses_b --out registry.json

The registry records what actually ran, not what the prompt claimed.  Use it
after the review reports are back; pair each session with its role manually.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import session_info  # noqa: E402


def build_registry(ids: list[str]) -> dict:
    sessions = []
    for session_id in ids:
        summary = session_info.summarize(session_id)
        sessions.append(summary)
    return {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "sessions": sessions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect review session metadata")
    parser.add_argument("--ids", nargs="+", required=True, help="session ids (ses_...)")
    parser.add_argument("--out", required=True, help="registry JSON path")
    args = parser.parse_args(argv)

    try:
        registry = build_registry(args.ids)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"[OK] wrote {out}")
    for session in registry["sessions"]:
        print(
            f"{session['session_id']}  {session['agent']}  {session['model']}  "
            f"cost={session['cost']}  messages={session['messages']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
