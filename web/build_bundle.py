"""Bundle the Python engine and the verification summaries for the web page.

    python3 web/build_bundle.py      -> web/crash/bundle.json, web/mines/bundle.json, web/plinko/bundle.json

Each page runs these exact files in Pyodide: the same formulas, provably fair code and
models as the calculators, the tests and the specifications.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["common/__init__.py", "common/calib.py", "crash/__init__.py", "crash/maths/__init__.py", "crash/maths/config.py", "crash/maths/crashpoint.py",
         "crash/maths/distribution.py", "crash/maths/population.py", "crash/fair/__init__.py",
         "crash/fair/chain.py", "crash/app/__init__.py", "crash/app/server.py", "crash/config/crash.json"]


def lab():
    """The 10^9-round C++ runs against the exact counts (crash/sim/verify.py reports)."""
    out = []
    for name in [f"sim_chain_{p}" for p in (95, 96, 97, 98, 99)] + ["sim_pcg_97"]:
        p = ROOT / "crash" / "reports" / f"{name}_verify.json"
        if p.exists():
            v = json.loads(p.read_text())
            run = json.loads((ROOT / "crash" / "reports" / f"{name}.json").read_text())
            out.append({"name": name, "source": v["source"], "rtp": v["rtp_percent"], "rounds": v["rounds"],
                        "seconds": v["seconds"], "max_abs_z": v["max_abs_z"], "chi2_p": v["chi2"]["p_value"],
                        "cells": v["chi2"]["cells"], "verdict": v["verdict"], "sha_ni": run.get("sha_ni"),
                        "z": v["z"]})
    return out


MINES_FILES = ["common/__init__.py", "common/calib.py", "mines/__init__.py", "mines/maths/__init__.py", "mines/maths/game.py", "mines/fair/__init__.py",
               "mines/fair/board.py", "mines/app/__init__.py", "mines/app/server.py", "mines/config/mines.json"]


def mines_extra():
    """The 10^9-round run and the exposure report, for the Operator tab."""
    rd = ROOT / "mines" / "reports"
    v = json.loads((rd / "mines_sim_verify.json").read_text()) if (rd / "mines_sim_verify.json").exists() else None
    ex = json.loads((rd / "exposure.json").read_text()) if (rd / "exposure.json").exists() else None
    crash_ex = ROOT / "crash" / "reports" / "exposure_97.json"
    crash_bank = None
    if crash_ex.exists():
        sz = json.loads(crash_ex.read_text())["variants"]["base"]["sizes"]
        crash_bank = {k: {"players": s["players_per_round"], "bankroll": s["bankroll_ruin_1pct_eur"]} for k, s in sz.items()}
    lab = None
    if v:
        lab = {k: v[k] for k in ("rounds", "z_tests", "max_abs_z", "worst_cell", "p_max_z_bonferroni",
                                 "p_chi2_min_bonferroni", "verdict")}
        lab["chi2_p"] = [c["p"] for c in v["chi2"].values()]
    return {"lab": lab, "exposure": ex, "crash_bankroll": crash_bank}


PLINKO_FILES = ["common/__init__.py", "common/calib.py", "plinko/__init__.py", "plinko/maths/__init__.py", "plinko/maths/game.py", "plinko/fair/__init__.py",
                "plinko/fair/path.py", "plinko/app/__init__.py", "plinko/app/server.py", "plinko/config/plinko.json"]


def plinko_extra():
    """The 10^9-ball run and the exposure report, for the Operator tab."""
    rd = ROOT / "plinko" / "reports"
    v = json.loads((rd / "plinko_sim_verify.json").read_text()) if (rd / "plinko_sim_verify.json").exists() else None
    ex = json.loads((rd / "exposure.json").read_text()) if (rd / "exposure.json").exists() else None
    lab = None
    if v:
        lab = {k: v[k] for k in ("balls", "z_tests", "max_abs_z", "worst", "p_max_z_bonferroni",
                                 "p_chi2_min_bonferroni", "verdict")}
        lab["bucket_p"] = [c["p"] for k, c in v["chi2"].items() if k.startswith("buckets")]
        lab["paths_p"] = v["chi2"]["paths 16"]["p"]
    return {"lab": lab, "exposure": ex}


def write(game, bundle):
    out = ROOT / "web" / game / "bundle.json"
    out.write_text(json.dumps(bundle))
    print(f"written {out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f} KiB)")


def main():
    write("crash", {"files": {f: (ROOT / f).read_text() for f in FILES}, "lab": lab()})
    write("mines", {"files": {f: (ROOT / f).read_text() for f in MINES_FILES}, **mines_extra()})
    write("plinko", {"files": {f: (ROOT / f).read_text() for f in PLINKO_FILES}, **plinko_extra()})


if __name__ == "__main__":
    main()
