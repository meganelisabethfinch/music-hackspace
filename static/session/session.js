// /session page: a scrolling playback timeline of the backing track, and a live waveform of the microphone.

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
    this.sections = [];     // chord regions: [{ start, end, label }]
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
    const top = this.sections.length ? 26 : 0;  // room for the chord labels
    const mid = top + (h - 24 - top) / 2;

    // Chord regions: alternate regions shaded, a line at each change, and the chord name (clipped to the
    // region, so short chords don't overlap their neighbours).
    this.sections.forEach((s, i) => {
      const x0 = this.xAt(s.start), x1 = this.xAt(s.end);
      if (x1 < 0 || x0 > w) return;
      if (i % 2 === 0) { ctx.fillStyle = colors.band; ctx.fillRect(x0, 0, x1 - x0, h - 24); }
      ctx.fillStyle = colors.line;
      ctx.fillRect(x0, 0, 1, h - 24);
      ctx.save();
      ctx.beginPath(); ctx.rect(x0, 0, x1 - x0, h); ctx.clip();
      const tx = Math.max(x0, 0) + 6;
      ctx.fillStyle = colors.ink;
      ctx.font = `600 13px ${css("--font-sans")}`;
      ctx.fillText(s.label, tx, 18);
      ctx.restore();
    });
    ctx.font = `11px ${css("--font-mono")}`;

    // Waveform: mirrored bars, played part in the accent colour.
    const bar = 2, gap = 1, dt = (bar + gap) / this.pxPerSecond;
    for (let x = 0; x < w; x += bar + gap) {
      const t = this.timeAt(x);
      if (t < 0) continue;
      const amp = this.peakAt(t, t + dt) * ((h - 24 - top) / 2 - 6);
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
// Mic scope: a scrolling waveform of the microphone (peak level per animation frame, on a dB scale so quiet
// playing is still visible), newest at the right. Shows the player that the mic hears them. Its clock only
// runs while a mic is connected, so it freezes when the mic stops and carries on from there when it restarts.
// ---------------------------------------------------------------------------------------------------------
class MicScope {
  constructor(canvas, hint, { seconds = 6, floorDb = -60 } = {}) {
    this.canvas = canvas;
    this.hint = hint;
    this.ctx = canvas.getContext("2d");
    this.seconds = seconds;
    this.floorDb = floorDb;
    this.peaks = [];  // [{ time (scope clock, ms), level 0..1 }]
    this.clock = 0;
    this.lastNow = null;
    this.colors = { live: css("--color-accent"), line: css("--color-line-strong") };
    new ResizeObserver(() => this.resize()).observe(canvas);
  }

  connect(audioContext, source) {
    this.analyser = new AnalyserNode(audioContext, { fftSize: 2048 });
    this.samples = new Float32Array(this.analyser.fftSize);
    // Through a silent gain to the output, so the browser keeps processing the analyser.
    source.connect(this.analyser).connect(new GainNode(audioContext, { gain: 0 })).connect(audioContext.destination);
    this.hint.hidden = true;
  }

  disconnect() {
    this.analyser?.disconnect();
    this.analyser = null;
  }

  resize() {
    const dpr = window.devicePixelRatio || 1;
    this.width = this.canvas.clientWidth;
    this.height = this.canvas.clientHeight;
    this.canvas.width = this.width * dpr;
    this.canvas.height = this.height * dpr;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  update(now) {
    if (this.analyser && this.lastNow !== null) this.clock += now - this.lastNow;
    this.lastNow = now;
    if (this.analyser) {
      this.analyser.getFloatTimeDomainData(this.samples);
      let peak = 0;
      for (const x of this.samples) peak = Math.max(peak, Math.abs(x));
      const db = 20 * Math.log10(peak || 1e-9);
      this.peaks.push({ time: this.clock, level: Math.min(1, Math.max(0, 1 - db / this.floorDb)) });
      while (this.peaks.length && this.peaks[0].time < this.clock - this.seconds * 1000) this.peaks.shift();
    }
    this.draw(this.clock);
  }

  draw(now) {
    const { ctx, width: w, height: h } = this;
    if (!w) return;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = this.colors.line;
    ctx.fillRect(0, h / 2 - 0.5, w, 1);
    ctx.fillStyle = this.colors.live;
    const pxPerMs = w / (this.seconds * 1000);
    for (const { time, level } of this.peaks) {
      const x = w - (now - time) * pxPerMs;
      const amp = level * (h / 2 - 4);
      ctx.fillRect(x, h / 2 - amp, 2, Math.max(1, amp * 2));
    }
  }
}

// ---------------------------------------------------------------------------------------------------------
// Backing track: given by the server (?file=), or generated from the prompt START sent (?prompt=).
// Only START triggers a generation: the first load tags it with a take id in the URL, and once the track is
// ready the URL points at the file. Reloading then reuses that track (or waits for it, if still generating).
// ---------------------------------------------------------------------------------------------------------
function setUrlParams(changes) {
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries(changes)) {
    if (value == null) url.searchParams.delete(key); else url.searchParams.set(key, value);
  }
  history.replaceState(null, "", url);
}

const statusEl = document.getElementById("status");
function showStatus(text, { error = false, html = false } = {}) {
  statusEl.hidden = !text;
  statusEl.classList.toggle("error", error);
  if (html) statusEl.innerHTML = text; else statusEl.textContent = text;
}

// Spinner and running timer over the timeline, from START until the track and its analysis are ready.
const loading = {
  el: document.getElementById("loading"),
  title: document.getElementById("loading-title"),
  timer: document.getElementById("loading-timer"),
  note: document.getElementById("loading-note"),
  show(title, note = "") {
    this.title.textContent = title;
    this.note.textContent = note;
    if (this.interval) return;  // keep counting from the first show
    this.started = Date.now();
    const tick = () => { this.timer.textContent = `${Math.floor((Date.now() - this.started) / 1000)} s`; };
    tick();
    this.interval = setInterval(tick, 250);
    this.el.hidden = false;
  },
  hide() {
    clearInterval(this.interval);
    this.interval = null;
    this.el.hidden = true;
  },
};

// A line saying which loop was generated, from POST /api/loops's response (hover for the prompt).
function describeLoop(d) {
  const el = document.getElementById("loop-info");
  const who = [config.loop.artists, config.loop.genres].filter(Boolean).join(", ") || "no artist or genre";
  const s = [who, d.instrument || "any instrument", d.key, `${d.bpm} BPM`, `${d.bars} bars (${d.seconds.toFixed(1)} s)`,
    d.trading_bars ? `call and response, trading ${d.trading_bars} bars (${d.call_regions.length} calls)` : "play along",
    `${d.backend} model`, `seed ${d.seed}`, ...d.warnings.map(w => `⚠ ${w}`)];
  el.textContent = `Generated loop ${d.id} · ${s.join(" · ")}`;
  el.title = d.prompts.backing;
  el.hidden = false;
}

// START's settings (mode=play|call): one seamless loop from /api/loops, played on repeat, with the call and
// "you" bars marked on the timeline.
async function loadLoop() {
  loading.show(config.loop.mode === "call" ? "Generating your loop and calls" : "Generating your loop",
               "The first loop also loads the model.");
  try {
    const response = await fetch("/api/loops", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(config.loop),
    });
    const d = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(d.error || `request failed (${response.status})`);
    audio.loop = true;
    timeline.setSections([...d.call_regions.map(r => ({ ...r, label: `call ${r.variation + 1}` })),
                          ...d.gap_regions.map(r => ({ ...r, label: "you" }))]);
    describeLoop(d);
    return d;
  } catch (e) {
    loading.hide();
    showStatus(`Could not generate the loop: ${e.message}`, { error: true });
    return null;
  }
}

