// The cave, drawn on a canvas: the 5x5 floor, the explorer and the effects.
// Every hidden stone is drawn exactly alike (no hints): light, texture and hover are uniform.

const TAU = Math.PI * 2;
const ease = (t) => (t < 0 ? 0 : t > 1 ? 1 : 1 - Math.pow(1 - t, 3));

function rng(seed) {                               // fixed shapes for the rock walls
  let s = seed >>> 0;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
}

export class Scene {
  constructor(canvas) {
    this.c = canvas;
    this.g = canvas.getContext("2d");
    this.m = 3;
    this.stones = Array.from({ length: 25 }, () => ({ s: "hidden", t: 0 }));
    this.hover = -1;
    this.explorer = { mode: "idle", t: 0 };
    this.dust = 0;           // time the reveal started
    this.shake = 0;
    this.flash = 0;
    this.coins = [];
    this.open = false;       // a round is open (stones clickable)
    const r = rng(7);
    this.wallL = Array.from({ length: 14 }, () => r());
    this.wallR = Array.from({ length: 14 }, () => r());
    this.tites = Array.from({ length: 18 }, () => [r(), r(), r()]);
    this.motes = Array.from({ length: 40 }, () => [r(), r(), r()]);
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.resize();
    canvas.addEventListener("mousemove", (e) => { this.hover = this.open ? this.hit(e) : -1; });
    canvas.addEventListener("mouseleave", () => { this.hover = -1; });
    requestAnimationFrame((t) => this.loop(t));
  }

  resize() {
    const dpr = window.devicePixelRatio || 1, r = this.c.getBoundingClientRect();
    this.W = r.width; this.H = r.height;
    this.c.width = Math.round(r.width * dpr); this.c.height = Math.round(r.height * dpr);
    this.g.setTransform(dpr, 0, 0, dpr, 0, 0);
    const S = Math.min(this.H - 74, this.W - 190);
    this.S = S; this.cell = S / 5;
    this.ox = (this.W - S) / 2 + 50; this.oy = 52;
  }

  // ---------------------------------------------------------------- state changes
  newRound(m) {
    this.m = m;
    this.stones.forEach((s) => { s.s = "hidden"; s.t = 0; });
    this.dust = 0; this.coins = []; this.open = true;
    this.explorer = { mode: "descend", t: performance.now() };
  }
  setChamber(m) { if (!this.open) this.m = m; }
  cover() {                             // after the reveal: fresh stones for the next chamber
    const now = performance.now();
    this.stones.forEach((s, i) => { this.stones[i] = { s: "hidden", t: now + 25 * i }; });
    this.dust = 0;
    if (this.explorer.mode === "fall") this.explorer = { mode: "away", t: now };   // the climb ends off screen too
  }
  safe(i) { this.stones[i] = { s: "safe", t: performance.now() }; this.explorer = { mode: "step", t: performance.now() }; }
  trap(i) {
    const now = performance.now();
    this.stones[i] = { s: "trap", t: now };
    this.shake = now; this.flash = now; this.open = false; this.hover = -1;
    this.explorer = { mode: "fall", t: now };
  }
  escape(tier) {
    const now = performance.now();
    this.open = false; this.hover = -1;
    this.explorer = { mode: "climb", t: now };
    const n = 10 + 8 * tier;
    for (let i = 0; i < n; i++) this.coins.push({ x: this.ox - 60, y: this.oy + this.S - 60, vx: (Math.random() - .3) * 3, vy: -2 - Math.random() * 4, t: now });
  }
  reveal(traps, safe) {                  // after the round: the dust settles and the floor is shown
    const now = performance.now();
    this.dust = now;
    for (let i = 0; i < 25; i++) {
      const st = this.stones[i];
      if (st.s === "hidden") this.stones[i] = { s: traps.includes(i) ? "ghost-trap" : "ghost-safe", t: now + 300 };
    }
  }
  hit(e) {
    const r = this.c.getBoundingClientRect();
    const x = e.clientX - r.left - this.ox, y = e.clientY - r.top - this.oy;
    if (x < 0 || y < 0 || x >= this.S || y >= this.S) return -1;
    const i = Math.floor(y / this.cell) * 5 + Math.floor(x / this.cell);
    return this.stones[i].s === "hidden" ? i : -1;
  }

