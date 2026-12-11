"""Hive Plinko game server: the engine the web page runs in Pyodide (pure Python, no numpy).

Each ball is settled the moment it is dropped: its path is fixed by the provably fair seeds
(plinko/fair/path.py) before it falls, so several balls can be in the air at once and the page
only animates what the engine already decided. Each ball uses its own server seed, revealed
when the ball is settled.
"""
from __future__ import annotations

import secrets
from math import comb, erfc, sqrt
from dataclasses import replace
from fractions import Fraction

from common.calib import chi2_sf, pooled_chi2, session
from plinko.fair.path import commitment, path
from plinko.maths.game import (JARS, RISKS, build_table, honey_rates, honey_value, jar_of, load_config, max_bet,
                               prob, stats)

START_BALANCE = 100000           # EUR 1,000 of play money
TOPUP = 100000


class Server:
    def __init__(self, rtp: int | None = None, seed: str | None = None, client_seed: str = "bee"):
        self.cfg = load_config(rtp=rtp)
        self._seed_override = seed
        self.client_seed = client_seed
        self.nonce = 0
        self.balance, self.deposits = START_BALANCE, START_BALANCE
        self.history = []             # settled balls, newest last (seed revealed)
        self.jars = {j: {"honey": Fraction(0), "units": Fraction(0)} for j in JARS}   # honey in cents, fill in bets
        self.me = {"balls": 0, "staked": 0, "paid": 0, "honey_paid": 0, "fills": {j: 0 for j in JARS},
                   "best": 0, "expected": 0.0, "var": 0.0}
        self.op = {"balls": 0, "stake": 0, "payout": 0, "expected": 0.0}
        self.buckets = {str(n): [0] * (n + 1) for n in range(self.cfg.rows[0], self.cfg.rows[1] + 1)}
        self._new_seed()

    # ---------------------------------------------------------------- helpers
    def _new_seed(self):
        self.server_seed = self._seed_override + f"#{self.nonce}" if self._seed_override else secrets.token_hex(32)

    def _table(self, n: int, risk: str) -> tuple[int, ...]:
        return build_table(n, risk, self.cfg.p_game)

    def _jars_view(self) -> dict:
        return {j: {"honey": float(v["honey"]), "units": float(v["units"])} for j, v in self.jars.items()}

    def config(self) -> dict:
        c = self.cfg
        rows = range(c.rows[0], c.rows[1] + 1)
        tables = {}
        for n in rows:
            for r in RISKS:
                t = self._table(n, r)
                s = stats(t)
                tables[f"{n}/{r}"] = {"m": list(t), "max_bet": max_bet(c, t), "sd": s["sd"], "hit": float(s["hit"])}
        return {"game": c.game, "rtp": c.p, "p_game": c.p_game, "versions": list(c.rtp_versions), "bets": list(c.bets),
                "max_win": c.max_win, "rows": list(c.rows), "risks": list(RISKS), "tables": tables,
                "prob": {str(n): [float(prob(n, k)) for k in range(n + 1)] for n in rows},
                "honey": {"on": c.honey_on, "budget": c.honey_budget, "fill": c.fill_units,
                          "royal_below": float(c.royal_below), "gold_below": float(c.gold_below),
                          "rates": {str(n): [float(h) for h in honey_rates(c, n)] for n in rows},
                          "jar": {str(n): [jar_of(c, n, k) for k in range(n + 1)] for n in rows}}}

    def state(self) -> dict:
        return {"balance": self.balance, "deposits": self.deposits, "rtp": self.cfg.p, "p_game": self.cfg.p_game,
                "honey_on": self.cfg.honey_on, "jars": self._jars_view(), "me": self.me, "op": self.op,
                "nonce": self.nonce, "client_seed": self.client_seed, "commitment": commitment(self.server_seed),
                "history": self.history[-30:], "buckets": self.buckets}

    # ---------------------------------------------------------------- settings
    def set_rtp(self, p: int) -> dict:
        if p not in self.cfg.rtp_versions:
            raise ValueError(f"RTP {p} is not offered")
        self.cfg = self.cfg.with_rtp(p)
        return {"config": self.config(), "state": self.state()}

    def set_jars(self, on: bool) -> dict:
        """Turning the jars off pays out the honey they hold (whole cents; a fraction of a cent stays),
        so no honey the player has paid for through the lower paytable is left behind."""
        paid = {}
        if self.cfg.honey_on and not on:
            for j, jar in self.jars.items():
                cents = int(jar["honey"])
                jar["honey"] -= cents
                jar["units"] = Fraction(0)
                if cents:
                    paid[j] = cents
                    self.balance += cents
                    self.me["honey_paid"] += cents
                    self.op["payout"] += cents
        self.cfg = replace(self.cfg, honey_on=bool(on))
        return {"config": self.config(), "state": self.state(), "paid_out": paid}

    def set_client_seed(self, s: str) -> dict:
        s = str(s).strip()
        if not s or len(s) > 32 or not s.isprintable() or ":" in s:
            raise ValueError("client seed: 1-32 printable characters, no colon")
        self.client_seed = s
        return self.state()

    def topup(self) -> dict:
        self.balance += TOPUP
        self.deposits += TOPUP
        return self.state()

    # ---------------------------------------------------------------- play
    def drop(self, bet: int, rows: int, risk: str) -> dict:
        bet, rows = int(bet), int(rows)
        c = self.cfg
        if bet not in c.bets:
            raise ValueError("bet not offered")
        if not c.rows[0] <= rows <= c.rows[1]:
            raise ValueError("rows out of range")
        if risk not in RISKS:
            raise ValueError("unknown risk level")
        t = self._table(rows, risk)
        if bet > max_bet(c, t):
            raise ValueError(f"the max bet at {rows} rows, {risk} risk is €{max_bet(c, t) // 100} (max win)")
        if bet > self.balance:
            raise ValueError("balance too low")
        bits = path(self.server_seed, self.client_seed, self.nonce, rows)
        k = sum(bits)
        pay = bet * t[k] // 100                     # exact: whole-unit bets, multipliers in cents
        self.balance += pay - bet
        # honey: deferred, exact; a full jar pays all of it
        fill = None
        if c.honey_on:
            h = honey_rates(c, rows)[k]
            j = jar_of(c, rows, k)
            jar = self.jars[j]
            jar["honey"] += bet * h
            jar["units"] += h
            if jar["units"] >= c.fill_units:
                paid = int(jar["honey"])            # whole cents; the fraction stays in the jar
                jar["honey"] -= paid
                jar["units"] = Fraction(0)
                self.balance += paid
                self.me["honey_paid"] += paid
                self.me["fills"][j] += 1
                self.op["payout"] += paid
                fill = {"jar": j, "paid": paid}
        # statistics
        mean = sum(prob(rows, i) * Fraction(m, 100) for i, m in enumerate(t))
        m2 = sum(prob(rows, i) * Fraction(m, 100) ** 2 for i, m in enumerate(t))
        self.me["balls"] += 1
        self.me["staked"] += bet
        self.me["paid"] += pay
        self.me["best"] = max(self.me["best"], t[k])
        self.me["expected"] += float(mean) * bet
        self.me["var"] += float(m2 - mean * mean) * bet * bet
        self.op["balls"] += 1
        self.op["stake"] += bet
        self.op["payout"] += pay
        self.op["expected"] += bet * c.p / 100
        self.buckets[str(rows)][k] += 1
        rec = {"nonce": self.nonce, "rows": rows, "risk": risk, "bet": bet, "bucket": k, "x": t[k], "pay": pay,
               "path": bits, "server_seed": self.server_seed, "commitment": commitment(self.server_seed),
               "client_seed": self.client_seed, "jar": jar_of(c, rows, k) if c.honey_on else None,
               "honey": float(bet * honey_rates(c, rows)[k]) if c.honey_on else 0.0, "fill": fill}
        self.history.append(rec)
        self.history = self.history[-200:]
        self.nonce += 1
        self._new_seed()
        return {"record": rec, "state": self.state()}

    # ---------------------------------------------------------------- save (between visits)
    def snapshot(self) -> dict:
        """What the page keeps in the browser: balance, jars (exact), statistics; never a seed."""
        return {"v": 1, "balance": self.balance, "deposits": self.deposits, "nonce": self.nonce,
                "client_seed": self.client_seed, "rtp": self.cfg.p, "honey_on": self.cfg.honey_on,
                "jars": {j: {"honey": str(v["honey"]), "units": str(v["units"])} for j, v in self.jars.items()},
                "me": self.me}

    def restore(self, d: dict) -> dict:
        if not isinstance(d, dict) or d.get("v") != 1:
            raise ValueError("unknown save")
        if d.get("rtp") in self.cfg.rtp_versions:
            self.cfg = replace(self.cfg.with_rtp(int(d["rtp"])), honey_on=bool(d.get("honey_on", True)))
        self.balance, self.deposits = int(d["balance"]), int(d["deposits"])
        self.nonce = int(d["nonce"])
        self.client_seed = str(d.get("client_seed", "bee"))
        for j, v in d.get("jars", {}).items():
            if j in self.jars:
                self.jars[j] = {"honey": Fraction(v["honey"]), "units": Fraction(v["units"])}
        me = d.get("me", {})
        self.me.update({k: v for k, v in me.items() if k in self.me and k != "fills"})
        self.me["fills"].update({j: int(n) for j, n in me.get("fills", {}).items() if j in JARS})
        self._new_seed()
        return {"config": self.config(), "state": self.state()}

    def calibration(self) -> dict:
        """Is this engine calibrated? Exact checks of its own tables, then statistical checks of this session."""
        c = self.cfg
        rows = range(c.rows[0], c.rows[1] + 1)
        ts = {(n, r): self._table(n, r) for n in rows for r in RISKS}
        exact = sum(sum(comb(n, k) * m for k, m in enumerate(t))
                    == c.p_game * 2 ** n for (n, r), t in ts.items())
        capped = all(max_bet(c, t) * max(t) // 100 <= c.max_win for t in ts.values())
        checks = [{"name": "Paytables", "status": "ok" if exact == len(ts) and capped else "fail",
                   "text": f"{exact} of {len(ts)} tables return exactly {c.p_game}% (Σ C(n, k)·m_k = "
                           f"{c.p_game}·2ⁿ, in integer cents), recomputed by this engine now; every allowed bet "
                           f"keeps the top payout under the max win."}]
        if c.honey_on:
            ok = all(honey_value(c, n) == Fraction(c.honey_budget, 100) for n in rows)
            checks.append({"name": "Honey jars", "status": "ok" if ok else "fail",
                           "text": f"Expected honey per ball is exactly {c.honey_budget}% of the bet at all "
                                   f"{len(rows)} row counts, so the game returns {c.p}% whatever you play."})
        me = self.me
        z = (me["paid"] - me["expected"]) / me["var"] ** 0.5 if me["var"] > 0 else 0.0
        checks.append(session("Your payouts", me["balls"], 100, "balls", 0.5 * erfc(-z / sqrt(2)),
                              f"Paid €{me['paid'] / 100:,.2f} against €{me['expected'] / 100:,.2f} expected "
                              f"(z = {z:+.2f}; flagged only if you were paid unusually little)."))
        stat, dof, n = 0.0, 0, 0
        for nr, counts in self.buckets.items():
            r = pooled_chi2(counts, [float(prob(int(nr), k)) for k in range(int(nr) + 1)])
            n += sum(counts)
            if r:
                stat, dof = stat + r[0], dof + r[1]
        checks.append(session("Where balls land", n, 100, "balls", chi2_sf(stat, dof) if dof else None,
                              f"Chi-square of the buckets against C(n, k)/2ⁿ: {stat:.1f} on {dof} d.f."))
        return {"setting": c.p, "paytable": c.p_game, "feature": c.honey_budget if c.honey_on else 0,
                "checks": checks}

    def verify(self, server_seed: str, client_seed: str, nonce: int, rows: int) -> dict:
        """Recompute a path from revealed seeds (what any player can do offline)."""
        bits = path(server_seed, client_seed, int(nonce), int(rows))
        return {"commitment": commitment(server_seed), "path": bits, "bucket": sum(bits)}

