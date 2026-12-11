"""Result 2: crash payoffs have Brownian covariance, and what it means for the operator.

Let X_t = t 1{M >= t}: what one unit bet with target t pays. As t grows, X_t is
the prize the player could collect, a martingale in t (stopping never changes
the return), so its increments are uncorrelated and
    Cov(X_s, X_t) = Var(X_{min(s,t)}) = rho min(s,t) - rho^2      (continuous model),
the covariance of Brownian motion with the multiplier as "time". Exactly, on the
hash grid: E[X_s X_t] = s t P(M >= max(s,t)) = min(s,t) RTP(max(s,t)), so
    Cov(X_s, X_t) = min(s,t) RTP(max(s,t)) - RTP(s) RTP(t),
and the correlation of two targets s <= t is about sqrt((s - rho) / (t - rho)).

Operator. For Poisson(lam) players per round, Var(round profit) = lam A + lam^2 B
(exposure.poisson_moments): A is what independent games such as slots have,
B = Var_M(E[b X | M]) is the common shock of the shared crash point. They are
equal at lam* = A / B players per round. Below lam* the operator diversifies like
a slot (sd ~ sqrt(lam)); above it the sd grows like lam: adding players adds
turnover but no diversification.
"""
from __future__ import annotations

import math

import numpy as np

from .distribution import CrashDistribution
from .exposure import poisson_moments
from .population import PlayerTypes


def rtp(d: CrashDistribution, c: int) -> float:
    return c * d.N(c) / (100.0 * d.space)


def cov_exact(d: CrashDistribution, s: int, t: int) -> float:
    """Cov(X_s, X_t) for targets s, t in multiplier cents, from the exact tail counts."""
    lo, hi = min(s, t), max(s, t)
    return lo / 100.0 * rtp(d, hi) - rtp(d, s) * rtp(d, t)


def cov_brownian(rho: float, s: float, t: float) -> float:
    """Continuous-model covariance rho min(s,t) - rho^2 (s, t as multipliers)."""
    return rho * min(s, t) - rho * rho


def corr_exact(d: CrashDistribution, s: int, t: int) -> float:
    return cov_exact(d, s, t) / math.sqrt(cov_exact(d, s, s) * cov_exact(d, t, t))


def crossover(types: PlayerTypes, d: CrashDistribution) -> dict:
    """A, B and lam* = A / B for a player population (money in euros)."""
    pm = poisson_moments(types, 1.0, d)                  # lam = 1: var_independent = A, var_common = B
    A, B = pm.var_independent, pm.var_common
    return {"A_eur2": A, "B_eur2": B, "lambda_star": A / B}


def scaling_table(types: PlayerTypes, d: CrashDistribution, lams) -> list[dict]:
    """sd of the round profit against the sd if players were independent, for several lam."""
    out = []
    for lam in lams:
        pm = poisson_moments(types, lam, d)
        out.append({"players": lam, "sd_eur": pm.sd, "sd_independent_eur": math.sqrt(pm.var_independent),
                    "ratio": pm.sd / math.sqrt(pm.var_independent), "common_share": pm.common_share,
                    "sd_per_euro_staked": pm.sd / pm.mean_stake})
    return out


def from_histogram(counts: np.ndarray, s: int, t: int) -> tuple[float, float]:
    """Sample Cov(X_s, X_t) from a crash-point histogram (counts for c = 100..C), and its
    standard error by the delta method on the two tail frequencies (multinomial)."""
    n = float(counts.sum())
    tail = np.cumsum(counts[::-1])[::-1] / n
    lo, hi = min(s, t), max(s, t)
    ps, pt, ph = tail[s - 100], tail[t - 100], tail[hi - 100]
    sm, tm = s / 100.0, t / 100.0
    cov = sm * tm * ph - sm * ps * tm * pt
    # gradient w.r.t. the cell probabilities of the three nested events, via a quick
    # Monte Carlo-free bound: treat cov as a function of (P(M >= lo), P(M >= hi))
    pl = tail[lo - 100]
    lom, him = lo / 100.0, hi / 100.0
    # cov = lom*him*ph - lom*him*pl*ph  (since {s,t} = {lo,hi})
    g_l, g_h = -lom * him * ph, lom * him * (1 - pl)
    # multinomial covariance of the two tail indicators: Var(1_l)=pl(1-pl), Var(1_h)=ph(1-ph), Cov=ph(1-pl)
    var = (g_l ** 2 * pl * (1 - pl) + g_h ** 2 * ph * (1 - ph) + 2 * g_l * g_h * ph * (1 - pl)) / n
    return cov, math.sqrt(var)


