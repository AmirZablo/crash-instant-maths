"""Exact distribution of the crash point, by counting the 2**B values of k.

Tail counts N(c) = #{k : M >= c} for c in multiplier cents. P(M >= c) = N(c) / 2**B
exactly. With P = p * 2**B and n = 2**B - k uniform on {1..2**B}:

Exact rational mapping. M >= c  <=>  P / n >= c  <=>  n <= P / c, so

    N_exact(c) = floor(P / c)                      (101 <= c <= C; c > p)

Spec mapping (IEEE double). floor(fl(P / n)) >= c  <=>  fl(P / n) >= c  <=>
P / n >= m_c, where m_c is the midpoint between c and the double just below it
(a tie rounds to c, whose significand is even). If 2**e <= c < 2**(e+1), the gap
below c is 2**(e-52), or 2**(e-53) when c = 2**e exactly. So m_c = c - 2**-s with
s = 53 - e (54 - e for a power of two), and

    N_float(c) = floor(P * 2**s / (c * 2**s - 1)).

N_float(c) - N_exact(c) is 0 or 1. It is 1 exactly when n0 = N_exact(c) + 1
satisfies n0 * (c * 2**s - 1) <= P * 2**s, i.e. when r * 2**s <= n0 with
r = n0 * c - P = c - (P mod c). (n0 + 1 never qualifies, as 2**s * c >= 2**53.)

For c <= 100, N(c) = 2**B (M >= 1.00 always); for c > C, N(c) = 0 (the cap).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np


# ------------------------------------------------------------- scalar reference
def tail_exact(c: int, p: int, bits: int, cap: int) -> int:
    if c <= 100:
        return 1 << bits
    if c > cap:
        return 0
    return min(1 << bits, (p << bits) // c)


def _shift(c: int) -> int:
    e = c.bit_length() - 1
    return (54 - e) if c == 1 << e else (53 - e)


def tail_float(c: int, p: int, bits: int, cap: int) -> int:
    if c <= 100:
        return 1 << bits
    if c > cap:
        return 0
    s = _shift(c)
    return min(1 << bits, (p << (bits + s)) // ((c << s) - 1))


# ------------------------------------------------------------- full distribution
@dataclass
class CrashDistribution:
    """Tail counts for every multiplier cent from 100 to C, as int64 arrays."""
    p: int
    bits: int
    cap: int
    mode: str = "float"
    c: np.ndarray = field(init=False, repr=False)       # 100, 101, ..., C
    tail: np.ndarray = field(init=False, repr=False)    # N(c)

    def __post_init__(self):
        if self.mode not in ("float", "exact"):
            raise ValueError(self.mode)
        if not 0 < self.p <= 100 or self.cap >= 1 << 52:
            raise ValueError("need p <= 100 and C < 2**52")
        P = self.p << self.bits                          # < 2**59: fits int64
        cs = np.arange(101, self.cap + 1, dtype=np.int64)
        n_exact = P // cs
        if self.mode == "float":
            e = np.frexp(cs.astype(np.float64))[1].astype(np.int64) - 1   # exact for ints < 2**53
            s = 53 - e + (cs == (np.int64(1) << e))
            r = cs - (P % cs)
            n_exact = n_exact + ((r << s) <= n_exact + 1)
        self.c = np.concatenate(([100], cs))
        self.tail = np.concatenate(([1 << self.bits], np.minimum(n_exact, 1 << self.bits)))

    # ---- basic quantities
    @property
    def space(self) -> int:
        return 1 << self.bits

    def N(self, c: int) -> int:
        """Tail count N(c) = #{k : M >= c}, any integer c."""
        if c <= 100:
            return self.space
        if c > self.cap:
            return 0
        return int(self.tail[c - 100])

    def prob_at_least(self, c: int) -> Fraction:
        return Fraction(self.N(c), self.space)

    def counts(self) -> np.ndarray:
        """#{k : M = c} for c = 100..C (sums to 2**B)."""
        return self.tail - np.concatenate((self.tail[1:], [0]))

    def prob_bust(self, min_target: int) -> Fraction:
        """P(M < min target): every bet in the round loses."""
        return 1 - self.prob_at_least(min_target)

    def mean_cents(self) -> Fraction:
        """E[M] in multiplier cents, exact: sum over c >= 1 of P(M >= c)."""
        total = 100 * self.space + sum(self.tail[1:].tolist())
        return Fraction(total, self.space)

    def mean_log(self) -> float:
        """E[ln M] (M as a multiplier), to double precision."""
        cnt = self.counts().astype(np.float64)
        lg = np.log(self.c.astype(np.float64) / 100.0)
        return math.fsum((cnt * lg).tolist()) / self.space

    def median_cents(self) -> int:
        """Smallest c with P(M <= c) >= 1/2."""
        # P(M <= c) = 1 - N(c+1)/2**B >= 1/2  <=>  N(c+1) <= 2**(B-1)
        nxt = np.concatenate((self.tail[1:], [0]))
        return int(self.c[np.argmax(nxt <= self.space // 2)])

    # ---- returns
    def rtp_target(self, c: int) -> Fraction:
        """Return per unit bet of an auto cash-out at c (no money rounding)."""
        return Fraction(c * self.N(c), 100 * self.space)

    def rtp_bet(self, bet: int, c: int, limit: int | None = None) -> Fraction:
        """Return of a `bet`-cent bet with target c; payout floored to the cent.

        `limit` is the highest reachable multiplier (min(C, floor(W/bet))): a
        higher target is cashed out there automatically.
        """
        if limit is not None:
            c = min(c, limit)
        payout = bet * c // 100
        return Fraction(payout * self.N(c), bet * self.space)

    def target_deficits(self) -> np.ndarray:
        """Exact rho - RTP(c) for every target c = 101..C, in units of 1 / (100 * 2**B).

        rho - RTP(c) = (P - c N(c)) / (100 * 2**B) with P = p * 2**B. In exact
        mode P - c N(c) = P mod c is in [0, c); in float mode it can be negative
        (a k raised by one cent pushes the return just above rho).
        """
        P = self.p << self.bits
        return P - self.c[1:] * self.tail[1:]             # |.| <= C: fits int64

    def bet_deficits(self, bet: int, limit: int) -> np.ndarray:
        """Exact rho - RTP for a `bet`-cent bet at every target 101..C, in units of
        1 / (100 * bet * 2**B): payout floored to the cent, forced cash-out at `limit`.

        With c' = min(c, limit): bet * (P - c' N(c')) + ((bet c') mod 100) * N(c').
        """
        cs = np.minimum(self.c[1:], limit)
        n = self.tail[cs - 100]
        P = self.p << self.bits
        return bet * (P - cs * n) + ((bet * cs) % 100) * n   # < 2**63 for bet <= 10**6


def float_vs_exact(p: int, bits: int, cap: int) -> dict:
    """Where the spec's double formula and the exact formula disagree.

    Each disagreeing k gets a crash point one cent higher under the double
    formula; it is counted at exactly one c, so the number of such k is
    sum_c (N_float(c) - N_exact(c)).
    """
    f = CrashDistribution(p, bits, cap, "float")
    x = CrashDistribution(p, bits, cap, "exact")
    diff = f.tail - x.tail
    where = f.c[diff != 0]
    n_k = int(diff.sum())
    # Effect on the return of target c: + c * diff(c) / (100 * 2**B); largest one:
    eff = (f.c * diff).max() if n_k else 0
    return {
        "k_values_that_differ": n_k,
        "probability": Fraction(n_k, 1 << bits),
        "cents_where_differs": where.tolist(),
        "largest_rtp_effect_any_target": Fraction(int(eff), 100 << bits),
        "mean_effect_cents": Fraction(n_k, 1 << bits),
    }
