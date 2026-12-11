"""Result 6: scale-free regret. After a cash-out at t, how much further did the runner go?

Continuous model: P(M >= k t | M >= t) = (rho / kt) / (rho / t) = 1 / k, for every t.
Wherever you stop, the chance the runner goes twice as far is 1/2, ten times as far
1/10. Equivalently, the remaining time to the collapse is exponential with the same
rate r whatever the distance already run: the run is memoryless. Nothing before your
cash-out tells you anything about what follows it. Only the finish line breaks the
pattern: P(M >= C | M >= t) = t / C.

Used by the web page: after a cash-out, "the runner went on to X m" is shown next to
"the chance of reaching twice your distance was always 50%".
"""
from __future__ import annotations

from .distribution import CrashDistribution


def went_on(d: CrashDistribution, t: int, k: float) -> float:
    """Exact P(M >= k t | M >= t) on the hash grid (t in multiplier cents)."""
    target = int(k * t)
    return d.N(target) / d.N(t) if d.N(t) else 0.0


if __name__ == "__main__":
    d = CrashDistribution(97, 52, 4219500)
    print("P(runner reaches k x your cash-out | you cashed out at t), exact; continuous model 1/k")
    print("     t " + "".join(f"{'k = ' + str(k):>12}" for k in (2, 5, 10, 100)))
    for t in (101, 150, 200, 1000, 10000, 100000, 1000000):
        print(f"{t / 100:>8,.2f}x" + "".join(f"{went_on(d, t, k):>12.6f}" for k in (2, 5, 10, 100)))
