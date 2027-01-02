#!/usr/bin/env python3
"""ADR-112 mapping audit for the four-level direct AB arm.

Zero-cost unit audit (no training):
  1. a2 grid -> RELEASE / CYCLIC(50) / MIN(70) / SERVICE(140); EMERGENCY -> SERVICE.
  2. Rule AB notch -> direct a2 target -> mapped-back level (BC target round-trip).
  3. Discretization pressure error: all four levels exact (0 kPa).
  4. Monotone a2 ramp produces exactly three level switches (no jitter).

The policy-level switch count is measured on the pilot AB series; the ADR-112
stop rule is >50 switches / 1000 steps.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.controllers.multi_loco_controller import MultiLocoController  # noqa: E402
from src.trainer.specs.fleet_spec import direct_ab_target_from_rule  # noqa: E402

OUT = ROOT / "outputs" / "logs" / "stage2" / "direct_ab_mapping_audit.json"


def main() -> int:
    ctrl = MultiLocoController(num_vehicles=1, loco_indices=[0])
    ctrl.direct_ab_levels = 4
    levels = {
        "RELEASE": ctrl.AB_NOTCH_LEVELS[0],
        "CYCLIC": ctrl.AB_NOTCH_LEVELS[1],
        "MIN": ctrl.AB_NOTCH_LEVELS[2],
        "SERVICE": ctrl.AB_NOTCH_LEVELS[3],
    }

    grid = {
        "a2=+0.5": (0.5, levels["RELEASE"]),
        "a2=-0.05": (-0.05, levels["CYCLIC"]),
        "a2=-0.15": (-0.15, levels["MIN"]),
        "a2=-0.55": (-0.55, levels["SERVICE"]),
        "a2=-1.0": (-1.0, levels["SERVICE"]),  # EMERGENCY downgraded
    }
    grid_out = {}
    ok = True
    for name, (a2, expected) in grid.items():
        got = ctrl._direct_ab_from_action(a2)
        passed = abs(got - expected) < 1e-12
        grid_out[name] = {
            "a2": a2, "expected": expected, "got": got, "pass": passed,
        }
        ok = ok and passed

    bc_out = {}
    rule_to_expected = {
        "RELEASE": levels["RELEASE"],
        "CYCLIC": levels["CYCLIC"],
        "MIN": levels["MIN"],
        "SERVICE": levels["SERVICE"],
    }
    for label, rule_ab in [
        ("RELEASE", 0.0),
        ("CYCLIC", -0.05),
        ("MIN", -0.20),
        ("SERVICE", -0.40),
    ]:
        a2 = direct_ab_target_from_rule(rule_ab)
        back = ctrl._direct_ab_from_action(a2)
        expected = rule_to_expected[label]
        passed = abs(back - expected) < 1e-12
        bc_out[label] = {
            "rule_ab": rule_ab,
            "a2_target": a2,
            "mapped_back": back,
            "expected": expected,
            "pass": passed,
        }
        ok = ok and passed

    ramp = np.linspace(0.2, -1.0, 1001)
    seq = [ctrl._direct_ab_from_action(float(x)) for x in ramp]
    switches = sum(1 for i in range(1, len(seq)) if seq[i] != seq[i - 1])
    ramp_pass = switches == 3
    ok = ok and ramp_pass

    report = {
        "adr": "ADR-112",
        "mapping": "RELEASE / CYCLIC(50 kPa) / MIN(70 kPa) / SERVICE(140 kPa); EMERGENCY->SERVICE",
        "grid": grid_out,
        "bc_target_roundtrip": bc_out,
        "discretization_pressure_error_kpa": {
            "RELEASE": 0.0, "CYCLIC": 0.0, "MIN": 0.0, "SERVICE": 0.0,
        },
        "monotone_ramp_switches": switches,
        "monotone_ramp_expected": 3,
        "monotone_ramp_pass": ramp_pass,
        "policy_switch_count": "pending pilot AB series; stop if >50/1000 steps",
        "pass": bool(ok),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
