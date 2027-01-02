#!/usr/bin/env python3
"""Shared helpers for the cross-agent review pipeline.

Design notes
------------
* Stdlib only at import time.  NumPy/PyYAML are imported lazily by callers.
* No project imports: the packet builder/checker must run in a clean shell.
* Path safety is part of the contract.  A packet is not trusted merely
  because its file names look harmless; every file must resolve inside the
  packet root and must not be a symlink, junction, or hard link.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PACKET_ROOT = (
    Path.home() / "AppData" / "Local" / "Temp" / "opencode"
    if os.name == "nt"
    else Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "opencode"
)
PACKET_DIRS = {
    "paper": "review_packet_paper_current",
    "claims": "review_packet_claims_current",
}

# Hard failures: a packet must never contain these paths/names.
FORBIDDEN_PATH_PREFIXES = (
    "docs/logs/",
    "docs/reports/",
    "docs/submission/",
    "docs/knowledge/",
    "docs/rules/",
    "docs/papers/",
    "outputs/",
    "checkpoints/",
    "configs/",
    "src/",
)
FORBIDDEN_NAMES = {
    "PROJECT_PIPELINE.md",
    "CLAIM_EVIDENCE.md",
    "DECISIONS.md",
}
FORBIDDEN_NAME_PREFIXES = (
    "ADR-",
    "HANDOFF_",
    "DIAGNOSTICS",
    "PROGRESS_",
    "DECISIONS_",
)

# Hard failures in text payloads: these indicate narrative/decision leakage.
FORBIDDEN_TEXT_PATTERNS = (
    "CLAIM_EVIDENCE",
    "PROJECT_PIPELINE",
    "DECISIONS.md",
    "docs/logs",
    "docs/reports",
    "docs/submission",
    "docs/knowledge",
    "docs/rules",
    "DIAGNOSTICS",
    "PROGRESS_20",
    "HANDOFF_",
)
# ADR identifiers are not automatically narrative leakage (a claim may cite
# ADR-108 as an object id).  They are warnings by default and become hard
# failures with --strict-text.
ADR_PATTERN = "ADR-"

TEXT_SUFFIXES = {
    ".md", ".txt", ".csv", ".json", ".yaml", ".yml", ".tex", ".py", ".log",
}
BINARY_SUFFIXES = {
    ".pdf", ".npz", ".npy", ".png", ".jpg", ".jpeg", ".zip", ".gz", ".pt",
    ".pkl", ".ckpt",
}

EXCLUDED_PATTERNS = [
    "docs/logs/**",
    "docs/reports/**",
    "docs/submission/**",
    "docs/knowledge/**",
    "docs/rules/**",
    "docs/papers/**",
    "outputs/**",
    "checkpoints/**",
    "configs/**",
    "src/**",
    "**/PROJECT_PIPELINE.md",
    "**/CLAIM_EVIDENCE.md",
    "**/DECISIONS.md",
    "**/DECISIONS_*.md",
    "**/ADR-*",
    "**/HANDOFF_*",
    "**/DIAGNOSTICS*",
    "**/PROGRESS_*",
]

DESIGN_ALLOWED_KEYS = {
    "schema_version",
    "protocol",
    "plant",
    "dt",
    "seeds",
    "sample_size",
    "metrics",
    "criteria",
    "comparisons",
    "ablation_plan",
    "notes",
}
DESIGN_FORBIDDEN_TOP_KEYS = {
    "results",
    "findings",
    "main_table",
    "significance",
    "p_values",
    "outcomes",
}


# ---------------------------------------------------------------------------
# Paths and packet locations
# ---------------------------------------------------------------------------


def resolve_packet_root(value: str | None) -> Path:
    """Resolve a packet root, expanding ``~`` for portability."""
    root = Path(value).expanduser() if value else DEFAULT_PACKET_ROOT
    return root.resolve()


def packet_dir(kind: str, packet_root: Path) -> Path:
    try:
        name = PACKET_DIRS[kind]
    except KeyError as exc:
        raise ValueError(f"unknown packet kind: {kind}") from exc
    return packet_root / name


def is_within(path: Path, root: Path) -> bool:
    """True if ``path`` resolves inside ``root`` (symlinks followed)."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, RuntimeError, ValueError):
        return False


