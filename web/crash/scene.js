// The race view: a runner on a track (canvas) and the course bar on a log scale (SVG).
// Cosmetic only: the looks follow the distance; nothing here knows the crash point.

export const STAGE_STYLE = [
  { name: "Couch", shirt: "#8b8f98", cadence: 1.1, lean: -0.05, belly: 1.0, sky: ["#2b3550", "#55607a"] },
  { name: "Jogger", shirt: "#3d7fd9", cadence: 1.6, lean: 0.05, belly: 0.7, sky: ["#25466e", "#7fa6c9"] },
  { name: "Runner", shirt: "#e8743b", cadence: 2.2, lean: 0.12, belly: 0.4, sky: ["#1f5d8f", "#9fd0e8"] },
  { name: "Athlete", shirt: "#e0c341", cadence: 2.8, lean: 0.18, belly: 0.1, sky: ["#2a3f7a", "#f2b680"] },
  { name: "Half marathon", shirt: "#f7f2e6", cadence: 3.1, lean: 0.2, belly: 0.0, sky: ["#3a2a5e", "#f58f6c"] },
  { name: "Finish", shirt: "#ffd34d", cadence: 3.2, lean: 0.2, belly: 0.0, sky: ["#1b1b3a", "#ffcf6b"] },
];

export function stageIndex(m, stages) {
  let i = 0;
  stages.forEach((s, j) => { if (m >= s.c) i = j; });
  return i;
}

export class RunnerScene {
  constructor(canvas) {
    this.cv = canvas;
    this.ctx = canvas.getContext("2d");
    this.phase = 0;
    this.scroll = 0;
    this.stage = 0;
    this.mode = "idle";       // idle | run | down | finish
    this.fall = 0;
    this.resize();
    addEventListener("resize", () => this.resize());
  }

  resize() {
    const r = this.cv.getBoundingClientRect();
    const dpr = devicePixelRatio || 1;
    this.cv.width = Math.round(r.width * dpr);
    this.cv.height = Math.round(r.height * dpr);
    this.w = r.width; this.h = r.height;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  set(mode, stage = this.stage) {
    if (mode === "run" && this.mode !== "run") this.fall = 0;
    this.mode = mode;
    this.stage = stage;
  }

  frame(dt) {
    const st = STAGE_STYLE[this.stage];
    if (this.mode === "run" || this.mode === "finish") {
      this.phase += dt * st.cadence * 2 * Math.PI;
      this.scroll += dt * (60 + 90 * this.stage);
    } else if (this.mode === "idle") {
      this.phase += dt * 1.5;
    } else if (this.mode === "down") {
      this.fall = Math.min(1, this.fall + dt * 2.2);
    }
    this.draw(st);
  }

  draw(st) {
    const { ctx, w, h } = this;
    const g = ctx.createLinearGradient(0, 0, 0, h * 0.62);
    g.addColorStop(0, st.sky[0]); g.addColorStop(1, st.sky[1]);
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
    // hills (parallax)
    for (const [k, col, amp, base] of [[0.15, "rgba(20,30,50,.35)", 22, 0.5], [0.4, "rgba(15,25,40,.55)", 14, 0.58]]) {
      ctx.fillStyle = col; ctx.beginPath(); ctx.moveTo(0, h);
      for (let x = 0; x <= w; x += 8) {
        const X = x + this.scroll * k;
        ctx.lineTo(x, h * base - amp * (Math.sin(X / 90) + 0.6 * Math.sin(X / 37)));
      }
      ctx.lineTo(w, h); ctx.fill();
    }
    // track
    const ty = h * 0.66;
    ctx.fillStyle = "#b5523a"; ctx.fillRect(0, ty, w, h - ty);
    ctx.strokeStyle = "rgba(255,255,255,.75)"; ctx.lineWidth = 2;
    for (const y of [ty + 2, h - 6]) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke(); }
    ctx.setLineDash([22, 18]); ctx.lineDashOffset = this.scroll;
    ctx.beginPath(); ctx.moveTo(0, (ty + h) / 2 + 6); ctx.lineTo(w, (ty + h) / 2 + 6); ctx.stroke();
    ctx.setLineDash([]);
    if (this.mode === "finish") this.drawTape(ty);
    this.drawRunner(w * 0.38, ty + 30, st);
  }

  drawTape(ty) {
    const { ctx, w } = this;
    ctx.strokeStyle = "#fff"; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(w * 0.45, ty - 60); ctx.lineTo(w * 0.45, ty + 30); ctx.stroke();
    ctx.fillStyle = "#ffd34d"; ctx.font = "600 14px Barlow Condensed, sans-serif";
    ctx.fillText("FINISH 42.195 km", w * 0.47, ty - 64);
  }

