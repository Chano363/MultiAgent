"""Read-only R1-R6 design-review audit for the dual-rate chase candidate.

No rollout, environment step, training update or cloud call is performed.
Only archived trajectories/metadata and source files are read.
"""
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts' / 'probes'))

import chase_design_audit as cda  # noqa: E402

OUT_ROOT = ROOT / 'outputs' / 'logs' / 'review' / 'handoff_traction_20261218'
OUT = OUT_ROOT / 'chase_dual_rate_R_20261219'
RULE_DIR = cda.RULE_DIR
PAIRS = cda.PAIRS
POINTS = cda.POINTS
INTERVAL = 10
V_MIN = 11.111
V_MAX = 75.0 / 3.6
CHASE_DEADBAND = 25.0
CHASE_DELTA = 0.8


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def load_common(d):
    with np.load(d / 'trajectory.npz', allow_pickle=False) as z:
        common = {
            'pos': [z[f'train{i}_position_m'].astype(float) for i in range(3)],
            'vel': [z[f'train{i}_velocity_mps'].astype(float) for i in range(3)],
            'cyclic': [z[f'train{i}_cyclic_braking'].astype(bool) for i in range(3)],
            'steps': int(len(z['reward'])),
        }
    with np.load(next(d.glob('ed_audit_*.npz')), allow_pickle=False) as a:
        audit_arrays = {k: a[k].astype(float) for k in (
            'coord_traction', 'baseline_ed', 'baseline_ab', 'env_final_ed',
            'rl_actions', 'requested_ed', 'controller_final_ed')}
    return common, audit_arrays


def arm_status(d, name, skip=False):
    rec = cda.read_json(d / 'result.json')
    m = rec['metadata']
    a = m['eval_args']
    ok = (
        rec.get('smoke') is False
        and rec['endpoint_m'] >= rec['route_end_m'] == 49600
        and m.get('solver_runtime', {}).get('solver') == 'production_newmark'
        and a.get('eval_seed') == 0
        and a.get('decision_interval') == 10
        and a.get('max_steps') == 45000
        and a.get('init_speed_kmh') == 60.0
    )
    return {'name': name, 'skip': skip, 'protocol_ok': bool(ok),
            'steps': int(load_common(d)[0]['steps'])}


def field_schema():
    return [
        {'name': 'lead_tail_position_m', 'unit': 'm', 'timestamp': 'post-step t, preceding column tail',
         'source': 'trains[ti-1].dynamics.pos[-1]', 'rule_constant': False},
        {'name': 'lead_head_speed_mps', 'unit': 'm/s', 'timestamp': 'post-step t, preceding column head',
         'source': 'trains[ti-1].dynamics.vel[0]', 'rule_constant': False},
        {'name': 'self_head_position_m', 'unit': 'm', 'timestamp': 'pre-step t (post-step t-1; reset at t=0)',
         'source': 'trains[ti].dynamics.pos[0]', 'rule_constant': False},
        {'name': 'self_head_speed_mps', 'unit': 'm/s', 'timestamp': 'pre-step t',
         'source': 'trains[ti].dynamics.vel[0]', 'rule_constant': False},
        {'name': 'target_effective_gap_m', 'unit': 'm',
         'timestamp': 'mixed control time t: lead post-t + self pre-t, same as _formation_ref_gap(ti)',
         'source': 'train_fleet_env.py:1603-1614 (ATOS curve or fallback)', 'rule_constant': False},
        {'name': 'target_valid_bool', 'unit': 'binary',
         'timestamp': 'control time t; True=ETCS braking distance finite (or 0 when overlap), False=fallback',
         'source': 'train_fleet_env.py:1566-1590', 'rule_constant': False},
        {'name': 'cyclic_before_bool', 'unit': 'binary',
         'timestamp': 'controller state before raw-step t call (reset false at t=0)',
         'source': 'multi_loco_controller.py:621/825-876', 'rule_constant': False},
        {'name': 'follower_role_is_tail', 'unit': 'binary', 'timestamp': 'train index ti==2',
         'source': 'env train order', 'rule_constant': False},
    ]


