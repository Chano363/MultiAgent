#!/usr/bin/env python3
"""Fixed-sample neutrality + field integrity test for the probe-only online diag logging."""
import argparse
import copy
import hashlib
import json
import random
import sys
from pathlib import Path

import numpy as np
import torch


def sha_state(sd):
    h = hashlib.sha256()
    for k in sorted(sd):
        v = sd[k]
        if torch.is_tensor(v):
            h.update(k.encode())
            h.update(v.detach().cpu().contiguous().numpy().tobytes())
        else:
            h.update(k.encode())
            h.update(json.dumps(v, sort_keys=True, default=str).encode())
    return h.hexdigest()


def sha_obj(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()


def rng_snapshot(bundle):
    snap = {
        'torch': torch.get_rng_state().clone(),
        'np': copy.deepcopy(np.random.get_state()),
        'py': random.getstate(),
        'fast_torch': bundle.fast._rng.get_state().clone(),
        'fast_np': copy.deepcopy(bundle.fast._np_rng.get_state()),
    }
    return snap


def rng_equal(a, b):
    return (torch.equal(a['torch'], b['torch'])
            and np.array_equal(a['np'][1], b['np'][1]) and a['np'][2:] == b['np'][2:]
            and a['py'] == b['py']
            and torch.equal(a['fast_torch'], b['fast_torch'])
            and np.array_equal(a['fast_np'][1], b['fast_np'][1])
            and a['fast_np'][2:] == b['fast_np'][2:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--deployment-root', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    root = Path(args.deployment_root).resolve()
    out_path = Path(args.out).resolve()
    sys.path.insert(0, str(root))
    torch.set_num_threads(1)

    from src.algorithms.fast_chase_agent import FastChaseAgent
    from src.algorithms.mappo_agent import MAPPOAgent
    from src.environments.train_fleet_env import TrainFleetEnv
    from src.trainer.dual_rate import DualRateFleetAgent, DualRateFleetInteraction
    from src.trainer.specs.fast_chase_spec import compute_fast_chase_input_standardization

    fixed = np.array([
        [100.0, 5000.0, 15.0, 14.0, 100.0, 1.0, 0.0, 0.0],
        [120.0, 5200.0, 17.0, 15.0, 110.0, 1.0, 1.0, 1.0],
        [90.0, 4800.0, 13.0, 12.0, 90.0, 0.0, 0.0, 1.0],
        [110.0, 5100.0, 16.0, 16.0, 105.0, 1.0, 1.0, 0.0],
    ], dtype=np.float32)
    env_cfg = {
        'num_trains': 3, 'consist_preset': '10kt_1plus0',
        'grade_profile': 'long_downhill', 'target_speed': 20.0,
        'max_steps': 10, 'decompose': 'loco_ed_ab',
        'follower_chase_fast_policy': True,
        'follower_chase_fast_supply': 'learned',
        'record_ed_audit': True,
    }

    def run(probe_on):
        torch.manual_seed(2026)
        np.random.seed(2026)
        random.seed(2026)
        env = TrainFleetEnv(env_cfg)
        try:
            slow = MAPPOAgent(
                num_drones=3, obs_per_drone=12, act_per_drone=2, device='cpu',
                critic='per_agent', decision_interval=10, physics_dt=0.1,
                learning_rate=1e-4, epochs=1, batch_size=1, entropy_coef=0.005)
            fast = FastChaseAgent(
                num_followers=2, v_min=11.111, v_max=20.8333, device='cpu',
                epochs=1, batch_size=1, rng_seed=17, entropy_coef=0.005)
            fast.bind_input_standardization(compute_fast_chase_input_standardization(fixed))
            if probe_on:
                fast._probe_capture = True
            bundle = DualRateFleetAgent(slow, fast, supply='learned')
            inter = DualRateFleetInteraction(
                bundle, env, num_agents=env.num_agents, act_dim=env.act_dim,
                decision_interval=10, probe_online_diag=probe_on)
            inter.set_log_context(episode=1, trajectory_index=0)
            obs, _ = env.reset(options={'speed': 60.0 / 3.6})
            env_act, value, aux = inter.act(obs)
            traj = []
            ep_r = 0.0
            for step in range(10):
                nxt, r_step, term, trunc, info = env.step(env_act)
                done = bool(term or trunc or step == 9)
                inter.observe_raw_step(r_step, done, info)
                traj.append({
                    'obs': np.asarray(obs, dtype=np.float32).copy(),
                    'act': np.asarray(env_act, dtype=np.float32).copy(),
                    'reward': float(r_step),
                    'next_obs': np.asarray(nxt, dtype=np.float32).copy(),
                })
                ep_r += r_step
                obs = nxt
            ctx = inter.export_probe_fast_context() if probe_on else None
            inter.observe(None, env_act, value, obs, ep_r, True, info, aux)
            metrics = inter.end_episode()
            diag = getattr(fast, '_last_update_diag', None)
            return {
                'traj': traj,
                'slow_policy': sha_state(bundle.slow.policy.state_dict()),
                'slow_value': sha_state(bundle.slow.value.state_dict()),
                'fast_policy': sha_state(bundle.fast.policy.state_dict()),
                'fast_value': sha_state(bundle.fast.value.state_dict()),
                'slow_opt': sha_obj(bundle.slow.optimizer.state_dict()),
                'fast_opt': sha_obj(bundle.fast.optimizer.state_dict()),
                'slow_step': int(bundle.slow.training_step),
                'fast_step': int(bundle.fast.training_step),
                'rng': rng_snapshot(bundle),
                'metrics': {k: metrics.get(k) for k in (
                    'fast_rollout_decisions', 'fast_valid_decision_fraction',
                    'fast_noise_std_mean', 'fast_log_std_mean',
                    'fast_sample_entropy_mean', 'fast_switch_rate_rollout',
                    'fast_true_objective', 'fast_optimizer_steps',
                    'fast_update_applied', 'fast_training_step')},
                'ctx': ctx, 'diag': diag, 'fast': fast,
            }
        finally:
            env.close()

    active = run(True)
    disabled = run(False)
    traj_equal = (len(active['traj']) == len(disabled['traj']) and all(
        np.array_equal(x['obs'], y['obs']) and np.array_equal(x['act'], y['act'])
        and x['reward'] == y['reward']
        and np.array_equal(x['next_obs'], y['next_obs'])
        for x, y in zip(active['traj'], disabled['traj'])))
    weights_equal = all(active[k] == disabled[k] for k in (
        'slow_policy', 'slow_value', 'fast_policy', 'fast_value',
        'slow_opt', 'fast_opt', 'slow_step', 'fast_step'))
    rng_eq = rng_equal(active['rng'], disabled['rng'])
    fields = {}
    diag_checks = {}
    ctx = active['ctx']
    diag = active['diag']
    if isinstance(ctx, dict) and isinstance(diag, dict):
        expected_ctx_shapes = {
            'fast_obs': (10, 2, 8), 'b_sampled': (10, 2),
            'z_sampled': (10, 2), 'x_sampled': (10, 2),
            'v_req_mps': (10, 2), 'v_req_clipped_mps': (10, 2),
            'log_prob_old': (10, 2), 'mu': (10, 2), 'log_std': (10, 2),
            'noise_std': (10, 2), 'switch_prob': (10, 2),
            'entropy': (10, 2), 'coord_vmin_adj': (10, 2),
            'decoded_v_bound_min': (10, 2), 'lift': (10, 2),
            'gap_err_control_m': (10, 2), 'lead_tail_position_m': (10, 2),
            'self_head_position_m': (10, 2), 'target_effective_gap_m': (10, 2),
            'lead_head_speed_mps': (10, 2), 'self_head_speed_mps': (10, 2),
            'head_position_m': (10, 3), 'raw_step_index': (10,),
            'time_s': (10,), 'reward': (10,), 'done': (10,),
            'step_peak_coupler_n': (10,),
        }
        for k, shp in expected_ctx_shapes.items():
            arr = ctx.get(k)
            ok = isinstance(arr, np.ndarray) and tuple(arr.shape) == shp
            if ok and arr.dtype.kind in 'fc':
                ok = bool(np.isfinite(arr).all())
            fields[k] = {'shape': None if arr is None else list(arr.shape),
                         'dtype': None if arr is None else str(arr.dtype),
                         'shape_ok': ok}
        for k in ('value_denorm', 'value_raw', 'gae_raw', 'return_target',
                  'return_target_clipped', 'advantage_normalized',
                  'return_norm_target', 'mask'):
            arr = diag.get(k)
            diag_checks[k] = {
                'shape': None if arr is None else list(arr.shape),
                'finite': bool(np.isfinite(arr).all()) if isinstance(arr, np.ndarray)
                and arr.dtype.kind in 'fc' else None,
                'shape_ok': isinstance(arr, np.ndarray) and tuple(arr.shape) == (10, 2),
            }
        # GAE recompute from logged online transition fields.
        g_adv, g_ret = active['fast'].compute_gae(
            diag['reward'], diag['value_denorm'], diag['done'], diag['mask'])
        diag_checks['gae_recompute_max_abs_diff'] = float(np.max(np.abs(g_adv - diag['gae_raw'])))
        diag_checks['return_recompute_max_abs_diff'] = float(np.max(np.abs(g_ret - diag['return_target'])))
        diag_checks['reward_matches_context'] = bool(
            np.array_equal(diag['reward'], ctx['reward']))
        diag_checks['done_matches_context'] = bool(
            np.array_equal(diag['done'], ctx['done']))
        diag_checks['b_matches_context'] = bool(
            np.array_equal(np.asarray(diag['b']), np.asarray(ctx['b_sampled'])))
        diag_checks['z_close_context'] = bool(
            np.allclose(diag['z'], ctx['z_sampled'], atol=1e-6, rtol=1e-6))
    fields_ok = bool(fields) and all(v['shape_ok'] for v in fields.values())
    diag_ok = bool(diag_checks) and diag_checks.get('gae_recompute_max_abs_diff', 1e9) < 1e-8 \
        and diag_checks.get('return_recompute_max_abs_diff', 1e9) < 1e-8 \
        and all(v['shape_ok'] for k, v in diag_checks.items()
                if isinstance(v, dict))
    all_pass = bool(traj_equal and weights_equal and rng_eq and fields_ok and diag_ok)
    result = {
        'schema': 'probe_online_diag_invariance_v1',
        'probe_only': True, 'not_for_acceptance': True,
        'fixed_sample_steps': 10,
        'trajectory_equal': bool(traj_equal),
        'weights_and_optimizer_equal': bool(weights_equal),
        'rng_equal': bool(rng_eq),
        'context_fields': fields, 'context_fields_ok': fields_ok,
        'update_diag_checks': diag_checks, 'update_diag_ok': diag_ok,
        'metrics_equal': active['metrics'] == disabled['metrics'],
        'all_pass': all_pass,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ('context_fields', 'update_diag_checks')}, indent=2))
    return 0 if all_pass else 1


if __name__ == '__main__':
    raise SystemExit(main())
