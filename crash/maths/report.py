"""Exact headline figures for one RTP version: the calculator's report.

Every probability and return is an exact Fraction from the tail counts; floats
appear only for display and for E[ln M] (a logarithm).
"""
from __future__ import annotations

import math
from fractions import Fraction

import numpy as np

from .config import CrashConfig
from .distribution import CrashDistribution, float_vs_exact

TARGETS = [101, 105, 110, 125, 150, 200, 300, 500, 1000, 10000, 100000, 1000000, 4219500]
BET_TARGETS = [101, 105, 110, 125, 150, 200, 300, 500, 1000]


def _raw_below_one(cfg: CrashConfig, mode: str) -> Fraction:
    """P(unclamped crash point < 1.00x): the rounds raised to 1.00 by the clamp."""
    P = cfg.p << cfg.bits
    if mode == "exact":
        n = P // 100
    else:  # same midpoint rule as distribution.tail_float, for c = 100
        e = 100 .bit_length() - 1
        s = 53 - e
        n = (P << s) // ((100 << s) - 1)
    return 1 - Fraction(min(n, cfg.space), cfg.space)


def compute(cfg: CrashConfig, mode: str = "float") -> dict:
    d = CrashDistribution(cfg.p, cfg.bits, cfg.cap, mode)
    rho, S = cfg.rho, cfg.space

    # ---- crash point
    bust = d.prob_bust(cfg.min_target)
    below_one = _raw_below_one(cfg, mode)
    p_finish = d.prob_at_least(cfg.cap)
    crash = {
        "p_bust": bust,
        "p_bust_from_clamp_below_1": below_one,
        "p_bust_at_exactly_1": bust - below_one,
        "p_finish": p_finish,
        "finish_1_in": 1 / p_finish,
        "mean_multiplier": d.mean_cents() / 100,
        "median_multiplier": Fraction(d.median_cents(), 100),
        "mean_log_multiplier": d.mean_log(),
        "tail": {c: d.prob_at_least(c) for c in TARGETS},
    }

    # ---- return of every auto target (no money rounding): rho - (P mod c) / (100 * 2**B) in exact mode
    rtp_t = {c: d.rtp_target(c) for c in TARGETS}
    D = d.target_deficits()                      # exact, units 1/(100 * 2**B)
    i_lo, i_hi = int(np.argmax(D)), int(np.argmin(D))
    c_lo, c_hi = int(d.c[1 + i_lo]), int(d.c[1 + i_hi])
    targets = {
        "rtp": rtp_t,
        "min": (c_lo, d.rtp_target(c_lo)),
        "max": (c_hi, d.rtp_target(c_hi)),
        "targets_above_rho": int((D < 0).sum()),
    }

    # ---- each bet size: money rounding (floor to the cent) and the max-win limit W
    bets = {}
    for b in cfg.bets + cfg.study_bets:
        lim = cfg.target_limit(b)
        j = int(np.argmax(d.bet_deficits(b, lim)))
        c_min = int(d.c[1 + j])
        bets[b] = {
            "target_limit": lim,
            "rtp": {c: d.rtp_bet(b, c, lim) for c in BET_TARGETS},
            "min": (c_min, d.rtp_bet(b, c_min, lim)),
            "lossless": b % 100 == 0,
            "offered": b in cfg.bets,
        }

    # ---- time: m(t) = exp(r t)
    r = cfg.growth_rate
    run = crash["mean_log_multiplier"] / r
    cycle = run + cfg.betting_window_s + cfg.post_crash_pause_s
    per_day = 86400 / cycle
    pf = float(p_finish)
    timing = {
        "seconds_to": {m: math.log(m) / r for m in (2, 10, 100, 1000, cfg.cap / 100)},
        "mean_run_s": run,
        "cycle_s": cycle,
        "rounds_per_day": per_day,
        "p_finish_in_a_day": -math.expm1(per_day * math.log1p(-pf)),
        "days_between_finishes": 1 / (pf * per_day),
    }

    # ---- checks
    checks = {
        "counts sum to 2**B": int(sum(d.counts().tolist())) == S,
        "rho - RTP(target) < 1e-9 for every target": float(rho - targets["min"][1]) < 1e-9,
        ("every target returns <= rho" if mode == "exact" else
         "RTP(target) - rho < 1e-15 for every target"):
            (targets["max"][1] <= rho) if mode == "exact" else float(targets["max"][1] - rho) < 1e-15,
        "offered bets lose nothing to rounding": all(
            bets[b]["rtp"][c] == d.rtp_target(min(c, bets[b]["target_limit"]))
            for b in cfg.bets for c in BET_TARGETS),
    }
    out = {"config": {"p": cfg.p, "bits": cfg.bits, "cap": cfg.cap, "mode": mode},
           "crash": crash, "targets": targets, "bets": bets, "timing": timing, "checks": checks}
    if mode == "float":
        out["float_vs_exact"] = float_vs_exact(cfg.p, cfg.bits, cfg.cap)
    return out


def to_jsonable(x):
    """Fractions become {"exact": "a/b", "value": float}."""
    if isinstance(x, Fraction):
        return {"exact": f"{x.numerator}/{x.denominator}", "value": float(x)}
    if isinstance(x, dict):
        return {str(k): to_jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_jsonable(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    return x
