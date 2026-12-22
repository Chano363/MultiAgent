"""Negative tests for the v0 cross-agent review pipeline.

These tests are the acceptance gate for the packet builder/checker and the
JSON report contract.  They deliberately create invalid packets: a guard that
cannot fail is not a guard.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "scripts" / "review"


def run_script(name: str, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(REVIEW / name), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


@pytest.fixture()
def workspace(tmp_path: Path) -> dict[str, Path]:
    project = tmp_path / "project"
    packets = tmp_path / "packets"
    (project / "outputs" / "run").mkdir(parents=True)
    (project / "configs").mkdir()
    (project / "outputs" / "run" / "result.json").write_text(
        json.dumps({"value": 1.5, "peak_kN": 1200.0}), encoding="utf-8"
    )
    (project / "configs" / "exp.yaml").write_text("seed: 0\n", encoding="utf-8")
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "manuscript.md").write_text("# Test manuscript\n", encoding="utf-8")
    (inputs / "numbers.csv").write_text("id,value\nR1,1.5\n", encoding="utf-8")
    (inputs / "inventory.md").write_text("- run A: done\n- run B: not done\n", encoding="utf-8")
    (inputs / "protocol.md").write_text("plant: test; dt: 0.1\n", encoding="utf-8")
    return {"project": project, "packets": packets, "inputs": inputs, "tmp": tmp_path}


def build_paper(ws: dict[str, Path], force: bool = True) -> subprocess.CompletedProcess:
    inputs = ws["inputs"]
    return run_script(
        "build_review_packet.py",
        "--kind", "paper", "--topic", "test",
        "--manuscript", str(inputs / "manuscript.md"),
        "--numbers", str(inputs / "numbers.csv"),
        "--inventory", str(inputs / "inventory.md"),
        "--protocol", str(inputs / "protocol.md"),
        "--packet-root", str(ws["packets"]),
        "--project-root", str(ws["project"]),
        "--created-at", "2026-12-05T00:00:00Z",
        *(["--force"] if force else []),
    )


def check_packet(ws: dict[str, Path], kind: str = "paper", stage: str | None = None) -> subprocess.CompletedProcess:
    args = ["--kind", kind, "--packet-root", str(ws["packets"])]
    if stage:
        args += ["--stage", stage]
    return run_script("check_review_packet.py", *args)


def test_paper_packet_build_and_check(workspace: dict[str, Path]) -> None:
    built = build_paper(workspace)
    assert built.returncode == 0, built.stderr
    checked = check_packet(workspace)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    packet = workspace["packets"] / "review_packet_paper_current"
    manifest = json.loads((packet / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["kind"] == "paper"
    assert manifest["stage"] is None
    assert {entry["path"] for entry in manifest["files"]} >= {
        "paper/manuscript.md", "paper/numbers.csv",
        "paper/run_inventory.md", "paper/protocol.md",
    }
    meta = json.loads((packet / "paper" / "packet_meta.json").read_text(encoding="utf-8"))
    assert meta["packet_id"] == manifest["packet_id"]
    assert meta["kind"] == "paper"


def test_checker_rejects_forbidden_file(workspace: dict[str, Path]) -> None:
    assert build_paper(workspace).returncode == 0
    (workspace["packets"] / "review_packet_paper_current" / "paper" / "ADR-999.md").write_text(
        "leak\n", encoding="utf-8"
    )
    checked = check_packet(workspace)
    assert checked.returncode == 1
    assert "forbidden file name prefix" in checked.stdout


def test_checker_rejects_hash_mismatch(workspace: dict[str, Path]) -> None:
    assert build_paper(workspace).returncode == 0
    numbers = workspace["packets"] / "review_packet_paper_current" / "paper" / "numbers.csv"
    numbers.write_text(numbers.read_text(encoding="utf-8") + "R2,2.0\n", encoding="utf-8")
    checked = check_packet(workspace)
    assert checked.returncode == 1
    assert "hash mismatch" in checked.stdout


def test_checker_rejects_extra_file(workspace: dict[str, Path]) -> None:
    assert build_paper(workspace).returncode == 0
    (workspace["packets"] / "review_packet_paper_current" / "paper" / "extra.md").write_text(
        "extra\n", encoding="utf-8"
    )
    checked = check_packet(workspace)
    assert checked.returncode == 1
    assert "unlisted file" in checked.stdout


def test_checker_rejects_symlink(workspace: dict[str, Path], tmp_path: Path) -> None:
    assert build_paper(workspace).returncode == 0
    outside = tmp_path / "outside.md"
    outside.write_text("outside\n", encoding="utf-8")
    protocol = workspace["packets"] / "review_packet_paper_current" / "paper" / "protocol.md"
    protocol.unlink()
    try:
        os.symlink(outside, protocol)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not permitted on this platform")
    checked = check_packet(workspace)
    assert checked.returncode == 1
    assert "symlink/junction" in checked.stdout


@pytest.mark.skipif(os.name != "nt", reason="Windows junction test")
def test_checker_rejects_directory_junction(workspace: dict[str, Path], tmp_path: Path) -> None:
    assert build_paper(workspace).returncode == 0
    link = workspace["packets"] / "review_packet_paper_current" / "paper" / "link_to_docs"
    target = tmp_path / "outside_dir"
    target.mkdir()
    (target / "PROGRESS_2026-12.md").write_text("leak\n", encoding="utf-8")
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        pytest.skip(f"junction creation failed: {result.stderr or result.stdout}")
    try:
        checked = check_packet(workspace)
        assert checked.returncode == 1
        assert "symlink/junction" in checked.stdout
    finally:
        subprocess.run(
            ["cmd", "/c", "rmdir", str(link)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )


@pytest.mark.skipif(os.name != "nt", reason="hard link test on Windows")
def test_checker_rejects_hardlink(workspace: dict[str, Path], tmp_path: Path) -> None:
    assert build_paper(workspace).returncode == 0
    protocol = workspace["packets"] / "review_packet_paper_current" / "paper" / "protocol.md"
    target = tmp_path / "outside.md"
    target.write_text("outside\n", encoding="utf-8")
    protocol.unlink()
    try:
        os.link(target, protocol)
    except OSError:
        pytest.skip("hard link creation is not permitted on this filesystem")
    checked = check_packet(workspace)
    assert checked.returncode == 1
    assert "hard-linked file" in checked.stdout


def test_checker_rejects_nested_outputs_and_logs(workspace: dict[str, Path]) -> None:
    assert build_paper(workspace).returncode == 0
    packet = workspace["packets"] / "review_packet_paper_current"
    (packet / "paper" / "outputs").mkdir()
    (packet / "paper" / "outputs" / "result.json").write_text("{}\n", encoding="utf-8")
    (packet / "paper" / "docs" / "logs").mkdir(parents=True)
    (packet / "paper" / "docs" / "logs" / "PROGRESS_2026-12.md").write_text(
        "leak\n", encoding="utf-8"
    )
    checked = check_packet(workspace)
    assert checked.returncode == 1
    assert "forbidden path segment: outputs/" in checked.stdout
    assert "forbidden path segment: docs/logs/" in checked.stdout


def test_builder_rejects_narrative_input(workspace: dict[str, Path]) -> None:
    (workspace["inputs"] / "protocol.md").write_text(
        "see CLAIM_EVIDENCE.md for the verdict\n", encoding="utf-8"
    )
    built = build_paper(workspace)
    assert built.returncode != 0
    assert "forbidden text" in (built.stdout + built.stderr)


def test_claims_two_stage_flow(workspace: dict[str, Path]) -> None:
    project = workspace["project"]
    inputs = workspace["inputs"]
    sources = {
        "schema_version": "1.0",
        "rows": [
            {
                "id": "R1",
                "description": "test value",
                "unit": "m",
                "tolerance": 0.01,
                "expected": 1.5,
                "source": {
                    "format": "json",
                    "path": "outputs/run/result.json",
                    "field": "value",
                    "op": "value",
                },
            }
        ],
    }
    (inputs / "sources.json").write_text(json.dumps(sources), encoding="utf-8")
    (inputs / "scope.md").write_text("scope: test\n", encoding="utf-8")
    (inputs / "claims.md").write_text("C1: the value is 1.5\n", encoding="utf-8")
    (inputs / "adversary-numbers.csv").write_text("id,value\nR1,1.5\n", encoding="utf-8")
    (inputs / "inventory.md").write_text("- run A: done\n", encoding="utf-8")
    (inputs / "expected.csv").write_text(
        "id,expected,tolerance,unit\nR1,1.5,0.01,m\n", encoding="utf-8"
    )
    stage1_report = {
        "schema_version": "1.0",
        "role": "archive-verifier",
        "packet_id": "test",
        "stage": 1,
        "rows": [],
        "coverage": "0/0",
        "issues": [],
    }
    (inputs / "stage1_report.json").write_text(json.dumps(stage1_report), encoding="utf-8")

    built = run_script(
        "build_review_packet.py",
        "--kind", "claims", "--stage", "1", "--topic", "test",
        "--sources", str(inputs / "sources.json"),
        "--scope", str(inputs / "scope.md"),
        "--claims", str(inputs / "claims.md"),
        "--adversary-numbers", str(inputs / "adversary-numbers.csv"),
        "--adversary-inventory", str(inputs / "inventory.md"),
        "--packet-root", str(workspace["packets"]),
        "--project-root", str(project),
        "--created-at", "2026-12-05T00:00:00Z",
        "--force",
    )
    assert built.returncode == 0, built.stderr
    packet = workspace["packets"] / "review_packet_claims_current"
    stage1_id = json.loads((packet / "manifest.json").read_text(encoding="utf-8"))["packet_id"]
    stage1_report["packet_id"] = stage1_id
    (inputs / "stage1_report.json").write_text(json.dumps(stage1_report), encoding="utf-8")
    assert check_packet(workspace, "claims", "1").returncode == 1  # recomputed missing
    verified = run_script(
        "verify_numbers.py",
        "--spec", str(packet / "replicator" / "sources.json"),
        "--project-root", str(project),
        "--out", str(packet / "replicator" / "recomputed.json"),
    )
    assert verified.returncode == 0, verified.stderr
    refreshed = run_script(
        "refresh_packet_manifest.py",
        "--kind", "claims", "--stage", "1",
        "--packet-root", str(workspace["packets"]),
    )
    assert refreshed.returncode == 0, refreshed.stderr
    assert check_packet(workspace, "claims", "1").returncode == 0

    stage2 = run_script(
        "build_review_packet.py",
        "--kind", "claims", "--stage", "2", "--topic", "test",
        "--from-current",
        "--expected", str(inputs / "expected.csv"),
        "--stage1-report", str(inputs / "stage1_report.json"),
        "--packet-root", str(workspace["packets"]),
        "--project-root", str(project),
        "--created-at", "2026-12-05T00:00:00Z",
        "--force",
    )
    assert stage2.returncode == 0, stage2.stderr
    assert check_packet(workspace, "claims", "2").returncode == 0
    assert (packet / "replicator" / "expected.csv").is_file()
    assert (packet / "replicator" / "stage1_report.json").is_file()
    stage2_manifest = json.loads((packet / "manifest.json").read_text(encoding="utf-8"))
    assert stage2_manifest["stage"] == 2
    assert stage2_manifest["packet_id"] == stage1_id
    for role in ("replicator", "adversary"):
        meta = json.loads((packet / role / "packet_meta.json").read_text(encoding="utf-8"))
        assert meta["packet_id"] == json.loads(
            (packet / "manifest.json").read_text(encoding="utf-8")
        )["packet_id"]


def test_validator_rejects_missing_evidence(workspace: dict[str, Path]) -> None:
    report = {
        "schema_version": "1.0",
        "role": "claim-adversary",
        "packet_id": "test",
        "findings": [
            {
                "id": "A1",
                "severity": "MAJOR",
                "evidence": {"file": "adversary/claims.md"},
                "status": "lead",
            }
        ],
    }
    path = workspace["tmp"] / "bad.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    result = run_script("validate_review_report.py", str(path))
    assert result.returncode == 1
    assert "needs line, field, or value" in result.stdout

    report["findings"][0]["evidence"]["line"] = 1
    path.write_text(json.dumps(report), encoding="utf-8")
    result = run_script("validate_review_report.py", str(path))
    assert result.returncode == 0, result.stdout + result.stderr


def test_validator_rejects_too_many_findings(workspace: dict[str, Path]) -> None:
    findings = [
        {
            "id": f"A{i}",
            "severity": "MINOR",
            "evidence": {"file": "adversary/claims.md", "line": i},
            "status": "lead",
        }
        for i in range(21)
    ]
    report = {
        "schema_version": "1.0",
        "role": "claim-adversary",
        "packet_id": "test",
        "findings": findings,
    }
    path = workspace["tmp"] / "too_many.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    result = run_script("validate_review_report.py", str(path))
    assert result.returncode == 1
    assert "maxItems" in result.stdout


def test_verifier_deterministic_and_path_safe(workspace: dict[str, Path]) -> None:
    spec = {
        "schema_version": "1.0",
        "rows": [
            {
                "id": "R1",
                "source": {
                    "format": "json",
                    "path": "outputs/run/result.json",
                    "field": "value",
                    "op": "value",
                },
                "unit": "m",
                "tolerance": 0.01,
                "expected": 1.5,
            }
        ],
    }
    spec_path = workspace["tmp"] / "sources.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    out1 = workspace["tmp"] / "out1.json"
    out2 = workspace["tmp"] / "out2.json"
    first = run_script(
        "verify_numbers.py", "--spec", str(spec_path),
        "--project-root", str(workspace["project"]), "--out", str(out1),
    )
    second = run_script(
        "verify_numbers.py", "--spec", str(spec_path),
        "--project-root", str(workspace["project"]), "--out", str(out2),
    )
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert out1.read_bytes() == out2.read_bytes()

    spec["rows"][0]["source"]["path"] = "docs/logs/decisions/DECISIONS.md"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    unsafe = run_script(
        "verify_numbers.py", "--spec", str(spec_path),
        "--project-root", str(workspace["project"]), "--out", str(workspace["tmp"] / "bad.json"),
    )
    assert unsafe.returncode == 1
    assert "UNTRACEABLE" in (workspace["tmp"] / "bad.json").read_text(encoding="utf-8")


def test_verifier_csv_and_text_sources(workspace: dict[str, Path]) -> None:
    run = workspace["project"] / "outputs" / "run"
    (run / "data.csv").write_text("id,value\n1,1\n2,2\n3,3\n", encoding="utf-8")
    (run / "run.log").write_text("header\nwall_clock_s=21639.2\n", encoding="utf-8")
    spec = {
        "schema_version": "1.0",
        "rows": [
            {
                "id": "R1",
                "unit": "unit",
                "tolerance": 0.01,
                "expected": 2.0,
                "source": {
                    "format": "csv", "path": "outputs/run/data.csv",
                    "column": "value", "op": "mean",
                },
            },
            {
                "id": "R2",
                "unit": "s",
                "tolerance": 0.01,
                "expected": 21639.2,
                "source": {
                    "format": "text", "path": "outputs/run/run.log",
                    "regex": r"wall_clock_s=([0-9.]+)", "group": 1, "op": "value",
                },
            },
        ],
    }
    spec_path = workspace["tmp"] / "csv_text_sources.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    out = workspace["tmp"] / "csv_text_out.json"
    result = run_script(
        "verify_numbers.py", "--spec", str(spec_path),
        "--project-root", str(workspace["project"]), "--out", str(out),
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["coverage"] == "2/2"
    assert {row["id"]: row["verdict"] for row in report["rows"]} == {"R1": "MATCH", "R2": "MATCH"}


def test_verifier_npz_source(workspace: dict[str, Path]) -> None:
    import numpy as np

    run = workspace["project"] / "outputs" / "run"
    np.savez(run / "data.npz", values=np.array([1.0, 2.0, 3.0]))
    spec = {
        "schema_version": "1.0",
        "rows": [
            {
                "id": "R1",
                "unit": "unit",
                "tolerance": 0.01,
                "expected": 2.0,
                "source": {
                    "format": "npz", "path": "outputs/run/data.npz",
                    "key": "values", "op": "mean",
                },
            }
        ],
    }
    spec_path = workspace["tmp"] / "npz_sources.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    out = workspace["tmp"] / "npz_out.json"
    result = run_script(
        "verify_numbers.py", "--spec", str(spec_path),
        "--project-root", str(workspace["project"]), "--out", str(out),
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["coverage"] == "1/1"
    assert report["rows"][0]["verdict"] == "MATCH"


def test_verifier_mean_diff_and_ratio(workspace: dict[str, Path]) -> None:
    run = workspace["project"] / "outputs" / "run"
    (run / "left.json").write_text(json.dumps({"value": 30.0}), encoding="utf-8")
    (run / "right.json").write_text(json.dumps({"value": 25.0}), encoding="utf-8")
    left = [{"format": "json", "path": "outputs/run/left.json", "field": "value"}]
    right = [{"format": "json", "path": "outputs/run/right.json", "field": "value"}]
    spec = {
        "schema_version": "1.0",
        "rows": [
            {
                "id": "diff", "left": left, "right": right, "op": "mean_diff",
                "tolerance": 0.01, "expected": 5.0,
            },
            {
                "id": "ratio", "left": left, "right": right, "op": "ratio",
                "tolerance": 0.01, "expected": 1.2,
            },
        ],
    }
    spec_path = workspace["tmp"] / "diff_ratio_sources.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    out = workspace["tmp"] / "diff_ratio_out.json"
    result = run_script(
        "verify_numbers.py", "--spec", str(spec_path),
        "--project-root", str(workspace["project"]), "--out", str(out),
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["coverage"] == "2/2"
    assert {row["id"]: row["verdict"] for row in report["rows"]} == {
        "diff": "MATCH", "ratio": "MATCH",
    }


def test_validator_fallback_schema() -> None:
    import importlib.util

    path = ROOT / "scripts" / "review" / "validate_review_report.py"
    spec = importlib.util.spec_from_file_location("vrr_fallback", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    schema = {
        "type": "object",
        "required": ["x"],
        "properties": {"x": {"enum": ["ok"]}},
        "additionalProperties": False,
    }
    assert module._fallback_validate({"x": "bad"}, schema)
    assert module._fallback_validate({}, schema)
    assert not module._fallback_validate({"x": "ok"}, schema)


def test_verifier_rejects_derived_tier(workspace: dict[str, Path]) -> None:
    spec = {
        "schema_version": "1.0",
        "rows": [
            {
                "id": "R1",
                "source": {
                    "format": "json",
                    "path": "outputs/run/result.json",
                    "field": "value",
                    "op": "value",
                    "tier": "derived",
                },
            }
        ],
    }
    spec_path = workspace["tmp"] / "derived_sources.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    out = workspace["tmp"] / "derived_out.json"
    result = run_script(
        "verify_numbers.py", "--spec", str(spec_path),
        "--project-root", str(workspace["project"]), "--out", str(out),
    )
    assert result.returncode == 1
    assert "UNTRACEABLE" in out.read_text(encoding="utf-8")


def test_builder_rejects_methodologist_results(workspace: dict[str, Path]) -> None:
    inputs = workspace["inputs"]
    design = inputs / "design.yaml"
    design.write_text("protocol: test\nresults:\n  gap: 1.0\n", encoding="utf-8")
    (inputs / "sources.json").write_text(json.dumps({"rows": []}), encoding="utf-8")
    (inputs / "scope.md").write_text("scope: test\n", encoding="utf-8")
    (inputs / "claims.md").write_text("C1: test\n", encoding="utf-8")
    (inputs / "adversary-numbers.csv").write_text("id,value\nR1,1.0\n", encoding="utf-8")
    built = run_script(
        "build_review_packet.py",
        "--kind", "claims", "--stage", "1", "--topic", "test",
        "--sources", str(workspace["inputs"] / "sources.json"),
        "--scope", str(workspace["inputs"] / "scope.md"),
        "--claims", str(workspace["inputs"] / "claims.md"),
        "--adversary-numbers", str(workspace["inputs"] / "adversary-numbers.csv"),
        "--adversary-inventory", str(workspace["inputs"] / "inventory.md"),
        "--methodologist-design", str(design),
        "--packet-root", str(workspace["packets"]),
        "--project-root", str(workspace["project"]),
        "--force",
    )
    assert built.returncode != 0
    assert "forbidden" in (built.stdout + built.stderr)
