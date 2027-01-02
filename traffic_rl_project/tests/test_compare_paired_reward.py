import json

import numpy as np
import pytest

from scripts.probes.compare_paired_reward import (
    check_log, check_perf_receipt, segment_stats, window_stats,
)


def test_performance_verification_needs_a_bound_full_receipt(tmp_path):
    log = ('[2026-12-15] START bc_e0 new code\n实际 [67.74, 67.74, 67.74] km/h\n'
           '[2026-12-15] collector done\n[2026-12-15] validate done\n'
           '[2026-12-15] bitwise compare done\n[2026-12-15] DONE\n')
    proof = {'new_dir': str(tmp_path), 'bitwise_equal': True, 'arrays': {'gap': {'equal': True}}}
    (tmp_path / 'VERIFY_DONE.txt').touch()
    record = tmp_path / 'bitwise_compare.json'
    record.write_text(json.dumps(proof))
    assert check_perf_receipt(tmp_path, log, 67.739) == [67.74] * 3
    with pytest.raises(ValueError, match='incomplete'):
        check_perf_receipt(tmp_path, log.replace('validate done', 'failed'), 67.739)
    for edit in ({'bitwise_equal': False}, {'new_dir': str(tmp_path / 'other')}):
        record.write_text(json.dumps({**proof, **edit}))
        with pytest.raises(ValueError, match='invalid BC'):
            check_perf_receipt(tmp_path, log, 67.739)


def test_receipt_is_bound_to_one_run_even_if_done_exists():
    start = '[time] ARM bc e0 start\n[起点] 实际 [67.74, 67.74, 67.74] km/h\n'
    end = ('[time] ARM bc e0 collector_rc=0\n[time] ARM bc e0 validate_rc=0\n'
           '[time] ARM bc e0 end\n[time] DONE\n')
    log = start + end
    assert check_log(log, 'bc', 0, 67.739) == [67.74] * 3
    for bad in (log + log, log.replace('validate_rc=0', 'validate_rc=1'),
                log.replace('67.74]', '60.00]'), log.replace('e0 start', 'e1 start')):
        with pytest.raises(ValueError):
            check_log(bad, 'bc', 0, 67.739)


def test_window_swap_preserves_sum_but_invalidates_decision_alignment():
    terms = np.arange(5)[:, None]
    windows = np.array([[1], [5], [4]])
    stats = window_stats(terms, windows, ['total'], 2)
    assert stats['p10_p50_p90']['total'][1] == 3
    assert stats['partial_steps'] == 1
    with pytest.raises(ValueError, match='decision windows'):
        window_stats(terms, windows[::-1], ['total'], 2)


def test_segment_keeps_actual_gaps_when_targets_are_missing():
    position = np.array([4301, 10000, 20000, 30000, 35000, 40000, 49601])
    gap = np.full((7, 2), 200.)
    gap[4, 1] = 500.
    signed = np.full((7, 2), 150.)
    signed[4, 1] = np.nan
    rows = segment_stats(position, gap, signed, np.ones(7), np.ones((7, 1)), ['total'], 150)
    assert sum(r['steps'] for r in rows) == 7
    tail = rows[3]['pairs'][1]
    assert tail['gap_all_m'] == 350.
    assert tail['target_valid_m'] == 50.
    assert tail['above_efficiency_cutoff_steps'] == tail['valid_steps'] == 1
