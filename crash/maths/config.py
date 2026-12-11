"""Crash configuration: loading and validation.

Units: money is integer cents; multipliers are integer hundredths ("multiplier
cents"), so 2.37x is 237 and the finish line 42,195.00x is 4,219,500. The RTP is
an integer percentage p, so rho = p/100 exactly.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "crash.json"


@dataclass(frozen=True)
class CrashConfig:
    game: str
    version: str
    p: int                      # RTP in whole percent: rho = p/100
    bits: int                   # bits of the hash used for U = k / 2**bits
    min_target: int             # smallest cash-out target (multiplier cents)
    cap: int                    # C, max multiplier (multiplier cents)
    max_win: int                # W, max win per bet (cents)
    round_limit: int            # R, max payout per round (cents)
    bets: tuple[int, ...]       # bet ladder (cents)
    study_bets: tuple[int, ...] # bets NOT offered, reported to show the rounding cost
    growth_rate: float          # r in m(t) = exp(r t), per second
    betting_window_s: float
    post_crash_pause_s: float
    rtp_versions: tuple[int, ...]

    @property
    def rho(self) -> Fraction:
        return Fraction(self.p, 100)

    @property
    def space(self) -> int:
        """Number of equally likely 52-bit values k."""
        return 1 << self.bits

    def with_rtp(self, p: int) -> "CrashConfig":
        d = self.__dict__.copy()
        d["p"] = p
        return CrashConfig(**d)

    def target_limit(self, bet: int) -> int:
        """Highest multiplier (cents) a bet of `bet` cents can reach: min(C, floor(W/bet))."""
        return min(self.cap, self.max_win * 100 // bet)


def load_config(path: str | Path = DEFAULT_PATH, rtp: int | None = None) -> CrashConfig:
    raw = json.loads(Path(path).read_text())
    versions = tuple(int(v) for v in raw["rtp_percent_versions"])
    p = int(rtp if rtp is not None else raw["rtp_percent_default"])
    cfg = CrashConfig(
        game=raw["game"],
        version=str(raw["version"]),
        p=p,
        bits=int(raw["hash_bits"]),
        min_target=int(raw["min_target_cents"]),
        cap=int(raw["max_multiplier_cents"]),
        max_win=int(raw["max_win_cents"]),
        round_limit=int(raw["round_payout_limit_cents"]),
        bets=tuple(int(b) for b in raw["bet_ladder_cents"]),
        study_bets=tuple(int(b) for b in raw.get("rounding_study_bets_cents", [])),
        growth_rate=float(raw["growth_rate_per_s"]),
        betting_window_s=float(raw["betting_window_s"]),
        post_crash_pause_s=float(raw["post_crash_pause_s"]),
        rtp_versions=versions,
    )
    validate(cfg)
    return cfg


def validate(cfg: CrashConfig) -> None:
    if not 1 <= cfg.p < 100:
        raise ValueError(f"RTP must be a whole percent in [1, 99], got {cfg.p}")
    if not 1 <= cfg.bits <= 52:
        raise ValueError("hash_bits must be in [1, 52]: k / 2**bits must be exact in a double")
    if cfg.min_target <= 100:
        raise ValueError("min target must exceed 1.00x")
    if cfg.min_target <= cfg.p:
        raise ValueError("min target (cents) must exceed p, so tail counts never saturate")
    if cfg.cap < cfg.min_target:
        raise ValueError("max multiplier below the min target")
    if cfg.cap >= 1 << 52:
        raise ValueError("max multiplier too large for exact doubles")
    if min(cfg.bets) <= 0 or cfg.max_win <= 0 or cfg.round_limit <= 0:
        raise ValueError("bets and limits must be positive")
    if list(cfg.bets) != sorted(set(cfg.bets)):
        raise ValueError("bet ladder must be strictly increasing")
    if any(b % 100 for b in cfg.bets):
        raise ValueError("bets must be whole currency units: bet x multiplier is then a whole "
                         "number of cents, so no payout is rounded and every strategy returns rho")