async function loadTrack() {
  if (config.track) return config.track;
  if (config.loop) return loadLoop();
  const gen = config.generate;
  if (!gen) {
    showStatus('No backing track yet. <a href="/start">Start a session</a> to generate one.', { html: true });
    return null;
  }
  const take = new URL(window.location.href).searchParams.get("take") || Math.random().toString(36).slice(2, 10);
  setUrlParams({ take });
  const capped = gen.requested > gen.duration
    ? `${formatTime(gen.duration)} long, the longest this model makes (you asked for ${formatTime(gen.requested)}).` : "";
  loading.show("Generating your backing track", capped);
  try {
    const response = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: gen.prompt, duration: gen.duration, take }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `request failed (${response.status})`);
    setUrlParams({ file: data.file });  // the other parameters stay, for the rest of the session
    return data;
  } catch (e) {
    loading.hide();
    showStatus(`Could not generate the backing track: ${e.message}`, { error: true });
    return null;
  }
}

// ---------------------------------------------------------------------------------------------------------
// Wiring
// ---------------------------------------------------------------------------------------------------------
const audio = new Audio();
audio.preload = "auto";
const timeline = new Timeline(document.getElementById("timeline"));
const playButton = document.getElementById("play");
const finishButton = document.getElementById("finish");
const clock = document.getElementById("clock");
const micScope = new MicScope(document.getElementById("mic-scope"), document.getElementById("mic-scope-hint"));
let track = null;

