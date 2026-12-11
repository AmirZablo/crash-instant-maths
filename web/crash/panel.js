// The statistics panel: You / Operator / Audit / Fair / Lab. Pure rendering from the app state.
export const eur = (c, d = 2) => (c < 0 ? "−€" : "€") + (Math.abs(c) / 100).toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
export const dist = (m) => m >= 100000 ? (m / 100000).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 3 }) + " km"
  : (m / 100).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " m";
export const mult = (m) => (m / 100).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + "×";
const pct = (x, d = 2) => (100 * x).toFixed(d) + "%";
const oneIn = (p) => p > 0 ? "1 in " + Math.round(1 / p).toLocaleString("en-GB") : "never";
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function renderYou(A) {
  const s = A.state, me = s.me, c = A.config;
  const net = s.balance - s.deposits;
  const rtp = me.staked ? me.paid / me.staked : null;
  const medals = c.stages.slice(1).map((st) => {
    const p = A.ever.medals["past:" + st.c];
    return `<tr><td>${st.name}</td><td>${dist(st.c)}</td>
      <td class="medal ${p ? "won" : ""}" title="You cash out at ${dist(st.c)} or more">${p ? "🥇" : "○"} cashed past</td>
      <td class="odds">${oneIn(st.odds)}</td></tr>`;
  }).join("");
  const streak = s.streak_on ? `
    <h3>Training block</h3>
    <div class="block-meter">${Array.from({ length: c.streak.n }, (_, i) => `<i class="${i < me.streak ? "on" : ""}"></i>`).join("")}</div>
    <p class="note">${me.streak}/${c.streak.n} cash-outs in a row at ${mult(c.streak.t0)} or more, counting only the
      rounds you bet on: <b>sitting a round out never breaks your block</b>, so play at your own pace. A full block pays
      <b>${c.streak.B.toFixed(2)}×</b> your smallest bet of the run. At best play (always ${mult(c.streak.t0)}, constant bet)
      that is one block every ${Math.round(A.blockEvery).toLocaleString("en-GB")} bets; the base game runs at ${s.p_game}% to fund it.
      Blocks completed: ${me.blocks} (${eur(me.bonus_paid)}).</p>` : "";
  const went = A.lastWent ? `<div class="callout">You left at <b>${dist(A.lastWent.t)}</b>. The chance the runner gets to
      ${dist(2 * A.lastWent.t)} was <b>${pct(A.lastWent.p, 1)}</b>: wherever you leave, going twice as far is always 50%.
      Nothing before your cash-out tells you what comes after it.</div>` : "";
  return `
    <div class="kpis">
      <div><label>Balance</label><b>${eur(s.balance)}</b></div>
      <div><label>Net</label><b class="${net >= 0 ? "pos" : "neg"}">${eur(net)}</b></div>
      <div><label>Rounds</label><b>${me.rounds}</b></div>
      <div><label>Your return</label><b>${rtp === null ? "—" : pct(rtp, 1)}</b></div>
    </div>
    ${went}
    <p class="note">Every way of playing (any target, any timing, manual or automatic) returns exactly
      <b>${s.p_game}%</b> on average: the prize you could collect is a martingale. Strategies change the spread, never the average.</p>
    ${streak}
    <h3>Personal best</h3>
    <p>This session <b>${me.pb ? dist(me.pb) : "—"}</b> · all time <b>${A.ever.pb ? dist(A.ever.pb) : "—"}</b></p>
    <h3>Medals <small>cash out at the distance or beyond; pay nothing; odds per bet aimed there</small></h3>
    <table class="medals">${medals}</table>
    <h3>Training log</h3>
    <table class="kv">
      <tr><td>Time played</td><td>${clock(A.elapsed)}</td></tr>
      <tr><td>Rounds with a bet</td><td>${me.rounds} (${me.wins} cashed out)</td></tr>
      <tr><td>Distance banked</td><td>${dist(A.banked)}</td></tr>
      <tr><td>Staked / returned</td><td>${eur(me.staked)} / ${eur(me.paid)}</td></tr>
      <tr><td>Net result</td><td class="${net >= 0 ? "pos" : "neg"}">${eur(net)}</td></tr>
    </table>`;
}

