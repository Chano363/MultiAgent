"""Screen reward reweightings on the frozen 20 paired trajectories (diagnostic).

The candidate keeps every existing term except that the one-sided gap
efficiency term is replaced by an L1 distance-to-target term, the leader
reference term may be partially retained, and the coupler-over penalty may be
partially retained. No environment, policy or archive is modified.
"""
import argparse
import hashlib
import json
import math
from itertools import combinations
from pathlib import Path


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_pairs(summaries):
    pairs = []
    controls = {}
    for training_seed, path in summaries:
        summary = json.loads(path.read_text(encoding='utf8'))
        if not summary.get('complete_batch') or len(summary.get('pairs', [])) != 5:
            raise ValueError(f'{path}: incomplete batch')
        # Only the initial s3 batch predates the explicit training_seed field.
        if summary.get('training_seed', 3) != training_seed:
            raise ValueError(f'{path}: wrong training seed')
        if {p['seed'] for p in summary['pairs']} != set(range(5)):
            raise ValueError(f'{path}: expected each eval seed 0..4 exactly once')
        if (summary['gap_weight'], summary['gap_scale_m']) != (3, 150):
            raise ValueError(f'{path}: unexpected L1 normalization')
        for pair in summary['pairs']:
            seed = pair['seed']
            bc = summary['arms'][f'bc_e{seed}']
            model = summary['arms'][f's{training_seed}_e{seed}']
            if not (bc['initial_speed_kmh'] == model['initial_speed_kmh']
                    == pair['initial_speed_kmh']):
                raise ValueError(f'{path}: mismatched initial speed for e{seed}')
            control = (bc['checkpoint_sha256'], bc['steps'], bc['gap_metric_m'], bc['scores'])
            if controls.setdefault(seed, control) != control:
                raise ValueError(f'{path}: different BC control for e{seed}')
            l1_raw = pair['d_scores']['l1'] - pair['d_reward'] + pair['d_gap_eff']
            if not math.isclose(pair['d_scores']['original'], pair['d_reward'],
                                rel_tol=0, abs_tol=1e-6):
                raise ValueError(f'{path}: inconsistent original score')
            pairs.append({
                'training_seed': training_seed, 'eval_seed': pair['seed'],
                'd_gap_m': pair['d_gap'], 'd_reward': pair['d_reward'],
                'd_reference': pair['d_speed_band'], 'd_gap_eff': pair['d_gap_eff'],
                'd_gap_l1_raw': l1_raw,
                'd_coupler_over': pair['d_terms']['coupler_over'],
            })
    if len(pairs) != 20 or {p['training_seed'] for p in pairs} != {1, 2, 3, 4}:
        raise ValueError('expected four distinct training seeds 1..4')
    if not all(math.isfinite(x) for p in pairs for x in p.values()):
        raise ValueError('non-finite pair differences')
    return pairs


def ranking_checks(sources):
    """Stress-test the post-hoc weight 12 against alternative comparisons."""
    summaries = {s: json.loads(path.read_text(encoding='utf8')) for s, path in sources}
    cases = {'model_vs_bc': [], 'same_version_models': []}
    for seed in range(5):
        models = {}
        for s, summary in summaries.items():
            arms = summary['arms']
            tag = f's{s}_e{seed}'
            models[s] = arms[tag]
            cases['model_vs_bc'].append((tag, models[s], arms[f'bc_e{seed}']))
        for i, j in combinations(models, 2):
            if summaries[i]['common_inputs'] == summaries[j]['common_inputs']:
                cases['same_version_models'].append(
                    (f's{i}_s{j}_e{seed}', models[i], models[j]))

    def scores(arm, per_step):
        values = dict(arm['scores'])
        base = values['original'] - arm['terms']['gap_eff']
        values['l1_weight_12'] = base + 4 * (values['l1'] - base)
        return {k: v / (arm['steps'] if per_step else 1) for k, v in values.items()}

    report = {}
    for group, comparisons in cases.items():
        report[group] = {'count': len(comparisons)}
        for mode in ('total', 'per_step'):
            hits = {}
            for tag, a, b in comparisons:
                left, right = scores(a, mode == 'per_step'), scores(b, mode == 'per_step')
                delta = a['gap_metric_m'] - b['gap_metric_m']
                for key in left:
                    hits.setdefault(key, [])
                    if delta * (left[key] - right[key]) > 0:
                        hits[key].append(tag)
            report[group][mode] = hits
    return report


def score(pair, reference, gap, coupler):
    """Difference model-minus-BC of the reweighted return.

    Original return = reference + gap_eff + rest.  The candidate applies
    `reference` and `coupler` as retention factors, replaces gap_eff by
    `gap` * gap_l1_raw, and leaves everything else unchanged.
    """
    return (pair['d_reward'] - (1.0 - reference) * pair['d_reference']
            - pair['d_gap_eff'] + gap * pair['d_gap_l1_raw']
            - (1.0 - coupler) * pair['d_coupler_over'])


def grid():
    for reference in (1.0, 0.75, 0.5, 0.25, 0.0):
        for gap in (1.0, 2.0, 3.0, 4.0, 5.0, 10.0):
            for coupler in (0.0, 0.25, 0.5, 0.75, 1.0):
                yield reference, gap, coupler


def evaluate(pairs, weights):
    reference, gap, coupler = weights
    hits = [f"s{p['training_seed']}_e{p['eval_seed']}" for p in pairs
            if p['d_gap_m'] * score(p, reference, gap, coupler) > 0]
    return {'inversions': len(hits), 'cases': hits,
            'by_seed': {s: sum(p['d_gap_m'] * score(p, reference, gap, coupler) > 0
                               for p in pairs if p['training_seed'] == s)
                        for s in sorted({p['training_seed'] for p in pairs})}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--s1', type=Path, required=True)
    parser.add_argument('--s2', type=Path, required=True)
    parser.add_argument('--s3', type=Path, required=True)
    parser.add_argument('--s4', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    sources = [(1, args.s1), (2, args.s2), (3, args.s3), (4, args.s4)]
    pairs = load_pairs(sources)
    rows = []
    for weights in grid():
        found = evaluate(pairs, weights)
        rows.append({'reference_retention': weights[0],
                     'gap_l1_multiplier': weights[1],
                     'coupler_over_retention': weights[2], **found})
    zeros = [r for r in rows if r['inversions'] == 0]
    all_seed_zero = [r for r in zeros
                     if all(v == 0 for v in r['by_seed'].values())]
    checks = ranking_checks(sources)
    report = {
        'summary_files': {str(path): sha256(path) for _, path in sources},
        'analysis_code_sha256': sha256(Path(__file__)),
        'pairs': pairs,
        'grid': rows,
        'zero_inversion_candidates': zeros,
        'all_seed_zero_count': len(all_seed_zero),
        'inversion_checks': checks,
        'definition': ('score = dR - (1-ref)*d_ref - d_gap_eff + gap*d_l1_raw'
                       ' - (1-coupler)*d_coupler_over; d_l1_raw is the signed '
                       'model-minus-BC difference of -3*sum(abs(error_m))/150'),
        'caveat': ('Retrospective ranking of frozen paired trajectories. '
                   'Weight 12 was added after inspection. Shared controls and '
                   'reused trajectories; no independent test or training result.'),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf8') as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write('\n')
    print(json.dumps({'zero': len(zeros), 'l1_weight_12_inversions': {
        group: {mode: len(data[mode]['l1_weight_12']) for mode in ('total', 'per_step')}
        for group, data in checks.items()}}, indent=2))


if __name__ == '__main__':
    main()
