"""Compare a C++ simulation with the exact calculator.

  python -m crash.sim.verify crash/reports/sim_chain_97 [more prefixes...]

Reads PREFIX.bin / PREFIX.json written by crash_sim and tests, against the
exact counts of crash/maths/distribution.py (spec double formula):
  * the instant-bust frequency and P(M >= t) at the report's targets (z-tests;
    t * P(M >= t) is the RTP of target t, so these are also RTP tests);
  * the mean of M and of ln M (z-tests with the exact variances);
  * the whole distribution (chi-square over cells of at least 20 expected rounds).
Verdict: PASS when the Bonferroni-corrected max-|z| p-value and the
chi-square p-value are both >= 0.001.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

from common.stats import chi2_gof, max_z_pvalue, z_mean, z_proportion
from crash.maths.distribution import CrashDistribution
from crash.maths.report import TARGETS

ALPHA = 1e-3


def load(prefix: str):
    meta = json.loads(Path(prefix + ".json").read_text())
    counts = np.fromfile(prefix + ".bin", dtype="<u8")
    if len(counts) != meta["cap_cents"] - 99 or int(counts.sum()) != meta["rounds"]:
        raise ValueError(f"{prefix}: histogram does not match its metadata")
    return meta, counts


def verify(prefix: str, quiet: bool = False) -> dict:
    meta, obs = load(prefix)
    n, p, cap = meta["rounds"], meta["rtp_percent"], meta["cap_cents"]
    d = CrashDistribution(p, 52, cap, "float")
    S = float(d.space)
    prob = d.counts().astype(np.float64) / S
    c = d.c.astype(np.float64)

    zs = [z_proportion("instant bust (M < 1.01)", int(obs[0]), n, float(prob[0]))]
    tail_obs = np.cumsum(obs[::-1])[::-1]             # #rounds with M >= c
    for t in TARGETS:
        if t <= cap:
            zs.append(z_proportion(f"P(M >= {t / 100:g}) i.e. RTP of target {t / 100:g}x",
                                   int(tail_obs[t - 100]), n, d.N(t) / S))
    m = c / 100
    mean_e = float((prob * m).sum())
    zs.append(z_mean("mean multiplier", float((obs * m).sum()) / n, n, mean_e,
                     float((prob * m * m).sum()) - mean_e ** 2))
    lg = np.log(m)
    lmean = float((prob * lg).sum())
    zs.append(z_mean("mean ln M (run length x r)", float((obs * lg).sum()) / n, n, lmean,
                     float((prob * lg * lg).sum()) - lmean ** 2))

    stat, dof, p_chi, cells = chi2_gof(obs.astype(np.float64), prob, n)
    p_z = max_z_pvalue(zs)
    ok = p_z >= ALPHA and p_chi >= ALPHA
    res = {
        "prefix": prefix, "rounds": n, "source": meta["source"], "rtp_percent": p,
        "seconds": meta["seconds"],
        "z": [{"name": t.name, "observed": t.observed, "exact": t.expected, "z": t.z} for t in zs],
        "max_abs_z": max(abs(t.z) for t in zs), "max_z_pvalue_bonferroni": p_z,
        "chi2": {"statistic": stat, "dof": dof, "p_value": p_chi, "cells": cells},
        "verdict": "PASS" if ok else "FAIL",
    }
    if not quiet:
        print(f"\n=== {prefix}: {n:,} rounds, source {meta['source']}, RTP {p}%  ({meta['seconds']:.0f} s)")
        for t in zs:
            print(f"  {t.name:48s} sim {t.observed:.8f}  exact {t.expected:.8f}  z = {t.z:+.2f}")
        print(f"  max |z| = {res['max_abs_z']:.2f} over {len(zs)} tests  "
              f"(Bonferroni p = {p_z:.3f})")
        print(f"  chi-square = {stat:,.1f} on {dof:,} dof ({cells:,} cells), p = {p_chi:.3f}")
        print(f"  verdict: {res['verdict']}")
    Path(prefix + "_verify.json").write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    results = [verify(pfx) for pfx in sys.argv[1:]]
    sys.exit(0 if results and all(r["verdict"] == "PASS" for r in results) else 1)
