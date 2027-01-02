"""Performance profiling for the production deterministic rollout path.

Read-only measurement harness: it reuses the official evaluation entry points
(``resolve_policy_environment`` / ``make_env`` / ``rollout`` inputs) and the BC
checkpoint, but never writes checkpoints, results or trajectories. Outputs go
to an exclusively created ``--out-dir``.

Phases (combinable):
  trace     per-step wall time split into policy inference and ``env.step``,
            plus a fingerprint (head position/velocity, coupler peak) so that
            an optimisation can be checked for bit-identical behaviour.
  profile   ``cProfile`` over a block of ``env.step`` calls.
  recorder  overhead of the diagnostic Recorder used by the paired evaluator.

Nothing here is a result: it is a timing probe under the ADR-116 diagnostic
window. Short windows are explicitly marked ``"smoke": true``.
"""
import argparse
import cProfile
import io
import json
import pstats
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.algorithms.mappo_agent import MAPPOAgent  # noqa: E402
from src.evaluation import evaluate_decompose as evaluation  # noqa: E402
from src.physics_governance import official_entry_guard  # noqa: E402

DEFAULT_CFG = 'configs/experiments/formation_ed_ab_3train_1plus108_w7edab20.yaml'
DEFAULT_CKPT = (
    'outputs/checkpoints/formation_10kt_1plus108/w7edab20_20261128/bc_warmstart.pt'
)


def build_env_args(ns):
    """Mirror ``paired_reward_collector`` argument construction exactly."""
    args = argparse.Namespace(
        mode='decompose_m1', checkpoint=ns.checkpoint, experiment=ns.experiment,
        formation_relative_speed_obs=None, consist_preset=None, grade=None,
        max_steps=ns.steps, num_trains=3, n_seed=1, eval_seed=ns.eval_seed,
        init_speed_kmh=None, target_speed=None,
        random_init_speed=True, decision_interval=None,
        mask_lever='none', hetero=False, hetero_seed=0, out_suffix='',
        allow_rear_end=False, save_trajectory=False, force_residual=None,
        ed_lower_clip=0.0, record_ed_audit=ns.record_ed_audit,
        replay_actions=None)
    evaluation.resolve_policy_environment(args)
    evaluation.resolve_grade_profile(args)
    evaluation.resolve_start_conditions(args)
    args.decision_interval = evaluation.resolve_decision_interval(args)
    return args


def make_policy(env, ns, args):
    agent = MAPPOAgent(
        num_drones=env.num_agents, obs_per_drone=env.obs_dim,
        act_per_drone=env.act_dim, device='cpu',
        critic=evaluation.probe_critic_mode(ns.checkpoint),
        decision_interval=args.decision_interval, physics_dt=env.dt)
    agent.load(ns.checkpoint)

    def policy(e):
        action, _ = agent.select_actions(
            e._get_obs_decomposed().flatten(), deterministic=True)
        return action.reshape(e.num_agents, e.act_dim)

    return policy


class Recorder:
    """Minimal copy of the paired evaluator's Recorder overhead profile."""

    def __init__(self, env):
        self.env = env
        self.original_step = env.step
        self.rows = []
        self.extra_s = []
        for train in env.trains:
            train.dynamics.trace_forces = True

    def step(self, action):
        out = self.original_step(action)
        t0 = time.perf_counter()
        info = out[4]
        gaps, safe = [], []
        for i in range(1, self.env.num_trains):
            gaps.append(float(self.env.trains[i - 1].dynamics.pos[-1]
                              - self.env.trains[i].dynamics.pos[0]))
            d = self.env._atp_safe_gap(i)
            safe.append(float(d) if d is not None else np.nan)
        train_data = []
        for train, ctrl in zip(self.env.trains, self.env.multi_loco_controllers):
            dyn = train.dynamics
            forces = dyn._force_breakdown
            train_data.append({
                'position_m': dyn.pos.copy(), 'velocity_mps': dyn.vel.copy(),
                'coupler_interface_n': dyn.coupler_interface_forces().copy(),
                'tractive_n': forces['tractive_n'].copy(),
                'ed_n': forces['ed_n'].copy(), 'air_n': forces['air_n'].copy(),
                'grade_n': dyn._grade_forces().copy(),
                'resistance_n': dyn._resistance_forces().copy(),
                'curve_resistance_n': dyn._curve_resistance_forces().copy(),
                'brake_pressure': dyn._brake_pressure.copy(),
                'air_active': dyn._air_brake_active.copy(),
                'cyclic_braking': bool(ctrl._cyclic_braking),
                'refill_s': ((ctrl._ab_step - np.asarray(ctrl._ab_last_release_step))
                             * ctrl.dt).copy(),
                'safety_events': [str(x.get('rule', 'unknown'))
                                  for x in getattr(train.safety, 'last_events', [])],
            })
        self.rows.append({
            'reward': float(out[1]), 'gap': gaps, 'safe': safe,
            'action': np.asarray(action).copy(),
            'executed': np.asarray(info['executed_actions']).copy(),
            'veto': int(info['ab_safety_vetoed']),
            'trains': train_data,
        })
        self.extra_s.append(time.perf_counter() - t0)
        return out


