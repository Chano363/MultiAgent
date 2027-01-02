"""Check reward reweightings on fixed-60 trajectories with own-seed BC pairs.

Reads existing fixed-route result JSON and trajectory npz files. Produces only
an offline diagnostic report; does not change an environment or run simulation.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.probes.reward_archive_rescore import rescore, sha256  # noqa: E402
DECOMP = ROOT / 'outputs/results/decompose'
OUT = ROOT / 'outputs/results/diag_20261215_reward_weights/own_bc_fixed_rescore.json'


def paths(tag):
    return (DECOMP / f'eval_decompose_decompose_m1_ms31500_{tag}.json',
            DECOMP / f'trajectory_decompose_M1_rl_ms31500_{tag}_r0.npz')


def scores(report):
    old = report['scores']
    base = old['original'] - report['gap_efficiency_sum']
    l1_delta = old['l1'] - base
    w12 = base + 4.0 * l1_delta
    result = {}
    for key, value in (('original', old['original']), ('l1_weight_12', w12)):
        result[key] = {'total': value, 'per_step': value / report['steps']}
    return result


def main():
    if OUT.exists():
        raise FileExistsError(OUT)
    tags = {
        0: ('paper_bc_audit', 'paper_rl_audit'),
        1: ('ownbctraj20261215_bc_s1', 'w20_s1b_ep15_traj'),
        2: ('ownbctraj20261215_bc_s2', 'w20_s2b_ep15_traj'),
        3: ('ownbctraj20261215_bc_s3', 'paper_s3_traj'),
        4: ('ownbctraj20261215_bc_s4', 'paper_s4_traj'),
    }
    arms, pairs, data = {}, [], []
    for seed, (bc_tag, rl_tag) in tags.items():
        arms[seed] = {}
        for kind, tag in (('bc', bc_tag), ('rl', rl_tag)):
            result_path, traj_path = paths(tag)
            report = rescore(result_path, traj_path)
            if abs(report['endpoint_m'] - 49600.0) > 3.0:
                raise ValueError(f'{tag}: endpoint out of expected range')
            compressed = {k: report[k] for k in (
                'steps', 'endpoint_m', 'gap_metric_m', 'pair_valid_mae_m',
                'pair_invalid_steps', 'speed_reference_sum',
                'gap_efficiency_sum', 'peak_coupler_kN', 'band_rate',
                'rear_end_steps', 'result_file', 'result_sha256',
                'trajectory_file', 'trajectory_sha256')}
            compressed['scores'] = scores(report)
            arms[seed][kind] = compressed
        b, a = (arms[seed]['bc'], arms[seed]['rl'])
        dgap = a['gap_metric_m'] - b['gap_metric_m']
        pair = {'training_seed': seed, 'd_gap_m': dgap,
                'd_pair_mae_m': [y - x if x is not None and y is not None else None
                                 for x, y in zip(b['pair_valid_mae_m'], a['pair_valid_mae_m'])]}
        for key in ('original', 'l1_weight_12'):
            for mode in ('total', 'per_step'):
                pair[f'd_{key}_{mode}'] = (a['scores'][key][mode] - b['scores'][key][mode])
        pairs.append(pair)
        data.append((seed, pair))
    report = {
        'analysis_script_sha256': sha256(Path(__file__)),
        'arms': arms,
        'pairs': pairs,
        'inversions': {key: {'total': [s for s, p in data
                                       if p['d_gap_m'] * p[f'd_{key}_total'] > 0],
                             'per_step': [s for s, p in data
                                          if p['d_gap_m'] * p[f'd_{key}_per_step'] > 0]}
                       for key in ('original', 'l1_weight_12')},
        'caveat': ('Frozen fixed-60 own-seed BC trajectories. '
                   'Diagnostic only; not a training result.'),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + '\n',
                   encoding='utf8')
    print(json.dumps({
        'pairs': [{'seed': p['training_seed'], 'd_gap': round(p['d_gap_m'], 4),
                   'd_orig': round(p['d_original_total'], 1),
                   'd_w12': round(p['d_l1_weight_12_total'], 1),
                   'orig_inv': p['d_gap_m'] * p['d_original_total'] > 0,
                   'w12_inv': p['d_gap_m'] * p['d_l1_weight_12_total'] > 0}
                  for p in pairs],
        'inversions': report['inversions']}, indent=2))


if __name__ == '__main__':
    main()
