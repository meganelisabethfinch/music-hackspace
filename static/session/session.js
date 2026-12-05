// /session page: a scrolling playback timeline, live metric dials, and the stream that feeds the metrics.

const config = JSON.parse(document.getElementById("session-config").textContent);
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const formatTime = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

// ---------------------------------------------------------------------------------------------------------
// Timeline: the playhead stays in the centre and the waveform scrolls past it. Nothing assumes the audio has
// an end, so the same view works for streamed audio. Click to jump, drag to scrub.
// ---------------------------------------------------------------------------------------------------------
class Timeline {
  constructor(canvas, { secondsVisible = 20 } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.secondsVisible = secondsVisible;
    this.time = 0;
    this.waveform = null;   // { start, per_second, peaks }
    this.sections = [];     // [{ start, end, label }]
    this.onSeek = () => {};
    this.colors = {
      past: css("--color-accent"), future: css("--color-line-strong"), ink: css("--color-ink"),
      muted: css("--color-muted"), line: css("--color-line"), band: css("--color-panel-2"),
    };
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.bindPointer();
  }

  setWaveform(waveform) { this.waveform = waveform; }
  setSections(sections) { this.sections = sections; }
  setTime(time) { this.time = time; this.draw(); }

  get pxPerSecond() { return this.width / this.secondsVisible; }
  timeAt(x) { return this.time + (x - this.width / 2) / this.pxPerSecond; }
  xAt(t) { return this.width / 2 + (t - this.time) * this.pxPerSecond; }

  resize() {
    const dpr = window.devicePixelRatio || 1;
    this.width = this.canvas.clientWidth;
    this.height = this.canvas.clientHeight;
    this.canvas.width = this.width * dpr;
    this.canvas.height = this.height * dpr;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.draw();
  }

  bindPointer() {
    let drag = null;
    this.canvas.addEventListener("pointerdown", e => {
      this.canvas.setPointerCapture(e.pointerId);
      drag = { x: e.offsetX, time: this.time, moved: false };
    });
    this.canvas.addEventListener("pointermove", e => {
      if (!drag) return;
      if (Math.abs(e.offsetX - drag.x) > 3) drag.moved = true;
      if (drag.moved) this.onSeek(Math.max(0, drag.time - (e.offsetX - drag.x) / this.pxPerSecond));
    });
    this.canvas.addEventListener("pointerup", e => {
      if (drag && !drag.moved) this.onSeek(Math.max(0, this.timeAt(e.offsetX)));
      drag = null;
    });
  }

  peakAt(t0, t1) {
    const w = this.waveform;
    if (!w) return 0;
    const a = Math.floor((t0 - w.start) * w.per_second), b = Math.ceil((t1 - w.start) * w.per_second);
    let peak = 0;
    for (let i = Math.max(0, a); i < Math.min(w.peaks.length, b); i++) peak = Math.max(peak, w.peaks[i]);
    return peak;
  }

  draw() {
    const { ctx, width: w, height: h, colors } = this;
    if (!w) return;
    ctx.clearRect(0, 0, w, h);
    const mid = h / 2 - 8;

    // Sections: shaded bands with a label.
    ctx.font = `11px ${css("--font-mono")}`;
    this.sections.forEach((s, i) => {
      const x0 = this.xAt(s.start), x1 = this.xAt(s.end);
      if (x1 < 0 || x0 > w) return;
      if (i % 2 === 0) { ctx.fillStyle = colors.band; ctx.fillRect(x0, 0, x1 - x0, h); }
      ctx.fillStyle = colors.muted;
      ctx.fillText(s.label ?? "", Math.max(x0, 0) + 6, 14);
    });

    // Waveform: mirrored bars, played part in the accent colour.
    const bar = 2, gap = 1, dt = (bar + gap) / this.pxPerSecond;
    for (let x = 0; x < w; x += bar + gap) {
      const t = this.timeAt(x);
      if (t < 0) continue;
      const amp = this.peakAt(t, t + dt) * (mid - 12);
      ctx.fillStyle = t < this.time ? colors.past : colors.future;
      ctx.fillRect(x, mid - amp, bar, Math.max(1, amp * 2));
    }

    // Time ruler: a tick and label every 5 s.
    ctx.fillStyle = colors.muted;
    ctx.strokeStyle = colors.line;
    const first = Math.max(0, Math.ceil(this.timeAt(0) / 5) * 5);
    for (let t = first; t <= this.timeAt(w); t += 5) {
      const x = this.xAt(t);
      ctx.beginPath(); ctx.moveTo(x, h - 22); ctx.lineTo(x, h - 16); ctx.stroke();
      ctx.fillText(formatTime(t), x - 12, h - 4);
    }

    // Playhead.
    ctx.fillStyle = colors.ink;
    ctx.fillRect(w / 2 - 1, 0, 2, h - 24);
  }
}

