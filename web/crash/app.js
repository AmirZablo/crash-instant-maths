// Marathon Crash: the page. The worker is the server (Python engine, clock, secret crash point);
// this file draws the race, sends bets and cash-outs, and renders the statistics panel.
import { calibrator } from "../calibration.js?v=0.1.10";
import { RunnerScene, CourseBar, STAGE_STYLE, stageIndex } from "./scene.js";
import { sound } from "./sound.js";
import { renderYou, renderOperator, renderAudit, renderFair, renderLab, eur, dist, mult } from "./panel.js";
import { rulesHTML } from "./rules.js";

const $ = (id) => document.getElementById(id);
const VERSION = "0.1.10";                       // bump to refresh cached workers
const worker = new Worker("worker.js?v=" + VERSION);
let seq = 0;
const pending = new Map();
const rpc = (cmd, ...args) => new Promise((res, rej) => { const id = ++seq; pending.set(id, { res, rej }); worker.postMessage({ id, cmd, args }); });

const EDGES = [100, 101, 150, 200, 500, 1000, 10000];
const LABELS = ["bust (< 1.01 m)", "1.01–1.50 m", "1.50–2 m", "2–5 m", "5–10 m", "10–100 m", "100 m +"];
const NAMES = ["Ana", "Bo", "Caro", "Dev", "Eli", "Fede", "Gus", "Hana", "Ivo", "Jo", "Kai", "Lu", "Mara", "Nico", "Ola", "Pia", "Quin", "Rafa", "Sol", "Tomi", "Uma", "Vera", "Wim", "Xavi", "Yara", "Zoe"];

function loadEver() {                           // personal best and medals kept in this browser
  const e = JSON.parse(localStorage.getItem("mc-ever") || '{"pb":0,"medals":{}}');
  for (const k of Object.keys(e.medals)) if (!k.startsWith("past:")) delete e.medals[k];   // old "reached" medals
  return e;
}

const A = {                                      // everything the panel renders
  config: null, state: null, lab: [], audit: null, round: null, verified: null, lastWent: null,
  board: [], banked: 0, elapsed: 0, blockEvery: 0,
  ever: loadEver(),
  hist: { n: 0, bins: LABELS.map((label) => ({ label, obs: 0, p: 0 })) },
};
let tab = "you", betCents = 1000, autoOn = true, autoX = 2.0, skip = false;
let phase = "boot", game = 0, crowd = [], crowdIdx = 0, runT0 = 0, mR = null, bettingEnds = 0;
let lastStage = 0, lastKm = 0, me = null, startTime = Date.now(), nextReality = 30 * 60;
let outSeq = 0, playersDirty = true, playersAt = 0;

const scene = new RunnerScene($("scene"));
const bar = new CourseBar($("course"));

worker.onmessage = (e) => {
  const m = e.data;
  if (m.id) {
    const p = pending.get(m.id); pending.delete(m.id);
    m.ok ? p.res(m.data) : p.rej(new Error(m.error));
    return;
  }
  ({ betting: onBetting, run: onRun, cashed: onCashed, stop: onStop, crash: onCrash })[m.event]?.(m.data);
};

// ------------------------------------------------------------------ boot
(async function boot() {
  try {
    const out = await rpc("boot", 97);
    A.config = out.config; A.state = out.state; A.lab = out.lab;
    $("loading").hidden = true;
    buildControls();
    await refreshExact();
    renderPanel();
    if (A.ever.pb) bar.flag(A.ever.pb, "pb", "PB " + dist(A.ever.pb), true);
    requestAnimationFrame(loop);
  } catch (err) {
    $("loading-msg").textContent = "Could not start: " + err.message;
  }
})();

async function refreshExact() {
  const c = A.config;
  const ex = await rpc("exact", [...EDGES, c.streak.t0]);
  const t = ex.tail;
  A.hist.bins.forEach((b, i) => { b.p = t[EDGES[i]] - (i + 1 < EDGES.length ? t[EDGES[i + 1]] : 0); });
  const p = t[c.streak.t0], n = c.streak.n;
  A.blockEvery = (1 - p ** n) / ((1 - p) * p ** n);
}

