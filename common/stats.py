"""Statistical checks of a simulation against exact values: z-tests and chi-square.

Used by every game's verifier. A run passes when the largest |z| is not
significant after a Bonferroni correction over the number of z-tests, and the
chi-square goodness-of-fit p-value is not below the same level.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import stats as st


@dataclass
class ZTest:
    name: str
    observed: float
    expected: float
    sd: float          # standard error of `observed`

    @property
    def z(self) -> float:
        return (self.observed - self.expected) / self.sd if self.sd > 0 else 0.0


def z_proportion(name: str, hits: int, n: int, p: float) -> ZTest:
    """Observed frequency hits/n against exact probability p."""
    return ZTest(name, hits / n, p, math.sqrt(p * (1 - p) / n))


def z_mean(name: str, mean: float, n: int, exact_mean: float, exact_var: float) -> ZTest:
    return ZTest(name, mean, exact_mean, math.sqrt(exact_var / n))


def chi2_gof(observed: np.ndarray, expected_p: np.ndarray, n: int, min_expected: float = 20.0):
    """Chi-square goodness of fit of counts `observed` to probabilities `expected_p`.

    Adjacent cells are merged (left to right) until each expected count reaches
    `min_expected`; a short remainder is merged into the last cell.
    Returns (statistic, degrees of freedom, p-value, number of cells).
    """
    obs, exp = [], []
    o = e = 0.0
    for oi, pi in zip(observed.tolist(), (expected_p * n).tolist()):
        o += oi
        e += pi
        if e >= min_expected:
            obs.append(o)
            exp.append(e)
            o = e = 0.0
    if e > 0 or o > 0:
        if exp:
            obs[-1] += o
            exp[-1] += e
        else:
            obs.append(o)
            exp.append(e)
    obs, exp = np.array(obs), np.array(exp)
    stat = float(((obs - exp) ** 2 / exp).sum())
    dof = len(obs) - 1
    return stat, dof, float(st.chi2.sf(stat, dof)), len(obs)


def max_z_pvalue(zs: list[ZTest]) -> float:
    """Bonferroni-corrected two-sided p-value of the largest |z|."""
    if not zs:
        return 1.0
    m = max(abs(t.z) for t in zs)
    return min(1.0, len(zs) * 2 * st.norm.sf(m))
