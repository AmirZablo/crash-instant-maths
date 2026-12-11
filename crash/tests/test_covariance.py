"""Result 2: Brownian covariance of crash payoffs and the operator's crossover lam*."""
from __future__ import annotations

import math

import numpy as np
import pytest

from crash.maths.config import load_config
from crash.maths.covariance import corr_exact, cov_brownian, cov_exact, crossover, from_histogram
from crash.maths.distribution import CrashDistribution
from crash.maths.exposure import poisson_moments
from crash.maths.population import player_types


@pytest.fixture(scope="module")
def d():
    return CrashDistribution(97, 52, 4219500)


def test_covariance_equals_direct_sum_over_the_distribution(d):
    pr = d.counts().astype(np.float64) / d.space
    m = d.c
    for s, t in [(101, 150), (200, 1000), (500, 4219500), (300, 300)]:
        xs = np.where(m >= s, s / 100, 0.0)
        xt = np.where(m >= t, t / 100, 0.0)
        direct = float((pr * xs * xt).sum() - (pr * xs).sum() * (pr * xt).sum())
        assert cov_exact(d, s, t) == pytest.approx(direct, rel=1e-9, abs=1e-12)


def test_brownian_kernel_and_correlation(d):
    for s, t in [(150, 200), (200, 10000), (1000, 4219500)]:
        assert cov_exact(d, s, t) == pytest.approx(cov_brownian(0.97, s / 100, t / 100), abs=1e-9)
        lo, hi = min(s, t) / 100, max(s, t) / 100
        assert corr_exact(d, s, t) == pytest.approx(math.sqrt((lo - 0.97) / (hi - 0.97)), abs=1e-9)


def test_crossover_is_where_the_common_shock_is_half(d):
    ty = player_types(load_config())
    lam_star = crossover(ty, d)["lambda_star"]
    assert poisson_moments(ty, lam_star, d).common_share == pytest.approx(0.5, abs=1e-9)
    assert 5 < lam_star < 200


def test_histogram_estimator_on_a_multinomial_sample(d):
    """The delta-method standard error is right: z-scores over repeated samples have sd ~ 1."""
    rng = np.random.default_rng(2)
    pr = d.counts().astype(np.float64) / d.space
    edges = [100, 200, 1000, d.cap + 1]                  # only three cells matter for (2x, 10x)
    cell = np.array([pr[a - 100:b - 100].sum() for a, b in zip(edges[:-1], edges[1:])])
    zs = []
    for _ in range(400):
        k = rng.multinomial(200_000, cell)
        counts = np.zeros(len(pr))
        counts[0], counts[200 - 100], counts[1000 - 100] = k
        c, se = from_histogram(counts, 200, 1000)
        zs.append((c - cov_exact(d, 200, 1000)) / se)
    assert abs(np.mean(zs)) < 0.25 and 0.85 < np.std(zs) < 1.15
