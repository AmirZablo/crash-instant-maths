"""Optional streak bonus, "training block": n consecutive cash-outs at t0 or more pay B x the
smallest bet of the run; the run then restarts. A bust or a cash-out below t0 restarts it too.
Rounds without a bet do not count: the run is over the player's own bets, so sitting out never
breaks it. That costs nothing to price: the crash point is hidden and rounds are independent, so
choosing when to bet cannot change the success probability of a bet, and the RTP is per euro
staked. The base game runs at rho_base = setting - budget.

Optimal strategy (maximises the return per euro staked):
  * target t0 every round: a higher target lowers each round's success probability
    p = P(M >= t) without raising the bonus;
  * a constant bet: the bonus is B x the smallest bet of the run, so any bet above it
    adds stake returning only rho_base.
With position-dependent targets the expected rounds per completed block are
    E = (1 + p_0 + p_0 p_1 + ... + p_0...p_{n-2}) / (p_0 ... p_{n-1}),
minimised by p_j = P(M >= t0) for all j; with constant p this is (1 - p^n) / ((1 - p) p^n).
So the maximum RTP, which the spec must state, is
    RTP_max = rho_base + B p^n (1 - p) / (1 - p^n),     p = P(M >= t0) at rho_base.
B is set so the bonus costs exactly the budget (floored to 0.01, so RTP_max <= setting).
The bonus is bounded by the bet ladder: at most B x EUR 100.
"""
from __future__ import annotations

import math
from fractions import Fraction

import numpy as np

from .distribution import CrashDistribution


def block_rate(p: float, n: int) -> float:
    """Completed blocks per round for a player who succeeds each round with probability p."""
    return (1 - p) * p ** n / (1 - p ** n)


def expected_rounds(ps: list[float]) -> float:
    """Expected rounds per completed block with success probability ps[j] at run position j."""
    prod, num = 1.0, 0.0
    for p in ps:
        num += prod
        prod *= p
    return num / prod


def price(setting: int, n: int = 10, t0: int = 200, budget: int = 1, cap: int = 4219500) -> dict:
    """Base RTP, bonus multiple B and the resulting maximum RTP for an RTP setting (whole percents)."""
    base = setting - budget
    d = CrashDistribution(base, 52, cap)
    p = d.N(t0) / d.space
    rate = block_rate(p, n)
    B = math.floor(100 * (budget / 100) / rate) / 100
    rtp_max = float(d.rtp_target(t0)) + B * rate
    return {"setting": setting, "rho_base": base / 100, "n": n, "t0": t0 / 100, "p": p,
            "rounds_per_block": 1 / rate, "B": B, "bonus_rtp": B * rate, "rtp_max": rtp_max,
            "max_bonus_eur": B * 100}


def population_rtp(types, setting: int, n: int = 10, t0: int = 200, budget: int = 1, cap: int = 4219500) -> float:
    """Stake-weighted RTP of a population whose players each keep a constant target:
    players at t >= t0 earn the bonus at their own success rate, the others never do."""
    pr = price(setting, n, t0, budget, cap)
    d = CrashDistribution(setting - budget, 52, cap)
    w = types.prob * types.bet
    rtp = np.array([float(d.rtp_target(int(t))) + (pr["B"] * block_rate(d.N(int(t)) / d.space, n)
                                                    if t >= t0 else 0.0) for t in types.target])
    return float((w * rtp).sum() / w.sum())


def simulate_blocks(base: int, rounds: int, n: int = 10, t0: int = 200, seed: int = 1, cap: int = 4219500) -> int:
    """Blocks completed by a t0 player over `rounds` rounds, crash points drawn through the spec formula."""
    rng = np.random.default_rng(seed)
    k = rng.integers(0, 1 << 52, size=rounds, dtype=np.int64)
    m = np.minimum(np.maximum(np.floor(base / (1.0 - k / float(1 << 52))), 100), cap)
    win = (m >= t0).astype(np.int8)
    # lengths of runs of consecutive successes; each run of length L completes floor(L / n) blocks
    edges = np.flatnonzero(np.diff(np.concatenate(([0], win, [0]))))
    lengths = edges[1::2] - edges[0::2]
    return int((lengths // n).sum())


def with_block(types, setting: int, n: int = 10, t0: int = 200, budget: int = 1, cap: int = 4219500):
    """Player types with the training block: a player keeping a constant target t >= t0 completes a
    block on a given success with probability c_t = rate(p_t) / p_t (steady state: the streak position
    depends only on past rounds, so given M the bonuses are independent coin flips of B x bet)."""
    from dataclasses import replace
    pr = price(setting, n, t0, budget, cap)
    d = CrashDistribution(setting - budget, 52, cap)
    p = np.array([d.N(int(t)) / d.space for t in types.target])
    ok = types.target >= t0
    c = np.zeros(len(p))
    c[ok] = np.array([block_rate(x, n) / x for x in p[ok]])
    bonus = np.where(ok, np.round(pr["B"] * types.bet), 0).astype(np.int64)
    return replace(types, bonus=bonus, bonus_p=c)


def game_model(cfg, variant: str = "base", block: bool | None = None):
    """(crash distribution, player types) of the game as configured: with the training block on,
    the crash formula runs at setting - budget and successful bets can complete blocks."""
    import json
    from .config import DEFAULT_PATH
    from .population import player_types
    sb = json.loads(DEFAULT_PATH.read_text()).get("streak_bonus", {})
    on = sb.get("enabled", False) if block is None else block
    ty = player_types(cfg, variant)
    if not on:
        return CrashDistribution(cfg.p, cfg.bits, cfg.cap), ty
    n, t0, budget = sb["n"], sb["min_target_cents"], sb["budget_percent"]
    return CrashDistribution(cfg.p - budget, cfg.bits, cfg.cap), with_block(ty, cfg.p, n, t0, budget, cfg.cap)


if __name__ == "__main__":
    from .config import load_config
    from .population import player_types
    cfg = load_config()
    print("Streak bonus 'training block': 10 consecutive cash-outs at 2x or more pay B x the smallest bet")
    print(f"{'setting':>8} {'base':>6} {'P(win)':>8} {'1 block in':>11} {'B':>7} {'RTP max':>9} {'max bonus':>10} {'base-pop RTP':>13}")
    for s in cfg.rtp_versions:
        pr = price(s)
        pop = population_rtp(player_types(cfg.with_rtp(s)), s)
        print(f"{s:>7}% {100 * pr['rho_base']:>5.0f}% {pr['p']:>8.4f} {pr['rounds_per_block']:>11,.0f} "
              f"{pr['B']:>6.2f}x {100 * pr['rtp_max']:>8.4f}% {pr['max_bonus_eur']:>9,.0f}€ {100 * pop:>12.3f}%")
