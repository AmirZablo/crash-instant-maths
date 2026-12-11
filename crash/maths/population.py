"""Player population model for the exposure analysis.

A player is a (bet, target) pair. The bet is drawn from the bet ladder, and the
strategy independently: an auto cash-out target from a weighted list, or a manual
player, modelled as a target log-uniform on [manual_lo, manual_hi] on the cent
grid (by the martingale property the RTP is rho whatever the targets; only the
exposure depends on them). Each player's EFFECTIVE target is
min(target, C, floor(W / bet)), so W is built in.

The player-type distribution is finite (bet x target cents), so every
population-level quantity below is an exact finite sum.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .config import DEFAULT_PATH, CrashConfig


@dataclass
class PlayerTypes:
    """Finite distribution of player types: bet (cents), effective target (multiplier cents), probability."""
    bet: np.ndarray       # int64
    target: np.ndarray    # int64, effective (W and C applied)
    prob: np.ndarray      # float64, sums to 1
    name: str = "base"
    # training block (optional): bonus paid when a successful bet completes a block (cents),
    # and the probability that a success completes one (steady state, constant target)
    bonus: np.ndarray | None = None
    bonus_p: np.ndarray | None = None

    @property
    def mean_bet(self) -> float:
        return float((self.prob * self.bet).sum())


def population_params(variant: str = "base", path: str | Path = DEFAULT_PATH) -> dict:
    pop = json.loads(Path(path).read_text())["population"]
    params = {k: v for k, v in pop.items() if k not in ("variants", "sizes")}
    params.update(pop["variants"][variant])
    params["sizes"] = pop["sizes"]
    return params


def target_distribution(params: dict) -> tuple[np.ndarray, np.ndarray]:
    """Distribution of the chosen target (before W and C): cents and probabilities."""
    auto = params["auto_targets"]
    a_c = np.array([int(k) for k in auto], dtype=np.int64)
    a_w = np.array([float(v) for v in auto.values()])
    a_w = params["auto_share"] * a_w / a_w.sum()
    lo, hi = int(params["manual_lo"]), int(params["manual_hi"])
    # log-uniform on [lo, hi]: the cent c gets the mass of [c, c+1) on the log scale (last cent: [hi, hi])
    m_c = np.arange(lo, hi + 1, dtype=np.int64)
    edges = np.log(np.append(m_c, hi + 1).astype(np.float64))
    m_w = np.diff(edges) / (np.log(hi + 1) - np.log(lo))
    m_w *= (1 - params["auto_share"]) / m_w.sum()
    c = np.concatenate((a_c, m_c))
    w = np.concatenate((a_w, m_w))
    uc, inv = np.unique(c, return_inverse=True)
    return uc, np.bincount(inv, weights=w)


def player_types(cfg: CrashConfig, variant: str = "base", path: str | Path = DEFAULT_PATH) -> PlayerTypes:
    return types_from_params(cfg, population_params(variant, path), variant)


def types_from_params(cfg: CrashConfig, params: dict, name: str = "custom") -> PlayerTypes:
    """Player types from population parameters (the schema of the config's "population")."""
    bw = np.array(params["bet_weights"], dtype=np.float64)
    if len(bw) != len(cfg.bets):
        raise ValueError("bet_weights must align with bet_ladder_cents")
    bw /= bw.sum()
    tc, tw = target_distribution(params)
    bets, targets, probs = [], [], []
    for b, pb in zip(cfg.bets, bw):
        eff = np.minimum(tc, cfg.target_limit(b))
        u, inv = np.unique(eff, return_inverse=True)
        bets.append(np.full(len(u), b, dtype=np.int64))
        targets.append(u)
        probs.append(pb * np.bincount(inv, weights=tw))
    return PlayerTypes(np.concatenate(bets), np.concatenate(targets), np.concatenate(probs), name)


def sample_population(types: PlayerTypes, mean_players: float, rng: np.random.Generator):
    """One round's players: Poisson(mean) many, each an independent draw from `types`."""
    n = rng.poisson(mean_players)
    idx = rng.choice(len(types.prob), size=n, p=types.prob)
    return types.bet[idx], types.target[idx]
