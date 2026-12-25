"""ADR-141/142 probe-only helper tests (observation-only logging; no training)."""
from pathlib import Path

import numpy as np
import pytest
import torch

from src.trainer.decision_trace import DecisionTrace
from src.trainer.online_diag_probe import (
    compare_checkpoint_numerical_state,
    expected_source_checkpoint,
    validate_probe_entry,
)


class _Dyn:
    def __init__(self, pos, vel):
        self.pos = np.asarray(pos, dtype=float)
        self.vel = np.asarray(vel, dtype=float)


class _Train:
    def __init__(self, pos, vel):
        self.dynamics = _Dyn(pos, vel)


class _StubEnv:
    def __init__(self):
        self.trains = [
            _Train([4300.0, 4250.0], [16.5, 16.4]),
            _Train([2875.0, 2800.0], [16.4, 16.3]),
            _Train([1450.0, 1400.0], [16.3, 16.2]),
        ]
        self.record_ed_audit = True
        self.reward_term_log = True
        self.decompose = 'loco_ed_ab'
        self.ab_request_mode = 'continuous'

    def _gap_metrics(self):
        return 12.5, 128.0


def test_decision_trace_decision_position_arrays():
    env = _StubEnv()
    trace = DecisionTrace(env, seed=2)
    trace.record_decision(env, 0)
    trace.record_decision(env, 10)
    arr = trace.decision_arrays()
    assert arr['decision_head_position_m'].shape == (2, 3)
    assert arr['decision_speed_kmh'].shape == (2, 3)
    assert np.array_equal(arr['decision_raw_step_index'], [0, 10])
    assert arr['decision_gap_err_mean'].tolist() == [12.5, 12.5]
    assert arr['decision_gap_min_m'].tolist() == [128.0, 128.0]
    assert arr['decision_head_position_m'][0].tolist() == [4300.0, 2875.0, 1450.0]


def test_compare_checkpoint_ignores_metadata_but_detects_state(tmp_path):
    base = {
        'policy_state_dict': {'w': torch.tensor([1.0, 2.0])},
        'fast_chase': {'fast_policy_state_dict': {'w': torch.tensor([3.0])}},
        'metadata': {'done_ep': 21, 'name': 'a'},
    }
    p1 = tmp_path / 'a.pt'
    p2 = tmp_path / 'b.pt'
    torch.save(base, p1)
    other = {
        'policy_state_dict': {'w': torch.tensor([1.0, 2.0])},
        'fast_chase': {'fast_policy_state_dict': {'w': torch.tensor([3.0])}},
        'metadata': {'done_ep': 21, 'name': 'different-tag'},
    }
    torch.save(other, p2)
    assert compare_checkpoint_numerical_state(p1, p2) == []
    other['fast_chase']['fast_policy_state_dict']['w'] = torch.tensor([3.5])
    # numpy scalar equality (np.bool_) must count as equal
    other['fast_chase']['fast_policy_state_dict']['w'] = torch.tensor([3.0])
    other['scalar'] = np.float64(1.25)
    base['scalar'] = np.float64(1.25)
    torch.save(base, p1)
    torch.save(other, p2)
    assert compare_checkpoint_numerical_state(p1, p2) == []
    other['fast_chase']['fast_policy_state_dict']['w'] = torch.tensor([3.5])
    torch.save(other, p2)
    mism = compare_checkpoint_numerical_state(p1, p2)
    assert mism and 'fast_chase.fast_policy_state_dict.w' in mism[0]


def test_probe_entry_rejects_non_probe_root(tmp_path):
    class Cfg:
        probe_online_diag = True
        checkpoint_dir = str(tmp_path / 'dual_rate_e_pair_s2_20261225_014000' / 'F')
        results_dir = str(tmp_path / 'dual_rate_e_pair_s2_20261225_014000' / 'F' / 'results')
        figures_dir = str(tmp_path / 'dual_rate_e_pair_s2_20261225_014000' / 'F' / 'figures')
    with pytest.raises(ValueError, match='probe tag'):
        validate_probe_entry(Cfg())