// ------------------------------------------------------------------ round events
function onBetting(d) {
  phase = "betting"; game = d.game; A.state = d.state; me = null;
  crowd = d.crowd.map(([b, t], i) => ({ b: b * 100, t, out: null, seq: 0, name: NAMES[(game * 7 + i * 13) % NAMES.length] + ((i * 37 + game) % 90 + 10) }));
  playersDirty = true;
  crowdIdx = 0;
  bettingEnds = performance.now() + d.window_ms;
  A.round = { game, players: crowd.length, stake: crowd.reduce((s, c) => s + c.b, 0), paid: 0, potential: 0, m_R: null };
  scene.set("idle", 0); bar.reset(); setBig(100);
  lastStage = 0; lastKm = 0;
  $("crash-msg").hidden = true;
  updateButton(); renderPanel();
}

function onRun(d) {
  phase = "running"; runT0 = performance.now(); mR = d.m_R;
  A.round.players = d.players; A.round.stake = d.stake; A.round.m_R = d.m_R;
  if (mR) bar.flag(mR, "rlimit", "R " + dist(mR));
  scene.set("run", 0); sound.start();
  updateButton();
}

function onCashed(r) { myCashout(r); }

function onStop(d) {               // the crash point, sent before the round is settled
  phase = "stopping";
  setBig(d.M); bar.set(d.M);
  updateButton();
}

function onCrash(r) {
  phase = "crashed"; playersDirty = true;
  const M = r.M;
  A.state = r.state;
  setBig(M);
  bar.set(M);
  scene.set(M >= A.config.cap ? "finish" : "down", stageIndex(M, A.config.stages));
  flushCrowd(M, r.triggered);
  if (M >= A.config.cap) { sound.finish(); celebrate(3, "FINISH! The runner completed the marathon"); }
  else sound.crash();
  sound.crowd(0);
  const msg = $("crash-msg");
  msg.hidden = false;
  msg.textContent = M < A.config.min_target ? "Collapsed on the couch (instant bust)" : `Collapsed at ${dist(M)}`;
  A.round.paid = r.pay_crowd + (me?.pay || 0);
  // history strip, audit, lab
  addHistory(M, game);
  A.hist.n++;
  for (let i = EDGES.length - 1; i >= 0; i--) if (M >= EDGES[i]) { A.hist.bins[i].obs++; break; }
  if (r.bonus) toast(`Training block complete: bonus ${eur(r.bonus)}`, "gold");
  for (const key of r.medals) awardMedal(key);
  if (A.state.me.pb > A.ever.pb) { A.ever.pb = A.state.me.pb; bar.flag(A.ever.pb, "pb", "PB " + dist(A.ever.pb), true); }
  localStorage.setItem("mc-ever", JSON.stringify(A.ever));
  rpc("audit").then((a) => { A.audit = a; renderPanel(); });
  updateButton(); renderPanel();
}

function myCashout(r) {
  me = r; A.state = r.state; playersDirty = true;
  A.banked += r.out;
  A.round.paid += r.pay;
  const tier = r.out >= 10000 ? 3 : r.out >= 1000 ? 2 : r.out >= 200 ? 1 : 0;
  sound.cash(tier);
  celebrate(tier, `${r.forced === "R" ? "Round limit: cashed out" : r.forced === "W" ? "Max win: cashed out" : "Cashed out"} at ${dist(r.out)} · +${eur(r.pay)}`);
  bar.flag(r.out, "you", "you " + dist(r.out));
  rpc("went_on", r.out, 2).then((p) => { A.lastWent = { t: r.out, p }; renderPanel(); });
  updateButton(); renderPanel();
}

