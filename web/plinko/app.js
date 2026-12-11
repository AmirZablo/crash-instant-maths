// Hive Plinko: the page. The game runs in the worker (Python engine); this file draws and asks.
//
// Every ball is settled by the engine the moment it is dropped (its path is fixed by the seeds);
// the page shows the balance and the jars as they were after the last ball that has LANDED, so
// several balls can be in the air at once without spoiling their outcome.
import { calibrator } from "../calibration.js?v=0.1.4";
import { Scene } from "./scene.js?v=0.1.4";
import { sound } from "./sound.js?v=0.1.4";
import { eur, mult, pct, odds, JAR, renderPlay, renderJars, renderFair, renderOperator } from "./panel.js?v=0.1.4";
import { rulesHTML } from "./rules.js?v=0.1.4";

const VERSION = "0.1.4";                       // bump to refresh cached workers
const SAVE = "hp-save", PREFS = "hp-prefs";
const worker = new Worker("worker.js?v=" + VERSION);
const $ = (id) => document.getElementById(id);

const A = { config: null, state: null, view: null, tab: "play", bet: 100, rows: 12, risk: "medium",
            airStakes: 0, lab: null, exposure: null, get table() { return this.config.tables[`${this.rows}/${this.risk}`]; } };
const startTime = Date.now();

// ---------------------------------------------------------------- worker calls
let seq = 0;
const pending = new Map();
worker.onmessage = (e) => {
  const { id, ok, data, error } = e.data;
  const p = pending.get(id); pending.delete(id);
  if (p) ok ? p.resolve(data) : p.reject(new Error(error));
};
function rpc(cmd, ...args) {
  return new Promise((resolve, reject) => { const id = ++seq; pending.set(id, { resolve, reject }); worker.postMessage({ id, cmd, args }); });
}

// ---------------------------------------------------------------- boot
const scene = new Scene($("scene"));

async function boot() {
  let save = null;
  try { save = JSON.parse(localStorage.getItem(SAVE) || "null"); } catch { save = null; }
  try {
    const p = JSON.parse(localStorage.getItem(PREFS) || "{}");
    if (p.rows >= 8 && p.rows <= 16) A.rows = p.rows;
    if (["low", "medium", "high"].includes(p.risk)) A.risk = p.risk;
    if (p.bet) A.bet = p.bet;
  } catch { /* defaults */ }
  try {
    const out = await rpc("boot", save);
    A.config = out.config; A.state = out.state; A.view = snapshot(out.state);
    A.lab = out.lab; A.exposure = out.exposure;
    if (out.save_error) toast("Your saved session could not be loaded; starting fresh.", "warn");
  } catch (e) {
    $("loading-msg").textContent = "Could not start the game engine: " + e.message;
    return;
  }
  if (!A.config.bets.includes(A.bet)) A.bet = A.config.bets[0];
  buildControls();
  setBoard();
  $("loading").hidden = true;
  wire();
  render();
}

const snapshot = (s) => JSON.parse(JSON.stringify(s));      // the state after a ball, shown when it lands

// What the page shows: the last landed ball's state, less the stakes of balls still falling, with the
// commitment of the next ball. Nothing about a falling ball is shown before it lands.
function shownState() {
  const v = A.view, s = A.state;
  return { ...v, balance: v.balance - A.airStakes, commitment: s.commitment, nonce: s.nonce, client_seed: s.client_seed,
           rtp: s.rtp, p_game: s.p_game, honey_on: s.honey_on };
}

// ---------------------------------------------------------------- controls
function buildControls() {
  $("bets").innerHTML = A.config.bets.map((b) => `<button data-bet="${b}">${eur(b, 0)}</button>`).join("");
  $("bets").onclick = (e) => {
    const b = e.target.closest("button");
    if (!b || b.disabled) return;
    A.bet = +b.dataset.bet; prefs(); render();
  };
  const [lo, hi] = A.config.rows;
  $("rows").innerHTML = Array.from({ length: hi - lo + 1 }, (_, i) => `<button data-rows="${lo + i}">${lo + i}</button>`).join("");
  $("rows").onclick = (e) => { const r = e.target.closest("button")?.dataset.rows; if (r) pick(+r, A.risk); };
  $("risk").innerHTML = A.config.risks.map((r) => `<button data-risk="${r}">${r[0].toUpperCase() + r.slice(1)}</button>`).join("");
  $("risk").onclick = (e) => { const r = e.target.closest("button")?.dataset.risk; if (r) pick(A.rows, r); };
}