def is_link_like(path: Path) -> bool:
    """Detect symlinks, Windows junctions, and other reparse points."""
    try:
        if path.is_symlink():
            return True
        st = path.stat(follow_symlinks=False)
    except OSError:
        return True
    if os.name == "nt":
        attrs = getattr(st, "st_file_attributes", 0)
        reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return bool(attrs & reparse)
    return False


def has_multiple_links(path: Path) -> bool:
    """Reject hard links in packets: they can alias files outside the root."""
    try:
        return path.stat(follow_symlinks=False).st_nlink > 1
    except OSError:
        return True


def relative_posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def iter_link_like(root: Path) -> Iterator[Path]:
    """Yield symlinks/junctions at any depth without descending into them."""
    for dirpath, dirs, files in os.walk(root, followlinks=False):
        for name in list(dirs):
            path = Path(dirpath) / name
            if is_link_like(path):
                yield path
                dirs.remove(name)
        for name in files:
            path = Path(dirpath) / name
            if is_link_like(path):
                yield path


def iter_files(root: Path) -> Iterator[Path]:
    """Yield regular files, pruning symlinks/junctions instead of following them."""
    for dirpath, dirs, files in os.walk(root, followlinks=False):
        for name in list(dirs):
            if is_link_like(Path(dirpath) / name):
                dirs.remove(name)
        for name in files:
            path = Path(dirpath) / name
            if not is_link_like(path):
                yield path


# ---------------------------------------------------------------------------
# Hashing, JSON, git, environment
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    # utf-8-sig tolerates the BOM that Windows PowerShell's Set-Content adds.
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def git_info(root: Path) -> dict[str, Any]:
    """Best-effort git provenance; returns nulls outside a git repo."""
    try:
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            check=True, capture_output=True, text=True, timeout=10,
        ).stdout.strip()
        return {"git_commit": commit or None, "git_dirty": bool(status)}
    except (OSError, subprocess.SubprocessError):
        return {"git_commit": None, "git_dirty": None}


def env_info() -> dict[str, Any]:
    info: dict[str, Any] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.node(),
    }
    for name in ("numpy", "pandas", "scipy", "yaml"):
        try:
            module = __import__(name)
            info[name] = getattr(module, "__version__", None)
        except Exception:  # noqa: BLE001 - optional diagnostics only
            info[name] = None
    return info


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sanitize_topic(topic: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in topic.strip())
    safe = safe.strip("._-")
    if not safe:
        raise ValueError("topic must contain at least one alphanumeric character")
    return safe[:80]


# ---------------------------------------------------------------------------
# Forbidden content
# ---------------------------------------------------------------------------


def forbidden_path_reason(rel_path: str) -> str | None:
    rel = rel_path.replace("\\", "/").lstrip("./")
    parts = rel.split("/")
    for prefix in FORBIDDEN_PATH_PREFIXES:
        prefix_parts = prefix.rstrip("/").split("/")
        size = len(prefix_parts)
        for index in range(len(parts) - size + 1):
            if parts[index:index + size] == prefix_parts:
                return f"forbidden path segment: {prefix}"
    name = parts[-1]
    if name in FORBIDDEN_NAMES:
        return f"forbidden file name: {name}"
    for prefix in FORBIDDEN_NAME_PREFIXES:
        if name.startswith(prefix):
            return f"forbidden file name prefix: {prefix}"
    return None


def forbidden_text_reason(text: str) -> str | None:
    for pattern in FORBIDDEN_TEXT_PATTERNS:
        if pattern in text:
            return f"forbidden text: {pattern}"
    return None