// ------------------------------------------------------------------ animation
let last = performance.now(), panelTick = 0;
function loop(now) {
  const dt = Math.min(0.1, (now - last) / 1000); last = now;
  A.elapsed = (Date.now() - startTime) / 1000;
  if (phase === "running") {
    const el = (now - runT0) / 1000;
    const m = Math.min(A.config.cap, Math.floor(100 * Math.exp(A.config.growth * el)));
    setBig(m); bar.set(m);
    const st = stageIndex(m, A.config.stages);
    if (st > lastStage) { lastStage = st; scene.set("run", st); sound.stage(); stageBanner(st); }
    const km = Math.floor(m / 100000);
    if (km > lastKm) { lastKm = km; sound.km(); }
    sound.crowd(0.012 * Math.log10(m / 100 + 1));
    advanceCrowd(m);
    updateButton(m);
    if ((panelTick += dt) > 0.25 && tab === "operator" && document.activeElement?.tagName !== "SELECT") { panelTick = 0; renderPanel(); }
  } else if (phase === "betting") {
    $("countdown").textContent = `Next run in ${Math.max(0, (bettingEnds - now) / 1000).toFixed(1)} s`;
  }
  $("countdown").hidden = phase !== "betting";
  if (playersDirty && now - playersAt > 120) { playersAt = now; playersDirty = false; renderPlayers(); }
  $("clock").textContent = `${Math.floor(A.elapsed / 60)}:${String(Math.floor(A.elapsed % 60)).padStart(2, "0")}`;
  if (A.elapsed > nextReality) { nextReality += 30 * 60; realityCheck(); }
  scene.frame(dt);
  requestAnimationFrame(loop);
}

function setBig(m) {
  $("big").textContent = dist(m);
  $("big-x").textContent = mult(m);
}

function advanceCrowd(m) {
  const r = A.round;
  while (crowdIdx < crowd.length && crowd[crowdIdx].t <= m && !(mR && crowd[crowdIdx].t >= mR)) {
    const c = crowd[crowdIdx++];
    crowdOut(c, c.t);
  }
  if (mR && m >= mR) while (crowdIdx < crowd.length) crowdOut(crowd[crowdIdx++], mR);
  // potential payout P(m): cashed bets at their target, the rest at m
  let paid = 0, running = 0;
  for (let i = 0; i < crowd.length; i++) i < crowdIdx ? (paid += crowd[i].paid) : (running += crowd[i].b);
  const mine = A.state.bet && !me ? A.state.bet.bet : 0;
  r.paid = paid + (me?.pay || 0);
  r.potential = paid + (me?.pay || 0) + ((running + mine) * m) / 100;
}

function crowdOut(c, at) {
  c.paid = (c.b * at) / 100;
  c.out = at; c.seq = ++outSeq; playersDirty = true;
  const big = at >= 1000 || c.paid >= 50000;
  bar.crowdOut(at, big);
  if (big) feed(`Big cash-out: ${c.name} at ${dist(at)} · ${eur(c.paid, 0)}`);
  if (at >= 1000) { A.board.push({ name: c.name, m: at, pay: c.paid }); A.board.sort((a, b) => b.m - a.m); A.board.length = Math.min(20, A.board.length); }
}

function flushCrowd(M, triggered) {
  if (triggered) while (crowdIdx < crowd.length) crowdOut(crowd[crowdIdx++], mR);
  else while (crowdIdx < crowd.length && crowd[crowdIdx].t <= M) crowdOut(crowd[crowdIdx], crowd[crowdIdx++].t);
}