def fingerprint(env, peaks, steps):
    return {
        'steps': steps,
        'head_pos_m': [float(env.trains[i].dynamics.pos[0]) for i in range(env.num_trains)],
        'head_vel_mps': [float(env.trains[i].dynamics.vel[0]) for i in range(env.num_trains)],
        'train_peak_coupler_n': [float(np.max(np.abs(env.trains[i].dynamics.coupler_interface_forces())))
                                 for i in range(env.num_trains)],
        'peak_coupler_n': float(env._peak_coupler_n),
        'interface_peak_trace_n': [float(v) for v in peaks],
    }


def run_trace(env, policy, steps, record_steps):
    """Interleave policy and env.step, timing each separately."""
    t_policy, t_env = [], []
    peaks = []
    for i in range(steps):
        t0 = time.perf_counter()
        action = policy(env)
        t1 = time.perf_counter()
        obs, reward, term, trunc, info = env.step(action)
        t2 = time.perf_counter()
        t_policy.append(t1 - t0)
        t_env.append(t2 - t1)
        if i < record_steps:
            peaks.append(float(env._step_coupler_peak_n))
        if trunc:
            break
    return {
        'policy_s': t_policy, 'env_s': t_env,
        'steps_done': len(t_env),
        'fingerprint': fingerprint(env, peaks, len(t_env)),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--steps', type=int, default=600)
    parser.add_argument('--profile-steps', type=int, default=150)
    parser.add_argument('--recorder-steps', type=int, default=0)
    parser.add_argument('--record-ed-audit', action='store_true')
    parser.add_argument('--real-recorder', action='store_true')
    parser.add_argument('--rollout-mode', action='store_true',
                        help='run evaluation.rollout like the paired collector')
    parser.add_argument('--ab-switch', type=int, default=0,
                        help='toggle legacy/new physics every N steps (same run)')
    parser.add_argument('--warmup', type=int, default=20)
    parser.add_argument('--eval-seed', type=int, default=0)
    parser.add_argument('--checkpoint', default=DEFAULT_CKPT)
    parser.add_argument('--experiment', default=DEFAULT_CFG)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--label', default='baseline')
    ns = parser.parse_args()
    if ns.steps <= 0:
        parser.error('--steps must be positive')
    ns.out_dir.mkdir(parents=True, exist_ok=False)
    official_entry_guard(__file__)

    args = build_env_args(ns)
    torch.manual_seed(ns.eval_seed)
    np.random.seed(ns.eval_seed)
    env = evaluation.make_env('decompose', args)
    evaluation.RESULTS_DIR = str(ns.out_dir)
    rng = np.random.default_rng(ns.eval_seed)
    init = float(rng.uniform(55.0, 75.0)) / 3.6
    env.reset(options={'speed': init})
    policy = make_policy(env, ns, args)
    # Warm up: numba cache load, torch lazy init on the real shapes.
    for _ in range(ns.warmup):
        action = policy(env)
        env.step(action)
    peak_warm = float(env._peak_coupler_n)

    if ns.real_recorder:
        sys.path.insert(0, str(ROOT / 'scripts' / 'probes'))
        from paired_reward_collector import Recorder as CollectorRecorder
        rec = CollectorRecorder(env)
        env.step = rec.step
    else:
        rec = None

    if ns.rollout_mode:
        t_env, t_pol = [], []
        ab_env = {'legacy': [], 'new': []}
        from src.train_dynamics import train as train_module

        def timed_policy(e):
            t0 = time.perf_counter()
            action = policy(e)
            t_pol.append(time.perf_counter() - t0)
            return action

        base_step = env.step

        def timed_step(a):
            if ns.ab_switch:
                mode = 'legacy' if ((len(t_env) // ns.ab_switch) % 2 == 0) else 'new'
                train_module._LEGACY_PERF = (mode == 'legacy')
            else:
                mode = None
            t0 = time.perf_counter()
            out = base_step(a)
            dt = time.perf_counter() - t0
            t_env.append(dt)
            if mode is not None:
                ab_env[mode].append(dt)
            return out

        env.step = timed_step
        rng2 = np.random.default_rng(ns.eval_seed)
        init2 = float(rng2.uniform(55.0, 75.0)) / 3.6
        t_wall = time.perf_counter()
        result = evaluation.rollout(
            env, timed_policy, args, rng2,
            act_interval=args.decision_interval)
        total = time.perf_counter() - t_wall
        n_done = len(t_env)
        env_total = float(np.sum(t_env))
        pol_total = float(np.sum(t_pol))
        summary = {
            'mode': 'rollout',
            'label': ns.label,
            'steps': n_done,
            'requested_steps': ns.steps,
            'record_ed_audit': bool(ns.record_ed_audit),
            'real_recorder': bool(ns.real_recorder),
            'warmup_peak_coupler_n': peak_warm,
            'total_ms_per_step': total / n_done * 1e3,
            'env_ms_mean': env_total / n_done * 1e3,
            'policy_ms_total_per_step': pol_total / n_done * 1e3,
            'rollout_overhead_ms_mean': (total - env_total - pol_total) / n_done * 1e3,
            'steps_per_s': n_done / total,
            'endpoint_m': float(env.trains[0].dynamics.pos[0]),
            'reward': float(result['reward']),
        }
        if rec is not None:
            extra = getattr(rec, 'extra_s', None)
            summary['recorder_copy_ms_mean'] = (
                float(np.mean(extra) * 1e3) if extra else None)
        if ns.ab_switch and ab_env['new'] and ab_env['legacy']:
            new_ms = float(np.mean(ab_env['new']) * 1e3)
            old_ms = float(np.mean(ab_env['legacy']) * 1e3)
            summary['ab_switch'] = {
                'block_steps': ns.ab_switch,
                'new_ms_mean': new_ms,
                'legacy_ms_mean': old_ms,
                'speedup_legacy_over_new': old_ms / new_ms,
                'new_blocks': len(ab_env['new']) // ns.ab_switch,
                'legacy_blocks': len(ab_env['legacy']) // ns.ab_switch,
            }
            train_module._LEGACY_PERF = False
        (ns.out_dir / 'rollout.json').write_text(
            json.dumps(summary, indent=2), encoding='utf8')
        print(json.dumps(summary, indent=2), flush=True)
        (ns.out_dir / 'DONE.txt').write_text('done\n', encoding='utf8')
        return

    trace = run_trace(env, policy, ns.steps, ns.steps)
    env_s = np.asarray(trace['env_s'])
    pol_s = np.asarray(trace['policy_s'])
    summary = {
        'label': ns.label,
        'smoke': True,
        'eval_seed': ns.eval_seed,
        'checkpoint': ns.checkpoint,
        'steps': trace['steps_done'],
        'warmup_steps': ns.warmup,
        'warmup_peak_coupler_n': peak_warm,
        'policy_ms_mean': float(pol_s.mean() * 1e3),
        'policy_ms_total': float(pol_s.sum() * 1e3),
        'env_ms_mean': float(env_s.mean() * 1e3),
        'env_ms_p50': float(np.median(env_s) * 1e3),
        'env_ms_p90': float(np.percentile(env_s, 90) * 1e3),
        'env_ms_max': float(env_s.max() * 1e3),
        'env_steps_per_s': float(1.0 / env_s.mean()),
        'policy_share_pct': float(100 * pol_s.sum() / (pol_s.sum() + env_s.sum())),
        'total_ms_per_step': float((pol_s.sum() + env_s.sum()) / len(env_s) * 1e3),
        'env_ms_per_500': [float(v * 1e3) for v in np.convolve(
            env_s, np.ones(500) / 500, mode='valid')[::500]],
        'policy_ms_per_500': [float(v * 1e3) for v in np.convolve(
            pol_s, np.ones(500) / 500, mode='valid')[::500]],
    }
    (ns.out_dir / 'trace.json').write_text(
        json.dumps({'summary': summary, 'fingerprint': trace['fingerprint']}, indent=2),
        encoding='utf8')
    print(json.dumps(summary, indent=2), flush=True)

    if ns.profile_steps > 0:
        profiler = cProfile.Profile()
        profiler.enable()
        for _ in range(ns.profile_steps):
            action = policy(env)
            env.step(action)
        profiler.disable()
        stream = io.StringIO()
        stats = pstats.Stats(profiler, stream=stream)
        stats.sort_stats('tottime').print_stats(45)
        (ns.out_dir / 'cprofile.txt').write_text(stream.getvalue(), encoding='utf8')
        stream2 = io.StringIO()
        stats.sort_stats('cumulative').print_stats(45)
        (ns.out_dir / 'cprofile_cumulative.txt').write_text(
            stream2.getvalue(), encoding='utf8')

    if ns.recorder_steps > 0:
        rec = Recorder(env)
        env.step = rec.step
        t_rec = []
        for _ in range(ns.recorder_steps):
            t0 = time.perf_counter()
            action = policy(env)
            t1 = time.perf_counter()
            env.step(action)
            t2 = time.perf_counter()
            t_rec.append((t1 - t0, t2 - t1))
        arr = np.asarray(t_rec)
        extra = np.asarray(rec.extra_s)
        rec_summary = {
            'steps': len(t_rec),
            'policy_ms_mean': float(arr[:, 0].mean() * 1e3),
            'env_with_recorder_ms_mean': float(arr[:, 1].mean() * 1e3),
            'recorder_copy_ms_mean': float(extra.mean() * 1e3),
            'overhead_ms_mean': float(extra.mean() * 1e3),
            'overhead_pct': float(100 * extra.mean() / arr[:, 1].mean()),
        }
        (ns.out_dir / 'recorder.json').write_text(
            json.dumps(rec_summary, indent=2), encoding='utf8')
        print(json.dumps(rec_summary, indent=2), flush=True)

    (ns.out_dir / 'DONE.txt').write_text('done\n', encoding='utf8')


if __name__ == '__main__':
    main()
