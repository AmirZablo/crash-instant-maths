"""R calculator: the round payout limit R for an operator's own players.

  python -m crash.maths.r_calculator --players 500 [--variant base | --population mine.json]
                                     [--rate 1e-5] [--rtp 97] [--pops 400]

R is defined by the trigger rate the operator accepts (default: R cashes everybody
out in fewer than 1 round in 100,000). Given the operator's players per round and
their population (bet weights and strategy mix, in the schema of the config's
"population" block; see crash/config/crash.json), the calculator returns the
smallest R meeting the rate and a round amount to configure. Forced cash-out at
R never changes any player's RTP (it is a stopping rule); it only cuts the tail.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import load_config
from .distribution import CrashDistribution
from .exposure import calibrate_R
from .population import population_params, types_from_params


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m crash.maths.r_calculator")
    ap.add_argument("--players", type=float, required=True, help="mean players per round")
    ap.add_argument("--variant", default="base", help="population variant from the config")
    ap.add_argument("--population", default=None, help="JSON file with the operator's own population")
    ap.add_argument("--rate", type=float, default=None, help="accepted P(R triggers) per round")
    ap.add_argument("--rtp", type=int, default=None)
    ap.add_argument("--pops", type=int, default=400)
    a = ap.parse_args(argv)
    cfg = load_config(rtp=a.rtp)
    raw = json.loads(Path(__file__).resolve().parent.parent.joinpath("config", "crash.json").read_text())
    rate = a.rate if a.rate is not None else raw["R_target_trigger_rate"]
    if a.population:
        params = {**population_params("base"), **json.loads(Path(a.population).read_text())}
        name = Path(a.population).stem
    else:
        params, name = population_params(a.variant), a.variant
    types = types_from_params(cfg, params, name)
    d = CrashDistribution(cfg.p, cfg.bits, cfg.cap)
    r = calibrate_R(types, a.players, d, rate, a.pops)
    print(f"Population '{name}', {a.players:,.0f} players/round, RTP {cfg.p}%, mean stake/round EUR {r.mean_stake_eur:,.0f}")
    print(f"  payout if the runner finishes (no R): median EUR {r.max_payout_p50_eur:,.0f}, 99th pct EUR {r.max_payout_p99_eur:,.0f}")
    print(f"  target: R triggers in at most 1 round in {1 / rate:,.0f}")
    print(f"  smallest R meeting it: EUR {r.R_eur:,.0f}")
    print(f"  configure R = EUR {r.R_nice_eur:,.0f}: triggers 1 round in "
          + (f"{1 / r.p_trigger_at_nice:,.0f}" if r.p_trigger_at_nice > 0 else "never (in the sampled populations)")
          + f" (+/- {r.se_at_nice:.1e} per round)")


if __name__ == "__main__":
    main()