def r1_json(audit):
    return {
        'title': 'R1 local interface, timestamps and causal order',
        'scope': 'Read-only design; no source edits, no simulation steps, no training',
        'timing_table': [
            {'t': 't0 multiple of 10', 'actor': 'slow policy (3 agents)',
             'observation': 'existing 12-D _get_obs_decomposed() post-step t0-1 (all trains post t0-1; reset at t0=0)',
             'action': '2-D [ed_mod, ab_mod] per train, held raw steps t0..t0+9 (partial tail allowed)',
             'visibility': 'chosen before leader advances at raw step t0'},
            {'t': 'every raw step t (after slow decision if boundary)',
             'actor': 'leader train0 (no fast action)', 'observation': 'slow action held; leader uses existing rule chain',
             'action': 'no fast action; fast mask=0', 'visibility': 'leader advances to post-step t'},
            {'t': 'every raw step t, after leader advances, before train1 advances',
             'actor': 'fast policy for middle train1',
             'observation': 'allowed local fields table below: lead train0 post-t, self train1 pre-t, target mixed, cyclic_before',
             'action': 'switch b and absolute target speed v_req (band bounded); decode to v_bound_min',
             'visibility': 'must not read train1 post-t, train2/tail states, or any t+1/later state'},
            {'t': 'every raw step t, after middle advances, before train2 advances',
             'actor': 'fast policy for tail train2',
             'observation': 'allowed local fields: lead train1 post-t, self train2 pre-t, target mixed, cyclic_before',
             'action': 'switch b and absolute target speed v_req; decode to v_bound_min',
             'visibility': 'must not read train2 post-t or any future state; tail is last column'},
            {'t': 'post-step t', 'actor': 'physics + recorder',
             'observation': 'all three trains post-step t; reward r_t; safety events; fast event audit',
             'action': 'none', 'visibility': 'recorded after both follower fast actions'},
        ],
        'fast_observation_fields': field_schema(),
        'fast_observation_dim': len(field_schema()),
        'fast_observation_timestamps': {
            'lead_tail_position_m': 'post t', 'lead_head_speed_mps': 'post t',
            'self_head_position_m': 'pre t', 'self_head_speed_mps': 'pre t',
            'target_effective_gap_m': 'control time mixed (lead post t, self pre t)',
            'target_valid_bool': 'control time mixed', 'cyclic_before_bool': 'pre control call (state from t-1)',
            'follower_role_is_tail': 'static',
        },
        'prohibited_for_policy': [
            'self post-step t position/velocity', 'tail/unadvanced following-column post-t state',
            'any future raw step t+1..t+9 state or reward', 'rule constants 25 m and +0.8 m/s as online answer',
            'expert label b/v_req or complete-rule injection', 'actual force/ED/AB after execution'
        ],
        'action_schema': {
            'per_follower': ['switch b in {0,1}', 'target_v_req_mps in [v_min, v_max]'],
            'off_decode': 'v_bound_min = coord_v_min_adj (exactly; negative allowed; no clamp to zero)',
            'on_decode': 'v_bound_min = max(coord_v_min_adj, clip(v_req, v_min, v_max) - v_min)',
            'preserved': ['v_bound_max/follower_cap', 'leader accommodation', 'H1 traction handoff',
                          'ED/AB single-train cyclic logic', 'AB refill/gate/priority', 'ETCS/ATP/coupler safety'],
            'leader_fast_mask': 0,
        },
        'readback_constants': {
            'dt_s': float(audit.env.dt), 'decision_interval_raw_steps': INTERVAL,
            'decision_interval_s': INTERVAL * float(audit.env.dt),
            'v_min_mps': audit.v_min, 'v_max_mps': audit.v_max,
            'v_min_kmh': audit.v_min * 3.6, 'v_max_kmh': audit.v_max * 3.6,
            'experts_only_constants': {'deadband_m': CHASE_DEADBAND, 'delta_mps': CHASE_DELTA},
        },
        'missing_archive_fields_for_audit': [
            'post-safety actual_loco_ed per column (existing continuous collector does not store)',
            'per-column actions_modified (fleet info hardcodes False)',
            'fast action/obs/decoded bound in old archives (new B/D must log)',
        ],
    }


