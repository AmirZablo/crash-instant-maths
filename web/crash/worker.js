// The game "server". Runs in a Web Worker so the page never freezes, as in the slot.
//
// It loads Python (Pyodide) and the real engine (crash/app/server.py), owns the round
// clock and keeps the crash point secret: the page learns M only when the runner
// collapses. Cash-outs are priced here, at the worker's clock (server time).
//
// Message in:  {id, cmd, args}
// Message out: {id, ok, data} for a reply, or {event, data} for round events:
//              betting, run, cashed (automatic exit), crash.

importScripts("https://cdn.jsdelivr.net/pyodide/v0.29.0/full/pyodide.js");

let py = null, call = null;
let skip = false;             // demo: start the run as soon as a bet is placed
let bettingTimer = null, runT0 = 0, running = false, exitTimer = null, crashTimer = null, crashM = 0;
let windowMs = 8000, pauseMs = 3000;

const pyCall = (name, ...args) => JSON.parse(call(name, ...args));

async function retry(f, tries = 4) {          // first visits can hit a transient network error
  for (let i = 1; ; i++) {
    try { return await f(); } catch (e) { if (i >= tries) throw e; await new Promise((r) => setTimeout(r, 700 * i)); }
  }
}

async function boot(rtp) {
  py = await retry(() => loadPyodide());
  const log = [];
  for (let i = 0; i < 2; i++) {
    await py.loadPackage("numpy", { messageCallback: (m) => log.push(m), errorCallback: (m) => log.push(m) });
    try { py.runPython("import numpy"); break; } catch (e) { if (i) throw new Error("numpy: " + log.join(" | ")); }
  }
  const bundle = await retry(async () => (await fetch("bundle.json", { cache: "no-cache" })).json());
  for (const [path, text] of Object.entries(bundle.files)) {
    const full = "/app/" + path;
    py.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
    py.FS.writeFile(full, text);
  }
  py.runPython(`
import sys, json
sys.path.insert(0, "/app")
from crash.app.server import Server
RAW = json.load(open("/app/crash/config/crash.json"))
S = None

def new_server(rtp):
    global S
    S = Server(rtp=rtp, raw_config=RAW)
    return json.dumps({"config": S.config(), "state": S.state()})

def call(name, *args):
    args = [None if type(a).__name__ == "JsNull" else json.loads(a) if isinstance(a, str) and a[:1] in "[{" else a
            for a in args]
    return json.dumps(getattr(S, name)(*args), allow_nan=False)
`);
  call = py.globals.get("call");
  const out = JSON.parse(py.globals.get("new_server")(rtp || 97));
  windowMs = out.config.window_s * 1000;
  pauseMs = out.config.pause_s * 1000;
  out.lab = bundle.lab;
  setTimeout(openRound, 300);
  return out;
}

function openRound() {
  const d = pyCall("open_round");
  postMessage({ event: "betting", data: { ...d, window_ms: windowMs } });
  bettingTimer = setTimeout(startRun, windowMs);
}

function startRun() {
  clearTimeout(bettingTimer);
  bettingTimer = null;
  const r = pyCall("start_run");
  runT0 = performance.now();
  running = true;
  const s = r.secret;                        // stays here
  crashM = s.M;
  postMessage({ event: "run", data: r.public });
  exitTimer = s.t_exit !== null ? setTimeout(autoExit, s.t_exit * 1000) : null;
  crashTimer = setTimeout(crashNow, s.t_crash * 1000);
}

function autoExit() {
  const r = pyCall("auto_exit");
  if (r.ok) postMessage({ event: "cashed", data: r });
}

function crashNow() {
  clearTimeout(exitTimer);
  exitTimer = null;
  running = false;
  // stop the page's runner first: settling the round in Python takes a moment, and the
  // page's clock must not run past M meanwhile (it would show stages that were never reached)
  postMessage({ event: "stop", data: { M: crashM } });
  postMessage({ event: "crash", data: pyCall("crash") });
  setTimeout(openRound, pauseMs);
}

function placeBet(bet, auto) {
  const st = pyCall("place_bet", bet, auto);
  if (skip && bettingTimer) setTimeout(startRun, 400);
  return st;
}

const COMMANDS = {
  boot: (rtp) => boot(rtp),
  place_bet: (bet, auto) => placeBet(bet, auto),
  cancel_bet: () => pyCall("cancel_bet"),
  cashout: () => {
    if (!running) return { ok: false, why: "no run" };
    const r = pyCall("cashout", (performance.now() - runT0) / 1000);
    if (r.ok) clearTimeout(exitTimer);       // the automatic exit is no longer needed
    return r;
  },
  set_skip: (on) => { skip = !!on; return { skip }; },
  set_rtp: (p) => pyCall("set_rtp", p),
  set_streak: (on) => pyCall("set_streak", on),
  topup: () => pyCall("topup"),
  audit: () => pyCall("audit"),
  calibration: () => pyCall("calibration"),
  verify: (game) => pyCall("verify", game),
  went_on: (t, k) => pyCall("went_on", t, k),
  exact: (targets) => pyCall("exact", JSON.stringify(targets)),
  state: () => pyCall("state"),
  config: () => pyCall("config"),
};

onmessage = async (e) => {
  const { id, cmd, args = [] } = e.data;
  try {
    if (!COMMANDS[cmd]) throw new Error("unknown command " + cmd);
    postMessage({ id, ok: true, data: await COMMANDS[cmd](...args) });
  } catch (err) {
    const msg = String(err).split("\n").filter((l) => l.trim()).pop();
    postMessage({ id, ok: false, error: msg });
  }
};
