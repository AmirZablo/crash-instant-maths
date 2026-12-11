"""Result 5: server-time cash-out keeps rho for any lag; client timestamps invite a last-look attack."""
from __future__ import annotations

from fractions import Fraction

import pytest

from crash.maths.distribution import CrashDistribution
from crash.maths.latency import attack_rtp, honest_latency_rtp


@pytest.fixture(scope="module")
def d():
    return CrashDistribution(97, 52, 4219500)


@pytest.mark.parametrize("delay", [0.0, 0.05, 0.3, 1.0])
@pytest.mark.parametrize("target", [101, 200, 1000])
def test_lag_costs_nothing_under_server_time(d, delay, target):
    assert abs(honest_latency_rtp(d, target, delay, 0.06) - Fraction(97, 100)) < Fraction(1, 10 ** 10)


def test_last_look_attack_rtp(d):
    a = attack_rtp(d)
    # = E[M] - 1.00 x P(M = 1.00) - 0.01 x P(M >= 1.01) - 1.01 x P(M = 1.01): check against the mean
    p100 = Fraction(d.N(100) - d.N(101), d.space)
    p101 = Fraction(d.N(101) - d.N(102), d.space)
    want = d.mean_cents() / 100 - p100 - Fraction(1, 100) * d.prob_at_least(101) - Fraction(100, 100) * p101
    assert a == want
    assert 10 < float(a) < 12                               # ~1,130% RTP for the attacker
    assert float(attack_rtp(d, bet_limit=42195)) < float(a)  # W at a EUR 100 bet limits it, still > 1