  // ---------------------------------------------------------------- drawing
  loop(now) {
    const g = this.g;
    g.save();
    if (now - this.shake < 350) g.translate((Math.random() - .5) * 8, (Math.random() - .5) * 6);
    this.background(now);
    this.floor(now);
    this.explorerDraw(now);
    this.effects(now);
    g.restore();
    requestAnimationFrame((t) => this.loop(t));
  }

  background(now) {
    const g = this.g, W = this.W, H = this.H, d = (this.m - 1) / 23;
    const top = `hsl(${28 - 14 * d}, ${30 - 10 * d}%, ${12 - 6 * d}%)`, bot = `hsl(${24 - 10 * d}, 25%, ${5 - 2 * d}%)`;
    const bg = g.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, top); bg.addColorStop(1, bot);
    g.fillStyle = bg; g.fillRect(0, 0, W, H);
    // rock walls
    g.fillStyle = "#120d09";
    for (const [side, pts] of [[0, this.wallL], [1, this.wallR]]) {
      g.beginPath();
      const x0 = side ? W : 0, dir = side ? -1 : 1;
      g.moveTo(x0, 0);
      pts.forEach((p, i) => g.lineTo(x0 + dir * (18 + p * 46), (i / (pts.length - 1)) * H));
      g.lineTo(x0, H); g.closePath(); g.fill();
    }
    // stalactites
    g.fillStyle = "#1c150f";
    for (const [a, b, c] of this.tites) {
      const x = a * W, w = 8 + b * 18, h = 14 + c * 40;
      g.beginPath(); g.moveTo(x - w / 2, 0); g.lineTo(x + w / 2, 0); g.lineTo(x + (b - .5) * 4, h); g.closePath(); g.fill();
    }
    // floating dust in the lamp light
    g.fillStyle = "rgba(255,220,170,.18)";
    for (const [a, b, c] of this.motes) {
      const x = (a * W + now * 0.004 * (c + .2)) % W, y = (b * H + Math.sin(now / 1500 + a * 9) * 6);
      g.fillRect(x, y, 1.5, 1.5);
    }
    // labels
    g.fillStyle = "#f2c14e"; g.font = "800 22px 'Barlow Condensed', sans-serif"; g.textAlign = "left";
    g.fillText(this.m === 24 ? "CHAMBER 24 · THE RELIC" : `CHAMBER ${this.m}`, 16, 30);
    g.fillStyle = "#a39584"; g.font = "13px Barlow, sans-serif";
    g.fillText(`${this.m} trap${this.m > 1 ? "s" : ""} · ${25 - this.m} safe stone${25 - this.m > 1 ? "s" : ""}`, 16, 48);
  }

  floor(now) {
    const g = this.g, { ox, oy, S, cell } = this;
    // the slab
    g.fillStyle = "#0b0907";
    g.beginPath(); g.roundRect(ox - 10, oy - 10, S + 20, S + 20, 14); g.fill();
    for (let i = 0; i < 25; i++) {
      const x = ox + (i % 5) * cell, y = oy + Math.floor(i / 5) * cell, st = this.stones[i];
      const p = 4, w = cell - 2 * p;
      if (st.s === "hidden") {
        const a = st.t ? ease((now - st.t) / 350) : 1;      // stones fade back in after a cover
        g.save(); g.globalAlpha = a; this.stone(x + p, y + p, w, i === this.hover); g.restore();
      }
      else {
        // the hole where the stone was
        g.fillStyle = "#1a140f";
        g.beginPath(); g.roundRect(x + p, y + p, w, w, 8); g.fill();
        const a = st.s.startsWith("ghost") ? Math.min(1, Math.max(0, (now - st.t) / 600)) * 0.3 : 1;
        const k = ease((now - st.t) / 280);
        g.save(); g.globalAlpha = a;
        g.translate(x + cell / 2, y + cell / 2);
        if (st.s === "safe" || st.s === "ghost-safe") {
          if (this.m === 24) this.relic(w * 0.36 * (st.s === "safe" ? k : 1), now);
          else this.gem(w * 0.3 * (st.s === "safe" ? k : 1));
        } else this.spikes(w * 0.42, st.s === "trap" ? k : 1);
        g.restore();
        if (st.s === "safe" || st.s === "trap") {           // the stones you stepped on
          g.strokeStyle = st.s === "safe" ? "rgba(127,240,191,.7)" : "rgba(255,122,107,.8)"; g.lineWidth = 2;
          g.beginPath(); g.roundRect(x + p, y + p, w, w, 8); g.stroke();
        }
      }
    }
  }

  stone(x, y, w, hot) {
    const g = this.g;
    const gr = g.createLinearGradient(x, y, x, y + w);
    gr.addColorStop(0, hot ? "#9c8a76" : "#857463"); gr.addColorStop(1, hot ? "#5f5143" : "#4c4034");
    g.fillStyle = gr;
    g.beginPath(); g.roundRect(x, y, w, w, 8); g.fill();
    g.strokeStyle = hot ? "#f2c14e" : "rgba(255,255,255,.08)"; g.lineWidth = hot ? 2 : 1; g.stroke();
    g.strokeStyle = "rgba(0,0,0,.25)"; g.lineWidth = 1;                    // the same crack on every stone
    g.beginPath(); g.moveTo(x + w * .25, y + w * .3); g.lineTo(x + w * .45, y + w * .45); g.lineTo(x + w * .4, y + w * .7); g.stroke();
  }

  gem(r) {
    const g = this.g;
    g.fillStyle = "rgba(56,201,139,.25)";
    g.beginPath(); g.arc(0, 0, r * 1.6, 0, TAU); g.fill();
    const pts = [[0, -r], [r * .8, -r * .25], [r * .5, r], [-r * .5, r], [-r * .8, -r * .25]];
    g.fillStyle = "#2fbf82"; g.beginPath(); pts.forEach(([a, b], i) => (i ? g.lineTo(a, b) : g.moveTo(a, b))); g.closePath(); g.fill();
    g.fillStyle = "#7ff0bf";
    g.beginPath(); g.moveTo(0, -r); g.lineTo(r * .8, -r * .25); g.lineTo(0, -r * .1); g.lineTo(-r * .8, -r * .25); g.closePath(); g.fill();
    g.strokeStyle = "rgba(10,40,25,.6)"; g.lineWidth = 1;
    g.beginPath(); g.moveTo(0, -r * .1); g.lineTo(0, r); g.stroke();
  }

  relic(r, now) {
    const g = this.g;
    const glow = g.createRadialGradient(0, 0, 2, 0, 0, r * 2.4);
    glow.addColorStop(0, `rgba(255,214,102,${.55 + .15 * Math.sin(now / 300)})`); glow.addColorStop(1, "rgba(255,214,102,0)");
    g.fillStyle = glow; g.beginPath(); g.arc(0, 0, r * 2.4, 0, TAU); g.fill();
    g.fillStyle = "#f2c14e";
    g.beginPath(); g.moveTo(-r * .55, r); g.lineTo(r * .55, r); g.lineTo(r * .35, -r * .2); g.lineTo(-r * .35, -r * .2); g.closePath(); g.fill();
    g.beginPath(); g.arc(0, -r * .5, r * .38, 0, TAU); g.fill();
    g.fillStyle = "#8a5a12"; g.fillRect(-r * .2, -r * .58, r * .12, r * .1); g.fillRect(r * .08, -r * .58, r * .12, r * .1);
    g.fillStyle = "#c98f1e"; g.fillRect(-r * .7, r * .85, r * 1.4, r * .2);
  }

  spikes(r, k) {
    const g = this.g;
    g.fillStyle = "rgba(160,30,20,.35)"; g.beginPath(); g.arc(0, 0, r * 1.2, 0, TAU); g.fill();
    g.fillStyle = "#c9c2b8";
    for (let j = -2; j <= 2; j++) {
      const h = r * (1.1 - Math.abs(j) * .18) * k;
      g.beginPath(); g.moveTo(j * r * .38 - r * .16, r * .55); g.lineTo(j * r * .38 + r * .16, r * .55); g.lineTo(j * r * .38, r * .55 - h); g.closePath(); g.fill();
    }
    g.fillStyle = "#3a2a20"; g.fillRect(-r, r * .55, 2 * r, r * .18);
  }

  explorerDraw(now) {
    const g = this.g, e = this.explorer, t = (now - e.t) / 1000;
    let x = this.ox - 72, y = this.oy + this.S - 6, tilt = 0, alpha = 1, rope = false;
    if (e.mode === "descend") { const k = ease(t / 0.8); y = -40 + (y + 40) * k; rope = k < 1; if (k >= 1) e.mode = "idle"; }
    else if (e.mode === "step") { tilt = 0.18 * Math.sin(Math.min(1, t / 0.3) * Math.PI); if (t > 0.3) e.mode = "idle"; }
    else if (e.mode === "fall") { tilt = -0.5 * ease(t / 0.4); y += 10 * ease(t / 0.4); }
    else if (e.mode === "climb") { rope = true; y -= (y + 60) * ease(t / 1.3); }
    else if (e.mode === "idle") y += Math.sin(now / 600) * 1.2;
    else if (e.mode === "away") return;                    // gone until the next descent
    if (rope) {
      g.strokeStyle = "#a07f4c"; g.lineWidth = 3;
      g.beginPath(); g.moveTo(x + 4, 0); g.lineTo(x + 4, y - 58); g.stroke();
    }
    g.save(); g.globalAlpha = alpha; g.translate(x, y); g.rotate(tilt);
    // lamp glow (around the explorer only)
    const lg = g.createRadialGradient(10, -54, 2, 10, -54, 70);
    lg.addColorStop(0, "rgba(255,226,150,.28)"); lg.addColorStop(1, "rgba(255,226,150,0)");
    g.fillStyle = lg; g.beginPath(); g.arc(10, -54, 70, 0, TAU); g.fill();
    // backpack
    g.fillStyle = "#6b4a2b"; g.beginPath(); g.roundRect(-16, -44, 12, 24, 4); g.fill();
    g.fillStyle = "#8a6a3e"; g.beginPath(); g.arc(-10, -46, 6, 0, TAU); g.fill();          // rope coil
    // legs and boots
    g.strokeStyle = "#7d6a48"; g.lineWidth = 6; g.lineCap = "round";
    g.beginPath(); g.moveTo(-3, -18); g.lineTo(-5, -2); g.moveTo(5, -18); g.lineTo(7, -2); g.stroke();
    g.fillStyle = "#2b211a"; g.fillRect(-10, -4, 9, 5); g.fillRect(3, -4, 9, 5);
    // body (jacket) and arms
    g.fillStyle = "#4f6b4a"; g.beginPath(); g.roundRect(-8, -46, 18, 30, 6); g.fill();
    g.strokeStyle = "#4f6b4a"; g.lineWidth = 5;
    g.beginPath(); g.moveTo(8, -40); g.lineTo(16, -28); g.moveTo(-6, -40); g.lineTo(-12, -28); g.stroke();
    g.fillStyle = "#c9925f"; g.beginPath(); g.arc(17, -27, 3, 0, TAU); g.arc(-13, -27, 3, 0, TAU); g.fill();
    // head, helmet and lamp
    g.fillStyle = "#c9925f"; g.beginPath(); g.arc(1, -54, 7, 0, TAU); g.fill();
    g.fillStyle = "#d6b46e"; g.beginPath(); g.arc(1, -57, 8.5, Math.PI, 0); g.fill(); g.fillRect(-9, -58, 20, 3);
    g.fillStyle = "#fff1b8"; g.beginPath(); g.arc(8, -60, 2.6, 0, TAU); g.fill();
    g.fillStyle = "#2b211a"; g.fillRect(3, -55, 2, 2);
    g.restore();
    if (e.mode === "fall" && t < 1.5) {
      g.fillStyle = "#ff7a6b"; g.font = "800 26px 'Barlow Condensed'"; g.fillText("!", x + 10, y - 74);
    }
  }

  effects(now) {
    const g = this.g;
    if (now - this.flash < 400) { g.fillStyle = `rgba(200,30,20,${.35 * (1 - (now - this.flash) / 400)})`; g.fillRect(0, 0, this.W, this.H); }
    if (this.dust) {                                        // the dust settles over the floor
      const k = (now - this.dust) / 1400;
      if (k < 1) {
        g.fillStyle = `rgba(160,140,118,${.22 * (1 - k)})`;
        for (let i = 0; i < 140; i++) {
          const a = (i * 97.3) % 1, b = (i * 61.7) % 1;
          g.beginPath(); g.arc(this.ox + ((i * 37) % 100) / 100 * this.S, this.oy + ((i * 53) % 100) / 100 * this.S + k * 24 * b, 2 + 4 * a, 0, TAU); g.fill();
        }
      }
    }
    this.coins = this.coins.filter((c) => now - c.t < 1600);
    g.fillStyle = "#f2c14e";
    for (const c of this.coins) {
      const t = (now - c.t) / 16;
      g.beginPath(); g.arc(c.x + c.vx * t, c.y + c.vy * t + 0.05 * t * t, 3.5, 0, TAU); g.fill();
    }
  }
}
