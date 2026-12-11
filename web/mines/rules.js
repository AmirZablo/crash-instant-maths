// Game rules: what a player needs to know, in one scrolling dialog (as in the slot).
// Every number comes from the running engine's config and state.
import { eur, mult } from "./panel.js?v=0.1.7";

export function rulesHTML(A) {
  const c = A.config, s = A.state, j = c.journal, lad = A.ladder;
  return `<h2>How to play</h2>
  <div class="rules-body">
    <h4>The round</h4>
    <p>An explorer goes down a cave looking for a relic. Each chamber has a floor of <b>25 stones</b>; its depth is its
    number of <b>traps</b>, from 1 near the entrance to 24 at the bottom. Pick a chamber on the depth bar and a bet
    (${eur(c.bets[0], 0)} to ${eur(c.bets[c.bets.length - 1], 0)}), then descend.</p>
    <p>Click stones to step on them (or press <b>Random step</b>). Every safe stone raises the prize; a trap ends the
    round and the bet is lost. After any safe step you may <b>escape with the loot</b>: you are paid bet × the current
    multiplier. Clearing every safe stone escapes for you.</p>

    <h4>The prizes</h4>
    <p>With m traps, k safe steps in a row happen with probability C(25 − m, k) / C(25, k), and the multiplier is
    ${s.p_game}% divided by that probability. So every way of playing returns the same: ${s.p_game}% on average, whatever
    the chamber, the stones you choose or when you leave. During a round the strip shows the exact chance that the next
    step is safe, (25 − m − k) / (25 − k). Every stone you have not stepped on is equally likely to hide a trap: no
    stone looks different from another.</p>
    ${lad ? `<p>Chamber ${lad.m} at ${eur(lad.bet, 0)}: first step ${mult(lad.x[0])}, clear the floor ${mult(lad.x[lad.x.length - 1])}.
    The Play tab lists every step.</p>` : ""}
    <p><b>The mirror.</b> Chamber m after k steps pays exactly like chamber k after m steps, with the same odds; the
    strip shows the mirror of your prize.</p>
    <p><b>The relic.</b> Chamber 24 has a single safe stone, and the relic is under it. Find it and it is yours to keep
    (a trophy on your shelf).</p>

    <h4>Max win</h4>
    <p>${eur(c.max_win, 0)} per bet. Once the next step could pay more, the bet escapes automatically. The payout is never
    cut, so the return stays the same.</p>

    ${s.journal_on ? `<h4>The explorer's journal</h4>
    <p>Escape from a chamber with <b>${mult(j.threshold)} or more</b> to sketch its page. When all 24 pages are sketched the
    cave is fully mapped and the journal pays <b>${j.B.toFixed(2)}×</b> the smallest bet that sketched a page; then a new
    journal begins. Play the chambers in any order. To fund it, the prizes return ${s.p_game}% instead of ${s.rtp}%; the
    journal returns at most the difference, whatever you do.</p>` : ""}

    <h4>Fairness</h4>
    <p>The traps are placed before your first step, from a server seed whose hash is shown first, your client seed and
    a round number. After the round the seed is revealed and anyone can recompute the floor (Fair tab).</p>

    <h4>Disconnection</h4>
    <p>The round stays open with its floor fixed; when you return you may step on or escape.</p>

    <h4>Return</h4>
    <p>The theoretical return to player is <b>${s.rtp}%</b>${s.journal_on ? ", including the journal" : ""}, the long-run
    average over all players; any session can end far above or below it.</p>
    <p class="note">Play money only. A malfunction voids all pays and plays.</p>
  </div>`;
}
