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
    this.sections = [];     // regions (chords, or a loop's call/"you" bars): [{ start, end, label }]
    this.period = null;     // a looping track's length (s): waveform and regions repeat, so time runs on endlessly
    this.structure = { sections: [], transitions: [] };  // a multi-section track: [{ start, end }], in order
    this.beats = [];        // [{ time, beat }], beat 1 = a bar line, in time order
    this.turns = [];        // call and response: [{ start, end, kind: "call" | "you" }]
    this.onSeek = () => {};
    this.colors = {
      past: css("--color-accent"), future: css("--color-line-strong"), ink: css("--color-ink"),
      muted: css("--color-muted"), line: css("--color-line"), band: css("--color-panel-2"),
      raised: css("--color-raised"), lineStrong: css("--color-line-strong"),
    };
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.bindPointer();
  }

  setWaveform(waveform) { this.waveform = waveform; }
  setSections(sections) { this.sections = sections; }
  setPeriod(period) { this.period = period || null; }
  setStructure(sections = [], transitions = []) { this.structure = { sections, transitions }; }
  showStructure = true;  // the "Sections" switch in the site menu
  setBeats(beats) { this.beats = beats || []; }
  setTurns(turns) { this.turns = turns || []; }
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

  // Sections and transitions: a strip above the ruler (a block per section, "Section A", and an accent block per
  // transition, "→ B", the section it leads into), a line across the timeline where each section starts, a
  // dashed one where its transition starts, and a faint accent tint over each transition.
  drawStructure(offsets, bottom, strip) {
    const { ctx, width: w, height: h, colors } = this;
    const { sections, transitions } = this.structure;
    const letter = i => String.fromCharCode(65 + (i % sections.length));
    const y = bottom, label = (text, x0, x1, color) => {
      ctx.save();
      ctx.beginPath(); ctx.rect(x0, y, x1 - x0, strip); ctx.clip();
      ctx.fillStyle = color;
      ctx.font = `600 11px ${css("--font-sans")}`;
      ctx.fillText(text, Math.max(x0, 0) + 6, y + 14);
      ctx.restore();
    };
    offsets.forEach(offset => sections.forEach((section, i) => {
      const t = transitions[i];
      const x0 = this.xAt(section.start + offset), x1 = this.xAt(section.end + offset);
      if (x1 < 0 || x0 > w) return;
      const xt = t ? this.xAt(t.start + offset) : x1;
      ctx.fillStyle = colors.raised;
      ctx.fillRect(x0, y + 2, xt - x0, strip - 4);
      label(section.label ?? `Section ${letter(i)}`, x0, xt, colors.muted);
      if (t) {
        ctx.save();
        ctx.fillStyle = colors.past;
        ctx.globalAlpha = 0.07;
        ctx.fillRect(xt, 0, x1 - xt, bottom);
        ctx.globalAlpha = 0.3;
        ctx.fillRect(xt, y + 2, x1 - xt, strip - 4);
        ctx.restore();
        label(t.label ?? `→ ${letter(i + 1)}`, xt, x1, colors.ink);
        ctx.strokeStyle = colors.lineStrong;
        ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(xt + 0.5, 0); ctx.lineTo(xt + 0.5, y + strip); ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.fillStyle = colors.lineStrong;
      ctx.fillRect(x0, 0, 1, y + strip);
    }));
  }

  // Call and response: a lane along the top with grey "Listen" blocks for the calls and orange "Your turn" blocks.
  drawTurns(offsets, y, lane) {
    const { ctx, width: w, colors } = this;
    for (const offset of offsets) {
      for (const turn of this.turns) {
        const x0 = this.xAt(turn.start + offset), x1 = this.xAt(turn.end + offset);
        if (x1 < 0 || x0 > w) continue;
        const you = turn.kind === "you";
        ctx.fillStyle = you ? colors.past : colors.raised;
        ctx.globalAlpha = you ? 0.9 : 1;
        ctx.fillRect(x0 + 1, y + 3, x1 - x0 - 2, lane - 5);
        ctx.globalAlpha = 1;
        ctx.save();
        ctx.beginPath(); ctx.rect(x0, y, x1 - x0, lane); ctx.clip();
        ctx.fillStyle = you ? css("--color-accent-ink") : colors.muted;
        ctx.font = `${you ? 700 : 600} 12px ${css("--font-sans")}`;
        ctx.fillText(you ? "YOUR TURN" : "Listen", Math.max(x0, 0) + 8, y + 17);
        ctx.restore();
      }
    }
  }

  // Beats: a faint line through the waveform at each bar line, and a tick at the bottom of the waveform for every
  // beat (taller on bar lines). Only the beats in view are drawn.
  drawBeats(offsets, top, bottom) {
    const { ctx, width: w, colors } = this;
    const lo = this.timeAt(0), hi = this.timeAt(w);
    for (const offset of offsets) {
      let i = this.beats.findIndex(b => b.time + offset >= lo);
      if (i < 0) continue;
      for (; i < this.beats.length && this.beats[i].time + offset <= hi; i++) {
        const { time, beat } = this.beats[i], x = Math.round(this.xAt(time + offset));
        if (beat === 1) {
          ctx.fillStyle = colors.lineStrong;
          ctx.globalAlpha = 0.6;
          ctx.fillRect(x, top, 1, bottom - top);
          ctx.globalAlpha = 1;
        }
        ctx.fillStyle = beat === 1 ? colors.muted : colors.lineStrong;
        const tick = beat === 1 ? 10 : 5;
        ctx.fillRect(x, bottom - tick, 1, tick);
      }
    }
  }

  peakAt(t0, t1) {
    const w = this.waveform;
    if (!w) return 0;
    if (this.period) {  // wrap into the loop (computed per bar drawn, nothing is copied)
      const wrapped = ((t0 % this.period) + this.period) % this.period;
      t1 = wrapped + (t1 - t0);
      t0 = wrapped;
    }
    const a = Math.floor((t0 - w.start) * w.per_second), b = Math.ceil((t1 - w.start) * w.per_second);
    let peak = 0;
    for (let i = Math.max(0, a); i < Math.min(w.peaks.length, b); i++) peak = Math.max(peak, w.peaks[i]);
    return peak;
  }

  draw() {
    const { ctx, width: w, height: h, colors } = this;
    if (!w) return;
    ctx.clearRect(0, 0, w, h);
    const lane = this.turns.length ? 24 : 0;                        // call / your-turn lane, at the very top
    const top = lane + (this.sections.length ? 26 : 0);             // then room for the chord labels
    const strip = this.showStructure && this.structure.sections.length > 1 ? 20 : 0;  // the section strip
    const bottom = h - 24 - strip;                                  // the waveform sits between top and bottom
    const mid = top + (bottom - top) / 2;

    // A looping track repeats its regions: draw them for each repetition in view (only those).
    const offsets = [0];
    if (this.period) {
      offsets.length = 0;
      const first = Math.floor(Math.max(0, this.timeAt(0)) / this.period), last = Math.floor(this.timeAt(w) / this.period);
      for (let k = first; k <= last; k++) offsets.push(k * this.period);
    }

    // Chord regions: alternate regions shaded, a line at each change, and the chord name (clipped to the
    // region, so short chords don't overlap their neighbours).
    offsets.forEach(offset => this.sections.forEach((region, i) => {
      const s = { ...region, start: region.start + offset, end: region.end + offset };
      const x0 = this.xAt(s.start), x1 = this.xAt(s.end);
      if (x1 < 0 || x0 > w) return;
      if (i % 2 === 0) { ctx.fillStyle = colors.band; ctx.fillRect(x0, lane, x1 - x0, bottom - lane); }
      ctx.fillStyle = colors.line;
      ctx.fillRect(x0, lane, 1, bottom - lane);
      ctx.save();
      ctx.beginPath(); ctx.rect(x0, 0, x1 - x0, h); ctx.clip();
      const tx = Math.max(x0, 0) + 6;
      ctx.fillStyle = colors.ink;
      ctx.font = `600 13px ${css("--font-sans")}`;
      ctx.fillText(s.label, tx, lane + 18);
      ctx.restore();
    }));
    if (strip) this.drawStructure(offsets, bottom, strip);
    if (lane) this.drawTurns(offsets, 0, lane);
    if (this.beats.length) this.drawBeats(offsets, top, bottom);
    ctx.font = `11px ${css("--font-mono")}`;

    // Waveform: mirrored bars, played part in the accent colour.
    const bar = 2, gap = 1, dt = (bar + gap) / this.pxPerSecond;
    for (let x = 0; x < w; x += bar + gap) {
      const t = this.timeAt(x);
      if (t < 0) continue;
      const amp = this.peakAt(t, t + dt) * ((bottom - top) / 2 - 6);
      ctx.fillStyle = t < this.time ? colors.past : colors.future;
      ctx.fillRect(x, mid - amp, bar, Math.max(1, amp * 2));
    }

    // Time ruler: a tick and label every 5 s. A looping track's ruler counts from 0:00 again at each repeat, and
    // the loop start is marked with a line through the timeline.
    ctx.fillStyle = colors.muted;
    ctx.strokeStyle = colors.line;
    const ticks = [];  // [time on the timeline, time shown]
    for (const offset of offsets) {
      const span = this.period ?? Infinity;
      const from = Math.max(0, Math.ceil((this.timeAt(0) - offset) / 5) * 5);
      for (let t = from; t < span && offset + t <= this.timeAt(w); t += 5) ticks.push([offset + t, t]);
    }
    for (const [t, shown] of ticks) {
      const x = this.xAt(t);
      ctx.beginPath(); ctx.moveTo(x, h - 22); ctx.lineTo(x, h - 16); ctx.stroke();
      ctx.fillText(formatTime(shown), x - 12, h - 4);
    }
    if (this.period) {
      for (const offset of offsets) {
        const x = this.xAt(offset);
        if (offset === 0 || x < 0 || x > w) continue;
        ctx.fillStyle = colors.muted;  // grey, so it can't be mistaken for the (white) playhead
        ctx.fillRect(x - 1, 0, 2, h - 16);
        ctx.font = `600 11px ${css("--font-sans")}`;
        const text = "↻ loop start";
        ctx.fillText(text, x - ctx.measureText(text).width - 6, bottom - 6);
        ctx.font = `11px ${css("--font-mono")}`;
      }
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

// A line saying which loop was generated, from POST /api/loops's response (hover for the prompt). Debugging
// info, not shown for now: the call in loadLoop is commented out.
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

// ---------------------------------------------------------------------------------------------------------
// Live transitions ("Next section"): POST /api/transitions makes a new loop in the chosen style, and a clip
// [this track exactly as heard][the transition, inpainted between them][one pass of the new loop]. When it
// is ready the page switches to the clip at the same position (or, if the transition is already behind, at the
// next repeat), then loops the new loop. One <audio> element, so there can be a tiny gap at each switch.
// ---------------------------------------------------------------------------------------------------------
let currentLoop = null;
let nextUp = null;   // { phase: "armed" | "clip", transition, loop, switched }
const nextForm = document.getElementById("next-section");
const nextStatus = document.getElementById("next-section-status");
const nowEl = document.getElementById("now-playing");
const nowNext = document.getElementById("now-next");

const styleName = d => [...(d.artists || []), ...(d.genres || [])].join(" · ") || "the next section";
function setNowPlaying(d) {
  if (!nowEl) return;
  document.getElementById("now-artist").textContent = d.artists?.length ? d.artists.join(", ") : "–";
  document.getElementById("now-genre").textContent = d.genres?.length ? d.genres.join(", ") : "–";
  document.getElementById("now-key").textContent = d.key;
  document.getElementById("now-bpm").textContent = d.bpm;
  nowEl.hidden = false;
}
function setNext(text) {
  if (!nowNext) return;
  nowNext.textContent = text || "";
  nowNext.hidden = !text;
}

nextForm?.addEventListener("submit", async e => {
  e.preventDefault();
  if (!currentLoop || nextUp) return;
  const fields = Object.fromEntries([...new FormData(nextForm)].filter(([, v]) => String(v).trim() !== ""));
  const button = nextForm.querySelector("button");
  button.disabled = true;
  const started = Date.now();
  const tick = () => { nextStatus.textContent = `Generating the next section… ${Math.floor((Date.now() - started) / 1000)} s`; };
  tick();
  const timer = setInterval(tick, 250);
  try {
    const response = await fetch("/api/transitions", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ from: currentLoop.id, ...fields }),
    });
    const d = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(d.error || `request failed (${response.status})`);
    nextUp = { phase: "armed", transition: d.transition, loop: d.loop, switched: false };
    const warn = d.transition.warnings.length ? ` ⚠ ${d.transition.warnings.join(" ")}` : "";
    const at = audio.currentTime, bridgeAt = d.transition.bridge.start;
    if (at < bridgeAt - 0.5) {  // the transition is still ahead in this pass: switch now, same position
      nextStatus.textContent = `Ready.${warn}`;
      playClip(at);
    } else if (audio.paused) {
      nextStatus.textContent = `Ready. Press Play to hear the transition.${warn}`;
      playClip(0);
    } else {  // already in (or past) the transition bars: switch at the next repeat
      audio.loop = false;
      nextStatus.textContent = `Ready: the transition comes after this pass.${warn}`;
      setNext(`Next: ${styleName(d.loop)} · ${d.loop.key} · ${d.loop.bpm} BPM`);
    }
  } catch (err) {
    nextStatus.textContent = `Could not make the next section: ${err.message}`;
    button.disabled = false;
  } finally {
    clearInterval(timer);
  }
});