export function renderOperator(A) {
  const s = A.state, c = A.config, op = s.op, r = A.round;
  const opts = c.versions.map((v) => `<option value="${v}" ${v === s.rtp ? "selected" : ""}>${v}%</option>`).join("");
  const exp = op.stake_by_rho / 100;
  const prof = op.stake - op.payout, expProf = op.stake - exp;
  let live = "";
  if (r) {
    const gauge = Math.min(1, r.potential / c.R);
    live = `
      <h3>This round <small>game #${r.game}</small></h3>
      <table class="kv">
        <tr><td>Players</td><td>${r.players} (simulated crowd + you)</td></tr>
        <tr><td>Stake</td><td>${eur(r.stake, 0)}</td></tr>
        <tr><td>Paid so far</td><td>${eur(r.paid, 0)}</td></tr>
        <tr><td>Round result</td><td class="${r.stake - r.paid >= 0 ? "pos" : "neg"}">${eur(r.stake - r.paid, 0)}</td></tr>
      </table>
      <div class="gauge"><div style="width:${100 * gauge}%" class="${gauge > 0.8 ? "hot" : ""}"></div>
        <span>potential payout ${eur(r.potential, 0)} of R = ${eur(c.R, 0)}</span></div>
      <p class="note">${r.m_R ? `If the runner reaches <b>${dist(r.m_R)}</b>, everyone still running is cashed out there (round limit R).`
        : "R cannot trigger this round: every target together pays less than R."}</p>`;
  }
  const board = A.board.slice(0, 6).map((b, i) => `<tr><td>${i + 1}</td><td>${b.name}</td><td>${dist(b.m)}</td><td>${eur(b.pay, 0)}</td></tr>`).join("");
  return `
    <h3>Settings <small>from the next round</small></h3>
    <div class="settings">
      <label>RTP <select id="op-rtp">${opts}</select></label>
      <label><input type="checkbox" id="op-streak" ${s.streak_on ? "checked" : ""}> Training-block bonus (base game at RTP − ${c.streak.budget}%)</label>
    </div>
    ${live}
    <h3>Session <small>${op.rounds} rounds</small></h3>
    <table class="kv">
      <tr><td>Stake</td><td>${eur(op.stake, 0)}</td></tr>
      <tr><td>Profit</td><td class="${prof >= 0 ? "pos" : "neg"}">${eur(prof, 0)} <small>(expected ${eur(expProf, 0)})</small></td></tr>
      <tr><td>Hold</td><td>${op.stake ? pct(prof / op.stake) : "—"} <small>(expected ${op.stake ? pct(expProf / op.stake) : "—"})</small></td></tr>
      <tr><td>R triggered</td><td>${op.triggers} times</td></tr>
    </table>
    <p class="note">Every bet in a round is settled by the same crash point, so the operator's risk does not
      diversify with traffic: with ${c.crowd_mean} players a round, the spread of the round result is about 4× what a
      slot-style model predicts, and the bankroll grows in proportion to the players.</p>
    <h3>Longest runs today <small>simulated crowd</small></h3>
    <table class="board">${board || "<tr><td>—</td></tr>"}</table>`;
}

export function renderAudit(A) {
  const a = A.audit;
  if (!a) return "<p>…</p>";
  const best = a.posterior.indexOf(Math.max(...a.posterior));
  const bars = a.versions.map((v, i) => `
    <div class="pbar ${i === best ? "best" : ""}"><span>${v}%</span><div><i style="width:${100 * a.posterior[i]}%"></i></div>
    <b>${pct(a.posterior[i], 1)}</b><small>bust ${pct(a.q[i], 2)}</small></div>`).join("");
  return `
    <p>Which RTP is this game set to? You can tell from the public crash history alone, by counting
      instant busts (the runner collapses before 1.01 m).</p>
    <div class="kpis"><div><label>Rounds seen</label><b>${a.n}</b></div><div><label>Instant busts</label><b>${a.busts}</b></div>
      <div><label>Bust rate</label><b>${a.n ? pct(a.busts / a.n) : "—"}</b></div></div>
    <h3>What the busts say <small>(posterior, equal prior)</small></h3>
    ${bars}
    <p class="note">A round busts with probability 1 − ρ/1.01, and given that it did not, the crash point's law does not
      depend on ρ, so the bust count holds all the information. About 7,400 rounds (2.3 days) name the setting with 95%
      certainty. Rounds are independent: the history says nothing about the next crash, only about the setting.</p>`;
}

