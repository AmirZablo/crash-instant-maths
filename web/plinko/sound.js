// Synthesised sounds (no audio files), in the style of crash's and Mines' modules.
let ctx = null, muted = localStorage.getItem("hp-muted") === "1";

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
  toggle() { muted = !muted; localStorage.setItem("hp-muted", muted ? "1" : "0"); return muted; },
  unlock() { if (!muted) ac(); },
  drop() { if (!muted) tone(520, 0, 0.12, "sine", 0.05, 380); },
  peg(i, n) { if (!muted) tone(900 + 500 * (i / n), 0, 0.05, "sine", 0.025); },
  land(tier) {                       // 0: below the bet, 1: back or more, 2+: big
    if (muted) return;
    if (tier === 0) { tone(300, 0, 0.18, "triangle", 0.05, 220); return; }
    [659, 784, 988, 1319].slice(0, 1 + tier).forEach((f, i) => tone(f, i * 0.07, 0.28, "triangle", 0.09));
  },
  honey() { if (!muted) { noise(0, 0.3, 900, 0.05); tone(392, 0.05, 0.6, "sine", 0.07, 523); } },
  fanfare() { if (!muted) [523, 659, 784, 1047, 784, 1047, 1319].forEach((f, i) => tone(f, i * 0.14, 0.45, "triangle", 0.12)); },
};