// Once the track exists, the loading overlay goes through the preparation steps in order, each with its own
// title (the timer keeps running from the start); Play is enabled when all are done. Add later steps (e.g.
// beat info) to the list.
loadTrack().then(async t => {
  if (!t) return;
  track = t;
  audio.src = t.audioUrl;
  const audioReady = new Promise((resolve, reject) => {
    audio.addEventListener("canplay", resolve, { once: true });
    audio.addEventListener("error", () => reject(new Error("Could not load the backing track.")), { once: true });
  });
  fetch(t.waveformUrl).then(r => r.json()).then(w => timeline.setWaveform(w));
  const steps = [
    ["Loading your backing track", () => audioReady],
    ["Loading chords…", () => loadHarmony(t)],
  ];
  try {
    for (const [title, run] of steps) {
      loading.show(title);
      await run();
    }
    playButton.disabled = false;
  } catch (e) {
    showStatus(e.message, { error: true });
  } finally {
    loading.hide();
  }
});

// Key and chords of the backing track (from /api/harmony): chords become regions on the timeline. Either is
// missing if the server lacks the package that estimates it (or the analysis fails); the page then just goes
// without, so this never fails the loading steps.
const harmonyEl = document.getElementById("harmony");
async function loadHarmony(t) {
  if (!t.harmonyUrl) return;
  try {
    const h = await (await fetch(t.harmonyUrl)).json();
    const parts = [];
    if (h.key) parts.push(`Key <strong>${h.key}</strong>`);
    // A loop's call/"you" regions already mark the timeline; they take precedence over the chords.
    if (h.chords && !timeline.sections.length) {
      const chords = h.chords.filter(c => c.label !== "N");
      timeline.setSections(chords);
      timeline.draw();
      parts.push(`${chords.length} chords`);
    }
    harmonyEl.innerHTML = parts.join(" · ");
  } catch {
    harmonyEl.textContent = "";
  }
}

timeline.onSeek = t => {
  audio.currentTime = Math.min(t, audio.duration || t);
  timeline.setTime(audio.currentTime);
};

// Audio graph: the backing track goes to the speakers (and is what the timeline shows); the microphone goes
// only to the mic scope, never to the speakers. The mic is on only while the backing track plays (and during
// the count-in): it is turned on by Play and off whenever playback stops.
const micEl = document.getElementById("mic");
let micState = "off";
function setMic(state) {
  micState = state;
  micEl.dataset.state = state;
  micEl.textContent = state === "listening" ? "Mic on" : "Mic off";
}