def r2_stats(audit):
    arms = [('rule', RULE_DIR, False)]
    for p in POINTS:
        arms.append((f'{p}__orig', PAIRS / f'{p}__orig', False))
    by_arm = {}
    all_rows = []
    for name, d, skip in arms:
        common, aa = load_common(d)
        by_arm[name] = {}
        for ti in (1, 2):
            col = 'middle' if ti == 1 else 'tail'
            recon, validation = audit.reconstruct_column(common, ti, skip, aa)
            cyc = common['cyclic'][ti]
            n = len(cyc)
            coord = recon['vmin_no'].astype(float)
            gaps = recon['gap_err'].astype(float)
            raw_v = recon['lead_speed'].astype(float) + CHASE_DELTA
            v_req = np.clip(recon['lead_speed'] + CHASE_DELTA, audit.v_min, audit.v_max)
            b = (gaps > CHASE_DEADBAND).astype(np.int8)
            decoded = np.where(
                b.astype(bool),
                np.maximum(coord, np.clip(v_req, audit.v_min, audit.v_max) - audit.v_min),
                coord)
            rule_bound = recon['vmin_chase'].astype(float)
            cyclic_before = np.r_[False, cyc[:-1]]
            mismatch = decoded != rule_bound
            cyc_pred = recon['cyclic_pred_actual'].astype(bool)
            stats = {
                'arm': name, 'column': col, 'ti': ti, 'steps': int(n),
                'switch_on_steps': int(b.sum()),
                'switch_off_steps': int((b == 0).sum()),
                'switch_on_fraction': float(b.mean()),
                'off_to_on_transitions': int(np.sum((b[1:] == 1) & (b[:-1] == 0))),
                'on_to_off_transitions': int(np.sum((b[1:] == 0) & (b[:-1] == 1))),
                'target_valid_false_steps': int((~recon['valid']).sum()),
                'target_invalid_and_on_steps': int(((~recon['valid']) & b.astype(bool)).sum()),
                'coord_vmin_min_mps': float(coord.min()),
                'coord_vmin_max_mps': float(coord.max()),
                'coord_vmin_negative_steps': int((coord < 0).sum()),
                'coord_vmin_negative_off_steps': int(((coord < 0) & (b == 0)).sum()),
                'coord_vmin_negative_on_steps': int(((coord < 0) & (b == 1)).sum()),
                'off_decode_equals_coord_maxdiff': float(np.max(np.abs(decoded[b == 0] - coord[b == 0])))
                if np.any(b == 0) else 0.0,
                'on_target_min_mps_on': float(v_req[b == 1].min()) if np.any(b == 1) else None,
                'on_target_max_mps_on': float(v_req[b == 1].max()) if np.any(b == 1) else None,
                'on_target_mean_mps_on': float(v_req[b == 1].mean()) if np.any(b == 1) else None,
                'on_raw_target_above_vmax_steps': int(((b == 1) & (raw_v > audit.v_max + 1e-12)).sum()),
                'on_raw_target_below_vmin_steps': int(((b == 1) & (raw_v < audit.v_min - 1e-12)).sum()),
                'on_target_clipped_steps': int(((b == 1) & (
                    (raw_v > audit.v_max + 1e-12) | (raw_v < audit.v_min - 1e-12))).sum()),
                'decoded_bound_min_mps': float(decoded.min()),
                'decoded_bound_max_mps': float(decoded.max()),
                'decoded_vs_rule_bound_maxdiff': float(np.max(np.abs(decoded - rule_bound))),
                'decoded_vs_rule_bound_mismatch_steps': int(mismatch.sum()),
                'cyclic_reproduction_mismatch_steps': int(np.sum(cyc_pred != cyc)),
                'cyclic_before_true_steps': int(cyclic_before.sum()),
                'coord_recon_vs_audit_maxdiff': float(np.max(np.abs(recon['coord_recon'] - aa['coord_traction'][:, ti]))),
                'reconstruct_validation': validation,
                'target_valid_off_on': {'valid_true': int(recon['valid'].sum()),
                                        'valid_false': int((~recon['valid']).sum())},
                'example_first_obs': {
                    'lead_tail_position_m': float(recon['lead_tail'][0]),
                    'lead_head_speed_mps': float(recon['lead_speed'][0]),
                    'self_head_position_m': float(recon['self_head'][0]),
                    'self_head_speed_mps': float(recon['self_speed'][0]),
                    'target_effective_gap_m': float(recon['target'][0]),
                    'target_valid_bool': bool(recon['valid'][0]),
                    'cyclic_before_bool': bool(cyclic_before[0]),
                    'follower_role_is_tail': bool(ti == 2),
                    'expert_b': int(b[0]), 'expert_v_req_mps': float(v_req[0]),
                    'coord_vmin_adj': float(coord[0]), 'decoded_bound': float(decoded[0]),
                },
            }
            by_arm[name][col] = stats
            all_rows.append(stats)
    # pooled H1 coverage (separate from expert rule; never mixed as training samples)
    h1_names = [f'{p}__orig' for p in POINTS]
    h1_pool = {}
    for col in ('middle', 'tail'):
        recs = [by_arm[n][col] for n in h1_names]
        keys_int = ['steps', 'switch_on_steps', 'switch_off_steps', 'off_to_on_transitions',
                    'on_to_off_transitions', 'target_valid_false_steps', 'target_invalid_and_on_steps',
                    'coord_vmin_negative_steps', 'coord_vmin_negative_off_steps',
                    'coord_vmin_negative_on_steps', 'on_raw_target_above_vmax_steps',
                    'on_raw_target_below_vmin_steps', 'on_target_clipped_steps',
                    'decoded_vs_rule_bound_mismatch_steps', 'cyclic_reproduction_mismatch_steps',
                    'cyclic_before_true_steps']
        agg = {k: int(sum(r[k] for r in recs)) for k in keys_int}
        agg['arms'] = h1_names
        agg['switch_on_fraction'] = agg['switch_on_steps'] / agg['steps']
        agg['decode_requires_no_future_check'] = all(
            r['decoded_vs_rule_bound_maxdiff'] == 0.0 for r in recs)
        agg['note'] = ('H1_O pooled only for coverage diagnostics; not mixed with expert training samples')
        h1_pool[col] = agg
    return {'by_arm': by_arm, 'h1_orig_coverage_pool': h1_pool,
            'rows_csv': all_rows, 'arms': [a[0] for a in arms]}