function swapTo(url, loop, at = 0) {
  const wasPlaying = !audio.paused || audio.ended;
  audio.loop = loop;
  audio.src = url;
  playhead.laps = 0;
  playhead.last = at;
  audio.addEventListener("loadedmetadata", () => {
    if (at) audio.currentTime = at;
    timeline.setPeriod(loop ? audio.duration : null);
  }, { once: true });
  metronome.reset();
  if (wasPlaying) audio.play();
}

// Chords, beats and the key line belong to one track: clear them when switching.
function clearAnalysis() {
  timeline.setSections([]);
  timeline.setBeats([]);
  metronome.setBeats([]);
  Object.assign(keyLine, { regions: [], keys: [], whole: null, meters: [], extra: "", shown: null });
  chordsShown = false;
}

function playClip(at) {
  const t = nextUp.transition, b = t.bridge;
  nextUp.phase = "clip";
  swapTo(t.clip_url, false, at);
  clearAnalysis();
  timeline.setStructure(
    [{ start: 0, end: t.switch_at, label: styleName(currentLoop) }, { start: t.switch_at, end: t.seconds, label: styleName(nextUp.loop) }],
    [{ start: b.start, end: b.end, label: `→ ${styleName(nextUp.loop)}` }],
  );
  fetch(`/api/waveform/${t.clip_url.replace(/^\/media\//, "")}`).then(r => r.json()).then(w => timeline.setWaveform(w));
}

