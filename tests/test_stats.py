import math

import pytest

from sysreason.stats import (
    cluster_bootstrap_ci,
    holm,
    mcnemar_exact,
    mcnemar_from_pairs,
    mcnemar_power,
    wilson_interval,
)


def test_wilson_half():
    lo, hi = wilson_interval(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-4)
    assert hi == pytest.approx(0.7634, abs=1e-4)


def test_wilson_edges():
    lo, hi = wilson_interval(0, 20)
    assert lo == 0.0 and 0 < hi < 0.2
    with pytest.raises(ValueError):
        wilson_interval(3, 2)


def test_mcnemar_exact_known_value():
    # 2 * P(X <= 2), X ~ Bin(12, 0.5) = 2 * (1 + 12 + 66) / 4096
    assert mcnemar_exact(10, 2) == pytest.approx(158 / 4096)
    assert mcnemar_exact(2, 10) == pytest.approx(158 / 4096)


def test_mcnemar_no_disagreement():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(4, 4) == 1.0


def test_mcnemar_from_pairs():
    a = [True, True, True, False, False]
    b = [True, False, False, True, False]
    assert mcnemar_from_pairs(a, b)[:2] == (2, 1)
    with pytest.raises(ValueError):
        mcnemar_from_pairs([True], [True, False])


def test_holm():
    adj = holm([0.01, 0.04, 0.03])
    assert adj == pytest.approx([0.03, 0.06, 0.06])


def test_cluster_bootstrap_reproducible_and_brackets_mean():
    values = [1, 1, 0, 1, 0, 0, 1, 1, 1, 0] * 10
    clusters = [i // 7 for i in range(len(values))]
    est, lo, hi = cluster_bootstrap_ci(values, clusters, n_boot=500, seed=1)
    again = cluster_bootstrap_ci(values, clusters, n_boot=500, seed=1)
    assert (est, lo, hi) == again
    assert lo <= est <= hi
    assert est == pytest.approx(0.6)


def test_power_matches_plan_numbers():
    # Plan v2, section 6.9: 200 pairs, 10-point difference, ~20% of answers differ -> ~0.88
    assert mcnemar_power(200, 0.15, 0.05) == pytest.approx(0.88, abs=0.01)
    assert mcnemar_power(120, 0.15, 0.05) == pytest.approx(0.63, abs=0.01)


def test_wilson_width_for_plan():
    # Any single score on 1,400 items, worst case p = 0.5
    lo, hi = wilson_interval(700, 1400)
    assert (hi - lo) / 2 < 0.03
    # A per-test-type score on 200 items is within about +/-7 points
    lo, hi = wilson_interval(100, 200)
    assert math.isclose((hi - lo) / 2, 0.069, abs_tol=0.002)


def test_binom_test_greater():
    from sysreason.stats import binom_test_greater
    assert abs(binom_test_greater(8, 10) - 56 / 1024) < 1e-12      # P(X>=8), n=10, p=.5
    assert binom_test_greater(0, 5) == 1.0