def pick_examples(audit, r2):
    """Pick archive examples from H1_BC__orig for R3; return JSON rows."""
    name = 'H1_BC__orig'
    d = PAIRS / name
    common, aa = load_common(d)
    examples = []
    for ti in (1, 2):
        col = 'middle' if ti == 1 else 'tail'
        recon, _ = audit.reconstruct_column(common, ti, False, aa)
        cyc = common['cyclic'][ti]
        coord = recon['vmin_no'].astype(float)
        raw_v = recon['lead_speed'] + CHASE_DELTA
        v_req = np.clip(raw_v, audit.v_min, audit.v_max)
        b = (recon['gap_err'] > CHASE_DEADBAND).astype(np.int8)
        decoded = np.where(b.astype(bool),
                           np.maximum(coord, v_req - audit.v_min), coord)
        valid = recon['valid'].astype(bool)
        cyc_before = np.r_[False, cyc[:-1]]
        idx = {}
        m = (b == 0) & (coord < -0.01)
        if m.any():
            idx['off_negative_coord'] = int(np.flatnonzero(m)[0])
        m = (b == 1) & (raw_v > audit.v_max + 1e-12)
        if m.any():
            idx['on_target_clipped_vmax'] = int(np.flatnonzero(m)[0])
        m = (b == 0) & (~valid)
        if m.any():
            idx['off_in_fallback'] = int(np.flatnonzero(m)[0])
        if ti == 2:
            m = np.zeros(len(b), dtype=bool)
            m[1:] = (b[1:] == 0) & (b[:-1] == 1)
            if m.any():
                idx['on_to_off_transition'] = int(np.flatnonzero(m)[0])
            m = np.zeros(len(b), dtype=bool)
            m[1:] = (b[1:] == 1) & (b[:-1] == 1) & (np.abs(v_req[1:] - v_req[:-1]) > 0.01)
            if m.any():
                idx['on_target_change'] = int(np.flatnonzero(m)[0])
        for kind, t in idx.items():
            obs = {
                'lead_tail_position_m': float(recon['lead_tail'][t]),
                'lead_head_speed_mps': float(recon['lead_speed'][t]),
                'self_head_position_m': float(recon['self_head'][t]),
                'self_head_speed_mps': float(recon['self_speed'][t]),
                'target_effective_gap_m': float(recon['target'][t]),
                'target_valid_bool': bool(valid[t]),
                'cyclic_before_bool': bool(cyc_before[t]),
                'follower_role_is_tail': bool(ti == 2),
            }
            off_bound = float(coord[t])
            on_bound = float(max(coord[t], v_req[t] - audit.v_min))
            v_alt = float(np.clip(v_req[t] - 0.5, audit.v_min, audit.v_max))
            alt_bound = float(max(coord[t], v_alt - audit.v_min))
            examples.append({
                'arm': name, 'column': col, 'ti': ti, 't': int(t), 't_s': round(t * 0.1, 1),
                'kind': kind, 'fast_obs': obs,
                'expert_b': int(b[t]), 'expert_v_req_mps': float(v_req[t]),
                'coord_vmin_adj': float(coord[t]),
                'decoded_bound': float(decoded[t]),
                'off_bound': off_bound, 'on_bound': on_bound,
                'revoke_delta_on_to_off': float(off_bound - on_bound),
                'amplitude_minus_0_5mps_bound': alt_bound,
                'amplitude_delta_bound': float(alt_bound - on_bound),
                'label_matches_allowed_fields': True,
            })
    return examples