function playNewLoop() {
  const d = nextUp.loop;
  nextUp = null;
  currentLoop = d;
  swapTo(d.audioUrl, true);
  clearAnalysis();
  timeline.setStructure(d.section_regions, d.transition_regions);
  timeline.setTurns([...(d.call_regions ?? []).map(r => ({ ...r, kind: "call" })),
                     ...(d.gap_regions ?? []).map(r => ({ ...r, kind: "you" }))].sort((a, b) => a.start - b.start));
  fetch(d.waveformUrl).then(r => r.json()).then(w => timeline.setWaveform(w));
  loadHarmony(d).then(() => analysis.beats && loadBeats(d));
  setNowPlaying(d);
  setNext("");
  nextStatus.textContent = "";
  nextForm.querySelector("button").disabled = false;
}

// On "ended": true if a transition took over (so the session keeps going).
function advanceTransition() {
  if (!nextUp) return false;
  if (nextUp.phase === "armed") playClip(0); else playNewLoop();
  return true;
}

// During the clip: count down to the transition, and switch the top bar when the new section starts.
function updateTransitionInfo() {
  if (nextUp?.phase !== "clip") return;
  const t = audio.currentTime, tr = nextUp.transition, name = styleName(nextUp.loop);
  if (t >= tr.switch_at) {
    if (!nextUp.switched) { nextUp.switched = true; setNowPlaying(nextUp.loop); setNext(""); }
  } else if (t >= tr.bridge.start) {
    setNext(`Transitioning to ${name} · new section in ${Math.ceil(tr.switch_at - t)} s`);
  } else {
    setNext(`Transition to ${name} in ${Math.ceil(tr.bridge.start - t)} s`);
  }
}