// ---------------------------------------------------------------------------------------------------------
// Dials: a semicircle that fills with the accent colour up to the metric's live value.
// ---------------------------------------------------------------------------------------------------------
class Dial {
  static RADIUS = 50;

  constructor(parent, { label, range }) {
    this.range = range;
    this.length = Math.PI * Dial.RADIUS;
    const arc = `M 10 60 A ${Dial.RADIUS} ${Dial.RADIUS} 0 0 1 110 60`;
    const el = document.createElement("div");
    el.className = "dial";
    el.innerHTML = `
      <div class="dial-label"></div>
      <svg viewBox="0 0 120 76" role="img">
        <path class="dial-track" d="${arc}" fill="none" stroke-width="10"/>
        <path class="dial-fill" d="${arc}" fill="none" stroke-width="10"
              stroke-dasharray="${this.length}" stroke-dashoffset="${this.length}"/>
        <text class="dial-value" x="60" y="56" text-anchor="middle">–</text>
        <text class="dial-range" x="10" y="73" text-anchor="middle">${range[0]}</text>
        <text class="dial-range" x="110" y="73" text-anchor="middle">${range[1]}</text>
      </svg>`;
    el.querySelector(".dial-label").textContent = label;
    this.fill = el.querySelector(".dial-fill");
    this.text = el.querySelector(".dial-value");
    parent.appendChild(el);
  }

  set(value) {
    if (value == null) {
      this.fill.setAttribute("stroke-dashoffset", this.length);
      this.text.textContent = "–";
      return;
    }
    const [lo, hi] = this.range;
    const frac = Math.min(1, Math.max(0, (value - lo) / (hi - lo)));
    this.fill.setAttribute("stroke-dashoffset", this.length * (1 - frac));
    this.text.textContent = value.toFixed(2);
  }
}

// ---------------------------------------------------------------------------------------------------------
// Metrics stream: sends the audio of a source node to the server in chunks, tagged with the backing-track
// playback position, and returns the metric values. The source node is independent of what is played:
// for now it is the playback element, later it can be a microphone (MediaStreamAudioSourceNode).
// ---------------------------------------------------------------------------------------------------------
class MetricsStream {
  constructor({ chunkSeconds = 0.1, onValues }) {
    this.chunkSeconds = chunkSeconds;
    this.onValues = onValues;
    this.blocks = [];
    this.inFlight = false;
  }

  async connect(audioContext, sourceNode, { getPosition, isActive, backing, instrument }) {
    this.getPosition = getPosition;
    this.isActive = isActive;
    const response = await fetch("/api/metrics/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sample_rate: audioContext.sampleRate, backing, instrument }),
    });
    const { id } = await response.json();
    this.url = `/api/metrics/sessions/${id}/audio`;
    this.chunkSamples = Math.round(this.chunkSeconds * audioContext.sampleRate);

    await audioContext.audioWorklet.addModule(config.workletUrl);
    const capture = new AudioWorkletNode(audioContext, "capture");
    capture.port.onmessage = e => this.add(e.data);
    const mute = new GainNode(audioContext, { gain: 0 });  // keeps the capture node running
    sourceNode.connect(capture).connect(mute).connect(audioContext.destination);
  }

  add(block) {
    if (!this.isActive()) return;
    this.blocks.push(block);
    if (!this.inFlight && this.blocks.reduce((n, b) => n + b.length, 0) >= this.chunkSamples) this.send();
  }

  async send() {
    const total = this.blocks.reduce((n, b) => n + b.length, 0);
    const chunk = new Float32Array(total);
    let offset = 0;
    for (const b of this.blocks) { chunk.set(b, offset); offset += b.length; }
    this.blocks = [];
    this.inFlight = true;
    try {
      const response = await fetch(`${this.url}?t=${this.getPosition()}`, { method: "POST", body: chunk.buffer });
      if (response.ok) this.onValues(await response.json());
    } finally {
      this.inFlight = false;
    }
  }
}

// ---------------------------------------------------------------------------------------------------------
// Backing track: given by the server (?file=), or generated from the prompt START sent (?prompt=).
// ---------------------------------------------------------------------------------------------------------
const statusEl = document.getElementById("status");
function showStatus(text, { error = false, html = false } = {}) {
  statusEl.hidden = !text;
  statusEl.classList.toggle("error", error);
  if (html) statusEl.innerHTML = text; else statusEl.textContent = text;
}

