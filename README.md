# Crash, Mines and Plinko: instant games from the maths up

Three instant games, each with its mathematics computed exactly, verified against a C++ simulation of the real provably fair pipeline (10⁹ rounds per game), written up as a Math Specification a developer can implement from, and playable in the browser with live statistics beside the game. Play money only.

**[Play in the browser](https://amirzablo.github.io/crash-instant-maths/)** · Design notes (PDF): [Crash](crash/spec/guide/design_notes.pdf) · [Mines](mines/spec/guide/design_notes.pdf) · [Plinko](plinko/spec/guide/design_notes.pdf) · Math Specifications: [Crash](crash/spec/MathSpec.md) · [Mines](mines/spec/MathSpec.md) · [Plinko](plinko/spec/MathSpec.md)

A companion to the slot project [Schrödinger's Cat](https://github.com/AmirZablo/schrodingers-cat-slot).

## Contents

1. [The games](#1-the-games)
2. [Verification](#2-verification)
3. [The operator's risk](#3-the-operators-risk)
4. [Architecture](#4-architecture)
5. [Running and rebuilding](#5-running-and-rebuilding)

## 1. The games

Each game follows the industry standard for its genre (RTP set by the operator, 95–99%, default 97%; provably fair seeds; a max win enforced without cutting payouts) and adds one original feature, priced exactly into the RTP: the paytable runs one point lower and the feature returns at most that point, whatever the player does.

### Marathon Crash

![Marathon Crash](docs/img/crash.png)

An unfit runner attempts a marathon; the distance in metres is the multiplier, and the finish line (42,195 m) is the cap. Crash points follow the standard scaled formula, so the chance of reaching x is ρ/x and every target returns exactly ρ; they come from a published SHA-256 hash chain.

- **Feature: the training block.** Ten cash-outs in a row at 2× or more pay 29.6× the smallest bet of the run; sitting a round out never breaks it. Priced at its optimal strategy, with the smallest-bet rule against bet switching.
- **Operator results.** One crash point settles every bet in a round, so the variance is λA + λ²B and the bankroll grows with traffic; a round limit R caps the worst round, and the RTP setting can be inferred from the bust rate within about two days.

### Relic Mines: The 24th Chamber

![Relic Mines](docs/img/mines.png)

A 5×5 floor of stones; the chamber's depth is its number of traps (1–24), and the single safe stone of chamber 24 holds the relic. The multiplier after k safe steps is ρ / P(m, k) with P(m, k) = C(25−m, k)/C(25, k), kept exact; payouts are floored to the cent.

- **Every strategy returns ρ** (a martingale); the chamber only changes the path, since a bet leaving at x has won with probability exactly ρ/x. The grid is symmetric, x(m, k) = x(k, m), and the game shows each prize's mirror.
- **Feature: the explorer's journal.** Escape every chamber with 20× or more, in any order, and the journal pays 12.10× the smallest page bet; priced by optional stopping at the cheapest play (1,209.6 bets per journal).
- **Fairness.** HMAC-SHA256 words and a partial Fisher–Yates shuffle with Lemire's exact draw; the live χ² of trap positions is corrected for drawing without replacement.

### Hive Plinko

![Hive Plinko](docs/img/plinko.png)

A drop of honey falls through a honeycomb, 8–16 rows, three risk levels. The path is one HMAC bit per row, so bucket k has probability C(n, k)/2ⁿ, and the animation follows those bits.

- **All 27 paytables from one published rule.** m(z) = f + c·(e^{γ|z|} − 1) on the bucket's z-score; γ is set once per risk so the 16-row table has volatility 1, 3 or 9 bets; multipliers are rounded to friendly values and the centre adjusted in whole cents so that Σ C(n, k)·m_k = p·2ⁿ **exactly**, at every RTP version. (For a prime n every weight but the edge's is a multiple of n, so the large buckets must help: the rule handles it.)
- **Feature: honey jars.** Every ball adds honey to its bucket's jar (rarer buckets add more); a full jar pays all its honey. A deferred payout, so it is worth exactly one point for every strategy, by linearity, with no optimal-strategy argument needed.
- **Max win** by a per-table maximum bet, so no payout is ever cut; several balls can be in the air at once.

## 2. Verification

| Game | Simulation (C++, real pipeline) | Result |
|---|---|---|
| Crash | 10⁹ rounds per RTP version through the hash chain | PASS at every version (97%: max \|z\| = 1.23, χ² p = 0.44) |
| Mines | 10⁹ rounds, all 24 chambers: 300 z-tests on P(m, k), 24 χ² of trap positions | PASS, max \|z\| = 2.92 |
| Plinko | 10⁹ balls: 153 z-tests (bucket odds, RTP of all 27 tables, honey), χ² of all 65,536 16-row paths | PASS, max \|z\| = 2.36, paths p = 0.33 |

Each simulator reproduces the Python reference exactly on test vectors. Exact values come from Python (rational arithmetic where it matters); pytest covers the identities, the feature prices, the provably fair code and the game servers (210 tests).

## 3. The operator's risk

The same assumed player population (mean bet about €8) in all three games; bankroll for 1% ruin:

| Players per round | Crash | Mines | Plinko |
|---|---|---|---|
| 50 | €122k | €45.6k | €43.5k |
| 500 | €619k | €45.6k | €43.5k |
| 5,000 | €5.70M | €45.6k | €43.5k |

Mines boards and Plinko paths are drawn for one bet each, so bets are independent and the Lundberg coefficient, hence the bankroll, does not depend on traffic; one crash point settles a whole round, so crash's bankroll grows with it. The diffusion approximation underestimates all of them, because payouts are heavy-tailed.

## 4. Architecture

```
crash/ mines/ plinko/      one folder per game
  config/                  the game's parameters (JSON), read by everything else
  maths/                   exact calculator, feature pricing, exposure
  fair/                    provably fair reference (hash chain / HMAC)
  sim/                     C++ simulator of the real pipeline + Python verifier
  app/server.py            the game engine the web page runs
  spec/                    Math Specification generator; spec/guide: design notes (LaTeX)
  tests/                   pytest
common/stats.py            z-test and chi-square helpers
web/                       the playable pages (GitHub Pages)
```

The pages run the same Python engine in the browser through Pyodide, in a Web Worker: the rules, payouts and provably fair code are the tested ones, not a JavaScript copy. Each game has a calibration badge (exact checks of the running engine's paytable, the 10⁹-round lab result and live tests of your own session, in one dialog), a "?" rules dialog built from the running configuration, and a statistics panel (session against the exact theory, provably fair verification, operator settings and the simulation results).

## 5. Running and rebuilding

```bash
pip install -r requirements.txt
pytest                                   # all tests
python -m crash.maths --rtp all          # exact calculators
python -m mines.maths.game
python -m plinko.maths.game
make -C mines/sim run && python -m mines.sim.verify mines/reports/mines_sim       # 10^9-round simulations
make -C plinko/sim run && python -m plinko.sim.verify plinko/reports/plinko_sim
python -m plinko.spec.build_spec         # Math Specifications (likewise crash, mines)
python3 web/build_bundle.py              # bundle the engines for the web pages
python3 -m http.server -d web 8000       # play locally at http://localhost:8000
```

Simulation reports (`*/reports/`) are generated, not stored. Every figure in the specifications and design notes is computed from the code.

Play money only: a mathematics portfolio project, not a gambling product.
