"""Hive Plinko: configuration, the published paytable rule and the honey jars' price.

A ball falls through n rows (8-16); each row sends it left or right with probability 1/2,
so it lands in bucket k (0..n) with probability C(n, k) / 2^n. Bucket k pays m_k times the
bet (integer multiplier cents). Every table returns its paytable RTP exactly:

    sum_k C(n, k) * m_k = p * 2^n        (m in cents, p in whole percent).

The rule (one formula for all 27 tables, see build_table):
    m(z) = floor + c * (exp(gamma |z|) - 1),   z = (2k - n) / sqrt(n),
then friendly rounding and an exact integer adjustment of the centre buckets.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache
from math import comb, exp, gcd, sqrt
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "plinko.json"
RISKS = ("low", "medium", "high")


@dataclass(frozen=True)
class PlinkoConfig:
    game: str
    version: str
    rows: tuple[int, int]
    p: int                              # RTP setting, whole percent
    rtp_versions: tuple[int, ...]
    bets: tuple[int, ...]               # cents
    max_win: int                        # W, cents
    risks: tuple[tuple[str, int, float], ...]   # (name, floor cents, sd at 16 rows)
    honey_on: bool
    honey_budget: int                   # percentage points
    royal_below: Fraction
    gold_below: Fraction
    fill_units: int

    @property
    def p_game(self) -> int:
        """RTP of the paytable: the setting, less the honey budget when the jars are on."""
        return self.p - (self.honey_budget if self.honey_on else 0)

    def with_rtp(self, p: int) -> "PlinkoConfig":
        return replace(self, p=p)

    def risk(self, name: str) -> tuple[int, float]:
        for r, f, s in self.risks:
            if r == name:
                return f, s
        raise KeyError(name)


def load_config(path: str | Path = DEFAULT_PATH, rtp: int | None = None) -> PlinkoConfig:
    raw = json.loads(Path(path).read_text())
    h = raw["honey"]
    cfg = PlinkoConfig(
        game=raw["game"], version=str(raw["version"]), rows=(int(raw["rows_min"]), int(raw["rows_max"])),
        p=int(rtp if rtp is not None else raw["rtp_percent_default"]),
        rtp_versions=tuple(int(v) for v in raw["rtp_percent_versions"]),
        bets=tuple(int(b) for b in raw["bet_ladder_cents"]), max_win=int(raw["max_win_cents"]),
        risks=tuple((r, int(raw["risks"][r]["floor_cents"]), float(raw["risks"][r]["sd16"])) for r in RISKS),
        honey_on=bool(h["enabled"]), honey_budget=int(h["budget_percent"]),
        royal_below=Fraction(str(h["royal_below"])), gold_below=Fraction(str(h["gold_below"])),
        fill_units=int(h["fill_units"]))
    if not (2 <= cfg.rows[0] <= cfg.rows[1] <= 30):
        raise ValueError("rows must lie in [2, 30]")
    if any(b % 100 for b in cfg.bets) or list(cfg.bets) != sorted(set(cfg.bets)):
        raise ValueError("bets must be whole currency units, strictly increasing")
    return cfg


# ---------------------------------------------------------------- landing law (exact)
def prob(n: int, k: int) -> Fraction:
    return Fraction(comb(n, k), 2 ** n)


def rtp(table: tuple[int, ...]) -> Fraction:
    """Exact RTP of a table of multiplier cents, as a fraction (0.97 = 97%)."""
    n = len(table) - 1
    return Fraction(sum(comb(n, k) * m for k, m in enumerate(table)), 100 * 2 ** n)


def stats(table: tuple[int, ...]) -> dict:
    """RTP, standard deviation of one ball (in bets), hit rate (pays more than the bet), top."""
    n = len(table) - 1
    mu = rtp(table)
    m2 = sum(prob(n, k) * Fraction(m, 100) ** 2 for k, m in enumerate(table))
    return {"rtp": mu, "sd": float(m2 - mu * mu) ** 0.5,
            "hit": sum(prob(n, k) for k, m in enumerate(table) if m > 100),
            "top": max(table), "top_odds": 2 ** n // 2}


# ---------------------------------------------------------------- the published rule
def _raw(n: int, gamma: float, floor: float, p: float) -> list[float]:
    z = [abs(2 * k - n) / sqrt(n) for k in range(n + 1)]
    e = [exp(gamma * x) - 1 for x in z]
    c = (p - floor) / sum(comb(n, k) / 2 ** n * e[k] for k in range(n + 1))
    return [floor + c * x for x in e]


def _sd(m: list[float], n: int, p: float) -> float:
    return sqrt(sum(comb(n, k) / 2 ** n * x * x for k, x in enumerate(m)) - p * p)


@lru_cache(maxsize=None)
def gamma_for(sd16: float, floor_cents: int, p: int) -> float:
    """gamma such that the raw 16-row table has standard deviation sd16 (bisection)."""
    lo, hi = 1e-3, 10.0
    for _ in range(100):
        g = (lo + hi) / 2
        if _sd(_raw(16, g, floor_cents / 100, p / 100), 16, p / 100) < sd16:
            lo = g
        else:
            hi = g
    return (lo + hi) / 2


def sig_round(x_cents: float, digits: int) -> int:
    """x rounded to `digits` significant figures, in whole cents (never below 1 cent)."""
    x = x_cents / 100
    from math import floor, log10
    e = floor(log10(x)) + 1
    step = 10 ** (e - digits)
    return max(1, int(round(round(x / step) * step * 100)))


def _sig_candidates(x_cents: float, digits: int, count: int) -> list[int]:
    """The `count` values on the `digits`-significant-figure grid nearest to x, nearest first."""
    from math import floor, log10
    step = 10 ** (floor(log10(x_cents / 100)) + 1 - digits) * 100
    c = round(x_cents / step)
    vals = {int(round((c + i) * step)) for i in range(-count, count + 1) if c + i > 0}
    return sorted(vals, key=lambda v: abs(v - x_cents))[:count]


def _weights(n: int) -> list[int]:
    """Weight of each position, centre first: C(n, k), doubled for a symmetric pair."""
    return [comb(n, k) * (1 if 2 * k == n else 2) for k in range(n // 2, -1, -1)]


def _solve(w: list[int], resid: int, lb: list[int] | None = None, span: int = 300):
    """Integer deltas d with sum w_i d_i == resid. The two centre positions are searched for the
    smallest |d0| + |d1|; each outer position takes the smallest |d| that makes the rest solvable
    (it fixes the residue modulo the gcd of the positions inside it). lb: lower bounds on the deltas
    (so no value falls below the floor). None if impossible."""
    lb = lb or [-10 ** 9] * len(w)
    g = [0] * len(w)
    acc = 0
    for i, x in enumerate(w):
        acc = gcd(acc, x)
        g[i] = acc
    if resid % g[-1]:
        return None
    d = [0] * len(w)
    left = resid
    for i in range(len(w) - 1, 1, -1):          # outer positions, outermost first
        for t in sorted(range(-g[i - 1], g[i - 1] + 1), key=abs):
            if t >= lb[i] and (left - t * w[i]) % g[i - 1] == 0:
                d[i] = t
                left -= t * w[i]
                break
    best = None
    if len(w) == 1:
        return [left // w[0]] if left % w[0] == 0 and left // w[0] >= lb[0] else None
    for d1 in range(max(-span, lb[1]), span + 1):
        r = left - d1 * w[1]
        if r % w[0] == 0 and r // w[0] >= lb[0]:
            c = abs(r // w[0]) + abs(d1)
            if best is None or c < best[0]:
                best = (c, r // w[0], d1)
    if best is None:
        return None
    d[0], d[1] = best[1], best[2]
    return d


def _exact(n: int, raw: list[float], target: int, floor: int = 1) -> list[int]:
    """Friendly rounding with an exact total.

    Every multiplier is rounded to two significant figures, the top (edge) to three, never below the
    floor. Buckets of 10x and more stay on that grid; buckets below 10x (the centre side) may move by
    whole cents. The large buckets are first moved along their grid so
    that the remaining total is reachable by the small ones (it must be a multiple of the gcd of
    their weights: for a prime n every weight but the edge's is a multiple of n); then the fewest
    small buckets nearest the centre move by cents to make sum C(n, k) m_k == target exactly. Among
    the grid choices that work, the one with the least total relative drift from the raw values. The
    table must stay monotone and never fall below the floor."""
    from itertools import product
    half = n // 2
    w = _weights(n)                                   # w[i] for position i from the centre
    t0 = [max(floor, sig_round(x, 2)) for x in raw]
    t0[0] = t0[n] = max(floor, sig_round(raw[0], 3))
    big = [k for k in range(half + 1) if t0[k] >= 1000 or k == 0]          # grid-bound positions (k)
    small = [k for k in range(half, -1, -1) if k not in big]               # centre first
    ws = [w[half - k] for k in small]
    g = 0
    for x in ws:
        g = gcd(g, x)
    # candidates for each grid-bound bucket: nearest grid values first
    cands = []
    for k in big:
        cands.append(_sig_candidates(raw[k], 3, 25) if k == 0 else _sig_candidates(raw[k], 2, 5))
    best = None
    for combo in product(*[range(len(c)) for c in cands]):
        rank = sum(abs(c[i] - raw[k]) / raw[k] for k, c, i in zip(big, cands, combo))   # relative drift
        if best is not None and rank >= best[0]:
            continue
        t = list(t0)
        for k, c, i in zip(big, cands, combo):
            t[k] = t[n - k] = max(floor, c[i])
        resid = target - sum(comb(n, k) * m for k, m in enumerate(t))
        if not ws or resid % g:
            continue
        for j in range(1, len(ws) + 1):
            d = _solve(ws[:j], resid, [floor - t[k] for k in small[:j]]) if j > 1 else (
                [resid // ws[0]] if resid % ws[0] == 0 and resid // ws[0] >= floor - t[small[0]] else None)
            if d is None:
                continue
            u = list(t)
            for x, k in zip(d, small):
                u[k] += x
                u[n - k] = u[k]
            if monotone(tuple(u)) and min(u) >= floor and all(u[k] < 1000 or u[k] == t[k] for k in small):
                best = (rank, u)
                break
    if best is None:
        raise ValueError(f"no exact adjustment for n={n}")
    return best[1]


@lru_cache(maxsize=None)
def build_table(n: int, risk: str, p_game: int, cfg_path: str = str(DEFAULT_PATH)) -> tuple[int, ...]:
    """The paytable for n rows and a risk level at paytable RTP p_game, in multiplier cents."""
    cfg = load_config(cfg_path)
    floor, sd16 = cfg.risk(risk)
    g = gamma_for(sd16, floor, p_game)
    raw = [x * 100 for x in _raw(n, g, floor / 100, p_game / 100)]
    raw = [(raw[k] + raw[n - k]) / 2 for k in range(n + 1)]   # exact symmetry
    # c is fixed by the RTP before rounding; if no exact friendly table exists at that c (the centre
    # would have to drop below the floor), c is nudged in 0.1% steps, nearest first, until one does.
    t = None
    for step in sorted(range(-30, 31), key=lambda i: (abs(i), i)):
        sc = 1 + step / 1000
        try:
            t = _exact(n, [floor + (x - floor) * sc for x in raw], p_game * 2 ** n, floor)
            break
        except ValueError:
            continue
    if t is None:
        raise ValueError(f"no exact table for n={n}, {risk}")
    assert rtp(tuple(t)) == Fraction(p_game, 100)
    return tuple(t)


def tables(cfg: PlinkoConfig) -> dict[tuple[int, str], tuple[int, ...]]:
    return {(n, r): build_table(n, r, cfg.p_game) for n in range(cfg.rows[0], cfg.rows[1] + 1) for r in RISKS}


def max_bet(cfg: PlinkoConfig, table: tuple[int, ...]) -> int:
    """Largest ladder bet whose top payout fits under W (cents); 0 if none does."""
    ok = [b for b in cfg.bets if b * max(table) // 100 <= cfg.max_win]
    return max(ok) if ok else 0


def monotone(table: tuple[int, ...]) -> bool:
    """Multipliers never fall away from the centre."""
    n = len(table) - 1
    left = table[: n // 2 + 1]
    return all(a >= b for a, b in zip(left, left[1:]))


# ---------------------------------------------------------------- honey jars
JARS = ("royal", "gold", "wildflower")


def jar_of(cfg: PlinkoConfig, n: int, k: int) -> str:
    q = prob(n, k)
    return "royal" if q < cfg.royal_below else "gold" if q < cfg.gold_below else "wildflower"


def honey_rates(cfg: PlinkoConfig, n: int) -> list[Fraction]:
    """h_k, honey per ball in bets: (budget/3) / (#buckets in the jar * P(k)). sum_k P(k) h_k = budget."""
    share = Fraction(cfg.honey_budget, 100) / len(JARS)
    jars = [jar_of(cfg, n, k) for k in range(n + 1)]
    size = {j: jars.count(j) for j in JARS}
    if min(size.values()) == 0:
        raise ValueError(f"an empty jar at n={n}")
    return [share / (size[jars[k]] * prob(n, k)) for k in range(n + 1)]


def honey_value(cfg: PlinkoConfig, n: int) -> Fraction:
    """Expected honey per ball, in bets: exactly the budget (the deferred payout's price)."""
    return sum(prob(n, k) * h for k, h in enumerate(honey_rates(cfg, n)))


def jar_payout_bound(cfg: PlinkoConfig) -> Fraction:
    """The largest jar payout, in bets: just under fill_units plus the largest single ball's honey."""
    return cfg.fill_units + max(max(honey_rates(cfg, n)) for n in range(cfg.rows[0], cfg.rows[1] + 1))


def balls_per_fill(cfg: PlinkoConfig, n: int) -> dict[str, float]:
    """Mean balls between fills of each jar at n rows (renewal: fill size / honey per ball, ignoring
    the overshoot, so a slight underestimate)."""
    h = honey_rates(cfg, n)
    out = {}
    for j in JARS:
        per_ball = sum(prob(n, k) * h[k] for k in range(n + 1) if jar_of(cfg, n, k) == j)
        out[j] = float(cfg.fill_units / per_ball)
    return out


def show(m: int) -> str:
    x = m / 100
    return f"{x:,.0f}" if x >= 10 else f"{x:.2f}".rstrip("0").rstrip(".") if x >= 1 else f"{x:.2f}"


def main():
    cfg = load_config()
    print(f"{cfg.game} {cfg.version}: setting {cfg.p}%, paytable {cfg.p_game}%, W = {cfg.max_win // 100:,}")
    for r in RISKS:
        f, s = cfg.risk(r)
        print(f"\n{r}: floor {f / 100:.2f}x, sd16 {s}, gamma {gamma_for(s, f, cfg.p_game):.4f}")
        for n in range(cfg.rows[0], cfg.rows[1] + 1):
            t = build_table(n, r, cfg.p_game)
            st = stats(t)
            half = " ".join(show(m) for m in t[: n // 2 + 1])
            print(f"  {n:2d} rows  sd {st['sd']:6.2f}  hit {float(st['hit']):5.1%}  max bet {max_bet(cfg, t) // 100:3d}"
                  f"  {'ok' if monotone(t) else 'NOT MONOTONE'}  | {half}")
    print("\nhoney: expected value per ball (bets):", {n: str(honey_value(cfg, n)) for n in (8, 12, 16)})
    print("largest jar payout (bets):", f"{float(jar_payout_bound(cfg)):.1f}")
    for n in (8, 12, 16):
        print(f"  {n} rows, mean balls per fill:", {j: round(v) for j, v in balls_per_fill(cfg, n).items()})


if __name__ == "__main__":
    main()
