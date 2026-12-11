// Game rules: what a player needs to know, in one scrolling dialog (as in the slot).
// Every number comes from the running engine's config and state, so the rules always describe
// the game actually being played.
import { eur, mult, dist } from "./panel.js";

const pct = (v, d = 2) => `${(100 * v).toFixed(d)}%`;
const oneIn = (q) => q >= 0.01 ? pct(q, q >= 0.1 ? 0 : 1) : `1 in ${Math.round(1 / q).toLocaleString("en-GB")}`;

export function rulesHTML(A) {
  const c = A.config, s = A.state, p = s.p_game / 100, cap = c.cap;
  const reach = (x) => Math.min(1, p * 100 / x);                     // P(the runner reaches x), multiplier cents
  const st = c.streak;
  const stages = c.stages.slice(1).map((g) => `<tr><td>${g.name}</td><td>${dist(g.c)}</td><td>${oneIn(reach(g.c))}</td></tr>`).join("");
  return `<h2>How to play</h2>
  <div class="rules-body">
    <h4>The round</h4>
    <p>An unfit runner attempts a marathon. The distance he covers, in metres, is the <b>multiplier</b>: at 2.37 m a bet
    is worth 2.37 times its stake. Each round has a betting window of ${c.window_s} s, the run, and a pause of ${c.pause_s} s.
    At a random moment the runner <b>collapses</b>: bets still running at that moment are lost.</p>
    <p>Place a bet (${eur(c.bets[0], 0)} to ${eur(c.bets[c.bets.length - 1], 0)}) during the window. Then either set an
    <b>automatic cash-out</b> target (from ${mult(c.min_target)}) before the run, or press <b>Cash out</b> during the run.
    A cash-out at multiplier x pays bet × x. Everyone in the round watches the same runner.</p>

    <h4>The odds</h4>
    <p>The chance that the runner reaches x is ${s.p_game}% / x: twice as far is always half as likely, wherever he is.
    So every target returns the same: ${s.p_game}% of the stake on average. ${pct(1 - p / 1.01, 1)} of runs end before
    1.01 m (an instant collapse). The finish line, <b>${mult(cap)}</b> (${(cap / 100).toLocaleString("en-GB")} m), is the
    largest multiplier.</p>
    <table class="rules-table"><tr><th>Medal stage</th><th>Distance</th><th>Chance to reach</th></tr>${stages}</table>
    <p>A medal is yours when <b>you cash out</b> past its stage.</p>

    <h4>Limits</h4>
    <p><b>Max win ${eur(c.max_win, 0)} per bet:</b> a bet is cashed out automatically when its payout reaches it.
    ${c.R ? `<b>Round limit ${eur(c.R, 0)}:</b> if the round's total payouts would pass it, every running bet is cashed out
    at the same multiplier just before (very rare). ` : ""}Neither lowers your return: a cash-out is just an earlier
    target.</p>

    ${s.streak_on ? `<h4>The training block</h4>
    <p>Cash out at <b>${mult(st.t0)} or more</b> in <b>${st.n} rounds in a row</b> that you play, and the block pays
    <b>${st.B.toFixed(2)}×</b> the smallest bet of those ${st.n} rounds. Rounds you sit out do not break it; a lost bet or a
    cash-out below ${mult(st.t0)} starts it again. To fund it, the run returns ${s.p_game}% instead of ${s.rtp}%; the
    block returns at most the difference, whatever you do.</p>` : ""}

    <h4>Fairness</h4>
    <p>Every crash point comes from a published hash chain (the Bustabit standard): the chain's last hash is shown before
    any round, and after each round its hash and the formula let anyone recompute the crash point (Fair tab).</p>

    <h4>Disconnection</h4>
    <p>A bet with an automatic target runs to its target. A bet without one rides until the collapse.</p>

    <h4>Return</h4>
    <p>The theoretical return to player is <b>${s.rtp}%</b>${s.streak_on ? `, including the training block` : ""}. It is the
    long-run average over all players: any session can end far above or below it.</p>
    <p class="note">Play money only. A reality check appears every 30 minutes. A malfunction voids all pays and plays.</p>
  </div>`;
}
