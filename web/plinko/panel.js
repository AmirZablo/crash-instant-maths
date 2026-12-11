// The statistics panel: Play, Jars, Fair, Operator. Every figure comes from the engine.
import { label } from "./scene.js?v=0.1.4";

export const eur = (c, d = 2) => (c < 0 ? "−€" : "€") + (Math.abs(c) / 100).toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
export const mult = (m) => label(m) + "×";
export const pct = (x, d = 2) => (100 * x).toFixed(d) + "%";
export const odds = (q) => q < 0.01 ? `1 in ${Math.round(1 / q).toLocaleString("en-GB")}` : pct(q, q < 0.1 ? 2 : 1);
export const JAR = { royal: { name: "Royal jelly", c: "#b98cff" }, gold: { name: "Gold", c: "#f5b82e" },
                     wildflower: { name: "Wildflower", c: "#e0904a" } };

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

const kv = (rows) => `<table class="kv">${rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("")}</table>`;

// ---------------------------------------------------------------- Play
export function renderPlay(A) {
  const s = A.state, me = s.me, t = A.table, n = A.rows, P = A.config.prob[n];
  const net = s.balance - s.deposits;
  const rtp = me.staked ? (me.paid + me.honey_paid) / me.staked : null;
  const z = me.var > 0 ? (me.paid - me.expected) / Math.sqrt(me.var) : null;
  const H = A.config.honey, rates = H.rates[n], jars = H.jar[n];
  const rows = t.m.map((m, k) => `<tr><td><span class="dot" style="background:${JAR[jars[k]].c}"></span>${k}</td>
      <td>${mult(m)}</td><td>${odds(P[k])}</td><td>${s.honey_on ? (rates[k] < 0.1 ? rates[k].toFixed(3) : rates[k].toFixed(2)) : "—"}</td></tr>`).join("");
  return `<h3>Your session</h3>
  <div class="kpis">
    <div><label>Balls</label><b>${me.balls.toLocaleString("en-GB")}</b></div>
    <div><label>Net</label><b class="${net >= 0 ? "pos" : "neg"}">${eur(net)}</b></div>
    <div><label>Your RTP</label><b>${rtp === null ? "—" : pct(rtp, 1)}</b></div>
    <div><label>Best</label><b>${me.best ? mult(me.best) : "—"}</b></div>
  </div>
  <p class="note">Your RTP counts honey when a jar pays. Luck so far: ${z === null ? "—" : `z = ${z.toFixed(2)}`} (paytable
  payouts against their exact expectation; |z| below 2 is ordinary luck).</p>
  <h3>This table <small>${n} rows · ${A.risk} risk</small></h3>
  ${kv([["Paytable RTP", `${s.p_game}% exactly`], ["Honey", s.honey_on ? `${A.config.honey.budget}% exactly` : "off"],
        ["Top", `${mult(Math.max(...t.m))} · ${odds(P[0])} (each edge)`], ["Pays more than the bet", pct(t.hit, 1)],
        ["Volatility (sd of one ball)", `${t.sd.toFixed(2)} bets`], ["Max bet (max win)", eur(t.max_bet, 0)]])}
  <table class="buck" style="margin-top:10px"><tr><th>Bucket</th><th>Pays</th><th>Odds</th><th>Honey (bets)</th></tr>${rows}</table>
  <p class="note">Bucket k is k rights out of ${n} rows: odds C(${n}, k) / 2^${n}. There is no decision during a ball, so
  every way of playing returns the same RTP.</p>`;
}

