// Relic Mines: the page. The game runs in the worker (Python engine); this file draws and asks.
import { calibrator } from "../calibration.js?v=0.1.7";
import { Scene } from "./scene.js?v=0.1.7";
import { sound } from "./sound.js?v=0.1.7";
import { eur, mult, pct, renderPlay, renderJournal, renderFair, renderOperator } from "./panel.js?v=0.1.7";
import { rulesHTML } from "./rules.js?v=0.1.7";

const VERSION = "0.1.7";                       // bump to refresh cached workers
const SAVE = "rm-save";
const worker = new Worker("worker.js?v=" + VERSION);
const $ = (id) => document.getElementById(id);

const A = { config: null, state: null, ladder: null, tab: "play", bet: 100, m: 3, busy: false,
            lab: null, exposure: null, crash_bankroll: null };
const startTime = Date.now();
const COVER_MS = 4000, COVER_BIG_MS = 5500;
let coverTimer = null;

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
    const out = await rpc("boot", save);
    A.config = out.config; A.state = out.state;
    A.lab = out.lab; A.exposure = out.exposure; A.crash_bankroll = out.crash_bankroll;
    if (out.save_error) toast("Your saved session could not be loaded; starting fresh.", "warn");
  } catch (e) {
    $("loading-msg").textContent = "Could not start the game engine: " + e.message;
    return;
  }
  buildBets(); buildDepth();
  await refreshLadder();
  $("loading").hidden = true;
  wire();
  render();
}

// ---------------------------------------------------------------- building blocks
function buildBets() {
  $("bets").innerHTML = A.config.bets.map((b) => `<button data-bet="${b}">${eur(b, 0)}</button>`).join("");
  $("bets").onclick = (e) => {
    const b = e.target.closest("button")?.dataset.bet;
    if (!b || A.state.round) return;
    A.bet = +b; refreshLadder().then(render);
  };
}

function buildDepth() {                     // one segment per chamber, shading deeper towards the relic
  const track = $("depth-track");
  track.innerHTML = Array.from({ length: 24 }, (_, i) => {
    const m = i + 1, d = i / 23;
    const bg = `hsl(${32 - 30 * d}, ${38 + 22 * d}%, ${46 - 26 * d}%)`;
    return `<button class="seg" data-m="${m}" role="radio" style="--bg:${bg}" title="Chamber ${m}: ${m} trap${m > 1 ? "s" : ""}, ${25 - m} safe stone${m < 24 ? "s" : ""}">${m === 24 ? "◆" : m}</button>`;
  }).join("");
  track.onclick = (e) => {
    const m = e.target.closest(".seg")?.dataset.m;
    if (m) pickChamber(+m);
  };
}

async function refreshLadder() { A.ladder = await rpc("ladder", A.m, A.bet); }

function pickChamber(m) {
  if (A.state.round || A.busy || m < 1 || m > 24) return;
  A.m = m; clearTimeout(coverTimer); scene.cover(); scene.setChamber(m);
  refreshLadder().then(render);
}

// ---------------------------------------------------------------- play
async function act() {
  if (A.busy) return;
  sound.unlock();
  const r = A.state.round;
  try {
    A.busy = true;
    if (!r) {
      A.state = await rpc("start", A.bet, A.m);
      clearTimeout(coverTimer);
      scene.newRound(A.m); sound.descend();
    } else if (r.k > 0) {
      finish(await rpc("cashout"));
    }
  } catch (e) { toast(e.message, "warn"); }
  A.busy = false;
  render();
}

async function step(stone) {
  if (A.busy || !A.state.round) return;
  sound.unlock();
  A.busy = true;
  try {
    const out = await rpc("step", stone);
    if (out.event === "safe") {
      A.state = out.state;
      scene.safe(stone); sound.step(A.state.round.k);
    } else finish(out);
  } catch (e) { toast(e.message, "warn"); }
  A.busy = false;
  render();
}

async function randomStep() {
  if (A.busy || !A.state.round) return;
  const stone = await rpc("random_stone");
  await step(stone);
}

