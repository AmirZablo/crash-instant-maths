"""Streak bonus: renewal rate, optimal strategy, pricing, simulation."""
import math

import pytest

from crash.maths.streak import block_rate, expected_rounds, price, simulate_blocks


def test_renewal_formula():
    for p in (0.3, 0.48, 0.9):
        assert expected_rounds([p] * 10) == pytest.approx(1 / block_rate(p, 10), rel=1e-12)


def test_t0_every_round_is_optimal():
    p0 = 0.48
    base = expected_rounds([p0] * 10)
    for j in range(10):                                   # raising any single target (lower p) takes longer
        ps = [p0] * 10
        ps[j] = p0 * 2 / 3                                # 3x instead of 2x at position j
        assert expected_rounds(ps) > base


@pytest.mark.parametrize("s", [95, 97, 99])
def test_pricing_meets_the_setting(s):
    pr = price(s)
    assert pr["rtp_max"] <= s / 100 + 1e-12
    assert pr["rtp_max"] > s / 100 - 5e-6                 # B floored to 0.01 costs < 0.0005 points


def test_simulated_blocks_match_the_rate():
    pr = price(97)
    n = 5_000_000
    got, exp = simulate_blocks(96, n, seed=3), n / pr["rounds_per_block"]
    assert abs(got - exp) < 4 * math.sqrt(exp)
