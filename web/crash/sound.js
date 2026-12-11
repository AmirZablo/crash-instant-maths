// Synthesised sounds (no audio files). Every sound follows real progress in the round.
let ctx = null, muted = localStorage.getItem("mc-muted") === "1", crowdGain = null;

function ac() {
  if (!ctx) {
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    // crowd: filtered noise whose level rises with the distance
    const buf = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
    const d = buf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    const src = ctx.createBufferSource(); src.buffer = buf; src.loop = true;
    const f = ctx.createBiquadFilter(); f.type = "bandpass"; f.frequency.value = 900; f.Q.value = 0.6;
    crowdGain = ctx.createGain(); crowdGain.gain.value = 0;
    src.connect(f).connect(crowdGain).connect(ctx.destination); src.start();
  }
  if (ctx.state === "suspended") ctx.resume();
  return ctx;
}

function tone(freq, t0, dur, type = "sine", vol = 0.12) {
  const c = ac(), o = c.createOscillator(), g = c.createGain();
  o.type = type; o.frequency.value = freq;
  g.gain.setValueAtTime(0, c.currentTime + t0);
  g.gain.linearRampToValueAtTime(vol, c.currentTime + t0 + 0.01);
  g.gain.exponentialRampToValueAtTime(0.0001, c.currentTime + t0 + dur);
  o.connect(g).connect(c.destination);
  o.start(c.currentTime + t0); o.stop(c.currentTime + t0 + dur + 0.05);
}

export const sound = {
  get muted() { return muted; },
  toggle() { muted = !muted; localStorage.setItem("mc-muted", muted ? "1" : "0"); if (muted) this.crowd(0); return muted; },
  unlock() { if (!muted) ac(); },
  crowd(level) { if (crowdGain && ctx) crowdGain.gain.setTargetAtTime(muted ? 0 : Math.min(0.06, level), ctx.currentTime, 0.4); },
  start() { if (!muted) tone(660, 0, 0.12, "square", 0.05); },
  stage() { if (!muted) [523, 659, 784].forEach((f, i) => tone(f, i * 0.09, 0.25, "triangle")); },
  km() { if (!muted) [784, 988, 1175, 1568].forEach((f, i) => tone(f, i * 0.11, 0.35, "triangle", 0.1)); },
  cash(tier) { if (!muted) [880, 1320, 1760].slice(0, 1 + tier).forEach((f, i) => tone(f, i * 0.08, 0.3, "sine", 0.14)); },
  crash() { if (!muted) { tone(140, 0, 0.5, "sawtooth", 0.08); tone(90, 0.05, 0.6, "sine", 0.15); } },
  finish() { if (!muted) [523, 659, 784, 1047, 784, 1047].forEach((f, i) => tone(f, i * 0.15, 0.4, "triangle", 0.12)); },
};
