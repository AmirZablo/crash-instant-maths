// The statistics panel: Play, Journal, Fair, Operator. Every figure comes from the engine.

export const eur = (c, d = 2) => (c < 0 ? "−€" : "€") + (Math.abs(c) / 100).toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
export const mult = (x) => (x / 100).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + "×";
export const pct = (x, d = 2) => (100 * x).toFixed(d) + "%";

// chance that k steps are all safe with m traps
export function survival(m, k) {
  let p = 1;
  for (let j = 0; j < k; j++) p *= (25 - m - j) / (25 - j);
  return p;
}

// upper tail of the chi-square distribution (regularised incomplete gamma Q(dof/2, x/2))
export function chi2Sf(x, dof) {
  const a = dof / 2, z = x / 2;
  if (z <= 0) return 1;
  const lg = lgamma(a);
  if (z < a + 1) {                       // series for P, then 1 - P
    let sum = 1 / a, term = sum;
    for (let n = 1; n < 500; n++) { term *= z / (a + n); sum += term; if (term < sum * 1e-15) break; }
    return 1 - sum * Math.exp(-z + a * Math.log(z) - lg);
  }
  let b = z + 1 - a, c = 1e300, d = 1 / b, h = d;     // continued fraction for Q
  for (let i = 1; i < 500; i++) {
    const an = -i * (i - a); b += 2;
    d = an * d + b; if (Math.abs(d) < 1e-300) d = 1e-300;
    c = b + an / c; if (Math.abs(c) < 1e-300) c = 1e-300;
    d = 1 / d; const del = d * c; h *= del; if (Math.abs(del - 1) < 1e-15) break;
  }
  return Math.exp(-z + a * Math.log(z) - lg) * h;
}
function lgamma(x) {
  const g = [76.18009172947146, -86.50532032941677, 24.01409824083091, -1.231739572450155, 0.1208650973866179e-2, -0.5395239384953e-5];
  let y = x, t = x + 5.5; t -= (x + 0.5) * Math.log(t);
  let s = 1.000000000190015; for (const c of g) s += c / ++y;
  return -t + Math.log(2.5066282746310005 * s / x);
}

function mini(rec) {
  return `<span class="mini">${Array.from({ length: 25 }, (_, i) => {
    const c = i === rec.stone && rec.end === "trap" ? "x" : rec.traps.includes(i) ? "t" : rec.safe.includes(i) ? "s" : "";
    return `<i class="${c}"></i>`;
  }).join("")}</span>`;
}

const END = { trap: "trap", escaped: "escaped", cleared: "cleared the floor", max_win: "max win" };

// ---------------------------------------------------------------- Play
export function renderPlay(A) {
  const s = A.state, me = s.me, r = s.round, lad = A.ladder;
  const net = s.balance - s.deposits;
  const rtp = me.staked ? me.paid / me.staked : null;
  const z = me.safe_var > 0 ? (me.safe - me.safe_expected) / Math.sqrt(me.safe_var) : null;
  let rows = "";
  if (lad) {
    const k = r ? r.k : 0;
    rows = lad.x.map((x, i) => {
      const kk = i + 1, cut = kk > lad.k_max;
      const tags = [kk === lad.k_star && s.journal_on ? "journal page" : "", kk === 25 - lad.m ? "clear" : "", cut ? "W" : ""].filter(Boolean).join(" · ");
      return `<tr class="${kk === k ? "now" : ""} ${cut ? "cut" : ""}"><td>${kk}</td><td>${mult(x)}</td>
        <td>${eur(lad.pay[i], 2)}</td><td>${pct(survival(lad.m, kk), kk > 8 ? 4 : 2)}</td>
        <td class="tag">${tags}</td></tr>`;
    }).join("");
  }
  return `
    <h3>This session</h3>
    <div class="kpis">
      <div><label>Rounds</label><b>${me.rounds}</b></div>
      <div><label>Net</label><b class="${net >= 0 ? "pos" : "neg"}">${eur(net, 0)}</b></div>
      <div><label>Your return</label><b>${rtp === null ? "—" : pct(rtp)}</b></div>
      <div><label>Best escape</label><b>${me.best ? mult(me.best) : "—"}</b></div>
    </div>
    <p class="note">Every way of playing returns ${s.p_game}% of the stake in the long run${s.journal_on ? `, and the
      journal adds up to ${s.rtp - s.p_game} point for players who fill it (RTP ${s.rtp}% at most)` : ""}. Your return
      swings around that: a few rounds say little.</p>
    <h3>Are the stones fair? <small>every step you took</small></h3>
    <table class="kv">
      <tr><td>Steps</td><td>${me.steps}</td></tr>
      <tr><td>Safe</td><td>${me.safe} <small class="note">(expected ${me.safe_expected.toFixed(1)})</small></td></tr>
      <tr><td>z-score</td><td>${z === null ? "—" : z.toFixed(2)}</td></tr>
    </table>
    <p class="note">Each step is safe with probability (25 − traps − steps so far) / (25 − steps so far). |z| above 3
      would be suspicious; the board is fixed by the seeds before your first step (Fair tab).</p>
    <h3>Chamber ${lad ? lad.m : ""} prizes <small>bet ${lad ? eur(lad.bet, 0) : ""}</small></h3>
    <table class="ladder"><tr><th>Step</th><th>Prize</th><th>Pays</th><th>Chance to get here</th><th></th></tr>${rows}</table>
    <p class="note">Chance to get here = ${s.p_game}% ÷ prize, in every chamber: two cells with the same prize have the
      same odds. Chamber m with k steps pays exactly like chamber k with m steps.</p>`;
}

