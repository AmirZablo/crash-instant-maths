"""Exposure report:  python -m crash.maths.exposure_report [--rtp 97] [--pops 400]

The game is modelled as configured: with the training block on, the crash formula runs one
point lower and successful bets can complete blocks (crash/maths/streak.py, game_model).
For each operator size (Poisson mean players per round) and population variant:
moments per round (exact, closed form), the share of variance due to the shared
crash point, the Lundberg bankroll for a 1% / 0.1% risk of ruin (without R),
normal approximations for losing days and weeks, and the round limit R:
P(R triggers) per round and the smallest round-number R meeting the criterion
(upper 2-sigma bound of P(trigger) below 1e-5), from the R calculator. Writes crash/reports/exposure_<p>.json.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from scipy.stats import norm

from .config import load_config
from .distribution import CrashDistribution
from .exposure import calibrate_R, lundberg_gamma, poisson_moments, r_scan
from .population import population_params, player_types
from .report import compute
from .streak import game_model

REPORTS = Path(__file__).resolve().parent.parent / "reports"
TRIGGER_MAX = 1e-5


def _one_in(p: float) -> str:
    return "never" if p <= 0 else f"1 in {1 / p:,.0f}"


def size_block(cfg, d, types, lam: float, rounds_day: float, n_pop: int, R_cur: int) -> dict:
    pm = poisson_moments(types, lam, d)
    g = lundberg_gamma(types, lam, d)
    mu, sd = pm.mean_profit, pm.sd
    out = {
        "players_per_round": lam,
        "stake_per_round_eur": pm.mean_stake,
        "profit_per_round_eur": mu,
        "sd_per_round_eur": sd,
        "common_shock_share_of_variance": pm.common_share,
        "sd_if_independent_eur": math.sqrt(pm.var_independent),
        "lundberg_gamma_per_eur": g,
        "bankroll_ruin_1pct_eur": math.log(100) / g,
        "bankroll_ruin_0p1pct_eur": math.log(1000) / g,
    }
    for name, n in (("day", rounds_day), ("week", 7 * rounds_day)):
        out[f"normal_p_losing_{name}"] = float(norm.cdf(-mu * n / (sd * math.sqrt(n))))
        out[f"profit_per_{name}_eur"] = mu * n
        out[f"sd_per_{name}_eur"] = sd * math.sqrt(n)
    # R: the configured value, and the R calculator's value for this operator
    cal = calibrate_R(types, lam, d, TRIGGER_MAX, n_pop)
    grid = sorted({R_cur, int(cal.R_nice_eur * 100)})
    scan = r_scan(types, lam, d, grid, n_pop, loss_levels=[int(x * 100) for x in (1e4, 1e5, 1e6)])
    out["R_current"] = {"R_eur": R_cur / 100, **scan[R_cur]}
    out["R_suggested_eur"] = cal.R_nice_eur
    out["R_calibration"] = cal.__dict__
    out["R_scan"] = {str(R / 100): v for R, v in scan.items()}
    return out


def main(rtp: int | None, n_pop: int, variants: list[str]) -> dict:
    cfg = load_config(rtp=rtp)
    rounds_day = compute(cfg)["timing"]["rounds_per_day"]
    sizes = population_params()["sizes"]
    rep = {"rtp_percent": cfg.p, "base_rtp_percent": game_model(cfg)[0].p,
           "training_block": game_model(cfg)[1].bonus is not None, "rounds_per_day": rounds_day, "R_current_eur": cfg.round_limit / 100,
           "trigger_criterion": TRIGGER_MAX, "variants": {}}
    for v in variants:
        d, types = game_model(cfg, v)       # the game as configured (training block on: base p - 1, bonuses)
        rep["variants"][v] = {"mean_bet_eur": types.mean_bet / 100, "sizes": {}}
        for name, lam in sizes.items():
            rep["variants"][v]["sizes"][name] = size_block(cfg, d, types, lam, rounds_day, n_pop, cfg.round_limit)
    show(rep)
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"exposure_{cfg.p}.json"
    out.write_text(json.dumps(rep, indent=1))
    print(f"\nwritten {out.relative_to(REPORTS.parent.parent)}")
    return rep


def show(rep: dict) -> None:
    print(f"\n=== Exposure, RTP {rep['rtp_percent']}%, {rep['rounds_per_day']:,.0f} rounds/day, "
          f"current R = EUR {rep['R_current_eur']:,.0f}")
    for v, vb in rep["variants"].items():
        print(f"\n--- population '{v}' (mean bet EUR {vb['mean_bet_eur']:.2f})")
        print(f"  {'size':>7} {'stake/rd':>10} {'profit/rd':>10} {'sd/rd':>10} {'shock':>6} "
              f"{'ruin 1%':>12} {'ruin 0.1%':>12} {'P(lose day)':>11} {'P(lose wk)':>10}   R now: trigger"
              f"           R suggested")
        for s, b in vb["sizes"].items():
            rc = b["R_current"]
            print(f"  {s:>7} {b['stake_per_round_eur']:>10,.0f} {b['profit_per_round_eur']:>10,.0f} "
                  f"{b['sd_per_round_eur']:>10,.0f} {100 * b['common_shock_share_of_variance']:>5.1f}% "
                  f"{b['bankroll_ruin_1pct_eur']:>12,.0f} {b['bankroll_ruin_0p1pct_eur']:>12,.0f} "
                  f"{100 * b['normal_p_losing_day']:>10.2f}% {100 * b['normal_p_losing_week']:>9.2f}%   "
                  f"{_one_in(rc['p_trigger']):>18}   "
                  + f"EUR {b['R_suggested_eur']:,.0f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtp", type=int, default=None)
    ap.add_argument("--pops", type=int, default=400, help="sampled populations per size for R")
    ap.add_argument("--variants", default="base,cautious,aggressive,whales")
    a = ap.parse_args()
    main(a.rtp, a.pops, a.variants.split(","))