function finish(out) {
  const rec = out.record;
  A.state = out.state;
  if (out.event === "trap") {
    scene.trap(out.stone); sound.trap();
    showResult({ kind: "loss", title: "A trap springs", amount: `−${eur(rec.bet)}`,
      sub: rec.k ? `${rec.k} safe step${rec.k > 1 ? "s" : ""} in chamber ${rec.m}, then a trap` : `first step in chamber ${rec.m}` });
  } else {
    if (out.stone !== null && out.stone !== undefined) scene.safe(out.stone);
    const x = rec.pay / rec.bet;
    // 0 escape, 1 nice (5x), 2 big (20x), 3 huge (100x), 4 mega (1,000x)
    const tier = x >= 1000 ? 4 : x >= 100 ? 3 : x >= 20 ? 2 : x >= 5 ? 1 : 0;
    scene.escape(Math.min(tier, 3));
    tier >= 3 ? sound.fanfare() : sound.escape(tier);
    const title = rec.m === 24 ? "The relic!" : ["You escaped", "Nice escape", "Big win", "Huge win", "Mega win"][tier];
    const why = out.event === "cleared" ? " · floor cleared" : out.event === "max_win" ? " · max win reached" : "";
    const profit = rec.pay - rec.bet;
    showResult({ kind: "win", tier, title, amount: eur(rec.pay), countTo: tier >= 2 ? rec.pay : null,
      sub: `${mult(Math.floor(100 * x + 1e-9))} on ${eur(rec.bet, 0)} · profit ${profit >= 0 ? "+" : ""}${eur(profit)}${why}` });
    if (tier >= 2) confetti(tier);
  }
  setTimeout(() => scene.reveal(rec.traps, rec.safe), out.event === "trap" ? 500 : 300);
  clearTimeout(coverTimer);              // show the board for a few seconds, then cover it for the next chamber
  const big = out.event !== "trap" && rec.pay >= 20 * rec.bet || out.bonus;
  coverTimer = setTimeout(() => { if (!A.state.round) scene.cover(); }, out.bonus ? 7500 : big ? COVER_BIG_MS : COVER_MS);
  if (out.relic) { toast("You found the relic! It is on your shelf (Journal tab).", "gold"); setTimeout(() => sound.relic(), 500); }
  if (out.page) {
    const n = Object.keys(A.state.journal).length;
    if (!out.bonus) { toast(`Journal: chamber ${rec.m} sketched (${n} / 24)`, "gold"); setTimeout(() => sound.page(), 300); }
  }
  if (out.bonus) {
    setTimeout(() => {
      showResult({ kind: "win", tier: 4, title: "Cave fully mapped", amount: eur(out.bonus), countTo: out.bonus,
        sub: `journal bonus: ${A.config.journal.B.toFixed(2)}× your smallest page bet` });
      confetti(4); sound.fanfare();
    }, 2800);
    toast(`The journal is complete: bonus ${eur(out.bonus)}. A new journal begins.`, "gold");
  }
  save();
}

async function save() {
  try { localStorage.setItem(SAVE, JSON.stringify(await rpc("snapshot"))); } catch { /* storage full or blocked */ }
}

// ---------------------------------------------------------------- render
function render() {
  const s = A.state, r = s.round;
  $("balance").textContent = eur(s.balance);
  const net = s.balance - s.deposits;
  $("net").textContent = eur(net); $("net").className = net >= 0 ? "pos" : "neg";
  $("legal-rtp").textContent = s.rtp + "%";
  // bets and depth
  for (const b of $("bets").children) { b.classList.toggle("on", +b.dataset.bet === A.bet); b.disabled = !!r; }
  const cm = r ? r.m : A.m;
  for (const k of $("depth-track").children) {
    const m = +k.dataset.m;
    k.classList.toggle("on", m === cm);
    k.setAttribute("aria-checked", m === cm);
    k.classList.toggle("page", !!s.journal[m]);
    k.disabled = !!r;
  }
  $("depth-label").textContent = `Chamber ${cm} · ${cm} trap${cm > 1 ? "s" : ""} · ${25 - cm} safe stone${cm < 24 ? "s" : ""}${cm === 24 ? " · the relic" : ""}`;
  // action buttons
  const act = $("action");
  if (!r) {
    act.disabled = A.busy || A.bet > s.balance;
    act.className = "action";
    act.textContent = A.bet > s.balance ? "Balance too low" : `Descend · ${eur(A.bet, 0)}`;
  } else {
    act.disabled = A.busy || r.k === 0;
    act.className = r.k ? "action cash" : "action";
    act.textContent = r.k ? `Escape with the loot · ${eur(r.pay)}` : "Take a first step";
  }
  $("random").disabled = A.busy || !r;
  $("hint").textContent = r
    ? "Click a stone to step on it. Every stone you have not stepped on is equally likely to hide a trap."
    : "Pick a chamber on the depth bar (or ← →) and a bet, then descend.";
  scene.open = !!r && !A.busy;
  renderStrip();
  renderPanel();
}

