// The game "server". Runs in a Web Worker so the page never freezes, as in the slot and crash.
//
// It loads Python (Pyodide) and the real engine (mines/app/server.py), which keeps the board
// secret until the round ends. Pure Python: no packages to download beyond Pyodide itself.
//
// Message in:  {id, cmd, args}
// Message out: {id, ok, data} or {id, ok: false, error}

importScripts("https://cdn.jsdelivr.net/pyodide/v0.29.0/full/pyodide.js");

let py = null, call = null;
const pyCall = (name, ...args) => JSON.parse(call(name, ...args.map((a) => (a !== null && typeof a === "object") ? JSON.stringify(a) : a)));

async function retry(f, tries = 4) {          // first visits can hit a transient network error
  for (let i = 1; ; i++) {
    try { return await f(); } catch (e) { if (i >= tries) throw e; await new Promise((r) => setTimeout(r, 700 * i)); }
  }
}

async function boot(save) {
  py = await retry(() => loadPyodide());
  const bundle = await retry(async () => (await fetch("bundle.json", { cache: "no-cache" })).json());
  for (const [path, text] of Object.entries(bundle.files)) {
    const full = "/app/" + path;
    py.FS.mkdirTree(full.slice(0, full.lastIndexOf("/")));
    py.FS.writeFile(full, text);
  }
  py.runPython(`
import sys, json
sys.path.insert(0, "/app")
from mines.app.server import Server
S = Server()

def call(name, *args):
    args = [None if type(a).__name__ == "JsNull" else json.loads(a) if isinstance(a, str) and a[:1] in "[{" else a
            for a in args]
    return json.dumps(getattr(S, name)(*args), allow_nan=False)
`);
  call = py.globals.get("call");
  let out = { config: pyCall("config"), state: pyCall("state") };
  if (save) {
    try { out = pyCall("restore", save); } catch (e) { out.save_error = String(e); }
  }
  return { ...out, lab: bundle.lab, exposure: bundle.exposure, crash_bankroll: bundle.crash_bankroll };
}

onmessage = async (e) => {
  const { id, cmd, args = [] } = e.data;
  try {
    const data = cmd === "boot" ? await boot(...args) : pyCall(cmd, ...args);
    postMessage({ id, ok: true, data });
  } catch (err) {
    let msg = String(err && err.message || err);
    const m = msg.match(/ValueError: (.*)/);
    if (m) msg = m[1];
    postMessage({ id, ok: false, error: msg });
  }
};
