"""Auditing the RTP setting from the public crash history alone.

Continuous model. With P(M >= c) = rho / c, a round busts (M < 1.01) with
probability q = 1 - rho/1.01 and otherwise has P(M >= c | no bust) = 1.01 / c,
which does not involve rho. So the likelihood of n rounds with B busts is
    L(rho) = (rho/1.01)^(n-B) (1 - rho/1.01)^B  x  (terms free of rho):
the bust count B is a sufficient statistic, and the Fisher information per round is
    I(rho) = 1 / (rho (1.01 - rho))      (25.8 at rho = 0.97),
which B attains. Equivalently: the cleanest RTP signal is whether a 1.01x
cash-out would have won. A target t observes only t 1{M >= t}, whose
information is 1 / (rho (t - rho)): about 26 times less at t = 2.

Exact model. On the real 52-bit grid the conditional distribution given no bust
depends on p very slightly (floors of p 2^52 / c); `conditional_kl` measures it
exactly, as the information a round's non-bust value adds. It is negligible.

Telling settings apart. B ~ Binomial(n, q_p). For two settings the exact
Neyman-Pearson test needs `rounds_to_tell` rounds; for all five, the maximum-
likelihood classifier picks the p whose q_p best fits B/n, with an exactly
computable accuracy `accuracy(n)`.

Caveat. In a provably fair game anyone can recompute the crash points from the
hashes with each candidate p, so the setting is visible directly. This audit is
for crash games that publish only the crash history (e.g. certified-RNG builds).
"""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import binom, norm

from .distribution import CrashDistribution


def bust_prob(p: int, bits: int = 52, cap: int = 4219500, min_target: int = 101) -> float:
    """Exact P(M < 1.01) for RTP p% (spec double formula)."""
    d = CrashDistribution(p, bits, cap)
    return 1 - d.N(min_target) / d.space


def fisher_info(rho: float) -> float:
    """Fisher information about rho per round (continuous model): 1 / (rho (1.01 - rho))."""
    return 1 / (rho * (1.01 - rho))


def target_info(rho: float, t: float) -> float:
    """Information about rho from t 1{M >= t} (one auto target t): 1 / (rho (t - rho))."""
    return 1 / (rho * (t - rho))


def mean_info(d: CrashDistribution, d_hi: CrashDistribution, drho: float) -> float:
    """Information from the crash point's mean: (dE[M]/drho)^2 / Var(M), by finite difference."""
    def mom(dd):
        pr = dd.counts().astype(np.float64) / dd.space
        m = dd.c / 100.0
        e = float((pr * m).sum())
        return e, float((pr * m * m).sum()) - e * e
    e0, v0 = mom(d)
    e1, _ = mom(d_hi)
    return ((e1 - e0) / drho) ** 2 / v0


def conditional_kl(p: int, q: int, bits: int = 52, cap: int = 4219500, min_target: int = 101) -> float:
    """KL divergence (nats) between the crash point's distributions given no bust, settings p vs q.

    This is the expected log-likelihood ratio a non-bust round contributes, i.e.
    the information beyond the bust count. In the continuous model it is 0.
    """
    a, b = CrashDistribution(p, bits, cap), CrashDistribution(q, bits, cap)
    i0 = min_target - 100
    ca = a.counts()[i0:].astype(np.float64) / a.N(min_target)
    cb = b.counts()[i0:].astype(np.float64) / b.N(min_target)
    m = ca > 0
    return float((ca[m] * np.log(ca[m] / cb[m])).sum())


def bust_kl(qa: float, qb: float) -> float:
    """KL (nats per round) between bust indicators: the information the bust count carries."""
    return qa * math.log(qa / qb) + (1 - qa) * math.log((1 - qa) / (1 - qb))


