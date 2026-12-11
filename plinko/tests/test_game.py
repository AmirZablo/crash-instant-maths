from fractions import Fraction
from math import comb

import pytest

from plinko.maths.game import (RISKS, balls_per_fill, build_table, honey_rates, honey_value, jar_of,
                               jar_payout_bound, load_config, max_bet, monotone, rtp, stats)

CFG = load_config()
ROWS = range(CFG.rows[0], CFG.rows[1] + 1)


@pytest.mark.parametrize("p", [94, 95, 96, 97, 98, 99])
def test_every_table_is_exact_symmetric_monotone(p):
    for n in ROWS:
        for r in RISKS:
            t = build_table(n, r, p)
            assert len(t) == n + 1
            assert rtp(t) == Fraction(p, 100)
            assert sum(comb(n, k) * m for k, m in enumerate(t)) == p * 2 ** n
            assert t == t[::-1] and monotone(t)
            assert min(t) >= CFG.risk(r)[0]          # the floor is a hard minimum


def test_risk_levels_are_ordered_by_volatility():
    for n in ROWS:
        sd = [stats(build_table(n, r, CFG.p_game))["sd"] for r in RISKS]
        assert sd[0] < sd[1] < sd[2]
        tops = [max(build_table(n, r, CFG.p_game)) for r in RISKS]
        assert tops[0] < tops[1] < tops[2]


def test_volatility_target_at_16_rows():
    for r, _, sd16 in CFG.risks:
        assert stats(build_table(16, r, CFG.p_game))["sd"] == pytest.approx(sd16, rel=0.03)


def test_max_bet_keeps_top_payout_under_w():
    for n in ROWS:
        for r in RISKS:
            t = build_table(n, r, CFG.p_game)
            b = max_bet(CFG, t)
            assert b * max(t) // 100 <= CFG.max_win
            nxt = [x for x in CFG.bets if x > b]
            assert not nxt or nxt[0] * max(t) // 100 > CFG.max_win


def test_honey_is_worth_exactly_the_budget_at_every_row_count():
    for n in ROWS:
        assert honey_value(CFG, n) == Fraction(CFG.honey_budget, 100)
        jars = {jar_of(CFG, n, k) for k in range(n + 1)}
        assert jars == {"royal", "gold", "wildflower"}
        h = honey_rates(CFG, n)
        assert h == h[::-1]


def test_jar_payout_fits_under_w_and_fills_are_regular():
    assert jar_payout_bound(CFG) * CFG.bets[-1] <= CFG.max_win
    for n in ROWS:
        for v in balls_per_fill(CFG, n).values():
            assert v == pytest.approx(3 * CFG.fill_units / (CFG.honey_budget / 100))


def test_honey_is_strategy_free_by_linearity():
    # any mix of row counts and bets: expected honey = budget * total stake
    plan = [(8, 100), (16, 10000), (12, 500), (16, 100)]
    exp_honey = sum(b * sum(Fraction(comb(n, k), 2 ** n) * h for k, h in enumerate(honey_rates(CFG, n)))
                    for n, b in plan)
    assert exp_honey == Fraction(CFG.honey_budget, 100) * sum(b for _, b in plan)


# ---------------------------------------------------------------- provably fair path
from plinko.fair.path import bucket, commitment, path, verify  # noqa: E402


def test_path_is_the_digest_bits_msb_first():
    import hashlib
    import hmac
    mac = hmac.new(b"s", b"c:7:0", hashlib.sha256).digest()
    bits = path("s", "c", 7, 16)
    assert bits == [int(b) for b in f"{mac[0]:08b}{mac[1]:08b}"]
    assert bucket("s", "c", 7, 16) == sum(bits)
    assert path("s", "c", 7, 8) == bits[:8]          # rows share the prefix


def test_verify_and_landing_law():
    seed = "hive test"
    assert verify(seed, commitment(seed), "bee", 3, 12, bucket(seed, "bee", 3, 12))
    assert not verify(seed + "x", commitment(seed), "bee", 3, 12, bucket(seed, "bee", 3, 12))
    # 20,000 balls at 8 rows against Binomial(8, 1/2): chi-square with 8 d.f.
    N, n = 20000, 8
    obs = [0] * (n + 1)
    for i in range(N):
        obs[bucket(seed, "bee", i, n)] += 1
    chi2 = sum((o - N * comb(n, k) / 2 ** n) ** 2 / (N * comb(n, k) / 2 ** n) for k, o in enumerate(obs))
    assert chi2 < 26.1                                # p = 0.001


def test_exposure_population_rtp_is_exactly_rho():
    from plinko.maths.exposure import report
    r = report()
    assert r["population_rtp"] == pytest.approx(CFG.p / 100, abs=1e-12)   # exact tables + exact honey
    assert r["diffusion_bankroll_eur"] < r["bankroll_ruin_1pct_eur"]


def test_large_buckets_stay_on_the_friendly_grid():
    for n in ROWS:
        for r in RISKS:
            t = build_table(n, r, CFG.p_game)
            for k, m in enumerate(t[: n // 2 + 1]):
                if m >= 1000:
                    digits = 3 if k == 0 else 2
                    step_cents = 10 ** (len(str(m)) - digits)        # m in cents, >= 1000
                    assert m % step_cents == 0, (n, r, k, m)


def test_spec_builds():
    from plinko.spec.build_spec import build
    md = build()
    assert "## 10. Test vectors" in md and "NO |" not in md
