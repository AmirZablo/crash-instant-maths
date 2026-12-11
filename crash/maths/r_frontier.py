"""Result 4: the round limit R cuts the operator's tail at no cost in RTP.

Forced cash-out at R is a stopping rule, so every player's return stays rho
(exposure.round_exposure keeps E[payout] = rho x stake for every population).
What R changes is the distribution of the operator's round result. For each R:

  * P(R triggers) per round: the price, paid in player experience (forced cash-outs);
  * the round loss's 99.9% value-at-risk and expected shortfall;
  * the Lundberg coefficient gamma(R): E[exp(-gamma Z)] = 1 with Z the round profit,
    hence the bankroll for a 1% / 0.1% risk of ruin, ln(100)/gamma, ln(1000)/gamma.

All three come from the same sampled populations (conditional Monte Carlo): each
population's round distribution is exact, so E[exp(-gamma Z)] is the average of
exact per-population sums. With R = infinity the result must match the closed
form of exposure.lundberg_gamma, which checks the method.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.optimize import brentq
from scipy.special import logsumexp

from .distribution import CrashDistribution
from .exposure import nice_ceil, round_exposure
from .population import PlayerTypes, sample_population


def pooled(pops, R, d: CrashDistribution):
    """Round profits (euros) and weights pooled over the sampled populations, plus trigger rates."""
    zs, ws, trig, pay, stake = [], [], [], 0.0, 0.0
    n = len(pops)
    for b, t in pops:
        ex = round_exposure(b, t, R, d)
        zs.append((ex.stake - ex.values) / 100.0)
        ws.append(ex.probs / n)
        trig.append(ex.p_trigger)
        pay += ex.mean_payout / n
        stake += ex.stake / n
    z, w = np.concatenate(zs), np.concatenate(ws)
    o = np.argsort(z)
    return z[o], w[o], np.array(trig), pay / stake


def loss_var_es(z: np.ndarray, w: np.ndarray, level: float) -> tuple[float, float]:
    """VaR and ES of the loss -Z at `level`, from a discrete distribution sorted by z (ascending)."""
    cw = np.cumsum(w)
    tail = 1 - level
    i = int(np.searchsorted(cw, tail))            # worst outcomes first: z ascending = loss descending
    var = -z[i]
    # ES: mean loss over the worst `tail` probability mass (split the boundary atom)
    mass_before = cw[i - 1] if i > 0 else 0.0
    es = (-(z[:i] * w[:i]).sum() + (tail - mass_before) * var) / tail
    return float(var), float(es)


def gamma_pooled(z: np.ndarray, w: np.ndarray) -> float:
    """Lundberg coefficient of the pooled round profit: log E[exp(-gamma Z)] = 0, gamma > 0."""
    lw = np.log(np.maximum(w, 1e-300))
    f = lambda g: float(logsumexp(lw - g * z))     # noqa: E731
    hi = 1e-9
    while f(hi) < 0:
        hi *= 2
    lo = hi / 2
    while f(lo) >= 0:
        lo /= 2
    return brentq(f, lo, hi, xtol=1e-30, rtol=1e-12)


def frontier(types: PlayerTypes, lam: float, d: CrashDistribution, n_pop: int = 400, seed: int = 1,
             R_values=None) -> list[dict]:
    rng = np.random.default_rng(seed)
    pops = [sample_population(types, lam, rng) for _ in range(n_pop)]
    if R_values is None:
        mx = max(round_exposure(b, t, None, d).max_payout for b, t in pops) / 100
        st = np.mean([b.sum() for b, _ in pops]) / 100
        R_values, r = [], nice_ceil(5 * st)
        while r < mx:
            R_values.append(int(r * 100))
            r = nice_ceil(r * 1.3)
        R_values.append(None)
    rows = []
    for R in R_values:
        z, w, trig, rtp = pooled(pops, R, d)
        g = gamma_pooled(z, w)
        v, e = loss_var_es(z, w, 0.999)
        rows.append({
            "R_eur": None if R is None else R / 100,
            "p_trigger": float(trig.mean()), "p_trigger_se": float(trig.std(ddof=1) / math.sqrt(len(trig))),
            "rtp": rtp, "VaR999_eur": v, "ES999_eur": e, "worst_loss_eur": float(-z[0]),
            "gamma": g, "bankroll_1pct_eur": math.log(100) / g, "bankroll_0p1pct_eur": math.log(1000) / g,
        })
    return rows


if __name__ == "__main__":
    import json
    from pathlib import Path

    from .config import load_config
    from .exposure import lundberg_gamma
    from .population import player_types, population_params

    from .streak import game_model
    cfg = load_config()
    d, _ = game_model(cfg)        # crash formula as configured (training block on: one point lower)
    ty = player_types(cfg)        # cash-outs only: R caps cash-outs; the block's bonus (about +4% bankroll) is not included
    out = {"_note": f"base game at {d.p}% (cash-outs only; the training-block bonus is not a cash-out and is excluded)"}
    print(f"Result 4: R cuts the tail at zero RTP cost (crash formula at {d.p}%, base population, cash-outs only)")
    for size, lam in population_params()["sizes"].items():
        rows = frontier(ty, lam, d)
        out[size] = rows
        g_exact = lundberg_gamma(ty, lam, d)
        print(f"\n{size} operator ({lam} players/round). Check, R = none: gamma {rows[-1]['gamma']:.4e} "
              f"(closed form {g_exact:.4e})")
        print(f"  {'R':>12} {'R triggers':>18} {'RTP':>9} {'VaR99.9':>11} {'ES99.9':>11} {'worst':>11} "
              f"{'ruin 1%':>12} {'ruin 0.1%':>12}")
        for r in rows:
            Rs = "none" if r["R_eur"] is None else f"{r['R_eur']:,.0f}"
            tr = "never" if r["p_trigger"] == 0 else f"1 in {1 / r['p_trigger']:,.0f}"
            print(f"  {Rs:>12} {tr:>18} {100 * r['rtp']:8.4f}% {r['VaR999_eur']:>11,.0f} {r['ES999_eur']:>11,.0f} "
                  f"{r['worst_loss_eur']:>11,.0f} {r['bankroll_1pct_eur']:>12,.0f} {r['bankroll_0p1pct_eur']:>12,.0f}")
    p = Path(__file__).resolve().parent.parent / "reports" / "r_frontier.json"
    p.write_text(json.dumps(out, indent=1))
    print(f"\nwritten {p.relative_to(p.parent.parent.parent)}")
