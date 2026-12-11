// The honeycomb board: hexagonal comb cells as pegs, honey drops as balls, jars as buckets.
//
// The scene never decides anything: each ball follows the path bits the engine drew before the
// drop (row i: 0 = left, 1 = right), so the animation is the provably fair path itself.
const JAR_COLOUR = { royal: "#b98cff", gold: "#f5b82e", wildflower: "#e0904a" };

export class Scene {
  constructor(canvas) {
    this.c = canvas;
    this.g = canvas.getContext("2d");
    this.n = 8; this.m = []; this.jar = [];
    this.balls = []; this.hits = new Map(); this.pulse = new Map();
    this.running = false;
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.resize();
  }

  resize() {
    const r = this.c.getBoundingClientRect(), d = window.devicePixelRatio || 1;
    this.W = r.width; this.H = r.height;
    this.c.width = Math.round(r.width * d); this.c.height = Math.round(r.height * d);
    this.g.setTransform(d, 0, 0, d, 0, 0);
    this.layout(); this.bg = null; this.draw();
  }

  setBoard(n, multipliers, jars) {
    this.n = n; this.m = multipliers; this.jar = jars;
    this.layout(); this.draw();
  }

  layout() {
    const n = this.n, top = 34, band = 46;
    this.dy = (this.H - top - band - 22) / n;
    this.dx = Math.min((this.W * 0.95) / (n + 2), this.dy * 1.8);
    this.cx = this.W / 2; this.top = top;
    this.pegR = Math.max(3.5, this.dx * 0.17);
    this.ballR = Math.max(4.5, Math.min(9, this.dx * 0.2));
    this.binY = top + n * this.dy + 8;
  }

  peg(i, j) { return { x: this.cx + (j - i / 2) * this.dx, y: this.top + i * this.dy }; }
  bucketX(k) { return this.cx + (k - this.n / 2) * this.dx; }
  bucketPos(k) { return { x: this.bucketX(k), y: this.binY }; }
  get airborne() { return this.balls.length; }

  // ---------------------------------------------------------------- a ball
  drop(bits, { onPeg, onLand, speed = 1 } = {}) {
    const n = bits.length;
    if (n !== this.n) return;
    const pts = [{ x: this.cx, y: this.top - this.dy * 0.9 }];
    let r = 0;
    for (let i = 0; i < n; i++) {
      const p = this.peg(i, r);
      pts.push({ x: p.x, y: p.y - this.pegR - this.ballR, row: i, j: r });
      r += bits[i];
    }
    pts.push({ x: this.bucketX(r), y: this.binY + 14, bucket: r });
    this.balls.push({ pts, seg: 0, t0: performance.now(), segMs: (2300 / (n + 1)) / speed, onPeg, onLand, trail: [] });
    this.start();
  }

  start() {
    if (this.running) return;
    this.running = true;
    const tick = (now) => {
      this.step(now); this.draw(now);
      if (this.balls.length || this.hits.size || this.pulse.size) requestAnimationFrame(tick);
      else { this.running = false; this.draw(); }
    };
    requestAnimationFrame(tick);
  }

  step(now) {
    for (const b of [...this.balls]) {
      while (now - b.t0 >= b.segMs) {
        b.t0 += b.segMs; b.seg++;
        const p = b.pts[b.seg];
        if (p.row !== undefined) { this.hits.set(`${p.row}:${p.j}`, now); b.onPeg?.(p.row, this.n); }
        if (b.seg >= b.pts.length - 1) {
          this.balls.splice(this.balls.indexOf(b), 1);
          this.pulse.set(p.bucket, now);
          b.onLand?.(p.bucket);
          break;
        }
      }
    }
    for (const [k, t] of this.hits) if (now - t > 260) this.hits.delete(k);
    for (const [k, t] of this.pulse) if (now - t > 700) this.pulse.delete(k);
  }

  ballAt(b, now) {
    const a = b.pts[b.seg], z = b.pts[b.seg + 1], t = Math.min(1, (now - b.t0) / b.segMs);
    const ex = 1 - Math.pow(1 - t, 2);                         // ease out sideways
    const lift = b.seg === 0 ? 0 : 0.32 * this.dy * Math.sin(Math.PI * t) * (1 - t);   // small bounce off the cell
    return { x: a.x + (z.x - a.x) * ex, y: a.y + (z.y - a.y) * t * t - lift };
  }

