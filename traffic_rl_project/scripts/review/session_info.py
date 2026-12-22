#!/usr/bin/env python3
"""Session inspector for the cross-agent review pipeline.

Wraps the official OpenCode CLI so a build agent does not need to remember
``opencode session export`` / ``opencode api`` invocations.

Usage::

    python scripts/review/session_info.py --list
    python scripts/review/session_info.py ses_xxx
    python scripts/review/session_info.py ses_xxx --json

The ``info`` block of ``session export`` contains the actual ``agent`` and
``model`` that ran, which is what we need for the registry; prose summaries
are not evidence.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def find_opencode() -> str:
    """Locate the CLI without assuming the Python PATH includes npm bin."""
    candidates: list[str | None] = [os.environ.get("OPENCODE_BIN")]
    candidates.extend([shutil.which("opencode.cmd"), shutil.which("opencode")])
    if os.name == "nt":
        candidates.append(str(Path.home() / "AppData" / "Roaming" / "npm" / "opencode.cmd"))
    else:
        candidates.append(str(Path.home() / ".local" / "bin" / "opencode"))
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return str(candidate)
    raise FileNotFoundError(
        "opencode CLI not found; set OPENCODE_BIN to the executable or install OpenCode"
    )


def _run(args: list[str]) -> str:
    binary = find_opencode()
    completed = subprocess.run(
        [binary, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"opencode {' '.join(args)} failed (rc={completed.returncode}): "
            f"{(completed.stderr or completed.stdout)[:1000]}"
        )
    return completed.stdout


def list_sessions(limit: int = 10) -> list[dict[str, Any]]:
    data = json.loads(_run(["session", "list", "--format", "json", "-n", str(limit)]))
    if not isinstance(data, list):
        raise RuntimeError("unexpected session list payload")
    return data


def export_session(session_id: str) -> dict[str, Any]:
    data = json.loads(_run(["session", "export", session_id]))
    if not isinstance(data, dict) or "info" not in data:
        raise RuntimeError("unexpected session export payload")
    return data


def _iso(ms: int | float | None) -> str | None:
    if not ms:
        return None
    return datetime.fromtimestamp(float(ms) / 1000, tz=timezone.utc).isoformat()


def summarize(session_id: str) -> dict[str, Any]:
    data = export_session(session_id)
    info = data.get("info", {})
    model = info.get("model") or {}
    tokens = info.get("tokens") or {}
    return {
        "session_id": info.get("id", session_id),
        "parent_id": info.get("parentID"),
        "title": info.get("title"),
        "agent": info.get("agent"),
        "model": f"{model.get('providerID', '?')}/{model.get('id', '?')}",
        "model_variant": model.get("variant"),
        "cost": info.get("cost"),
        "tokens": tokens,
        "outcome": info.get("outcome"),
        "created": _iso((info.get("time") or {}).get("created")),
        "updated": _iso((info.get("time") or {}).get("updated")),
        "messages": len(data.get("messages", [])),
        "location": (info.get("location") or {}).get("directory"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect OpenCode sessions for the review registry")
    parser.add_argument("session_id", nargs="?", help="session id, e.g. ses_...")
    parser.add_argument("--list", action="store_true", help="list recent top-level sessions")
    parser.add_argument("--limit", type=int, default=10, help="number of sessions to list")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args(argv)

    try:
        if args.list:
            sessions = list_sessions(args.limit)
            if args.json:
                print(json.dumps(sessions, ensure_ascii=False, indent=2))
                return 0
            for session in sessions:
                print(
                    f"{session.get('id')}  {session.get('updated')}  {session.get('title')}"
                )
            return 0
        if not args.session_id:
            parser.error("provide a session id or --list")
        summary = summarize(args.session_id)
        if args.json:
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0
        print(f"session_id : {summary['session_id']}")
        print(f"parent_id  : {summary['parent_id']}")
        print(f"title      : {summary['title']}")
        print(f"agent      : {summary['agent']}")
        print(f"model      : {summary['model']} ({summary['model_variant']})")
        print(f"cost       : {summary['cost']}")
        print(f"tokens     : {json.dumps(summary['tokens'], ensure_ascii=False)}")
        print(f"outcome    : {summary['outcome']}")
        print(f"created    : {summary['created']}")
        print(f"updated    : {summary['updated']}")
        print(f"messages   : {summary['messages']}")
        print(f"location   : {summary['location']}")
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
