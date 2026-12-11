"""Relic Mines: configuration, exact paytable and the journal's price.

A 5x5 floor of 25 stones hides m traps (m = 1..24, the chamber depth). After k safe
steps the multiplier is

    x(m, k) = rho * C(25, k) / C(25 - m, k) = rho / P(m, k),

where P(m, k) = C(25 - m, k) / C(25, k) is the chance that k steps are all safe.
Multipliers are exact rationals; a payout is floor(bet * x) to the cent.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from fractions import Fraction
from math import comb
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "mines.json"


@dataclass(frozen=True)
class MinesConfig:
    game: str
    version: str
    tiles: int
    mines: tuple[int, int]          # (min, max)
    p: int                          # RTP setting in whole percent
    rtp_versions: tuple[int, ...]
    bets: tuple[int, ...]           # cents
    max_win: int                    # W, cents
    journal_on: bool
    journal_threshold: int          # multiplier cents
    journal_budget: int             # percentage points

    @property
    def p_game(self) -> int:
        """RTP of the paytable: the setting, less the journal's budget when the journal is on."""
        return self.p - (self.journal_budget if self.journal_on else 0)

    def with_rtp(self, p: int) -> "MinesConfig":
        return replace(self, p=p)


def load_config(path: str | Path = DEFAULT_PATH, rtp: int | None = None) -> MinesConfig:
    raw = json.loads(Path(path).read_text())
    j = raw.get("journal", {})
    cfg = MinesConfig(
        game=raw["game"], version=str(raw["version"]), tiles=int(raw["tiles"]),
        mines=(int(raw["mines_min"]), int(raw["mines_max"])),
        p=int(rtp if rtp is not None else raw["rtp_percent_default"]),
        rtp_versions=tuple(int(v) for v in raw["rtp_percent_versions"]),
        bets=tuple(int(b) for b in raw["bet_ladder_cents"]), max_win=int(raw["max_win_cents"]),
        journal_on=bool(j.get("enabled", False)), journal_threshold=int(j.get("threshold_cents", 2000)),
        journal_budget=int(j.get("budget_percent", 1)))
    if not (1 <= cfg.mines[0] <= cfg.mines[1] < cfg.tiles):
        raise ValueError("mine range must lie in [1, tiles - 1]")
    if any(b % 100 for b in cfg.bets) or list(cfg.bets) != sorted(set(cfg.bets)):
        raise ValueError("bets must be whole currency units, strictly increasing")
    return cfg


# ---------------------------------------------------------------- paytable (exact)
def survival(m: int, k: int, n: int = 25) -> Fraction:
    """P(the first k steps are all safe) with m traps among n stones."""
    return Fraction(comb(n - m, k), comb(n, k))


def multiplier(p: int, m: int, k: int, n: int = 25) -> Fraction:
    """x(m, k) = rho / P(m, k). k = 0 gives rho (cashing out before any step is not allowed)."""
    return Fraction(p, 100) / survival(m, k, n)


def shown(x: Fraction) -> int:
    """The multiplier as displayed, rounded down to 0.01, in multiplier cents."""
    return int(x * 100)


def payout(bet: int, x: Fraction) -> int:
    """floor(bet * x) in cents."""
    return int(bet * x)


def next_safe(m: int, k: int, n: int = 25) -> Fraction:
    """Chance that the next step is safe after k safe steps: (n - m - k) / (n - k)."""
    return Fraction(n - m - k, n - k)


def k_max(bet: int, p: int, m: int, W: int, n: int = 25) -> int:
    """Steps a bet may take before W forces the cash-out: the largest k with payout <= W."""
    k = 0
    while k < n - m and payout(bet, multiplier(p, m, k + 1, n)) <= W:
        k += 1
    return k


def cell_rtp(bet: int, p: int, m: int, k: int, n: int = 25) -> Fraction:
    """Exact return of 'stop after k steps' with the payout floored to the cent."""
    return Fraction(payout(bet, multiplier(p, m, k, n)), bet) * survival(m, k, n)


def mirror(m: int, k: int, n: int = 25) -> tuple[int, int] | None:
    """The (m', k') = (k, m) cell with the same multiplier and odds, when it exists."""
    return (k, m) if (m, k) != (k, m) and 1 <= k <= n - 1 and 1 <= m <= n - k else None


# ---------------------------------------------------------------- the journal
def medal_step(p_game: int, m: int, threshold: int, n: int = 25) -> int | None:
    """Fewest steps in chamber m whose multiplier reaches the threshold (None if none does)."""
    for k in range(1, n - m + 1):
        if shown(multiplier(p_game, m, k, n)) >= threshold:
            return k
    return None


@dataclass(frozen=True)
class JournalPrice:
    p_game: int
    steps: dict[int, int]           # chamber -> cheapest medal step k*
    bets: Fraction                  # expected bets to fill the journal at cheapest play
    B: Fraction                     # bonus, times the smallest medal bet


def journal_price(cfg: MinesConfig) -> JournalPrice:
    """Price of the full journal.

    A bet in chamber m earns its medal with probability at most P(m, k*), reached by aiming
    straight for k*. With predictable bets b_i, E[stake in m] = E[b of the medal] / P(m, k*)
    (optional stopping), so E[stake] >= E[smallest medal bet] * sum_m 1/P(m, k*). Setting
    B = budget * sum_m 1/P(m, k*) keeps the bonus at most `budget` of the stake for every
    strategy, so the RTP never exceeds the setting.
    """
    p = cfg.p - cfg.journal_budget
    lo, hi = cfg.mines
    steps = {m: medal_step(p, m, cfg.journal_threshold, cfg.tiles) for m in range(lo, hi + 1)}
    if any(k is None for k in steps.values()):
        raise ValueError("some chamber cannot reach the journal threshold")
    bets = sum((1 / survival(m, k, cfg.tiles) for m, k in steps.items()), Fraction(0))
    return JournalPrice(p, steps, bets, Fraction(cfg.journal_budget, 100) * bets)


if __name__ == "__main__":
    cfg = load_config()
    print(f"{cfg.game}: RTP setting {cfg.p}%, paytable at {cfg.p_game}%")
    top = max(((multiplier(cfg.p_game, m, k), m, k) for m in range(1, 25) for k in range(1, 26 - m)))
    print(f"top multiplier {float(top[0]):,.2f}x at m = {top[1]}, k = {top[2]}")
    worst = min((cell_rtp(b, cfg.p_game, m, k), b, m, k) for b in cfg.bets
                for m in range(1, 25) for k in range(1, k_max(b, cfg.p_game, m, cfg.max_win) + 1))
    print(f"worst cell RTP after cent rounding: {float(worst[0]):.5%} (bet {worst[1] / 100:.0f}, m = {worst[2]}, k = {worst[3]})")
    jp = journal_price(cfg)
    print(f"journal: {float(jp.bets):,.1f} bets at cheapest play, B = {float(jp.B):.2f}x the smallest medal bet")