  // A side-view runner from a simple gait cycle: thigh swings with the phase, the knee
  // folds during the swing and stays almost straight in stance, arms swing opposite.
  drawRunner(x, y, st) {
    const { ctx } = this;
    const S = 1.25;                                   // scale
    const run = this.mode === "run" || this.mode === "finish";
    const ph = this.phase;
    const down = this.mode === "down" ? this.fall : 0;
    const fit = this.stage;                           // 0 = couch ... 5 = finish
    const stride = run ? 0.45 + 0.07 * fit : 0;       // thigh swing amplitude (rad)
    const lean = run ? st.lean : -0.02;
    const bob = run ? 3 * Math.abs(Math.cos(ph)) : Math.sin(ph) * 0.6;
    const L = { thigh: 21 * S, shin: 20 * S, upper: 14 * S, fore: 13 * S, torso: 30 * S };

    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(-down * Math.PI / 2 * 0.95);           // collapse: fall backwards
    ctx.translate(-down * 8, down * 4);
    ctx.lineCap = "round"; ctx.lineJoin = "round";

    const hip = { x: 0, y: -(L.thigh + L.shin) * 0.97 - bob };
    const sh = { x: hip.x + Math.sin(lean) * L.torso, y: hip.y - Math.cos(lean) * L.torso };
    const at = (p, ang, len) => ({ x: p.x + Math.sin(ang) * len, y: p.y + Math.cos(ang) * len });

    const leg = (off) => {
      const a = ph + off;
      const thigh = stride * Math.sin(a) + lean * 0.3;
      const swing = Math.max(0, Math.cos(a));                       // swing phase: knee folds
      const knee = run ? 0.18 + (0.9 + 0.12 * fit) * swing ** 1.4 : 0.06;
      const k = at(hip, thigh, L.thigh);
      const f = at(k, thigh - knee, L.shin);
      return { k, f, ang: thigh - knee };
    };
    const arm = (off) => {
      const a = ph + off;
      const upper = run ? -(0.35 + 0.05 * fit) * Math.sin(a) : 0.12;
      const e = at(sh, upper, L.upper);
      const h = at(e, upper + (run ? 1.45 : 0.25), L.fore);
      return { e, h };
    };
    const seg = (pts, col, w1, w2) => {
      ctx.strokeStyle = col;
      ctx.lineWidth = w1; ctx.beginPath(); ctx.moveTo(pts[0].x, pts[0].y); ctx.lineTo(pts[1].x, pts[1].y); ctx.stroke();
      ctx.lineWidth = w2; ctx.beginPath(); ctx.moveTo(pts[1].x, pts[1].y); ctx.lineTo(pts[2].x, pts[2].y); ctx.stroke();
    };
    const shoe = (f, ang, col) => {
      ctx.save(); ctx.translate(f.x, f.y); ctx.rotate(-ang * 0.5);
      ctx.fillStyle = col; ctx.beginPath(); ctx.ellipse(3 * S, 1.5 * S, 6 * S, 3 * S, 0, 0, 2 * Math.PI); ctx.fill();
      ctx.fillStyle = "rgba(255,255,255,.8)"; ctx.fillRect(-2 * S, 3 * S, 10 * S, 1.2 * S);
      ctx.restore();
    };

    const skin = "#e7b08a", skinFar = "#c8906c", shorts = "#1d2433", shoeCol = fit >= 2 ? "#ff5a3c" : "#555c6b";
    const far = leg(Math.PI), near = leg(0), farA = arm(0), nearA = arm(Math.PI);

    // far side (behind the body, darker)
    seg([hip, far.k, far.f], skinFar, 8.5 * S, 6.5 * S); shoe(far.f, far.ang, "#3a3f4b");
    seg([sh, farA.e, farA.h], skinFar, 5.5 * S, 4.5 * S);

    // torso: a capsule along the spine, plus a belly that shrinks as the runner gets fitter
    const nx = Math.cos(lean), ny = Math.sin(lean);                 // forward normal to the spine
    const mid = { x: (hip.x + sh.x) / 2, y: (hip.y + sh.y) / 2 };
    ctx.strokeStyle = st.shirt; ctx.lineWidth = 15 * S;
    ctx.beginPath(); ctx.moveTo(hip.x, hip.y - 3 * S); ctx.lineTo(sh.x, sh.y + 2 * S); ctx.stroke();
    if (st.belly > 0.05) {
      ctx.fillStyle = st.shirt; ctx.beginPath();
      ctx.ellipse(mid.x + nx * 5 * st.belly * S + Math.sin(lean) * 4 * S, mid.y + 5 * S, (7 + 5 * st.belly) * S, (8 + 3 * st.belly) * S, lean, 0, 2 * Math.PI);
      ctx.fill();
    }
    if (fit >= 3) {                                                                      // race bib
      ctx.save(); ctx.translate(mid.x + nx * 2 * S, mid.y); ctx.rotate(lean);
      ctx.fillStyle = "#fff"; ctx.fillRect(-4.5 * S, -4 * S, 9 * S, 7.5 * S);
      ctx.fillStyle = "#1d2433"; ctx.font = `600 ${5.5 * S}px Barlow Condensed, sans-serif`; ctx.fillText("42", -3.2 * S, 2 * S);
      ctx.restore();
    }

    // near leg, then short shorts over the top of both thighs, then the near arm
    seg([hip, near.k, near.f], skin, 9 * S, 7 * S); shoe(near.f, near.ang, shoeCol);
    ctx.fillStyle = shorts;
    const cuff = (lg) => ({ x: hip.x + (lg.k.x - hip.x) * 0.38, y: hip.y + (lg.k.y - hip.y) * 0.38 });
    for (const lg of [far, near]) {
      const c = cuff(lg);
      ctx.strokeStyle = shorts; ctx.lineWidth = 11 * S;
      ctx.beginPath(); ctx.moveTo(hip.x, hip.y - 2 * S); ctx.lineTo(c.x, c.y); ctx.stroke();
    }
    ctx.strokeStyle = "rgba(255,255,255,.25)"; ctx.lineWidth = 1.2 * S;                // waistband
    ctx.beginPath(); ctx.moveTo(hip.x - 6 * S * nx, hip.y - 5 * S); ctx.lineTo(hip.x + 6 * S * nx, hip.y - 5 * S); ctx.stroke();
    seg([sh, nearA.e, nearA.h], skin, 6 * S, 5 * S);
    ctx.fillStyle = skin; ctx.beginPath(); ctx.arc(nearA.h.x, nearA.h.y, 2.6 * S, 0, 2 * Math.PI); ctx.fill();

    // neck and head
    const head = { x: sh.x + Math.sin(lean) * 9 * S + 2 * S, y: sh.y - Math.cos(lean) * 9 * S - 2 * S };
    ctx.strokeStyle = skin; ctx.lineWidth = 5 * S;
    ctx.beginPath(); ctx.moveTo(sh.x, sh.y); ctx.lineTo(head.x - 1 * S, head.y + 4 * S); ctx.stroke();
    ctx.fillStyle = skin; ctx.beginPath(); ctx.arc(head.x, head.y, 7.5 * S, 0, 2 * Math.PI); ctx.fill();
    ctx.fillStyle = "#3b2a20"; ctx.beginPath(); ctx.arc(head.x - 1 * S, head.y - 1.5 * S, 7.6 * S, Math.PI * 0.95, Math.PI * 1.95); ctx.fill();
    ctx.fillStyle = "#1d2433"; ctx.beginPath(); ctx.arc(head.x + 4 * S, head.y - 0.5 * S, 1.1 * S, 0, 2 * Math.PI); ctx.fill();
    if (fit >= 4) { ctx.strokeStyle = "#e23d3d"; ctx.lineWidth = 2.5 * S; ctx.beginPath(); ctx.arc(head.x, head.y, 7.6 * S, Math.PI * 1.05, Math.PI * 1.85); ctx.stroke(); }
    ctx.restore();

    // shadow and idle caption
    if (!down) { ctx.fillStyle = "rgba(0,0,0,.25)"; ctx.beginPath(); ctx.ellipse(x, y + 3, 22, 4, 0, 0, 2 * Math.PI); ctx.fill(); }
    if (this.mode === "idle") {
      ctx.fillStyle = "rgba(255,255,255,.8)"; ctx.font = "600 13px Barlow Condensed, sans-serif";
      ctx.fillText("warming up…", x - 28, y - 112);
    }
  }
}