// ------------------------------------------------------------------ controls
function buildControls() {
  const c = A.config;
  $("bets").innerHTML = c.bets.map((b) => `<button data-bet="${b}" class="${b === betCents ? "on" : ""}">€${b / 100}</button>`).join("");
  $("bets").onclick = (e) => {
    const b = +e.target.dataset.bet; if (!b) return;
    betCents = b;
    $("bets").querySelectorAll("button").forEach((x) => x.classList.toggle("on", +x.dataset.bet === b));
    updateLimit(); updateButton();
  };
  $("auto-on").checked = autoOn;
  $("auto-x").value = autoX.toFixed(2);
  $("auto-on").onchange = (e) => { autoOn = e.target.checked; updateButton(); };
  $("auto-x").onchange = (e) => {
    autoX = Math.max(1.01, Math.round(parseFloat(e.target.value || "2") * 100) / 100 || 2);
    e.target.value = autoX.toFixed(2); updateLimit(); updateButton();
  };
  $("skip").onchange = (e) => { skip = e.target.checked; rpc("set_skip", skip); };
  $("action").onclick = action;
  addEventListener("keydown", (e) => { if (e.code === "Space" && e.target.tagName !== "INPUT" && $("overlay").hidden) { e.preventDefault(); action(); } });
  $("mute").textContent = sound.muted ? "🔇" : "🔊";
  $("mute").onclick = () => { $("mute").textContent = sound.toggle() ? "🔇" : "🔊"; };
  $("reset").onclick = resetSession;
  $("topup").onclick = async () => { A.state = await rpc("topup"); renderPanel(); updateButton(); };
  $("tabs").onclick = (e) => { const t = e.target.closest("button")?.dataset.tab; if (t) { tab = t; renderPanel(); } };
  $("panel").addEventListener("click", async (e) => {
    const g = e.target.dataset.verify;
    if (g) { A.verified = await rpc("verify", +g); renderPanel(); }
  });
  $("panel").addEventListener("change", async (e) => {
    try {
      if (e.target.id === "op-rtp") { A.config = await rpc("set_rtp", +e.target.value); A.state = await rpc("state"); resetHist(); }
      if (e.target.id === "op-streak") { A.state = await rpc("set_streak", e.target.checked); A.config = await rpc("config"); resetHist(); }
      await refreshExact();
      $("legal-rtp").textContent = A.state.rtp + "%";
    } catch (err) { toast(err.message, "warn"); }
    renderPanel();
  });
  $("history").onclick = async (e) => {
    const g = e.target.dataset.game; if (!g) return;
    tab = "fair"; A.verified = await rpc("verify", +g); renderPanel();
  };
  updateLimit();
}

function resetHist() { A.hist.n = 0; A.hist.bins.forEach((b) => (b.obs = 0)); }

function updateLimit() {
  const lim = Math.min(A.config.cap, Math.floor((A.config.max_win * 100) / betCents));
  $("limit").textContent = `max ${dist(lim)} at €${betCents / 100} (max win ${eur(A.config.max_win, 0)})`;
}

async function action() {
  sound.unlock();
  const st = A.state;
  try {
    if (phase === "betting") {
      if (st.bet) A.state = await rpc("cancel_bet");
      else A.state = await rpc("place_bet", betCents, autoOn ? Math.round(autoX * 100) : null);
      playersDirty = true;
    } else if (phase === "running" && st.bet && !me) {
      const r = await rpc("cashout");
      if (r.ok) myCashout(r);
      else if (r.why !== "already cashed out") toast(r.why === "too late" ? "Too late: the runner had already collapsed" : r.why, "warn");
    }
  } catch (err) { toast(err.message, "warn"); }
  updateButton(); renderPanel();
}

function updateButton(m) {
  const b = $("action"), st = A.state;
  if (!st) return;
  b.className = "action";
  if (phase === "betting") {
    if (st.bet) { b.textContent = `Bet placed: €${st.bet.bet / 100}${st.bet.auto ? " · auto " + dist(st.bet.auto) : ""} (cancel)`; b.classList.add("placed"); }
    else b.textContent = `BET €${betCents / 100}${autoOn ? " · auto " + autoX.toFixed(2) + " m" : ""}`;
    b.disabled = false;
  } else if (phase === "running" && st.bet && !me) {
    const mm = m || 100;
    b.textContent = `CASH OUT ${eur((st.bet.bet * mm) / 100)}`;
    b.classList.add("cash");
    b.disabled = mm < A.config.min_target;
  } else {
    b.textContent = me ? `Cashed out at ${dist(me.out)} · +${eur(me.pay)}` : phase === "running" ? "Watching this run…" : "Next round soon…";
    b.disabled = true;
  }
  $("balance").textContent = eur(st.balance);
  const net = st.balance - st.deposits;
  $("net").textContent = eur(net);
  $("net").className = net >= 0 ? "pos" : "neg";
}