let audioContext = null;
function startAudioGraph() {
  audioContext = new AudioContext();
  const playback = audioContext.createMediaElementSource(audio);
  playback.connect(audioContext.destination);
}

// Resolves true once the mic is on (asking for permission the first time), false if the mic is unavailable;
// a later Play asks again.
let micReady = null;
let micStream = null;
function ensureMicrophone() {
  micReady ??= startMicrophone().then(ok => { if (!ok) micReady = null; return ok; });
  return micReady;
}

async function startMicrophone() {
  setMic("asking");
  showStatus("");
  let mic;
  try {
    // Raw signal: echo cancellation, noise suppression and auto gain are made for speech and distort music.
    mic = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    });
  } catch (e) {
    setMic("unavailable");
    showStatus(`The session needs your microphone, which is unavailable (${e.message}). Allow microphone access ` +
               "for this page in your browser, then press Play again.", { error: true });
    return false;
  }
  micStream = mic;
  setMic("listening");
  micScope.connect(audioContext, audioContext.createMediaStreamSource(mic));
  return true;
}

function stopMicrophone() {
  stopRecording();
  micStream?.getTracks().forEach(t => t.stop());  // releases the device (the browser's mic indicator goes off)
  micStream = null;
  micReady = null;
  micScope.disconnect();
  if (micState === "listening") setMic("off");
}

// Big 3-2-1 over the page; resolves true when it reaches the end, false if cancelled (click or Space).
const countdown = {
  el: document.getElementById("countdown"),
  number: document.getElementById("countdown-number"),
  active: false,
  run(from = 3) {
    return new Promise(resolve => {
      this.active = true;
      this.finish = ok => {
        clearInterval(this.interval);
        this.active = false;
        this.el.hidden = true;
        resolve(ok);
      };
      let n = from;
      const show = () => {
        this.number.textContent = n;
        this.number.style.animation = "none";
        void this.number.offsetWidth;  // restart the pop animation for each number
        this.number.style.animation = "";
      };
      show();
      this.el.hidden = false;
      this.interval = setInterval(() => { if (--n === 0) this.finish(true); else show(); }, 1000);
    });
  },
  cancel() { if (this.active) this.finish(false); },
};
countdown.el.addEventListener("click", () => countdown.cancel());

// Play: mic first, then (from the top of the track) the countdown, then the backing track. Pause is immediate.
let starting = false;
async function togglePlay() {
  if (!track) return;
  if (countdown.active) { countdown.cancel(); return; }
  if (!audio.paused) { audio.pause(); return; }
  if (starting) return;
  starting = true;
  try {
    if (!audioContext) startAudioGraph();
    await audioContext.resume();
    playButton.disabled = true;  // the mic line says what it is waiting for
    const micOk = await ensureMicrophone();
    playButton.disabled = false;
    if (!micOk) return;
    // Count in only when starting from the top (the first play, or after the track ended); resume at once.
    const fromStart = audio.currentTime < 0.1 || audio.ended;
    if (!fromStart || await countdown.run(3)) await audio.play();
    else stopMicrophone();  // count-in cancelled
  } finally {
    starting = false;
  }
}
playButton.addEventListener("click", togglePlay);
document.addEventListener("keydown", e => {
  if (e.code === "Space" && e.target === document.body) { e.preventDefault(); togglePlay(); }
});
audio.addEventListener("play", () => {
  playButton.textContent = "Pause"; playButton.ariaLabel = "Pause";
  finishButton.disabled = false;
  startRecording();
});
audio.addEventListener("pause", () => {  // also fires when the track ends
  playButton.textContent = "Play"; playButton.ariaLabel = "Play";
  stopMicrophone();
});
audio.addEventListener("ended", () => {
  stopMicrophone();
  finishButton.classList.add("ready");  // at the end of a track the next step is the summary (a loop never ends)
});

