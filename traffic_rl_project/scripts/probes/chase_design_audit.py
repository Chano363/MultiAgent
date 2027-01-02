"""Read-only A1-A4 audit for the chase lower-bound design task (2026-12-19).

No rollout, environment step, training update or cloud call is performed.
The environment is instantiated only to read constants/curves and construct
the fixed reset initial state used by the archived trajectories.  All
statistics are reconstructed from archived trajectories and metadata.
"""
import csv
import datetime as dt
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.environments.train_fleet_env import TrainFleetEnv  # noqa: E402
from src.train_dynamics.etcs_braking import EbdTarget  # noqa: E402

OUT_EVIDENCE = Path(__file__).resolve().parents[2] / 'outputs' / 'logs' / 'review'
REVIEW = OUT_EVIDENCE / 'handoff_traction_20261218'
PAIRS = REVIEW / 'chase_lift_ablation_20261219'
CHECKPOINT_ROOT = (ROOT / 'outputs' / 'checkpoints' / 'formation_10kt_1plus108'
                   / 'handoff_traction_s2_20261218_100404')
RULE_DIR = CHECKPOINT_ROOT / 'H0' / 'eval' / 'rule'
H0_YAML = CHECKPOINT_ROOT / 'H0' / 'experiment.yaml'
H1_YAML = CHECKPOINT_ROOT / 'H1' / 'experiment.yaml'
SKIP_YAML = PAIRS / 'experiment_chase_skip.yaml'
COLLECTOR = ROOT / 'scripts' / 'probes' / 'paired_reward_collector.py'
POINTS = ('H1_BC', 'ep5', 'ep10', 'ep15', 'ep20')
INTERVAL = 10
EPS = 1e-12
SAFETY_RULES = ('coupler_force_limit', 'min_gap', 'overspeed',
                'etcs_ebi', 'etcs_permitted', 'etcs_ebi_stop_hold')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def now_str():
    return dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def recursive_diff(a, b, prefix=''):
    rows = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            p = f'{prefix}.{k}'.strip('.')
            if k not in a:
                rows.append({'path': p, 'left': '<absent>', 'right': b[k]})
            elif k not in b:
                rows.append({'path': p, 'left': a[k], 'right': '<absent>'})
            else:
                rows.extend(recursive_diff(a[k], b[k], p))
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            rows.extend(recursive_diff(x, y, f'{prefix}[{i}]'))
    elif a != b:
        rows.append({'path': prefix, 'left': a, 'right': b})
    return rows


def qstats(values):
    arr = np.asarray(values, dtype=float)
    n = int(arr.size)
    if n == 0:
        return {'count': 0}
    a = np.abs(arr)
    return {
        'count': n,
        'sum': float(arr.sum()),
        'mean': float(arr.mean()),
        'mean_abs': float(a.mean()),
        'min': float(arr.min()),
        'max': float(arr.max()),
        'abs_p50': float(np.quantile(a, 0.5)),
        'abs_p90': float(np.quantile(a, 0.9)),
        'abs_p99': float(np.quantile(a, 0.99)),
        'abs_max': float(a.max()),
        'zero_count': int(np.sum(a <= EPS)),
        'nonzero_count': int(np.sum(a > EPS)),
        'gt_1m': int(np.sum(a > 1.0)),
        'gt_5m': int(np.sum(a > 5.0)),
        'gt_20m': int(np.sum(a > 20.0)),
        'gt_50m': int(np.sum(a > 50.0)),
        'positive_count': int(np.sum(arr > EPS)),
        'negative_count': int(np.sum(arr < -EPS)),
    }


def build_env():
    cfg = dict(yaml.safe_load(H1_YAML.read_text(encoding='utf-8'))['env_cfg'])
    cfg['eval_mode'] = True
    env = TrainFleetEnv(cfg)
    env.reset(options={'speed': 60.0 / 3.6})
    return env


class Audit:
    def __init__(self):
        self.env = build_env()
        self.init_pos = [tr.dynamics.pos.copy() for tr in self.env.trains]
        self.init_vel = [tr.dynamics.vel.copy() for tr in self.env.trains]
        self.init_heads = self.env._train_heads.copy()
        self.v_max = float(self.env.v_max)
        self.v_min = float(self.env.v_min)
        self.deadband = float(self.env.lean_chase_deadband_m)
        self.fallback_d_safe = float(self.env._fallback_d_safe())
        self.arms = [{
            'name': 'rule', 'group': 'rule', 'dir': RULE_DIR,
            'skip': False, 'is_rule': True, 'point': None,
        }]
        for point in POINTS:
            self.arms.append({
                'name': f'{point}__orig', 'group': 'H1_orig',
                'dir': PAIRS / f'{point}__orig', 'skip': False,
                'is_rule': False, 'point': point,
            })
            self.arms.append({
                'name': f'{point}__chase_skip', 'group': 'H1_chase_skip',
                'dir': PAIRS / f'{point}__chase_skip', 'skip': True,
                'is_rule': False, 'point': point,
            })

    def ceiling_from_proxy(self, ti, pos_self, vmax_adj):
        proxy = SimpleNamespace(
            dynamics=SimpleNamespace(pos=np.array([float(pos_self)])),
            line_limit_lookup_kmh=self.env.trains[ti].line_limit_lookup_kmh,
            safety=None, etcs_targets=(),
        )
        return float(self.env.multi_loco_controllers[ti]._operating_ceiling(
            proxy, self.v_max, vmax_adj))

    def target_at(self, lead_tail, lead_speed, self_speed, self_head):
        """Return (d_eff, valid, d_safe) matching _formation_ref_gap(ti)."""
        if lead_tail <= self_head:
            return 0.0, True, 0.0
        try:
            raw = self.env.etcs_curve.braking_distance(
                float(self_speed), float(self_head),
                EbdTarget(position_m=float(lead_tail),
                          speed_mps=float(lead_speed), kind='gap'))
            if np.isfinite(raw):
                return 1.1 * float(raw), True, float(raw)
        except Exception:
            pass
        return 1.1 * self.fallback_d_safe, False, None

    def reconstruct_column(self, common, ti, skip, audit_arrays):
        pos, vel = common['pos'], common['vel']
        cyc = common['cyclic'][ti]
        n = len(cyc)
        ctrl = self.env.multi_loco_controllers[ti]
        hold_steps = int(round(ctrl.ed_release_hold_s / ctrl.dt))
        coord_arch = audit_arrays['coord_traction'][:, ti]
        base_ed = audit_arrays['baseline_ed'][:, ti]
        out = {k: np.zeros(n, dtype=float) for k in (
            'target', 'gap_err', 'coord_recon', 'vmax_adj', 'vmin_chase',
            'vmin_no', 'eff_vmin_actual', 'eff_vmin_alt', 'release_actual',
            'release_alt', 'trigger', 'eff_vmax', 'release_ceiling',
            'self_speed', 'lead_speed', 'self_head', 'lead_tail', 'gap',
            'max_vel', 'ff_blend', 'ff_blend_alt',
        )}
        for k in ('valid', 'hit', 'cyclic_pred_actual', 'cyclic_pred_alt',
                  'cyclic_pred_actual_raw', 'cyclic_pred_alt_raw',
                  'exit_flip', 'alt_mismatch', 'hold_active', 'ff_hit',
                  'ff_hit_alt', 'was_braking'):
            out[k] = np.zeros(n, dtype=bool)
        coord_maxdiff = 0.0
        coord_mismatch = 0
        cyclic_mismatch = 0
        ff_no_hit_baseline_nonzero = 0
        ff_hit_baseline_positive = 0
        ff_hit_count = 0
        hold_active_count = 0
        hold_baseline_positive = 0
        hold = 0
        for t in range(n):
            if t == 0:
                lead_pos = pos[ti - 1][t]
                lead_vel = vel[ti - 1][t]
                self_pos = self.init_pos[ti]
                self_vel = self.init_vel[ti]
                head = float(self.init_heads[ti])
            else:
                lead_pos = pos[ti - 1][t]
                lead_vel = vel[ti - 1][t]
                self_pos = pos[ti][t - 1]
                self_vel = vel[ti][t - 1]
                head = float(self_pos[0])
            lead_tail = float(lead_pos[-1])
            lead_speed = float(lead_vel[0])
            self_speed = float(self_vel[0])
            max_vel = float(np.max(self_vel))
            target, valid, _ = self.target_at(
                lead_tail, lead_speed, self_speed, head)
            gap = lead_tail - head
            gap_err = gap - target
            vmax_coord, vmin_coord, coord_tr = ctrl.coordination_adj(
                gap_err=gap_err, rel_speed=self_speed - lead_speed,
                kp_gap=self.env.LEAN_KP_GAP,
                traction_coef=self.env.LEAN_TRACTION_COEF,
                max_traction=self.env.LEAN_MAX_TRACTION,
                max_adj=self.env.LEAN_MAX_ADJ)
            vmax_adj = min(float(vmax_coord),
                           lead_speed + self.env.follower_chase_offset_mps - self.v_max)
            dead_hit = bool(gap_err > self.deadband)
            chase_v = float(np.clip(
                lead_speed + self.env.lean_chase_delta_mps, self.v_min, self.v_max))
            chase_min = chase_v - self.v_min
            vmin_chase = max(float(vmin_coord), chase_min) if dead_hit else float(vmin_coord)
            vmin_no = float(vmin_coord)
            vmin_actual = vmin_no if skip else vmin_chase
            vmin_alt = vmin_chase if skip else vmin_no
            eff_vmax = self.ceiling_from_proxy(ti, float(self_pos[0]), vmax_adj)
            release_ceiling = max(0.0, eff_vmax - ctrl.AB_SUPPRESS_MARGIN_MPS)
            eff_actual = min(self.v_min + vmin_actual, release_ceiling)
            eff_alt = min(self.v_min + vmin_alt, release_ceiling)
            trigger = min(eff_vmax, ctrl.cyclic_brake_trigger_kmh / 3.6)
            rel_actual = min(max(eff_actual, ctrl.cyclic_release_kmh / 3.6),
                             release_ceiling)
            rel_alt = min(max(eff_alt, ctrl.cyclic_release_kmh / 3.6),
                          release_ceiling)
            form_ceiling = min(self.v_max, self.v_max + vmax_adj)
            was = False if t == 0 else bool(cyc[t - 1])
            trig_branch = bool(self_speed >= trigger or max_vel >= form_ceiling)

            def decide(rel):
                if trig_branch:
                    return True
                if self_speed <= rel and max_vel <= release_ceiling:
                    return False
                return was

            pred_actual = decide(rel_actual)
            pred_alt = decide(rel_alt)
            actual = bool(cyc[t])
            # Controller internal hold state follows the actual archived trajectory.
            if was and not actual:
                hold = hold_steps
            if actual:
                hold = 0
                hold_active = False
            elif hold > 0:
                hold_active = True
                hold -= 1
            else:
                hold_active = False
            ff_hit = bool((not actual) and (not hold_active)
                          and self_speed >= eff_actual)
            ff_hit_alt = bool((not actual) and (not hold_active)
                              and self_speed >= eff_alt)
            blend = float(np.clip(
                (self_speed - eff_actual) / ctrl.AB_SUPPRESS_MARGIN_MPS, 0.0, 1.0)
                ) if ff_hit else 0.0
            blend_alt = float(np.clip(
                (self_speed - eff_alt) / ctrl.AB_SUPPRESS_MARGIN_MPS, 0.0, 1.0)
                ) if ff_hit_alt else 0.0
            out['target'][t] = target
            out['valid'][t] = valid
            out['gap_err'][t] = gap_err
            out['hit'][t] = dead_hit
            out['coord_recon'][t] = coord_tr
            out['vmax_adj'][t] = vmax_adj
            out['vmin_chase'][t] = vmin_chase
            out['vmin_no'][t] = vmin_no
            out['eff_vmin_actual'][t] = eff_actual
            out['eff_vmin_alt'][t] = eff_alt
            out['release_actual'][t] = rel_actual
            out['release_alt'][t] = rel_alt
            out['trigger'][t] = trigger
            out['eff_vmax'][t] = eff_vmax
            out['release_ceiling'][t] = release_ceiling
            out['self_speed'][t] = self_speed
            out['lead_speed'][t] = lead_speed
            out['self_head'][t] = head
            out['lead_tail'][t] = lead_tail
            out['gap'][t] = gap
            out['max_vel'][t] = max_vel
            out['ff_blend'][t] = blend
            out['ff_blend_alt'][t] = blend_alt
            out['ff_hit'][t] = ff_hit
            out['ff_hit_alt'][t] = ff_hit_alt
            out['hold_active'][t] = hold_active
            out['was_braking'][t] = was
            out['cyclic_pred_actual'][t] = pred_actual
            out['cyclic_pred_alt'][t] = pred_alt
            out['cyclic_pred_actual_raw'][t] = pred_actual
            out['cyclic_pred_alt_raw'][t] = pred_alt
            out['exit_flip'][t] = bool(
                (not skip) and was and (not pred_actual) and pred_alt)
            out['alt_mismatch'][t] = bool(pred_alt != actual)
            cdiff = abs(float(coord_tr) - float(coord_arch[t]))
            coord_maxdiff = max(coord_maxdiff, cdiff)
            if cdiff > 1e-9:
                coord_mismatch += 1
            if pred_actual != actual:
                cyclic_mismatch += 1
            if (not actual) and (not hold_active) and (not ff_hit) and abs(float(base_ed[t])) > 1e-12:
                ff_no_hit_baseline_nonzero += 1
            if ff_hit:
                ff_hit_count += 1
                if float(base_ed[t]) > 1e-12:
                    ff_hit_baseline_positive += 1
            if hold_active:
                hold_active_count += 1
                if float(base_ed[t]) > 1e-12:
                    hold_baseline_positive += 1
        validation = {
            'coord_max_abs_diff': coord_maxdiff,
            'coord_mismatch_count_gt_1e9': coord_mismatch,
            'cyclic_mismatch_count': cyclic_mismatch,
            'ff_no_hit_baseline_nonzero': ff_no_hit_baseline_nonzero,
            'ff_hit_count': ff_hit_count,
            'ff_hit_baseline_positive': ff_hit_baseline_positive,
            'hold_active_count': hold_active_count,
            'hold_baseline_positive': hold_baseline_positive,
        }
        return out, validation