// One request with a ticking "Generating…" status. Returns the JSON body, or null after showing the error.
async function requestTrack(url, body, label) {
  const started = Date.now();
  const tick = () => showStatus(`${label}… ${Math.round((Date.now() - started) / 1000)} s`);
  tick();
  const timer = setInterval(tick, 1000);
  try {
    const response = await fetch(url, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `request failed (${response.status})`);
    showStatus("");
    return data;
  } catch (e) {
    showStatus(`Could not generate the backing track: ${e.message}`, { error: true });
    return null;
  } finally {
    clearInterval(timer);
  }
}

// A line saying which loop was generated, from POST /api/loops's response (hover for the prompt).
function describeLoop(d) {
  const el = document.getElementById("loop-info");
  const who = [config.loop.artists, config.loop.genres].filter(Boolean).join(", ") || "no artist or genre";
  const s = [who, d.instrument || "any instrument", d.key, `${d.bpm} BPM`, `${d.bars} bars (${d.seconds.toFixed(1)} s)`,
    d.trading_bars ? `call and response, trading ${d.trading_bars}s (${d.call_regions.length} calls)` : "play along",
    `${d.backend} model`, `seed ${d.seed}`, ...d.warnings.map(w => `⚠ ${w}`)];
  el.textContent = `Generated loop ${d.id} · ${s.join(" · ")}`;
  el.title = d.prompts.backing;
  el.hidden = false;
}

async function loadTrack() {
  if (config.track) return config.track;
  if (config.loop) {
    const d = await requestTrack("/api/loops", config.loop, "Generating your loop");
    if (!d) return null;
    audio.loop = true;  // a generated loop repeats seamlessly
    timeline.setSections([...d.call_regions.map(r => ({ ...r, label: `call ${r.variation + 1}` })),
                          ...d.gap_regions.map(r => ({ ...r, label: "you" }))]);
    describeLoop(d);
    return d;
  }
  const gen = config.generate;
  if (!gen) {
    showStatus('No backing track yet. <a href="/start">Start a session</a> to generate one.', { html: true });
    return null;
  }
  const capped = gen.requested > gen.duration
    ? ` (${formatTime(gen.duration)}, the longest this model makes; you asked for ${formatTime(gen.requested)})` : "";
  const started = Date.now();
  const tick = () => showStatus(`Generating your backing track${capped}… ${Math.round((Date.now() - started) / 1000)} s`);
  tick();
  const timer = setInterval(tick, 1000);
  try {
    const response = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: gen.prompt, duration: gen.duration }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `request failed (${response.status})`);
    showStatus("");
    return data;
  } catch (e) {
    showStatus(`Could not generate the backing track: ${e.message}`, { error: true });
    return null;
  } finally {
    clearInterval(timer);
  }
}

// ---------------------------------------------------------------------------------------------------------
// Wiring
// ---------------------------------------------------------------------------------------------------------
const audio = new Audio();
audio.preload = "auto";
const timeline = new Timeline(document.getElementById("timeline"));
const playButton = document.getElementById("play");
const clock = document.getElementById("clock");
const dials = Object.fromEntries(config.metrics.map(m => [m.name, new Dial(document.getElementById("dials"), m)]));
let track = null;

loadTrack().then(t => {
  if (!t) return;
  track = t;
  audio.src = t.audioUrl;
  playButton.disabled = false;
  fetch(t.waveformUrl).then(r => r.json()).then(w => timeline.setWaveform(w));
});

timeline.onSeek = t => {
  audio.currentTime = Math.min(t, audio.duration || t);
  timeline.setTime(audio.currentTime);
};

let audioContext = null;
function startAudioGraph() {
  audioContext = new AudioContext();
  const playback = audioContext.createMediaElementSource(audio);
  playback.connect(audioContext.destination);

  // Not awaited: playback starts at once; metrics start once the server session is ready.
  const stream = new MetricsStream({ onValues: values => { for (const [name, v] of Object.entries(values)) dials[name]?.set(v); } });
  stream.connect(audioContext, playback, {
    getPosition: () => audio.currentTime,
    isActive: () => !audio.paused,
    backing: track.file,
    instrument: config.instrument,
  });
}

async function togglePlay() {
  if (!track) return;
  if (!audioContext) startAudioGraph();
  await audioContext.resume();
  if (audio.paused) await audio.play(); else audio.pause();
}
playButton.addEventListener("click", togglePlay);
document.addEventListener("keydown", e => {
  if (e.code === "Space" && e.target === document.body) { e.preventDefault(); togglePlay(); }
});
audio.addEventListener("play", () => { playButton.textContent = "Pause"; playButton.ariaLabel = "Pause"; });
audio.addEventListener("pause", () => { playButton.textContent = "Play"; playButton.ariaLabel = "Play"; });

(function frame() {
  timeline.setTime(audio.currentTime);
  clock.textContent = `${formatTime(audio.currentTime)} / ${formatTime(audio.duration || 0)}`;
  requestAnimationFrame(frame);
})();
