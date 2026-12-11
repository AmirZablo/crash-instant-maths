from fractions import Fraction

import pytest

from plinko.app.server import Server
from plinko.fair.path import bucket, commitment
from plinko.maths.game import build_table, honey_rates, jar_of, load_config, max_bet

CFG = load_config()


def test_drop_pays_exactly_and_reveals_a_verifiable_seed():
    s = Server(seed="t")
    c = s.state()["commitment"]
    out = s.drop(500, 12, "medium")
    rec = out["record"]
    assert rec["commitment"] == c == commitment(rec["server_seed"])
    assert rec["bucket"] == bucket(rec["server_seed"], rec["client_seed"], rec["nonce"], 12)
    t = build_table(12, "medium", CFG.p_game)
    assert rec["pay"] == 500 * t[rec["bucket"]] // 100
    v = s.verify(rec["server_seed"], rec["client_seed"], rec["nonce"], 12)
    assert v["bucket"] == rec["bucket"] and v["path"] == rec["path"]
    assert out["state"]["commitment"] != c                 # a new seed for the next ball


def test_max_bet_and_balance_rules():
    s = Server(seed="t")
    t = build_table(16, "high", CFG.p_game)
    with pytest.raises(ValueError, match="max bet"):
        s.drop(10000, 16, "high")
    assert max_bet(CFG, t) == 2000
    s.balance = 50
    with pytest.raises(ValueError, match="balance"):
        s.drop(100, 8, "low")


def test_honey_is_exact_and_a_full_jar_pays_everything():
    s = Server(seed="h")
    added = {j: Fraction(0) for j in ("royal", "gold", "wildflower")}
    paid = 0
    for _ in range(3000):
        rec = s.drop(100, 8, "low")["record"]
        k = rec["bucket"]
        added[jar_of(CFG, 8, k)] += 100 * honey_rates(CFG, 8)[k]
        if rec["fill"]:
            paid += rec["fill"]["paid"]
    in_jars = sum(v["honey"] for v in s.jars.values())
    assert paid + in_jars == sum(added.values())           # nothing lost, nothing created
    assert s.me["honey_paid"] == paid and paid > 0
    for v in s.jars.values():
        assert v["units"] < CFG.fill_units


def test_snapshot_restore_keeps_exact_jars():
    s = Server(seed="r")
    for _ in range(50):
        s.drop(200, 10, "high")
    snap = s.snapshot()
    t = Server()
    t.restore(snap)
    assert t.jars == s.jars and t.balance == s.balance and t.nonce == s.nonce
    assert t.me["fills"] == s.me["fills"]


def test_settings():
    s = Server(seed="x")
    out = s.set_rtp(99)
    assert out["config"]["p_game"] == 98
    out = s.set_jars(False)
    assert out["config"]["p_game"] == 99
    rec = s.drop(100, 8, "low")["record"]
    assert rec["jar"] is None and rec["fill"] is None
    with pytest.raises(ValueError):
        s.set_client_seed("a:b")


def test_turning_the_jars_off_pays_out_their_honey():
    s = Server(seed="t")
    for _ in range(60):
        s.drop(1000, 16, "high")
    held = {j: int(v["honey"]) for j, v in s.jars.items()}
    b, paid0 = s.balance, s.me["honey_paid"]
    out = s.set_jars(False)
    assert out["paid_out"] == {j: c for j, c in held.items() if c}
    assert s.balance - b == s.me["honey_paid"] - paid0 == sum(held.values())
    assert all(v["units"] == 0 and 0 <= v["honey"] < 1 for v in s.jars.values())   # only a fraction of a cent stays
    assert s.set_jars(False)["paid_out"] == {}                                      # nothing paid twice


def test_calibration_checks_the_tables_exactly_and_waits_for_play():
    s = Server(seed="t")
    cal = s.calibration()
    st = {c["name"]: c["status"] for c in cal["checks"]}
    assert st["Paytables"] == st["Honey jars"] == "ok" and cal["paytable"] == CFG.p_game
    assert st["Your payouts"] == st["Where balls land"] == "wait"
    for _ in range(200):
        s.drop(100, 12, "low")
    st = {c["name"]: c["status"] for c in s.calibration()["checks"]}
    assert st["Your payouts"] in ("ok", "warn") and st["Where balls land"] in ("ok", "warn")
