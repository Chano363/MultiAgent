#!/usr/bin/env python3
"""Validate an agent review report against the JSON contract.

The contract is deliberately small so the parent can reject malformed output
instead of hand-parsing prose.  ``jsonschema`` is used when available; the
built-in fallback covers the keywords used by the two shipped schemas.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"
REVIEW_SCHEMA = SCHEMA_DIR / "review_report.schema.json"
VERIFICATION_SCHEMA = SCHEMA_DIR / "verification_report.schema.json"


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "null":
        return value is None
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    return True


def _fallback_validate(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    errors: list[str] = []
    expected_type = schema.get("type")
    if expected_type is not None:
        types = expected_type if isinstance(expected_type, list) else [expected_type]
        if not any(_type_ok(value, item) for item in types):
            errors.append(f"{path}: expected type {types}, got {type(value).__name__}")
            return errors
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {value!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value {value!r} not in enum {schema['enum']!r}")
    if isinstance(value, str) and "minLength" in schema:
        if len(value) < int(schema["minLength"]):
            errors.append(f"{path}: string shorter than {schema['minLength']}")
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > int(schema["maxItems"]):
            errors.append(f"{path}: {len(value)} items exceeds maxItems {schema['maxItems']}")
        if "items" in schema:
            for index, item in enumerate(value):
                errors.extend(_fallback_validate(item, schema["items"], f"{path}[{index}]"))
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required key {key!r}")
        if schema.get("additionalProperties") is False:
            extra = set(value) - set(properties)
            if extra:
                errors.append(f"{path}: unexpected keys {sorted(extra)}")
        for key, item in value.items():
            if key in properties:
                errors.extend(_fallback_validate(item, properties[key], f"{path}.{key}"))
    return errors


def validate(report: dict[str, Any], role: str, require_lead: bool) -> list[str]:
    schema_path = VERIFICATION_SCHEMA if role == "archive-verifier" else REVIEW_SCHEMA
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    try:
        import jsonschema  # type: ignore

        validator = jsonschema.Draft202012Validator(schema)
        errors = []
        for err in validator.iter_errors(report):
            where = "/".join(map(str, err.path)) or "$"
            if err.validator == "maxItems":
                errors.append(f"{where}: too many items (maxItems={err.validator_value})")
            else:
                errors.append(f"{where}: {err.message}")
    except ImportError:
        errors = _fallback_validate(report, schema)

    if role != "archive-verifier":
        for index, finding in enumerate(report.get("findings", [])):
            evidence = finding.get("evidence") if isinstance(finding, dict) else None
            if not isinstance(evidence, dict):
                continue
            if all(evidence.get(key) in (None, "") for key in ("line", "field", "value")):
                errors.append(f"findings[{index}].evidence: needs line, field, or value")
            if require_lead and finding.get("status") != "lead":
                errors.append(f"findings[{index}].status: agent output must be 'lead'")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate an agent review report")
    parser.add_argument("report", help="path to the JSON report")
    parser.add_argument("--role", default=None)
    parser.add_argument("--require-lead", action="store_true")
    args = parser.parse_args(argv)

    path = Path(args.report).expanduser()
    try:
        report = common.load_json(path)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"[ERROR] cannot read report: {exc}", file=sys.stderr)
        return 2
    if not isinstance(report, dict):
        print("[ERROR] report must be a JSON object", file=sys.stderr)
        return 1
    role = args.role or report.get("role")
    if not role:
        print("[ERROR] report has no role; pass --role", file=sys.stderr)
        return 1
    errors = validate(report, str(role), args.require_lead)
    if errors:
        print(f"[FAIL] {len(errors)} report schema error(s):")
        for error in errors:
            print(f"  - {error}")
        return 1
    print(f"[OK] report valid (role={role})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