// ------------------------------------------------------------------ feedback
function addHistory(M, g) {
  const el = document.createElement("button");
  el.className = "chip " + (M < 101 ? "bust" : M >= 1000 ? "hi" : M >= 200 ? "mid" : "lo");
  el.dataset.game = g; el.title = `Game #${g}: verify`;
  el.textContent = M < 101 ? "bust" : dist(M).replace(" m", "m");
  const h = $("history");
  h.prepend(el);
  while (h.children.length > 18) h.lastChild.remove();
}

function stageBanner(st) {
  const s = A.config.stages[st];
  const el = $("stage-banner");
  el.innerHTML = `<b>${s.name.toUpperCase()}</b><span>${dist(s.c)} · the runner gets here ${s.odds >= 1 ? "every round" : "1 round in " + Math.round(1 / s.odds).toLocaleString("en-GB")}</span>`;
  el.style.setProperty("--c", STAGE_STYLE[st].shirt);
  el.classList.remove("show"); void el.offsetWidth; el.classList.add("show");
}

function awardMedal(key) {
  if (A.ever.medals[key]) return;
  A.ever.medals[key] = Date.now();
  const c = +key.split(":")[1];
  const s = A.config.stages.find((x) => x.c === c);
  toast(`🥇 Medal: you cashed out past ${s.name} (${dist(s.c)}) · odds 1 in ${Math.round(1 / s.odds).toLocaleString("en-GB")}`, "gold");
}

function celebrate(tier, text) {
  const el = $("celebrate");
  el.className = "celebrate t" + tier;
  el.textContent = text;
  void el.offsetWidth; el.classList.add("show");
  if (tier >= 2) confetti(tier === 3 ? 160 : 60);
}

function confetti(n) {
  const box = $("confetti");
  for (let i = 0; i < n; i++) {
    const p = document.createElement("i");
    p.style.left = Math.random() * 100 + "%";
    p.style.background = ["#ffd34d", "#e8743b", "#3d7fd9", "#f7f2e6"][i % 4];
    p.style.animationDelay = Math.random() * 0.4 + "s";
    p.style.animationDuration = 1.2 + Math.random() * 1.2 + "s";
    box.appendChild(p);
    setTimeout(() => p.remove(), 3000);
  }
}

function feed(text) {
  const f = $("feed"), li = document.createElement("li");
  li.textContent = text;
  f.prepend(li);
  while (f.children.length > 6) f.lastChild.remove();
}

function toast(text, kind = "") {
  const t = document.createElement("div");
  t.className = "toast " + kind; t.textContent = text;
  $("toasts").appendChild(t);
  setTimeout(() => t.remove(), 5000);
}

function resetSession() {
  $("modal").innerHTML = `<h2>Reset session?</h2><p>This forgets your balance, medals, personal best and history
    in this browser and starts again with €1,000.</p>
    <button id="modal-no" class="action">Cancel</button> <button id="modal-yes" class="action">Reset</button>`;
  $("overlay").hidden = false;
  $("modal-no").onclick = () => { $("overlay").hidden = true; };
  $("modal-yes").onclick = () => { localStorage.removeItem("mc-ever"); location.reload(); };
}

function realityCheck() {
  const st = A.state, net = st.balance - st.deposits;
  $("modal").innerHTML = `<h2>Reality check</h2><p>You have been playing for <b>${Math.round(A.elapsed / 60)} minutes</b>.
    Rounds with a bet: <b>${st.me.rounds}</b>. Net result: <b class="${net >= 0 ? "pos" : "neg"}">${eur(net)}</b> (play money).</p>
    <button id="modal-ok" class="action">Continue</button>`;
  $("overlay").hidden = false;
  $("modal-ok").onclick = () => { $("overlay").hidden = true; };
}

