"""Exposure with the training block on: the bonus enters the moments and the Lundberg MGF exactly."""
from dataclasses import replace

import numpy as np
import pytest

from crash.maths.config import load_config
from crash.maths.exposure import _Segments, lundberg_gamma, poisson_moments
from crash.maths.population import player_types
from crash.maths.streak import game_model, population_rtp

CFG = load_config()


@pytest.fixture(scope="module")
def model():
    return game_model(CFG, block=True)


def test_base_game_runs_one_point_lower(model):
    d, ty = model
    assert d.p == 96 and ty.bonus is not None
    assert (ty.bonus_p[ty.target < 200] == 0).all() and (ty.bonus_p[ty.target >= 200] > 0).all()


def test_population_rtp_matches_the_streak_pricing(model):
    d, ty = model
    pm = poisson_moments(ty, 500, d)
    assert 1 - pm.mean_profit / pm.mean_stake == pytest.approx(population_rtp(player_types(CFG), 97), abs=1e-9)


def test_zero_bonus_changes_nothing(model):
    d, ty = model
    off = replace(ty, bonus=np.zeros_like(ty.bonus), bonus_p=np.zeros_like(ty.bonus_p))
    plain = replace(ty, bonus=None, bonus_p=None)
    a, b = poisson_moments(off, 500, d), poisson_moments(plain, 500, d)
    assert a.sd == pytest.approx(b.sd) and a.mean_profit == pytest.approx(b.mean_profit)
    assert lundberg_gamma(off, 500, d) == pytest.approx(lundberg_gamma(plain, 500, d), rel=1e-9)


def test_mgf_is_consistent_with_the_moments(model):
    """d/dgamma log E[exp(-gamma Z)] at 0 = -E[Z]; second derivative = Var Z."""
    d, ty = model
    seg, lam = _Segments(ty, d), 50
    pm = poisson_moments(ty, lam, d)
    h = 1e-7                                       # small: one payout can reach EUR 42,195
    fm, f0, fp = seg.log_mgf(-h, lam), seg.log_mgf(0.0, lam), seg.log_mgf(h, lam)
    assert f0 == pytest.approx(0.0, abs=1e-12)
    assert (fp - fm) / (2 * h) == pytest.approx(-pm.mean_profit, rel=1e-4)
    assert (fp - 2 * f0 + fm) / h ** 2 == pytest.approx(pm.sd ** 2, rel=1e-3)