// START's settings (mode=play|call): one seamless loop from /api/loops, played on repeat, with the call and
// "you" bars marked on the timeline.
// A loop (from /api/loops, or a saved one) plays on repeat, with its sections, transitions and call / "you"
// regions on the timeline. Any of those may be absent (loops made before sections, plain tracks).
function applyLoop(d) {
  if (d.loop) {
    audio.loop = true;
    audio.addEventListener("loadedmetadata", () => timeline.setPeriod(audio.duration), { once: true });
  }
  timeline.setStructure(d.section_regions, d.transition_regions);
  timeline.setTurns([...(d.call_regions ?? []).map(r => ({ ...r, kind: "call" })),
                     ...(d.gap_regions ?? []).map(r => ({ ...r, kind: "you" }))].sort((a, b) => a.start - b.start));
}

async function loadLoop() {
  loading.show(config.loop.mode === "call" ? "Generating your loop and calls" : "Generating your loop",
               "The first loop also loads the model.");
  try {
    // One take per press of START: it goes in the URL, so a refresh asks for the same take and gets the same
    // loop back from the server instead of a new one.
    const take = new URL(window.location.href).searchParams.get("take") || Math.random().toString(36).slice(2, 10);
    setUrlParams({ take });
    const response = await fetch("/api/loops", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...config.loop, take }),
    });
    const d = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(d.error || `request failed (${response.status})`);
    applyLoop({ ...d, loop: true });
    // describeLoop(d);  // debugging details about the loop; hidden for now
    currentLoop = d;
    setNowPlaying(d);
    if (nextForm) nextForm.hidden = false;
    return d;
  } catch (e) {
    loading.hide();
    showStatus(`Could not generate the loop: ${e.message}`, { error: true });
    return null;
  }
}