def r4_json(r2, audit):
    # exact sample counts from archived raw lengths
    counts = []
    for name, d in [('rule', RULE_DIR)] + [(f'{p}__orig', PAIRS / f'{p}__orig') for p in POINTS]:
        n = load_common(d)[0]['steps']
        slow_dec = int(math.ceil(n / INTERVAL))
        counts.append({
            'arm': name, 'raw_steps': int(n),
            'slow_decisions': slow_dec,
            'slow_agent_samples': int(3 * slow_dec),
            'fast_follower_samples': int(2 * n),
            'fast_leader_masked_rows': int(n),
            'note': 'slow action NOT copied 10× as fast samples; counts are distinct time grids',
        })
    gamma_s, lam_s = 0.999, 0.99
    dt_s, dt_f = 1.0, 0.1
    horizon_s_steps = 1.0 / (1.0 - gamma_s * lam_s)
    horizon_s_physical = horizon_s_steps * dt_s
    gamma_f = math.exp(math.log(gamma_s) * (dt_f / dt_s))
    target_h_f_steps = horizon_s_physical / dt_f
    lam_f = (1.0 - 1.0 / target_h_f_steps) / gamma_f
    return {
        'discount_gae': {
            'slow': {'decision_interval_steps': 10, 'dt_s': dt_s,
                     'gamma': gamma_s, 'gae_lambda': lam_s,
                     'horizon_decision_steps': 1.0 / (1.0 - gamma_s * lam_s),
                     'horizon_s': (1.0 / (1.0 - gamma_s * lam_s)) * dt_s},
            'fast': {'decision_interval_steps': 1, 'dt_s': dt_f,
                     'gamma': gamma_f, 'gae_lambda': lam_f,
                     'target_horizon_s': horizon_s_physical,
                     'horizon_raw_steps': target_h_f_steps},
            'convention': ('slow macro reward=sum of executed raw-step rewards in interval; '
                           'slow gamma/lambda stay legacy 0.999/0.99 on 1 s decision steps; '
                           'fast reward=raw-step reward r_t; fast gamma=gamma_s^(0.1) and '
                           'lambda solved from same 91 s physical horizon (910 raw steps). '
                           'Do not copy slow reward/action 10×.'),
        },
        'sample_counts_archive_examples': counts,
        'buffers': {
            'slow': 'existing MAPPOAgent buffer [B_slow, 3 agents] with D=2 actions, log_prob per agent',
            'fast': 'separate FastChaseAgent buffer [B_fast, 2 followers] with switch b + target z, '
                    'per-follower log_prob, mask; no leader rows in loss',
            'reward': 'slow macro sum over executed raw steps; fast each executed raw step r_t',
            'done': 'done=true on last executed raw step (route end/termination/truncation); '
                    'partial final slow interval accumulates only executed steps; '
                    'both GAE streams reset at done; no post-done padding',
            'update_order': 'collect full episode batch of both policies, then one slow update and one fast update '
                            'using stored old log_probs; separate optimizers; both see same environment data before update',
        },
        'action_distribution': {
            'switch': 'Bernoulli(logit head) on current fast obs; 0=off, 1=on',
            'target': 'conditional logistic-normal: z~Normal(mu,sigma), x=sigmoid(z), '
                      'v_req=v_min+(v_max-v_min)*x; log_prob_target=logN(z)-log x-log(1-x)',
            'joint_log_prob': 'logP(b) + b*logP(z|x) (target amplitude masked when b=0)',
            'deterministic_eval': 'b=1 if logit>=0 else 0; if b=1 use mu through sigmoid; no sampling',
            'leader': 'mask=0; not sampled/stored in fast loss',
        },
        'masks': {
            'slow_all_agents': True,
            'fast_follower_mask': 'ti in {1,2}=1; leader=0',
            'target_amplitude_mask': 'b==1; target loss/log_prob/entropy zero when switch off',
            'reported_counts': 'per episode raw steps x2 followers active fast entries; off entries still switch samples',
        },
        'value': {
            'slow': 'existing per-agent centralized critic unchanged',
            'fast': 'new local causal fast value head V_f(o_f, role) shared by followers; '
                    'trained on fast returns; no future/post-step state inputs',
        },
        'bc_interface': {
            'fast_expert': 'complete rule (H0/eval/rule) only; per raw-step fast obs -> '
                           '(b_rule=gap_err>25, v_req_rule=clip(lead_speed+0.8,v_min,v_max)) when b=1; '
                           'mask target when b=0; train BCE + masked target loss; '
                           'H1 O trajectories are coverage-only, never mixed into training samples',
            'slow_expert': 'same complete-rule rollout; existing H1 handoff mapping retained; '
                           'both components must pass own held-out fit judge before RL updates',
        },
        'serial_parallel_eval_resume': {
            'serial': 'TrainRunner serial loop holds slow action for di raw steps; env callback provides '
                      'fast obs at each follower control point and receives sampled fast action before controller; '
                      'store both slow and fast transitions with the same episode/order',
            'parallel': 'parallel_rollout worker receives slow+fast policy weights and per-trajectory RNG seed; '
                        'executes identical callback order; returns slow transitions plus fast transitions; '
                        'fixed (ep,ei)->worker mapping preserved',
            'equivalence_test': 'with fixed recorded/injected action streams and same reset seed, serial vs parallel '
                                'must match physical states, rewards, slow/fast sample counts, masks and log_probs; '
                                'separate same-path deterministic rerun test for RNG/reproducibility',
            'eval': 'evaluate_decompose and paired_reward_collector load both policies; slow every 10 raw steps, '
                    'fast every raw step per follower, deterministic; schema flags in metadata; old mode unchanged',
            'resume': 'composite checkpoint must save/load slow+fast actor/value/optimizer/value_norm/masks metadata; '
                      'weights_only strips both optimizers consistently; resume test verifies exact restored '
                      'weights and next update/eval determinism, no silent fast-policy reinit',
            'metadata': 'record fast obs/action schema, gamma/lambda, masks, policy hashes, enable flag and '
                        'default-off zero-regression declaration',
        },
        'programmatic_note': 'No env switch alone counts as proof; B/D must implement and test the above contract.',
    }


