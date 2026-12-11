"""Operator exposure in Hive Plinko: every ball is the player's own.

Each ball's path is drawn for one bet, so balls are independent (several balls in the air
included). With lambda balls a round the profit's variance is lambda * Var(Z), and the
Lundberg coefficient solves E[exp(-gamma Z)] = 1 for ONE ball's profit Z: the bankroll for a
given ruin probability does not depend on traffic. Honey is counted as paid with the ball
(bet * h_k): the jars only delay it, so this keeps its full weight in the tail.

    python -m plinko.maths.exposure
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

from .game import DEFAULT_PATH, PlinkoConfig, build_table, honey_rates, load_config, max_bet, prob


def ball_mix(cfg: PlinkoConfig) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(probability, stake, payout) of every (bet, rows, risk, bucket) outcome, euros."""
    pop = json.loads(DEFAULT_PATH.read_text())["population"]
    bw = np.array(pop["bet_weights"], float); bw /= bw.sum()
    rw = {int(n): float(v) for n, v in pop["rows_weights"].items()}
    kw = {r: float(v) for r, v in pop["risk_weights"].items()}
    rs, ks = sum(rw.values()), sum(kw.values())
    w, st, pay = [], [], []
    for b, wb in zip(cfg.bets, bw):
        for n, wn in rw.items():
            h = honey_rates(cfg, n) if cfg.honey_on else [0] * (n + 1)
            for r, wr in kw.items():
                t = build_table(n, r, cfg.p_game)
                bb = min(b, max_bet(cfg, t))
                for k in range(n + 1):
                    w.append(wb * wn / rs * wr / ks * float(prob(n, k)))
                    st.append(bb / 100)
                    pay.append(bb * (t[k] / 100 + float(h[k])) / 100)
    return np.array(w), np.array(st), np.array(pay)


def report(cfg: PlinkoConfig | None = None) -> dict:
    cfg = cfg or load_config()
    w, st, pay = ball_mix(cfg)
    z = st - pay
    stake, mu = float(w @ st), float(w @ z)
    var = float(w @ z ** 2) - mu * mu

    def f(g):
        return float(w @ np.exp(-g * z)) - 1
    hi = 1e-9
    while f(hi) < 0:
        hi *= 2
    gamma = brentq(f, hi / 2, hi, xtol=1e-30, rtol=1e-12)
    bank = math.log(100) / gamma
    sizes = json.loads(DEFAULT_PATH.read_text())["population"]["sizes"]
    return {"rtp_setting": cfg.p, "paytable_rtp": cfg.p_game, "mean_bet_eur": stake,
            "population_rtp": 1 - mu / stake, "sd_per_ball_eur": math.sqrt(var),
            "bankroll_ruin_1pct_eur": bank, "diffusion_bankroll_eur": var * math.log(100) / (2 * mu),
            "sizes": {k: {"balls_per_round": lam, "sd_per_round_eur": math.sqrt(lam * var),
                          "bankroll_ruin_1pct_eur": bank} for k, lam in sizes.items()}}


if __name__ == "__main__":
    r = report()
    print(f"paytable {r['paytable_rtp']}%, population RTP {r['population_rtp']:.4%} (honey included), "
          f"mean bet EUR {r['mean_bet_eur']:.2f}, sd per ball EUR {r['sd_per_ball_eur']:,.1f}")
    print(f"bankroll for 1% ruin: EUR {r['bankroll_ruin_1pct_eur']:,.0f} at any traffic "
          f"(diffusion rule EUR {r['diffusion_bankroll_eur']:,.0f})")
    out = Path(__file__).resolve().parents[1] / "reports" / "exposure.json"
    out.write_text(json.dumps(r, indent=1))
    print(f"written {out}")
