// Synthesised sounds (no audio files), in the style of crash's module.
let ctx = null, muted = localStorage.getItem("rm-muted") === "1";

function ac() {
  if (!ctx) ctx = new (window.AudioContext || window.webkitAudioContext)();
  if (ctx.state === "suspended") ctx.resume();
  return ctx;
}

function tone(freq, t0, dur, type = "sine", vol = 0.12, glide = 0) {
  const c = ac(), o = c.createOscillator(), g = c.createGain();
  o.type = type; o.frequency.setValueAtTime(freq, c.currentTime + t0);
  if (glide) o.frequency.exponentialRampToValueAtTime(glide, c.currentTime + t0 + dur);
  g.gain.setValueAtTime(0, c.currentTime + t0);
  g.gain.linearRampToValueAtTime(vol, c.currentTime + t0 + 0.01);
  g.gain.exponentialRampToValueAtTime(0.0001, c.currentTime + t0 + dur);
  o.connect(g).connect(c.destination);
  o.start(c.currentTime + t0); o.stop(c.currentTime + t0 + dur + 0.05);
}

function noise(t0, dur, freq, vol = 0.1) {
  const c = ac(), n = Math.floor(c.sampleRate * dur), buf = c.createBuffer(1, n, c.sampleRate), d = buf.getChannelData(0);
  for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / n);
  const src = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
  src.buffer = buf; f.type = "bandpass"; f.frequency.value = freq; g.gain.value = vol;
  src.connect(f).connect(g).connect(c.destination); src.start(c.currentTime + t0);
}

export const sound = {
  get muted() { return muted; },
  toggle() { muted = !muted; localStorage.setItem("rm-muted", muted ? "1" : "0"); return muted; },
  unlock() { if (!muted) ac(); },
  descend() { if (!muted) { noise(0, 0.5, 600, 0.06); tone(220, 0.1, 0.3, "triangle", 0.06, 160); } },
  step(k) { if (!muted) { noise(0, 0.08, 300, 0.12); tone(660 * Math.pow(1.06, k), 0.06, 0.22, "sine", 0.1); } },
  trap() { if (!muted) { noise(0, 0.35, 1800, 0.18); tone(160, 0, 0.5, "sawtooth", 0.08, 60); } },
  escape(tier) { if (!muted) [784, 988, 1175, 1568].slice(0, 2 + tier).forEach((f, i) => tone(f, i * 0.08, 0.3, "triangle", 0.11)); },
  page() { if (!muted) { noise(0, 0.25, 4000, 0.05); tone(1047, 0.1, 0.4, "sine", 0.08); } },
  relic() { if (!muted) [392, 494, 587, 784].forEach((f, i) => tone(f, i * 0.12, 1.0, "sine", 0.09)); },
  fanfare() { if (!muted) [523, 659, 784, 1047, 784, 1047, 1319].forEach((f, i) => tone(f, i * 0.14, 0.45, "triangle", 0.12)); },
};
