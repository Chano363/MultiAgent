"""Check teammate staged paths or review a branch diff from a trusted checkout."""

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OWNERS = {"xmc-dev": "xmc", "zba-dev": "zba", "zba": "zba"}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def violations(branch, *revisions):
    owner = OWNERS[branch]
    prefixes = (
        f"traffic_rl_project/docs/reports/team/{owner}/".encode(),
        f"traffic_rl_project/tools/team/{owner}/".encode(),
    )
    # Disable rename detection so that both the source and destination are checked.
    raw = git("diff", "--raw", "-z", "--no-renames", "--ignore-submodules=none",
              *revisions, "--")
    fields = raw.split(b"\0")[:-1]
    for i in range(0, len(fields), 2):
        header, path = fields[i:i + 2]
        mode = header.split()[1]
        if not path.startswith(prefixes) or mode not in (b"100644", b"100755", b"000000"):
            yield path.decode("utf-8", errors="backslashreplace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", choices=OWNERS)
    parser.add_argument("--base")
    parser.add_argument("--head")
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("review requires --branch, --base and --head together")
        branch = args.branch
        base, head = (
            git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").strip().decode()
            for ref in (args.base, args.head)
        )
        revisions = [f"{base}...{head}"]
    else:
        branch = git("branch", "--show-current").strip().decode()
        if branch not in OWNERS:
            print("[SKIP] 非队友分支或分离 HEAD，未检查队友路径")
            return 0
        revisions = ["--cached"]
    blocked = list(violations(branch, *revisions))
    for path in blocked:
        print(f"[FAIL] {branch}: 越界路径或非普通文件 {path!r}")
    if blocked:
        return 1
    print(f"[OK] {branch}: 交付路径检查通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
