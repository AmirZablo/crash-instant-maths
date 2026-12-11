"""Relic Mines game server: the engine the web page runs in Pyodide (pure Python, no numpy).

One player, one round at a time. The board is fixed by the provably fair seeds before the
first step (mines/fair/board.py); the server keeps it secret until the round ends.
"""
from __future__ import annotations

import secrets
from dataclasses import replace
from fractions import Fraction

from common.calib import chi2_sf, norm_p, session
from mines.fair.board import commitment, traps
from mines.maths.game import (cell_rtp, journal_price, k_max, load_config, mirror, multiplier, next_safe, payout,
                              shown, survival)

START_BALANCE = 100000           # EUR 1,000 of play money
TOPUP = 100000


class Server:
    def __init__(self, rtp: int | None = None, seed: str | None = None, client_seed: str = "explorer"):
        self.cfg = load_config(rtp=rtp)
        self._seed_override = seed
        self.client_seed = client_seed
        self.nonce = 0
        self.balance, self.deposits = START_BALANCE, START_BALANCE
        self.round = None             # the open round
        self.history = []             # finished rounds, newest last (seed revealed)
        self.me = {"rounds": 0, "staked": 0, "paid": 0, "wins": 0, "steps": 0, "safe": 0,
                   "safe_expected": 0.0, "safe_var": 0.0, "bonus_paid": 0, "journals": 0, "relics": 0,
                   "best": 0}
        self.journal = {}             # chamber -> bet that sketched its page (cents)
        self.op = {"rounds": 0, "stake": 0, "payout": 0, "expected": 0.0}
        self.trap_counts = [0] * 25   # where the traps were, over every finished round
        self.trap_expected = 0.0      # sum of m / 25 over finished rounds
        # per-stone variance scale: m traps without replacement give Cov = c (I - J/25) with
        # c = (m/25)(1 - m/25)(25/24), so sum (O - E)^2 / sum c is chi-square with 24 dof
        self.trap_c = 0.0
        self._new_seed()

    # ---------------------------------------------------------------- helpers
    def _new_seed(self):
        self.server_seed = self._seed_override + f"#{self.nonce}" if self._seed_override else secrets.token_hex(32)

    @property
    def p_game(self) -> int:
        return self.cfg.p_game

    def _price(self):
        return journal_price(self.cfg)

    def config(self) -> dict:
        c, jp = self.cfg, self._price()
        return {"game": c.game, "rtp": c.p, "versions": list(c.rtp_versions), "bets": list(c.bets),
                "max_win": c.max_win, "journal": {"threshold": c.journal_threshold, "budget": c.journal_budget,
                                                   "B": float(jp.B), "bets": float(jp.bets),
                                                   "steps": {str(m): k for m, k in jp.steps.items()},
                                                   "x": {str(m): shown(multiplier(jp.p_game, m, k)) for m, k in jp.steps.items()}}}

    def ladder(self, m: int, bet: int) -> dict:
        """The prizes of chamber m for a bet: shown multiplier per step and the W limit."""
        p = self.p_game
        return {"m": m, "bet": bet, "k_max": k_max(bet, p, m, self.cfg.max_win),
                "x": [shown(multiplier(p, m, k)) for k in range(1, 26 - m)],
                "pay": [payout(bet, multiplier(p, m, k)) for k in range(1, 26 - m)],
                "k_star": self._price().steps.get(m)}

    def _round_view(self) -> dict | None:
        r = self.round
        if r is None:
            return None
        m, k, p = r["m"], r["k"], self.p_game
        x = multiplier(p, m, k) if k else None
        nxt = multiplier(p, m, k + 1) if k < r["k_max"] else None
        mir = mirror(m, k) if k else None
        return {"bet": r["bet"], "m": m, "k": k, "safe": r["safe"], "k_max": r["k_max"],
                "x": shown(x) if x else None, "pay": payout(r["bet"], x) if x else 0,
                "next_x": shown(nxt) if nxt else None,
                "next_pay": payout(r["bet"], nxt) if nxt else None,
                "next_safe": float(next_safe(m, k)) if nxt else None,
                "win_chance": float(survival(m, k + 1)) if nxt else None,
                "mirror": list(mir) if mir else None}

    def state(self) -> dict:
        return {"balance": self.balance, "deposits": self.deposits, "rtp": self.cfg.p, "p_game": self.p_game,
                "journal_on": self.cfg.journal_on, "journal": {str(m): b for m, b in self.journal.items()},
                "round": self._round_view(), "me": self.me, "op": self.op, "nonce": self.nonce,
                "client_seed": self.client_seed, "commitment": commitment(self.server_seed),
                "history": self.history[-30:], "trap_counts": self.trap_counts,
                "trap_expected": self.trap_expected, "trap_c": self.trap_c, "B": float(self._price().B)}

    # ---------------------------------------------------------------- settings (between rounds)
    def _idle(self):
        if self.round is not None:
            raise ValueError("finish the round first")

    def set_rtp(self, p: int) -> dict:
        self._idle()
        if p not in self.cfg.rtp_versions:
            raise ValueError(f"RTP {p} is not offered")
        self.cfg = self.cfg.with_rtp(p)
        return {"config": self.config(), "state": self.state()}

    def set_journal(self, on: bool) -> dict:
        self._idle()
        self.cfg = replace(self.cfg, journal_on=bool(on))
        return {"config": self.config(), "state": self.state()}

    def set_client_seed(self, s: str) -> dict:
        self._idle()
        s = str(s).strip()
        if not s or len(s) > 32 or not s.isprintable():
            raise ValueError("client seed: 1-32 printable characters")
        self.client_seed = s
        return self.state()

    def topup(self) -> dict:
        self.balance += TOPUP
        self.deposits += TOPUP
        return self.state()

    # ---------------------------------------------------------------- play
    def start(self, bet: int, m: int) -> dict:
        self._idle()
        bet, m = int(bet), int(m)
        if bet not in self.cfg.bets:
            raise ValueError("bet not offered")
        if not self.cfg.mines[0] <= m <= self.cfg.mines[1]:
            raise ValueError("chamber out of range")
        if bet > self.balance:
            raise ValueError("balance too low")
        self.balance -= bet
        self.round = {"bet": bet, "m": m, "k": 0, "safe": [], "nonce": self.nonce,
                      "traps": traps(self.server_seed, self.client_seed, self.nonce, m),
                      "k_max": k_max(bet, self.p_game, m, self.cfg.max_win)}
        return self.state()

    def step(self, stone: int) -> dict:
        r = self.round
        if r is None:
            raise ValueError("no round open")
        stone = int(stone)
        if not 0 <= stone < 25 or stone in r["safe"]:
            raise ValueError("pick a stone not yet stepped on")
        m, k = r["m"], r["k"]
        q = next_safe(m, k)
        self.me["steps"] += 1
        self.me["safe_expected"] += float(q)
        self.me["safe_var"] += float(q * (1 - q))
        if stone in r["traps"]:
            return self._finish(pay=0, end="trap", stone=stone)
        self.me["safe"] += 1
        r["k"] += 1
        r["safe"].append(stone)
        if r["k"] == 25 - m:
            return self._finish(pay=None, end="cleared", stone=stone)
        if r["k"] >= r["k_max"]:
            return self._finish(pay=None, end="max_win", stone=stone)
        return {"event": "safe", "stone": stone, "state": self.state()}

    def random_stone(self) -> int:
        r = self.round
        if r is None:
            raise ValueError("no round open")
        free = [s for s in range(25) if s not in r["safe"]]
        return free[secrets.randbelow(len(free))]

    def cashout(self) -> dict:
        r = self.round
        if r is None or r["k"] == 0:
            raise ValueError("take at least one step first")
        return self._finish(pay=None, end="escaped")

    def _finish(self, pay, end: str, stone: int | None = None) -> dict:
        r = self.round
        m, k, bet = r["m"], r["k"], r["bet"]
        if pay is None:
            pay = payout(bet, multiplier(self.p_game, m, k))
        won = end != "trap"
        bonus, page, relic = 0, False, False
        if won:
            x = shown(multiplier(self.p_game, m, k))
            self.me["wins"] += 1
            self.me["best"] = max(self.me["best"], x)
            if m == 24:
                self.me["relics"] += 1
                relic = True
            if self.cfg.journal_on and x >= self.cfg.journal_threshold and m not in self.journal:
                self.journal[m] = bet
                page = True
                if len(self.journal) == self.cfg.mines[1] - self.cfg.mines[0] + 1:
                    bonus = int(round(self._price().B * min(self.journal.values())))
                    self.journal = {}
                    self.me["journals"] += 1
                    self.me["bonus_paid"] += bonus
        self.balance += pay + bonus
        self.me["rounds"] += 1
        self.me["staked"] += bet
        self.me["paid"] += pay + bonus
        self.op["rounds"] += 1
        self.op["stake"] += bet
        self.op["payout"] += pay + bonus
        self.op["expected"] += bet * self.cfg.p / 100      # the setting: what the operator expects to pay
        for t in r["traps"]:
            self.trap_counts[t] += 1
        self.trap_expected += m / 25
        self.trap_c += (m / 25) * (1 - m / 25) * 25 / 24
        rec = {"nonce": r["nonce"], "m": m, "k": k, "bet": bet, "pay": pay, "bonus": bonus, "end": end,
               "stone": stone, "safe": r["safe"], "traps": r["traps"], "server_seed": self.server_seed,
               "commitment": commitment(self.server_seed), "client_seed": self.client_seed}
        self.history.append(rec)
        self.round = None
        self.nonce += 1
        self._new_seed()
        return {"event": end, "stone": stone, "record": rec, "page": page, "bonus": bonus, "relic": relic,
                "state": self.state()}

    # ---------------------------------------------------------------- save (between visits)
    def snapshot(self) -> dict:
        """What the page keeps in the browser: balance, journal, relics and statistics (never a seed)."""
        return {"v": 1, "balance": self.balance, "deposits": self.deposits, "nonce": self.nonce,
                "client_seed": self.client_seed, "journal": {str(m): b for m, b in self.journal.items()},
                "me": self.me, "rtp": self.cfg.p, "journal_on": self.cfg.journal_on}

    def restore(self, d: dict) -> dict:
        self._idle()
        if not isinstance(d, dict) or d.get("v") != 1:
            raise ValueError("unknown save")
        if d.get("rtp") in self.cfg.rtp_versions:
            self.cfg = replace(self.cfg.with_rtp(int(d["rtp"])), journal_on=bool(d.get("journal_on", True)))
        self.balance, self.deposits = int(d["balance"]), int(d["deposits"])
        self.nonce = int(d["nonce"])
        self.client_seed = str(d.get("client_seed", "explorer"))
        self.journal = {int(m): int(b) for m, b in d.get("journal", {}).items()}
        self.me.update({k: v for k, v in d.get("me", {}).items() if k in self.me})
        self._new_seed()
        return {"config": self.config(), "state": self.state()}

    def calibration(self) -> dict:
        """Is this engine calibrated? Exact checks of its own paytable, then statistical checks of this session."""
        c, pg = self.cfg, self.p_game
        cells = [(m, k) for m in range(c.mines[0], c.mines[1] + 1) for k in range(1, 26 - m)]
        exact = sum(multiplier(pg, m, k) * survival(m, k) == Fraction(pg, 100) for m, k in cells)
        chain = all(multiplier(pg, m, k + 1) * next_safe(m, k) == multiplier(pg, m, k)
                    for m, k in cells if k < 25 - m)
        worst = min(cell_rtp(c.bets[0], pg, m, k) for m, k in cells if k <= k_max(c.bets[0], pg, m, c.max_win))
        checks = [{"name": "Paytable", "status": "ok" if exact == len(cells) and chain else "fail",
                   "text": f"{exact} of {len(cells)} cells pay exactly {pg}% before rounding (multiplier × odds, "
                           f"as exact fractions), recomputed by this engine now, and each step's multiplier is the "
                           f"last one divided by the odds of that step, so every way of playing returns {pg}%. "
                           f"Flooring payouts to the cent costs at most {float(Fraction(pg, 100) - worst) * 100:.2f} "
                           f"points on a €{c.bets[0] // 100} bet."}]
        if c.journal_on:
            checks.append({"name": "Explorer's journal", "status": "ok",
                           "text": f"Priced at its best strategy: it returns at most {c.p - pg} point, so the game "
                                   f"returns at most {c.p}% however you chase it."})
        me = self.me
        z = (me["safe"] - me["safe_expected"]) / me["safe_var"] ** 0.5 if me["safe_var"] > 0 else 0.0
        checks.append(session("Safe steps", me["steps"], 100, "steps", norm_p(z),
                              f"{me['safe']:,} safe against {me['safe_expected']:,.1f} expected (z = {z:+.2f}); "
                              f"this test does not depend on how you play."))
        rounds = self.me["rounds"]
        if self.trap_expected < 5:
            checks.append({"name": "Where traps are", "status": "wait", "session": True,
                           "text": f"{rounds:,} rounds so far; the test needs about 5 traps expected on every stone "
                                   f"({self.trap_expected:.1f} now)."})
        else:
            e = self.trap_expected
            chi = sum((o - e) ** 2 for o in self.trap_counts) / self.trap_c
            checks.append(session("Where traps are", rounds, 1, "rounds", chi2_sf(chi, 24),
                                  f"Chi-square of trap positions: {chi:.1f} on 24 d.f. (corrected for traps drawn "
                                  f"without replacement)."))
        return {"setting": c.p, "paytable": pg, "feature": c.p - pg, "checks": checks}

    def verify(self, server_seed: str, client_seed: str, nonce: int, m: int) -> dict:
        """Recompute a board from revealed seeds (what any player can do offline)."""
        return {"commitment": commitment(server_seed),
                "traps": sorted(traps(server_seed, client_seed, int(nonce), int(m)))}
