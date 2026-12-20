import numpy as np
import pytest

from scripts.probes.paired_reward_collector import decision_sums


def test_decision_sums_includes_partial_last_window():
    x = np.arange(15).reshape(5, 3)
    assert np.array_equal(decision_sums(x, 2),
                          np.array([x[:2].sum(0), x[2:4].sum(0), x[4]]))


def test_decision_sums_rejects_invalid_interval():
    with pytest.raises(ValueError):
        decision_sums([1, 2], 0)