// ----------------------------------------------------------------- course bar (log scale)
const LOG_MAX = Math.log10(42195);
const pos = (m) => (100 * Math.log10(Math.max(1, m))) / LOG_MAX;     // m in metres
const posC = (c) => pos(c / 100);                                       // c in hundredths (cm)

export class CourseBar {
  constructor(el) {
    this.el = el;
    el.innerHTML = `
      <div class="cb-track"><div class="cb-fill" id="cb-fill"></div>
        <div class="cb-layer" id="cb-crowd"></div><div class="cb-layer" id="cb-flags"></div>
        <div class="cb-dot" id="cb-dot"></div></div>
      <div class="cb-ticks">${[[1, "1 m"], [10, "10 m"], [100, "100 m"], [1000, "1 km"], [10000, "10 km"], [42195, "finish"]]
        .map(([m, l]) => `<span style="left:${pos(m)}%">${l}</span>`).join("")}</div>`;
    this.fill = el.querySelector("#cb-fill");
    this.dot = el.querySelector("#cb-dot");
    this.crowd = el.querySelector("#cb-crowd");
    this.flags = el.querySelector("#cb-flags");
  }
  reset() { this.crowd.innerHTML = ""; this.set(100); this.flags.querySelectorAll(".round").forEach((f) => f.remove()); }
  set(c) { const p = posC(c); this.fill.style.clipPath = `inset(0 ${100 - p}% 0 0 round 8px)`; this.dot.style.left = p + "%"; }
  crowdOut(c, big) {
    const d = document.createElement("i");
    d.className = big ? "big" : "";
    d.style.left = posC(c) + "%";
    this.crowd.appendChild(d);
  }
  flag(c, cls, label, keep = false) {
    let f = this.flags.querySelector("." + cls);
    if (!f) { f = document.createElement("b"); this.flags.appendChild(f); }
    f.className = cls + (keep ? "" : " round");
    f.style.left = posC(c) + "%";
    f.dataset.label = label;
  }
}
