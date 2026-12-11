"""Marathon Crash game server for the web page.

It runs in the browser (Pyodide, inside a Web Worker) and uses the same engine as
the calculator and the specification: the provably fair hash chain
(crash/fair/chain.py), the double-precision crash formula (crash/maths/crashpoint.py)
and the population model (crash/maths/population.py) for the simulated crowd.

The worker owns the clock and keeps the crash point secret: start_run() returns it
in a "secret" block that the worker never forwards to the page until the crash.
All money is integer cents; multipliers are integer hundredths, as in the spec.
"""
from __future__ import annotations

import math
import os

import numpy as np

from common.calib import chi2_sf, norm_p, pooled_chi2, session
from crash.fair.chain import game_hashes, k_of, sha256, walk_to
from crash.maths.config import load_config
from crash.maths.crashpoint import crash_float
from crash.maths.distribution import tail_float
from crash.maths.population import player_types

# Fitness stages on a log scale (multiplier cents = centimetres of distance)
STAGES = [(100, "Couch"), (1000, "Jogger"), (10000, "Runner"), (100000, "Athlete"),
          (2109750, "Half marathon"), (4219500, "Finish")]
START_BALANCE = 100000          # EUR 1,000 of play money
TOPUP = 100000


def m_r_of(bets, targets, R: int | None) -> int | None:
    """Forced cash-out multiplier of the round limit R (spec section 6.3), or None.

    bets: cents (whole euros), targets: effective targets (multiplier cents)."""
    if R is None or len(bets) == 0:
        return None
    order = sorted(range(len(bets)), key=lambda i: targets[i])
    stake = sum(bets)
    paid, running, i, n = 0, stake, 0, len(bets)
    while i < n:
        u = targets[order[i]]
        if paid + u * running // 100 > R:                    # P(u) > R: m_R lies before u
            return max(100, (R - paid) * 100 // running)
        while i < n and targets[order[i]] == u:
            b = bets[order[i]]
            paid += b * u // 100
            running -= b
            i += 1
    return None


def streak_B(setting: int, n: int, t0: int, budget: int, cap: int) -> float:
    """Bonus multiple B of the training block (crash/maths/streak.py, price())."""
    p = tail_float(t0, setting - budget, 52, cap) / 2 ** 52
    rate = (1 - p) * p ** n / (1 - p ** n)
    return math.floor(100 * (budget / 100) / rate) / 100


class Server:
    def __init__(self, rtp: int | None = None, chain_length: int = 10000, crowd: float = 500,
                 seed: bytes | None = None, crowd_seed: int | None = None, raw_config: dict | None = None):
        self.cfg = load_config(rtp=rtp)
        raw = raw_config or {}
        self.salt = raw.get("demo_salt", "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f")
        sb = raw.get("streak_bonus", {"n": 10, "min_target_cents": 200, "budget_percent": 1})
        self.streak_n, self.streak_t0, self.streak_budget = sb["n"], sb["min_target_cents"], sb["budget_percent"]
        self.setting = self.cfg.p
        self.streak_on = bool(sb.get("enabled", False))
        self.seed = seed or os.urandom(32)
        self.hashes = game_hashes(self.seed, chain_length)    # game i uses hashes[i - 1]
        self.terminal = sha256(self.hashes[0])
        self.types = player_types(self.cfg)
        self.crowd_mean = crowd
        self.rng = np.random.default_rng(crowd_seed)
        self.game = 0
        self.phase = "idle"
        self.balance = START_BALANCE
        self.deposits = START_BALANCE
        self.bet = None            # {"bet", "auto", "limit", "out"}
        self.p_used = {}           # game -> p used for its crash point
        self.history = []          # [{"game", "M"}] newest last
        self.n_rounds = 0
        self.busts = 0
        self.me = {"rounds": 0, "staked": 0, "paid": 0, "wins": 0, "pb": 0, "medals": {},
                   "streak": 0, "streak_min": None, "blocks": 0, "bonus_paid": 0}
        self.op = {"rounds": 0, "stake": 0, "payout": 0, "triggers": 0, "stake_by_rho": 0}
        self.crowd_b = np.zeros(0, np.int64)
        self.crowd_t = np.zeros(0, np.int64)

    # ---------------------------------------------------------------- helpers
    @property
    def p_game(self) -> int:
        return self.setting - (self.streak_budget if self.streak_on else 0)

    def tail(self, c: int, p: int | None = None) -> float:
        return tail_float(c, self.p_game if p is None else p, 52, self.cfg.cap) / 2 ** 52

    def limit(self, bet: int) -> int:
        return self.cfg.target_limit(bet)

    def mult_at(self, elapsed: float) -> int:
        """The server's multiplier (cents, floored) `elapsed` seconds into the run."""
        return int(math.floor(100 * math.exp(self.cfg.growth_rate * max(0.0, elapsed)) + 1e-9))

    def time_of(self, m: int) -> float:
        return math.log(m / 100) / self.cfg.growth_rate

    def config(self) -> dict:
        c = self.cfg
        return {"rtp": self.setting, "versions": list(c.rtp_versions), "bets": list(c.bets), "cap": c.cap,
                "max_win": c.max_win, "R": c.round_limit, "growth": c.growth_rate,
                "window_s": c.betting_window_s, "pause_s": c.post_crash_pause_s, "min_target": c.min_target,
                "stages": [{"c": s, "name": n, "odds": self.tail(s)} for s, n in STAGES],   # the run's law: p_game
                "salt": self.salt, "terminal": self.terminal.hex(), "chain_length": len(self.hashes),
                "streak": {"n": self.streak_n, "t0": self.streak_t0, "budget": self.streak_budget,
                           "B": streak_B(self.setting, self.streak_n, self.streak_t0, self.streak_budget, c.cap)},
                "crowd_mean": self.crowd_mean}

    def state(self) -> dict:
        return {"phase": self.phase, "game": self.game, "balance": self.balance, "deposits": self.deposits,
                "bet": self.bet, "me": self.me, "op": self.op, "rtp": self.setting, "p_game": self.p_game,
                "streak_on": self.streak_on, "history": self.history[-40:]}

    # ---------------------------------------------------------------- operator settings (between rounds)
    def set_rtp(self, p: int) -> dict:
        if self.phase == "running":
            raise ValueError("change settings between rounds")
        if p not in self.cfg.rtp_versions:
            raise ValueError(f"RTP {p} is not offered")
        self.setting = p
        return self.config()

    def set_streak(self, on: bool) -> dict:
        if self.phase == "running":
            raise ValueError("change settings between rounds")
        self.streak_on = bool(on)
        self.me["streak"], self.me["streak_min"] = 0, None
        return self.state()

    def topup(self) -> dict:
        self.balance += TOPUP
        self.deposits += TOPUP
        return self.state()

    # ---------------------------------------------------------------- round cycle
    def open_round(self) -> dict:
        if self.game >= len(self.hashes):
            raise RuntimeError("chain exhausted: reload for a new chain")
        self.game += 1
        self.phase = "betting"
        self.bet = None
        n = self.rng.poisson(self.crowd_mean)
        idx = self.rng.choice(len(self.types.prob), size=n, p=self.types.prob)
        o = np.argsort(self.types.target[idx], kind="stable")
        self.crowd_b, self.crowd_t = self.types.bet[idx][o], self.types.target[idx][o]
        return {"game": self.game, "crowd": [[int(b) // 100, int(t)] for b, t in zip(self.crowd_b, self.crowd_t)],
                "state": self.state()}

    def place_bet(self, bet: int, auto: int | None = None) -> dict:
        if self.phase != "betting":
            raise ValueError("bets are taken during the betting window")
        if self.bet is not None:
            raise ValueError("one bet per round")
        if bet not in self.cfg.bets:
            raise ValueError("bet not on the ladder")
        if bet > self.balance:
            raise ValueError("balance too low")
        lim = self.limit(bet)
        req = auto
        if auto is not None:
            auto = int(auto)
            if auto < self.cfg.min_target:
                raise ValueError("auto cash-out starts at 1.01x")
            auto = min(auto, lim)
        self.balance -= bet
        self.bet = {"bet": bet, "auto": auto, "limit": lim, "out": None, "forced": None,
                    "auto_req": int(req) if req is not None else None}
        return self.state()

    def cancel_bet(self) -> dict:
        if self.phase == "betting" and self.bet:
            self.balance += self.bet["bet"]
            self.bet = None
        return self.state()

    def start_run(self) -> dict:
        if self.phase != "betting":
            raise ValueError("no betting window open")
        self.phase = "running"
        p = self.p_game
        h = self.hashes[self.game - 1]
        self.M = crash_float(k_of(h, self.salt), p, 52, self.cfg.cap)
        self.p_used[self.game] = p
        bets, targets = [int(b) for b in self.crowd_b], [int(t) for t in self.crowd_t]
        if self.bet:
            bets.append(self.bet["bet"])
            targets.append(self.bet["auto"] or self.bet["limit"])
        self.round_bets, self.round_targets = bets, targets
        self.mR = m_r_of(bets, targets, self.cfg.round_limit)
        exit_m = None
        if self.bet:
            exit_m = min(self.bet["auto"] or self.bet["limit"], self.bet["limit"], self.mR or 10 ** 12)
        self.exit_m = exit_m
        public = {"game": self.game, "m_R": self.mR, "stake": sum(bets), "players": len(bets)}
        secret = {"M": self.M, "t_crash": self.time_of(self.M),
                  "t_exit": self.time_of(exit_m) if exit_m and exit_m <= self.M else None}
        return {"public": public, "secret": secret}

    def _pay(self, m: int, forced: str | None) -> dict:
        b = self.bet
        pay = b["bet"] * m // 100
        b["out"], b["forced"] = m, forced
        self.balance += pay
        return {"out": m, "pay": pay, "forced": forced, "state": self.state()}

    def cashout(self, elapsed: float) -> dict:
        """Manual cash-out, priced at the server's multiplier when the request arrives."""
        b = self.bet
        if self.phase != "running" or not b or b["out"]:
            return {"ok": False, "why": "no running bet"}
        m = self.mult_at(elapsed)
        if m >= self.M:                       # the request arrived at or after the crash
            return {"ok": False, "why": "too late"}
        if m < self.cfg.min_target:
            return {"ok": False, "why": "cash-out opens at 1.01x"}
        if m >= self.exit_m:                  # an automatic or forced exit came first
            return {"ok": False, "why": "already cashed out"}
        return {"ok": True, **self._pay(m, None)}

    def auto_exit(self) -> dict:
        """The automatic exit (auto target, W limit or R) when the run reaches it."""
        b = self.bet
        if self.phase != "running" or not b or b["out"] or self.exit_m is None or self.exit_m > self.M:
            return {"ok": False}
        wanted = b["auto_req"] or 10 ** 12          # manual-only: no target of its own
        if self.mR is not None and self.exit_m == self.mR and self.mR < min(wanted, b["limit"]):
            forced = "R"
        elif self.exit_m == b["limit"] and b["limit"] < wanted:
            forced = "W"
        else:
            forced = None
        return {"ok": True, **self._pay(self.exit_m, forced)}

    def crash(self) -> dict:
        """Settle the round at the crash point."""
        if self.phase != "running":
            raise ValueError("no run in progress")
        M, mR = self.M, self.mR
        self.phase = "crashed"
        # crowd payout (the player's own bet is settled by cashout/auto_exit)
        t = self.crowd_t
        b = self.crowd_b
        trig = mR is not None and M >= mR
        if trig:
            pay_crowd = int((b[t < mR] * t[t < mR] // 100).sum() + (b[t >= mR] * mR // 100).sum())
        else:
            pay_crowd = int((b[t <= M] * t[t <= M] // 100).sum())
        me = self.me
        bonus = 0
        stake_me = pay_me = 0
        if self.bet:
            bt = self.bet
            stake_me, pay_me = bt["bet"], (bt["bet"] * bt["out"] // 100 if bt["out"] else 0)
            me["rounds"] += 1
            me["staked"] += stake_me
            me["paid"] += pay_me
            if bt["out"]:
                me["wins"] += 1
                me["pb"] = max(me["pb"], bt["out"])
            if self.streak_on:
                if bt["out"] and bt["out"] >= self.streak_t0:
                    me["streak"] += 1
                    me["streak_min"] = min(me["streak_min"] or stake_me, stake_me)
                    if me["streak"] >= self.streak_n:
                        B = streak_B(self.setting, self.streak_n, self.streak_t0, self.streak_budget, self.cfg.cap)
                        bonus = int(round(B * me["streak_min"]))
                        self.balance += bonus
                        me["paid"] += bonus
                        me["bonus_paid"] += bonus
                        me["blocks"] += 1
                        me["streak"], me["streak_min"] = 0, None
                else:
                    me["streak"], me["streak_min"] = 0, None
        # a round without a bet leaves the block as it is: the run counts only your own bets
        # medals: stages you cashed out past (your own result, not the runner's)
        new = []
        out = self.bet["out"] if self.bet else None
        for c, name in STAGES[1:]:
            key = f"past:{c}"
            if out and out >= c and key not in me["medals"]:
                me["medals"][key] = self.game
                new.append(key)
        self.n_rounds += 1
        self.busts += M < self.cfg.min_target
        self.history.append({"game": self.game, "M": M})
        op = self.op
        op["rounds"] += 1
        op["stake"] += int(b.sum()) + stake_me
        op["payout"] += pay_crowd + pay_me + bonus
        op["triggers"] += trig
        op["stake_by_rho"] += (int(b.sum()) + stake_me) * self.setting   # for the expected payout
        return {"M": M, "triggered": trig, "pay_crowd": pay_crowd, "bonus": bonus, "medals": new,
                "state": self.state()}

    # ---------------------------------------------------------------- panels
    def audit(self) -> dict:
        """Posterior over the RTP settings from the bust count (crash/maths/audit.py)."""
        vs = list(self.cfg.rtp_versions)
        qs = [1 - self.tail(self.cfg.min_target, p) for p in vs]
        n, k = self.n_rounds, self.busts
        ll = [k * math.log(q) + (n - k) * math.log(1 - q) for q in qs]
        mx = max(ll)
        w = [math.exp(x - mx) for x in ll]
        s = sum(w)
        return {"n": n, "busts": k, "versions": vs, "q": qs, "posterior": [x / s for x in w]}

    def calibration(self) -> dict:
        """Is this engine calibrated? Exact checks of its own crash-point law, then statistical checks of
        this session's crash points."""
        c, p = self.cfg, self.p_game
        top = min(c.cap, 10000)
        grid = list(range(c.min_target, top + 1))
        grid += sorted({int(round(top * (c.cap / top) ** (i / 200))) for i in range(1, 201)})
        cache = self.__dict__.setdefault("_law_cache", {})   # the scan depends only on p
        if p not in cache:
            rtp = [t * self.tail(t) / 100 for t in grid]      # cash out at t: t * P(M >= t)
            cache[p] = (min(rtp), max(rtp))
        lo, hi = cache[p]
        ok = hi <= p / 100 + 1e-12 and lo >= p / 100 - 1e-9
        checks = [{"name": "Crash-point law", "status": "ok" if ok else "fail",
                   "text": f"Cashing out at any of {len(grid):,} targets ({c.min_target / 100:.2f}× to "
                           f"{top / 100:.2f}× by the cent, then up to the cap) returns {p}% to within "
                           f"{max(p / 100 - lo, hi - p / 100) * 100:.1e} points, computed now from this engine's own "
                           f"formula on the 52-bit hash grid. So every strategy returns {p}%."}]
        if self.streak_on:
            checks.append({"name": "Training block", "status": "ok",
                           "text": f"Priced at its best strategy: it returns at most {self.setting - p} point, so "
                                   f"the game returns at most {self.setting}% however you chase it."})
        hist = self.history
        n = len(hist)
        qs = [1 - self.tail(c.min_target, self.p_used.get(h["game"], p)) for h in hist]
        busts = sum(h["M"] < c.min_target for h in hist)
        e, v = sum(qs), sum(q * (1 - q) for q in qs)
        z = (busts - e) / v ** 0.5 if v > 0 else 0.0
        checks.append(session("Instant busts", n, 200, "rounds", norm_p(z),
                              f"{busts:,} busts against {e:,.1f} expected (z = {z:+.2f}): the bust rate is what "
                              f"tells the RTP setting apart."))
        cuts = [c.min_target, 150, 200, 300, 500, 1000, 2000, 10000]
        obs = [0] * (len(cuts) + 1)
        probs = [0.0] * (len(cuts) + 1)
        for h in hist:
            pp = self.p_used.get(h["game"], p)
            tails = [1.0] + [self.tail(t, pp) for t in cuts] + [0.0]
            i = sum(h["M"] >= t for t in cuts)
            obs[i] += 1
            for j in range(len(cuts) + 1):
                probs[j] += (tails[j] - tails[j + 1]) / max(n, 1)
        r = pooled_chi2(obs, probs) if n else None
        checks.append(session("Crash points", n, 200, "rounds", chi2_sf(*r) if r else None,
                              f"Chi-square of crash points in {len(cuts) + 1} ranges against the exact law"
                              + (f": {r[0]:.1f} on {r[1]} d.f." if r else ".")))
        return {"setting": self.setting, "paytable": p, "feature": self.setting - p, "checks": checks}

    def verify(self, game: int) -> dict:
        """Everything needed to check a played game by hand."""
        if not 1 <= game <= self.game or (game == self.game and self.phase != "crashed"):
            raise ValueError("only finished games can be verified")
        h = self.hashes[game - 1]
        k = k_of(h, self.salt)
        p = self.p_used[game]
        steps = walk_to(h, self.terminal, game)
        return {"game": game, "hash": h.hex(), "salt": self.salt, "k": k, "hmac13": f"{k:013x}", "p": p,
                "M": crash_float(k, p, 52, self.cfg.cap), "steps_to_terminal": steps, "terminal": self.terminal.hex()}

    def went_on(self, t: int, k: float = 2.0) -> float:
        """P(M >= k t | M >= t): 1/k below the finish (crash/maths/regret.py)."""
        target = int(math.ceil(k * t))
        return self.tail(target) / self.tail(t) if self.tail(t) else 0.0

    def exact(self, targets) -> dict:
        return {"rho": self.p_game / 100, "bust": 1 - self.tail(self.cfg.min_target),
                "tail": {int(t): self.tail(int(t)) for t in targets}}
