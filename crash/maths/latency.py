"""Result 5: latency and the "last look" attack. Why the spec prices cash-outs at server time.

Rule A (the spec): a manual cash-out is paid at the SERVER's multiplier when the
request arrives; a request arriving after the crash loses, whatever its timestamp.
A player with network delay L who clicks at multiplier m is paid floor(m e^{rL})
if the round survives that long: a different target, but still a stopping rule,
so the return is rho for every L. Lag costs nothing on average.

Rule B (the trap): honour the client's timestamp, accepting requests up to delta
seconds old. A client that fakes its timestamp waits for the crash broadcast and
then claims the last tick before it. If delta exceeds its round-trip delay this
always works, and it collects M - 0.01 whenever M >= 1.02:
    RTP_attack = E[(M - 0.01) 1{M >= 1.02}]   (about 11x the bet at rho = 97%).
Any timestamp grace larger than the network delay is therefore fatal, however small.
"""
from __future__ import annotations

from fractions import Fraction

from .distribution import CrashDistribution


def attack_rtp(d: CrashDistribution, bet_limit: int | None = None) -> Fraction:
    """Exact return per unit bet of the last-look attacker under rule B: payout min(M - 1, limit)
    cents of a multiplier for M >= 102 (the last tick before the crash; min target 1.01).
    `bet_limit` is the W limit for the bet (multiplier cents)."""
    cnt = d.counts().tolist()                 # #k with M = c, c = 100..C
    total = 0
    for i, n in enumerate(cnt):
        c = 100 + i
        if c >= 102 and n:
            pay = c - 1 if bet_limit is None else min(c - 1, bet_limit)
            total += n * pay
    return Fraction(total, 100 * d.space)


def honest_latency_rtp(d: CrashDistribution, target: int, delay_s: float, r: float) -> Fraction:
    """Rule A: a click at `target` that reaches the server delay_s later is paid at
    floor(target e^{r delay}) if M reaches it. Exact return (stays rho up to the hash grid)."""
    import math
    paid_at = math.floor(target * math.exp(r * delay_s))
    return d.rtp_target(min(paid_at, d.cap))