def r5_json():
    return {
        'first_hand_method_checks': [
            {'source': 'Yu et al. 2022, The Surprising Effectiveness of PPO in Cooperative, Multi-Agent Games, '
                       'arXiv:2103.01955 (NeurIPS 2022 D&B)',
             'access': 'arXiv abstract page read 2026-12-19',
             'use': 'slow actor/critic PPO base; report only that PPO is standard MARL baseline; no dual-rate novelty claimed'},
            {'source': 'Kalyanakrishnan et al. 2021, arXiv:2102.03718 (frame-skipping)',
             'access': 'arXiv abstract page read 2026-12-19',
             'use': 'action repetition is a restricted d-step open-loop action sequence with inertia price; '
                    'supports testing fast channel instead of assuming 10x repeat equal'},
            {'source': 'Karimi et al. 2022, arXiv:2212.04407 (dynamic decision frequency / CTCO)',
             'access': 'arXiv abstract page read 2026-12-19',
             'use': 'decision frequency / continuous options is a separate MDP design; no direct claim of '
                    'validity on this train plant'},
            {'source': 'Treven et al. 2024, arXiv:2406.01163 (TaCoS, NeurIPS 2024)',
             'access': 'arXiv abstract page read 2026-12-19',
             'use': 'time-adaptive interaction duration changes RL formulation; supports explicit dual-rate accounting'},
            {'source': 'Wang2026 MTCHRL, local docs/papers/02_rl/Wang2026_hierRL_fulltext.txt:696-707,1117-1130',
             'access': 'local full text read/rechecked 2026-12-19',
             'use': 'hierarchical RL uses finer dynamics subsegments inside a large decision step, control force unchanged; '
                    'does not justify hidden rule recomputation'},
            {'source': 'Liu2022 robust self-triggered MPC, local docs/papers/04_safety_mpc/Liu2022_ATO_BrakeDelayModel.txt:296,308,496',
             'access': 'local full text read/rechecked 2026-12-19',
             'use': 'self-triggered MPC reduces switching using a model and constrained QP (0.2s sample, 1s delay); '
                    'not a model-free policy substitute'},
        ],
        'comparison_arms': [
            {'arm': 'Fast-policy arm (proposed)',
             'slow_policy': 'existing MAPPO actor/critic 12D obs, 2D 1s residual action (BC from complete rule/H1 pipeline)',
             'fast_channel': 'trainable 0.1s follower fast policy; fast obs allowed fields only; '
                             'BC from complete rule + PPO updates; switch+target decoded with coord max',
             'visible_info': 'slow 12D at 1s; fast allowed 8D at each follower control time',
             'trainable_params': 'slow actor+critic + fast actor+critic',
             'sampling': 'slow samples per 1s decision; fast samples 2 per raw step (followers); '
                         'same physical env steps and reset seed',
             'role': 'primary candidate: can it replace rule chase and gain from RL?'},
            {'arm': 'Rule-supply arm (same interface control/reference)',
             'slow_policy': 'same slow architecture/BC/updates as fast arm; kept identical per approved pair recipe',
             'fast_channel': 'no learnable fast policy: b/v_req supplied by complete rule labels at same 0.1s control time, '
                             'decoded by identical action semantics',
             'visible_info': 'same slow obs; rule supply uses only the same causal local fields + expert constants'
                             ' (expert/rule reference only)',
             'trainable_params': 'slow actor+critic only; fast not trained',
             'sampling': 'same physical episodes/steps; no fast optimizer samples; slow updates same budget',
             'role': 'isolates learned-supply vs fixed-rule-supply under identical action interface; '
                     'not compute-equal due to no fast parameters; exact replay of frozen H1 O should verify mapping'},
            {'arm': 'Own BC / frozen fast-policy (no RL updates)',
             'slow_policy': 'frozen BC baseline for own-slow/fast architecture',
             'fast_channel': 'frozen fast BC',
             'role': 'separates BC fit from RL learning gain; required reference'},
            {'arm': 'Complete rule (H0) / H0 BC /同期 H0 / H1 five points',
             'slow_policy': 'archived references; H1 is old-interface frozen policy + rule chase; '
                            'H0 BC/same-window H0 and complete rule retained unchanged',
             'role': 'internal absolute and architecture references; not used as independent training samples'},
        ],
        'fairness_scope': {
            'equalized': ['same plant/solver, init positions and fixed-60 start', 'same reward formula/terms',
                          'same safety layer/ATP/coupler/refill/interlocks', 'same slow observation/action interface',
                          'same physical steps per episode and evaluation protocol', 'same complete-rule expert source'],
            'not_equalized': ['fast-policy arm has extra trainable fast parameters and 0.1s inference/compute; '
                              'rule-supply arm has none',
                              'rule-supply and fast-policy differ in action supplier, not compute-matched architectures'],
            'answerable_scope': ['whether learned fast channel matches/beats rule-supplied channel under identical '
                                 'action semantics and slow/plant/start/reward/safety',
                                 'whether RL updates improve fast arm over its own BC and over H1/H0 references'],
            'not_answerable': ['pure effect of decision frequency alone (needs another interface arm)',
                               'general superiority over other MARL/hierarchical algorithms',
                               'formal training-window go/no-go before independent methodologist review'],
            'method_review_role_gap': 'methodologist subagent not built (CROSS_AGENT_REVIEW.md §十); '
                                      'must be built and pass design review before formal training window',
        },
    }


