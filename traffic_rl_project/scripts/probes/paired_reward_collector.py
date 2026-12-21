"""Read-only instrumentation around the official deterministic RL rollout.

Results are diagnostic only. Each run gets a new directory, and only a
route-complete run gets result.json. Partial data is never accepted as a run.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.algorithms.mappo_agent import MAPPOAgent  # noqa: E402
from src.evaluation import evaluate_decompose as evaluation  # noqa: E402
from src.evaluation.solver_registry import (  # noqa: E402
    assert_active_solver, runtime_solver_record,
)
from src.metadata import build_metadata  # noqa: E402
from src.physics_config import PhysicsConfig  # noqa: E402
from src.physics_governance import official_entry_guard, official_world_config  # noqa: E402


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_hashes():
    return {
        str(p.relative_to(ROOT)): file_hash(p)
        for p in sorted((ROOT / 'src').rglob('*.py'))
    }


def decision_sums(values, interval):
    """Group raw-step values exactly at the rollout's decision boundaries."""
    if interval < 1:
        raise ValueError('decision interval must be positive')
    a = np.asarray(values)
    return np.add.reduceat(a, np.arange(0, len(a), interval), axis=0)


class Recorder:
    """Observe the existing step after it returns; never alter its actions."""

    def __init__(self, env):
        self.env = env
        self.original_step = env.step
        self.rows = []
        self.term_names = None
        for train in env.trains:
            train.dynamics.trace_forces = True

    def step(self, action):
        obs, reward, terminated, truncated, info = self.original_step(action)
        terms = self.env._last_reward_terms
        if not terms:
            raise RuntimeError('reward_term_log must be enabled at runtime')
        names = tuple(sorted(terms))
        if self.term_names is None:
            self.term_names = names
        if names != self.term_names:
            raise RuntimeError('reward terms changed during rollout')
        if not np.isclose(float(terms['total']), reward, rtol=0, atol=1e-9):
            raise RuntimeError('logged reward differs from step reward')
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
            if forces is None:
                raise RuntimeError('force tracing did not produce data')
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
            'reward': float(reward), 'terms': [float(terms[k]) for k in names],
            'gap': gaps, 'safe': safe, 'action': np.asarray(action).copy(),
            'executed': np.asarray(info['executed_actions']).copy(),
            'veto': int(info['ab_safety_vetoed']),
            'fast_events': info.get('fast_chase_events'),
            'baseline': np.concatenate([
                np.column_stack((row['baseline_ed'], row['baseline_ab']))
                for row in info['ed_audit']
            ]),
            'trains': train_data,
        })
        return obs, reward, terminated, truncated, info

    def arrays(self, interval):
        if not self.rows:
            raise ValueError('no steps captured')
        out = {
            'reward': np.array([r['reward'] for r in self.rows]),
            'reward_terms': np.array([r['terms'] for r in self.rows]),
            'reward_term_names': np.array(self.term_names),
            'gap_air': np.array([r['gap'] for r in self.rows]),
            'safe_gap_m': np.array([r['safe'] for r in self.rows]),
            'actions': np.array([r['action'] for r in self.rows]),
            'executed_actions': np.array([r['executed'] for r in self.rows]),
            'baseline_actions': np.array([r['baseline'] for r in self.rows]),
            'ab_safety_vetoed_count': np.array([r['veto'] for r in self.rows]),
        }
        out['decision_reward_terms'] = decision_sums(out['reward_terms'], interval)
        for i in range(self.env.num_trains):
            for key in self.rows[0]['trains'][i]:
                values = [r['trains'][i][key] for r in self.rows]
                if key == 'safety_events':
                    # JSON strings avoid object arrays and preserve multiple events.
                    out[f'train{i}_{key}'] = np.asarray(
                        [json.dumps(v, ensure_ascii=True) for v in values])
                else:
                    out[f'train{i}_{key}'] = np.asarray(values)
        if any(r.get('fast_events') for r in self.rows):
            nf = max(0, int(self.env.num_trains) - 1)
            out['fast_chase_event_count'] = np.asarray(
                [len(r.get('fast_events') or []) for r in self.rows], dtype=np.int64)
            def _collect(key, dtype=float):
                arr = []
                for r in self.rows:
                    evs = r.get('fast_events') or []
                    if len(evs) != nf:
                        raise RuntimeError(f'fast events count {len(evs)} != followers {nf}')
                    arr.append([ev[key] for ev in evs])
                return np.asarray(arr, dtype=dtype)
            out['fast_b'] = _collect('b', np.int64)
            out['fast_step'] = _collect('step', np.int64)
            out['fast_ti'] = _collect('ti', np.int64)
            out['fast_obs'] = np.asarray(
                [[ev['obs'] for ev in (r.get('fast_events') or [])] for r in self.rows],
                dtype=np.float32)
            detail_cells = []
            for r in self.rows:
                evs = r.get('fast_events') or []
                if len(evs) != nf:
                    raise RuntimeError(
                        f'fast events count {len(evs)} != followers {nf}')
                row_details = []
                for ev in evs:
                    detail = ev.get('obs_detail') if isinstance(ev, dict) else None
                    if not isinstance(detail, dict):
                        row_details.append('')
                    else:
                        row_details.append(json.dumps(
                            detail, ensure_ascii=True, separators=(',', ':')))
                detail_cells.append(row_details)
            out['fast_obs_detail_json'] = np.asarray(detail_cells)
            out['fast_v_req_mps'] = _collect('v_req_mps')
            out['fast_coord_vmin_adj'] = _collect('coord_vmin_adj')
            out['fast_decoded_v_bound_min'] = _collect('decoded_v_bound_min')
            out['fast_log_prob'] = np.asarray(
                [[(np.nan if ev.get('log_prob') is None else ev['log_prob'])
                  for ev in (r.get('fast_events') or [])] for r in self.rows],
                dtype=float)
            out['fast_z'] = np.asarray(
                [[(np.nan if ev.get('z') is None else ev['z'])
                  for ev in (r.get('fast_events') or [])] for r in self.rows],
                dtype=float)
            out['fast_x'] = np.asarray(
                [[(np.nan if ev.get('x') is None else ev['x'])
                  for ev in (r.get('fast_events') or [])] for r in self.rows],
                dtype=float)
            out['fast_controller_baseline_ed'] = np.asarray(
                [[ev['controller_baseline_ed'] for ev in (r.get('fast_events') or [])]
                 for r in self.rows], dtype=float)
            out['fast_controller_baseline_ab'] = np.asarray(
                [[ev.get('controller_baseline_ab')
                  for ev in (r.get('fast_events') or [])] for r in self.rows],
                dtype=float)
            out['fast_controller_final_ed'] = np.asarray(
                [[ev['controller_final_ed'] for ev in (r.get('fast_events') or [])]
                 for r in self.rows], dtype=float)
            out['fast_env_final_ed'] = np.asarray(
                [[ev['env_final_ed'] for ev in (r.get('fast_events') or [])]
                 for r in self.rows], dtype=float)
            out['fast_env_final_ab'] = np.asarray(
                [[ev['env_final_ab'] for ev in (r.get('fast_events') or [])]
                 for r in self.rows], dtype=float)
            out['fast_actual_loco_ed'] = np.asarray(
                [[ev['actual_loco_ed'] for ev in (r.get('fast_events') or [])]
                 for r in self.rows], dtype=float)
            out['fast_actions_modified'] = np.asarray(
                [[ev['actions_modified'] for ev in (r.get('fast_events') or [])]
                 for r in self.rows], dtype=bool)
            out['fast_ab_safety_vetoed'] = np.asarray(
                [[ev['ab_safety_vetoed'] for ev in (r.get('fast_events') or [])]
                 for r in self.rows], dtype=bool)
            out['fast_safety_events'] = np.asarray(
                [[json.dumps(ev['safety_events'], ensure_ascii=True)
                  for ev in (r.get('fast_events') or [])] for r in self.rows])
            for key in ('actual_tractive_n', 'actual_ed_n', 'actual_air_n',
                        'actual_coupler_interface_n'):
                vals = []
                for r in self.rows:
                    evs = r.get('fast_events') or []
                    if any(ev.get(key) is None for ev in evs):
                        vals.append(None)
                    else:
                        vals.append([ev[key] for ev in evs])
                if any(v is not None for v in vals) and not any(v is None for v in vals):
                    out[f'fast_{key}'] = np.asarray(vals, dtype=float)
        return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--checkpoint', required=True)
    parser.add_argument('--experiment', required=True)
    parser.add_argument('--eval-seed', type=int, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--max-steps', type=int, default=45000)
    parser.add_argument('--fixed-speed', type=float, default=None)
    parser.add_argument('--rule-only', action='store_true',
                        help='Zero residual; checkpoint supplies model dimensions only')
    parser.add_argument('--smoke', action='store_true')
    ns = parser.parse_args()
    if ns.max_steps <= 6000 and not ns.smoke:
        parser.error('short windows require --smoke')
    from src.trainer.dual_rate_e4 import validate_dual_evaluation_authorization
    validate_dual_evaluation_authorization(
        experiment=ns.experiment, checkpoint=ns.checkpoint,
        out_dir=ns.out_dir, clock=None, dispatch_role='collector')
    ns.out_dir.mkdir(parents=True, exist_ok=False)
    official_entry_guard(__file__)
    assert_active_solver('production_newmark')
    initial_source_hashes = source_hashes()
    initial_checkpoint_hash = file_hash(ns.checkpoint)
    initial_experiment_hash = file_hash(ns.experiment)
    initial_collector_hash = file_hash(__file__)
    args = argparse.Namespace(
        mode='decompose_m1', checkpoint=ns.checkpoint, experiment=ns.experiment,
        formation_relative_speed_obs=None, consist_preset=None, grade=None,
        max_steps=ns.max_steps, num_trains=3, n_seed=1, eval_seed=ns.eval_seed,
        init_speed_kmh=None, target_speed=None,
        random_init_speed=ns.fixed_speed is None, decision_interval=None,
        mask_lever='none', hetero=False, hetero_seed=0, out_suffix='',
        allow_rear_end=False, save_trajectory=False, force_residual=None,
        ed_lower_clip=0.0, record_ed_audit=True, replay_actions=None)
    if ns.fixed_speed is not None:
        args.init_speed_kmh = ns.fixed_speed
    evaluation.resolve_policy_environment(args)
    evaluation.resolve_grade_profile(args)
    evaluation.resolve_start_conditions(args)
    args.decision_interval = evaluation.resolve_decision_interval(args)
    torch.manual_seed(ns.eval_seed)
    np.random.seed(ns.eval_seed)
    env = evaluation.make_env('decompose', args)
    # The official rollout writes its optional ED audit under RESULTS_DIR.
    # Redirect it to the exclusively created run directory, never shared history.
    evaluation.RESULTS_DIR = str(ns.out_dir)
    try:
        if (ns.rule_only
                and getattr(env, 'follower_chase_fast_policy', False)
                and str(getattr(env, 'follower_chase_fast_supply', 'learned'))
                == 'learned'):
            raise ValueError(
                '--rule-only only zeros slow residual and conflicts with learned '
                'fast-chase supply; set follower_chase_fast_supply=rule in the '
                'experiment or drop --rule-only instead of silently switching arms')
        agent = MAPPOAgent(
            num_drones=env.num_agents, obs_per_drone=env.obs_dim,
            act_per_drone=env.act_dim, device='cpu',
            critic=evaluation.probe_critic_mode(ns.checkpoint),
            decision_interval=args.decision_interval, physics_dt=env.dt,
            ab_request_mode=getattr(args, 'ab_request_mode', 'continuous'))
        fast_bundle = None
        if getattr(env, 'follower_chase_fast_policy', False):
            from src.algorithms.fast_chase_agent import FastChaseAgent
            from src.trainer.dual_rate import (
                DualRateFleetAgent, attach_fast_provider,
            )
            supply = str(getattr(env, 'follower_chase_fast_supply', 'learned'))
            fast = None
            if supply == 'learned':
                fast = FastChaseAgent(
                    num_followers=int(env.num_trains) - 1,
                    obs_dim=8, v_min=float(env.v_min), v_max=float(env.v_max),
                    device='cpu')
            fast_bundle = DualRateFleetAgent(agent, fast, supply=supply)
            fast_bundle.load(ns.checkpoint)
            attach_fast_provider(env, fast_bundle, deterministic=True, store=False)
        else:
            agent.load(ns.checkpoint)
        recorder = Recorder(env)
        env.step = recorder.step

        def policy(e):
            if ns.rule_only:
                return np.zeros((e.num_agents, e.act_dim))
            action, _ = agent.select_actions(e._get_obs_decomposed().flatten(),
                                             deterministic=True)
            return action.reshape(e.num_agents, e.act_dim)

        requested_init_kmh = (float(np.random.default_rng(ns.eval_seed).uniform(55, 75))
                              if args.random_init_speed else args.init_speed_kmh)
        result = evaluation.rollout(
            env, policy, args, np.random.default_rng(ns.eval_seed),
            act_interval=args.decision_interval)
        arrays = recorder.arrays(args.decision_interval)
        end = float(env.trains[0].dynamics.pos[0])
        complete = env.route_end_m is not None and end >= env.route_end_m
        np.savez_compressed(ns.out_dir / 'trajectory.npz', **arrays)
        intervals = {
            'decision_interval': args.decision_interval,
            'step_count': len(recorder.rows),
            'decision_count': len(arrays['decision_reward_terms']),
            'last_interval_steps': ((len(recorder.rows) - 1)
                                    % args.decision_interval + 1),
        }
        (ns.out_dir / 'intervals.json').write_text(
            json.dumps(intervals, indent=2), encoding='utf8')
        if not complete:
            name = 'SMOKE_ONLY.txt' if ns.smoke else 'ABORTED_BY_INTERRUPTION.txt'
            (ns.out_dir / name).write_text(
                f'route incomplete: endpoint={end}, route_end={env.route_end_m}\n',
                encoding='utf8')
            if not ns.smoke:
                raise RuntimeError('route was not completed')
        if (source_hashes() != initial_source_hashes
                or file_hash(ns.checkpoint) != initial_checkpoint_hash
                or file_hash(ns.experiment) != initial_experiment_hash
                or file_hash(__file__) != initial_collector_hash):
            raise RuntimeError('run inputs changed during evaluation')
        consist = evaluation.run_consist('decompose', args, exp_yaml=ns.experiment)
        metadata = build_metadata(
            project_root=str(ROOT), case='official',
            world_cfg=official_world_config(
                PhysicsConfig(), env_cfg={'consist_preset': consist}),
            seed=ns.eval_seed, entry=__file__, extra={'eval_args': vars(args)})
        metadata.update(
            reward_schema=env.reward_schema, critic=agent.critic_mode,
            policy_mode='zero_residual' if ns.rule_only else 'deterministic',
            reward_runtime={k: getattr(env, k) for k in (
                'speed_band_shape', 'speed_ref_w', 'speed_under_w', 'gap_eff_shape',
                'gap_eff_w', 'gap_eff_scale_m', 'reward_combine')},
            solver_runtime=runtime_solver_record(env.trains[0].dynamics),
            observation_schema=env.observation_schema,
            checkpoint_sha256=initial_checkpoint_hash,
            experiment_sha256=initial_experiment_hash,
            collector_sha256=initial_collector_hash,
            requested_initial_speed_kmh=requested_init_kmh,
            actual_v_min_mps=float(env.v_min), actual_v_max_mps=float(env.v_max),
            source_sha256=initial_source_hashes)
        if getattr(env, 'ab_request_mode', 'continuous') == 'discrete':
            metadata['ab_request_mode'] = 'discrete'
        if getattr(env, 'follower_chase_fast_policy', False):
            metadata['fast_chase_supply'] = str(
                getattr(env, 'follower_chase_fast_supply', 'learned'))
        payload = {'metadata': metadata, 'args': vars(args),
                   'result': result, 'endpoint_m': end,
                   'route_end_m': env.route_end_m, 'smoke': ns.smoke}
        output_name = 'smoke_result.json' if ns.smoke else 'result.json'
        (ns.out_dir / output_name).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf8')
    except Exception as exc:
        marker = ns.out_dir / 'ABORTED_BY_INTERRUPTION.txt'
        marker.write_text(f'{type(exc).__name__}: {exc}\n', encoding='utf8')
        raise
    finally:
        env.close()


if __name__ == '__main__':
    main()
