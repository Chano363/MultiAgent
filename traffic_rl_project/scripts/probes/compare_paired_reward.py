"""Compare paired BC and learned collections: reward terms, per-pair gaps, ranking.

Requires the collector's run directories, batch log and original w20_5x5 rows.
Fixed trajectories; candidate rewards are diagnostics, not rollout results.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.evaluation.evaluate_decompose import make_env  # noqa: E402
from src.environments.train_fleet_env import GAP_EFF_MARGIN  # noqa: E402
from scripts.probes.reward_archive_rescore import candidate_scores, sha256  # noqa: E402
from scripts.probes.validate_paired_collection import validate  # noqa: E402

CANDIDATES = ('original', 'no_reference', 'ramp', 'no_reference_ramp',
              'l1', 'no_reference_l1')
METRICS = ('reward', 'gap_err_mean_abs_m', 'peak_coupler_kN', 'band_rate', 'rear_end_steps')
PERF_BC = ROOT / 'outputs/results/perf_verify_20261214/bc_e0_final'
PERF_LOG = ROOT / 'outputs/logs/perf_verify_bc_e0_final.log'


def check_log(log, tag, seed, requested):
    """The original launcher also writes DONE on failure. Require each receipt."""
    prefix = rf'^\[[^\n]+\] ARM {tag} e{seed} '
    events = re.findall(prefix + r'(.+)$', log, re.M)
    if events != ['start', 'collector_rc=0', 'validate_rc=0', 'end']:
        raise ValueError(f'{tag}_e{seed}: missing, duplicate or failed receipt: {events}')
    block = re.search(prefix + r'start\n(.*?)' + prefix + 'collector_rc=', log, re.M | re.S)
    return check_reset(block.group(1), tag, seed, requested)


def check_reset(text, tag, seed, requested):
    starts = re.findall(r'实际 \[([^\]]+)\] km/h', text)
    if len(starts) != 1:
        raise ValueError(f'{tag}_e{seed}: missing or ambiguous reset speed')
    actual = [float(v) for v in starts[0].split(',')]
    if len(actual) != 3 or not np.allclose(actual, requested, rtol=0, atol=0.005001):
        raise ValueError(f'{tag}_e{seed}: unexpected actual initial speeds {actual}')
    return actual


def check_perf_receipt(path, log, requested):
    """The separate performance verifier records ordered completion events, not ARM codes."""
    events = re.findall(r'^\[\d{4}-[^\]\n]+\] (.+)$', log, re.M)
    if events != ['START bc_e0 new code', 'collector done', 'validate done',
                  'bitwise compare done', 'DONE']:
        raise ValueError('incomplete performance verification log')
    proof = json.loads((path / 'bitwise_compare.json').read_text(encoding='utf8'))
    if (not (path / 'VERIFY_DONE.txt').is_file() or proof['bitwise_equal'] is not True
            or (ROOT / proof['new_dir']).resolve() != path.resolve()
            or not proof['arrays'] or not all(v['equal'] for v in proof['arrays'].values())):
        raise ValueError('invalid BC e0 verification receipt')
    return check_reset(log, 'bc', 0, requested)


def check_protocol(result, tag, seed, archive, log, *, perf_path=None):
    args, meta = result['args'], result['metadata']
    previous = 'bc' if tag == 'bc' else f'rl_{tag}'
    path = archive / f'eval_decompose_decompose_m1_ms31500_rand_w20_5x5_{previous}_e{seed}.json'
    old = json.loads(path.read_text(encoding='utf8'))
    expected = {'eval_seed': seed, 'random_init_speed': True, 'decision_interval': 10,
                'max_steps': 45000, 'n_seed': 1, 'force_residual': None}
    if any(args[k] != v for k, v in expected.items()) or meta['seed'] != seed:
        raise ValueError(f'{tag}_e{seed}: wrong evaluation protocol')
    if meta['eval_args'] != args or result['route_end_m'] != 49600:
        raise ValueError('inconsistent metadata or route')
    for key in ('checkpoint', 'experiment', 'grade', 'mode', 'num_trains', 'mask_lever',
                'eval_seed', 'random_init_speed', 'decision_interval', 'n_seed',
                'force_residual', 'hetero', 'formation_relative_speed_obs'):
        if args[key] != old['args'][key]:
            raise ValueError(f'{path}: protocol differs for {key}')
    for key in ('checkpoint', 'experiment'):
        if sha256(ROOT / args[key]) != meta[f'{key}_sha256']:
            raise ValueError(f'{tag}_e{seed}: {key} hash mismatch')
    requested = meta['requested_initial_speed_kmh']
    if requested != float(np.random.default_rng(seed).uniform(55, 75)):
        raise ValueError('requested speed differs from evaluation seed')
    if perf_path is not None:
        if (tag, seed) != ('bc', 0) or perf_path != PERF_BC:
            raise ValueError('performance receipt restricted to the verified BC e0')
        actual = check_perf_receipt(perf_path, log, requested)
    else:
        actual = check_log(log, tag, seed, requested)
    row, = old['results']['decompose_M1_rl']['per_seed']
    diff = {k: result['result'][k] - row[k] for k in METRICS}
    if any(diff.values()):
        raise ValueError(f'{path}: archive mismatch {diff}')
    return {'archive': str(path), 'archive_sha256': sha256(path),
            'archive_commit': old['metadata']['git_commit'], 'metric_deltas': diff,
            'actual_initial_kmh_rounded': actual}


def window_stats(terms, windows, names, interval):
    grouped = np.add.reduceat(terms, np.arange(0, len(terms), interval), axis=0)
    if not np.allclose(grouped, windows, atol=1e-8, rtol=0):
        raise ValueError('decision windows differ despite aggregate sums')
    # Exclude any short final window from the distribution, not the return.
    full = windows[:len(terms) // interval]
    if not len(full):
        raise ValueError('no complete decision windows')
    return {'full_count': len(full), 'partial_steps': len(terms) % interval,
            'p10_p50_p90': dict(zip(names, np.percentile(full, [10, 50, 90], axis=0).T.tolist()))}


def segment_stats(position, gap, signed, metric, terms, names, scale):
    """Bin by leader position, not elapsed step. Keep the endpoint in the last bin."""
    bins = np.searchsorted([10000, 20000, 30000, 40000], position, side='right')
    rows = []
    for index, start in enumerate((4300, 10000, 20000, 30000, 40000)):
        mask = bins == index
        if not mask.any():
            raise ValueError(f'missing segment starting at {start} m')
        pairs = []
        for p in range(2):
            valid = mask & np.isfinite(signed[:, p])
            error = signed[valid, p]
            pairs.append({
                'gap_all_m': float(gap[mask, p].mean()),
                'valid_steps': len(error),
                'gap_valid_m': float(gap[valid, p].mean()) if len(error) else None,
                'target_valid_m': float((gap[valid, p] - error).mean()) if len(error) else None,
                'mae_m': float(np.abs(error).mean()) if len(error) else None,
                'above_efficiency_cutoff_steps': int((error >= scale).sum()),
            })
        rows.append({'start_m': start, 'steps': int(mask.sum()), 'pairs': pairs,
                     'gap_metric_m': float(metric[mask].mean()),
                     'terms': dict(zip(names, terms[mask].sum(axis=0).tolist()))})
    return rows


def load_arm(run_dir, result, env):
    validate(run_dir)
    with np.load(run_dir / 'trajectory.npz', allow_pickle=False) as data:
        names = data['reward_term_names'].tolist()
        reward = data['reward']
        terms = data['reward_terms']
        gap = data['gap_air'].astype(float)
        safe = data['safe_gap_m'].astype(float)
        lead_v = data['train0_velocity_mps'][:, 0].astype(float)
        position = data['train0_position_m'][:, 0]
        windows = data['decision_reward_terms']
    interval = result['args']['decision_interval']
    stats = window_stats(terms, windows, names, interval)
    if not np.allclose(np.delete(terms, names.index('total'), axis=1).sum(axis=1),
                       reward, rtol=0, atol=1e-8):
        raise ValueError('reward components do not add to total')
    valid = np.isfinite(safe)
    signed = gap - GAP_EFF_MARGIN * safe
    count = valid.sum(axis=1)
    metric = np.abs(np.where(valid, signed, 0).sum(axis=1) / np.maximum(count, 1))
    gap_metric = float(metric.mean())
    if abs(gap_metric - result['result']['gap_err_mean_abs_m']) > 1e-6:
        raise ValueError(f'gap metric mismatch in {run_dir}')
    effective_safe = np.where(valid, safe, env._fallback_d_safe())
    error = gap - GAP_EFF_MARGIN * effective_safe
    eff = env.gap_eff_w * np.where(
        error >= 0, np.maximum(0, 1 - error / env.gap_eff_scale_m), 0)
    ref = np.interp(position, env._ref_s_m, env._ref_v_mps)
    speed_reward = env.speed_ref_w * (
        1 - np.minimum(((lead_v - ref) / env.speed_ref_band_mps) ** 2, env.speed_ref_cap))
    for key, rebuilt in [('gap_eff', eff.sum(axis=1)), ('speed_band', speed_reward)]:
        if not np.allclose(rebuilt, terms[:, names.index(key)], atol=1e-8, rtol=0):
            raise ValueError(f'{run_dir}: reconstructed {key} differs')
    meta = result['metadata']
    band = ((lead_v >= meta['actual_v_min_mps']) & (lead_v <= meta['actual_v_max_mps']))
    if band.mean() != result['result']['band_rate']:
        raise ValueError(f'{run_dir}: official band rate differs')
    sums = dict(zip(names, terms.sum(axis=0).tolist()))
    scores = candidate_scores(
        float(reward.sum()), sums['speed_band'], sums['gap_eff'], error,
        effective_safe, gap, env.gap_eff_w, env.gap_eff_scale_m)
    speed = lead_v * 3.6
    return {
        'seed': int(result['args']['eval_seed']),
        'initial_speed_kmh': float(result['metadata']['requested_initial_speed_kmh']),
        'reward': result['result']['reward'], 'terms': sums, 'scores': scores,
        'windows': stats,
        'segments': segment_stats(position, gap, signed, metric, terms, names, env.gap_eff_scale_m),
        'gap_metric_m': gap_metric,
        'pair_mae_m': [float(np.abs(signed[:, p][valid[:, p]]).mean())
                       if valid[:, p].any() else None for p in range(gap.shape[1])],
        'pair_invalid_steps': (~valid).sum(axis=0).tolist(),
        'all_pairs_invalid_steps': int((count == 0).sum()),
        'mean_speed_kmh': float(speed.mean()),
        'band_40_75': float(((speed >= 40) & (speed <= 75)).mean()),
        'official_band_rate': float(band.mean()),
        'peak_coupler_kN': float(result['result']['peak_coupler_kN']),
        'rear_end_steps': int(result['result']['rear_end_steps']),
        'steps': int(len(reward)),
        'endpoint_m': float(result['endpoint_m']),
    }


def collect(root, seeds, log, archive, tag_rl='s3', bc_root=None, perf_bc_e0=False):
    inputs = {}
    common = None
    bc_log = log
    if bc_root is not None and (not perf_bc_e0 or any(seed != 0 for seed in seeds)):
        bc_log = (ROOT / 'outputs/logs' / f'{bc_root.name}.log').read_text(encoding='utf8')
    for seed in seeds:
        for tag in ('bc', tag_rl):
            base = bc_root if tag == 'bc' and bc_root is not None else root
            perf = perf_bc_e0 and (tag, seed) == ('bc', 0)
            path = PERF_BC if perf else base / f'{tag}_e{seed}'
            receipt = bc_log if tag == 'bc' else log
            if perf:
                receipt = PERF_LOG.read_text(encoding='utf8')
            result = json.loads((path / 'result.json').read_text(encoding='utf8'))
            audit = check_protocol(result, tag, seed, archive, receipt,
                                   perf_path=path if perf else None)
            audit['run_dir'] = str(path)
            meta = result['metadata']
            signature = {key: meta[key] for key in (
                'source_sha256', 'experiment_sha256', 'collector_sha256', 'git_commit',
                'solver_runtime', 'physics_version', 'observation_schema', 'python',
                'actual_v_min_mps', 'actual_v_max_mps', 'reward_schema')}
            if common is not None and signature != common:
                changed = [key for key in signature if signature[key] != common[key]]
                raise ValueError(f'{path}: mixed source, solver or configuration: {changed}')
            common = signature
            inputs[tag, seed] = result, audit
        if inputs['bc', seed][1]['actual_initial_kmh_rounded'] != (
                inputs[tag_rl, seed][1]['actual_initial_kmh_rounded']):
            raise ValueError(f'e{seed}: actual initial speeds differ')
    sources = {p.relative_to(ROOT).as_posix(): sha256(p)
               for p in (ROOT / 'src').rglob('*.py')}
    if not sources or common['source_sha256'] != sources:
        raise ValueError('analysis source differs from collection')
    return inputs, common


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path,
                        default=ROOT / 'outputs/results/paired_reward_20261214')
    parser.add_argument('--output', type=Path, default=None)
    parser.add_argument('--log', type=Path)
    parser.add_argument('--bc-root', type=Path, help='reuse a previous validated BC batch')
    parser.add_argument('--perf-bc-e0', action='store_true',
                        help='use the new-code full-route performance verification for BC e0')
    parser.add_argument('--training-seed', type=int, choices=range(1, 5), default=3)
    parser.add_argument('--archive', type=Path, default=ROOT / 'outputs/results/decompose')
    parser.add_argument('--seeds', nargs='+', type=int, choices=range(5), default=list(range(5)),
                        help='explicit subset for interim diagnostics; default requires all pairs')
    ns = parser.parse_args()
    if len(set(ns.seeds)) != len(ns.seeds):
        parser.error('duplicate seeds')
    log = ns.log or ROOT / 'outputs/logs' / f'{ns.root.name}.log'
    tag_rl = f's{ns.training_seed}'
    inputs, common = collect(ns.root, ns.seeds, log.read_text(encoding='utf8'), ns.archive,
                             tag_rl, ns.bc_root, ns.perf_bc_e0)
    args = inputs['bc', ns.seeds[0]][0]['args']
    env = make_env('decompose', argparse.Namespace(**args))
    try:
        if env.reward_combine != 'add' or env.speed_band_shape != 'ref':
            raise ValueError('counterfactual formulas require additive ref reward')
        arms = {}
        for (tag, seed), (result, audit) in inputs.items():
            arm = load_arm(Path(audit['run_dir']), result, env)
            arm['audit'] = audit
            arm['checkpoint_sha256'] = result['metadata']['checkpoint_sha256']
            arms[tag, seed] = arm
        pairs = []
        for seed in sorted(ns.seeds):
            b, s = arms[('bc', seed)], arms[(tag_rl, seed)]
            pairs.append({
                'seed': seed,
                'initial_speed_kmh': b['initial_speed_kmh'],
                'gap_bc': b['gap_metric_m'], f'gap_{tag_rl}': s['gap_metric_m'],
                'reward_bc': b['reward'], f'reward_{tag_rl}': s['reward'],
                'd_gap': s['gap_metric_m'] - b['gap_metric_m'],
                'd_reward': s['reward'] - b['reward'],
                'd_speed_band': s['terms']['speed_band'] - b['terms']['speed_band'],
                'd_gap_eff': s['terms']['gap_eff'] - b['terms']['gap_eff'],
                'd_peak': s['peak_coupler_kN'] - b['peak_coupler_kN'],
                'd_band': s['official_band_rate'] - b['official_band_rate'],
                'd_rear_end_steps': s['rear_end_steps'] - b['rear_end_steps'],
                'd_pair_mae_m': [y - x if x is not None and y is not None else None
                                 for x, y in zip(b['pair_mae_m'], s['pair_mae_m'])],
                'd_terms': {k: s['terms'][k] - v for k, v in b['terms'].items()},
                'd_scores': {k: s['scores'][k] - b['scores'][k] for k in CANDIDATES},
            })
        inversions = {}
        for name in CANDIDATES:
            hits = [p['seed'] for p in pairs if p['d_gap'] * p['d_scores'][name] > 0]
            inversions[name] = {'count': len(hits), 'seeds': hits}
        summary = {'arms': {f'{t}_e{s}': v for (t, s), v in sorted(arms.items())},
                   'training_seed': ns.training_seed,
                   'complete_batch': len(pairs) == 5, 'common_inputs': common,
                   'analysis_sha256': sha256(Path(__file__)),
                   'gap_scale_m': env.gap_eff_scale_m, 'gap_weight': env.gap_eff_w,
                   'pairs': pairs, 'inversions': inversions,
                   'caveat': 'fixed-trajectory diagnostic; not a training result'}
        text = json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False)
        if ns.output:
            if ns.output.exists():
                raise FileExistsError(ns.output)
            ns.output.parent.mkdir(parents=True, exist_ok=True)
            with ns.output.open('x', encoding='utf8') as output:
                output.write(text + '\n')
        print(text)
    finally:
        env.close()


if __name__ == '__main__':
    main()