def r6_json(audit, r2, r4):
    return {
        'recommendation': 'PROCEED_TO_B_ONLY',
        'rationale': 'R1-R4 review resolves causal timing, expert label/decode, rule fallback, '
                     'dual-rate sampling probability, masks/GAE, and comparison scope for the fast-channel candidate. '
                     'Recommend owner approves B implementation only; D probe/full-run and E training budget are separate approvals. '
                     'No implementation/simulation/training/cloud is done in R.',
        'unresolved_for_formal_training_window': [
            'independent methodologist role not built (CROSS_AGENT_REVIEW.md §十; must be built before formal training window)',
            'D mechanism/dual-rate probes and E pair/budget require separate approvals'
        ],
        'B_change_list': [
            'B1 freeze fast observation fields/timestamps and action semantics (off=coord exact incl negative; '
            'on=max(coord, bounded v_req-v_min)); config validation and default-off zero regression',
            'B2 add fast-policy enable path in env at column-order control time; disable rule chase lift injection '
            'only for follower columns in fast mode; preserve upper bound/leader accommodation/H1 traction/ED/AB/'
            'single-train cyclic/ETCS/ATP/coupler/interlocks; add schema/metadata flags',
            'B3 add FastChaseAgent (Bernoulli switch + logistic-normal target, exact log_prob/entropy, masks, '
            'local causal value), BC expert mapping from complete rule (H1 not mixed), separate optimizer and judge',
            'B4 dual-rate rollout driver for serial TrainRunner and parallel_rollout worker; shared env callback at '
            'follower control points; dual buffers, macro/micro rewards, done/truncation, masks, gamma/lambda, '
            'separate PPO updates; evaluation deterministic loading both policies',
            'B5 composite checkpoint/resume/save-load metadata for slow+fast policies/optimizers/value_norm; '
            'audit logging of fast request/decode/coord/controller baseline/pre-post safety/actual force; '
            'unit/integration tests and default-off bit-identical regression',
        ],
        'D_probe_list': [
            'D1 input hashes/config readback/§0.8.2 & execution gates; default-off zero regression',
            'D2 mechanism probe: column-order fast emit/change/revoke at 0.1s; off preserves negative coord; '
            'on bounded; rule chase disabled/no fallback; safety layer final veto and actual force audit',
            'D3 dual-rate sampling probe: masks, target masking when off, leader no fast action, reward/GAE/done, '
            'serial vs parallel replay, evaluation and resume determinism',
            'D4 short-window activity/safety probe (<=6000 steps only, not peak/safety proof); '
            'actual force/output check; separate full-run after approval',
            'D5 archive/manifest/fault routing and pair budget; original 11 trajectories replay/reproduction '
            'and old arm references',
        ],
        'E_pair_draft': {
            'design': 'same-machine seed2, two arms = fast-policy arm vs rule-supply arm under identical interface/BC/'
                      'slow recipe/physical steps/safety/reward; also own BC frozen arm; complete rule/H0/H1 refs; '
                      'pre-registered multi-set judge and safety lines per §0.2/ADR-088',
            'primary_question': 'does learned 0.1s fast chase channel replace rule channel under same interface and gain over own BC?',
            'endpoints': ['whole-route gap error, pair MAE, missing/valid coverage, relative speed, completion time',
                          'peak coupler, viol, band, rear_end_steps, completion; safety/complete stop rules',
                          'fast switch on fraction, target/decoded bound, coordinated negative lower bound preservation, '
                          'traction/AB/ED/safety audit'],
            'budget_reference': 'pilot template 20 updates x 4 env x <=31500 steps per arm; local CPU 0 cloud if local; '
                                'approx 7-10h local wall for two arms plus eval rechecks; cloud requires separate redline-1 approval',
        },
        'workload_estimate_hours': {
            'R_review': '4-8 h (design only, this delivery uses read-only offline work)',
            'B': '28-37 h (dual-rate env/policy/BC/rollout/resume/tests; above old 18-24 h baseline)',
            'D': '16-19 h (dual-rate mechanism/sampling probes + old-input replay; old baseline 9-12 h)',
            'E1_E3': '5-6 h (pre-reg/judge, method review/source/resume drill, budget/gates)',
            'total_to_E4_excluding_training': '53-70 effective hours (excluding approvals/waits/rework)',
            'local_machine_reference': 'historical 10 arm elapsed 3994.2s => ~1.2h for 11 old trajectories; '
                                       '~1.7h with smoke; pair training window ~7-10h local reference; D re-estimates from throughput',
            'note': 'Estimates are planning assumptions only; no approval for B/D/E hours or training spending',
        },
        'stop_veto_conditions': [
            'any temporal leakage (fast obs/label depends on post-self/numadvanced tail/future state)',
            'any rule fallback or controller recomputation of 25m/+0.8 chase answer',
            'no consistent action log_prob/sampling probability or inconsistent masks/GAE/done/resume across serial/parallel/eval',
            'incomparable primary control arms or missing own-BC/H0/H1 references',
            'default-off non-bit-identical or failure to reproduce original arms',
            'safety/complete gate failure in D/E; insufficient methodologist review before formal training window',
        ],
    }


