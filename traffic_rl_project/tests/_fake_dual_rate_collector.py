"""Synthetic production-format collector fixture for E4 offline acceptance.

No simulator/env is constructed.  Writes the same raw bundle shape as
scripts/probes/paired_reward_collector.py plus summary-compatible metrics.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import yaml

ap = argparse.ArgumentParser()
ap.add_argument('--experiment', required=True)
ap.add_argument('--checkpoint', required=True)
ap.add_argument('--eval-seed', type=int, required=True)
ap.add_argument('--out-dir', required=True)
ap.add_argument('--max-steps', type=int, default=45000)
ap.add_argument('--fixed-speed', type=float, default=None)
ap.add_argument('--rule-only', action='store_true')
ns = ap.parse_args()
out = Path(ns.out_dir)
out.mkdir(parents=True, exist_ok=False)
raw = yaml.safe_load(Path(ns.experiment).read_text(encoding='utf-8'))
env_cfg = raw.get('env_cfg', {})
supply = str(env_cfg.get('follower_chase_fast_supply', 'learned'))
arm = Path(ns.checkpoint).resolve().parent.name
control = {}
ctl_path = os.environ.get('DUAL_RATE_FAKE_CONTROL')
if ctl_path and Path(ctl_path).is_file():
    control = json.loads(Path(ctl_path).read_text(encoding='utf-8'))
mode = control.get('mode', 'ok')
if ns.rule_only:
    raise SystemExit('fake collector: rule-only not expected in dual-rate acceptance')
n = int(control.get('steps', 60))
endpoint = float(control.get('endpoint_m', 49650.0))
if mode == 'incomplete':
    endpoint = float(control.get('incomplete_endpoint_m', 100.0))
peak = float(control.get('peak_coupler_kN', 800.0))
if mode == 'peak_fail':
    peak = float(control.get('fail_peak_coupler_kN', 1600.0))
band = float(control.get('band_rate', 0.95))
pair_err = control.get('pair_err_m', [120.0, 120.0])
pair_err = np.asarray(pair_err, dtype=np.float64).reshape(2)
safe = np.full((n, 2), 100.0, dtype=np.float64)
gap = np.full((n, 2), 1.1 * 100.0, dtype=np.float64) + pair_err[None, :]
names = np.array(['gap', 'speed'])
terms = np.zeros((n, 2), dtype=np.float64)
terms[:, 0] = 1.0
reward = np.ones(n, dtype=np.float64)
v_min = float(env_cfg.get('v_min', 11.111))
v_max = float(env_cfg.get('v_max', 20.833333333333332))
decision_interval = int(control.get('decision_interval', 10))
if decision_interval < 1:
    raise SystemExit('fake collector interval must be positive')
# Rule-compatible per-cell labels: strictly >25m deadband; exact 25m off.
desired_b = np.tile((np.arange(n) % 2).astype(np.int64)[:, None], (1, 2))
target_gap = 128.0
gap_delta = np.where(desired_b == 1, target_gap + 25.5, target_gap + 25.0)
self_pos = np.full((n, 2), 2875.0, dtype=np.float64)
lead_speed = np.where(desired_b == 1, 14.3, 14.2)
self_speed = np.full((n, 2), 16.0, dtype=np.float64)
target_valid = np.ones((n, 2), dtype=bool)
cyclic_before = np.zeros((n, 2), dtype=bool)
is_tail = np.tile(np.array([False, True]), (n, 1))
ti = np.tile(np.array([1, 2], dtype=np.int64), (n, 1))
step = np.tile(np.arange(n, dtype=np.int64)[:, None], (1, 2))
obs_fast = np.zeros((n, 2, 8), dtype=np.float32)
detail_cells = [['' for _ in range(2)] for _ in range(n)]
b = np.zeros((n, 2), dtype=np.int64)
raw_v_req = lead_speed + 0.8
v_req = np.clip(raw_v_req, v_min, v_max)
gap_err = gap_delta - target_gap
for i in range(n):
    for j in range(2):
        b[i, j] = int(gap_err[i, j] > 25.0)
        detail = {
            'lead_tail_minus_self_head_m': float(gap_delta[i, j]),
            'lead_tail_position_m': float(self_pos[i, j] + gap_delta[i, j]),
            'lead_head_speed_mps': float(lead_speed[i, j]),
            'self_head_position_m': float(self_pos[i, j]),
            'self_head_speed_mps': float(self_speed[i, j]),
            'target_effective_gap_m': float(target_gap),
            'target_valid_bool': bool(target_valid[i, j]),
            'cyclic_before_bool': bool(cyclic_before[i, j]),
            'follower_role_is_tail': bool(is_tail[i, j]),
            'gap_err_control_m': float(gap_err[i, j]),
        }
        detail_cells[i][j] = json.dumps(
            detail, ensure_ascii=True, separators=(',', ':'))
        obs_fast[i, j] = np.asarray([
            detail['lead_tail_minus_self_head_m'],
            detail['self_head_position_m'],
            detail['lead_head_speed_mps'],
            detail['self_head_speed_mps'],
            detail['target_effective_gap_m'],
            float(detail['target_valid_bool']),
            float(detail['cyclic_before_bool']),
            float(detail['follower_role_is_tail']),
        ], dtype=np.float32)
coords = np.full((n, 2), -0.23, dtype=np.float64)
decoded = np.where(b == 0, coords, np.maximum(coords, v_req - v_min))
if supply == 'rule':
    log_prob = np.full((n, 2), np.nan, dtype=np.float64)
    z = np.full((n, 2), np.nan, dtype=np.float64)
    x_arr = np.full((n, 2), np.nan, dtype=np.float64)
else:
    log_prob = np.full((n, 2), -0.5, dtype=np.float64)
    z = np.zeros((n, 2), dtype=np.float64)
    x_arr = (v_req - v_min) / (v_max - v_min)
safety_events = np.full((n, 2), '[]', dtype='<U2')
decision_terms = np.add.reduceat(
    terms, np.arange(0, n, decision_interval), axis=0)
traj = {
    'reward': reward,
    'reward_terms': terms,
    'reward_term_names': names,
    'decision_reward_terms': decision_terms,
    'gap_air': gap,
    'safe_gap_m': safe,
    'actions': np.zeros((n, 3, 2), dtype=np.float64),
    'executed_actions': np.zeros((n, 3, 2), dtype=np.float64),
    'baseline_actions': np.zeros((n, 3, 2), dtype=np.float64),
    'ab_safety_vetoed_count': np.zeros((n,), dtype=np.int64),
    'fast_chase_event_count': np.full((n,), 2, dtype=np.int64),
    'fast_b': b, 'fast_ti': ti, 'fast_step': step,
    'fast_obs': obs_fast, 'fast_obs_detail_json': np.asarray(detail_cells),
    'fast_v_req_mps': v_req, 'fast_x': x_arr,
    'fast_log_prob': log_prob, 'fast_z': z,
    'fast_decoded_v_bound_min': decoded,
    'fast_coord_vmin_adj': coords,
    'fast_controller_baseline_ed': np.zeros((n, 2, 1)),
    'fast_controller_baseline_ab': np.zeros((n, 2, 1)),
    'fast_controller_final_ed': np.zeros((n, 2, 1)),
    'fast_env_final_ed': np.zeros((n, 2, 1)),
    'fast_env_final_ab': np.zeros((n, 2, 1)),
    'fast_actual_loco_ed': np.zeros((n, 2, 1)),
    'fast_actions_modified': np.zeros((n, 2), dtype=bool),
    'fast_ab_safety_vetoed': np.zeros((n, 2), dtype=bool),
    'fast_safety_events': safety_events,
    'fast_actual_tractive_n': np.zeros((n, 2, 2)),
    'fast_actual_ed_n': np.zeros((n, 2, 2)),
    'fast_actual_air_n': np.zeros((n, 2, 2)),
    'fast_actual_coupler_interface_n': np.zeros((n, 2, 2)),
}
for i in range(3):
    traj[f'train{i}_velocity_mps'] = np.full((n, 1), 15.0, dtype=np.float64)
    traj[f'train{i}_safety_events'] = np.full((n,), '[]')
    traj[f'train{i}_tractive_n'] = np.zeros((n, 2), dtype=np.float64)
np.savez_compressed(out / 'trajectory.npz', **traj)
decisions = len(decision_terms)
(out / 'intervals.json').write_text(json.dumps({
    'decision_interval': decision_interval, 'step_count': n,
    'decision_count': decisions,
    'last_interval_steps': ((n - 1) % decision_interval + 1)}),
    encoding='utf-8')
runtime = {k: env_cfg[k] for k in (
    'speed_band_shape', 'speed_ref_w', 'speed_under_w', 'gap_eff_shape',
    'gap_eff_w', 'gap_eff_scale_m', 'reward_combine')}
args = {
    'eval_seed': int(ns.eval_seed), 'init_speed_kmh': float(ns.fixed_speed),
    'max_steps': int(ns.max_steps), 'n_seed': 1,
    'random_init_speed': False, 'decision_interval': decision_interval,
}
valid = np.isfinite(safe)
err = np.where(valid, gap - 1.1 * safe, 0.0)
counts = valid.sum(axis=1)
metric_gap = float(np.mean(np.abs(err.sum(axis=1)) / np.maximum(counts, 1)))
ckpt_sha = hashlib.sha256(Path(ns.checkpoint).read_bytes()).hexdigest()
experiment_sha = hashlib.sha256(Path(ns.experiment).read_bytes()).hexdigest()
metric = {
    'gap_err_mean_abs_m': metric_gap,
    'peak_coupler_kN': peak,
    'band_rate': band,
    'rear_end_steps': 0,
    'gap_min_m': 100.0,
    'viol': 0.0,
    'reward': float(reward.sum()),
}
payload = {
    'metadata': {
        'reward_runtime': runtime,
        'checkpoint_sha256': ckpt_sha,
        'experiment_sha256': experiment_sha,
        'policy_mode': 'deterministic',
        'fast_chase_supply': supply,
        'eval_args': dict(args),
    },
    'args': args,
    'result': metric,
    'endpoint_m': endpoint,
    'route_end_m': float(env_cfg.get('route_end_m', 49600)),
    'smoke': False,
}
(out / 'result.json').write_text(json.dumps(payload), encoding='utf-8')
