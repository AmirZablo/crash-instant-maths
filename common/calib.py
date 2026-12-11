"""Calibration checks shared by the three game engines (pure Python: it runs in Pyodide).

Each engine's `calibration()` returns a list of checks, each {"name", "status", "text"} with status
"ok", "wait" (too little play to say), "warn" (unusual: p < 0.001) or "fail" (the engine's own
tables or law do not return the advertised RTP). The page shows them behind a badge.
"""
from __future__ import annotations

import math

ALARM = 0.001          # a session result this unlikely is flagged (about 1 session in 1,000 by chance)


def norm_p(z: float) -> float:
    """Two-sided p-value of a standard normal z."""
    return math.erfc(abs(z) / math.sqrt(2))


def chi2_sf(x: float, k: int) -> float:
    """P(chi^2_k >= x): the regularised upper incomplete gamma Q(k/2, x/2)."""
    if x <= 0:
        return 1.0
    a, y = k / 2, x / 2
    if y < a + 1:                                   # series for P, then Q = 1 - P
        term = s = 1 / a
        n = a
        for _ in range(500):
            n += 1
            term *= y / n
            s += term
            if term < s * 1e-15:
                break
        return max(0.0, 1 - s * math.exp(-y + a * math.log(y) - math.lgamma(a)))
    b, c, d = y + 1 - a, 1e300, 1 / (y + 1 - a)     # continued fraction for Q (Lentz)
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d
        h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return h * math.exp(-y + a * math.log(y) - math.lgamma(a))


def pooled_chi2(obs: list[int], probs: list[float], min_expected: float = 5.0) -> tuple[float, int] | None:
    """Pearson chi^2 of counts against probabilities, pooling neighbours (in the order given) until each
    group expects at least min_expected; (statistic, degrees of freedom), or None if fewer than 2 groups."""
    n = sum(obs)
    groups, o, e = [], 0, 0.0
    for x, p in zip(obs, probs):
        o, e = o + x, e + n * p
        if e >= min_expected:
            groups.append((o, e))
            o, e = 0, 0.0
    if e > 0 and groups:
        go, ge = groups[-1]
        groups[-1] = (go + o, ge + e)
    if len(groups) < 2:
        return None
    return sum((a - b) ** 2 / b for a, b in groups), len(groups) - 1


def session(name: str, n: int, n_min: int, unit: str, p: float | None, text: str) -> dict:
    """A session check: wait until n_min units of play, then flag p < ALARM."""
    if n < n_min or p is None:
        return {"name": name, "status": "wait", "session": True,
                "text": f"{n:,} {unit} so far; the test needs {n_min:,}. {text}"}
    st = "ok" if p >= ALARM else "warn"
    verdict = (f"consistent with the advertised odds (p = {p:.3f})" if st == "ok" else
               f"unusual (p = {p:.4f}): this happens by chance about once in {round(1 / max(p, 1e-12)):,} "
               f"sessions; if it persists over more play, report it")
    return {"name": name, "status": st, "session": True, "text": f"{n:,} {unit}: {verdict}. {text}"}

