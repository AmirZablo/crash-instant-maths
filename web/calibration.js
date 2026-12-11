// "Is this game calibrated?": the badge in each game's header and the dialog behind it.
// The engine (Python, in the worker) returns its checks: exact ones on its own paytable or law,
// and statistical ones on this session. The page adds the lab line from the bundled C++ report.

const ICON = { ok: "✓", wait: "…", warn: "!", fail: "✗" };
const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

// overall: fail if any exact or lab check fails; warn if a session check is unusual; else ok
export function overall(cal, lab) {
  const all = [...cal.checks, lab];
  if (all.some((c) => c.status === "fail")) return "fail";
  if (all.some((c) => c.status === "warn")) return "warn";
  return "ok";
}

export function setBadge(el, cal, lab) {
  const st = overall(cal, lab);
  el.className = `calib-btn ${st}`;
  el.textContent = `${ICON[st]} RTP ${cal.setting}%`;
  el.title = st === "ok" ? "Calibrated: see the checks" : st === "warn" ? "Something unusual in this session: see the checks"
    : "A calibration check failed: see the checks";
}

export function calibrationHTML(cal, lab) {
  const row = (c) => `<div class="check ${c.status}"><span class="mark">${ICON[c.status]}</span>
    <div><b>${esc(c.name)}</b><p>${esc(c.text)}</p></div></div>`;
  const ex = cal.checks.filter((c) => !c.session), se = cal.checks.filter((c) => c.session);
  const split = cal.feature ? `${cal.paytable}% from the paytable and ${cal.feature} point from the feature` : `all from the paytable`;
  return `<h2>Is this game calibrated?</h2>
    <p>RTP setting <b>${cal.setting}%</b>: ${split}. Three independent kinds of evidence:</p>
    <h3>Checked now by this engine <small>exact arithmetic, no sampling</small></h3>${ex.map(row).join("")}
    <h3>Checked in the lab <small>C++ simulator, the same random pipeline</small></h3>${row(lab)}
    <h3>Checked on your play <small>updates as you play</small></h3>${se.map(row).join("")}
    <p class="note">The exact checks prove the paytable returns the advertised RTP; the lab run shows the random draws
      follow the exact odds at 10⁹ rounds; your session can confirm this but never prove it. An honest game flags about
      1 session in 1,000 by chance (p &lt; 0.001), so one flag is not evidence of a fault; a flag that persists is.</p>`;
}

// keep the badge current: refresh() asks the engine for its checks, labOf(cal) builds the lab line
export function calibrator(badge, refresh, labOf) {
  const update = async () => { const cal = await refresh(); const lab = labOf(cal); setBadge(badge, cal, lab); return { cal, lab }; };
  badge.onclick = async () => {
    const { cal, lab } = await update();
    const m = document.getElementById("modal"), o = document.getElementById("overlay");
    m.className = "modal rules calib";
    m.innerHTML = calibrationHTML(cal, lab) + `<div class="row"><button id="calib-ok" class="small-btn">Back to the game</button></div>`;
    o.hidden = false;
    const close = () => { o.hidden = true; m.className = "modal"; document.removeEventListener("keydown", key); };
    const key = (e) => { if (e.key === "Escape") close(); };
    document.getElementById("calib-ok").onclick = close;
    o.onclick = (e) => { if (e.target === o) close(); };
    document.addEventListener("keydown", key);
  };
  return update;
}
