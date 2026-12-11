"""Check a plinko_sim run against the exact distribution.

For n rows the bucket is Binomial(n, 1/2). Tests:
  * a chi-square per row count over the buckets (9 tests);
  * a z-test for every bucket's probability C(n, k) / 2^n (117 tests);
  * the 16-bit paths of the 16-row balls against uniform (one chi-square, 65,535 d.f.):
    this tests the path itself, row by row, not only its sum;
  * the RTP of each of the 27 paytables and the honey per ball at each row count, as z-tests of
    the simulated mean against the exact mean and variance.
PASS when the Bonferroni-corrected max-|z| p-value and every chi-square p-value (Bonferroni over
the 10 chi-square tests) are above 1%.

    python -m plinko.sim.verify plinko/reports/plinko_sim
"""
from __future__ import annotations

import json
import sys
from math import comb
from pathlib import Path

import numpy as np
from scipy.stats import chi2 as chi2_dist

from common.stats import chi2_gof, max_z_pvalue, z_mean, z_proportion
from plinko.maths.game import RISKS, build_table, honey_rates, load_config


def verify(prefix: str, quiet: bool = False) -> dict:
    run = json.loads(Path(prefix + ".json").read_text())
    cfg = load_config()
    zs, chis, rtps = [], {}, {}
    for n in range(8, 17):
        c = np.array(run["counts"][str(n)], dtype=float)
        N = int(c.sum())
        p = np.array([comb(n, k) / 2 ** n for k in range(n + 1)])
        stat, dof, pv, _ = chi2_gof(c, p, N)
        chis[f"buckets {n}"] = {"chi2": stat, "dof": dof, "p": pv, "balls": N}
        for k in range(n + 1):
            zs.append(z_proportion(f"P(n={n}, k={k})", int(c[k]), N, float(p[k])))
        for r in RISKS:
            m = np.array(build_table(n, r, cfg.p_game), dtype=float) / 100
            mean, var = float(p @ m), float(p @ m ** 2 - (p @ m) ** 2)
            t = z_mean(f"RTP n={n} {r}", float(c @ m) / N, N, mean, var)
            zs.append(t)
            rtps[f"{n} {r}"] = {"sim": float(c @ m) / N, "exact": mean, "z": t.z}
        h = np.array([float(x) for x in honey_rates(cfg, n)])
        zs.append(z_mean(f"honey n={n}", float(c @ h) / N, N, float(p @ h), float(p @ h ** 2 - (p @ h) ** 2)))
    paths = np.array(run["paths16"], dtype=float)
    N16 = paths.sum()
    stat = float(((paths - N16 / 65536) ** 2).sum() / (N16 / 65536))
    chis["paths 16"] = {"chi2": stat, "dof": 65535, "p": float(chi2_dist.sf(stat, 65535)), "balls": int(N16)}
    p_z = max_z_pvalue(zs)
    p_chi = min(1.0, len(chis) * min(v["p"] for v in chis.values()))
    worst = max(zs, key=lambda t: abs(t.z))
    res = {"balls": run["balls"], "z_tests": len(zs), "max_abs_z": abs(worst.z), "worst": worst.name,
           "p_max_z_bonferroni": p_z, "p_chi2_min_bonferroni": p_chi, "chi2": chis, "rtp": rtps,
           "verdict": "PASS" if p_z > 0.01 and p_chi > 0.01 else "FAIL"}
    Path(prefix + "_verify.json").write_text(json.dumps(res, indent=1))
    if not quiet:
        ps = [v["p"] for v in chis.values()]
        print(f"{run['balls']:,} balls, {len(zs)} z-tests: max |z| = {abs(worst.z):.2f} at {worst.name} "
              f"(Bonferroni p = {p_z:.3f}); {len(chis)} chi-square p from {min(ps):.3f} to {max(ps):.3f}, "
              f"16-bit paths p = {chis['paths 16']['p']:.3f} -> {res['verdict']}")
    return res


if __name__ == "__main__":
    verify(sys.argv[1] if len(sys.argv) > 1 else "plinko/reports/plinko_sim")