function renderPanel() {
  if (!A.state) return;
  $("tabs").querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === tab));
  const R = { you: renderYou, operator: renderOperator, audit: renderAudit, fair: renderFair, lab: renderLab }[tab];
  $("panel").innerHTML = R(A);
}

// ------------------------------------------------------------------ live player list
// Every player in the round: you first, then the latest cash-outs, then those still running
// (largest bets first); after the crash the ones still running are shown as lost.
function renderPlayers() {
  const rows = [], over = phase === "crashed";
  const bet = A.state?.bet;
  const status = (out, pay) => out ? `<td class="pos">${mult(out)}</td><td class="pos">+${eur(pay, 2)}</td>`
    : over ? `<td class="neg">lost</td><td></td>` : `<td class="run">running</td><td></td>`;
  if (bet) rows.push(`<tr class="me"><td>You</td><td>${eur(bet.bet, 0)}</td>${status(me?.out, me?.pay)}</tr>`);
  const cashed = crowd.filter((c) => c.out).sort((a, b) => b.seq - a.seq);
  const running = crowd.filter((c) => !c.out).sort((a, b) => b.b - a.b);
  for (const c of [...cashed, ...running].slice(0, 80))
    rows.push(`<tr><td>${c.name}</td><td>${eur(c.b, 0)}</td>${status(c.out, c.paid)}</tr>`);
  const n = crowd.length + (bet ? 1 : 0), nc = cashed.length + (me ? 1 : 0);
  $("players-head").innerHTML = `<b>${n} players</b> <span>${eur(crowd.reduce((s, c) => s + c.b, 0) + (bet?.bet || 0), 0)} staked</span>
    <span class="pos">${nc} cashed out</span><span class="${over ? "neg" : "run"}">${n - nc} ${over ? "lost" : "running"}</span>
    <small>simulated crowd</small>`;
  $("players").innerHTML = `<tr><th>Player</th><th>Bet</th><th>Cash-out</th><th>Profit</th></tr>` + rows.join("");
}

// ---------------------------------------------------------------- rules (the "?" button, as in the slot)
function showRules() {
  if (!A.config || !A.state) return;
  const m = document.getElementById("modal"), o = document.getElementById("overlay");
  m.className = "modal rules";
  m.innerHTML = rulesHTML(A) + `<div class="row"><button id="rules-ok" class="action">Back to the game</button></div>`;
  o.hidden = false;
  const close = () => { o.hidden = true; m.className = "modal"; document.removeEventListener("keydown", esc); };
  const esc = (e) => { if (e.key === "Escape") close(); };
  document.getElementById("rules-ok").onclick = close;
  o.onclick = (e) => { if (e.target === o) close(); };
  document.addEventListener("keydown", esc);
}
document.getElementById("rules").onclick = showRules;

// ---------------------------------------------------------------- calibration badge
const big = (n) => (n === 1e9 ? "10⁹" : n.toLocaleString("en-GB"));
const updateCalib = calibrator($("calib"), () => rpc("calibration"), (cal) => {
  const runs = A.lab || [], r = runs.find((x) => x.source === "chain" && x.rtp === cal.paytable);
  if (!r) return { name: "C++ simulation", status: "wait", text: "The simulation report is not bundled." };
  const pass = runs.filter((x) => x.verdict === "PASS").length;
  return { name: `${big(r.rounds)} rounds at ${r.rtp}%`, status: pass === runs.length ? "ok" : "fail",
    text: `The real pipeline (SHA-256 hash chain, HMAC, the crash-point formula) against the exact law: max |z| = ` +
      `${r.max_abs_z.toFixed(2)}, chi-square p = ${r.chi2_p.toFixed(3)}, ${r.verdict}. ${pass} of ${runs.length} runs pass ` +
      `(every RTP version and a PCG64 control).` };
});
setInterval(() => { if (A.config && $("overlay").hidden) updateCalib().catch(() => {}); }, 3000);