def scan_packet_text(root: Path) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for text leaked into a packet."""
    errors: list[str] = []
    warnings: list[str] = []
    for path in sorted(iter_files(root)):
        if path.name == "manifest.json":
            continue
        suffix = path.suffix.lower()
        if suffix in BINARY_SUFFIXES or suffix not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[: 2 * 1024 * 1024]
        except OSError as exc:
            errors.append(f"cannot read {relative_posix(path, root)}: {exc}")
            continue
        rel = relative_posix(path, root)
        reason = forbidden_text_reason(text)
        if reason:
            errors.append(f"{rel}: {reason}")
        if ADR_PATTERN in text:
            warnings.append(f"{rel}: contains an ADR identifier (warning; use --strict-text to fail)")
    return errors, warnings


def check_design_file(path: Path) -> list[str]:
    """Validate the structured design packet used by a future Methodologist."""
    errors: list[str] = []
    try:
        import yaml  # type: ignore
    except ImportError:
        return [f"{path.name}: PyYAML is required to validate the design packet"]
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - report, do not crash the gate
        return [f"{path.name}: invalid YAML: {exc}"]
    if not isinstance(data, dict):
        return [f"{path.name}: design packet must be a mapping"]
    extra = set(data) - DESIGN_ALLOWED_KEYS
    if extra:
        errors.append(f"{path.name}: unknown top-level keys: {sorted(extra)}")
    forbidden = set(data) & DESIGN_FORBIDDEN_TOP_KEYS
    if forbidden:
        errors.append(f"{path.name}: result fields are forbidden: {sorted(forbidden)}")
    return errors


# ---------------------------------------------------------------------------
# Required files
# ---------------------------------------------------------------------------


def required_files(kind: str, stage: int | None) -> list[str]:
    if kind == "paper":
        return [
            "paper/numbers.csv",
            "paper/run_inventory.md",
            "paper/protocol.md",
        ]
    if kind != "claims":
        raise ValueError(f"unknown packet kind: {kind}")
    base = [
        "replicator/sources.json",
        "replicator/scope.md",
        "adversary/claims.md",
        "adversary/numbers.csv",
        "adversary/inventory.md",
    ]
    if stage == 1:
        return base + ["replicator/recomputed.json"]
    if stage == 2:
        return base + [
            "replicator/recomputed.json",
            "replicator/expected.csv",
            "replicator/stage1_report.json",
        ]
    raise ValueError("claims packets require stage 1 or 2")


def manuscript_path(packet: Path) -> Path | None:
    for suffix in (".md", ".tex", ".pdf"):
        candidate = packet / "paper" / f"manuscript{suffix}"
        if candidate.exists():
            return candidate
    return None


# ---------------------------------------------------------------------------
# Atomic packet replacement + lock
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def packet_lock(path: Path) -> Iterator[None]:
    """Cross-process lock; fail rather than overwrite a running review."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = None
    acquired = False
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        acquired = True
        os.write(fd, str(os.getpid()).encode("ascii"))
        os.close(fd)
        fd = None
        yield
    except FileExistsError as exc:
        raise RuntimeError(
            f"packet lock exists: {path} (another review is running; remove it only if stale)"
        ) from exc
    finally:
        if fd is not None:
            os.close(fd)
        if acquired:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path)


def replace_current(staging: Path, target: Path) -> None:
    """Replace the stable *_current directory with a freshly built staging dir."""
    if target.exists():
        shutil.rmtree(target)
    os.replace(staging, target)


def make_staging(packet_root: Path, kind: str) -> Path:
    packet_root.mkdir(parents=True, exist_ok=True)
    return packet_root / f".staging_{kind}_{uuid.uuid4().hex}"


def copy_file(source: Path, target: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(f"input file not found: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def packet_identity(kind: str, topic: str, created_at: str) -> str:
    return f"{kind}_{sanitize_topic(topic)}_{created_at}"


def build_manifest(
    *,
    kind: str,
    stage: int | None,
    topic: str,
    created_at: str,
    project_root: Path,
    packet_root: Path,
    packet: Path,
    packet_id: str | None = None,
) -> dict[str, Any]:
    files = []
    for path in sorted(iter_files(packet)):
        if path.name == "manifest.json":
            continue
        rel = relative_posix(path, packet)
        files.append(
            {
                "path": rel,
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
        )
    info = git_info(project_root)
    return {
        "schema_version": "1.0",
        "packet_id": packet_id or packet_identity(kind, topic, created_at),
        "kind": kind,
        "stage": stage,
        "topic": sanitize_topic(topic),
        "created_at": created_at,
        "project_root": str(project_root.resolve()),
        "packet_root": str(packet_root.resolve()),
        "git_commit": info["git_commit"],
        "git_dirty": info["git_dirty"],
        "files": files,
        "excluded": EXCLUDED_PATTERNS,
    }