  // ---------------------------------------------------------------- drawing
  background() {
    const cv = document.createElement("canvas"), d = window.devicePixelRatio || 1;
    cv.width = this.c.width; cv.height = this.c.height;
    const g = cv.getContext("2d"); g.setTransform(d, 0, 0, d, 0, 0);
    const grad = g.createRadialGradient(this.W / 2, 0, 20, this.W / 2, this.H * 0.4, this.H);
    grad.addColorStop(0, "#3a2709"); grad.addColorStop(1, "#120c04");
    g.fillStyle = grad; g.fillRect(0, 0, this.W, this.H);
    g.strokeStyle = "rgba(245,184,46,.05)"; g.lineWidth = 1;          // faint comb behind the board
    const s = 18, h = s * Math.sqrt(3);
    for (let y = -h, row = 0; y < this.H + h; y += h / 2, row++)
      for (let x = (row % 2) * s * 1.5; x < this.W + 2 * s; x += 3 * s) hex(g, x, y, s * 0.98);
    g.stroke();
    return cv;
  }

  draw(now = performance.now()) {
    const g = this.g;
    if (!this.bg) this.bg = this.background();
    g.setTransform(1, 0, 0, 1, 0, 0); g.drawImage(this.bg, 0, 0);
    const d = window.devicePixelRatio || 1; g.setTransform(d, 0, 0, d, 0, 0);
    // comb cells (pegs): row i has i + 3 cells, the outer ones are never reached
    for (let i = 0; i < this.n; i++)
      for (let j = -1; j <= i + 1; j++) {
        const p = this.peg(i, j), hit = this.hits.get(`${i}:${j}`);
        const f = hit ? 1 - (now - hit) / 260 : 0;
        g.beginPath(); hex(g, p.x, p.y, this.pegR * (1 + 0.35 * f));
        g.fillStyle = f ? `rgba(255,${200 + 40 * f},${110 + 100 * f},1)` : "#d9a441";
        g.fill();
        g.lineWidth = 1; g.strokeStyle = "rgba(90,55,10,.9)"; g.stroke();
      }
    // jars (buckets)
    const w = this.dx * 0.9, hgt = 30;
    g.textAlign = "center"; g.textBaseline = "middle";
    for (let k = 0; k <= this.n; k++) {
      const x = this.bucketX(k), p = this.pulse.get(k), f = p ? 1 - (now - p) / 700 : 0;
      const y = this.binY + 6 * f, col = JAR_COLOUR[this.jar[k]] || "#e0904a";
      g.save(); g.translate(x, y + hgt / 2); g.scale(1 + 0.12 * f, 1 + 0.12 * f);
      round(g, -w / 2, -hgt / 2, w, hgt, 6);
      g.fillStyle = col; g.globalAlpha = 0.25 + 0.75 * Math.max(f, 0.75); g.fill(); g.globalAlpha = 1;
      if (f) { g.shadowColor = col; g.shadowBlur = 18 * f; g.fill(); g.shadowBlur = 0; }
      const m = this.m[k];
      g.fillStyle = "#1b1006";
      g.font = `700 ${Math.max(9, Math.min(14, w * (m >= 10000 ? 0.26 : m >= 1000 ? 0.3 : 0.34)))}px "Barlow Condensed", sans-serif`;
      g.fillText(m !== undefined ? label(m) : "", 0, 1);
      g.restore();
    }
    // honey drops
    for (const b of this.balls) {
      const p = this.ballAt(b, now);
      b.trail.push(p); if (b.trail.length > 7) b.trail.shift();
      b.trail.forEach((q, i) => {
        g.beginPath(); g.arc(q.x, q.y, this.ballR * (0.35 + 0.08 * i), 0, 2 * Math.PI);
        g.fillStyle = `rgba(245,184,46,${0.04 * i})`; g.fill();
      });
      const rg = g.createRadialGradient(p.x - this.ballR * 0.35, p.y - this.ballR * 0.4, 1, p.x, p.y, this.ballR);
      rg.addColorStop(0, "#fff6cf"); rg.addColorStop(0.35, "#ffc93c"); rg.addColorStop(1, "#c77a07");
      g.beginPath(); g.arc(p.x, p.y, this.ballR, 0, 2 * Math.PI); g.fillStyle = rg; g.fill();
    }
  }
}

function hex(g, x, y, r) {
  for (let i = 0; i < 6; i++) {
    const a = Math.PI / 6 + (i * Math.PI) / 3;
    i ? g.lineTo(x + r * Math.cos(a), y + r * Math.sin(a)) : g.moveTo(x + r * Math.cos(a), y + r * Math.sin(a));
  }
  g.closePath();
}

function round(g, x, y, w, h, r) {
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}

export function label(m) {                     // multiplier cents -> as printed on a jar
  const x = m / 100;
  if (x >= 1000) return (x / 1000).toLocaleString("en-GB", { maximumFractionDigits: 2 }) + "k";
  if (x >= 100) return x.toFixed(0);
  if (x >= 10) return x.toLocaleString("en-GB", { maximumFractionDigits: 1 });
  return x.toLocaleString("en-GB", { minimumFractionDigits: x < 1 ? 2 : 1, maximumFractionDigits: 2 });
}