// ---------------------------------------------------------------- Journal
export function renderJournal(A) {
  const s = A.state, c = A.config.journal, pages = s.journal, n = Object.keys(pages).length;
  const bets = Object.values(pages);
  const minBet = bets.length ? Math.min(...bets) : null;
  const grid = Array.from({ length: 24 }, (_, i) => {
    const m = i + 1, b = pages[m];
    return `<div class="page ${b ? "done" : ""}" title="Chamber ${m}: leave with ${mult(c.threshold)} or more (cheapest: ${c.steps[m]} step${c.steps[m] > 1 ? "s" : ""}, ${mult(c.x[m])})">
      <b>${m}</b><div class="sketch">${b ? (m === 24 ? "◆" : "✎") : ""}</div><span>${b ? eur(b, 0) : `${c.steps[m]} step${c.steps[m] > 1 ? "s" : ""}`}</span></div>`;
  }).join("");
  return `
    <h3>The explorer's journal ${s.journal_on ? "" : "<small>(off: the operator turned it off)</small>"}</h3>
    <p class="note">Leave a chamber with ${mult(c.threshold)} or more to sketch its page. Sketch all 24 and the cave is
      fully mapped: the journal pays <b>${c.B.toFixed(2)}×</b> the smallest bet that sketched a page, then starts again.
      Skip chambers and play them in any order: the pages wait for you.</p>
    <div class="progress"><div style="width:${100 * n / 24}%"></div></div>
    <p><b>${n} / 24</b> pages${minBet ? ` · bonus now: ${eur(Math.round(c.B * minBet), 2)} (${c.B.toFixed(2)} × ${eur(minBet, 0)})` : ""}</p>
    <div class="pages">${grid}</div>
    <p class="note">Each blank page shows the fewest steps that reach ${mult(c.threshold)} there.</p>
    <h3>Relic shelf</h3>
    <div class="shelf">${s.me.relics ? "🗿".repeat(Math.min(s.me.relics, 30)) : '<span class="note">Chamber 24 has one safe stone, and the relic is under it.</span>'}</div>
    ${s.me.relics > 30 ? `<p class="note">${s.me.relics} relics</p>` : ""}
    <h3>How the bonus is priced</h3>
    <p class="note">A page needs one escape at ${mult(c.threshold)} or more in its chamber. The cheapest way is to aim
      straight for the fewest steps that reach it, which succeeds with probability P(m, k*) = ${s.p_game}% ÷ prize. So
      filling the journal takes at least Σ 1/P(m, k*) = <b>${c.bets.toFixed(1)}</b> bets on average, whatever the
      strategy and however the bets vary (a bet is chosen before its outcome, so the stake in a chamber averages the
      winning bet ÷ P). The bonus is ${c.budget}% of that: B = ${c.budget}% × ${c.bets.toFixed(1)} = ${c.B.toFixed(2)}×.
      It can return at most ${c.budget} point, which the paytable gives up (${s.p_game}% instead of ${s.rtp}%).</p>
    ${s.journal_on ? "" : '<p class="note">With the journal off, the paytable runs at the full setting.</p>'}`;
}

