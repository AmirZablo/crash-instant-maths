// Game rules: what a player needs to know, in one scrolling dialog (as in the slot).
// Every number comes from the running engine's config and state.
import { eur, mult, odds, JAR } from "./panel.js?v=0.1.4";

export function rulesHTML(A) {
  const c = A.config, s = A.state, H = c.honey, t = A.table, n = A.rows, P = c.prob[n];
  const caps = Object.entries(c.tables).filter(([, x]) => x.max_bet < c.bets[c.bets.length - 1])
    .map(([k, x]) => `${k.replace("/", " rows, ")} risk: ${eur(x.max_bet, 0)}`).join("; ");
  return `<h2>How to play</h2>
  <div class="rules-body">
    <h4>A ball</h4>
    <p>A drop of honey falls through a honeycomb. At every row it bounces left or right, each with probability ½, and it
    lands in one of the jars along the bottom. Each jar pays a multiple of your bet, printed on it.</p>
    <p>Choose the number of <b>rows</b> (${c.rows[0]} to ${c.rows[1]}), the <b>risk</b> and a bet (${eur(c.bets[0], 0)} to
    ${eur(c.bets[c.bets.length - 1], 0)}), then press <b>Drop</b> or the space bar. You can drop again while earlier balls
    are still falling: every ball is its own bet, settled when it lands.</p>

    <h4>Rows and risk</h4>
    <p>More rows spread the balls wider: the edges get rarer and pay more. Higher risk pays more at the edges and less in
    the middle. Every one of the 27 tables returns exactly <b>${s.p_game}%</b> of the stake on average: they differ only in
    how often and how much they pay. With ${n} rows a ball lands in the edge jar ${odds(P[0])} on each side.</p>
    <p>This table (${n} rows, ${A.risk} risk): top ${mult(Math.max(...t.m))}, pays more than the bet ${(100 * t.hit).toFixed(1)}%
    of the time. The Play tab lists every jar with its odds.</p>

    ${s.honey_on ? `<h4>Honey jars</h4>
    <p>Every ball also adds <b>honey</b> to one of three jars on the shelf: <span style="color:${JAR.royal.c}">Royal jelly</span>
    for the rarest buckets (less than ${Math.round(100 * H.royal_below)}% of balls), <span style="color:${JAR.gold.c}">Gold</span>
    (less than ${Math.round(100 * H.gold_below)}%), <span style="color:${JAR.wildflower.c}">Wildflower</span> for the rest. Rarer
    buckets add more honey. When a jar holds <b>${H.fill} bets' worth</b>, it pays <b>all its honey</b> and starts again.
    Your jars are kept between visits.</p>
    <p>The honey is worth exactly ${H.budget}% of every bet, whatever rows, risk or bets you choose: it is only paid later.
    To fund it, the tables return ${s.p_game}% instead of ${s.rtp}%.</p>` : ""}

    <h4>Max win</h4>
    <p>${eur(c.max_win, 0)} per ball. Each table allows only the bets whose top payout fits under it, so a payout is
    never cut.${caps ? ` Capped tables: ${caps}.` : ""}</p>

    <h4>Fairness</h4>
    <p>A ball's path is fixed before it falls: one bit per row from a server seed whose hash is shown first, your client
    seed and a ball number. The animation follows those bits. After the ball the seed is revealed and anyone can
    recompute the path (Fair tab).</p>

    <h4>Disconnection</h4>
    <p>A ball already dropped has a fixed path: it is settled and paid as if you were watching.</p>

    <h4>Return</h4>
    <p>The theoretical return to player is <b>${s.rtp}%</b>${s.honey_on ? ", including the honey" : ""}, the long-run average
    over all players; any session can end far above or below it.</p>
    <p class="note">Play money only. A malfunction voids all pays and plays.</p>
  </div>`;
}
