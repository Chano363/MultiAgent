"""Read-only replay of the December 19 chase diagnostic tables (JSON to stdout).

No environment, rollout or policy is created. A hit describes the original rule's
deadband, not an executed action. Only complete decision intervals enter window
statistics. The expert and the five frozen H1 trajectories stay separate.
"""
import csv
import gzip
import json
from collections import Counter
from pathlib import Path

import numpy as np

OUTPUTS = Path(__file__).resolve().parents[2] / 'outputs'
REVIEW = OUTPUTS / 'logs/review/handoff_traction_20261218'
PAIRS = REVIEW / 'chase_lift_ablation_20261219'
AUDIT = REVIEW / 'speed_band_chase_audit_20261219'
RULE = (OUTPUTS / 'checkpoints/formation_10kt_1plus108'
        / 'handoff_traction_s2_20261218_100404/H0/eval/rule')
POINTS = ('H1_BC', 'ep5', 'ep10', 'ep15', 'ep20')
INTERVAL = 10


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def window_counts(hits, exits, traction):
    """Compare binary encodings; neither has access to actual policy observations."""
    end = len(hits) // INTERVAL * INTERVAL
    blocks = hits[:end].reshape(-1, INTERVAL)
    switches = np.count_nonzero(blocks[:, 1:] != blocks[:, :-1], axis=1)
    counts = blocks.sum(axis=1)
    first = np.repeat(blocks[:, 0], INTERVAL)
    return Counter(
        raw_steps=len(hits), hits=int(hits.sum()), partial_steps=len(hits) - end,
        windows=len(blocks), mixed=int((switches > 0).sum()),
        multiple_switches=int((switches > 1).sum()),
        best_constant_errors=int(np.minimum(counts, INTERVAL - counts).sum()),
        first_hold_errors=int((first != hits[:end]).sum()),
        high_exits=int(exits[:end].sum()),
        high_exits_first_off=int((exits[:end] & ~first).sum()),
        traction_steps=int(traction[:end].sum()),
        traction_in_mixed=int((traction[:end] & np.repeat(switches > 0, INTERVAL)).sum()),
    )


def switch_counts(gap, error):
    """One-step arithmetic on recorded states, not a closed-loop intervention."""
    target = gap - error
    on = error > 25
    changed = on[1:] != on[:-1]
    gap_only = (gap[1:] - target[:-1] > 25) != on[:-1]
    target_only = (gap[:-1] - target[1:] > 25) != on[:-1]
    return dict(
        switches_from_step_2=int(changed.sum()),
        only_target_sufficient=int((changed & target_only & ~gap_only).sum()),
        only_gap_sufficient=int((changed & gap_only & ~target_only).sum()),
        either_sufficient=int((changed & gap_only & target_only).sum()),
        both_required=int((changed & ~gap_only & ~target_only).sum()),
    )


def timing(directory, trajectory, reference=None):
    with np.load(directory / 'ed_audit_decompose_m1_ms45000_r0.npz') as audit:
        coord = audit['coord_traction']
    actions = trajectory['actions']
    starts = np.arange(len(actions)) // INTERVAL * INTERVAL
    if not np.array_equal(actions, actions[starts]) or (reference is None and actions.any()):
        raise ValueError(f'{directory}: unexpected decision interval or nonzero rule action')
    columns = {}
    for i in (1, 2):
        # Invert only the inequality in coordination_adj. Clipping cannot change
        # its sign relative to a threshold strictly inside (-0.5, 0.5).
        velocity = trajectory[f'train{i}_velocity_mps'][:, 0]
        before = np.r_[60 / 3.6, velocity[:-1]]
        lead = trajectory[f'train{i - 1}_velocity_mps'][:, 0]
        cutoff = 0.0015 * 25 - 0.003 * (before - lead)
        if (coord.shape != (len(actions), 3) or not (np.abs(coord[:, i]) < 0.5).all()
                or not (np.abs(cutoff) < 0.5).all()):
            raise ValueError(f'{directory}: invalid coordination audit')
        hit = coord[:, i] > cutoff
        cyclic = trajectory[f'train{i}_cyclic_braking'].astype(bool)
        exits = np.r_[False, cyclic[:-1] & ~cyclic[1:]] & (before * 3.6 > 50)
        if reference is not None:
            expected = [(int(j), int(exits[j])) for j in np.flatnonzero(hit)]
            if expected != sorted(reference[i]):
                raise ValueError(f'{directory}: deadband or exit event mismatch on train {i}')
        traction = trajectory[f'train{i}_tractive_n'].max(axis=1) > 1
        columns[i] = window_counts(hit, exits, traction)
        # No saturation in these archives. Exclude t=0 (no reset position row).
        tail = trajectory[f'train{i - 1}_position_m'][1:, -1]
        head = trajectory[f'train{i}_position_m'][:-1, 0]
        error = (coord[1:, i] + 0.003 * (before[1:] - lead[1:])) / 0.0015
        if not np.array_equal(error > 25, hit[1:]) or not np.isfinite(tail - head).all():
            raise ValueError(f'{directory}: invalid reconstructed gap on train {i}')
        columns[i].update(switch_counts(tail - head, error))
    return columns