// ---------------------------------------------------------------------------------------------------------
// The take: while the backing track plays, the mic is also recorded, one clip per stretch of playing (Play to
// Pause). Finish joins the clips into one mono WAV (the analysis can't read the browser's own WebM/MP4),
// saves it with POST /api/takes and hands its URL to /complete as ?recording=, where it is analysed.
// ---------------------------------------------------------------------------------------------------------
const MAX_TAKE_SECONDS = 10 * 60;
const clips = [];
let recorder = null;
let recorderStopped = Promise.resolve();

function startRecording() {
  if (!micStream || recorder || typeof MediaRecorder === "undefined") return;
  const r = new MediaRecorder(micStream);
  const chunks = [];
  r.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
  recorderStopped = new Promise(resolve => {
    r.onstop = () => { if (chunks.length) clips.push(new Blob(chunks, { type: r.mimeType })); resolve(); };
  });
  r.start();
  recorder = r;
}

function stopRecording() {
  if (recorder?.state === "recording") recorder.stop();
  recorder = null;
}

/** The clips as one mono 16-bit WAV (null if nothing was recorded), at most MAX_TAKE_SECONDS long. */
async function takeWav() {
  await recorderStopped;
  if (!clips.length) return null;
  const ctx = audioContext ?? new AudioContext();
  const parts = [];
  for (const clip of clips) {
    const buf = await ctx.decodeAudioData(await clip.arrayBuffer());
    const mono = new Float32Array(buf.length);
    for (let ch = 0; ch < buf.numberOfChannels; ch++) {
      const data = buf.getChannelData(ch);
      for (let i = 0; i < data.length; i++) mono[i] += data[i] / buf.numberOfChannels;
    }
    parts.push(mono);
  }
  const rate = ctx.sampleRate;
  const total = Math.min(parts.reduce((n, p) => n + p.length, 0), MAX_TAKE_SECONDS * rate);
  const view = new DataView(new ArrayBuffer(44 + 2 * total));
  const text = (at, s) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + 2 * total, true); text(8, "WAVE");
  text(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, 2 * rate, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, 2 * total, true);
  let at = 44, left = total;
  for (const p of parts) {
    for (let i = 0; i < p.length && left > 0; i++, left--, at += 2) {
      const s = Math.max(-1, Math.min(1, p[i]));
      view.setInt16(at, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
  }
  return new Blob([view.buffer], { type: "audio/wav" });
}

async function saveTake() {
  const wav = await takeWav();
  if (!wav) return null;
  const form = new FormData();
  form.append("audio", wav, "take.wav");
  const response = await fetch("/api/takes", { method: "POST", body: form });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `request failed (${response.status})`);
  return data.url;
}

// Finish: on to /complete with the session's settings as they are in the URL (file, key, tempo, artists, ...)
// and the take. If the take can't be saved, the page says so and a second Finish goes on without it.
let finishing = false;
let withoutTake = false;
finishButton.addEventListener("click", async () => {
  if (finishing) return;
  finishing = true;
  audio.pause();
  const next = new URL(`/complete${location.search}`, location.origin);
  try {
    if (!withoutTake) {
      loading.show("Saving your take");
      const url = await saveTake();
      if (url) next.searchParams.set("recording", url);
    }
    location.href = next.pathname + next.search;
  } catch (e) {
    loading.hide();
    finishing = false;
    withoutTake = true;
    showStatus(`Could not save your take (${e.message}). Press Finish again to see your summary without it.`,
               { error: true });
  }
});

(function frame(now) {
  micScope.update(now ?? performance.now());
  timeline.setTime(audio.currentTime);
  clock.textContent = `${formatTime(audio.currentTime)} / ${formatTime(audio.duration || 0)}`;
  requestAnimationFrame(frame);
})();
