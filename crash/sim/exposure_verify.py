"""Operator exposure by simulation, checked against the exact results.

  python -m crash.sim.exposure_verify [--sizes small,medium,large] [--variant base]
                                      [--paths 400,200,48] [--days 365] [--rtp 97]

For each operator size: writes the player-type file, runs exposure_sim (P paths
of D days each, with the configured R), then reports
  * checks against the exact maths: RTP (z-test with the exact per-round sd),
    R trigger rate against the conditional Monte Carlo of exposure.py;
  * losing days and weeks, 99% / 99.9% value-at-risk and expected shortfall
    of the daily and weekly result (simulation; the normal approximation of the
    exposure report shown beside it);
  * ruin: P(the running result ever falls below -u within the horizon) against
    the Lundberg bound exp(-gamma u) (which is for an unlimited horizon, without R).
Writes crash/reports/exposure_sim_<size>_<variant>_<p>.json.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np
from scipy.stats import norm

from crash.maths.config import load_config
from crash.maths.distribution import CrashDistribution
from crash.maths.exposure import lundberg_gamma, poisson_moments, r_scan
from crash.maths.population import player_types, population_params
from crash.maths.report import compute
from crash.maths.streak import game_model

SIM = Path(__file__).resolve().parent / "exposure_sim"
REPORTS = Path(__file__).resolve().parent.parent / "reports"


def write_types(types, path: Path) -> bool:
    """Write the type file; with the training block, two more fields per type. Returns: bonus fields written."""
    bonus = types.bonus is not None
    fields = [("b", "<i8"), ("t", "<i8"), ("p", "<f8")] + ([("bo", "<i8"), ("bp", "<f8")] if bonus else [])
    rec = np.zeros(len(types.prob), dtype=fields)
    rec["b"], rec["t"], rec["p"] = types.bet, types.target, types.prob
    if bonus:
        rec["bo"], rec["bp"] = types.bonus, types.bonus_p
    rec.tofile(path)
    return bonus


def var_es(x: np.ndarray, level: float) -> tuple[float, float]:
    """Value-at-risk and expected shortfall of a LOSS at `level` (x = profits)."""
    losses = -x
    v = float(np.quantile(losses, level))
    return v, float(losses[losses >= v].mean())


def run_size(size: str, variant: str, paths: int, days: int, p: int, seed: int = 1) -> dict:
    cfg = load_config(rtp=p)
    d, types = game_model(cfg, variant)               # with the training block when the config enables it
    lam = population_params(variant)["sizes"][size]
    rpd = compute(cfg)["timing"]["rounds_per_day"]
    REPORTS.mkdir(exist_ok=True)
    tf = REPORTS / f"types_{variant}.bin"
    bonus = write_types(types, tf)
    prefix = REPORTS / f"exposure_sim_{size}_{variant}_{p}"
    subprocess.run([str(SIM), "--types", str(tf), "--lambda", str(lam), "--R", str(cfg.round_limit),
                    "--paths", str(paths), "--days", str(days), "--rounds-per-day", f"{rpd:.6f}",
                    "--rtp", str(d.p), "--cap", str(cfg.cap), "--seed", str(seed), "--out", str(prefix)] + (["--bonus"] if bonus else []),
                   check=True)
    meta = json.loads(Path(f"{prefix}.json").read_text())
    daily = np.fromfile(f"{prefix}_days.bin", dtype="<f8").reshape(paths, days)
    minima = np.fromfile(f"{prefix}_minima.bin", dtype="<f8")
    weekly = daily[:, : days // 7 * 7].reshape(paths, -1, 7).sum(axis=2).ravel()
    daily = daily.ravel()

    pm = poisson_moments(types, lam, d)
    g = lundberg_gamma(types, lam, d)
    n = meta["rounds"]
    rtp = meta["payout_eur"] / meta["stake_eur"]
    # z for the operator profit per round against the exact mean (R does not change the mean)
    prof_mean = (meta["stake_eur"] - meta["payout_eur"]) / n
    z_profit = (prof_mean - pm.mean_profit) / (pm.sd / math.sqrt(n))
    scan = r_scan(types, lam, d, [cfg.round_limit], 400)[cfg.round_limit]
    trig_exp = scan["p_trigger"] * n
    res = {
        "size": size, "variant": variant, "rtp_percent": p, "training_block": bonus, "base_rtp_percent": d.p,
        "players_per_round": lam,
        "paths": paths, "days": days, "rounds": n, "seconds": meta["seconds"],
        "R_eur": cfg.round_limit / 100,
        "checks": {
            "rtp_sim": rtp,
            "profit_per_round_sim": prof_mean, "profit_per_round_exact": pm.mean_profit, "z_profit": z_profit,
            "R_triggers_sim": meta["triggers"], "R_triggers_expected": trig_exp,
            "R_triggers_expected_se": scan["p_trigger_se"] * n,
        },
        "day": {}, "week": {}, "ruin": [],
    }
    for name, x, nr in (("day", daily, rpd), ("week", weekly, 7 * rpd)):
        v99, e99 = var_es(x, 0.99)
        v999, e999 = var_es(x, 0.999)
        res[name] = {
            "n": int(len(x)), "mean": float(x.mean()), "sd": float(x.std()),
            "p_losing": float((x < 0).mean()),
            "p_losing_normal_approx": float(norm.cdf(-pm.mean_profit * nr / (pm.sd * math.sqrt(nr)))),
            "VaR99": v99, "ES99": e99, "VaR999": v999, "ES999": e999,
            "worst": float(-x.min()),
        }
    for u in np.quantile(-minima, [0.5, 0.8, 0.9, 0.95, 0.99]) if paths >= 20 else []:
        res["ruin"].append({"bankroll_eur": float(u), "p_ruin_sim": float((-minima >= u).mean()),
                            "lundberg_bound": float(math.exp(-g * u))})
    show(res)
    Path(f"{prefix}_verify.json").write_text(json.dumps(res, indent=1))
    return res


def show(r: dict) -> None:
    c = r["checks"]
    print(f"\n=== {r['size']} operator ({r['players_per_round']} players/round, '{r['variant']}'), RTP {r['rtp_percent']}%, "
          f"R = EUR {r['R_eur']:,.0f}: {r['paths']} paths x {r['days']} days = {r['rounds']:,} rounds ({r['seconds']:.0f} s)")
    print(f"  RTP {100 * c['rtp_sim']:.3f}%   profit/round EUR {c['profit_per_round_sim']:,.1f} "
          f"(exact {c['profit_per_round_exact']:,.1f}, z = {c['z_profit']:+.2f})   "
          f"R triggers {c['R_triggers_sim']} (expected {c['R_triggers_expected']:.1f}"
          f" +/- {c.get('R_triggers_expected_se', 0):.1f} from the population sample)")
    for name in ("day", "week"):
        x = r[name]
        print(f"  {name:4s}: mean EUR {x['mean']:>12,.0f}  sd {x['sd']:>12,.0f}  P(losing) {100 * x['p_losing']:5.2f}% "
              f"(normal approx {100 * x['p_losing_normal_approx']:5.2f}%)  VaR99 {x['VaR99']:>12,.0f}  ES99 {x['ES99']:>12,.0f}  "
              f"VaR99.9 {x['VaR999']:>12,.0f}  ES99.9 {x['ES999']:>12,.0f}  worst {x['worst']:>12,.0f}")
    for q in r["ruin"]:
        print(f"  bankroll EUR {q['bankroll_eur']:>12,.0f}: P(ruin within {r['days']} days) {q['p_ruin_sim']:.3f}"
              f"   Lundberg bound (no horizon, no R) {q['lundberg_bound']:.3f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="small,medium,large")
    ap.add_argument("--variant", default="base")
    ap.add_argument("--paths", default="400,200,48")
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--rtp", type=int, default=97)
    a = ap.parse_args()
    for s, pth in zip(a.sizes.split(","), [int(x) for x in a.paths.split(",")]):
        run_size(s, a.variant, pth, a.days, a.rtp)
