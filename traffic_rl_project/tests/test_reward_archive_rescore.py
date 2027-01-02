"""Unit checks for fixed-trajectory diagnostic reward arithmetic."""
import numpy as np
import pytest

from scripts.probes.reward_archive_rescore import candidate_scores


def test_candidate_scores_preserve_unmodified_components():
    scores = candidate_scores(
        reward=10, speed_sum=-4, eff_sum=3,
        error=np.array([[-5.0, 15.0]]),
        safe_gap=np.array([[100.0, 100.0]]),
        actual_gap=np.array([[105.0, 125.0]]),
        gap_weight=3, gap_scale=150,
    )
    assert scores['original'] == 10
    assert scores['no_reference'] == 14
    assert scores['ramp'] == 11.5
    assert scores['no_reference_ramp'] == 15.5
    assert scores['l1'] == pytest.approx(6.6)
    assert scores['no_reference_l1'] == pytest.approx(10.6)


def test_rejects_nonpositive_scale_or_safety_distance():
    with pytest.raises(ValueError):
        candidate_scores(1, 1, 1, np.array([0]), np.array([0]),
                         np.array([0]), 3, 150)
    with pytest.raises(ValueError):
        candidate_scores(1, 1, 1, np.array([0]), np.array([1]),
                         np.array([1]), 3, 0)