def transition_summary(target, valid):
    prev_v, cur_v = valid[:-1], valid[1:]
    jumps = np.diff(target)
    pairs = {
        'valid_to_valid': (True, True),
        'valid_to_fallback': (True, False),
        'fallback_to_valid': (False, True),
        'fallback_to_fallback': (False, False),
    }
    result = {}
    for name, (a, b) in pairs.items():
        mask = (prev_v == a) & (cur_v == b)
        result[name] = qstats(jumps[mask])
    # Run-length of fallback stretches.
    runs = []
    run = 0
    for v in valid:
        if not v:
            run += 1
        elif run:
            runs.append(run)
            run = 0
    if run:
        runs.append(run)
    result['fallback_runs'] = {
        'n_episodes': len(runs),
        'steps_total': int(sum(runs)),
        'min': int(min(runs)) if runs else None,
        'max': int(max(runs)) if runs else None,
        'p50': float(np.median(runs)) if runs else None,
        'p90': float(np.quantile(runs, 0.9)) if runs else None,
    }
    result['initial_valid'] = bool(valid[0])
    result['valid_steps'] = int(valid.sum())
    result['fallback_steps'] = int((~valid).sum())
    return result


def boundary_metrics(audit, ar, ti, hit, exit_flip, valid, pos, vel):
    n = len(hit)
    starts = list(range(0, n, INTERVAL))
    full = [t for t in starts if t + INTERVAL - 1 < n]
    obs_hit = {}
    obs_gap_err = {}
    for t in starts:
        if t == 0:
            lead_tail = float(audit.init_pos[ti - 1][-1])
            lead_speed = float(audit.init_vel[ti - 1][0])
            self_head = float(audit.init_pos[ti][0])
            self_speed = float(audit.init_vel[ti][0])
        else:
            lead_tail = float(pos[ti - 1][t - 1][-1])
            lead_speed = float(vel[ti - 1][t - 1][0])
            self_head = float(pos[ti][t - 1][0])
            self_speed = float(vel[ti][t - 1][0])
        target_obs, _, _ = audit.target_at(
            lead_tail, lead_speed, self_speed, self_head)
        ge = (lead_tail - self_head) - target_obs
        obs_gap_err[t] = float(ge)
        obs_hit[t] = bool(ge > audit.deadband)
    c = Counter()
    for t in full:
        w = hit[t:t + INTERVAL]
        oh = obs_hit[t]
        first = bool(w[0])
        any_hit = bool(w.any())
        all_hit = bool(w.all())
        mixed = any_hit and not all_hit
        c['windows'] += 1
        c['obs_hit_windows'] += int(oh)
        c['first_ctrl_hit_windows'] += int(first)
        c['any_ctrl_hit_windows'] += int(any_hit)
        c['all_ctrl_hit_windows'] += int(all_hit)
        c['mixed_ctrl_windows'] += int(mixed)
        c['both_hit'] += int(oh and any_hit)
        c['obs_only_false_positive'] += int(oh and not any_hit)
        c['missed_any_opportunity'] += int((not oh) and any_hit)
        c['neither'] += int((not oh) and not any_hit)
        c['boundary_vs_first_mismatch_windows'] += int(oh != first)
        c['obs_hold_errors_steps'] += int(np.sum(oh != w))
        c['first_ctrl_hold_errors_steps'] += int(np.sum(first != w))
    c['partial_windows'] = len(starts) - len(full)
    c['full_windows'] = len(full)
    c['windows_with_validity_change'] = int(sum(
        1 for t in full if np.any(valid[t:t + INTERVAL] != valid[t])))
    exits = np.flatnonzero(exit_flip)
    c['same_state_exit_flip_events'] = int(len(exits))
    if len(exits):
        c['exit_flip_obs_hit_at_window_start'] = int(sum(
            obs_hit[(int(t) // INTERVAL) * INTERVAL] for t in exits))
        c['exit_flip_first_ctrl_hit_at_window_start'] = int(sum(
            hit[(int(t) // INTERVAL) * INTERVAL] for t in exits))
    return dict(c), obs_hit


def analyze_arm(audit, arm):
    d = arm['dir']
    common = {}
    with np.load(d / 'trajectory.npz', allow_pickle=False) as z:
        common['pos'] = [z[f'train{i}_position_m'].astype(float) for i in range(3)]
        common['vel'] = [z[f'train{i}_velocity_mps'].astype(float) for i in range(3)]
        common['cyclic'] = [z[f'train{i}_cyclic_braking'].astype(bool) for i in range(3)]
        common['actions'] = z['actions'].astype(float)
        common['executed'] = z['executed_actions'].astype(float)
        common['baseline_actions'] = z['baseline_actions'].astype(float)
        common['safe_gap_m'] = z['safe_gap_m'].astype(float)
        common['gap_air'] = z['gap_air'].astype(float)
        common['veto'] = z['ab_safety_vetoed_count'].astype(int)
        common['tractive'] = [z[f'train{i}_tractive_n'].astype(float) for i in range(3)]
        common['coupler'] = [z[f'train{i}_coupler_interface_n'].astype(float)
                             for i in range(3)]
        common['air_active'] = [z[f'train{i}_air_active'].astype(bool) for i in range(3)]
        common['safety_events'] = [z[f'train{i}_safety_events'] for i in range(3)]
    with np.load(next(d.glob('ed_audit_*.npz')), allow_pickle=False) as a:
        audit_arrays = {k: a[k].astype(float) for k in (
            'coord_traction', 'baseline_ed', 'baseline_ab',
            'env_final_ed', 'rl_actions', 'requested_ed',
            'controller_final_ed')}
    receipt = read_json(d / 'result.json')
    n = len(common['pos'][0])
    result = receipt['result']
    safe = common['safe_gap_m']
    valid_pair = np.isfinite(safe)
    signed_err = common['gap_air'] - 1.1 * safe
    signed_err = np.where(valid_pair, signed_err, 0.0)
    gap_recomputed = float(
        (np.abs(signed_err.sum(axis=1))
         / valid_pair.sum(axis=1).clip(min=1)).mean())
    per_col = {}
    for ti in (1, 2):
        recon, validation = audit.reconstruct_column(common, ti, arm['skip'],
                                                     audit_arrays)
        col = 'middle' if ti == 1 else 'tail'
        # A2 target jumps
        trans = transition_summary(recon['target'], recon['valid'])
        # A3 boundary reachability
        bmetrics, obs_hit = boundary_metrics(
            audit, arm, ti, recon['hit'], recon['exit_flip'], recon['valid'],
            common['pos'], common['vel'])
        # A4 cross-tab
        cyc = common['cyclic'][ti]
        tractive = common['tractive'][ti].max(axis=1)
        coupler_max = np.abs(common['coupler'][ti]).max(axis=1)
        env_ed = audit_arrays['env_final_ed'][:, ti]
        coord = audit_arrays['coord_traction'][:, ti]
        actions = common['actions'][:, ti, :]
        decisions = actions[::INTERVAL]
        policy_ed_changes = int(np.count_nonzero(
            np.diff(decisions[:, 0]) != 0)) if len(decisions) > 1 else 0
        policy_ab_changes = int(np.count_nonzero(
            np.diff(decisions[:, 1]) != 0)) if len(decisions) > 1 else 0
        # windows
        full_blocks = n // INTERVAL
        cur = cyc[:full_blocks * INTERVAL].reshape(-1, INTERVAL)
        sw = np.sum(cur[:, 1:] != cur[:, :-1], axis=1)
        # safety events parse
        events_list = []
        for s in common['safety_events'][ti]:
            try:
                vals = json.loads(str(s))
            except Exception:
                vals = [str(s)] if str(s) else []
            events_list.append([str(x) for x in vals])
        safety_steps_any = np.array([len(v) > 0 for v in events_list], dtype=bool)
        rule_event_counts = Counter()
        rule_step_presence = {r: np.zeros(n, dtype=bool) for r in SAFETY_RULES}
        for t, vals in enumerate(events_list):
            for v in vals:
                rule_event_counts[v] += 1
                if v in rule_step_presence:
                    rule_step_presence[v][t] = True
        release = np.zeros(n, dtype=bool)
        release[1:] = cyc[:-1] & ~cyc[1:]
        apply_tr = np.zeros(n, dtype=bool)
        apply_tr[1:] = (~cyc[:-1]) & cyc[1:]
        high_release = release & (recon['self_speed'] * 3.6 > 50.0)
        stats = {
            'steps': int(n),
            'cyclic_true_steps': int(cyc.sum()),
            'cyclic_apply_transitions': int(apply_tr.sum()),
            'cyclic_release_transitions': int(release.sum()),
            'cyclic_state_switch_steps': int(np.count_nonzero(cyc[1:] != cyc[:-1])),
            'high_speed_release_gt50': int(high_release.sum()),
            'exit_flip_events': int(recon['exit_flip'].sum()),
            'high_speed_exit_flip_events': int((recon['exit_flip'] & (
                recon['self_speed'] * 3.6 > 50.0)).sum()),
            'alt_same_state_mismatch_steps': int(recon['alt_mismatch'].sum()),
            'deadband_hit_steps': int(recon['hit'].sum()),
            'target_fallback_steps': int((~recon['valid']).sum()),
            'ff_branch_hit_steps': int(recon['ff_hit'].sum()),
            'ff_blend_sum_on_hit': float(recon['ff_blend'][recon['ff_hit']].sum()),
            'ff_branch_hit_alt_steps': int(recon['ff_hit_alt'].sum()),
            'ed_hold_active_steps': int(recon['hold_active'].sum()),
            'actual_traction_steps': int((tractive > 1.0).sum()),
            'actual_traction_max_n': float(tractive.max()),
            'neg_ed_cmd_steps': int((env_ed < -1e-9).sum()),
            'neg_ed_cmd_min': float(env_ed.min()),
            'coord_positive_steps': int((coord > 0.0).sum()),
            'policy_ed_change_count': policy_ed_changes,
            'policy_ab_change_count': policy_ab_changes,
            'policy_action_change_count': int(policy_ed_changes + policy_ab_changes),
            'windows_full': int(full_blocks),
            'windows_with_cyclic_switch': int((sw > 0).sum()),
            'windows_with_ge2_cyclic_switches': int((sw > 1).sum()),
            'windows_cyclic_mixed': int(((cur.sum(axis=1) > 0) & (cur.sum(axis=1) < INTERVAL)).sum()),
            'release_air_active_after_count': int((release & common['air_active'][ti].any(axis=1)).sum()),
            'release_traction_gt1N_after_count': int((release & (tractive > 1.0)).sum()),
            'neg_ed_cmd_with_actual_traction_steps': int(((env_ed < -1e-9) & (tractive > 1.0)).sum()),
            'safety_event_steps_any': int(safety_steps_any.sum()),
            'safety_event_total_events': int(sum(len(v) for v in events_list)),
            'safety_any_and_ff_hit_steps': int((safety_steps_any & recon['ff_hit']).sum()),
            'safety_any_and_traction_steps': int((safety_steps_any & (tractive > 1.0)).sum()),
            'safety_any_and_cyclic_steps': int((safety_steps_any & cyc).sum()),
            'safety_any_and_release_transition_steps': int((safety_steps_any & release).sum()),
            'safety_any_and_neg_ed_cmd_steps': int((safety_steps_any & (env_ed < -1e-9)).sum()),
            'safety_any_and_deadband_hit_steps': int((safety_steps_any & recon['hit']).sum()),
            'coupler_over_limit_steps': int((coupler_max > 1e6).sum()),
            'coupler_peak_kN': float(coupler_max.max() / 1e3),
        }
        for r in SAFETY_RULES:
            stats[f'safety_rule_{r}_events'] = int(rule_event_counts.get(r, 0))
            stats[f'safety_rule_{r}_steps'] = int(rule_step_presence[r].sum())
        other_events = {k: int(v) for k, v in rule_event_counts.items()
                        if k not in SAFETY_RULES}
        stats['safety_other_events'] = other_events
        # A3 observed vs control-time gap error at window starts
        obs_gap = np.array([obs_hit[t] for t in sorted(obs_hit)], dtype=bool)
        starts = np.array(sorted(obs_hit), dtype=int)
        ctrl_gap = recon['gap_err'][starts]
        obs_gap_err = np.array([
            ((float(common['pos'][ti - 1][t - 1][-1]) if t > 0 else
              float(audit.init_pos[ti - 1][-1]))
             - (float(common['pos'][ti][t - 1][0]) if t > 0 else
                float(audit.init_pos[ti][0]))
             - audit.target_at(
                 float(common['pos'][ti - 1][t - 1][-1]) if t > 0 else
                 float(audit.init_pos[ti - 1][-1]),
                 float(common['vel'][ti - 1][t - 1][0]) if t > 0 else
                 float(audit.init_vel[ti - 1][0]),
                 float(common['vel'][ti][t - 1][0]) if t > 0 else
                 float(audit.init_vel[ti][0]),
                 float(common['pos'][ti][t - 1][0]) if t > 0 else
                 float(audit.init_pos[ti][0]))[0])
            for t in starts])
        bmetrics.pop('windows', None)
        bmetrics['boundary_gap_minus_ctrl_gap'] = qstats(obs_gap_err - ctrl_gap)
        bmetrics['obs_hit_count_at_starts'] = int(obs_gap.sum())
        bmetrics['control_hit_count_at_starts'] = int(recon['hit'][starts].sum())
        a5 = None
        if not arm['skip']:
            ctrl = audit.env.multi_loco_controllers[ti]
            delta = float(audit.env.lean_chase_delta_mps)
            raw_chase = np.maximum(
                recon['vmin_no'],
                np.clip(recon['lead_speed'] + delta, audit.v_min, audit.v_max)
                - audit.v_min)
            actual_vmin = np.where(recon['hit'], raw_chase, recon['vmin_no'])
            m = n // INTERVAL * INTERVAL
            b = m // INTERVAL
            hit_b = recon['hit'][:m].reshape(b, INTERVAL)
            obs_vec = np.array(
                [obs_hit[t] for t in range(0, m, INTERVAL)], dtype=bool)
            obs_b = np.repeat(obs_vec[:, None], INTERVAL, axis=1)
            first_b = hit_b[:, :1]
            raw_b = raw_chase[:m].reshape(b, INTERVAL)
            no_b = recon['vmin_no'][:m].reshape(b, INTERVAL)
            act_b = actual_vmin[:m].reshape(b, INTERVAL)
            held_first_b = np.repeat(raw_b[:, :1], INTERVAL, axis=1)
            first_actual_b = np.repeat(act_b[:, :1], INTERVAL, axis=1)
            c2_b = np.where(obs_b, raw_b, no_b)
            first_held_diff = (held_first_b - act_b).ravel()
            first_actual_diff = (first_actual_b - act_b).ravel()
            c2_diff = (c2_b - act_b).ravel()
            raw_change = raw_b.max(axis=1) - raw_b.min(axis=1)
            a5 = {
                'windows': int(b),
                'mixed_hit_windows': int(np.sum(
                    hit_b.any(axis=1) & ~hit_b.all(axis=1))),
                'obs_activation_missed_steps': int(np.sum((~obs_b) & hit_b)),
                'obs_activation_false_positive_steps': int(
                    np.sum(obs_b & (~hit_b))),
                'obs_activation_mismatch_steps': int(np.sum(obs_b != hit_b)),
                'first_ctrl_activation_mismatch_steps': int(
                    np.sum(first_b != hit_b)),
                'best_constant_error_steps': int(
                    np.minimum(hit_b.sum(axis=1), INTERVAL - hit_b.sum(axis=1)).sum()),
                'windows_raw_chase_vmin_changes_gt_1e_6': int(
                    np.sum(raw_change > 1e-6)),
                'windows_raw_chase_vmin_changes_gt_0_01mps': int(
                    np.sum(raw_change > 0.01)),
                'raw_chase_vmin_range_mean_abs': float(
                    np.mean(np.abs(raw_change))),
                'raw_chase_vmin_range_max': float(np.max(raw_change)),
                'held_first_target_vs_actual_vmin': qstats(first_held_diff),
                'held_first_actual_vmin_vs_actual': qstats(first_actual_diff),
                'c2_obs_activation_target_vs_actual_vmin': qstats(c2_diff),
                'raw_chase_clipped_steps_on_hit': int(np.sum(
                    recon['hit'] & (
                        (recon['lead_speed'] + delta > audit.v_max)
                        | (recon['lead_speed'] + delta < audit.v_min)))),
                'actual_vmin_equals_recon_vmin_chase_maxdiff': float(
                    np.max(np.abs(actual_vmin - recon['vmin_chase']))),
                'note': ('A5 candidate checks on non-skip arms: '
                         'c1 held first raw target uses first control-time state (oracle, not policy-visible); '
                         'c2 uses boundary-decision obs_hit held for activation and 0.1 s current-lead target tracking; '
                         'obs_activation_* counts policy-boundary deadband latch mismatch'),
            }
        per_col[col] = {
            'ti': ti, 'validation': validation,
            'a2_transitions': trans, 'a3_boundary': bmetrics,
            'a4_stats': stats, 'a5_candidates': a5,
        }
    # A1 metadata & consistency checks
    meta = receipt['metadata']
    args = meta['eval_args']
    inputs = read_json(PAIRS / 'run_inputs.json')
    status = read_json(PAIRS / 'status.json')
    checks = {}
    if not arm['is_rule']:
        run = status['runs'][arm['name']]
        expected_exp = (inputs['skip_experiment_sha256'] if arm['skip']
                        else inputs['orig_experiment_sha256'])
        checks = {
            'run_state': run.get('state'), 'returncode': run.get('returncode'),
            'checkpoint_hash_matches_inputs': (
                meta['checkpoint_sha256'] == inputs['checkpoints'][arm['point']]['sha256']),
            'experiment_hash_matches_inputs': meta['experiment_sha256'] == expected_exp,
            'source_hashes_match_inputs': meta['source_sha256'] == inputs['source_sha256'],
            'collector_hash_matches_inputs': meta['collector_sha256'] == inputs['collector_sha256'],
            'handoff_schema_true': bool(
                meta['observation_schema'].get('follower_traction_handoff')),
            'skip_schema_matches': bool(
                meta['observation_schema'].get('follower_chase_lift_ablation', False))
            == bool(arm['skip']),
        }
    validity = None
    if arm['point'] is not None and not arm['skip']:
        vf = PAIRS / f"validity_{arm['name']}.json"
        if vf.is_file():
            validity = read_json(vf)
            arch_dir = {'H1_BC': 'bc', 'ep5': 'fixed_ep05', 'ep10': 'fixed_ep10',
                        'ep15': 'fixed_ep15', 'ep20': 'fixed_ep20'}[arm['point']]
            arch_result = read_json(
                CHECKPOINT_ROOT / 'H1' / 'eval' / arch_dir / 'result.json')
            checks['archived_result_equal'] = (
                receipt['result'] == arch_result['result'])
            checks['archived_endpoint_equal'] = (
                receipt['endpoint_m'] == arch_result['endpoint_m'])
            checks['validity_file'] = str(vf.relative_to(ROOT)).replace('\\', '/')
    actions = common['actions']
    change_idx = np.flatnonzero(np.any(actions[1:] != actions[:-1], axis=(1, 2))) + 1
    action_checks = {
        'actions_shape': list(actions.shape),
        'action_change_indices_all_multiple_of_10': bool(
            np.all(change_idx % INTERVAL == 0)),
        'action_change_count': int(len(change_idx)),
        'actions_match_rl_actions_maxdiff': float(
            np.max(np.abs(actions - audit_arrays['rl_actions']))),
        'executed_matches_env_final_ed_maxdiff': float(np.max(np.abs(
            common['executed'][:, :, 0] - audit_arrays['env_final_ed']))),
        'baseline_ed_maxdiff': float(np.max(np.abs(
            common['baseline_actions'][:, :, 0] - audit_arrays['baseline_ed']))),
        'baseline_ab_maxdiff': float(np.max(np.abs(
            common['baseline_actions'][:, :, 1] - audit_arrays['baseline_ab']))),
        'requested_identity_maxdiff': float(np.max(np.abs(
            audit_arrays['requested_ed'] - (
                audit_arrays['baseline_ed'] + 0.5 * np.clip(
                    audit_arrays['rl_actions'][:, :, 0], -1.0, 1.0))))),
        'rule_actions_all_zero': bool(np.all(actions == 0.0)),
        'gap_recomputed_m': gap_recomputed,
        'gap_result_m': float(result['gap_err_mean_abs_m']),
        'gap_recompute_matches_result': bool(abs(
            gap_recomputed - result['gap_err_mean_abs_m']) <= 1e-5),
        'steps': int(n),
        'full_decision_windows': int(n // INTERVAL),
        'partial_tail_steps': int(n % INTERVAL),
        'fleet_ab_veto_steps': int((common['veto'] > 0).sum()),
        'fleet_ab_veto_sum': int(common['veto'].sum()),
    }
    protocol_checks = {
        'smoke_false': bool(receipt['smoke'] is False),
        'completed_route': bool(
            receipt['endpoint_m'] >= receipt['route_end_m'] == 49600),
        'solver_production_newmark': bool(
            meta.get('solver_runtime', {}).get('solver') == 'production_newmark'),
        'eval_seed_0': bool(args.get('eval_seed') == 0),
        'decision_interval_10': bool(args.get('decision_interval') == 10),
        'max_steps_45000': bool(args.get('max_steps') == 45000),
        'init_speed_60': bool(args.get('init_speed_kmh') == 60.0),
        'random_init_speed_false': bool(args.get('random_init_speed') is False),
        'band_rate_ge_0.9': bool(result['band_rate'] >= 0.9),
        'rear_end_steps_0': bool(result['rear_end_steps'] == 0),
        'peak_le_1500': bool(result['peak_coupler_kN'] <= 1500.0),
        'gap_min_positive': bool(result['gap_min_m'] > 0.0),
    }
    action_checks['protocol_checks'] = protocol_checks
    action_checks['all_protocol_checks_pass'] = bool(all(protocol_checks.values()))
    return {
        'name': arm['name'], 'group': arm['group'], 'skip': arm['skip'],
        'is_rule': arm['is_rule'], 'point': arm['point'],
        'per_column': per_col, 'validity_checks': checks,
        'validity': validity, 'action_checks': action_checks,
        'metadata_summary': {
            'policy_mode': meta.get('policy_mode'),
            'experiment_sha256': meta.get('experiment_sha256'),
            'checkpoint_sha256': meta.get('checkpoint_sha256'),
            'collector_sha256': meta.get('collector_sha256'),
            'observation_schema': meta.get('observation_schema'),
            'eval_args': {k: args.get(k) for k in (
                'max_steps', 'eval_seed', 'init_speed_kmh',
                'decision_interval', 'random_init_speed',
                'formation_relative_speed_obs')},
            'solver': meta.get('solver_runtime', {}).get('solver'),
            'result': result,
            'endpoint_m': receipt['endpoint_m'],
            'route_end_m': receipt['route_end_m'],
            'smoke': receipt['smoke'],
        },
    }


def aggregate_a4(per_arm_results):
    """Aggregate additive stats for group/column rows."""
    numeric = Counter()
    safety_other = {}
    stats_rows = []
    groups = [('rule', ['rule']),
              ('H1_orig', [f'{p}__orig' for p in POINTS]),
              ('H1_chase_skip', [f'{p}__chase_skip' for p in POINTS])]
    by_name = {r['name']: r for r in per_arm_results}
    for col in ('middle', 'tail'):
        for group, names in groups:
            recs = [by_name[n]['per_column'][col]['a4_stats'] for n in names]
            agg = {}
            safety_other = {}
            for rec in recs:
                for k, v in rec.get('safety_other_events', {}).items():
                    safety_other[k] = safety_other.get(k, 0) + int(v)
                for k, v in rec.items():
                    if k.startswith('safety_rule_'):
                        agg[k] = agg.get(k, 0) + int(v)
                    elif isinstance(v, (int, np.integer)) and not isinstance(v, bool):
                        agg[k] = agg.get(k, 0) + int(v)
                    elif isinstance(v, float):
                        if k.endswith('_max_n') or k == 'coupler_peak_kN':
                            agg[k] = max(agg.get(k, float('-inf')), float(v))
                        elif k == 'neg_ed_cmd_min':
                            agg[k] = min(agg.get(k, float('inf')), float(v))
                        else:
                            agg[k] = agg.get(k, 0.0) + float(v)
            agg['safety_other_events'] = dict(safety_other)
            agg['group'] = group
            agg['column'] = col
            agg['ti'] = 1 if col == 'middle' else 2
            agg['arms_included'] = len(names)
            stats_rows.append(agg)
    return stats_rows


def write_csv(path, rows, fieldnames):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        w.writeheader()
        for row in rows:
            w.writerow(row)


def main(out_dir):
    started = now_str()
    audit = Audit()
    env = audit.env
    # ---------- A1 lock ----------
    readback = {
        'dt': float(env.dt),
        'decision_interval_raw_steps': INTERVAL,
        'decision_interval_s': INTERVAL * float(env.dt),
        'num_trains': int(env.num_trains),
        'num_agents': int(env.num_agents),
        'v_max_mps': audit.v_max,
        'v_max_kmh': audit.v_max * 3.6,
        'v_min_mps': audit.v_min,
        'v_min_kmh': audit.v_min * 3.6,
        'target_speed_mps': float(env.target_speed),
        'target_speed_kmh': float(env.target_speed) * 3.6,
        'fallback_d_safe_m': audit.fallback_d_safe,
        'lean_chase_deadband_m': audit.deadband,
        'lean_chase_delta_mps': float(env.lean_chase_delta_mps),
        'follower_chase_offset_mps': float(env.follower_chase_offset_mps),
        'LEAN_KP_GAP': float(env.LEAN_KP_GAP),
        'coordination_kd_rel_default': 0.003,
        'LEAN_TRACTION_COEF': float(env.LEAN_TRACTION_COEF),
        'LEAN_MAX_TRACTION': float(env.LEAN_MAX_TRACTION),
        'LEAN_MAX_ADJ': float(env.LEAN_MAX_ADJ),
        'follower_traction_handoff_coef': float(env.follower_traction_handoff_coef),
        'controller_flags': [{
            'ti': i, 'ed_release_coordination': bool(c.ed_release_coordination),
            'ed_grade_feedforward': bool(c.ed_grade_feedforward),
            'ed_prelimit': bool(c.ed_prelimit),
            'ed_baseline_projection': c.ed_baseline_projection,
            'cyclic_notch_50': bool(c.cyclic_notch_50),
            'AB_SUPPRESS_MARGIN_MPS': float(c.AB_SUPPRESS_MARGIN_MPS),
            'cyclic_brake_trigger_kmh': c.cyclic_brake_trigger_kmh,
            'cyclic_release_kmh': c.cyclic_release_kmh,
            'cyclic_release_stagger_s': float(c.cyclic_release_stagger_s),
            'ed_release_hold_s': float(c.ed_release_hold_s),
            'ed_release_hold_steps': int(round(c.ed_release_hold_s / c.dt)),
            'ed_release_boost_kn': float(c.ed_release_boost_kn),
            'cyclic_ab_upgrade_kmh': c.cyclic_ab_upgrade_kmh,
            'ed_release_timing_guard': bool(c.ed_release_timing_guard),
            'speed_convergence_share': bool(c.speed_convergence_share),
            'leader_brake_feedforward': bool(c.leader_brake_feedforward),
        } for i, c in enumerate(env.multi_loco_controllers)],
    }
    h0 = yaml.safe_load(H0_YAML.read_text(encoding='utf-8'))
    h1 = yaml.safe_load(H1_YAML.read_text(encoding='utf-8'))
    skip = yaml.safe_load(SKIP_YAML.read_text(encoding='utf-8'))
    config_lock = {
        'H0_experiment_yaml': {'path': str(H0_YAML.relative_to(ROOT)).replace('\\', '/'),
                               'sha256': sha256(H0_YAML)},
        'H1_experiment_yaml': {'path': str(H1_YAML.relative_to(ROOT)).replace('\\', '/'),
                               'sha256': sha256(H1_YAML)},
        'M_chase_skip_yaml': {'path': str(SKIP_YAML.relative_to(ROOT)).replace('\\', '/'),
                              'sha256': sha256(SKIP_YAML)},
        'diff_H0_vs_H1': recursive_diff(h0, h1),
        'diff_H1_vs_M': recursive_diff(h1, skip),
    }
    current_src = {
        str(p.relative_to(ROOT)).replace('\\', '/'): sha256(p)
        for p in sorted((ROOT / 'src').rglob('*.py'))
    }
    inputs = read_json(PAIRS / 'run_inputs.json')
    rule_receipt = read_json(RULE_DIR / 'result.json')
    h1_bc_receipt = read_json(CHECKPOINT_ROOT / 'H1' / 'eval' / 'bc' / 'result.json')
    rule_src = rule_receipt['metadata']['source_sha256']
    h1bc_src = h1_bc_receipt['metadata']['source_sha256']
    source_lock = {
        'current_collector_sha256': sha256(COLLECTOR),
        'run_inputs_collector_sha256': inputs['collector_sha256'],
        'current_src_sha256_count': len(current_src),
        'current_src_equals_run_inputs': current_src == inputs['source_sha256'],
        'current_src_diff_files_vs_run_inputs': [
            k for k in sorted(current_src)
            if current_src[k] != inputs['source_sha256'].get(k)],
        'rule_source_diff_files_vs_run_inputs': [
            k for k in sorted(rule_src) if rule_src[k] != inputs['source_sha256'].get(k)],
        'h1_bc_source_diff_files_vs_run_inputs': [
            k for k in sorted(h1bc_src) if h1bc_src[k] != inputs['source_sha256'].get(k)],
        'key_source_hashes': {
            k: current_src.get(k) for k in (
                'src/environments/train_fleet_env.py',
                'src/environments/train_env.py',
                'src/controllers/multi_loco_controller.py',
                'src/safety_layer.py',
                'src/trainer/specs/fleet_spec.py',
                'src/evaluation/evaluate_decompose.py',
                'src/train_dynamics/etcs_braking.py')
        },
        'input_file_hashes': {
            'run_inputs_json': sha256(PAIRS / 'run_inputs.json'),
            'status_json': sha256(PAIRS / 'status.json'),
            'rule_result_json': sha256(RULE_DIR / 'result.json'),
            'rule_intervals_json': sha256(RULE_DIR / 'intervals.json'),
            'rule_trajectory_npz': sha256(RULE_DIR / 'trajectory.npz'),
            'h1_bc_eval_result_json': sha256(
                CHECKPOINT_ROOT / 'H1' / 'eval' / 'bc' / 'result.json'),
            'h1_bc_eval_trajectory_npz': sha256(
                CHECKPOINT_ROOT / 'H1' / 'eval' / 'bc' / 'trajectory.npz'),
            'h1_bc_judge_json': sha256(
                CHECKPOINT_ROOT / 'H1' / 'bc_warmstart_judge.json'),
            'h1_console_log': sha256(CHECKPOINT_ROOT / 'H1' / 'console.log'),
        },
    }
    # label source from archived complete rule
    with np.load(next(RULE_DIR.glob('ed_audit_*.npz')), allow_pickle=False) as a:
        env_ed_rule = a['env_final_ed'].astype(float)
    rule_steps = int(len(env_ed_rule))
    labels = np.zeros((rule_steps, 3, 2), dtype=np.float32)
    for ti in (1, 2):
        mask = env_ed_rule[:, ti] < -1e-9
        labels[mask, ti, 0] = np.clip(env_ed_rule[mask, ti] / 0.5, -1.0, 0.0)
    label_var = float(labels.var())
    judge = read_json(CHECKPOINT_ROOT / 'H1' / 'bc_warmstart_judge.json')
    label_lock = {
        'source': 'src/trainer/specs/fleet_spec.py::_handoff_expert_labels',
        'source_lines': 'fleet_spec.py:41-60 (mapping), 153-163 (expert collection switch), 209-213 (collection), 234-237 (assert AB=0)',
        'mapping': 'for ti>0 and env_final_ed<0: ed_mod=clip(env_final_ed/0.5,-1,0); else 0; AB label=0',
        'expert_rule_dir': str(RULE_DIR.relative_to(ROOT)).replace('\\', '/'),
        'rule_steps': rule_steps,
        'n_samples_computed': int(rule_steps * 3),
        'judge_n_samples': int(judge['n_samples']),
        'judge_episodes': int(judge['episodes']),
        'judge_bc_epochs': int(judge['bc_epochs']),
        'judge_follower_traction_handoff': bool(judge.get('follower_traction_handoff')),
        'judge_handoff_coef': float(judge.get('follower_traction_handoff_coef')),
        'computed_float32_label_var': label_var,
        'judge_bc_label_var': float(judge['bc_label_var']),
        'label_var_exact_float32_match': bool(
            np.float32(label_var) == np.float32(judge['bc_label_var'])),
        'judge_bc_fit_mse': float(judge['bc_fit_mse']),
        'fit_mse_lt_label_var': bool(judge['bc_fit_mse'] < judge['bc_label_var']),
        'judge_pass': bool(judge.get('pass')),
        'active_negative_labels_train1': int((labels[:, 1, 0] < 0).sum()),
        'active_negative_labels_train2': int((labels[:, 2, 0] < 0).sum()),
        'active_negative_labels_total': int((labels[:, 1:, 0] < 0).sum()),
        'active_fraction_of_follower_steps': float(
            (labels[:, 1:, 0] < 0).sum() / (2 * rule_steps)),
        'label_min': float(labels.min()), 'label_max': float(labels.max()),
        'ab_labels_all_zero': bool(np.all(labels[:, :, 1] == 0.0)),
        'leader_labels_all_zero': bool(np.all(labels[:, 0, :] == 0.0)),
    }
    arm_results = []
    for arm in audit.arms:
        print('analyzing', arm['name'], flush=True)
        arm_results.append(analyze_arm(audit, arm))
    # A1 per-arm timeline/consistency summary
    arms_for_a1 = {}
    for r in arm_results:
        a = r['action_checks']
        arms_for_a1[r['name']] = {
            'group': r['group'], 'skip': r['skip'], 'is_rule': r['is_rule'],
            'point': r['point'], 'metadata_summary': r['metadata_summary'],
            'action_checks': a, 'validity_checks': r['validity_checks'],
            'validity': (None if r['validity'] is None else {
                k: r['validity'].get(k) for k in (
                    'reproduced_result_exact', 'reproduced_endpoint_exact',
                    'reproduced_trajectory_exact', 'reproduced_audit_exact',
                    'observation_schema_exact', 'mismatch_fields',
                    'checkpoint_sha256', 'experiment_sha256')}),
        }
    a1 = {
        'scope': 'A1: lock complete rule, H1 original arm and ablation arm; configs, timeline, label source',
        'created_at': started, 'finished_at': now_str(),
        'readback': readback, 'config_lock': config_lock,
        'source_lock': source_lock, 'label_source_lock': label_lock,
        'arms': arms_for_a1,
        'timeline': {
            'raw_dt_s': float(env.dt),
            'decision_interval_raw_steps': INTERVAL,
            'decision_interval_s': INTERVAL * float(env.dt),
            'policy_call': 'raw step t0 with t0 % 10 == 0 before env.step; action held for raw steps t0..t0+9; final partial interval allowed',
            'control_order': 'env.step loops trains ti=0,1,2 inside each raw step; for ti, trains <ti are post-step t, trains >=ti are pre-step t (post step t-1); controller call then safety layer then physics then next ti',
            'observer': 'trajectory row t is recorded after all three trains and physics at raw step t; policy obs for decision at t0 is built after step t0-1 (reset obs at t0=0); full rule expert BC collection length 27394 = H0 rule eval length; H1 BC eval length 27406',
            'rule_eval_actions_all_zero': arms_for_a1['rule']['action_checks']['rule_actions_all_zero'],
            'rule_policy_mode': arms_for_a1['rule']['metadata_summary']['policy_mode'],
            'action_change_indices_multiple_of_10_all_arms': all(
                v['action_checks']['action_change_indices_all_multiple_of_10']
                for v in arms_for_a1.values()),
            'all_arms_gap_recompute_match': all(
                v['action_checks']['gap_recompute_matches_result']
                for v in arms_for_a1.values()),
            'all_arms_requested_identity_zero': all(
                v['action_checks']['requested_identity_maxdiff'] == 0.0
                for v in arms_for_a1.values()),
            'all_arms_protocol_checks_pass': all(
                v['action_checks']['all_protocol_checks_pass']
                for v in arms_for_a1.values()),
        },
    }
    # ---------- A2 ----------
    groups = [('rule', ['rule']),
              ('H1_orig', [f'{p}__orig' for p in POINTS]),
              ('H1_chase_skip', [f'{p}__chase_skip' for p in POINTS])]
    by_name = {r['name']: r for r in arm_results}
    a2_rows = []
    a2_json = {
        'definitions': {
            'timing': 'control-time target for follower ti at raw step t: '
                      '_formation_ref_gap(ti) from own pre-step t-1 state and '
                      'lead post-step t state (column-order advance); t=0 uses reset state.',
            'valid': 'd_safe finite from EtcsBrakingCurve.braking_distance(self_head_v, self_head_x, EbdTarget(lead_tail_t, lead_speed_t)); lead_tail<=head gives valid d_safe=0',
            'fallback': 'd_safe None/nonfinite -> target=1.1*_fallback_d_safe() = 1.1*116.98103600925926 m',
            'jump': 'target[t]-target[t-1] for consecutive control-time steps, classified by validity pair (prev,cur)',
        },
        'by_arm': {}, 'by_group': {},
    }
    for r in arm_results:
        name = r['name']
        a2_json['by_arm'][name] = {}
        for col in ('middle', 'tail'):
            tr = r['per_column'][col]['a2_transitions']
            a2_json['by_arm'][name][col] = tr
            for tname in ('valid_to_valid', 'valid_to_fallback',
                          'fallback_to_valid', 'fallback_to_fallback'):
                st = tr[tname]
                row = {'arm': name, 'group': r['group'], 'column': col,
                       'ti': r['per_column'][col]['ti'], 'transition': tname}
                row.update(st)
                row['initial_valid'] = tr['initial_valid']
                row['valid_steps'] = tr['valid_steps']
                row['fallback_steps'] = tr['fallback_steps']
                row['fallback_episodes'] = tr['fallback_runs']['n_episodes']
                a2_rows.append(row)
    # group pooled transition stats
    for group, names in groups:
        a2_json['by_group'][group] = {}
        for col in ('middle', 'tail'):
            pooled = {k: [] for k in ('valid_to_valid', 'valid_to_fallback',
                                      'fallback_to_valid', 'fallback_to_fallback')}
            total_steps = 0
            total_valid = 0
            total_fallback = 0
            episodes = []
            for name in names:
                r = by_name[name]
                tr = r['per_column'][col]['a2_transitions']
                total_steps += int(r['per_column'][col]['a4_stats']['steps'])
                total_valid += tr['valid_steps']
                total_fallback += tr['fallback_steps']
                episodes.append(tr['fallback_runs']['n_episodes'])
                # Reconstruct jumps from stored transition? Need values; recompute not stored.
                # Group pooled values are filled below using per-arm raw target arrays unavailable;
                # we therefore aggregate count/quantile summary by weighting per-arm summaries.
                pooled_summary = {}
            # Aggregate per-arm stats approximately not allowed for quantiles; instead
            # concatenate via re-reconstruction is expensive. Store sum of jumps + weighted moments
            # from per-arm qstats? We re-run reconstruction not needed: patch by reading target arrays
            # is avoided; we add exact pooled arrays during main loop below.
            # Placeholder replaced by second pass over arms (fast only if arrays stored). We keep
            # per-arm values and aggregate count-based fields; quantiles omitted for group pooled.
            for tname in pooled:
                agg = Counter()
                for name in names:
                    st = by_name[name]['per_column'][col]['a2_transitions'][tname]
                    agg['count'] += st.get('count', 0)
                    agg['nonzero_count'] += st.get('nonzero_count', 0)
                    agg['gt_1m'] += st.get('gt_1m', 0)
                    agg['gt_5m'] += st.get('gt_5m', 0)
                    agg['gt_20m'] += st.get('gt_20m', 0)
                    agg['gt_50m'] += st.get('gt_50m', 0)
                    agg['positive_count'] += st.get('positive_count', 0)
                    agg['negative_count'] += st.get('negative_count', 0)
                    agg['sum'] += st.get('sum', 0.0)
                    if st.get('count', 0):
                        agg['mean_sum_product'] += st['mean'] * st['count']
                        agg['mean_abs_sum_product'] += st['mean_abs'] * st['count']
                        agg['max'] = max(agg.get('max', 0.0), st.get('max', 0.0))
                        agg['min'] = min(agg.get('min', 0.0), st.get('min', 0.0))
                        agg['abs_max'] = max(agg.get('abs_max', 0.0), st.get('abs_max', 0.0))
                if agg['count']:
                    agg['mean'] = agg['mean_sum_product'] / agg['count']
                    agg['mean_abs'] = agg['mean_abs_sum_product'] / agg['count']
                else:
                    agg['mean'] = None
                    agg['mean_abs'] = None
                for k in ('mean_sum_product', 'mean_abs_sum_product'):
                    agg.pop(k, None)
                pooled_summary[tname] = dict(agg)
            a2_json['by_group'][group][col] = {
                'steps': total_steps, 'valid_steps': total_valid,
                'fallback_steps': total_fallback,
                'fallback_episodes': int(sum(episodes)),
                'transitions': pooled_summary,
                'note': 'count/sum/mean aggregated over arms; quantiles per arm are in by_arm',
            }
    # ---------- A3 ----------
    field_table = [
        {'stage': 'policy_predecision', 'field': 'obs[0]', 'status': 'visible_policy',
         'formula': 'own head vel - target_speed (post-step t-1)',
         'unit': 'm/s', 'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1880'},
        {'stage': 'policy_predecision', 'field': 'obs[1]', 'status': 'visible_policy',
         'formula': 'own head vel - v_max (post-step t-1)', 'unit': 'm/s',
         'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1881'},
        {'stage': 'policy_predecision', 'field': 'obs[2]', 'status': 'visible_policy',
         'formula': 'own head vel - v_min (post-step t-1)', 'unit': 'm/s',
         'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1882'},
        {'stage': 'policy_predecision', 'field': 'obs[3]', 'status': 'visible_policy',
         'formula': 'preview baseline ED from deepcopy(ctrl).get_action_cyclic_braking(tr, v_max, v_min) at post-step t-1; v_max_adj=v_min_adj=0 so excludes coordination cap and chase lift',
         'unit': 'ED fraction', 'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1868-1884'},
        {'stage': 'policy_predecision', 'field': 'obs[4]', 'status': 'visible_policy',
         'formula': 'preview baseline AB<0 indicator (same no-coordination preview)',
         'unit': 'binary', 'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1868-1884'},
        {'stage': 'policy_predecision', 'field': 'obs[5]', 'status': 'visible_policy',
         'formula': 'own locomotive coupler force / coupler_force_limit_n (post t-1)',
         'unit': 'normalized', 'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1875-1885'},
        {'stage': 'policy_predecision', 'field': 'obs[6]', 'status': 'visible_policy',
         'formula': 'mean(AB state != RELEASE) across own column vehicles',
         'unit': 'fraction', 'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1876-1887'},
        {'stage': 'policy_predecision', 'field': 'obs[7]', 'status': 'visible_policy',
         'formula': 'mean(_air_brake_release_frac) own column', 'unit': 'fraction',
         'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1877-1888'},
        {'stage': 'policy_predecision', 'field': 'obs[8]', 'status': 'visible_policy',
         'formula': 'dyn._brake_segment / 10', 'unit': 'scaled categorical',
         'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1888'},
        {'stage': 'policy_predecision', 'field': 'obs[9]', 'status': 'visible_policy',
         'formula': 'own loco position * 0.0001', 'unit': 'scaled m',
         'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1889'},
        {'stage': 'policy_predecision', 'field': 'obs[10]', 'status': 'visible_policy',
         'formula': 'gap_err = lead_tail - own_head - _formation_ref_gap(ti) at post-step t-1 (both columns post t-1)',
         'unit': 'm', 'timestamp': 'post t-1', 'source_ref': 'train_fleet_env.py:1864-1867,1890'},
        {'stage': 'policy_predecision', 'field': 'obs[11]', 'status': 'visible_policy',
         'formula': 'min(refill_s / ab_min_refill_s, 1) from controller step counters',
         'unit': 'fraction', 'timestamp': 'post t-1 controller state',
         'source_ref': 'train_fleet_env.py:1891-1895'},
        {'stage': 'policy_predecision', 'field': 'lead tail position / lead speed / lead acceleration', 'status': 'missing_from_policy_obs',
         'formula': 'not in 12-D obs; formation_relative_speed_obs=false so no appended relative speed fields',
         'unit': 'm, m/s, m/s2', 'timestamp': 'would be post t-1 or t',
         'source_ref': 'train_fleet_env.py:1083-1105,1901-1905; metadata observation_schema'},
        {'stage': 'policy_predecision', 'field': 'target d_eff / d_safe / fallback flag', 'status': 'missing_from_policy_obs',
         'formula': '_formation_ref_gap(ti) not exposed; fallback state not exposed',
         'unit': 'm / binary', 'timestamp': 'post t-1 or control t',
         'source_ref': 'train_fleet_env.py:1566-1614'},
        {'stage': 'policy_predecision', 'field': 'coordination_adj gap_err/rel_speed/traction and v_bound_min/v_bound_max', 'status': 'missing_from_policy_obs',
         'formula': 'not in obs; obs[3]/[4] preview omits v_min_adj/v_max_adj',
         'unit': 'm, m/s, m/s, m/s', 'timestamp': 'control t (lead post t)',
         'source_ref': 'train_fleet_env.py:2090-2126; multi_loco_controller.py:1927-1956'},
        {'stage': 'policy_predecision', 'field': 'cyclic_braking state and release/upgrade/hold timers', 'status': 'missing_from_policy_obs',
         'formula': 'ctrl._cyclic_braking, _ed_hold_steps, _ed_ramp_steps_left, _ab_on, _ab_last_release_step are internal states; only proxies obs[4]/[6]/[7]/[11]',
         'unit': 'binary/counters', 'timestamp': 'previous raw step controller state',
         'source_ref': 'multi_loco_controller.py:825-984,1142-1379'},
        {'stage': 'policy_predecision', 'field': 'time index inside 1 s decision interval / policy action memory', 'status': 'missing_from_policy_obs',
         'formula': 'no t%10 or previous action in obs; obs[8] is brake segment not decision phase',
         'unit': 'step / action', 'timestamp': 'current interval',
         'source_ref': 'paired_reward_collector.py:191-196; evaluate_decompose.py:512-514'},
        {'stage': 'policy_predecision', 'field': 'action guard _traction_allowed / line speed ceiling', 'status': 'missing_from_policy_obs',
         'formula': 'traction guard near _line_vmax_for(ti) and operating ceiling not in obs',
         'unit': 'binary/m/s', 'timestamp': 'control t',
         'source_ref': 'train_fleet_env.py:1292,2291-2294'},
        {'stage': 'policy_predecision', 'field': 'other columns state/actions and fleet AB veto', 'status': 'missing_from_policy_obs',
         'formula': 'policy obs is per-agent; no lead/middle action or fleet ab_safety_vetoed field',
         'unit': 'mixed', 'timestamp': 'control t',
         'source_ref': 'train_fleet_env.py:1848-1906; paired_reward_collector.py:98-108'},
        {'stage': 'policy_predecision', 'field': 'actual post-safety ED/AB and per-column actions_modified', 'status': 'missing_from_policy_obs',
         'formula': 'not recorded by continuous collector; fleet info hardcodes actions_modified False and collector stores pre-safety executed_actions',
         'unit': 'fraction/bool', 'timestamp': 'post-step t',
         'source_ref': 'train_fleet_env.py:2350-2370,2441-2446; train_env.py:817-825; paired_reward_collector.py:101-106'},
        {'stage': 'control_order', 'field': 'self pre-step state (pos/vel all vehicles)', 'status': 'available_to_controller_only',
         'formula': 'trains[ti] still at post t-1 when controller called; reset state at t=0',
         'unit': 'm / m/s', 'timestamp': 'pre t (t-1)', 'source_ref': 'train_fleet_env.py:2069-2101'},
        {'stage': 'control_order', 'field': 'lead post-step state (tail pos / head speed)', 'status': 'available_to_controller_only',
         'formula': 'trains[ti-1] already stepped at raw step t; used for gap_err, rel_speed, follower cap, chase lift, etcs_targets',
         'unit': 'm / m/s', 'timestamp': 'post t', 'source_ref': 'train_fleet_env.py:2069-2134'},
        {'stage': 'control_order', 'field': 'control-time d_eff / fallback', 'status': 'available_to_controller_only',
         'formula': '_formation_ref_gap(ti) from self pre-t and lead post-t; mixed-time target',
         'unit': 'm / binary', 'timestamp': 'mixed pre t / post t', 'source_ref': 'train_fleet_env.py:1603-1614,2091-2092'},
        {'stage': 'control_order', 'field': 'coordination_adj outputs and chase lift', 'status': 'available_to_controller_only',
         'formula': 'gap_err/rel_speed -> v_bound_max/min, traction; chase_v=clip(lead_speed+0.8,40,75 km/h) if gap_err>25; v_bound_min=max(v_min_adj,chase_v-v_min)',
         'unit': 'm/s, m/s, fraction', 'timestamp': 'control t', 'source_ref': 'train_fleet_env.py:2094-2126; multi_loco_controller.py:1927-1956'},
        {'stage': 'control_order', 'field': 'controller cyclic state machine and feedforward', 'status': 'available_to_controller_only',
         'formula': 'eff_v_min=min(v_min+v_min_adj, release_ceiling); release threshold=max(eff_v_min,50 km/h) clipped; cyclic state; ED hold 170 steps; grade feedforward if vel>=eff_v_min; blend=(vel-eff_v_min)/0.5',
         'unit': 'm/s, steps, fraction', 'timestamp': 'control t / prior raw step state',
         'source_ref': 'multi_loco_controller.py:825-984'},
        {'stage': 'control_order', 'field': 'policy action rl held from decision boundary', 'status': 'available_to_controller_only',
         'formula': 'rl_eff[k,0]=ed_mod, rl_eff[k,1]=ab_mod; constant for t0..t0+9',
         'unit': '[-1,1]', 'timestamp': 'boundary t0 <= t', 'source_ref': 'evaluate_decompose.py:512-514; train_fleet_env.py:2075,2255-2286'},
        {'stage': 'control_order', 'field': 'residual clip and handoff injection', 'status': 'available_to_controller_only',
         'formula': 'requested=baseline+0.5*clip(rl_ed,-1,1), controller_final=clip(requested,0,1)*scale+floor; if ti>0 allowed, not cyclic, env_final<=1e-9 and rl_ed<0: env_final=0.5*clip(rl_ed,-1,1)',
         'unit': 'ED fraction', 'timestamp': 'control t', 'source_ref': 'multi_loco_controller.py:1142-1220; train_fleet_env.py:2291-2319'},
        {'stage': 'control_order', 'field': 'safety layer state/events and physics step', 'status': 'available_to_controller_only',
         'formula': 'train_env._step_decomposed applies SafetyLayer.protect to projected throttle then steps physics; events logged per train; safety keeps final authority',
         'unit': 'rule names / forces', 'timestamp': 'pre-physics step t; events after step t',
         'source_ref': 'train_env.py:640-826; safety_layer.py:216-375'},
        {'stage': 'post_step', 'field': 'positions, velocities, coupler forces, force breakdown', 'status': 'recorded_post_step',
         'formula': 'trajectory train{i}_position_m/velocity_mps/coupler_interface_n/tractive_n/ed_n/air_n/grade_n/resistance_n/curve_resistance_n/brake_pressure/air_active',
         'unit': 'm, m/s, N, fraction, bool', 'timestamp': 'post t',
         'source_ref': 'paired_reward_collector.py:76-107'},
        {'stage': 'post_step', 'field': 'gap_air / safe_gap_m', 'status': 'recorded_post_step',
         'formula': 'gap_air = preceding tail - own head post-step t; safe_gap_m = _atp_safe_gap(ti) at post-step t (NaN when fallback/uncomputable)',
         'unit': 'm', 'timestamp': 'post t', 'source_ref': 'paired_reward_collector.py:70-75; train_fleet_env.py:1566-1590'},
        {'stage': 'post_step', 'field': 'actions / executed_actions / baseline_actions', 'status': 'recorded_post_step',
         'formula': 'actions = policy action repeated from boundary; executed_actions = env_final_ed pre-safety; baseline_actions = baseline_ed/ab before residual',
         'unit': 'action/ED fraction/AB notch', 'timestamp': 'post t command',
         'source_ref': 'paired_reward_collector.py:100-106; train_fleet_env.py:2350'},
        {'stage': 'post_step', 'field': 'cyclic_braking / refill_s / safety_events', 'status': 'recorded_post_step',
         'formula': 'controller states and per-train safety last_events after step t; ab_safety_vetoed_count fleet aggregate',
         'unit': 'bool / s / JSON list', 'timestamp': 'post t',
         'source_ref': 'paired_reward_collector.py:92-108'},
        {'stage': 'post_step', 'field': 'actual_loco_ed post-safety / per-column actions_modified', 'status': 'missing_from_archive',
         'formula': 'train_env info actual_loco_ed exists but continuous collector does not store it; fleet info actions_modified hardcodes False; no per-train action-modified field in trajectory',
         'unit': 'fraction/bool', 'timestamp': 'post t',
         'source_ref': 'train_env.py:817-825; train_fleet_env.py:2358,2442; paired_reward_collector.py:98-108'},
        {'stage': 'post_step', 'field': 'observation vector / branch labels', 'status': 'missing_from_archive',
         'formula': 'obs passed to policy and controller intermediate branches (hold/feedforward/exit flip) not stored; audit has requested/controller/env ED',
         'unit': 'mixed', 'timestamp': 'policy boundary / control t',
         'source_ref': 'evaluate_decompose.py:459-481,619-680; paired_reward_collector.py'},
    ]
    a3_json = {
        'definitions': {
            'policy_predecision_time': 'decision boundary t0 uses obs built after step t0-1 (or reset at t0=0); action held for t0..t0+9',
            'control_time': 'for follower ti at raw step t: lead post t, self pre t (t-1), mixed-time target',
            'post_step': 'after all trains and physics at t; recorder row t',
        },
        'field_table': field_table,
        'boundary_reachability': {},
    }
    a3_rows = []
    for r in arm_results:
        name = r['name']
        a3_json['boundary_reachability'][name] = {}
        for col in ('middle', 'tail'):
            bm = r['per_column'][col]['a3_boundary']
            a3_json['boundary_reachability'][name][col] = bm
            row = {'arm': name, 'group': r['group'], 'column': col,
                   'ti': r['per_column'][col]['ti']}
            for k, v in bm.items():
                if isinstance(v, dict):
                    row[k + '_mean'] = v.get('mean')
                    row[k + '_mean_abs'] = v.get('mean_abs')
                    row[k + '_abs_max'] = v.get('abs_max')
                elif isinstance(v, (int, float, bool, np.integer)):
                    row[k] = int(v) if isinstance(v, (np.integer,)) else v
            a3_rows.append(row)
    # group pooled A3 boundary sums (counts) per column
    a3_group = {}
    count_keys = [k for k in (
        'full_windows', 'partial_windows', 'obs_hit_windows', 'first_ctrl_hit_windows',
        'any_ctrl_hit_windows', 'all_ctrl_hit_windows', 'mixed_ctrl_windows',
        'both_hit', 'obs_only_false_positive', 'missed_any_opportunity', 'neither',
        'boundary_vs_first_mismatch_windows',
        'obs_hold_errors_steps', 'first_ctrl_hold_errors_steps',
        'windows_with_validity_change', 'same_state_exit_flip_events',
        'exit_flip_obs_hit_at_window_start', 'exit_flip_first_ctrl_hit_at_window_start',
        'obs_hit_count_at_starts', 'control_hit_count_at_starts')]
    for group, names in groups:
        a3_group[group] = {}
        for col in ('middle', 'tail'):
            recs = [by_name[n]['per_column'][col]['a3_boundary'] for n in names]
            agg = {k: int(sum(int(rec.get(k, 0)) for rec in recs)) for k in count_keys
                   if any(k in rec for rec in recs)}
            a3_group[group][col] = agg
    a3_json['group_totals'] = a3_group
    # ---------- A4 ----------
    a4_json = {
        'definitions': {
            'cyclic_switch': 'archived cyclic state changes at raw 0.1 s steps; counts per column',
            'exit': 'cyclic 1->0 release; same_state_exit_flip = was braking, actual released, no-chase rule on same state stays braking',
            'feedforward': 'condition hit: non-cyclic, not ED hold, vel>=eff_v_min; blend=(vel-eff_v_min)/0.5 clipped [0,1]; archived baseline_ed zero check validates condition',
            'traction': 'actual physical train{i}_tractive_n max>1 N; neg_ed_cmd = env_final_ed < -1e-9',
            'protection': 'per-column safety_events parsed from trajectory (rule names); fleet AB veto from ab_safety_vetoed_count; overlap coverage with decision/action steps; exact per-column post-safety action modification is not stored',
        },
        'by_arm': {}, 'group_rows': [], 'group_fleet': {},
    }
    for r in arm_results:
        a4_json['by_arm'][r['name']] = {
            'per_column': {c: r['per_column'][c]['a4_stats'] for c in ('middle', 'tail')},
            'validation': {c: r['per_column'][c]['validation'] for c in ('middle', 'tail')},
            'fleet_ab_veto_steps': r['action_checks']['fleet_ab_veto_steps'],
            'fleet_ab_veto_sum': r['action_checks']['fleet_ab_veto_sum'],
        }
    a4_rows = []
    for r in arm_results:
        for col in ('middle', 'tail'):
            row = {'group': r['group'], 'arm': r['name'], 'column': col,
                   'ti': r['per_column'][col]['ti']}
            row.update(r['per_column'][col]['a4_stats'])
            a4_rows.append(row)
    group_a4 = aggregate_a4(arm_results)
    for row in group_a4:
        a4_rows.append(row)
        a4_json['group_rows'].append(row)
    for group, names in groups:
        merged = {}
        for col in ('middle', 'tail'):
            recs = [by_name[n]['per_column'][col]['validation'] for n in names]
            merged[col] = {
                'coord_max_abs_diff': max(x['coord_max_abs_diff'] for x in recs),
                'coord_mismatch_count_gt_1e9': sum(x['coord_mismatch_count_gt_1e9'] for x in recs),
                'cyclic_mismatch_count': sum(x['cyclic_mismatch_count'] for x in recs),
                'ff_no_hit_baseline_nonzero': sum(x['ff_no_hit_baseline_nonzero'] for x in recs),
                'ff_hit_count': sum(x['ff_hit_count'] for x in recs),
                'ff_hit_baseline_positive': sum(x['ff_hit_baseline_positive'] for x in recs),
                'hold_active_count': sum(x['hold_active_count'] for x in recs),
                'hold_baseline_positive': sum(x['hold_baseline_positive'] for x in recs),
            }
        a4_json['group_fleet'][group] = {
            'fleet_ab_veto_steps': int(sum(by_name[n]['action_checks']['fleet_ab_veto_steps'] for n in names)),
            'validation': merged,
        }
    # ---------- A5 candidate evidence ----------
    a5_json = {
        'definitions': {
            'scope': 'candidate evidence from reconstructed control-time streams on non-skip arms (rule + H1_orig)',
            'c1_held_target': 'oracle upper-bound: repeat first control-time chase target over full 1 s window and compare with actual per-0.1 s target; still uses lead post-step t0 and is not policy-visible',
            'c2_observation_activation': 'policy-boundary deadband latch (obs[10]>25 from post t0-1 state) held for activation; if active, target uses current lead_speed+delta each 0.1 s; if inactive, coordination lower bound only',
            'best_constant': 'window min(on,off) non-causal lower bound for binary constant-hold',
        },
        'by_arm': {}, 'group_totals': {},
    }
    a5_int_keys = [
        'windows', 'mixed_hit_windows', 'obs_activation_missed_steps',
        'obs_activation_false_positive_steps', 'obs_activation_mismatch_steps',
        'first_ctrl_activation_mismatch_steps', 'best_constant_error_steps',
        'windows_raw_chase_vmin_changes_gt_1e_6',
        'windows_raw_chase_vmin_changes_gt_0_01mps',
        'raw_chase_clipped_steps_on_hit',
    ]
    for r in arm_results:
        if r['skip']:
            continue
        a5_json['by_arm'][r['name']] = {}
        for col in ('middle', 'tail'):
            a5_json['by_arm'][r['name']][col] = r['per_column'][col]['a5_candidates']
    for group, names in (('rule', ['rule']),
                         ('H1_orig', [f'{p}__orig' for p in POINTS])):
        a5_json['group_totals'][group] = {}
        for col in ('middle', 'tail'):
            recs = [by_name[n]['per_column'][col]['a5_candidates'] for n in names]
            agg = {k: int(sum(int(x.get(k, 0)) for x in recs))
                   for k in a5_int_keys if any(x is not None for x in recs)}
            for metric in ('held_first_target_vs_actual_vmin',
                           'held_first_actual_vmin_vs_actual',
                           'c2_obs_activation_target_vs_actual_vmin'):
                st = [x[metric] for x in recs]
                agg[f'{metric}_sum_abs'] = float(sum(
                    y.get('mean_abs', 0.0) * y.get('count', 0) for y in st))
                agg[f'{metric}_n'] = int(sum(y.get('count', 0) for y in st))
                agg[f'{metric}_nonzero_steps'] = int(sum(
                    y.get('nonzero_count', 0) for y in st))
                agg[f'{metric}_max_abs'] = float(max(
                    [y.get('abs_max', 0.0) for y in st] or [0.0]))
            agg['c2_target_vs_actual_vmin_nonzero_steps'] = int(
                sum(x['c2_obs_activation_target_vs_actual_vmin'].get(
                    'nonzero_count', 0) for x in recs))
            a5_json['group_totals'][group][col] = agg
    # ---------- write outputs ----------
    out = Path(out_dir)
    if out.exists():
        raise FileExistsError(f'refusing to overwrite existing output directory: {out}')
    out.mkdir(parents=True)
    (out / 'A1_lock.json').write_text(
        json.dumps(a1, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    (out / 'A2_target_jumps.json').write_text(
        json.dumps(a2_json, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    a2_fields = ['arm', 'group', 'column', 'ti', 'transition', 'count', 'sum',
                 'mean', 'mean_abs', 'min', 'max', 'abs_p50', 'abs_p90', 'abs_p99',
                 'abs_max', 'zero_count', 'nonzero_count', 'gt_1m', 'gt_5m',
                 'gt_20m', 'gt_50m', 'positive_count', 'negative_count',
                 'initial_valid', 'valid_steps', 'fallback_steps', 'fallback_episodes']
    write_csv(out / 'A2_target_jumps.csv', a2_rows, a2_fields)
    (out / 'A3_input_alignment.json').write_text(
        json.dumps(a3_json, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    a3_fields = ['arm', 'group', 'column', 'ti', 'full_windows', 'partial_windows',
                 'obs_hit_windows', 'first_ctrl_hit_windows', 'any_ctrl_hit_windows',
                 'all_ctrl_hit_windows', 'mixed_ctrl_windows', 'both_hit',
                 'obs_only_false_positive', 'missed_any_opportunity', 'neither',
                 'boundary_vs_first_mismatch_windows', 'obs_hold_errors_steps',
                 'first_ctrl_hold_errors_steps',
                 'windows_with_validity_change', 'same_state_exit_flip_events',
                 'exit_flip_obs_hit_at_window_start',
                 'exit_flip_first_ctrl_hit_at_window_start',
                 'obs_hit_count_at_starts', 'control_hit_count_at_starts',
                 'boundary_gap_minus_ctrl_gap_mean',
                 'boundary_gap_minus_ctrl_gap_mean_abs',
                 'boundary_gap_minus_ctrl_gap_abs_max']
    write_csv(out / 'A3_boundary_reachability.csv', a3_rows, a3_fields)
    (out / 'A4_column_crosstab.json').write_text(
        json.dumps(a4_json, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    (out / 'A5_candidate_probe.json').write_text(
        json.dumps(a5_json, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    a4_fields = ['group', 'arm', 'column', 'ti', 'arms_included', 'steps',
                 'cyclic_true_steps', 'cyclic_apply_transitions',
                 'cyclic_release_transitions', 'cyclic_state_switch_steps',
                 'high_speed_release_gt50', 'exit_flip_events',
                 'high_speed_exit_flip_events', 'alt_same_state_mismatch_steps',
                 'deadband_hit_steps', 'target_fallback_steps',
                 'ff_branch_hit_steps', 'ff_blend_sum_on_hit',
                 'ff_branch_hit_alt_steps', 'ed_hold_active_steps',
                 'actual_traction_steps', 'actual_traction_max_n',
                 'neg_ed_cmd_steps', 'neg_ed_cmd_min', 'coord_positive_steps',
                 'policy_ed_change_count', 'policy_ab_change_count',
                 'policy_action_change_count', 'windows_full',
                 'windows_with_cyclic_switch', 'windows_with_ge2_cyclic_switches',
                 'windows_cyclic_mixed', 'release_air_active_after_count',
                 'release_traction_gt1N_after_count',
                 'neg_ed_cmd_with_actual_traction_steps',
                 'safety_event_steps_any', 'safety_event_total_events',
                 'safety_any_and_ff_hit_steps', 'safety_any_and_traction_steps',
                 'safety_any_and_cyclic_steps',
                 'safety_any_and_release_transition_steps',
                 'safety_any_and_neg_ed_cmd_steps',
                 'safety_any_and_deadband_hit_steps',
                 'coupler_over_limit_steps', 'coupler_peak_kN'] + [
                     f'safety_rule_{r}_{s}' for r in SAFETY_RULES
                     for s in ('events', 'steps')]
    write_csv(out / 'A4_column_crosstab.csv', a4_rows, a4_fields)
    # input hashes of our own outputs + command record
    outputs = {
        'script': str(Path(__file__).resolve().relative_to(ROOT)).replace('\\', '/'),
        'script_sha256': sha256(Path(__file__)),
        'out_dir': str(out),
        'files': {p.name: {'sha256': sha256(p), 'bytes': p.stat().st_size}
                  for p in sorted(out.iterdir()) if p.is_file()},
    }
    (out / 'outputs_manifest.json').write_text(
        json.dumps(outputs, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'out_dir': str(out), 'files': list(outputs['files'])}, indent=2))


if __name__ == '__main__':
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (
        REVIEW / 'chase_design_A_20261219')
    main(target)
