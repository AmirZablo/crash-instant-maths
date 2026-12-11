from fractions import Fraction
from itertools import permutations
from math import comb

import numpy as np
import pytest
from scipy import stats

from mines.fair.board import commitment, traps, uniform, verify, words
from mines.maths.game import (cell_rtp, journal_price, k_max, load_config, medal_step, mirror, multiplier,
                              next_safe, payout, shown, survival)

CFG = load_config()


def test_multiplier_is_rho_over_survival_and_win_chance_is_rho_over_x():
    for m in range(1, 25):
        for k in range(1, 26 - m):
            x = multiplier(97, m, k)
            assert x * survival(m, k) == Fraction(97, 100)


def test_survival_is_the_product_of_next_step_chances():
    for m in (1, 5, 13, 24):
        prod = Fraction(1)
        for k in range(25 - m):
            prod *= next_safe(m, k)
            assert prod == survival(m, k + 1)


def test_symmetry_m_mines_k_steps_equals_k_mines_m_steps():
    for m in range(1, 25):
        for k in range(1, 26 - m):
            assert multiplier(97, m, k) == multiplier(97, k, m)
            assert mirror(m, k) in (None, (k, m))
    assert shown(multiplier(97, 3, 10)) == shown(multiplier(97, 10, 3)) == 490


def test_every_stopping_rule_pays_rho_on_a_small_board():
    # exhaustive over boards: n = 6 stones, m = 2 traps, an adaptive rule that stops on a coin flip
    # decided by the stones seen so far (any rule depending on the past); exact payout, no rounding
    n, m, p = 6, 2, 97
    total, boards = Fraction(0), 0
    for perm in set(permutations([1] * m + [0] * (n - m))):
        boards += 1
        k = 0
        for k_ in range(n - m):
            if perm[k_]:                      # stepped on a trap
                k = None
                break
            k = k_ + 1
            if (k * 7 + sum(perm[:k_ + 1])) % 3 == 0:   # an arbitrary rule of the past
                break
        if k:
            total += multiplier(p, m, k, n)
    assert total / boards == Fraction(p, 100)


def test_floor_to_the_cent_never_pays_more_and_costs_at_most_a_cent():
    for b in CFG.bets:
        for m in (1, 2, 7, 24):
            for k in range(1, 26 - m):
                x = multiplier(96, m, k)
                assert 0 <= b * x - payout(b, x) < 1
                assert cell_rtp(b, 96, m, k) <= Fraction(96, 100)


def test_max_win_forces_the_cash_out_before_W_is_passed():
    W = CFG.max_win
    for b in CFG.bets:
        for m in range(1, 25):
            k = k_max(b, 96, m, W)
            assert k >= 1                                          # one step always fits
            assert payout(b, multiplier(96, m, k)) <= W
            if k < 25 - m:
                assert payout(b, multiplier(96, m, k + 1)) > W


def test_journal_price():
    jp = journal_price(CFG)
    assert jp.p_game == 96 == CFG.p_game
    assert float(jp.B) == pytest.approx(12.096, abs=1e-3)
    for m, k in jp.steps.items():
        assert shown(multiplier(96, m, k)) >= 2000
        assert k == 1 or shown(multiplier(96, m, k - 1)) < 2000
    assert jp.steps[24] == 1                      # the relic step


def test_journal_price_by_simulation():
    # cheapest play: in each chamber aim straight for k*; count bets until all 24 medals
    rng = np.random.default_rng(1)
    jp = journal_price(CFG)
    q = np.array([float(survival(m, k)) for m, k in jp.steps.items()])
    n = 4000
    bets = sum(rng.geometric(qi, n) for qi in q)
    se = bets.std() / np.sqrt(n)
    assert abs(bets.mean() - float(jp.bets)) < 4 * se


def test_uniform_is_exactly_unbiased_by_counting():
    # with 8-bit words instead of 32 the same rejection rule must give exact equal counts
    for n in range(1, 26):
        threshold = 256 % n
        counts = np.zeros(n, int)
        for w in range(256):
            prod = w * n
            if (prod & 0xFF) >= threshold:
                counts[prod >> 8] += 1
        assert len(set(counts)) == 1


def test_board_is_reproducible_and_verifiable():
    t = traps("server-seed", "client", 7, 5)
    assert t == traps("server-seed", "client", 7, 5) and len(set(t)) == 5
    assert traps("server-seed", "client", 8, 5) != t
    assert verify("server-seed", commitment("server-seed"), "client", 7, 5, t)
    assert not verify("server-seed", commitment("other"), "client", 7, 5, t)


def test_trap_positions_are_uniform():
    counts = np.zeros(25, int)
    N = 20000
    for nonce in range(N):
        for s in traps("seed", "c", nonce, 3):
            counts[s] += 1
    assert stats.chisquare(counts).pvalue > 1e-3


def test_cpp_simulator_matches_the_python_board_exactly(tmp_path):
    import json
    import subprocess
    from pathlib import Path
    exe = Path(__file__).resolve().parent.parent / "sim" / "mines_sim"
    if not exe.exists():
        pytest.skip("build mines/sim first (make)")
    R = 2400
    subprocess.run([str(exe), "--rounds", str(R), "--seed", "s3", "--client", "c9", "--out", str(tmp_path / "t")],
                   check=True, capture_output=True)
    got = json.loads((tmp_path / "t.json").read_text())["counts"]
    for m in range(1, 25):
        want = [0] * (26 - m)
        for r in range(m - 1, R, 24):
            want[min(traps("s3", "c9", r, m))] += 1
        assert got[str(m)] == want


def test_exposure_bankroll_does_not_depend_on_traffic():
    import math
    from mines.maths.exposure import bet_mix, lundberg_bankroll, moments, report
    x = bet_mix(CFG)
    assert x.w.sum() == pytest.approx(1)
    stake, mu, var = moments(x)
    assert 0 < mu / stake < 1 - 0.95                       # the hold is below 5 points
    g = math.log(100) / lundberg_bankroll(x)
    assert float((x.w * (x.p * np.exp(-g * (x.bet - x.pay)) + (1 - x.p) * np.exp(-g * x.bet))).sum()) == pytest.approx(1, abs=1e-12)
    r = report(CFG)
    assert len({s["bankroll_ruin_1pct_eur"] for s in r["sizes"].values()}) == 1


def test_math_spec_builds_and_quotes_the_code():
    from mines.spec.build_spec import build
    text = build()
    assert "B = 12.10×" in text and "4,992,288.00×" in text and "## 10. Test vectors" in text
