#!/usr/bin/env python3
"""One-screen status for the cross-agent review pipeline.

A fresh build agent should be able to run::

    python scripts/review/status.py

and see the registered agents, the current packet state, the next exact
commands, and the recent sessions.  No raw ``opencode api`` calls.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_review_packet  # noqa: E402
import common  # noqa: E402
import session_info  # noqa: E402


def _load_frontmatter(path: Path) -> dict:
    try:
        import yaml  # type: ignore
    except ImportError:
        return {}
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    try:
        data = yaml.safe_load(parts[1])
    except Exception:  # noqa: BLE001 - status must not crash on a bad agent file
        return {}
    return data if isinstance(data, dict) else {}


def _list_agents() -> list[dict]:
    base = common.PROJECT_ROOT.parent / ".opencode" / "agents"
    agents = []
    for path in sorted(base.glob("*.md")):
        meta = _load_frontmatter(path)
        agents.append(
            {
                "id": path.stem,
                "mode": meta.get("mode", "primary"),
                "model": meta.get("model", "inherit"),
                "steps": meta.get("steps"),
                "description": (meta.get("description") or "").strip(),
            }
        )
    return agents


def _list_commands() -> list[dict]:
    base = common.PROJECT_ROOT.parent / ".opencode" / "commands"
    commands = []
    for path in sorted(base.glob("*.md")):
        meta = _load_frontmatter(path)
        commands.append(
            {
                "id": "/" + path.stem,
                "agent": meta.get("agent"),
                "subagent": meta.get("subagent"),
                "description": (meta.get("description") or "").strip(),
            }
        )
    return commands


def _packet_state(root: Path, kind: str) -> tuple[Path, str | None, list[str]]:
    packet = common.packet_dir(kind, root)
    if not packet.is_dir():
        return packet, None, []
    manifest_path = packet / "manifest.json"
    stage = None
    if manifest_path.is_file():
        try:
            manifest = common.load_json(manifest_path)
            stage = manifest.get("stage")
        except Exception:  # noqa: BLE001 - checker will report the bad manifest
            stage = None
    if kind == "claims" and stage not in (1, 2):
        return packet, stage, ["claims manifest missing or has an invalid stage"]
    errors = check_review_packet.check(kind, stage, root)
    return packet, stage, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show cross-agent review pipeline status")
    parser.add_argument("--packet-root", default=None)
    parser.add_argument("--sessions", type=int, default=5)
    args = parser.parse_args(argv)

    root = common.resolve_packet_root(args.packet_root)
    print("== Review agents ==")
    agents = _list_agents()
    for agent in agents:
        steps = f"steps={agent['steps']}" if agent["steps"] else "steps=default"
        print(
            f"{agent['id']:<20} {agent['mode']:<10} {agent['model']:<28} {steps:<14} "
            f"{agent['description'][:80]}"
        )
    if not any(agent["id"] == "methodologist" for agent in agents):
        print("methodologist         MISSING (formal training-window go/no-go is blocked)")

    print("\n== Commands ==")
    for command in _list_commands():
        print(
            f"{command['id']:<22} agent={command['agent'] or '-':<18} "
            f"subagent={command['subagent'] or '-':<6} {command['description'][:70]}"
        )

    print("\n== Packet state ==")
    paper, paper_stage, paper_errors = _packet_state(root, "paper")
    if not paper.is_dir():
        print("paper : absent")
    else:
        print(f"paper : present  stage={paper_stage}  checker={'PASS' if not paper_errors else 'FAIL'}")
        for error in paper_errors[:5]:
            print(f"        - {error}")

    claims, claims_stage, claims_errors = _packet_state(root, "claims")
    if not claims.is_dir():
        print("claims: absent")
    else:
        print(
            f"claims: present  stage={claims_stage}  checker={'PASS' if not claims_errors else 'FAIL'}"
        )
        for error in claims_errors[:5]:
            print(f"        - {error}")

    print("\n== Next ==")
    if not paper.is_dir():
        print(
            "paper: python scripts/review/build_review_packet.py --kind paper --topic <topic> "
            "--manuscript <main.tex> --numbers <numbers.csv> --inventory <inventory.md> "
            "--protocol <protocol.md> --force"
        )
    else:
        print(f"paper: /paper-baseline {paper}")
        print(f"       /paper-condition {paper}")
        print(f"       /paper-claim {paper}")
    if not claims.is_dir():
        print(
            "claims: python scripts/review/build_review_packet.py --kind claims --stage 1 "
            "--topic <topic> --sources <sources.json> --scope <scope.md> --claims <claims.md> "
            "--adversary-numbers <numbers.csv> --adversary-inventory <inventory.md> --force"
        )
    elif claims_stage == 1:
        print(f"claims: python scripts/review/verify_numbers.py --spec {claims / 'replicator' / 'sources.json'} --out {claims / 'replicator' / 'recomputed.json'}")
        print("        python scripts/review/refresh_packet_manifest.py --kind claims --stage 1")
        print("        python scripts/review/check_review_packet.py --kind claims --stage 1")
        print(f"        /claims-verify {claims}")
    else:
        print(f"claims: /claims-verify {claims}")
        print(f"        /claims-challenge {claims}")

    print("\n== Read first ==")
    print("AGENTS.md -> skill `cross-agent-review` -> docs/rules/CROSS_AGENT_REVIEW.md §十")

    print("\n== Recent sessions ==")
    try:
        for session in session_info.list_sessions(args.sessions):
            print(f"{session.get('id')}  {session.get('updated')}  {session.get('title')}")
    except Exception as exc:  # noqa: BLE001 - status output should not fail
        print(f"[WARN] session list unavailable: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