function pick(rows, risk) {
  if (scene.airborne) { toast("Let the falling balls land before changing the board.", ""); return; }
  A.rows = rows; A.risk = risk;
  const cap = A.table.max_bet;
  if (A.bet > cap) { A.bet = cap; toast(`Max bet at ${rows} rows, ${risk} risk: ${eur(cap, 0)} (max win ${eur(A.config.max_win, 0)}).`, ""); }
  prefs(); setBoard(); render();
}

function setBoard() {
  scene.setBoard(A.rows, A.table.m, A.config.honey.jar[A.rows].map((j) => A.state.honey_on ? j : "wildflower"));
}

function prefs() { localStorage.setItem(PREFS, JSON.stringify({ rows: A.rows, risk: A.risk, bet: A.bet })); }

// ---------------------------------------------------------------- play
async function drop() {
  sound.unlock();
  const shown = A.view.balance - A.airStakes;
  if (A.bet > shown) { toast("Balance too low.", "warn"); return; }
  let out;
  try { out = await rpc("drop", A.bet, A.rows, A.risk); }
  catch (e) { toast(e.message, "warn"); return; }
  const rec = out.record, snap = snapshot(out.state);
  A.state = out.state;
  A.airStakes += rec.bet;
  sound.drop();
  scene.drop(rec.path, {
    onPeg: (i, n) => sound.peg(i, n),
    onLand: () => landed(rec, snap),
  });
  render();
}

function landed(rec, snap) {
  A.airStakes -= rec.bet;
  A.view = snap;
  const x = rec.x / 100;
  const tier = x >= 1000 ? 4 : x >= 100 ? 3 : x >= 25 ? 2 : x >= 10 ? 1 : 0;
  sound.land(x < 1 ? 0 : Math.min(3, 1 + tier));
  floaty(rec);
  if (tier >= 1) {
    showResult({ kind: "win", tier, title: ["", "Sweet drop", "Big win", "Huge win", "Mega win"][tier], amount: eur(rec.pay),
      countTo: tier >= 2 ? rec.pay : null, sub: `${mult(rec.x)} on ${eur(rec.bet, 0)} · bucket ${rec.bucket} of ${rec.rows}` });
    if (tier >= 2) confetti(tier);
  }
  if (rec.jar) flashJar(rec.jar, false);
  if (rec.fill) {
    const j = JAR[rec.fill.jar];
    setTimeout(() => {
      showResult({ kind: "win", tier: 2, title: `${j.name} jar is full`, amount: eur(rec.fill.paid), countTo: rec.fill.paid,
        sub: "all its honey is paid · the jar starts again" });
      confetti(2); sound.honey(); flashJar(rec.fill.jar, true);
    }, tier >= 1 ? 1600 : 250);
    toast(`${j.name} jar full: ${eur(rec.fill.paid)} of honey paid.`, "gold");
  }
  render();
  if (!scene.airborne) save();
}

function floaty(rec) {
  const p = scene.bucketPos(rec.bucket), el = document.createElement("div");
  const profit = rec.pay - rec.bet;
  el.className = "floaty"; el.style.left = p.x + "px"; el.style.top = (p.y - 26) + "px";
  el.style.color = profit >= 0 ? "#7bd86a" : "#ff8a6b";
  el.textContent = (profit >= 0 ? "+" : "−") + eur(Math.abs(profit)).replace("−", "");
  $("scene").parentElement.appendChild(el);
  setTimeout(() => el.remove(), 1500);
}

function flashJar(j, big) {
  const el = document.querySelector(`.jar[data-jar="${j}"]`);
  if (!el) return;
  el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
  setTimeout(() => el.classList.remove("flash"), big ? 1500 : 400);
}

async function save() {
  try { localStorage.setItem(SAVE, JSON.stringify(await rpc("snapshot"))); } catch { /* storage full or blocked */ }
}

// ---------------------------------------------------------------- render
function render() {
  const s = A.state, v = A.view, t = A.table, air = scene.airborne;
  const bal = v.balance - A.airStakes;
  $("balance").textContent = eur(bal);
  const net = bal - v.deposits;
  $("net").textContent = eur(net); $("net").className = net >= 0 ? "pos" : "neg";
  $("legal-rtp").textContent = s.rtp + "%";
  $("air").textContent = air;
  for (const b of $("bets").children) {
    const amt = +b.dataset.bet, capped = amt > t.max_bet;
    b.classList.toggle("on", amt === A.bet);
    b.disabled = capped;
    b.title = capped ? `Above this table's max bet (${eur(t.max_bet, 0)}): its top payout would pass the max win` : "";
  }
  for (const b of $("rows").children) { b.classList.toggle("on", +b.dataset.rows === A.rows); b.disabled = air > 0 && +b.dataset.rows !== A.rows; }
  for (const b of $("risk").children) { b.classList.toggle("on", b.dataset.risk === A.risk); b.disabled = air > 0 && b.dataset.risk !== A.risk; }
  const d = $("drop");
  d.disabled = A.bet > bal;
  d.textContent = A.bet > bal ? "Balance too low" : `Drop · ${eur(A.bet, 0)}`;
  $("hint").textContent = air ? "Drop again while balls fall: each ball is its own bet, settled when it lands."
    : "Choose rows, risk and a bet, then drop (Space). Several balls can fall at once.";
  renderStrip(); renderShelf(); renderPanel();
}

