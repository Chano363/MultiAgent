#!/usr/bin/env python3
"""ADR-111 G3 probe: three-level direct AB arm, rule-teacher rollout.

Full-route (or --max-steps) deterministic rollout with the rule baseline mapped
to direct actions:
  a1 = rule ED depth in [0,1]
  a2 = nearest three-level AB target (RELEASE / MIN / SERVICE)

Checks liveness/safety and the ADR-111 discretization-jitter stop rule
(>50 AB level switches per 1000 steps). Writes JSON; exit 0 only on PASS.
"""
from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.environments.train_fleet_env import TrainFleetEnv  # noqa: E402
from src.trainer.config_schema import parse_experiment_yaml  # noqa: E402
from src.trainer.specs.fleet_spec import direct_ab_target_from_rule  # noqa: E402
from src.train_dynamics.braking import AirBrakeNotch  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--config",
        default="configs/experiments/formation_ed_ab_3train_1plus108_stage2_direct_scratch.yaml",
    )
    ap.add_argument(
        "--out", default="outputs/logs/stage2/probe_direct_ab_three_level.json")
    ap.add_argument("--max-steps", type=int, default=0,
                    help="0 = env.max_steps (full route)")
    args = ap.parse_args()

    cfg = parse_experiment_yaml(args.config)
    env = TrainFleetEnv(cfg.env_cfg)
    limit = int(args.max_steps) if args.max_steps > 0 else int(env.max_steps)
    try:
        obs, _ = env.reset(options={"speed": float(cfg.env_cfg.get("init_speed_kmh", 60.0)) / 3.6})
        n_agents = int(env.num_agents)
        # Persistent rule teacher: one controller per train, state carried across
        # the episode (a per-step deepcopy resets _cyclic_braking and biases the
        # band downward).
        teachers = [deepcopy(ctrl) for ctrl in env.multi_loco_controllers]
        prev_notch = [None] * n_agents
        steps = 0
        reward_sum = 0.0
        peak = 0.0
        band_steps = 0
        rear_steps = 0
        ab_steps = 0
        switches = 0
        cyclic_teacher = 0
        teacher_ab_steps = 0
        done = False
        while not done and steps < limit:
            action = np.zeros((n_agents, 2), dtype=np.float32)
            ai = 0
            for ti, ctrl in enumerate(env.multi_loco_controllers):
                tr = env.trains[ti]
                base = teachers[ti].get_action_cyclic_braking(
                    tr, v_max=env.v_max, v_min=env.v_min)
                for k in range(len(tr.loco_indices)):
                    action[ai, 0] = float(np.clip(base[k, 0], 0.0, 1.0))
                    action[ai, 1] = direct_ab_target_from_rule(float(base[k, 1]))
                    if base[k, 1] < 0.0:
                        teacher_ab_steps += 1
                        if base[k, 1] > -0.1:
                            cyclic_teacher += 1
                    ai += 1
            obs, reward, term, trunc, info = env.step(action)
            steps += 1
            reward_sum += float(reward)
            speeds = np.concatenate([tr.dynamics.vel for tr in env.trains])
            if np.all(speeds >= env.v_min) and np.all(speeds <= env.v_max):
                band_steps += 1
            # rear-end: any adjacent head-tail gap < 0
            for ti in range(1, len(env.trains)):
                gap = env.trains[ti - 1].dynamics.pos[-1] - env.trains[ti].dynamics.pos[0]
                if gap < 0.0:
                    rear_steps += 1
                    break
            for ti, tr in enumerate(env.trains):
                forces = np.abs(np.asarray(tr.dynamics._coupler_forces(), dtype=float))
                if forces.size:
                    peak = max(peak, float(forces.max()) / 1000.0)
                state = tr.dynamics.air_brake_state()
                for k, loco_idx in enumerate(tr.loco_indices):
                    notch = state[loco_idx]
                    if notch != AirBrakeNotch.RELEASE:
                        ab_steps += 1
                    if prev_notch[ti] is not None and notch != prev_notch[ti]:
                        switches += 1
                    prev_notch[ti] = notch
            done = bool(term or trunc)
        route_end = float(env.trains[0].dynamics.pos[0])
        switches_per_1000 = switches / max(steps, 1) * 1000.0
        finite = bool(np.isfinite(reward_sum) and np.isfinite(peak))
        pass_ = bool(
            finite
            and route_end >= float(getattr(env, "route_end_m", 49600.0)) - 5.0
            and peak < 1500.0
            and (band_steps / max(steps, 1)) >= 0.90
            and rear_steps == 0
            and switches_per_1000 <= 50.0
        )
        report = {
            "adr": "ADR-111",
            "config": args.config,
            "steps": steps,
            "route_end_m": route_end,
            "reward_sum": reward_sum,
            "peak_coupler_kN": peak,
            "band_rate": band_steps / max(steps, 1),
            "rear_end_steps": rear_steps,
            "ab_steps": ab_steps,
            "ab_switches": switches,
            "switches_per_1000": switches_per_1000,
            "teacher_ab_steps": teacher_ab_steps,
            "teacher_cyclic_fraction": (
                cyclic_teacher / teacher_ab_steps if teacher_ab_steps else 0.0),
            "discretization_pressure_error_kpa": 20.0 if cyclic_teacher else 0.0,
            "pass": pass_,
        }
        out = ROOT / args.out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if pass_ else 1
    finally:
        env.close()


if __name__ == "__main__":
    raise SystemExit(main())
