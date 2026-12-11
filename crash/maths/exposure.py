"""Operator exposure: the round's payout depends only on the crash point M.

Money in cents, multipliers in multiplier cents, probabilities P(M >= c) = N(c)/2**B
from the exact tail counts (here as doubles: relative error ~1e-16).

1. A FIXED population (bets b_i, effective targets t_i). Before the crash, at
   multiplier m the players with t_i <= m have been paid b_i t_i and the others
   hold positions worth b_i m, so the potential payout is
       P(m) = sum_{t_i <= m} b_i t_i + m * sum_{t_i > m} b_i,
   continuous and increasing in m. The round limit R cashes everybody still in
   out at m_R = the largest grid m with P(m) <= R. Then the payout is the step
   function Pay(M) = paid(M) for M < m_R and P(m_R) for M >= m_R, and its
   distribution is exact: one atom per distinct target below m_R, plus m_R.
   (Forced cash-out is a stopping rule: every player's return stays rho.)

2. A RANDOM population: Poisson(lam) players, each an independent draw from
   the finite player-type distribution. Conditional on M the payout is compound
   Poisson, which gives, without R, exactly:
       E[Z]   = lam E[b (1 - X)]                       (Z = stake - payout, profit)
       Var[Z] = lam E[b^2 (1 - X)^2]  +  lam^2 Var_M(g(M)),   g(M) = E[b X | M]
   where X = t 1{M >= t} is the player's multiplier payout. The first term is
   what independent games (slots) have; the second, the COMMON SHOCK of a shared
   M, grows with lam^2 and dominates for large operators. Var_M(g) uses
   E[g^2] = sum_ij a_i a_j P(M >= max(t_i, t_j)), a_i = w_i b_i t_i,
   which is Cov(X_s, X_t) = rho min(s,t) - rho^2 summed over the population.

3. Ruin (Cramer-Lundberg). With iid round profits Z (E[Z] > 0), the probability
   that a bankroll u is ever exhausted is at most exp(-gamma u), where gamma > 0
   solves E[exp(-gamma Z)] = 1. Conditional on M the compound Poisson MGF is
       E[exp(-gamma Z) | M] = exp(lam (phi_M(gamma) - 1)),
       phi_M(gamma) = E[exp(-gamma b (1 - X))]  over one player,
   so E[exp(-gamma Z)] is an exact finite sum over the segments of M between
   consecutive distinct targets.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq
from scipy.special import logsumexp

from .distribution import CrashDistribution
from .population import PlayerTypes


def tail_prob(d: CrashDistribution, c: np.ndarray) -> np.ndarray:
    """P(M >= c) for an array of multiplier cents (c may exceed C)."""
    c = np.asarray(c, dtype=np.int64)
    out = np.zeros(c.shape, dtype=np.float64)
    ok = c <= d.cap
    cc = np.clip(c[ok], 100, d.cap)
    out[ok] = d.tail[cc - 100] / float(d.space)
    return out


# ---------------------------------------------------------------- 1. fixed population
@dataclass
class RoundExposure:
    stake: int                 # cents
    values: np.ndarray         # payout atoms (cents), increasing
    probs: np.ndarray          # their probabilities
    m_r: int | None            # forced cash-out multiplier (cents); None: R cannot trigger
    p_trigger: float           # P(M >= m_R)
    max_payout: int            # payout if M reaches C (after R)

    def profit_tail(self, x: float) -> float:
        """P(operator loses more than x cents in the round) = P(payout - stake > x)."""
        return float(self.probs[self.values - self.stake > x].sum())

    @property
    def mean_payout(self) -> float:
        return float((self.values * self.probs).sum())


def round_exposure(b: np.ndarray, t: np.ndarray, R: int | None, d: CrashDistribution) -> RoundExposure:
    """Exact payout distribution of one round with bets b and effective targets t (R >= stake)."""
    stake = int(b.sum())
    if len(b) == 0:
        return RoundExposure(0, np.zeros(1, np.int64), np.ones(1), None, 0.0, 0)
    u, inv = np.unique(t, return_inverse=True)
    stake_at = np.bincount(inv, weights=b).astype(np.int64)            # stake cashing out at u_j
    paid = np.cumsum(stake_at * u // 100)                                # paid(u_j): exact, bets are whole units
    running = stake - np.cumsum(stake_at)                                # stake still in just after u_j
    pot = paid + u * running // 100                                      # P(u_j)  (P is continuous)
    # segment j (j = -1: below u_0) has P(m) = paid_j + m running_j / 100
    paid_m = np.concatenate(([0], paid))
    run_m = np.concatenate(([stake], running))
    m_r = None
    if R is not None and pot[-1] > R:                                    # pot[-1] = largest possible payout
        js = int(np.argmax(pot > R))                                     # first target where P exceeds R
        m_r = int((R - paid_m[js]) * 100 // run_m[js])                   # in [u_{js-1}, u_js)
        m_r = max(m_r, 100)
    if m_r is None:
        starts = np.concatenate(([100], u))
        vals = np.concatenate(([0], paid))
    else:
        keep = u < m_r                                                   # = the first js targets
        starts = np.concatenate(([100], u[keep], [m_r]))
        forced = int(paid_m[js]) + m_r * int(run_m[js]) // 100
        vals = np.concatenate(([0], paid[keep], [forced]))
    pt = tail_prob(d, starts)
    probs = pt - np.append(pt[1:], 0.0)
    p_trig = float(pt[-1]) if m_r is not None else 0.0
    return RoundExposure(stake, vals.astype(np.int64), probs, m_r, p_trig, int(vals[-1]))


# ---------------------------------------------------------------- 2. random population, closed form
@dataclass
class PoissonMoments:
    lam: float
    mean_stake: float          # euros
    mean_profit: float         # euros
    var_independent: float     # euros^2: lam E[b^2 (1 - X)^2]
    var_common: float          # euros^2: lam^2 Var_M(g(M))

    @property
    def sd(self) -> float:
        return float(np.sqrt(self.var_independent + self.var_common))

    @property
    def common_share(self) -> float:
        return self.var_common / (self.var_independent + self.var_common)


def poisson_moments(types: PlayerTypes, lam: float, d: CrashDistribution) -> PoissonMoments:
    b = types.bet / 100.0
    t = types.target / 100.0
    w = types.prob
    p = tail_prob(d, types.target)
    bon, c = _bonus(types)
    e_b = float((w * b).sum())
    e_pay = float((w * (b * t + c * bon) * p).sum())
    win_sq = (1 - c) * (b * (1 - t)) ** 2 + c * (b * (1 - t) - bon) ** 2
    e_sq = float((w * (b * b * (1 - p) + p * win_sq)).sum())
    # E[g(M)^2] = sum_ij a_i a_j P(M >= max(t_i, t_j)), a = w (b t + expected bonus); sort by t
    o = np.argsort(types.target, kind="stable")
    a, ps = (w * (b * t + c * bon))[o], p[o]
    before = np.cumsum(a) - a                                            # sum over j earlier in the order
    e_g2 = float((a * ps * (a + 2 * before)).sum())
    return PoissonMoments(lam, lam * e_b, lam * (e_b - e_pay), lam * e_sq, lam * lam * (e_g2 - e_pay ** 2))


def _bonus(types: PlayerTypes):
    """Training-block bonus per type (euros) and its probability given a success (zeros if off)."""
    if types.bonus is None:
        z = np.zeros(len(types.prob))
        return z, z
    return types.bonus / 100.0, types.bonus_p


# ---------------------------------------------------------------- 3. Lundberg coefficient
class _Segments:
    """M split into segments between consecutive distinct effective targets."""

    def __init__(self, types: PlayerTypes, d: CrashDistribution):
        o = np.argsort(types.target, kind="stable")
        self.b = types.bet[o] / 100.0
        self.t = types.target[o] / 100.0
        self.w = types.prob[o]
        bon, c = _bonus(types)
        self.bon, self.c = bon[o], c[o]
        u, first = np.unique(types.target[o], return_index=True)
        self.first = first                                               # type index where each u starts
        starts = np.concatenate(([100], u))
        pt = tail_prob(d, starts)
        self.logp = np.log(np.maximum(pt - np.append(pt[1:], 0.0), 1e-300))
        self.nseg = len(starts)

    def log_mgf(self, gamma: float, lam: float) -> float:
        """log E[exp(-gamma Z)] for Poisson(lam) players."""
        lose = self.w * np.exp(-gamma * self.b)                          # player lost: Z_i = b
        base = -gamma * self.b * (1 - self.t)                            # player won: Z_i = b (1 - t) ...
        win = self.w * np.exp(base) * (1 - self.c + self.c * np.exp(gamma * self.bon))   # ... minus a bonus w.p. c
        # segment k (k = 0: M below every target; k >= 1: M in [u_{k-1}, u_k)) : types before first[k-1] won
        cw = np.concatenate(([0.0], np.cumsum(win)))
        cl = np.concatenate(([0.0], np.cumsum(lose)))
        idx = np.concatenate(([0], np.append(self.first[1:], len(self.w))))
        phi = cw[idx] + (cl[-1] - cl[idx])
        return float(logsumexp(self.logp + lam * (phi - 1.0)))


def lundberg_gamma(types: PlayerTypes, lam: float, d: CrashDistribution) -> float:
    """Adjustment coefficient gamma (per euro): E[exp(-gamma Z)] = 1, gamma > 0."""
    seg = _Segments(types, d)
    f = lambda g: seg.log_mgf(g, lam)                                    # noqa: E731
    hi = 1e-9
    while f(hi) < 0:
        hi *= 2
        if hi > 1:
            raise RuntimeError("no adjustment coefficient found")
    lo = hi / 2
    while f(lo) >= 0 and lo > 1e-300:
        lo /= 2
    return brentq(f, lo, hi, xtol=1e-30, rtol=1e-12)


# ---------------------------------------------------------------- R: conditional Monte Carlo over populations
def r_scan(types: PlayerTypes, lam: float, d: CrashDistribution, R_values: list[int],
           n_pop: int, seed: int = 1, loss_levels: list[int] = ()) -> dict:
    """For each R: P(R triggers in a round) and P(round loss > x), averaged over
    n_pop sampled populations; each population's probabilities are exact
    (conditional Monte Carlo), so the only noise is from the populations."""
    from .population import sample_population
    rng = np.random.default_rng(seed)
    pops = [sample_population(types, lam, rng) for _ in range(n_pop)]
    out = {}
    for R in R_values:
        trig = np.empty(n_pop)
        worst = np.empty(n_pop)
        tails = np.empty((n_pop, len(loss_levels)))
        for i, (b, t) in enumerate(pops):
            ex = round_exposure(b, t, R, d)
            trig[i] = ex.p_trigger
            worst[i] = ex.max_payout - ex.stake
            tails[i] = [ex.profit_tail(x) for x in loss_levels]
        out[R] = {
            "p_trigger": float(trig.mean()),
            "p_trigger_se": float(trig.std(ddof=1) / np.sqrt(n_pop)),
            "worst_loss_mean": float(worst.mean()),
            "worst_loss_p99": float(np.quantile(worst, 0.99)),
            "p_loss_above": {x: float(tails[:, j].mean()) for j, x in enumerate(loss_levels)},
        }
    return out


# ---------------------------------------------------------------- R calculator
NICE = (1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5)


def nice_ceil(x_eur: float) -> float:
    """Smallest 'round' amount (1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5 x 10^k euros) >= x."""
    k = math.floor(math.log10(max(x_eur, 1.0)))
    for scale in (10 ** k, 10 ** (k + 1)):
        for m in NICE:
            if m * scale >= x_eur - 1e-9:
                return m * scale
    return 10 ** (k + 2)


def trigger_rate(pops, R: int, d: CrashDistribution) -> tuple[float, float]:
    """Mean P(R triggers) over sampled populations, and its standard error."""
    p = np.array([round_exposure(b, t, R, d).p_trigger for b, t in pops])
    return float(p.mean()), float(p.std(ddof=1) / math.sqrt(len(p)))


@dataclass
class RCalibration:
    rate: float                 # target: P(R triggers) per round
    R_eur: float                # smallest R (to EUR 1) whose upper 2-sigma trigger rate <= target
    R_nice_eur: float           # rounded up to a round amount: the value to configure
    p_trigger_at_nice: float
    se_at_nice: float
    mean_stake_eur: float
    max_payout_p50_eur: float   # payout if M reaches C, median over populations
    max_payout_p99_eur: float


def calibrate_R(types: PlayerTypes, lam: float, d: CrashDistribution, rate: float = 1e-5,
                n_pop: int = 400, seed: int = 1) -> RCalibration:
    """The R calculator: smallest R with P(R triggers per round) <= rate (upper 2-sigma bound).

    P(trigger) falls as R rises, so bisect on R over a fixed set of sampled
    populations (common random numbers); each population's probability is exact.
    """
    from .population import sample_population
    rng = np.random.default_rng(seed)
    pops = [sample_population(types, lam, rng) for _ in range(n_pop)]
    full = [round_exposure(b, t, None, d) for b, t in pops]
    maxpay = np.array([e.max_payout for e in full], dtype=np.float64)
    stake = np.array([e.stake for e in full], dtype=np.float64)
    ok = lambda R: (lambda m, s: m + 2 * s <= rate)(*trigger_rate(pops, R, d))   # noqa: E731
    lo, hi = int(stake.max()), int(maxpay.max()) + 1          # hi: R never triggers
    if ok(lo):
        hi = lo
    while hi - lo > 100:                                      # to the euro
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if ok(mid) else (mid, hi)
    R_nice = int(nice_ceil(hi / 100) * 100)
    m, s = trigger_rate(pops, R_nice, d)
    return RCalibration(rate, hi / 100, R_nice / 100, m, s, float(stake.mean()) / 100,
                        float(np.median(maxpay)) / 100, float(np.quantile(maxpay, 0.99)) / 100)
