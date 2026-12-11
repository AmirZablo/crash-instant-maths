"""Result 6: P(M >= k t | M >= t) = 1/k (scale-free), except at the finish line."""
import pytest

from crash.maths.distribution import CrashDistribution
from crash.maths.regret import went_on


@pytest.fixture(scope="module")
def d():
    return CrashDistribution(97, 52, 4219500)


@pytest.mark.parametrize("t", [101, 200, 1000, 10000])
@pytest.mark.parametrize("k", [2, 10, 100])
def test_scale_free(d, t, k):
    if k * t <= d.cap:
        assert went_on(d, t, k) == pytest.approx(1 / k, rel=1e-9)


def test_finish_line_breaks_the_pattern(d):
    t = 3_000_000                                   # 30,000 m: twice as far is past the finish; finishing is t/C
    assert went_on(d, t, 2) == 0.0
    assert d.N(d.cap) / d.N(t) == pytest.approx(t / d.cap, rel=1e-9)
