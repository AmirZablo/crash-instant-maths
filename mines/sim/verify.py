"""Check a mines_sim run against the exact distribution.

For each chamber m the smallest trap index J has P(J >= k) = P(m, k) = C(25-m, k)/C(25, k),
so P(J = j) = P(m, j) - P(m, j+1). Tests: a chi-square per chamber, and a z-test for every
cell P(m, k), the chance that k steps are safe (which is rho / x(m, k) for every RTP).
PASS when the Bonferroni-corrected max-|z| p-value and every chi-square p-value
(Bonferroni over 24 chambers) are above 1%.

    python -m mines.sim.verify mines/reports/mines_sim
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from common.stats import chi2_gof, max_z_pvalue, z_proportion
from mines.maths.game import survival


def verify(prefix: str, quiet: bool = False) -> dict:
    run = json.loads(Path(prefix + ".json").read_text())
    zs, chis = [], {}
    for m in range(1, 25):
        c = np.array(run["counts"][str(m)], dtype=float)
        n = int(c.sum())
        surv = np.array([float(survival(m, k)) for k in range(0, 26 - m)] + [0.0])
        pj = surv[:-1] - surv[1:]
        stat, dof, p, cells = chi2_gof(c, pj, n)
        chis[m] = {"chi2": stat, "dof": dof, "p": p, "rounds": n}
        tail = c[::-1].cumsum()[::-1]                 # rounds with J >= k
        for k in range(1, 26 - m):
            zs.append(z_proportion(f"P({m},{k})", int(tail[k]), n, float(survival(m, k))))
    p_z = max_z_pvalue(zs)
    p_chi = min(1.0, 24 * min(v["p"] for v in chis.values()))
    worst = max(zs, key=lambda t: abs(t.z))
    res = {"rounds": run["rounds"], "z_tests": len(zs), "max_abs_z": abs(worst.z), "worst_cell": worst.name,
           "p_max_z_bonferroni": p_z, "p_chi2_min_bonferroni": p_chi, "chi2": chis,
           "verdict": "PASS" if p_z > 0.01 and p_chi > 0.01 else "FAIL"}
    Path(prefix + "_verify.json").write_text(json.dumps(res, indent=1))
    if not quiet:
        print(f"{run['rounds']:,} rounds, {len(zs)} cells: max |z| = {abs(worst.z):.2f} at {worst.name} "
              f"(Bonferroni p = {p_z:.3f}); chi-square p from {min(v['p'] for v in chis.values()):.3f} "
              f"to {max(v['p'] for v in chis.values()):.3f} (Bonferroni {p_chi:.3f}) -> {res['verdict']}")
    return res


if __name__ == "__main__":
    verify(sys.argv[1] if len(sys.argv) > 1 else "mines/reports/mines_sim")