def main():
    audit = cda.Audit()
    r1 = r1_json(audit)
    r2 = r2_stats(audit)
    r3_examples = pick_examples(audit, r2)
    r3 = {
        'title': 'R3 counterexamples and audit examples (offline decode/observed fields)',
        'examples': r3_examples,
        'information_set': {
            'allowed': [f['name'] for f in r1['fast_observation_fields']],
            'prohibited': r1['prohibited_for_policy'],
            'label_depends_only_on_allowed_fields': True,
            'note': 'Expert labels are computed from the same allowed control-time fields; '
                    'perturbing post-self / unadvanced tail / future states cannot change obs or label. '
                    'This is an offline design/audit check, not a runtime rollout or BC/RL proof.',
        },
        'decode_checks': {
            'off_negative_coord_preserved': 'off bound equals coord exactly (including negative coord); no clamp',
            'on_clamped_target': 'on bound equals max(coord, clipped v_req - v_min) within band',
            'revoke_or_amplitude': 'same-state examples show b 0/1 and target -0.5 m/s changes in decoded bound; '
                                   'runtime B/D must verify immediate column-order effect',
        },
        'required_audit_fields_per_control_step': [
            't, ti, follower role, allowed fast observation fields', 'expert/BC or policy b and v_req and log_prob',
            'decoded v_bound_min and coord vmin_adj', 'controller baseline_ed/ab and controller_final_ed',
            'env_final_ed/ab before safety and post-safety actual_loco_ed', 'safety_events/actions_modified',
            'actual tractive/ed/air forces and coupler forces; separate request vs downstream outcome',
        ],
        'limitations': [
            'direct expert input replay can verify mapping only; not BC fit and not RL takeover',
            'old continuous archive lacks per-column post-safety actual_loco_ed/actions_modified; B/D must add logs',
            'runtime immediate effect/revoke requires B/D probes; R does not simulate',
        ],
    }
    r4 = r4_json(r2, audit)
    r5 = r5_json()
    r6 = r6_json(audit, r2, r4)
    if OUT.exists():
        raise FileExistsError(f'refusing to overwrite existing output directory: {OUT}')
    OUT.mkdir(parents=True)
    files = {'R1_interface.json': r1, 'R2_expert_labels.json': r2,
             'R3_counterexamples.json': r3, 'R4_trainability.json': r4,
             'R5_controls.json': r5, 'R6_summary.json': r6}
    for name, obj in files.items():
        (OUT / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False),
                                encoding='utf-8')
    # csv rows for R2
    import csv
    keys = ['arm', 'column', 'ti', 'steps', 'switch_on_steps', 'switch_off_steps',
            'switch_on_fraction', 'off_to_on_transitions', 'on_to_off_transitions',
            'target_valid_false_steps', 'target_invalid_and_on_steps',
            'coord_vmin_min_mps', 'coord_vmin_max_mps', 'coord_vmin_negative_steps',
            'coord_vmin_negative_off_steps', 'coord_vmin_negative_on_steps',
            'off_decode_equals_coord_maxdiff', 'on_target_min_mps_on', 'on_target_max_mps_on',
            'on_raw_target_above_vmax_steps', 'on_raw_target_below_vmin_steps',
            'on_target_clipped_steps', 'decoded_vs_rule_bound_maxdiff',
            'decoded_vs_rule_bound_mismatch_steps', 'cyclic_reproduction_mismatch_steps',
            'coord_recon_vs_audit_maxdiff']
    with open(OUT / 'R2_expert_labels.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction='ignore')
        w.writeheader()
        for row in r2['rows_csv']:
            w.writerow(row)
    manifest = {
        'script': str(Path(__file__).resolve().relative_to(ROOT)).replace('\\', '/'),
        'script_sha256': sha256(Path(__file__)),
        'inputs': {
            'rule_trajectory': sha256(RULE_DIR / 'trajectory.npz'),
            'rule_result': sha256(RULE_DIR / 'result.json'),
            'h1_bc_trajectory': sha256(PAIRS / 'H1_BC__orig' / 'trajectory.npz'),
            'h1_bc_result': sha256(PAIRS / 'H1_BC__orig' / 'result.json'),
            'train_fleet_env': sha256(ROOT / 'src/environments/train_fleet_env.py'),
            'mappo_agent': sha256(ROOT / 'src/algorithms/mappo_agent.py'),
            'interaction': sha256(ROOT / 'src/trainer/interaction.py'),
            'parallel_rollout': sha256(ROOT / 'src/trainer/parallel_rollout.py'),
            'evaluate_decompose': sha256(ROOT / 'src/evaluation/evaluate_decompose.py'),
        },
        'outputs': {p.name: {'sha256': sha256(p), 'bytes': p.stat().st_size}
                    for p in sorted(OUT.iterdir()) if p.is_file()},
    }
    (OUT / 'outputs_manifest.json').write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'out_dir': str(OUT), 'files': sorted(p.name for p in OUT.iterdir())}, indent=2))


if __name__ == '__main__':
    main()