// ---------------------------------------------------------------- Fair
export function renderFair(A) {
  const s = A.state;
  const hist = s.history.slice().reverse().map((h, i) => `
    <tr><td>${h.nonce}</td><td>${h.m}</td><td>${mini(h)}</td><td>${END[h.end]}${h.k ? ` · ${h.k} step${h.k > 1 ? "s" : ""}` : ""}</td>
      <td class="${h.pay > 0 ? "pos" : ""}">${h.pay ? eur(h.pay) : "—"}</td>
      <td><button class="link" data-verify="${s.history.length - 1 - i}">verify</button><span id="v-${h.nonce}"></span></td></tr>`).join("");
  return `
    <h3>Next round</h3>
    <table class="kv">
      <tr><td>Server seed hash</td><td><code>${s.commitment}</code></td></tr>
      <tr><td>Nonce</td><td>${s.nonce}</td></tr>
    </table>
    <div class="verify settings">
      <label>Client seed (yours: change it whenever no round is open)</label>
      <div><input type="text" id="client-seed" value="${s.client_seed}" maxlength="32"> <button class="link" id="set-seed">set</button></div>
    </div>
    <p class="note">The traps are fixed before your first step: HMAC-SHA256(server seed, "client:nonce:cursor") gives
      32-bit words, and an unbiased Fisher–Yates shuffle (Lemire's draw with rejection) picks the trap stones. The hash
      above commits the operator to the server seed; after the round the seed is shown, so anyone can rebuild the board.</p>
    <h3>Your rounds <small>newest first</small></h3>
    <table><tr><th>Nonce</th><th>Ch.</th><th>Board</th><th>End</th><th>Paid</th><th></th></tr>${hist || '<tr><td colspan="6" class="note">No rounds yet.</td></tr>'}</table>`;
}

// ---------------------------------------------------------------- Operator
export function renderOperator(A) {
  const s = A.state, op = s.op, cfg = A.config;
  const hold = op.stake ? 1 - op.payout / op.stake : null;
  const e = s.trap_expected;
  const chi = s.trap_c > 0 ? s.trap_counts.reduce((a, o) => a + (o - e) ** 2, 0) / s.trap_c : null;
  const ex = A.exposure, cb = A.crash_bankroll, lab = A.lab;
  return `
    <h3>Settings <small>between rounds</small></h3>
    <div class="settings">
      <label>RTP setting <select id="rtp">${cfg.versions.map((v) => `<option ${v === s.rtp ? "selected" : ""}>${v}</option>`).join("")}</select> %</label>
      <label><input type="checkbox" id="journal-on" ${s.journal_on ? "checked" : ""}> Explorer's journal (paytable at setting − ${cfg.journal.budget} point)</label>
      <div class="note">Max win per bet W = ${eur(cfg.max_win, 0)}: the bet escapes automatically once the next step could pay more. The payout is never cut, so W costs no RTP.</div>
    </div>
    <h3>Books</h3>
    <table class="kv">
      <tr><td>Rounds</td><td>${op.rounds}</td></tr>
      <tr><td>Stake</td><td>${eur(op.stake, 0)}</td></tr>
      <tr><td>Paid (incl. journal)</td><td>${eur(op.payout, 0)}</td></tr>
      <tr><td>Hold</td><td>${hold === null ? "—" : pct(hold)} <small class="note">(at most ${pct(1 - s.rtp / 100)} expected; more if players do not chase the journal)</small></td></tr>
    </table>
    <h3>Trap positions <small>a live integrity check</small></h3>
    <table class="kv">
      <tr><td>Traps placed</td><td>${s.trap_counts.reduce((a, b) => a + b, 0)}</td></tr>
      <tr><td>χ² (24 dof)</td><td>${chi === null ? "—" : chi.toFixed(1)}</td></tr>
      <tr><td>p-value</td><td>${chi === null ? "—" : chi2Sf(chi, 24).toFixed(3)}</td></tr>
    </table>
    <p class="note">Traps are drawn without replacement, so the statistic divides by the exact covariance scale
      Σ (m/25)(1 − m/25)(25/24), not by the expected count. In Mines the RTP is printed in the paytable (x(1, 1) = 25p/24),
      so an audit only has to check the paytable and the shuffle. In crash it hides in the bust rate.</p>
    <h3>Exposure <small>every board is the player's own</small></h3>
    ${ex ? `<p class="note">Bets are independent, so the bankroll for a 1% chance of ruin does not grow with traffic:
      <b>${eur(100 * ex.bankroll_ruin_1pct_eur, 0)}</b> at any number of players (assumed population, mean bet
      ${eur(100 * ex.mean_bet_eur)}).${cb ? ` In crash, where one crash point settles every bet, the same bets need
      ${Object.values(cb).map((v) => `${eur(100 * v.bankroll, 0)} at ${v.players.toLocaleString("en-GB")}`).join(", ")} players a round.` : ""}</p>` : ""}
    ${lab ? `<h3>Lab <small>C++ simulator</small></h3>
      <p class="note">${lab.rounds.toLocaleString("en-GB")} rounds of the real pipeline against the exact law: ${lab.z_tests} z-tests,
      max |z| = ${lab.max_abs_z.toFixed(2)} (Bonferroni p = ${lab.p_max_z_bonferroni.toFixed(3)}); 24 χ² tests, p from
      ${Math.min(...lab.chi2_p).toFixed(3)} to ${Math.max(...lab.chi2_p).toFixed(3)}. <b>${lab.verdict}</b>.</p>` : ""}`;
}
