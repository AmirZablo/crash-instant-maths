"""Operator exposure in Relic Mines: every round is the player's own.

Unlike crash, where one crash point settles every bet in the round, each Mines board is
drawn for one player. Bets are independent, so with lambda players a round the profit's
variance is lambda * Var(Z) and the Lundberg coefficient solves E[exp(-gamma Z)] = 1 for ONE
bet's profit Z: the bankroll for a given ruin probability does not depend on traffic.
(The journal bonus is left out: it is rare and capped at 1 point of RTP.)

    python -m mines.maths.exposure
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq

from .game import DEFAULT_PATH, MinesConfig, k_max, load_config, multiplier, payout, shown, survival


@dataclass(frozen=True)
class BetMix:
    w: np.ndarray        # probability of each (bet, chamber, target) type
    bet: np.ndarray      # euros
    pay: np.ndarray      # euros paid if the bet survives its steps
    p: np.ndarray        # chance it survives


def bet_mix(cfg: MinesConfig) -> BetMix:
    pop = json.loads(DEFAULT_PATH.read_text())["population"]
    bw = np.array(pop["bet_weights"], float); bw /= bw.sum()
    mw = {int(m): float(v) for m, v in pop["mines_weights"].items()}
    tw = {int(t): float(v) for t, v in pop["target_weights"].items()}
    ms, ts = sum(mw.values()), sum(tw.values())
    rows = []
    for b, wb in zip(cfg.bets, bw):
        for m, wm in mw.items():
            for t, wt in tw.items():
                k = next((k for k in range(1, 26 - m) if shown(multiplier(cfg.p_game, m, k)) >= t), 25 - m)
                k = min(k, k_max(b, cfg.p_game, m, cfg.max_win))
                rows.append((wb * wm / ms * wt / ts, b / 100, payout(b, multiplier(cfg.p_game, m, k)) / 100,
                             float(survival(m, k))))
    a = np.array(rows)
    return BetMix(a[:, 0], a[:, 1], a[:, 2], a[:, 3])


def moments(x: BetMix) -> tuple[float, float, float]:
    """(mean stake, mean operator profit, variance of profit) of one bet."""
    win = x.bet - x.pay                        # operator's profit if the bet survives
    e = float((x.w * (x.p * win + (1 - x.p) * x.bet)).sum())
    e2 = float((x.w * (x.p * win ** 2 + (1 - x.p) * x.bet ** 2)).sum())
    return float((x.w * x.bet).sum()), e, e2 - e * e


def lundberg_bankroll(x: BetMix, ruin: float = 0.01) -> float:
    def f(g):
        return float((x.w * (x.p * np.exp(-g * (x.bet - x.pay)) + (1 - x.p) * np.exp(-g * x.bet))).sum()) - 1
    hi = 1e-9
    while f(hi) < 0:
        hi *= 2
    return math.log(1 / ruin) / brentq(f, hi / 2, hi, xtol=1e-30, rtol=1e-12)


def report(cfg: MinesConfig | None = None) -> dict:
    cfg = cfg or load_config()
    x = bet_mix(cfg)
    stake, mu, var = moments(x)
    bank = lundberg_bankroll(x)
    sizes = json.loads(DEFAULT_PATH.read_text())["population"]["sizes"]
    return {"rtp_setting": cfg.p, "paytable_rtp": cfg.p_game, "mean_bet_eur": stake,
            "population_rtp": 1 - mu / stake, "sd_per_bet_eur": math.sqrt(var),
            "bankroll_ruin_1pct_eur": bank,
            "diffusion_bankroll_eur": var * math.log(100) / (2 * mu),
            "sizes": {k: {"players_per_round": lam, "sd_per_round_eur": math.sqrt(lam * var),
                          "bankroll_ruin_1pct_eur": bank} for k, lam in sizes.items()}}


if __name__ == "__main__":
    r = report()
    print(f"paytable {r['paytable_rtp']}%, population RTP {r['population_rtp']:.4%}, mean bet EUR {r['mean_bet_eur']:.2f}, "
          f"sd per bet EUR {r['sd_per_bet_eur']:,.0f}")
    print(f"bankroll for 1% ruin: EUR {r['bankroll_ruin_1pct_eur']:,.0f} at any traffic "
          f"(diffusion rule EUR {r['diffusion_bankroll_eur']:,.0f})")
    for k, s in r["sizes"].items():
        print(f"  {k:>7}: {s['players_per_round']:>5} players/round, sd/round EUR {s['sd_per_round_eur']:,.0f}")
    from pathlib import Path
    out = Path(__file__).resolve().parents[1] / "reports" / "exposure.json"
    out.write_text(json.dumps(r, indent=1))
    print(f"written {out}")
