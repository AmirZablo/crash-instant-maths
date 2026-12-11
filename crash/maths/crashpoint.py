"""The crash point as a pure function of the 52-bit value k.

U = k / 2**B with k uniform on {0, ..., 2**B - 1} (B = 52). Write n = 2**B - k,
so n is uniform on {1, ..., 2**B} and 1 - U = n / 2**B. With rho = p/100,

    spec (IEEE-754 binary64, as Bustabit and Stake compute it):
        x = k / 2**B        exact (k < 2**53)
        d = 1.0 - x         exact (= n / 2**B)
        q = p / d           ONE correctly rounded division
        M = clamp(floor(q), 100, C)          (multiplier cents)

    exact rational version (reference):
        M = clamp(floor(p * 2**B / n), 100, C)

The two differ only when p * 2**B / n lies just below an integer c and the
division rounds up to c; distribution.py counts those k exactly. IEEE 754
rounds every division the same way on every conforming platform, so the spec
formula is reproducible.

A certified build may supply U from a lab-certified RNG instead of the hash
chain; this mapping does not change.
"""
from __future__ import annotations

import math


def crash_float(k: int, p: int, bits: int, cap: int) -> int:
    """Crash point in multiplier cents, by the spec's double-precision formula."""
    x = k / (1 << bits)          # int / int: correctly rounded, here exact
    q = p / (1.0 - x)
    return min(cap, max(100, math.floor(q)))


def crash_exact(k: int, p: int, bits: int, cap: int) -> int:
    """Crash point in multiplier cents, exact rational arithmetic."""
    n = (1 << bits) - k
    return min(cap, max(100, (p << bits) // n))


def crash_point(k: int, p: int, bits: int, cap: int, mode: str = "float") -> int:
    if mode == "float":
        return crash_float(k, p, bits, cap)
    if mode == "exact":
        return crash_exact(k, p, bits, cap)
    raise ValueError(f"unknown mode {mode!r}")