export function renderFair(A) {
  const c = A.config, h = A.state.history.slice(-12).reverse();
  const v = A.verified;
  const rows = h.map((g) => `<tr><td>#${g.game}</td><td>${dist(g.M)}</td><td><button class="link" data-verify="${g.game}">verify</button></td></tr>`).join("");
  const res = v ? `
    <div class="verify">
      <div><label>Game</label><code>#${v.game}</code></div>
      <div><label>Game hash</label><code>${v.hash}</code></div>
      <div><label>HMAC-SHA256(salt, hash), first 13 hex</label><code>${v.hmac13}</code> → k = ${v.k.toLocaleString("en-GB")}</div>
      <div><label>Crash point</label><code>floor(${v.p} / (1 − k/2⁵²)) = ${(v.M / 100).toFixed(2)}</code> → ${dist(v.M)}</div>
      <div><label>SHA-256 applied ${v.steps_to_terminal} time${v.steps_to_terminal === 1 ? "" : "s"} gives the terminating hash</label><code>${v.steps_to_terminal === v.game ? "✔ matches" : "✘ does not match"}</code></div>
      <div><label>Check it yourself</label><code>python -m crash.fair verify ${v.hash} --rtp ${v.p} --terminal ${v.terminal}</code></div>
    </div>` : "";
  return `
    <p>Every crash point was fixed before the session began. The server built a chain of ${c.chain_length.toLocaleString("en-GB")}
      SHA-256 hashes and published its end, the <b>terminating hash</b>; game <i>i</i> uses the <i>i</i>-th hash from that end,
      mixed with a public salt by HMAC. Hashing a game's hash <i>i</i> times must give the terminating hash, so the
      server cannot change a game after seeing the bets.</p>
    <table class="kv"><tr><td>Terminating hash</td><td><code>${c.terminal}</code></td></tr>
      <tr><td>Salt <small>(demo: Bitcoin genesis block)</small></td><td><code>${c.salt}</code></td></tr></table>
    <h3>Recent games</h3>
    <table class="board">${rows || "<tr><td>no finished games yet</td></tr>"}</table>
    ${res}`;
}

export function renderLab(A) {
  const lab = A.lab.map((r) => `<tr><td>${r.source === "chain" ? "hash chain" + (r.sha_ni ? " (SHA-NI)" : "") : "PCG64"}</td>
    <td>${r.rtp}%</td><td>${(r.rounds / 1e9).toFixed(0)}×10⁹</td><td>${r.max_abs_z.toFixed(2)}</td><td>${r.chi2_p.toFixed(3)}</td>
    <td class="${r.verdict === "PASS" ? "pos" : "neg"}">${r.verdict}</td></tr>`).join("");
  const H = A.hist, n = H.n;
  const rows = H.bins.map((b) => {
    const e = n * b.p, z = e > 0 ? (b.obs - e) / Math.sqrt(e * (1 - b.p)) : 0;
    return `<tr><td>${b.label}</td><td>${b.obs}</td><td>${e.toFixed(1)}</td><td class="${Math.abs(z) > 3 ? "neg" : ""}">${n ? z.toFixed(2) : "—"}</td></tr>`;
  }).join("");
  return `
    <p>The C++ simulator runs the real pipeline (SHA-256 chain, HMAC, the double-precision formula) for 10⁹ rounds per
      setting and compares every count with the exact distribution.</p>
    <table class="board"><tr><th>Source</th><th>RTP</th><th>Rounds</th><th>max |z|</th><th>χ² p</th><th></th></tr>${lab}</table>
    <h3>This session's crash points <small>${n} rounds at ${A.state.p_game}%</small></h3>
    <table class="board"><tr><th>Crash point</th><th>seen</th><th>expected</th><th>z</th></tr>${rows}</table>
    <p class="note">Expected counts are exact: P(M ≥ c) = ⌊p·2⁵²/c⌋/2⁵² on the hash grid.</p>`;
}