// ---------------------------------------------------------------- Jars
const fmtH = (h) => h < 0.1 ? h.toFixed(3) : h.toFixed(2);
function honeyRange(hs) {                   // rarer buckets add more honey
  const lo = Math.min(...hs), hi = Math.max(...hs);
  return lo === hi ? fmtH(hi) : `${fmtH(lo)} (centre side) to ${fmtH(hi)} (outermost)`;
}
export function renderJars(A) {
  const s = A.state, H = A.config.honey, n = A.rows, jars = H.jar[n], rates = H.rates[n], P = A.config.prob[n];
  if (!s.honey_on) return `<h3>Honey jars</h3><p class="note">The operator has turned the jars off: every table returns the
    full ${s.rtp}%.</p>`;
  const cards = Object.entries(JAR).map(([j, v]) => {
    const jar = s.jars[j], ks = jars.map((x, k) => x === j ? k : null).filter((k) => k !== null);
    return `<div style="margin-bottom:12px"><b style="color:${v.c}">${v.name}</b> · ${eur(Math.floor(jar.honey))} of honey ·
      ${s.me.fills[j]} fill${s.me.fills[j] === 1 ? "" : "s"}
      <div class="bar"><div style="width:${Math.min(100, 100 * jar.units / H.fill)}%;background:${v.c}"></div></div>
      <span class="note">${jar.units.toFixed(2)} / ${H.fill} bets · at ${n} rows: buckets ${ks.join(", ")}
      (${pct(ks.reduce((a, k) => a + P[k], 0), 2)} of balls), ${honeyRange(ks.map((k) => rates[k]))} bets of honey per ball</span></div>`;
  }).join("");
  return `<h3>Your jars</h3>${cards}
  <div class="callout">Honey paid so far: <b>${eur(s.me.honey_paid)}</b>. Jars are kept between visits.</div>
  <h3>How the honey is priced</h3>
  <p class="note">Every ball adds bet × h_k of honey to its bucket's jar. Each jar gets a third of the ${H.budget}-point
  budget, shared by its buckets: h_k = (${H.budget}% / 3) / (buckets in the jar × P(k)), so rarer buckets add more. The
  expected honey per ball is exactly ${H.budget}% of the bet at every row count. A full jar
  (${H.fill} bets' worth) pays all its honey, so the jars only delay payouts: no choice of rows, risk or bet changes
  what the honey returns. To fund it, the paytables return ${s.p_game}% (setting ${s.rtp}%).</p>
  <p class="note">Jars: Royal jelly holds the buckets that land less than ${pct(H.royal_below, 0)} of the time, Gold less than
  ${pct(H.gold_below, 0)}, Wildflower the rest. Each jar fills about every ${Math.round(3 * H.fill / (H.budget / 100)).toLocaleString("en-GB")}
  balls on average.</p>`;
}

// ---------------------------------------------------------------- Fair
export function renderFair(A) {
  const s = A.state;
  const hist = s.history.slice().reverse().slice(0, 15).map((h) => {
    const i = s.history.indexOf(h);
    return `<tr><td>#${h.nonce}</td><td>${h.rows} · ${h.risk}</td><td class="pathbits">${h.path.map((b) => b ? "R" : "L").join("")}</td>
      <td>${h.bucket} · ${mult(h.x)}</td><td><button class="link" data-verify="${i}">verify</button><span id="v-${h.nonce}"></span></td></tr>`;
  }).join("");
  return `<h3>Next ball</h3>
  ${kv([["Server seed hash", `<code>${s.commitment}</code>`], ["Client seed", `<input type="text" id="client-seed" value="${s.client_seed}" maxlength="32"> <button class="link" id="set-seed">set</button>`],
        ["Nonce", s.nonce]])}
  <p class="note">Before each ball the server commits to a secret seed by showing its SHA-256 hash. The path is the first n bits
  of HMAC-SHA256(server seed, "client:nonce:0"), most significant bit first: 0 = left, 1 = right. Every bit is exactly ½, so
  bucket k has odds C(n, k) / 2^n. The animation follows these bits. After the ball the seed is revealed.</p>
  <h3>Recent balls <small>verify recomputes the path from the revealed seed</small></h3>
  <table><tr><th>Ball</th><th>Board</th><th>Path</th><th>Bucket</th><th></th></tr>${hist || `<tr><td colspan="5" class="note">No balls yet.</td></tr>`}</table>`;
}

