import pytest

from mines.app.server import Server
from mines.fair.board import commitment, traps
from mines.maths.game import multiplier, payout


def safe_stones(s):
    r = s.round
    return [x for x in range(25) if x not in r["traps"] and x not in r["safe"]]


def test_commitment_then_reveal_matches_the_board():
    s = Server(seed="t")
    c = s.state()["commitment"]
    s.start(100, 3)
    trap = s.round["traps"][0]
    out = s.step(trap)
    assert out["event"] == "trap" and out["record"]["commitment"] == c == commitment(out["record"]["server_seed"])
    rec = out["record"]
    assert sorted(traps(rec["server_seed"], rec["client_seed"], rec["nonce"], 3)) == sorted(rec["traps"])
    assert s.state()["commitment"] != c                      # a new seed for the next round


def test_escape_pays_the_exact_floor_and_books_balance():
    s = Server(seed="t")
    s.start(500, 5)
    for _ in range(3):
        s.step(safe_stones(s)[0])
    out = s.cashout()
    want = payout(500, multiplier(96, 5, 3))
    assert out["record"]["pay"] == want
    assert s.balance == 100000 - 500 + want
    assert s.op["stake"] - s.op["payout"] == 500 - want


def test_cannot_escape_before_a_step_or_play_two_rounds():
    s = Server(seed="t")
    s.start(100, 1)
    with pytest.raises(ValueError):
        s.cashout()
    with pytest.raises(ValueError):
        s.start(100, 1)


def test_relic_chamber_clears_in_one_step_and_counts_the_relic():
    s = Server(seed="t")
    s.start(100, 24)
    out = s.step(safe_stones(s)[0])
    assert out["event"] == "cleared" and out["relic"] and s.me["relics"] == 1
    assert out["record"]["pay"] == 2400                      # 24.00x at the 96% paytable


def test_max_win_forces_the_escape():
    s = Server(seed="t")
    s.start(10000, 10)
    k_max = s.round["k_max"]
    out = None
    for _ in range(k_max):
        out = s.step(safe_stones(s)[0])
    assert out["event"] == "max_win" and out["record"]["pay"] <= s.cfg.max_win


def test_journal_fills_and_pays_B_times_the_smallest_page_bet():
    s = Server(seed="t")
    s.balance = 10 ** 9
    steps = {int(m): k for m, k in s.config()["journal"]["steps"].items()}
    bets = {m: (200 if m == 7 else 1000) for m in steps}
    for m, k in steps.items():
        while True:
            s.start(bets[m], m)
            out = None
            for _ in range(k):
                out = s.step(safe_stones(s)[0])         # a cheat for the test: we know the board
            if out["event"] == "safe":
                out = s.cashout()
            assert out["page"]
            break
    assert out["bonus"] == round(s.config()["journal"]["B"] * 200) and s.journal == {}
    assert s.me["journals"] == 1


def test_journal_off_pays_the_setting_and_never_sketches():
    s = Server(seed="t")
    s.set_journal(False)
    assert s.p_game == 97
    s.start(100, 24)
    out = s.step(safe_stones(s)[0])
    assert out["record"]["pay"] == 2425 and not out["page"]


def test_snapshot_restores_progress_but_not_the_seed():
    s = Server(seed="t")
    s.start(100, 24)
    s.step(safe_stones(s)[0])
    snap = s.snapshot()
    t = Server()
    t.restore(snap)
    assert t.balance == s.balance and t.journal == s.journal and t.me["relics"] == 1 and t.nonce == s.nonce
    assert "server_seed" not in str(snap)


def test_trap_position_statistic_is_chi_square_24():
    # the corrected statistic over many rounds has mean about 24 (its degrees of freedom)
    import statistics
    vals = []
    for rep in range(60):
        s = Server(seed=f"chi{rep}")
        for i in range(60):
            s.start(100, 1 + (i % 24))
            s.step(s.round["traps"][0])                    # end the round at once
        e, c = s.trap_expected, s.trap_c                 # expected count per stone, variance scale
        vals.append(sum((o - e) ** 2 for o in s.trap_counts) / c)
    assert 20 < statistics.mean(vals) < 28


def test_calibration_checks_every_cell_exactly():
    s = Server(seed="t")
    st = {c["name"]: c["status"] for c in s.calibration()["checks"]}
    assert st["Paytable"] == "ok" and st["Safe steps"] == st["Where traps are"] == "wait"
    for _ in range(150):
        s.start(100, 5)
        while s.round:
            s.step(s.random_stone())
            if s.round and s.round["k"] >= 2:
                s.cashout()
    st = {c["name"]: c["status"] for c in s.calibration()["checks"]}
    assert st["Safe steps"] in ("ok", "warn") and st["Where traps are"] in ("ok", "warn")
