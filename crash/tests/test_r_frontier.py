"""Result 4: R keeps the RTP, caps the worst loss, and barely moves the ruin bankroll."""
from __future__ import annotations

import math

import numpy as np
import pytest

from crash.maths.config import load_config
from crash.maths.distribution import CrashDistribution
from crash.maths.exposure import lundberg_gamma, poisson_moments
from crash.maths.population import player_types
from crash.maths.r_frontier import frontier, loss_var_es


@pytest.fixture(scope="module")
def setup():
    cfg = load_config()
    d = CrashDistribution(cfg.p, cfg.bits, cfg.cap)
    return cfg, d, player_types(cfg)


@pytest.fixture(scope="module")
def rows(setup):
    cfg, d, ty = setup
    return frontier(ty, 500, d, n_pop=150, seed=3, R_values=[2_500_000, 5_000_000, 10_000_000, None])


def test_rtp_unchanged_by_R(rows):
    for r in rows:
        assert r["rtp"] == pytest.approx(0.97, abs=1e-10)


def test_worst_loss_capped_and_bankroll_monotone(rows):
    for r in rows[:-1]:
        assert r["worst_loss_eur"] <= r["R_eur"]
    b = [r["bankroll_0p1pct_eur"] for r in rows]
    assert all(x <= y + 1e-6 for x, y in zip(b, b[1:]))        # a higher R never needs less bankroll


def test_pooled_gamma_matches_closed_form_without_R(setup, rows):
    cfg, d, ty = setup
    assert rows[-1]["gamma"] == pytest.approx(lundberg_gamma(ty, 500, d), rel=0.05)


def test_var_es_on_a_simple_distribution():
    z = np.array([-10.0, -1.0, 2.0])                          # profits, sorted
    w = np.array([0.0005, 0.0995, 0.9])
    v, e = loss_var_es(z, w, 0.999)
    assert v == 1.0 and e == pytest.approx((0.0005 * 10 + 0.0005 * 1) / 0.001)


def test_bankroll_grows_with_players_unlike_independent_games(setup):
    """Crash: bankroll ~ linear in players per round. Independent (slot-like): constant."""
    cfg, d, ty = setup
    b = {lam: math.log(100) / lundberg_gamma(ty, lam, d) for lam in (500, 5000)}
    assert 8 < b[5000] / b[500] < 11
    ind = []
    for lam in (500, 5000):
        pm = poisson_moments(ty, lam, d)
        ind.append(pm.var_independent / pm.mean_profit)
    assert ind[0] == pytest.approx(ind[1], rel=1e-12)
