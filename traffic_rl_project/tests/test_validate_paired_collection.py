import json

import numpy as np
import pytest

from scripts.probes.validate_paired_collection import validate


def make_run(path):
    metadata = {'git_commit': 'x', 'solver_runtime': {'solver': 'production_newmark'}}
    result = {'metadata': metadata, 'args': {'eval_seed': 0}, 'smoke': False,
              'endpoint_m': 10, 'route_end_m': 10,
              'result': {'reward': 3., 'gap_err_mean_abs_m': 0.}}
    (path / 'result.json').write_text(json.dumps(result))
    (path / 'intervals.json').write_text(json.dumps({
        'step_count': 2, 'decision_interval': 2, 'decision_count': 1,
        'last_interval_steps': 2}))
    fields = {'reward': np.array([1., 2.]),
              'reward_term_names': np.array(['total']),
              'reward_terms': np.array([[1.], [2.]]),
              'decision_reward_terms': np.array([[3.]]),
              'gap_air': np.full((2, 2), 11.),
              'safe_gap_m': np.full((2, 2), 10.),
              'actions': np.zeros((2, 3, 2))}
    for i in range(3):
        for name in ('position_m', 'velocity_mps', 'coupler_interface_n',
                     'tractive_n', 'ed_n', 'air_n', 'grade_n', 'resistance_n',
                     'curve_resistance_n', 'brake_pressure', 'air_active',
                     'cyclic_braking', 'refill_s', 'safety_events'):
            fields[f'train{i}_{name}'] = np.full((2, 1), 10.)
    np.savez(path / 'trajectory.npz', **fields)


def test_valid_run(tmp_path):
    make_run(tmp_path)
    assert validate(tmp_path)['valid']


def test_interruption_marker_blocks_valid_files(tmp_path):
    make_run(tmp_path)
    (tmp_path / 'ABORTED_BY_INTERRUPTION.txt').write_text('interrupted')
    with pytest.raises(ValueError, match='interruption'):
        validate(tmp_path)


def test_partial_and_corrupt_runs_rejected(tmp_path):
    make_run(tmp_path)
    (tmp_path / 'intervals.json').write_text(json.dumps({
        'step_count': 2, 'decision_interval': 2, 'decision_count': 9,
        'last_interval_steps': 2}))
    with pytest.raises(ValueError, match='decision count'):
        validate(tmp_path)
