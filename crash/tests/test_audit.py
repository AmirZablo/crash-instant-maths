"""RTP audit from bust counts: closed forms, exact tests, and an end-to-end check through the crash formula."""
from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.stats import binom

from crash.maths.audit import (accuracy, bust_prob, conditional_kl, fisher_info, posterior,
                               target_info, rounds_to_tell)

PS = [95, 96, 97, 98, 99]


@pytest.fixture(scope="module")
def q():
    return {p: bust_prob(p) for p in PS}


def test_bust_prob_is_one_minus_p_over_101(q):
    for p in PS:
        assert q[p] == pytest.approx(1 - p / 101, abs=1e-15)


def test_fisher_information_closed_form():
    """I(rho) = (dq/drho)^2 / (q(1-q)) with q = 1 - rho/1.01, which equals 1/(rho(1.01 - rho))."""
    for rho in (0.95, 0.97, 0.99):
        qq = 1 - rho / 1.01
        assert fisher_info(rho) == pytest.approx((1 / 1.01) ** 2 / (qq * (1 - qq)), rel=1e-12)
        assert target_info(rho, 1.01) == pytest.approx(fisher_info(rho), rel=1e-12)   # 1.01x target = no-bust


def test_busts_are_sufficient():
    """What a non-bust crash point adds is ~1e-15 nats per round: twelve orders below the bust count."""
    assert conditional_kl(97, 96) < 1e-13


def test_pairwise_test_is_exact_and_minimal(q):
    n = rounds_to_tell(q[97], q[96])
    k = next(k for k in range(n + 1) if binom.sf(k - 1, n, q[97]) <= 0.05)
    assert binom.cdf(k - 1, n, q[96]) <= 0.05
    assert 4000 < n < 6000


def test_accuracy_matches_simulation_through_the_crash_formula(q):
    """Simulate whole crash histories with the spec's double formula, classify each by maximum
    likelihood on its bust count, and compare the hit rate with the exact accuracy."""
    order = sorted(PS, reverse=True)
    qs = [q[p] for p in order]
    n, histories = 5000, 400
    rng = np.random.default_rng(11)
    acc = dict(zip(order, accuracy(n, qs)))
    for p in (97, 99):
        hits = 0
        for _ in range(histories):
            k = rng.integers(0, 1 << 52, size=n, dtype=np.int64)
            m = np.floor(p / (1.0 - k / float(1 << 52)))                # the spec formula, vectorised
            busts = int((m < 101).sum())
            post = posterior(busts, n, qs)
            hits += order[int(np.argmax(post))] == p
        se = math.sqrt(acc[p] * (1 - acc[p]) / histories)
        assert abs(hits / histories - acc[p]) < 4 * se + 1e-9


def test_posterior_concentrates(q):
    order = sorted(PS, reverse=True)
    qs = [q[p] for p in order]
    n = 20000
    post = posterior(round(n * q[97]), n, qs)
    assert post[order.index(97)] > 0.99 and abs(sum(post) - 1) < 1e-12