if __name__ == "__main__":
    import json
    from pathlib import Path

    from .config import load_config
    from .population import player_types, population_params
    from .streak import game_model

    cfg = load_config()
    d = CrashDistribution(cfg.p, cfg.bits, cfg.cap)
    rho = cfg.p / 100
    T = [150, 200, 500, 1000, 10000, 100000]
    print(f"Result 2: Cov(X_s, X_t) = rho min(s,t) - rho^2, RTP {cfg.p}%\n")
    print("Correlation between auto targets (exact; Brownian sqrt((s-rho)/(t-rho)) in brackets)")
    print("        " + "".join(f"{t / 100:>16,.1f}x" for t in T))
    rows = {}
    for s in T:
        row = []
        for t in T:
            c = corr_exact(d, s, t)
            lo, hi = min(s, t) / 100, max(s, t) / 100
            row.append((c, math.sqrt((lo - rho) / (hi - rho))))
        rows[s] = row
        print(f"{s / 100:>7,.1f}x" + "".join(f"  {c:7.4f} ({b:6.4f})" for c, b in row))
    worst = max(abs(cov_exact(d, s, t) - cov_brownian(rho, s / 100, t / 100)) for s in T for t in T)
    print(f"\nlargest |exact - Brownian| covariance over these targets: {worst:.2e}")
    hist = Path(__file__).resolve().parent.parent / "reports" / "sim_chain_97.bin"
    sim = []
    if hist.exists() and cfg.p == 97:
        counts = np.fromfile(hist, dtype="<u8").astype(np.float64)
        print("\nAgainst the 10^9-round hash-chain simulation:")
        for s, t in [(150, 200), (200, 1000), (500, 10000), (1000, 100000)]:
            c, se = from_histogram(counts, s, t)
            z = (c - cov_exact(d, s, t)) / se
            sim.append({"s": s, "t": t, "sim": c, "exact": cov_exact(d, s, t), "z": z})
            print(f"  Cov(X_{s / 100:g}, X_{t / 100:g}): sim {c:.5f}  exact {cov_exact(d, s, t):.5f}  z = {z:+.2f}")
    print("\nOperator: Var(round profit) = lam A + lam^2 B; crossover lam* = A / B")
    out = {"corr": {str(s): [c for c, _ in r] for s, r in rows.items()}, "max_dev_from_brownian": worst,
           "sim_check": sim, "variants": {}}
    lams = [10, 50, 100, 500, 1000, 5000]
    for v in ("base", "cautious", "aggressive", "whales"):
        dg, ty = game_model(cfg, v)          # the game as configured (training block: base p - 1, bonuses)
        co = crossover(ty, dg)
        tab = scaling_table(ty, dg, lams)
        out["variants"][v] = {**co, "table": tab}
        print(f"  {v:10s} lam* = {co['lambda_star']:6.1f} players/round;  sd / sd(independent): "
              + "  ".join(f"{r['players']}: {r['ratio']:.1f}x" for r in tab))
    sizes = population_params()["sizes"]
    p = Path(__file__).resolve().parent.parent / "reports" / "covariance.json"
    p.write_text(json.dumps(out, indent=1))
    print(f"\n(operator sizes in the config: {sizes})\nwritten {p.relative_to(p.parent.parent.parent)}")
