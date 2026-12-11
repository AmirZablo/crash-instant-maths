"""Exposure maths: exact round distributions, closed-form moments, Lundberg coefficient."""
from __future__ import annotations

import math

import numpy as np
import pytest

from crash.maths.config import load_config
from crash.maths.distribution import CrashDistribution
from crash.maths.exposure import (_Segments, lundberg_gamma, poisson_moments, round_exposure,
                                  tail_prob)
from crash.maths.population import PlayerTypes, player_types, sample_population


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def d(cfg):
    return CrashDistribution(cfg.p, 52, cfg.cap)


@pytest.fixture(scope="module")
def types(cfg):
    return player_types(cfg)


def brute_payout(b, t, R, cap):
    """Payout for EVERY crash point c = 100..cap, straight from the rules (no shortcuts):
    potential payout P(m) on the whole grid, m_R = largest m with P(m) <= R."""
    m = np.arange(100, cap + 1, dtype=np.int64)
    paid = np.zeros(len(m), dtype=np.int64)
    pot = np.zeros(len(m), dtype=np.int64)
    for bi, ti in zip(b.tolist(), t.tolist()):
        won = m >= ti
        paid += np.where(won, bi * ti // 100, 0)
        pot += np.where(won, bi * ti // 100, bi * m // 100)
    if R is None or pot[-1] <= R:
        return paid
    m_r = int(m[pot <= R][-1]) if (pot <= R).any() else 100
    forced = int(pot[m_r - 100])
    return np.where(m >= m_r, forced, paid)


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("R", [None, 20_000_00, 60_000_00])
def test_round_exposure_equals_brute_force(cfg, d, types, seed, R):
    rng = np.random.default_rng(seed)
    b, t = sample_population(types, 12, rng)
    t = np.where(rng.random(len(t)) < 0.3, rng.choice([2000, 50000, 4219500], len(t)), t)  # some long targets
    t = np.minimum(t, [cfg.target_limit(int(x)) for x in b])
    ex = round_exposure(b, t, R, d)
    pay = brute_payout(b, t, R, cfg.cap)
    counts = d.counts().astype(np.float64) / d.space
    for v, p in zip(ex.values.tolist(), ex.probs.tolist()):
        assert p == pytest.approx(counts[pay == v].sum(), abs=1e-15)
    assert ex.probs.sum() == pytest.approx(1, abs=1e-12)
    if R is not None:
        assert ex.max_payout <= max(R, ex.stake)


@pytest.mark.parametrize("R", [None, 30_000_000, 150_000_000])
def test_forced_cash_out_keeps_rtp(cfg, d, types, R):
    """R is a stopping rule: the round's return stays rho (to the 1e-11 of the hash grid)."""
    rng = np.random.default_rng(7)
    for _ in range(20):
        b, t = sample_population(types, 500, rng)
        ex = round_exposure(b, t, R, d)
        assert ex.mean_payout / ex.stake == pytest.approx(cfg.p / 100, abs=1e-10)


def test_poisson_moments_match_population_monte_carlo(d, types):
    """Var[Z] = E_pop[Var(Z | pop)] + Var_pop(E[Z | pop]), each population exact."""
    lam, n = 50, 4000
    rng = np.random.default_rng(3)
    means, varis = np.empty(n), np.empty(n)
    for i in range(n):
        b, t = sample_population(types, lam, rng)
        ex = round_exposure(b, t, None, d)
        z = (ex.stake - ex.values) / 100.0
        means[i] = (z * ex.probs).sum()
        varis[i] = (z * z * ex.probs).sum() - means[i] ** 2
    pm = poisson_moments(types, lam, d)
    total_var = varis.mean() + means.var()
    assert means.mean() == pytest.approx(pm.mean_profit, abs=4 * means.std() / math.sqrt(n))
    assert total_var == pytest.approx(pm.sd ** 2, rel=0.08)


def test_lundberg_single_type_closed_form(d):
    """One type (bet 1, target t): E[e^{-gZ}] = (1-P) e^{lam(e^{-g}-1)} + P e^{lam(e^{g(t-1)}-1)}."""
    ty = PlayerTypes(np.array([100]), np.array([200]), np.array([1.0]))
    seg = _Segments(ty, d)
    P = float(tail_prob(d, np.array([200]))[0])
    for lam in (1.0, 20.0):
        for g in (0.01, 0.1, 0.3):
            want = math.log((1 - P) * math.exp(lam * (math.exp(-g) - 1)) + P * math.exp(lam * (math.exp(g) - 1)))
            assert seg.log_mgf(g, lam) == pytest.approx(want, rel=1e-12, abs=1e-14)
    g = lundberg_gamma(ty, 20.0, d)
    assert abs(seg.log_mgf(g, 20.0)) < 1e-12


def test_lundberg_root_and_slope(types, d):
    lam = 50
    seg = _Segments(types, d)
    assert abs(seg.log_mgf(0.0, lam)) < 1e-12
    h = 1e-9
    slope = (seg.log_mgf(h, lam) - seg.log_mgf(-h, lam)) / (2 * h)
    assert slope == pytest.approx(-poisson_moments(types, lam, d).mean_profit, rel=1e-4)
    g = lundberg_gamma(types, lam, d)
    assert g > 0 and abs(seg.log_mgf(g, lam)) < 1e-10


def test_cpp_exposure_sim_matches_exact(cfg, d, types, tmp_path):
    """exposure_sim with a low R (frequent triggers): trigger rate and RTP agree with the exact model."""
    import json
    import shutil
    import subprocess
    from pathlib import Path

    from crash.maths.exposure import r_scan
    from crash.sim.exposure_verify import write_types
    if shutil.which("make") is None:
        pytest.skip("no C++ toolchain")
    sim_dir = Path(__file__).resolve().parent.parent / "sim"
    subprocess.run(["make", "-s", "exposure_sim"], cwd=sim_dir, check=True)
    tf = tmp_path / "types.bin"
    write_types(types, tf)
    lam, R = 50, 1_000_000                                   # EUR 10,000
    out = tmp_path / "e"
    subprocess.run([str(sim_dir / "exposure_sim"), "--types", str(tf), "--lambda", str(lam), "--R", str(R),
                    "--paths", "8", "--days", "6", "--rounds-per-day", "3185", "--threads", "4",
                    "--out", str(out)], check=True, capture_output=True)
    meta = json.loads(Path(f"{out}.json").read_text())
    n = meta["rounds"]
    p_trig = r_scan(types, lam, d, [R], 3000, seed=5)[R]["p_trigger"]
    expected = p_trig * n
    assert abs(meta["triggers"] - expected) < 5 * math.sqrt(expected) + 3
    pm = poisson_moments(types, lam, d)
    z = ((meta["stake_eur"] - meta["payout_eur"]) / n - pm.mean_profit) / (pm.sd / math.sqrt(n))
    assert abs(z) < 5


def test_r_calculator(d, types):
    from crash.maths.exposure import calibrate_R, nice_ceil, trigger_rate
    from crash.maths.population import sample_population
    assert [nice_ceil(x) for x in (1, 1.1, 2.4, 7.6, 225_174, 1_437_313)] == [1, 1.25, 2.5, 10, 250_000, 1_500_000]
    rate = 1e-4
    cal = calibrate_R(types, 50, d, rate, n_pop=300, seed=4)
    rng = np.random.default_rng(4)
    pops = [sample_population(types, 50, rng) for _ in range(300)]       # the same populations
    m, s = trigger_rate(pops, int(round(cal.R_eur * 100)), d)
    assert m + 2 * s <= rate                                                # R meets the rate...
    m2, s2 = trigger_rate(pops, int(round(cal.R_eur * 100)) - 200, d)
    assert m2 + 2 * s2 > rate                                               # ...and is the smallest that does
    assert cal.R_nice_eur >= cal.R_eur and cal.p_trigger_at_nice <= m + 1e-15
