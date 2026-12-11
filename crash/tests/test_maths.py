"""Exact crash calculator: counting formulas against brute force and real IEEE arithmetic."""
from __future__ import annotations

import random
from fractions import Fraction

import numpy as np
import pytest

from crash.maths.config import load_config
from crash.maths.crashpoint import crash_exact, crash_float
from crash.maths.distribution import CrashDistribution, float_vs_exact, tail_exact, tail_float
from crash.maths.report import compute

B = 52
CAP = 4219500


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module", params=[95, 97, 99])
def dist(request):
    return CrashDistribution(request.param, B, CAP, "float")


@pytest.fixture(scope="module")
def dist_exact():
    return CrashDistribution(97, B, CAP, "exact")


# ---------------------------------------------------------------- small B: brute force over every k
@pytest.mark.parametrize("p", [95, 97, 99])
@pytest.mark.parametrize("mode,fn", [("float", crash_float), ("exact", crash_exact)])
def test_counts_equal_brute_force_small_space(p, mode, fn):
    bits, cap = 16, 5000
    brute = np.bincount([fn(k, p, bits, cap) for k in range(1 << bits)], minlength=cap + 1)[100:]
    d = CrashDistribution(p, bits, cap, mode)
    assert np.array_equal(d.counts(), brute)
    assert d.mean_cents() == Fraction(int((brute * np.arange(100, cap + 1)).sum()), 1 << bits)


# ---------------------------------------------------------------- B = 52: tail counts against IEEE at the boundary
def _boundary_ok(c, p, N):
    """k = 2**B - N must give M >= c and the next k must not (M is monotone in k)."""
    big = 1 << 40
    return crash_float((1 << B) - N, p, B, big) >= c > crash_float((1 << B) - N - 1, p, B, big)


@pytest.mark.parametrize("p", [95, 97, 99])
def test_float_tail_matches_ieee_at_random_cents(p):
    rng = random.Random(p)
    for c in rng.sample(range(101, CAP + 1), 3000) + [128, 256, 1024, 4096, 2 ** 20, 2 ** 22]:
        assert _boundary_ok(c, p, tail_float(c, p, B, CAP)), c


def test_every_disagreement_verified_with_ieee(dist):
    f = float_vs_exact(dist.p, B, CAP)
    assert f["k_values_that_differ"] == len(f["cents_where_differs"]) > 0
    for c in f["cents_where_differs"]:
        N = dist.N(c)
        assert _boundary_ok(c, dist.p, N)
        assert crash_exact((1 << B) - N, dist.p, B, CAP) == c - 1      # one cent higher under doubles


def test_vectorised_tails_equal_scalar_reference(dist, dist_exact):
    rng = random.Random(1)
    for c in rng.sample(range(101, CAP + 1), 2000) + [101, CAP]:
        assert dist.N(c) == tail_float(c, dist.p, B, CAP)
        assert dist_exact.N(c) == tail_exact(c, 97, B, CAP)


def test_float_and_exact_differ_by_at_most_one_k_per_cent(dist):
    e = CrashDistribution(dist.p, B, CAP, "exact")
    diff = dist.tail - e.tail
    assert diff.min() == 0 and diff.max() == 1


# ---------------------------------------------------------------- headline maths
def test_counts_sum_and_cap(dist):
    assert int(sum(dist.counts().tolist())) == 1 << B
    assert dist.N(CAP + 1) == 0 and dist.N(CAP) > 0


def test_bust_probability_is_one_minus_rho_over_101(dist):
    rho = Fraction(dist.p, 100)
    assert abs(dist.prob_bust(101) - (1 - rho / Fraction(101, 100))) < Fraction(1, 1 << B)


def test_exact_mapping_never_returns_more_than_rho(dist_exact):
    D = dist_exact.target_deficits()
    P = 97 << B
    assert np.array_equal(D, P % dist_exact.c[1:])               # rho - RTP = (P mod c) / (100 * 2**B)
    assert D.min() >= 0


def test_every_target_returns_rho_within_1e_11(dist):
    rho = Fraction(dist.p, 100)
    D = dist.target_deficits()
    assert np.abs(D).max() < 1e-11 * 100 * (1 << B)
    for c in (101, 200, 1000, CAP):
        assert abs(dist.rtp_target(c) - rho) < Fraction(1, 10 ** 11)


def test_bet_deficits_match_fractions(cfg, dist):
    rho = Fraction(dist.p, 100)
    rng = random.Random(2)
    for b in cfg.bets + cfg.study_bets:
        lim = cfg.target_limit(b)
        D = dist.bet_deficits(b, lim)
        for c in rng.sample(range(101, CAP + 1), 200) + [101, 105, 109, lim, CAP]:
            assert Fraction(int(D[c - 101]), 100 * b << B) == rho - dist.rtp_bet(b, c, lim)


def test_whole_unit_bets_lose_nothing_and_w_keeps_rho(cfg, dist):
    for b in (b for b in cfg.bets if b % 100 == 0):
        lim = cfg.target_limit(b)
        for c in (101, 150, 1000, lim, CAP):
            assert dist.rtp_bet(b, c, lim) == dist.rtp_target(min(c, lim))


def test_rounding_loss_bound(cfg, dist):
    """RTP >= RTP(target) - 0.99 cent * P(win) / bet: the floor loses less than a cent per win."""
    for b in cfg.bets + cfg.study_bets:
        lim = cfg.target_limit(b)
        for c in range(101, 1001):
            cc = min(c, lim)
            loss = dist.rtp_target(cc) - dist.rtp_bet(b, c, lim)
            assert 0 <= loss <= Fraction(99, 100) * dist.prob_at_least(cc) / b


def test_tenth_euro_bet_worst_case(dist):
    """0.10 at 1.09x pays 0.10 (0.109 floored): the return is P(M >= 1.09)."""
    assert dist.rtp_bet(10, 109) == dist.prob_at_least(109)


def test_report_checks_pass(cfg):
    for mode in ("float", "exact"):
        rep = compute(cfg, mode)
        assert all(rep["checks"].values()), rep["checks"]


def test_config_validation(cfg, tmp_path):
    with pytest.raises(ValueError):
        load_config(rtp=100)
    import json
    from crash.maths.config import DEFAULT_PATH
    raw = json.loads(DEFAULT_PATH.read_text())
    raw["bet_ladder_cents"] = [10, 100]
    (tmp_path / "c.json").write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="whole currency units"):
        load_config(tmp_path / "c.json")
    assert all(b % 100 == 0 for b in cfg.bets)
    assert cfg.target_limit(100) == CAP and cfg.target_limit(10000) == 42195
