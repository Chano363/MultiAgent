#!/usr/bin/env python3
"""Feasibility probe for the pure-MARL direct arm with traction authority.

Action: [drive, ab]; drive > 0 = electric brake, drive < 0 = traction.
This is a hand-written formation-aware heuristic, not a trained policy.
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max_steps", type=int, default=31500)
    args = ap.parse_args()

    sys.path.insert(0, str(Path.cwd()))
    random.seed(0)
    np.random.seed(0)
    torch.manual_seed(0)
    torch.set_num_threads(1)

    from src.trainer.config_schema import parse_experiment_yaml
    from src.environments.train_fleet_env import TrainFleetEnv

    exp = parse_experiment_yaml(args.config)
    cfg = dict(exp.env_cfg)
    cfg["max_steps"] = int(args.max_steps)
    cfg["eval_mode"] = False

    env = TrainFleetEnv(cfg)
    env.reset(options={"speed": 60.0 / 3.6})
    v_max = float(env.v_max)
    v_min = float(env.v_min)
    target = float(env.target_speed)

    peak = 0.0
    reward_sum = 0.0
    band_steps = 0
    rear_steps = 0
    ab_steps = 0
    refill_veto = 0
    refill_violations = 0
    steps = 0
    done = False
    route_end = False
    t0 = time.time()

    while not done and steps < args.max_steps:
        acts = []
        gap_errs = []
        for ti, tr in enumerate(env.trains):
            v = float(tr.dynamics.vel[0])
            gap_err = None
            if ti > 0:
                gap = float(env.trains[ti - 1].dynamics.pos[-1]) - float(tr.dynamics.pos[0])
                gap_err = gap - float(env._formation_ref_gap(ti))
                gap_errs.append(gap_err)
            if gap_err is not None and gap_err > 100.0:
                drive, ab = -1.0, 1.0       # traction to close the gap
            elif gap_err is not None and gap_err < -100.0:
                drive, ab = 1.0, -1.0       # brake when too close
            elif v > v_max - 2.0 / 3.6:
                drive, ab = 1.0, -1.0
            elif v > target:
                drive = float(np.clip((v - target) / 8.0, 0.0, 1.0))
                ab = 1.0
            else:
                if ti == 0 and gap_errs and max(gap_errs) > 200.0:
                    drive, ab = 1.0, 1.0
                else:
                    drive, ab = 0.0, 1.0
            acts.extend([[drive, ab]] * len(tr.loco_indices))

        before_on = [list(c._ab_on) for c in env.multi_loco_controllers]
        obs, reward, terminated, truncated, info = env.step(
            np.asarray(acts, dtype=np.float32))
        steps += 1
        reward_sum += float(reward)

        step_peak = 0.0
        for tr in env.trains:
            cf = np.asarray(tr.dynamics.coupler_interface_forces(), dtype=float)
            if cf.size:
                step_peak = max(step_peak, float(np.max(np.abs(cf))))
        peak = max(peak, step_peak / 1e3)

        speeds = [float(np.max(tr.dynamics.vel)) for tr in env.trains]
        if all(v_min - 1e-9 <= v <= v_max + 1e-9 for v in speeds):
            band_steps += 1
        rear_steps += int(bool(info.get("rear_end", False)))
        ab_steps += int(info.get("ab_source_count", 0) > 0)
        route_end = route_end or bool(info.get("route_end_reached", False))

        for ctrl, old_on in zip(env.multi_loco_controllers, before_on):
            for i in range(ctrl.num_locomotives):
                if (not old_on[i]) and bool(ctrl._ab_on[i]):
                    elapsed = (ctrl._ab_step - ctrl._ab_last_release_step[i]) * ctrl.dt
                    if elapsed + 1e-9 < float(ctrl.ab_min_refill_s):
                        refill_violations += 1

        done = bool(terminated or truncated)
        if not np.all(np.isfinite(np.asarray(obs, dtype=float))):
            raise RuntimeError("non-finite observation")

    for ctrl in env.multi_loco_controllers:
        refill_veto += int(getattr(ctrl, "ab_refill_veto_count", 0))

    final_heads = [float(tr.dynamics.pos[0]) for tr in env.trains]
    final_gaps = []
    for i in range(1, len(env.trains)):
        gap = float(env.trains[i - 1].dynamics.pos[-1]) - float(env.trains[i].dynamics.pos[0])
        final_gaps.append(gap - float(env._formation_ref_gap(i)))
    finite = bool(np.isfinite(reward_sum) and np.isfinite(peak))
    passed = bool(steps > 0 and finite and route_end and refill_violations == 0
                  and max(abs(g) for g in final_gaps) <= 200.0)
    summary = {
        "verdict": "PASS" if passed else "FAIL",
        "steps": steps,
        "route_end_reached": route_end,
        "final_heads_m": final_heads,
        "final_gap_errors_m": final_gaps,
        "wall_seconds": round(time.time() - t0, 1),
        "reward_sum": reward_sum,
        "peak_coupler_kN": peak,
        "band_rate": band_steps / max(steps, 1),
        "rear_end_steps": rear_steps,
        "ab_steps": ab_steps,
        "refill_veto_count": refill_veto,
        "refill_violations": refill_violations,
        "protocol": "direct arm with signed drive (negative = traction), formation heuristic",
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
