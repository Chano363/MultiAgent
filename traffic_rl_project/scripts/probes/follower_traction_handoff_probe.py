"""G3 mechanism probe for ADR-129: follower chase traction handoff.

Runs a short deterministic fixed-speed rollout on the production fleet
configuration with ``follower_traction_handoff=True``. It verifies only the
mechanism boundary (rule injection disabled, policy action emits/adjusts/revokes
traction, safety layer retained); the short horizon is not a peak or safety
acceptance criterion.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.environments.train_fleet_env import TrainFleetEnv  # noqa: E402


CONFIG = ROOT / 'configs' / 'experiments' / 'formation_ed_ab_3train_1plus108_w7edab20.yaml'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--steps', type=int, default=6000)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--config', type=Path, default=CONFIG)
    ns = ap.parse_args()
    if ns.steps > 6000:
        ap.error('G3 mechanism probe is limited to <=6000 raw steps')
    raw = yaml.safe_load(Path(ns.config).read_text(encoding='utf-8'))
    env_cfg = dict(raw['env_cfg'])
    env_cfg.update(
        follower_traction_handoff=True,
        record_ed_audit=True,
        max_steps=max(int(env_cfg.get('max_steps', 31500)), ns.steps),
    )
    # Keep the production physics/formation config; no acceptance metric is
    # claimed from this short mechanism probe.
    env = TrainFleetEnv(env_cfg)
    try:
        for tr in env.trains:
            tr.dynamics.trace_forces = True
        obs, _ = env.reset(options={'speed': 60.0 / 3.6})
        assert env.follower_traction_handoff is True
        assert len(env.trains) >= 2
        agent_ti = []
        for ti, tr in enumerate(env.trains):
            agent_ti.extend([ti] * len(tr.loco_indices))
        di = int(raw.get('decision_interval', 10) or 1)
        n_decisions = max(1, ns.steps // di)
        half = n_decisions // 3
        phases = {
            'zero_no_rule_injection': (0, half),
            'policy_commands_traction': (half, 2 * half),
            'policy_revokes_traction': (2 * half, n_decisions),
        }
        metrics = {
            k: dict(
                raw_steps=0, rule_suggestion_steps=0, eligible_steps=0,
                injected_negative_steps=0, action_negative_steps=0,
                executed_negative_steps=0, executed_negative_when_eligible=0,
                actual_traction_steps=0, action_mismatch=0,
            )
            for k in phases
        }
        for decision in range(n_decisions):
            phase = next(k for k, (a, b) in phases.items() if a <= decision < b)
            action = np.zeros((env.num_agents, 2), dtype=np.float32)
            if phase == 'policy_commands_traction':
                for ai, ti in enumerate(agent_ti):
                    if ti > 0:
                        action[ai, 0] = -1.0
            for _ in range(di):
                obs, _r, term, trunc, info = env.step(action)
                m = metrics[phase]
                m['raw_steps'] += 1
                rows = info.get('ed_audit') or []
                any_sugg = any(
                    np.any(np.asarray(r['coord_traction']) > 1e-9) for r in rows)
                m['rule_suggestion_steps'] += int(any_sugg)
                for ti, row in enumerate(rows):
                    if ti == 0:
                        continue
                    ctrl = env.multi_loco_controllers[ti]
                    cf = np.asarray(row['controller_final_ed'], dtype=float)
                    ef = np.asarray(row['env_final_ed'], dtype=float)
                    eligible = (cf <= 1e-9) & (not ctrl._cyclic_braking)
                    m['eligible_steps'] += int(np.any(eligible))
                    m['injected_negative_steps'] += int(np.any(ef < -1e-9))
                    m['executed_negative_when_eligible'] += int(
                        np.any(eligible & (ef < -1e-9)))
                    # policy action rows belonging to this train
                    start = sum(len(tr.loco_indices) for tr in env.trains[:ti])
                    act = action[start:start + len(env.trains[ti].loco_indices), 0]
                    m['action_negative_steps'] += int(np.any(act < 0))
                    m['executed_negative_steps'] += int(np.any(ef < -1e-9))
                    bad = np.any((eligible & ~(act < 0) & (ef < -1e-9)))
                    m['action_mismatch'] += int(bool(bad))
                for ti, tr in enumerate(env.trains):
                    if ti == 0:
                        continue
                    tract = tr.dynamics._force_breakdown['tractive_n']
                    m['actual_traction_steps'] += int(float(np.max(tract)) > 1.0)
                if term or trunc:
                    break
            if term or trunc:
                break
        checks = {
            'phase_zero_rule_no_injection': (
                metrics['zero_no_rule_injection']['injected_negative_steps'] == 0
                and metrics['zero_no_rule_injection']['executed_negative_steps'] == 0
                and metrics['zero_no_rule_injection']['actual_traction_steps'] == 0),
            'phase_command_traction_active': (
                metrics['policy_commands_traction']['eligible_steps'] > 0
                and metrics['policy_commands_traction']['executed_negative_when_eligible'] > 0
                and metrics['policy_commands_traction']['actual_traction_steps'] > 0),
            'phase_revoke_no_injection': (
                metrics['policy_revokes_traction']['injected_negative_steps'] == 0
                and metrics['policy_revokes_traction']['executed_negative_when_eligible'] == 0
                and metrics['policy_revokes_traction']['actual_traction_steps'] == 0),
            'no_rule_supplement_without_action': all(
                m['action_mismatch'] == 0 for m in metrics.values()),
        }
        payload = {
            'config': str(ns.config),
            'steps_limit': ns.steps,
            'decision_interval': di,
            'follower_traction_handoff': bool(env.follower_traction_handoff),
            'phases': phases,
            'metrics': metrics,
            'checks': checks,
            'pass': bool(all(checks.values())),
            'caveat': 'short mechanism probe only; not a peak/safety acceptance metric',
        }
        ns.out.parent.mkdir(parents=True, exist_ok=True)
        ns.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                          encoding='utf-8')
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload['pass'] else 1
    finally:
        env.close()


if __name__ == '__main__':
    raise SystemExit(main())