// ---------------------------------------------------------------- Operator
export function renderOperator(A) {
  const s = A.state, op = s.op, c = A.config;
  const rtp = op.stake ? op.payout / op.stake : null;
  const n = A.rows, counts = s.buckets[n], tot = counts.reduce((a, b) => a + b, 0), P = c.prob[n];
  let chi = null;
  if (tot >= 5 * (n + 1)) {                 // merge the rare edge buckets until each expects at least 5
    const o = [], e = []; let oo = 0, ee = 0;
    counts.forEach((x, k) => { oo += x; ee += tot * P[k]; if (ee >= 5) { o.push(oo); e.push(ee); oo = ee = 0; } });
    if (ee > 0) { o[o.length - 1] += oo; e[e.length - 1] += ee; }
    const stat = o.reduce((a, x, i) => a + (x - e[i]) ** 2 / e[i], 0);
    chi = { stat, dof: o.length - 1, p: chi2Sf(stat, o.length - 1) };
  }
  const lab = A.lab, ex = A.exposure;
  const caps = Object.entries(c.tables).filter(([, t]) => t.max_bet < c.bets[c.bets.length - 1])
    .map(([k, t]) => `${k.replace("/", " rows, ")}: ${eur(t.max_bet, 0)}`).join(" · ");
  return `<h3>Settings</h3>
  <div class="settings">
    <label>RTP setting <select id="rtp">${c.versions.map((v) => `<option ${v === s.rtp ? "selected" : ""}>${v}</option>`).join("")}</select> %</label>
    <label><input type="checkbox" id="jars-on" ${s.honey_on ? "checked" : ""}> Honey jars (paytables at ρ − ${c.honey.budget} point; turning them off pays out their honey)</label>
  </div>
  <p class="note">Every one of the 27 tables returns its RTP exactly: Σ C(n, k)·m_k = p·2^n with multipliers in cents. They come
  from one published rule (see the Math Specification), not hand-tuning.</p>
  <h3>This session</h3>
  ${kv([["Balls", op.balls.toLocaleString("en-GB")], ["Stake", eur(op.stake)], ["Paid (with honey)", eur(op.payout)],
        ["Observed RTP", rtp === null ? "—" : pct(rtp, 2)], ["Expected payout", eur(op.expected)]])}
  <h3>Is the path fair? <small>${n} rows</small></h3>
  <p class="note">${chi ? `χ² over the buckets = ${chi.stat.toFixed(1)} on ${chi.dof} d.f., p = ${chi.p.toFixed(3)} (${tot} balls; a p below 0.01 would be suspicious).`
    : `Drop at least ${5 * (n + 1)} balls at ${n} rows for a χ² test of the buckets.`}</p>
  <h3>Max win</h3>
  <p class="note">W = ${eur(c.max_win, 0)} per ball. Payouts are never cut: each table only allows bets whose top payout fits under W.
  ${caps ? "Capped tables: " + caps + "." : ""}</p>
  <h3>Bankroll</h3>
  <p class="note">${ex ? `Each ball is its own draw, so balls are independent and the bankroll for 1% ruin does not depend on traffic:
  <b>${eur(100 * ex.bankroll_ruin_1pct_eur, 0)}</b> for the assumed population (mean bet ${eur(100 * ex.mean_bet_eur)}, RTP
  ${pct(ex.population_rtp, 4)} with honey). The normal approximation gives ${eur(100 * ex.diffusion_bankroll_eur, 0)} and
  underestimates it: payouts are heavy-tailed. Several balls in the air change nothing.` : "Exposure report not bundled."}</p>
  <h3>Lab: the real pipeline at scale</h3>
  <p class="note">${lab ? `${lab.balls.toLocaleString("en-GB")} balls through the C++ simulator (the same HMAC path): ${lab.z_tests} z-tests
  (every bucket's odds, the RTP of all 27 tables, the honey), max |z| = ${lab.max_abs_z.toFixed(2)}; bucket χ² p from
  ${Math.min(...lab.bucket_p).toFixed(3)} to ${Math.max(...lab.bucket_p).toFixed(3)}; all 65,536 paths at 16 rows, p =
  ${lab.paths_p.toFixed(3)}. <b>${lab.verdict}</b>.` : "Simulation report not bundled."}</p>`;
}