def load_arm(directory, status, inputs, events, point=None, skip=False):
    for name in ('result.json', 'intervals.json', 'trajectory.npz'):
        if not (directory / name).is_file():
            raise FileNotFoundError(directory / name)
    record = read_json(directory / 'result.json')
    meta, result = record['metadata'], record['result']
    args = meta['eval_args']
    if (record['smoke'] or not record['endpoint_m'] >= record['route_end_m'] == 49600
            or meta['solver_runtime']['solver'] != 'production_newmark'
            or args['eval_seed'] != 0 or args['decision_interval'] != INTERVAL
            or args['max_steps'] != 45000 or args['init_speed_kmh'] != 60
            or args['random_init_speed'] or not result['band_rate'] >= 0.9
            or result['rear_end_steps'] != 0 or not result['peak_coupler_kN'] <= 1500):
        raise ValueError(f'{directory}: protocol, completion or safety check failed')
    if point is not None:
        run = status['runs'][directory.name]
        schema = meta['observation_schema']
        experiment = 'skip' if skip else 'orig'
        if (run['state'] != 'verified' or run['returncode'] != 0
                or meta['checkpoint_sha256'] != inputs['checkpoints'][point]['sha256']
                or meta['experiment_sha256'] != inputs[f'{experiment}_experiment_sha256']
                or meta['source_sha256'] != inputs['source_sha256']
                or meta['collector_sha256'] != inputs['collector_sha256']
                or not schema['follower_traction_handoff']
                or schema.get('follower_chase_lift_ablation', False) != skip):
            raise ValueError(f'{directory}: run lock or schema mismatch')
    with np.load(directory / 'trajectory.npz') as trajectory:
        safe = trajectory['safe_gap_m']
        valid = np.isfinite(safe)
        error = np.where(valid, trajectory['gap_air'] - 1.1 * safe, 0.0)
        gap = (np.abs(error.sum(axis=1)) / valid.sum(axis=1).clip(min=1)).mean()
        if not np.isclose(gap, result['gap_err_mean_abs_m'], atol=1e-5, rtol=0):
            raise ValueError(f'{directory}: official gap mismatch')
        columns = None if skip else timing(directory, trajectory, events.get(point))
    return float(gap), np.abs(error), valid, columns


def main():
    inputs = read_json(PAIRS / 'run_inputs.json')
    status = read_json(PAIRS / 'status.json')
    if status['state'] != 'all_done':
        raise ValueError('incomplete ablation')
    events = {point: {1: [], 2: []} for point in POINTS}
    with gzip.open(AUDIT / 'chase_authority_deadband_events.csv.gz', 'rt') as stream:
        for row in csv.DictReader(stream):
            events[row['arm']][int(row['ti'])].append((int(row['step']), int(row['exit_flip'])))
    rule = load_arm(RULE, status, inputs, events)[3]
    total = Counter()
    pairs = {}
    for point in POINTS:
        original = PAIRS / f'{point}__orig'
        removed = PAIRS / f'{point}__chase_skip'
        o, eo, vo, columns = load_arm(original, status, inputs, events, point)
        m, em, vm, _ = load_arm(removed, status, inputs, events, point, skip=True)
        for counts in columns.values():
            total.update(counts)
        n = min(len(vo), len(vm))
        common = vo[:n] & vm[:n]
        if not common.any(axis=0).all():
            raise ValueError(f'{point}: empty common support')
        delta = ((em[:n] - eo[:n]) * common).sum(axis=0) / common.sum(axis=0)
        pairs[point] = dict(
            gap_O_m=o, gap_M_m=m, D_m=m - o, steps_O_M=[len(vo), len(vm)],
            missing_O=(~vo).sum(axis=0).tolist(), missing_M=(~vm).sum(axis=0).tolist(),
            common_fraction=common.mean(axis=0).tolist(), common_delta_mae_m=delta.tolist(),
            original_timing=columns,
        )
    for pair in pairs.values():
        pair['L_m'] = pair['D_m'] - pairs['H1_BC']['D_m']
    expert = rule[1].copy()
    expert.update(rule[2])
    print(json.dumps(dict(rule=rule, rule_total=expert, H1_total=total, pairs=pairs),
                     indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
