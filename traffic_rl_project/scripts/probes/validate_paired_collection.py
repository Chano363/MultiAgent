"""Validate a collected arm before it may enter paired diagnostics."""
import argparse
import json
from pathlib import Path

import numpy as np


def validate(run_dir: Path):
    if (run_dir / 'ABORTED_BY_INTERRUPTION.txt').exists():
        raise ValueError('interruption marker present')
    result = json.loads((run_dir / 'result.json').read_text(encoding='utf8'))
    intervals = json.loads((run_dir / 'intervals.json').read_text(encoding='utf8'))
    if result.get('smoke') or result['endpoint_m'] < result['route_end_m']:
        raise ValueError('not a completed full-route result')
    if not result['metadata'].get('git_commit'):
        raise ValueError('missing authoritative code metadata')
    if result['metadata']['solver_runtime']['solver'] != 'production_newmark':
        raise ValueError('non-production solver')
    with np.load(run_dir / 'trajectory.npz', allow_pickle=False) as data:
        n = intervals['step_count']
        interval = intervals['decision_interval']
        if n < 1 or interval < 1 or len(data['reward']) != n:
            raise ValueError('invalid interval or step count')
        if intervals['decision_count'] != (n + interval - 1) // interval:
            raise ValueError('decision count mismatch')
        if intervals['last_interval_steps'] != ((n - 1) % interval + 1):
            raise ValueError('partial window mismatch')
        names = data['reward_term_names'].tolist()
        terms = data['reward_terms']
        windows = data['decision_reward_terms']
        if terms.shape != (n, len(names)):
            raise ValueError('reward-term shape mismatch')
        if windows.shape != (intervals['decision_count'], len(names)):
            raise ValueError('decision-window shape mismatch')
        if not np.allclose(windows.sum(axis=0), terms.sum(axis=0),
                           atol=1e-6, rtol=0):
            raise ValueError('decision-window sums differ')
        if not np.allclose(terms[:, names.index('total')], data['reward'],
                           atol=1e-9, rtol=0):
            raise ValueError('per-step reward mismatch')
        if not np.isclose(data['reward'].sum(), result['result']['reward'],
                          atol=1e-6, rtol=0):
            raise ValueError('total reward mismatch')
        if float(data['train0_position_m'][-1, 0]) != result['endpoint_m']:
            raise ValueError('endpoint does not match trajectory')
        gap, safe = data['gap_air'], data['safe_gap_m']
        if gap.shape != (n, 2) or safe.shape != gap.shape:
            raise ValueError('pair shape mismatch')
        valid = np.isfinite(safe)
        error = gap - 1.1 * safe
        count = valid.sum(axis=1)
        metric = np.abs(np.where(valid, error, 0).sum(axis=1)
                        / np.maximum(count, 1)).mean()
        if not np.isclose(metric, result['result']['gap_err_mean_abs_m'],
                          atol=1e-7, rtol=0):
            raise ValueError('gap metric mismatch')
        if data['actions'].shape != (n, 3, 2):
            raise ValueError('unexpected action dimensions')
        for i in range(3):
            for field in ('position_m', 'velocity_mps', 'coupler_interface_n',
                          'tractive_n', 'ed_n', 'air_n', 'grade_n',
                          'resistance_n', 'curve_resistance_n', 'brake_pressure',
                          'air_active', 'cyclic_braking', 'refill_s', 'safety_events'):
                if len(data[f'train{i}_{field}']) != n:
                    raise ValueError(f'missing or truncated train{i}_{field}')
    return {'valid': True, 'steps': n, 'endpoint_m': result['endpoint_m'],
            'eval_seed': result['args']['eval_seed']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', type=Path)
    args = parser.parse_args()
    print(json.dumps(validate(args.run_dir), indent=2))


if __name__ == '__main__':
    main()
