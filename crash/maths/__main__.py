"""Run the exact calculator:  python -m crash.maths [--rtp 97|all] [--mode float|exact] [config.json]

Prints the headline figures and writes crash/reports/calculator_<p>.json.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from .config import DEFAULT_PATH, load_config
from .report import compute, to_jsonable

REPORTS = Path(__file__).resolve().parent.parent / "reports"


def _pct(x) -> str:
    return f"{100 * float(x):.6f}%"


def show(rep: dict, cfg) -> None:
    c, t, tm = rep["crash"], rep["targets"], rep["timing"]
    print("Crash point")
    print(f"  instant bust (M < 1.01)      {_pct(c['p_bust'])}"
          f"  = {_pct(c['p_bust_from_clamp_below_1'])} raised to 1.00 + {_pct(c['p_bust_at_exactly_1'])} at 1.00")
    print(f"  median / mean multiplier     {float(c['median_multiplier']):.2f}x / {float(c['mean_multiplier']):.4f}x")
    print(f"  E[ln M]                      {c['mean_log_multiplier']:.6f}")
    print(f"  finish ({cfg.cap / 100:,.2f}x)         1 in {float(c['finish_1_in']):,.0f} rounds")
    print("\nReturn of an auto cash-out at target t (no money rounding)")
    for k, v in t["rtp"].items():
        print(f"  t = {k / 100:>10,.2f}x   P(M >= t) = {float(c['tail'][k]):.10f}   RTP = {_pct(v)}"
              f"   rho - RTP = {float(cfg.rho - v):.2e}")
    print(f"  over all targets 1.01x..C: largest rho - RTP {float(cfg.rho - t['min'][1]):.2e} at {t['min'][0] / 100:,.2f}x;"
          f" largest RTP - rho {float(t['max'][1] - cfg.rho):.2e} at {t['max'][0] / 100:,.2f}x"
          f" ({t['targets_above_rho']:,} targets above rho)")
    print("\nEach bet size: payout floored to the cent, forced cash-out at W")
    hdr = "".join(f"{x / 100:>8.2f}x" for x in next(iter(rep["bets"].values()))["rtp"])
    print(f"  {'bet':>7} {'limit':>10} {hdr}   worst target")
    for b, v in rep["bets"].items():
        row = "".join(f"{100 * float(r):>8.2f}%"[:9].rjust(9) for r in v["rtp"].values())
        print(f"  {b / 100:>7.2f} {v['target_limit'] / 100:>10,.2f} {row}   "
              f"{_pct(v['min'][1])} at {v['min'][0] / 100:.2f}x" + ("" if v["offered"] else "   (not offered)"))
    print("\nTiming (m(t) = exp(r t))")
    print("  " + ", ".join(f"{m:,.0f}x at {s:.1f} s" for m, s in tm["seconds_to"].items()))
    print(f"  mean run {tm['mean_run_s']:.2f} s, cycle {tm['cycle_s']:.2f} s, "
          f"{tm['rounds_per_day']:,.0f} rounds/day")
    print(f"  P(a finish in a day) {100 * tm['p_finish_in_a_day']:.2f}%, "
          f"one every {tm['days_between_finishes']:.1f} days")
    if "float_vs_exact" in rep:
        f = rep["float_vs_exact"]
        print("\nDouble-precision formula vs exact rational formula")
        print(f"  k values one cent higher: {f['k_values_that_differ']} of 2^{cfg.bits}"
              f" (probability {float(f['probability']):.2e})")
        print(f"  largest effect on any target's RTP: {float(f['largest_rtp_effect_any_target']):.2e}")
    print("\nChecks")
    for k, v in rep["checks"].items():
        print(f"  {k:50s} {v}")


def main(path: str, rtp: int | None, mode: str) -> None:
    t0 = time.time()
    cfg = load_config(path, rtp)
    rep = compute(cfg, mode)
    print(f"\n=== {cfg.game} v{cfg.version} - RTP {cfg.p}% - {mode} mapping  ({time.time() - t0:.1f}s)\n")
    show(rep, cfg)
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"calculator_{cfg.p}{'' if mode == 'float' else '_exact'}.json"
    out.write_text(json.dumps(to_jsonable(rep), indent=1))
    print(f"\nwritten {out.relative_to(REPORTS.parent.parent)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("config", nargs="?", default=str(DEFAULT_PATH))
    ap.add_argument("--rtp", default=None, help="whole percent, or 'all'")
    ap.add_argument("--mode", default="float", choices=["float", "exact"])
    a = ap.parse_args()
    if a.rtp == "all":
        for v in load_config(a.config).rtp_versions:
            main(a.config, v, a.mode)
    else:
        main(a.config, None if a.rtp is None else int(a.rtp), a.mode)