function renderStrip() {
  const t = A.table, P = A.config.prob[A.rows];
  $("strip").innerHTML = `<div><label>Top</label><b>${mult(Math.max(...t.m))}</b> <small>${odds(P[0])}</small></div>
    <div><label>Pays more than the bet</label><b>${pct(t.hit, 1)}</b></div>
    <div><label>Volatility</label><b>${t.sd.toFixed(2)}</b> <small>bets (sd)</small></div>
    <div><label>Max bet</label><b>${eur(t.max_bet, 0)}</b> <small>max win ${eur(A.config.max_win, 0)}</small></div>
    <div class="mirror">Every table returns exactly <b>${A.state.p_game}%</b>${A.state.honey_on ? ` and the honey exactly <b>${A.config.honey.budget}%</b> more` : ""}: the RTP is the paytable, Σ C(n, k)·m<sub>k</sub> / 2<sup>n</sup>.</div>`;
}

function renderShelf() {
  const v = A.view, H = A.config.honey, on = A.state.honey_on;
  $("shelf").innerHTML = Object.entries(JAR).map(([j, info]) => {
    const jar = v.jars[j], f = on ? Math.min(1, jar.units / H.fill) : 0;
    return `<div class="jar" data-jar="${j}" style="--c:${info.c}">
      <div class="glass"><div class="fill" style="height:${100 * f}%"></div></div>
      <div><div class="name">${info.name}</div><div class="amt">${on ? eur(Math.floor(jar.honey)) : "off"}</div>
      <div class="meta">${on ? `${jar.units.toFixed(2)} / ${H.fill} bets · ${v.me.fills[j]} fill${v.me.fills[j] === 1 ? "" : "s"}` : "jars turned off"}</div></div></div>`;
  }).join("");
}

function renderPanel() {
  const f = { play: renderPlay, jars: renderJars, fair: renderFair, operator: renderOperator }[A.tab];
  $("panel").innerHTML = f({ ...A, config: A.config, table: A.table, state: shownState() });
  for (const b of $("tabs").children) b.setAttribute("aria-selected", b.dataset.tab === A.tab);
}

// ---------------------------------------------------------------- panel and session controls
function wire() {
  $("drop").onclick = drop;
  $("tabs").onclick = (e) => { const t = e.target.closest("button")?.dataset.tab; if (t) { A.tab = t; renderPanel(); } };
  $("panel").addEventListener("click", async (e) => {
    const v = e.target.dataset.verify;
    if (v !== undefined) {
      const h = shownState().history[+v];
      const out = await rpc("verify", h.server_seed, h.client_seed, h.nonce, h.rows);
      const ok = out.commitment === h.commitment && out.bucket === h.bucket && JSON.stringify(out.path) === JSON.stringify(h.path);
      $("v-" + h.nonce).textContent = ok ? " ✓" : " ✗";
    }
    if (e.target.id === "set-seed") {
      if (scene.airborne) { toast("Let the falling balls land first.", ""); return; }
      try { A.state = await rpc("set_client_seed", $("client-seed").value); A.view = snapshot(A.state); toast("Client seed set.", ""); save(); render(); }
      catch (err) { toast(err.message, "warn"); }
    }
  });
  $("panel").addEventListener("change", async (e) => {
    if (scene.airborne) { toast("Let the falling balls land first.", ""); render(); return; }
    try {
      let out = null;
      if (e.target.id === "rtp") out = await rpc("set_rtp", +e.target.value);
      if (e.target.id === "jars-on") out = await rpc("set_jars", e.target.checked);
      if (out) {
        A.config = out.config; A.state = out.state; A.view = snapshot(out.state);
        if (A.bet > A.table.max_bet) A.bet = A.table.max_bet;
        setBoard(); save(); render();
        const paid = Object.values(out.paid_out || {}).reduce((a, b) => a + b, 0);
        if (paid) toast(`Jars turned off: their honey, ${eur(paid)}, has been paid to you.`, "");
      }
    } catch (err) { toast(err.message, "warn"); render(); }
  });
  $("mute").textContent = sound.muted ? "🔇" : "🔊";
  $("mute").onclick = () => { $("mute").textContent = sound.toggle() ? "🔇" : "🔊"; };
  $("topup").onclick = async () => {
    if (scene.airborne) { toast("Let the falling balls land first.", ""); return; }
    A.state = await rpc("topup");
    A.view = snapshot(A.state);
    save(); render();
  };
  $("reset").onclick = resetSession;
  setInterval(() => { const t = (Date.now() - startTime) / 1000; $("clock").textContent = `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`; }, 1000);
  document.addEventListener("keydown", (e) => {
    if (!$("overlay").hidden) return;
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
    if (e.code === "Space") { e.preventDefault(); if (!e.repeat) drop(); }
  });
}