function renderStrip() {
  const s = A.state, r = s.round, lad = A.ladder;
  let html;
  if (r) {
    html = `<div><label>Prize now</label><b>${r.k ? mult(r.x) : "—"}</b> <small>${r.k ? eur(r.pay) : ""}</small></div>
      <div><label>Next step</label><b>${r.next_x ? mult(r.next_x) : "—"}</b> <small>${r.next_pay ? eur(r.next_pay) : ""}</small></div>
      <div><label>Next step safe</label><b>${r.next_safe !== null ? pct(r.next_safe, 1) : "—"}</b></div>
      <div><label>Steps</label><b>${r.k} / ${r.k_max}</b> <small>${r.k_max < 25 - r.m ? "W limit" : "safe stones"}</small></div>
      <div class="mirror">${r.k && r.mirror ? `Same prize and same odds as <b>chamber ${r.mirror[0]}, step ${r.mirror[1]}</b>: m traps with k steps pays exactly like k traps with m steps.`
        : r.k ? "This cell is its own mirror (traps = steps)."
        : r.m === 24 ? `One safe stone, and the relic is under it: ${mult(lad.x[0])}.`
        : "Every stone you have not stepped on is equally likely to hide a trap."}</div>`;
  } else {
    const page = s.journal_on && lad.k_star ? ` · journal page at ${lad.k_star} step${lad.k_star > 1 ? "s" : ""} (${mult(lad.x[lad.k_star - 1])})` : "";
    html = `<div><label>Chamber</label><b>${lad.m}</b> <small>${lad.m} trap${lad.m > 1 ? "s" : ""}</small></div>
      <div><label>First step</label><b>${mult(lad.x[0])}</b> <small>${pct(survival1(lad.m), 0)} safe</small></div>
      <div><label>Clear the floor</label><b>${mult(lad.x[lad.x.length - 1])}</b> <small>${25 - lad.m} step${lad.m < 24 ? "s" : ""}</small></div>
      <div><label>Max steps (W)</label><b>${lad.k_max}</b> <small>at ${eur(lad.bet, 0)}</small></div>
      <div class="mirror">${s.journal[lad.m] ? `Page ${lad.m} is sketched` : `Page ${lad.m} is blank`}${page}.</div>`;
  }
  $("strip").innerHTML = html;
}
const survival1 = (m) => (25 - m) / 25;

function renderPanel() {
  const f = { play: renderPlay, journal: renderJournal, fair: renderFair, operator: renderOperator }[A.tab];
  $("panel").innerHTML = f(A);
  for (const b of $("tabs").children) b.setAttribute("aria-selected", b.dataset.tab === A.tab);
}

// ---------------------------------------------------------------- panel and session controls
function wire() {
  $("action").onclick = act;
  $("random").onclick = randomStep;
  $("scene").addEventListener("click", (e) => { const i = scene.hit(e); if (i >= 0) step(i); });
  $("tabs").onclick = (e) => { const t = e.target.closest("button")?.dataset.tab; if (t) { A.tab = t; renderPanel(); } };
  $("panel").addEventListener("click", async (e) => {
    const v = e.target.dataset.verify;
    if (v !== undefined) {
      const h = A.state.history[+v];
      const out = await rpc("verify", h.server_seed, h.client_seed, h.nonce, h.m);
      const ok = out.commitment === h.commitment && JSON.stringify(out.traps) === JSON.stringify(h.traps.slice().sort((a, b) => a - b));
      $("v-" + h.nonce).textContent = ok ? " ✓" : " ✗";
    }
    if (e.target.id === "set-seed") {
      try { A.state = await rpc("set_client_seed", $("client-seed").value); toast("Client seed set.", ""); save(); render(); }
      catch (err) { toast(err.message, "warn"); }
    }
  });
  $("panel").addEventListener("change", async (e) => {
    try {
      let out = null;
      if (e.target.id === "rtp") out = await rpc("set_rtp", +e.target.value);
      if (e.target.id === "journal-on") out = await rpc("set_journal", e.target.checked);
      if (out) { A.config = out.config; A.state = out.state; await refreshLadder(); save(); render(); }
    } catch (err) { toast(err.message, "warn"); render(); }
  });
  $("mute").textContent = sound.muted ? "🔇" : "🔊";
  $("mute").onclick = () => { $("mute").textContent = sound.toggle() ? "🔇" : "🔊"; };
  $("topup").onclick = async () => { A.state = await rpc("topup"); save(); render(); };
  $("reset").onclick = resetSession;
  setInterval(() => { const t = (Date.now() - startTime) / 1000; $("clock").textContent = `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`; }, 1000);
  document.addEventListener("keydown", (e) => {
    if (!$("overlay").hidden) return;
    if (e.target.tagName === "INPUT") return;
    if (e.code === "Space") { e.preventDefault(); act(); }
    if (e.key === "r") randomStep();
    if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); pickChamber(A.m - 1); }
    if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); pickChamber(A.m + 1); }
  });
}

function resetSession() {
  $("modal").innerHTML = `<h2>Reset session?</h2><p>This forgets your balance, journal, relics and statistics in this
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
  if (countTo !== null) {                      // big wins count up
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
  const box = $("confetti"), colours = ["#f2c14e", "#38c98b", "#f1e9dc", "#e89a3c"];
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
  return { name: `${big(l.rounds)} rounds`, status: l.verdict === "PASS" ? "ok" : "fail",
    text: `The real pipeline (seeds, HMAC-SHA256, exact draw, shuffle) against the exact law: ${l.z_tests} z-tests, one per ` +
      `paytable cell, max |z| = ${l.max_abs_z.toFixed(2)}; 24 chi-square tests of trap positions, p from ` +
      `${Math.min(...l.chi2_p).toFixed(3)} to ${Math.max(...l.chi2_p).toFixed(3)}. ${l.verdict}.` };
});
setInterval(() => { if (A.config && $("overlay").hidden) updateCalib().catch(() => {}); }, 3000);

boot();