async function loadTrack() {
  if (config.track) {
    applyLoop(config.track);  // a saved session keeps its loop and structure
    return config.track;
  }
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
const saveButton = document.getElementById("save");
const clock = document.getElementById("clock");
const micScope = new MicScope(document.getElementById("mic-scope"), document.getElementById("mic-scope-hint"));
let track = null;

// Once the track exists, the loading overlay goes through the preparation steps in order, each with its own
// title (the timer keeps running from the start); Play is enabled when all are done. Add later steps (e.g.
// tempo info) to the list.
loadTrack().then(async t => {
  if (!t) return;
  track = t;
  audio.src = t.audioUrl;
  const audioReady = new Promise((resolve, reject) => {
    audio.addEventListener("canplay", resolve, { once: true });
    audio.addEventListener("error", () => reject(new Error("Could not load the backing track.")), { once: true });
  });
  fetch(t.waveformUrl).then(r => r.json()).then(w => timeline.setWaveform(w));
  // Chords and beats only if they are on in the site menu (the key is always found: it is quick).
  const steps = [
    ["Loading your backing track", () => audioReady],
    [analysis.chords ? "Loading chords…" : "Loading key…", () => loadHarmony(t)],
    ...(analysis.beats ? [["Loading beats…", () => loadBeats(t)]] : []),
  ];
  try {
    for (const [title, run] of steps) {
      loading.show(title);
      await run();
    }
    playButton.disabled = false;
    saveButton.disabled = Boolean(t.saved);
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
// The key line shows the key at the playhead: with sections, the current section's key (it changes as the track
// moves into the next section); otherwise the track's key.
// Likewise the time signature and tempo (from the beats), per section when there are sections.

// Chord estimation and beat tracking, as set in the site menu (templates/topbar.html). Turned off, the page doesn't
// ask for them (and the server doesn't compute them) and the metronome is hidden; the menu's switches apply at once.
const analysis = { ...config.analysis };
timeline.showStructure = analysis.sections !== false;
let chordsShown = false;  // chord regions on the timeline
window.addEventListener("analysis-settings", ({ detail: { name, on } }) => {
  analysis[name] = on;
  if (name === "chords") {
    if (on && track) loadHarmony(track);
    else if (!on && chordsShown) {
      timeline.setSections([]);
      chordsShown = false;
      keyLine.extra = "";
    }
  }
  if (name === "sections") timeline.showStructure = on;  // display only: the strip, section lines and transition tints
  if (name === "beats") {
    metronome.show(on);
    if (on && track) loadBeats(track);
    else if (!on) {
      timeline.setBeats([]);
      keyLine.meters = [];
    }
  }
  timeline.draw();
  keyLine.shown = null;
  updateKeyLine();
});
const keyLine = { regions: [], keys: [], whole: null, meters: [], extra: "", shown: null };
function updateKeyLine() {
  const t = audio.duration ? audio.currentTime % audio.duration : 0;
  const i = Math.max(0, keyLine.regions.findIndex(r => t >= r.start && t < r.end));
  const key = keyLine.keys[i] ?? keyLine.whole;
  const meter = keyLine.meters.length > 1 ? keyLine.meters[i] : keyLine.meters[0];
  const html = [
    key ? `Key <strong>${key}</strong>` : "",
    meter?.beats_per_bar ? `<strong>${meter.beats_per_bar}/4</strong>` : "",
    meter?.bpm ? `<strong>${Math.round(meter.bpm)}</strong> BPM` : "",
    keyLine.extra,
  ].filter(Boolean).join(" · ");
  if (html !== keyLine.shown) harmonyEl.innerHTML = keyLine.shown = html;
}

// A track with sections: the part of each section to analyse on its own. For the key, without its transition
// (which moves from one section's key to the next); for beats, the whole section, so the beats carry on through
// the transitions. Empty for a single-section track. As a query string for the server.
function sectionRanges(t, { withTransitions = false } = {}) {
  const regions = t.section_regions?.length > 1 ? t.section_regions : [];
  const ranges = regions.map((s, i) => [s.start, withTransitions ? s.end : t.transition_regions?.[i]?.start ?? s.end]);
  keyLine.regions = regions;
  return ranges.length ? `?sections=${ranges.map(([a, b]) => `${a.toFixed(2)}-${b.toFixed(2)}`).join(",")}` : "";
}

// Beats and bar lines (madmom), estimated per section: ticks on the timeline, and the current section's time
// signature and tempo in the key line. Nothing if the server has no madmom.
async function loadBeats(t) {
  if (!t.beatsUrl) return;
  try {
    const b = await (await fetch(t.beatsUrl + sectionRanges(t, { withTransitions: true }))).json();
    if (!b?.beats || !analysis.beats) return;
    const sorted = b.beats.slice().sort((x, y) => x.time - y.time);
    timeline.setBeats(sorted);
    metronome.setBeats(sorted);
    timeline.draw();
    keyLine.meters = b.sections;
    updateKeyLine();
  } catch { /* no beats: the page goes without */ }
}

async function loadHarmony(t) {
  if (!t.harmonyUrl) return;
  try {
    // A track with sections: a key for each section.
    const h = await (await fetch(t.harmonyUrl + sectionRanges(t))).json();
    keyLine.whole = h.key;
    if (h.section_keys?.some(Boolean)) keyLine.keys = h.section_keys;
    if (h.chords && analysis.chords) {
      const chords = h.chords.filter(c => c.label !== "N");
      timeline.setSections(chords);
      timeline.draw();
      keyLine.extra = `${chords.length} chords`;
      chordsShown = true;
    }
    updateKeyLine();
  } catch {
    harmonyEl.textContent = "";
  }
}

// Playback position on an endless timeline. A looping track's own position wraps back to 0 at each repeat;
// laps counts the repeats, so the timeline's time keeps going (one number: nothing builds up as it loops).
const playhead = {
  laps: 0,
  last: 0,
  get looping() { return audio.loop && audio.duration > 0; },
  get time() { return this.looping ? this.laps * audio.duration + audio.currentTime : audio.currentTime; },
  update() {  // called every frame and on timeupdate (which also runs in background tabs)
    if (this.looping && audio.currentTime < this.last - audio.duration / 2) this.laps++;
    this.last = audio.currentTime;
  },
  seek(t) {
    if (this.looping) {
      this.laps = Math.floor(t / audio.duration);
      audio.currentTime = t - this.laps * audio.duration;
    } else {
      audio.currentTime = Math.min(t, audio.duration || t);
    }
    this.last = audio.currentTime;
  },
};
audio.addEventListener("timeupdate", () => playhead.update());

// ---------------------------------------------------------------------------------------------------------
// Turn cue (call and response): while the track plays, the mic panel says whose turn it is. "Listen" during a
// call, "Transition" during a transition (no call there); in the call's last bar a count-in to the player's turn, on the beats (or by seconds without beat
// tracking); then "Your turn", the panel glowing, with a dot per beat of the turn that ticks off as it passes.
// ---------------------------------------------------------------------------------------------------------
const turnCue = {
  el: document.getElementById("turn-cue"),
  kicker: document.getElementById("turn-kicker"),
  label: document.getElementById("turn-label"),
  dots: document.getElementById("turn-beats"),
  shown: null,
  MAX_DOTS: 16,  // more than this and they would get too small to read in a narrow box
  update() {
    const turns = timeline.turns;
    this.el.hidden = !turns.length;
    if (!turns.length) return;
    if (audio.paused) return this.render({ kind: "idle", kicker: "Call and response", text: "Press Play" });
    const t = audio.currentTime;
    const i = turns.findIndex(r => t >= r.start && t < r.end);
    const turn = turns[i];
    const beats = timeline.beats;
    const beatsIn = (a, b) => beats.filter(x => x.time >= a - 0.02 && x.time < b - 0.02);
    if (turn?.kind === "you") {
      // Progress through the turn: a dot per beat; for long turns a dot per bar; for very long ones a bar.
      const all = beatsIn(turn.start, turn.end);
      let marks = all;
      if (marks.length > this.MAX_DOTS) marks = all.filter((x, k) => k === 0 || x.beat === 1);  // bar starts
      const state = { kind: "you", kicker: "Play now", text: "Your turn" };
      if (marks.length > this.MAX_DOTS) state.progress = Math.round(100 * (t - turn.start) / (turn.end - turn.start));
      else Object.assign(state, { dots: marks.length, done: marks.filter(x => x.time <= t).length });
      return this.render(state);
    }
    // A call (or a stretch with no call, like a transition): count in when the player's turn is next.
    const next = turns.slice(i + 1).find(r => r.start >= t) ?? turns[0];
    const until = next.start >= t ? next.start : next.start + audio.duration;  // the next turn may be after the loop
    if (next.kind === "you") {
      const ahead = beatsIn(t, until);
      const perBar = keyLine.meters[0]?.beats_per_bar ?? 4;
      // Beats left including the one sounding now (so the last bar counts 4, 3, 2, 1 on its beats), or seconds.
      const count = beats.length ? ahead.length + 1 : Math.ceil(until - t);
      const inLastBar = beats.length ? count <= perBar : until - t <= 2;
      if (inLastBar && count > 0) return this.render({ kind: "soon", kicker: "Your turn in", text: String(count) });
    }
    if (timeline.structure?.transitions?.some(r => t >= r.start && t < r.end)) {
      return this.render({ kind: "transition", kicker: "The band moves on", text: "Transition" });
    }
    return this.render({ kind: "call", kicker: "The band plays the call", text: "Listen" });
  },
  render(state) {
    const key = JSON.stringify(state);
    if (key === this.shown) return;
    const restart = state.kind === "soon" && this.shown !== null;  // replay the pop for each new number
    this.shown = key;
    this.el.dataset.turn = state.kind;
    this.kicker.textContent = state.kicker;
    this.label.textContent = state.text;
    if (restart) { this.label.style.animation = "none"; void this.label.offsetWidth; this.label.style.animation = ""; }
    if (state.progress !== undefined) {
      const bar = document.createElement("b");
      bar.style.setProperty("--done", `${state.progress}%`);
      return this.dots.replaceChildren(bar);
    }
    this.dots.replaceChildren(...Array.from({ length: state.dots ?? 0 }, (_, k) => {
      const dot = document.createElement("i");
      if (k < state.done) dot.className = "done";
      return dot;
    }));
  },
};

// ---------------------------------------------------------------------------------------------------------
// Metronome: a click on every estimated beat, higher on beat 1 of each bar. Clicks are scheduled on the audio
// clock a little ahead of the playhead (so timer jitter doesn't move them), only while the track plays, and
// carry on across loop repeats. Off by default; enabled once the beats have loaded.
// ---------------------------------------------------------------------------------------------------------
const metronome = {
  button: document.getElementById("metronome"),
  on: false,
  beats: [],
  until: 0,          // timeline time up to which clicks are scheduled
  pending: new Set(),
  LOOKAHEAD: 0.12,   // seconds of clicks scheduled ahead
  show(visible) {  // hidden while beat tracking is off
    this.button.hidden = !visible;
    if (!visible) {
      if (this.on) this.toggle();
      this.setBeats([]);
    }
  },
  setBeats(beats) {
    this.beats = beats;
    this.button.disabled = !beats.length;
    this.button.title = beats.length ? "Metronome on/off" : "Metronome (needs the beats of the track)";
  },
  toggle() {
    this.on = !this.on;
    this.button.setAttribute("aria-pressed", String(this.on));
    this.reset();
  },
  reset() {  // on toggle, pause and seek: drop clicks already scheduled, start again from the playhead
    for (const osc of this.pending) osc.stop();
    this.pending.clear();
    this.until = playhead.time;
  },
  tick() {
    if (!this.on || !audioContext || audio.paused || !this.beats.length) return;
    const now = playhead.time, end = now + this.LOOKAHEAD;
    if (this.until < now - 0.05 || this.until > end) this.until = now;  // jumped (seek, loop repeat)
    const period = playhead.looping ? audio.duration : Infinity;
    const firstRepeat = Number.isFinite(period) ? Math.floor(this.until / period) : 0;
    const lastRepeat = Number.isFinite(period) ? Math.floor(end / period) : 0;
    for (let k = firstRepeat; k <= lastRepeat; k++) {
      const offset = Number.isFinite(period) ? k * period : 0;
      for (const { time, beat } of this.beats) {
        const t = offset + time;
        if (t > this.until && t <= end) this.click((t - now) / audio.playbackRate, beat === 1);
      }
    }
    this.until = end;
  },
  click(delay, downbeat) {
    const at = audioContext.currentTime + Math.max(0, delay);
    const osc = new OscillatorNode(audioContext, { frequency: downbeat ? 1760 : 1100 });
    const gain = new GainNode(audioContext, { gain: 0 });
    gain.gain.setValueAtTime(0, at);
    gain.gain.linearRampToValueAtTime(downbeat ? 0.5 : 0.3, at + 0.002);
    gain.gain.exponentialRampToValueAtTime(0.001, at + 0.05);
    osc.connect(gain).connect(audioContext.destination);
    osc.start(at);
    osc.stop(at + 0.06);
    this.pending.add(osc);
    osc.onended = () => this.pending.delete(osc);
  },
};
metronome.button.addEventListener("click", () => metronome.toggle());
metronome.show(analysis.beats);
setInterval(() => metronome.tick(), 25);  // a timer, not animation frames: keeps going in background tabs

timeline.onSeek = t => {
  playhead.seek(t);
  metronome.reset();
  timeline.setTime(playhead.time);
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
  document.getElementById("mic-icon").classList.toggle("on", state === "listening");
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
    const fromStart = playhead.time < 0.1 || audio.ended;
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
audio.addEventListener("pause", () => metronome.reset());
audio.addEventListener("pause", () => {  // also fires when the track ends
  if (audio.ended && nextUp) return;  // a live transition is taking over: keep the mic on
  playButton.textContent = "Play"; playButton.ariaLabel = "Play";
  stopMicrophone();
});
audio.addEventListener("ended", () => {
  if (advanceTransition()) return;  // a live transition took over: the session keeps going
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

// Save: keep the backing track and its analysis (key, chords, beats) in My sessions. The take recorded from
// the microphone is not part of it (it goes to /complete on Finish). A saved session opened again is already saved.
function markSaved(title) {
  saveButton.textContent = "Saved";
  saveButton.disabled = true;
  saveButton.title = `Saved as “${title}” in My sessions`;
}
if (config.track?.saved) markSaved(config.track.title);
saveButton.addEventListener("click", async () => {
  if (!track) return;
  saveButton.disabled = true;
  saveButton.textContent = "Saving…";
  const settings = Object.fromEntries([...new URLSearchParams(location.search)]
    .filter(([k]) => !["take", "file", "saved"].includes(k)));
  try {
    const response = await fetch("/api/sessions", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ track, settings }),
    });
    const d = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(d.error || `request failed (${response.status})`);
    markSaved(d.title);
    const link = document.createElement("a");
    link.href = d.url;
    link.textContent = "My sessions";
    statusEl.replaceChildren(`Saved as “${d.title}” in `, link, ".");
    statusEl.classList.remove("error");
    statusEl.hidden = false;
  } catch (e) {
    saveButton.textContent = "Save";
    saveButton.disabled = false;
    showStatus(`Could not save the session: ${e.message}`, { error: true });
  }
});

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
  updateTransitionInfo();
  micScope.update(now ?? performance.now());
  playhead.update();
  timeline.setTime(playhead.time);
  updateKeyLine();
  turnCue.update();
  // For a loop, the position within the loop (back to 0:00 at each repeat, like the ruler) and the loop's length.
  clock.textContent = `${formatTime(audio.currentTime)} / ${formatTime(audio.duration || 0)}`;
  requestAnimationFrame(frame);
})();