function resetSession() {
  $("modal").innerHTML = `<h2>Reset session?</h2><p>This forgets your balance, jars and statistics in this
    browser and starts again with €1,000.</p>
    <div class="row"><button id="modal-no" class="small-btn">Cancel</button><button id="modal-yes" class="small-btn">Reset</button></div>`;
  $("overlay").hidden = false;
  $("modal-no").onclick = () => { $("overlay").hidden = true; };
  $("modal-yes").onclick = () => { localStorage.removeItem(SAVE); location.reload(); };
}

function toast(text, kind) {
  const t = document.createElement("div");
  t.className = "toast " + (kind || ""); t.textContent = text;
  $("toasts").appendChild(t);
  setTimeout(() => t.remove(), 5000);
}

let countFrame = null;
function showResult({ kind, tier = 0, title, amount, sub, countTo = null }) {
  const el = $("result");
  el.className = `result ${kind}${tier >= 2 ? " big" : ""}${tier >= 4 ? " mega" : ""}${tier >= 2 ? " long" : ""}`;
  el.querySelector(".r-title").textContent = title;
  el.querySelector(".r-sub").textContent = sub;
  const amt = el.querySelector(".r-amount");
  cancelAnimationFrame(countFrame);
  if (countTo !== null) {
    const t0 = performance.now(), dur = 900 + 300 * tier;
    const tick = (now) => {
      const k = Math.min(1, (now - t0) / dur);
      amt.textContent = eur(Math.round(countTo * (1 - Math.pow(1 - k, 3))));
      if (k < 1) countFrame = requestAnimationFrame(tick);
    };
    countFrame = requestAnimationFrame(tick);
  } else amt.textContent = amount;
  void el.offsetWidth; el.classList.add("show");
}

function confetti(tier) {
  const box = $("confetti"), colours = ["#f5b82e", "#fff1c4", "#b98cff", "#e0904a"];
  const n = [0, 0, 40, 80, 140][tier];
  for (let i = 0; i < n; i++) {
    const c = document.createElement("i");
    c.style.left = Math.random() * 100 + "%";
    c.style.background = colours[i % colours.length];
    c.style.animationDuration = 1.6 + Math.random() * 1.6 + "s";
    c.style.animationDelay = Math.random() * 0.6 + "s";
    box.appendChild(c);
    setTimeout(() => c.remove(), 4000);
  }
}

// ---------------------------------------------------------------- rules (the "?" button, as in the slot)
function showRules() {
  if (!A.config || !A.state) return;
  const m = document.getElementById("modal"), o = document.getElementById("overlay");
  m.className = "modal rules";
  m.innerHTML = rulesHTML(A) + `<div class="row"><button id="rules-ok" class="small-btn">Back to the game</button></div>`;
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
const updateCalib = calibrator($("calib"), () => rpc("calibration"), () => {
  const l = A.lab;
  if (!l) return { name: "C++ simulation", status: "wait", text: "The simulation report is not bundled." };
  return { name: `${big(l.balls)} balls`, status: l.verdict === "PASS" ? "ok" : "fail",
    text: `The real pipeline (seeds, HMAC-SHA256, path bits) against the exact law: ${l.z_tests} z-tests (every bucket's odds, ` +
      `the RTP of all 27 tables, the honey), max |z| = ${l.max_abs_z.toFixed(2)}; bucket chi-square p from ` +
      `${Math.min(...l.bucket_p).toFixed(3)} to ${Math.max(...l.bucket_p).toFixed(3)}; all 65,536 paths at 16 rows, p = ${l.paths_p.toFixed(3)}. ${l.verdict}.` };
});
setInterval(() => { if (A.config && $("overlay").hidden && !scene.airborne) updateCalib().catch(() => {}); }, 3000);

boot();