def rounds_to_tell(q0: float, q1: float, alpha: float = 0.05, beta: float = 0.05) -> int:
    """Smallest n for which an exact one-sided binomial test on B tells q0 (H0) from q1 > q0
    with level alpha and power 1 - beta: some k has P0(B >= k) <= alpha and P1(B < k) <= beta."""
    def ok(n: int) -> bool:
        k = int(binom.isf(alpha, n, q0)) + 1          # smallest k with P0(B >= k) <= alpha
        while binom.sf(k - 1, n, q0) > alpha:
            k += 1
        return binom.cdf(k - 1, n, q1) <= beta
    z = norm.isf(alpha) * math.sqrt(q0 * (1 - q0)) + norm.isf(beta) * math.sqrt(q1 * (1 - q1))
    n = max(10, int((z / (q1 - q0)) ** 2 * 0.8))      # start below the normal approximation
    while not ok(n):
        n += max(1, n // 200)
    while n > 1 and ok(n - 1):                         # step back to the smallest
        n -= 1
    return n


def _boundaries(n: int, qs: list[float]) -> list[float]:
    """B thresholds between adjacent settings (qs increasing): B above t_j favours q_{j+1}."""
    out = []
    for a, b in zip(qs[:-1], qs[1:]):
        out.append(n * math.log((1 - a) / (1 - b)) / math.log(b * (1 - a) / (a * (1 - b))))
    return out


def accuracy(n: int, qs: list[float]) -> list[float]:
    """Exact P(the maximum-likelihood classifier names the true setting), for each true q in qs
    (qs increasing), after n rounds."""
    t = _boundaries(n, qs)
    acc = []
    for j, q in enumerate(qs):
        lo = math.floor(t[j - 1]) + 1 if j > 0 else 0       # B > t_{j-1}
        hi = math.floor(t[j]) if j < len(t) else n          # B <= t_j
        acc.append(float(binom.cdf(hi, n, q) - (binom.cdf(lo - 1, n, q) if lo > 0 else 0.0)))
    return acc


def rounds_for_accuracy(qs: list[float], target: float) -> int:
    """Smallest n (to 1%) at which every setting is identified with probability >= target."""
    n = 100
    while min(accuracy(n, qs)) < target:
        n = int(n * 1.05) + 1
    lo, hi = n // 2, n
    while hi - lo > max(1, hi // 100):
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if min(accuracy(mid, qs)) < target else (lo, mid)
    return hi


def posterior(busts: int, n: int, qs: list[float]) -> list[float]:
    """Posterior over the settings (uniform prior) after n rounds with `busts` busts."""
    ll = np.array([busts * math.log(q) + (n - busts) * math.log(1 - q) for q in qs])
    w = np.exp(ll - ll.max())
    return (w / w.sum()).tolist()


def report(versions: list[int], rounds_per_day: float, slot_sigma: float = 9.94) -> dict:
    """All audit figures for the RTP versions (the slot's sigma per spin is for comparison)."""
    q = {p: bust_prob(p) for p in versions}
    order = sorted(versions, reverse=True)                 # q increasing
    qs = [q[p] for p in order]
    pairs = {}
    for a, b in zip(sorted(versions)[1:], sorted(versions)[:-1]):    # (97, 96), ...
        n = rounds_to_tell(q[a], q[b])
        z = 2 * norm.isf(0.05)
        slot_n = (z * slot_sigma / ((a - b) / 100)) ** 2
        pairs[f"{a} vs {b}"] = {"rounds": n, "days": n / rounds_per_day, "slot_spins_same_test": slot_n,
                                "cond_kl_beyond_busts": conditional_kl(a, b), "bust_kl": bust_kl(q[b], q[a])}
    d97, d98 = CrashDistribution(97, 52, 4219500), CrashDistribution(98, 52, 4219500)
    curve = {n: dict(zip(order, accuracy(n, qs))) for n in (1000, 2000, 5000, 10000, 20000)}
    n95, n99 = rounds_for_accuracy(qs, 0.95), rounds_for_accuracy(qs, 0.99)
    return {
        "bust_prob": q,
        "fisher_info_97": fisher_info(0.97),
        "info_ratio_vs_target_2x": fisher_info(0.97) / target_info(0.97, 2.0),
        "info_ratio_vs_mean_multiplier": fisher_info(0.97) / mean_info(d97, d98, 0.01),
        "pairwise_tests": pairs,
        "classify_all": {"rounds_95": n95, "days_95": n95 / rounds_per_day,
                         "rounds_99": n99, "days_99": n99 / rounds_per_day, "accuracy_curve": curve},
    }


if __name__ == "__main__":
    import json
    from pathlib import Path

    from .config import load_config
    from .report import compute
    cfg = load_config()
    rpd = compute(cfg)["timing"]["rounds_per_day"]
    r = report(list(cfg.rtp_versions), rpd)
    print("RTP audit from the crash history alone (bust = M < 1.01x)")
    print("  P(bust): " + ", ".join(f"{p}% -> {100 * v:.4f}%" for p, v in r["bust_prob"].items()))
    print(f"  Fisher information about rho at 97%: {r['fisher_info_97']:.2f} per round = 1/(rho(1.01-rho))")
    print(f"  the bust count is {r['info_ratio_vs_target_2x']:.1f}x as informative as watching 2x cash-outs, "
          f"{r['info_ratio_vs_mean_multiplier']:,.0f}x as the average crash point")
    print("  exact binomial test, alpha = beta = 5%:")
    for k, v in r["pairwise_tests"].items():
        print(f"    {k}: {v['rounds']:,} rounds ({v['days']:.1f} days); a sigma-{9.94} slot needs "
              f"{v['slot_spins_same_test']:,.0f} spins.  Information beyond busts: {v['cond_kl_beyond_busts']:.1e} "
              f"nats/round vs {v['bust_kl']:.1e} from busts")
    c = r["classify_all"]
    print(f"  naming the setting among {list(r['bust_prob'])} (max likelihood): every setting right with "
          f"P >= 95% after {c['rounds_95']:,} rounds ({c['days_95']:.1f} days), 99% after {c['rounds_99']:,} "
          f"({c['days_99']:.1f} days)")
    for n, acc in c["accuracy_curve"].items():
        print(f"    n = {n:>6,}: " + "  ".join(f"{p}%: {100 * a:5.1f}%" for p, a in acc.items()))
    out = Path(__file__).resolve().parent.parent / "reports" / "audit.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(r, indent=1, default=str))
    print(f"\nwritten {out.relative_to(out.parent.parent.parent)}")
