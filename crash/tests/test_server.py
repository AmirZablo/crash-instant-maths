"""The web game server (crash/app/server.py): same crash points, rules and limits as the spec."""
import json
from pathlib import Path

import numpy as np
import pytest

from crash.app.server import Server, m_r_of, streak_B
from crash.fair.chain import crash_of, game_hashes
from crash.maths.distribution import CrashDistribution
from crash.maths.exposure import round_exposure
from crash.maths.streak import price

RAW = json.loads((Path(__file__).resolve().parents[1] / "config" / "crash.json").read_text())
SEED = b"server test seed"


def server(**kw):
    return Server(seed=SEED, chain_length=200, crowd=50, crowd_seed=1, raw_config=RAW, **kw)


def play(s, bet=None, auto=None):
    s.open_round()
    if bet:
        s.place_bet(bet, auto)
    run = s.start_run()
    return run


def test_crash_points_follow_the_chain():
    s = server()
    hs = game_hashes(SEED, 200)
    for g in range(1, 30):
        run = play(s)
        assert run["secret"]["M"] == crash_of(hs[g - 1], RAW["demo_salt"], s.p_game, 4219500)
        s.crash()
    v = s.verify(7)
    assert v["steps_to_terminal"] == 7 and v["M"] == s.history[6]["M"]


def test_training_block_is_on_by_default_and_can_be_turned_off():
    s = server()
    assert s.streak_on and s.p_game == 96          # 97% setting: base game 96% + up to 1% bonus
    s.set_streak(False)
    assert s.p_game == 97


def test_cannot_verify_a_running_game():
    s = server()
    play(s)
    with pytest.raises(ValueError):
        s.verify(1)


@pytest.mark.parametrize("seed", range(20))
def test_m_r_matches_the_exposure_calculator(seed):
    rng = np.random.default_rng(seed)
    d = CrashDistribution(97, 52, 4219500)
    n = int(rng.integers(1, 60))
    b = rng.choice([100, 200, 500, 1000, 10000], n).astype(np.int64)
    t = rng.choice([101, 150, 200, 333, 1000, 5000, 100000, 4219500], n).astype(np.int64)
    R = int(rng.integers(1, 200)) * 10000
    if R < b.sum():
        R = int(b.sum())
    assert m_r_of(b.tolist(), t.tolist(), R) == round_exposure(b, t, R, d).m_r


def test_streak_B_matches_price():
    for p in (95, 97, 99):
        assert streak_B(p, 10, 200, 1, 4219500) == pytest.approx(price(p)["B"])


def find_game(s, cond, bet=10000, auto=None, max_games=150):
    """Play rounds until the crash point satisfies cond (bets only on that round)."""
    while s.game < max_games:
        s.open_round()
        if cond(crash_of(s.hashes[s.game - 1], s.salt, s.p_game, s.cfg.cap)):
            s.place_bet(bet, auto)
            return s.start_run()
        s.start_run()
        s.crash()
    pytest.skip("no suitable game in the chain")


def test_auto_target_pays_iff_reached():
    s = server()
    run = find_game(s, lambda M: M >= 300, bet=100, auto=200)
    assert run["secret"]["t_exit"] is not None
    r = s.auto_exit()
    assert r["ok"] and r["pay"] == 200 and r["forced"] is None
    s.crash()
    run = find_game(s, lambda M: 101 <= M < 200, bet=100, auto=200)
    assert run["secret"]["t_exit"] is None
    assert not s.auto_exit()["ok"]
    before = s.balance
    s.crash()
    assert s.balance == before


def test_manual_cashout_is_priced_at_server_time():
    s = server()
    run = find_game(s, lambda M: M >= 500, bet=1000)
    t = s.time_of(250) + 0.001
    r = s.cashout(t)
    assert r["ok"] and r["out"] == 250 and r["pay"] == 2500
    s.crash()
    run = find_game(s, lambda M: 150 <= M < 4219500, bet=1000)
    late = s.cashout(run["secret"]["t_crash"] + 0.0001)
    assert not late["ok"] and late["why"] == "too late"
    early = s.cashout(0.01)
    assert not early["ok"]                        # below 1.01x


def test_max_win_forces_cash_out():
    s = server()
    run = find_game(s, lambda M: M >= 42195, bet=10000)  # EUR 100 is limited to 421.95x
    assert s.exit_m == 42195
    r = s.auto_exit()
    assert r["forced"] == "W" and r["pay"] == RAW["max_win_cents"]


def test_streak_bonus_pays_B_times_smallest_bet():
    s = server()
    s.set_streak(True)
    assert s.p_game == 96                         # the base game funds the bonus
    find_game(s, lambda M: M >= 200, bet=500, auto=200)
    s.me["streak"], s.me["streak_min"] = 9, 100   # nine 2x cash-outs already, smallest bet EUR 1
    s.auto_exit()
    res = s.crash()
    assert res["bonus"] == round(streak_B(97, 10, 200, 1, 4219500) * 100)
    assert s.me["blocks"] == 1 and s.me["streak"] == 0


def test_skipped_rounds_never_break_the_block():
    s = server()
    s.set_streak(True)
    s.me["streak"], s.me["streak_min"] = 5, 100
    for _ in range(3):
        play(s)                                   # no bet: sitting out
        s.crash()
    assert s.me["streak"] == 5 and s.me["streak_min"] == 100


def test_a_low_cash_out_restarts_the_block():
    s = server()
    s.set_streak(True)
    find_game(s, lambda M: M >= 150, bet=100, auto=150)   # cashed out below 2x
    s.me["streak"], s.me["streak_min"] = 5, 100
    s.auto_exit()
    s.crash()
    assert s.me["streak"] == 0


def test_audit_posterior_sums_to_one():
    s = server()
    for _ in range(60):
        play(s)
        s.crash()
    a = s.audit()
    assert abs(sum(a["posterior"]) - 1) < 1e-12 and a["n"] == 60


def test_operator_books_balance():
    s = server()
    start = s.balance
    for g in range(40):
        play(s, bet=100, auto=150)
        if s.exit_m and s.exit_m <= s.M:
            s.auto_exit()
        s.crash()
    me = s.me
    assert s.balance == start - me["staked"] + me["paid"]


def test_medals_only_for_your_own_cash_out():
    s = server()
    run = find_game(s, lambda M: M >= 1000, bet=100, auto=200)      # runner passes 10 m, you leave at 2 m
    s.auto_exit()
    assert "past:1000" not in s.crash()["medals"]
    run = find_game(s, lambda M: M >= 1000, bet=100, auto=1000)
    s.auto_exit()
    assert "past:1000" in s.crash()["medals"]


def test_calibration_checks_the_law_and_the_session():
    s = Server(seed=SEED, chain_length=400, crowd=50, crowd_seed=1, raw_config=RAW)
    cal = s.calibration()
    st = {c["name"]: c["status"] for c in cal["checks"]}
    assert st["Crash-point law"] == st["Training block"] == "ok" and cal["paytable"] == 96
    assert st["Instant busts"] == st["Crash points"] == "wait"
    for _ in range(250):
        play(s)
        s.crash()
    st = {c["name"]: c["status"] for c in s.calibration()["checks"]}
    assert st["Instant busts"] in ("ok", "warn") and st["Crash points"] in ("ok", "warn")
