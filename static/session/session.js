// /session page: a scrolling playback timeline of the backing track, and a live waveform of the microphone.

const config = JSON.parse(document.getElementById("session-config").textContent);
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const formatTime = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const foregroundHeader = () => ({ "X-Session-Foreground": Number(!document.hidden && document.hasFocus()).toString() });

// A stretch of the timeline played from one audio file: its track placed at `origin` (seconds on the timeline),
// repeating every `period` seconds if it loops, up to `until` (where the next layer takes over; Infinity for the
// last). A session starts with one; each live "Next section" adds the run-in to the new section (the old track up to
// its last transition, then the new transition: a layer cut from the old one, `source`) and the new loop.
function newLayer(props = {}) {
  return {
    origin: 0, until: Infinity, period: null, waveform: null, track: null,
    chords: [], beats: [], turns: [], structure: { sections: [], transitions: [] },
    key: { regions: [], keys: [], whole: null, meters: [], extra: "" },
    firstLetter: 0,    // section letters carry on across layers: A, B, then C for the next section
    continues: false,  // its origin follows on from the layer before (not a fresh start of a loop)
    source: null,      // { layer, before }: shows that layer's chords, beats and turns up to `before` (s)
    ...props,
  };
}

// A layer's chords, beats or turns (regions in the layer's own time). A layer cut from another shows that one's up
// to the cut.
function layerData(L, name) {
  if (!L.source) return L[name];
  const { layer, before } = L.source;
  return layer[name].filter(r => (r.start ?? r.time) < before).map(r => (r.end > before ? { ...r, end: before } : r));
}
const layerKey = L => (L.source ? L.source.layer.key : L.key);
const localTime = (L, t) => (L.period ? (((t - L.origin) % L.period) + L.period) % L.period : t - L.origin);

// ---------------------------------------------------------------------------------------------------------
// Timeline: the playhead stays in the centre and the waveform scrolls past it. Nothing assumes the audio has
// an end, so the same view works for streamed audio. Click to jump, drag to scrub. Time on the timeline runs on
// from the start of the session, through every layer (above).
// ---------------------------------------------------------------------------------------------------------
class Timeline {
  constructor(canvas, { secondsVisible = 20 } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.secondsVisible = secondsVisible;
    this.time = 0;
    this.layers = [newLayer()];
    this.showStructure = true;  // the "Sections" switch in the site menu
    this.onSeek = () => {};
    this.colors = {
      past: css("--color-accent"), future: css("--color-line-strong"), ink: css("--color-ink"),
      muted: css("--color-muted"), line: css("--color-line"), band: css("--color-panel-2"),
      raised: css("--color-raised"), lineStrong: css("--color-line-strong"),
    };
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.bindPointer();
  }

  get first() { return this.layers[0]; }
  layerAt(t) { return this.layers.find(L => t >= L.origin && t < L.until) ?? this.layers[this.layers.length - 1]; }
  setTime(time) { this.time = time; this.draw(); }

  // Where the layer's track starts (on the timeline) for each repeat of it that overlaps a..b.
  offsets(L, a, b) {
    b = Math.min(b, L.until);
    if (L.origin >= b || L.until <= a) return [];
    if (!L.period) return [L.origin];
    const out = [];
    for (let k = Math.max(0, Math.floor((a - L.origin) / L.period)); L.origin + k * L.period < b; k++) {
      out.push(L.origin + k * L.period);
    }
    return out;
  }
  // Beats with a < time <= b, on the timeline: [{ time, beat }] in order.
  beatsBetween(a, b) {
    const out = [];
    for (const L of this.layers) {
      const beats = layerData(L, "beats");
      for (const o of this.offsets(L, a, b)) {
        for (const x of beats) {
          const t = o + x.time;
          if (t > a && t <= b && t < L.until) out.push({ time: t, beat: x.beat });
        }
      }
    }
    return out.sort((x, y) => x.time - y.time);
  }
  // Call / "you" turns overlapping a..b, on the timeline: [{ start, end, kind }] in order.
  turnsBetween(a, b) {
    const out = [];
    for (const L of this.layers) {
      const turns = layerData(L, "turns");
      for (const o of this.offsets(L, a, b)) {
        for (const r of turns) {
          const start = o + r.start, end = Math.min(o + r.end, L.until);
          if (end > a && start < b && start < L.until) out.push({ ...r, start, end });
        }
      }
    }
    return out.sort((x, y) => x.start - y.start);
  }

  get pxPerSecond() { return this.width / this.secondsVisible; }
  timeAt(x) { return this.time + (x - this.width / 2) / this.pxPerSecond; }
  xAt(t) { return this.width / 2 + (t - this.time) * this.pxPerSecond; }
  xIn(t) { return Math.max(-1, Math.min(this.width + 1, this.xAt(t))); }  // on screen (for Infinity ends)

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

  // Chord regions: alternate regions shaded, a line at each change, and the chord name (clipped to the region, so
  // short chords don't overlap their neighbours).
  drawChords(L, offsets, lane, bottom) {
    const { ctx, width: w, height: h, colors } = this;
    const chords = layerData(L, "chords");
    offsets.forEach(offset => chords.forEach((region, i) => {
      const x0 = this.xIn(region.start + offset), x1 = this.xIn(Math.min(region.end + offset, L.until));
      if (x1 < 0 || x0 > w) return;
      if (i % 2 === 0) { ctx.fillStyle = colors.band; ctx.fillRect(x0, lane, x1 - x0, bottom - lane); }
      ctx.fillStyle = colors.line;
      ctx.fillRect(x0, lane, 1, bottom - lane);
      ctx.save();
      ctx.beginPath(); ctx.rect(x0, 0, x1 - x0, h); ctx.clip();
      ctx.fillStyle = colors.ink;
      ctx.font = `600 13px ${css("--font-sans")}`;
      ctx.fillText(region.label, Math.max(x0, 0) + 6, lane + 18);
      ctx.restore();
    }));
  }

  // Sections and transitions: a strip above the ruler (a block per section, "Section A", and an accent block per
  // transition, "→ B", the section it leads into), a line across the timeline where each section starts, a
  // dashed one where its transition starts, and a faint accent tint over each transition. A layer without sections
  // is one section. Letters carry on across layers.
  drawStructure(L, offsets, bottom, strip) {
    const { ctx, width: w, colors } = this;
    const { transitions } = L.structure;
    const sections = L.structure.sections.length ? L.structure.sections
      : [{ start: 0, end: L.period ?? L.until - L.origin }];
    const letter = i => String.fromCharCode(65 + ((L.firstLetter + i) % 26));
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
      const x0 = this.xIn(section.start + offset), x1 = this.xIn(section.end + offset);
      if (x1 < 0 || x0 > w) return;
      const xt = t ? this.xIn(t.start + offset) : x1;
      ctx.fillStyle = colors.raised;
      ctx.fillRect(x0, y + 2, xt - x0, strip - 4);
      label(section.label ?? `Section ${letter(i)}`, x0, xt, colors.muted);
      if (t) {
        const xe = this.xIn(t.end + offset);
        ctx.save();
        ctx.fillStyle = colors.past;
        ctx.globalAlpha = 0.07;
        ctx.fillRect(xt, 0, xe - xt, bottom);
        ctx.globalAlpha = 0.3;
        ctx.fillRect(xt, y + 2, xe - xt, strip - 4);
        ctx.restore();
        label(t.label ?? `→ ${letter((i + 1) % sections.length)}`, xt, xe, colors.ink);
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
  drawTurns(L, offsets, y, lane) {
    const { ctx, width: w, colors } = this;
    const turns = layerData(L, "turns");
    for (const offset of offsets) {
      for (const turn of turns) {
        const x0 = this.xIn(turn.start + offset), x1 = this.xIn(Math.min(turn.end + offset, L.until));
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
        ctx.fillText(you ? "Your turn" : "Listen", Math.max(x0, 0) + 8, y + 17);
        ctx.restore();
      }
    }
  }

  // Beats: a faint line through the waveform at each bar line, and a tick at the bottom of the waveform for every
  // beat (taller on bar lines). Only the beats in view are drawn.
  drawBeats(top, bottom) {
    const { ctx, colors } = this;
    for (const { time, beat } of this.beatsBetween(this.timeAt(0), this.timeAt(this.width))) {
      const x = Math.round(this.xAt(time));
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

  // The loudest point of the layer's waveform between t0 and t1 (timeline time; a loop wraps, computed per bar
  // drawn, nothing is copied). A layer cut from another uses that one's waveform until its own has loaded.
  peakAt(L, t0, t1) {
    const w = L.waveform ?? L.source?.layer.waveform;
    if (!w) return 0;
    const a0 = localTime(L, t0);
    const a = Math.floor((a0 - w.start) * w.per_second), b = Math.ceil((a0 + (t1 - t0) - w.start) * w.per_second);
    let peak = 0;
    for (let i = Math.max(0, a); i < Math.min(w.peaks.length, b); i++) peak = Math.max(peak, w.peaks[i]);
    return peak;
  }

  draw() {
    const { ctx, width: w, height: h, colors } = this;
    if (!w) return;
    ctx.clearRect(0, 0, w, h);
    const lo = this.timeAt(0), hi = this.timeAt(w);
    const visible = this.layers.filter(L => L.until > lo && L.origin < hi);
    const lane = visible.some(L => layerData(L, "turns").length) ? 24 : 0;     // call / your-turn lane, at the top
    const top = lane + (visible.some(L => layerData(L, "chords").length) ? 26 : 0);  // then the chord labels
    const strip = this.showStructure &&
      (this.layers.length > 1 || visible.some(L => L.structure.sections.length > 1)) ? 20 : 0;  // section strip
    const bottom = h - 24 - strip;                                             // the waveform: top to bottom
    const mid = top + (bottom - top) / 2;

    // Each layer's regions, for each repeat of it in view, kept to the layer's own stretch of the timeline.
    const ticks = [], starts = [];  // ruler: [time on the timeline, time shown]; loop starts: [time, label]
    for (const L of visible) {
      const offsets = this.offsets(L, lo, hi);
      ctx.save();
      ctx.beginPath(); ctx.rect(this.xIn(L.origin), 0, this.xIn(L.until) - this.xIn(L.origin), h); ctx.clip();
      this.drawChords(L, offsets, lane, bottom);
      if (strip) this.drawStructure(L, offsets, bottom, strip);
      if (lane) this.drawTurns(L, offsets, 0, lane);
      ctx.restore();
      // The ruler counts from 0:00 at the start of each layer and each repeat of a loop.
      const span = L.period ?? L.until - L.origin;
      for (const o of offsets) {
        const from = Math.max(0, Math.ceil((lo - o) / 5) * 5);
        for (let t = from; t < span && o + t <= hi && o + t < L.until; t += 5) ticks.push([o + t, t]);
        if (o > 0 && (L.period || o === L.origin)) starts.push([o, o === L.origin && L.continues ? "▶ new loop" : "↻ loop start"]);
      }
    }
    this.drawBeats(top, bottom);

    // Waveform: mirrored bars, played part in the accent colour.
    const bar = 2, gap = 1, dt = (bar + gap) / this.pxPerSecond;
    for (let x = 0; x < w; x += bar + gap) {
      const t = this.timeAt(x);
      if (t < 0) continue;
      const amp = this.peakAt(this.layerAt(t), t, t + dt) * ((bottom - top) / 2 - 6);
      ctx.fillStyle = t < this.time ? colors.past : colors.future;
      ctx.fillRect(x, mid - amp, bar, Math.max(1, amp * 2));
    }

    // Time ruler: a tick and label every 5 s, and a line through the timeline where a loop starts again.
    ctx.font = `11px ${css("--font-sans")}`;
    ctx.fillStyle = colors.muted;
    ctx.strokeStyle = colors.line;
    for (const [t, shown] of ticks) {
      const x = this.xAt(t);
      ctx.beginPath(); ctx.moveTo(x, h - 22); ctx.lineTo(x, h - 16); ctx.stroke();
      ctx.fillText(formatTime(shown), x - 12, h - 4);
    }
    for (const [t, text] of starts) {
      const x = this.xAt(t);
      if (x < 0 || x > w) continue;
      ctx.fillStyle = colors.muted;  // grey, so it can't be mistaken for the (white) playhead
      ctx.fillRect(x - 1, 0, 2, h - 16);
      ctx.font = `600 11px ${css("--font-sans")}`;
      ctx.fillText(text, x - ctx.measureText(text).width - 6, bottom - 6);
      ctx.font = `11px ${css("--font-sans")}`;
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
// Live transitions ("Next section"): POST /api/transitions makes a new loop in the chosen style and a clip
// [this track up to its last transition][a new transition into the new loop][one pass of the new loop]. The new
// transition takes the place of the track's last one (which led back to its start): A → B → [b→c] → C, then C
// loops. Nothing is reset: the timeline runs on, showing what is coming as soon as it is ready. Playback moves to
// the clip at the same position if this pass hasn't reached the old last transition yet, or else at the end of
// this pass; at the end of the clip the new loop plays on repeat. One <audio> element, so there can be a tiny gap
// at each switch.
// ---------------------------------------------------------------------------------------------------------
let currentLoop = null;
let nextUp = null;   // { phase: "armed" | "clip", transition, loop, old, run, next } (layers: playing, run-in, new)
const nextForm = document.getElementById("next-section");
const nextStatus = document.getElementById("next-section-status");
const nowNext = document.getElementById("now-next");

const styleName = d => [...(d.artists || []), ...(d.genres || [])].join(" · ") || "the next section";
function setNext(text) {
  if (!nowNext) return;
  nowNext.textContent = text || "";
  nowNext.hidden = !text;
}

const sectionCount = L => Math.max(1, L.structure.sections.length);

// The run-in's sections: the old track's, its last one now ending with the new transition (labelled with the new
// section's letter) in place of the old last transition.
function runInStructure(old, tr, letter) {
  const b = tr.bridge;
  const sections = old.structure.sections.length ? old.structure.sections.map(s => ({ ...s })) : [{ start: 0, end: b.start }];
  sections[sections.length - 1].end = b.end;
  const transitions = sections.map((s, i) => (i === sections.length - 1
    ? { start: b.start, end: b.end, label: `→ ${letter}` } : old.structure.transitions[i]));
  return { sections, transitions };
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
      method: "POST", headers: { ...foregroundHeader(), "Content-Type": "application/json" },
      body: JSON.stringify({ from: currentLoop.id, ...fields }),
    });
    const d = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(d.error || `request failed (${response.status})`);
    arm(d);
  } catch (err) {
    nextStatus.textContent = `Could not make the next section: ${err.message}`;
    button.disabled = false;
  } finally {
    clearInterval(timer);
  }
});

// The next section is ready: lay it out on the timeline after the playing loop, and switch playback to the clip
// now (same position) or at the end of this pass.
function arm(d) {
  const tr = d.transition;
  const old = timeline.layerAt(playhead.time);
  const period = playhead.period ?? audio.duration;
  const passStart = playhead.base + playhead.laps * period;
  const now = audio.currentTime < tr.bridge.start - 0.5;  // this pass hasn't reached the transition yet
  const origin = now ? passStart : passStart + period;
  const letter = String.fromCharCode(65 + ((old.firstLetter + sectionCount(old)) % 26));
  const run = newLayer({
    origin, until: origin + tr.switch_at, source: { layer: old, before: tr.bridge.start },
    firstLetter: old.firstLetter, structure: runInStructure(old, tr, letter),
  });
  const next = newLayer({ origin: run.until, period: tr.new_seconds, continues: true,
                          firstLetter: old.firstLetter + sectionCount(old) });
  old.until = origin;
  timeline.layers.push(run, next);
  applyLoop(d.loop, next);
  fetch(`/api/waveform/${tr.clip_url.replace(/^\/media\//, "")}`).then(r => r.json()).then(w => { run.waveform = w; });
  fetch(d.loop.waveformUrl).then(r => r.json()).then(w => { next.waveform = w; });
  loadHarmony(d.loop, next).then(() => analysis.beats && loadBeats(d.loop, next));
  nextUp = { phase: "armed", transition: tr, loop: d.loop, old, run, next };
  if (tr.warnings.length) console.info("Transition checks:", tr.warnings.join(" "));  // for debugging, not shown
  if (now) {
    nextStatus.textContent = `Ready: Section ${letter} comes in this time round.`;
    playClip(audio.currentTime);
  } else {  // already in (or past) the old last transition: switch at the end of this pass
    audio.loop = false;
    playhead.limit = origin - 0.05;  // no seeking past this pass in the old track
    nextStatus.textContent = `Ready: Section ${letter} comes in next time round.`;
  }
}

// Play another file, keeping the timeline's time: its 0 sits at `base` on the timeline (+ laps x period).
function swapTo(url, { loop, at = 0, base, period = null, laps = 0 }) {
  const wasPlaying = !audio.paused || audio.ended;
  audio.loop = loop;
  audio.src = url;
  Object.assign(playhead, { base, period, laps, last: at, hold: at, limit: Infinity });
  audio.addEventListener("loadedmetadata", () => {
    if (at) audio.currentTime = at;
    playhead.hold = null;
  }, { once: true });
  metronome.reset();
  if (wasPlaying) audio.play();
}

function playClip(at) {
  const { transition: tr, old, run, next } = nextUp;
  nextUp.phase = "clip";
  const origin = playhead.time - at;  // where the clip's 0 is on the timeline: the start of this pass (or the next)
  old.until = run.origin = origin;
  run.until = next.origin = origin + tr.switch_at;
  swapTo(tr.clip_url, { loop: false, at, base: origin });
}

// The clip has played through one pass of the new loop: carry on with the loop itself, on repeat.
function playNewLoop() {
  const { loop: d, next } = nextUp;
  nextUp = null;
  setNext("");  // even if no frame saw the switch (a background tab doesn't draw frames)
  currentLoop = d;
  track = d;  // what Save keeps from now on
  swapTo(d.audioUrl, { loop: true, base: next.origin, period: next.period, laps: 1 });
  // Layers long gone from view are dropped, so a long session doesn't pile them up.
  timeline.layers = timeline.layers.filter(L => L.until > playhead.time - 2 * timeline.secondsVisible);
  nextStatus.textContent = "";
  nextForm.querySelector("button").disabled = false;
}

// On "ended": true if a transition took over (so the session keeps going).
function advanceTransition() {
  if (!nextUp) return false;
  if (nextUp.phase === "armed") playClip(0); else playNewLoop();
  return true;
}

// While a new section is on its way: count down to its transition, and switch the top bar when it starts.
function updateTransitionInfo() {
  if (!nextUp) { if (nowNext && !nowNext.hidden) setNext(""); return; }
  const t = playhead.time, { transition: tr, run, next } = nextUp, name = styleName(nextUp.loop);
  if (t >= next.origin) {
    if (!nextUp.switched) { nextUp.switched = true; setNext(""); }
  } else if (t >= run.origin + tr.bridge.start) {
    setNext(`Transitioning to ${name} · new section in ${Math.ceil(next.origin - t)} s`);
  } else {
    setNext(`Transition to ${name} in ${Math.ceil(run.origin + tr.bridge.start - t)} s`);
  }
}

// A loop (from /api/loops, or a saved one) plays on repeat, with its sections, transitions and call / "you"
// regions on the timeline. Any of those may be absent (loops made before sections, plain tracks). `L`: the layer
// it goes in (the first, unless it is a live transition's new loop).
function applyLoop(d, L = timeline.first) {
  L.track = d;
  L.structure = { sections: d.section_regions ?? [], transitions: d.transition_regions ?? [] };
  L.turns = [...(d.call_regions ?? []).map(r => ({ ...r, kind: "call" })),
             ...(d.gap_regions ?? []).map(r => ({ ...r, kind: "you" }))].sort((a, b) => a.start - b.start);
  if (d.loop && L === timeline.first) {
    audio.loop = true;
    audio.addEventListener("loadedmetadata", () => { L.period = playhead.period = audio.duration; }, { once: true });
  }
}

async function loadLoop() {
  loading.show(config.loop.mode === "call" ? "Generating your loop and calls" : "Generating your loop");
  try {
    // One take per press of START: it goes in the URL, so a refresh asks for the same take and gets the same
    // loop back from the server instead of a new one.
    const take = new URL(window.location.href).searchParams.get("take") || Math.random().toString(36).slice(2, 10);
    setUrlParams({ take });
    const response = await fetch("/api/loops", {
      method: "POST", headers: { ...foregroundHeader(), "Content-Type": "application/json" }, body: JSON.stringify({ ...config.loop, take }),
    });
    const d = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(d.error || `request failed (${response.status})`);
    applyLoop({ ...d, loop: true });
    // describeLoop(d);  // debugging details about the loop; hidden for now
    currentLoop = d;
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
      headers: { ...foregroundHeader(), "Content-Type": "application/json" },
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
let sessionKey = null;  // the first backing's key (/api/loops picks one when the start page left it to chance)

// Once the track exists, the loading overlay goes through the preparation steps in order, each with its own
// title (the timer keeps running from the start); Play is enabled when all are done. Add later steps (e.g.
// tempo info) to the list.
loadTrack().then(async t => {
  if (!t) return;
  track = t;
  sessionKey = t.key ?? null;
  audio.src = t.audioUrl;
  const audioReady = new Promise((resolve, reject) => {
    audio.addEventListener("canplay", resolve, { once: true });
    audio.addEventListener("error", () => reject(new Error("Could not load the backing track.")), { once: true });
  });
  timeline.first.track = t;
  fetch(t.waveformUrl).then(r => r.json()).then(w => { timeline.first.waveform = w; });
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
window.addEventListener("analysis-settings", ({ detail: { name, on } }) => {
  analysis[name] = on;
  const tracked = timeline.layers.filter(L => L.track);  // the layers with a track of their own to analyse
  if (name === "chords") {
    if (on) tracked.forEach(L => loadHarmony(L.track, L));
    else timeline.layers.forEach(L => { L.chords = []; L.key.extra = ""; });
  }
  if (name === "sections") timeline.showStructure = on;  // display only: the strip, section lines and transition tints
  if (name === "beats") {
    metronome.show(on);
    if (on) tracked.forEach(L => loadBeats(L.track, L));
    else timeline.layers.forEach(L => { L.beats = []; L.key.meters = []; });
    metronome.refresh();
  }
  timeline.draw();
  keyLine.shown = null;
  updateKeyLine();
});
// The key line, for the layer at the playhead (each layer keeps its own key, section keys and meters).
const keyLine = { shown: null };
function updateKeyLine() {
  const T = playhead.time, L = timeline.layerAt(T), k = layerKey(L), t = localTime(L, T);
  let i = k.regions.findIndex(r => t >= r.start && t < r.end);
  if (i < 0) i = k.regions.length && t >= k.regions[k.regions.length - 1].end ? k.regions.length - 1 : 0;
  const key = k.keys[i] ?? k.whole;
  const meter = k.meters.length > 1 ? k.meters[i] : k.meters[0];
  const html = [
    key ? `Key <strong>${key}</strong>` : "",
    meter?.beats_per_bar ? `<strong>${meter.beats_per_bar}/4</strong>` : "",
    meter?.bpm ? `<strong>${Math.round(meter.bpm)}</strong> BPM` : "",
    k.extra,
  ].filter(Boolean).join(" · ");
  if (html !== keyLine.shown) harmonyEl.innerHTML = keyLine.shown = html;
}

// A track with sections: the part of each section to analyse on its own. For the key, without its transition
// (which moves from one section's key to the next); for beats, the whole section, so the beats carry on through
// the transitions. Empty for a single-section track. As a query string for the server.
function sectionRanges(t, { withTransitions = false } = {}) {
  const regions = t.section_regions?.length > 1 ? t.section_regions : [];
  const ranges = regions.map((s, i) => [s.start, withTransitions ? s.end : t.transition_regions?.[i]?.start ?? s.end]);
  return ranges.length ? `?sections=${ranges.map(([a, b]) => `${a.toFixed(2)}-${b.toFixed(2)}`).join(",")}` : "";
}

// Beats and bar lines (madmom), estimated per section: ticks on the timeline, and the current section's time
// signature and tempo in the key line. Nothing if the server has no madmom.
async function loadBeats(t, L = timeline.first) {
  if (!t.beatsUrl) return;
  try {
    const b = await (await fetch(t.beatsUrl + sectionRanges(t, { withTransitions: true }))).json();
    if (!b?.beats || !analysis.beats) return;
    L.beats = b.beats.slice().sort((x, y) => x.time - y.time);
    L.key.regions = t.section_regions?.length > 1 ? t.section_regions : [];
    L.key.meters = b.sections;
    metronome.refresh();
    timeline.draw();
    updateKeyLine();
  } catch { /* no beats: the page goes without */ }
}

async function loadHarmony(t, L = timeline.first) {
  if (!t.harmonyUrl) return;
  try {
    // A track with sections: a key for each section.
    const h = await (await fetch(t.harmonyUrl + sectionRanges(t))).json();
    L.key.regions = t.section_regions?.length > 1 ? t.section_regions : [];
    L.key.whole = h.key;
    if (h.section_keys?.some(Boolean)) L.key.keys = h.section_keys;
    if (h.chords && analysis.chords) {
      L.chords = h.chords.filter(c => c.label !== "N");
      L.key.extra = `${L.chords.length} chords`;
      timeline.draw();
    }
    updateKeyLine();
  } catch {
    harmonyEl.textContent = "";
  }
}

// Playback position on an endless timeline. A looping track's own position wraps back to 0 at each repeat;
// laps counts the repeats, so the timeline's time keeps going (one number: nothing builds up as it loops).
const playhead = {
  base: 0,          // where the playing file's 0 is on the timeline
  period: null,     // the playing file's length if it loops (it may play on to its end once a transition is armed)
  laps: 0,
  last: 0,
  hold: null,       // while a new file loads: the position it will start at
  limit: Infinity,  // no seeking past this (the end of the old track's last pass before a transition)
  get position() { return this.hold ?? audio.currentTime; },
  get time() { return this.base + (this.period ? this.laps * this.period : 0) + this.position; },
  update() {  // called every frame and on timeupdate (which also runs in background tabs)
    if (this.hold !== null) return;
    if (this.period && audio.currentTime < this.last - this.period / 2) this.laps++;
    this.last = audio.currentTime;
  },
  seek(t) {  // within the playing file (earlier layers have gone)
    const local = Math.min(Math.max(t, this.base), this.limit) - this.base;
    if (this.period) {
      this.laps = Math.floor(local / this.period);
      audio.currentTime = local - this.laps * this.period;
    } else {
      audio.currentTime = Math.min(local, audio.duration || local);
    }
    this.last = audio.currentTime;
  },
};
audio.addEventListener("timeupdate", () => { playhead.update(); updateTransitionInfo(); });  // also in background tabs

// ---------------------------------------------------------------------------------------------------------
// Turn cue (call and response): while the track plays, the mic panel says whose turn it is. "Listen" during a
// call, "Transition" during a transition (no call there); in the call's last bar a count-in to the player's turn, on the beats (or by seconds without beat
// tracking); then "Your turn", the panel lit, with a dot per beat of the turn that ticks off as it passes.
// ---------------------------------------------------------------------------------------------------------
const turnCue = {
  el: document.getElementById("turn-cue"),
  kicker: document.getElementById("turn-kicker"),
  label: document.getElementById("turn-label"),
  dots: document.getElementById("turn-beats"),
  shown: null,
  MAX_DOTS: 16,  // more than this and they would get too small to read in a narrow box
  update() {
    const any = timeline.layers.some(L => layerData(L, "turns").length);
    this.el.hidden = !any;
    if (!any) return;
    if (audio.paused) return this.render({ kind: "idle", kicker: "Call and response", text: "Press Play" });
    // On the timeline, so the turns run on across loop repeats and into a new section.
    const t = playhead.time;
    const turns = timeline.turnsBetween(t - 120, t + 120);
    const turn = turns.find(r => t >= r.start && t < r.end);
    const beatsIn = (a, b) => timeline.beatsBetween(a - 0.0201, b - 0.0201);
    const hasBeats = timeline.layers.some(L => layerData(L, "beats").length);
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
    const next = turns.find(r => r.start >= t);
    if (next?.kind === "you") {
      const ahead = beatsIn(t, next.start);
      const perBar = layerKey(timeline.layerAt(t)).meters[0]?.beats_per_bar ?? 4;
      // Beats left including the one sounding now (so the last bar counts 4, 3, 2, 1 on its beats), or seconds.
      const count = hasBeats ? ahead.length + 1 : Math.ceil(next.start - t);
      const inLastBar = hasBeats ? count <= perBar : next.start - t <= 2;
      if (inLastBar && count > 0) return this.render({ kind: "soon", kicker: "Your turn in", text: String(count) });
    }
    const L = timeline.layerAt(t), local = localTime(L, t);
    if (L.structure.transitions.some(r => local >= r.start && local < r.end)) {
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
  until: 0,          // timeline time up to which clicks are scheduled
  pending: new Set(),
  LOOKAHEAD: 0.12,   // seconds of clicks scheduled ahead
  show(visible) {  // hidden while beat tracking is off
    this.button.hidden = !visible;
    if (!visible && this.on) this.toggle();
    this.refresh();
  },
  refresh() {  // enabled once some beats have loaded
    const has = timeline.layers.some(L => layerData(L, "beats").length);
    this.button.disabled = !has;
    this.button.title = has ? "Metronome on/off" : "Metronome (needs the beats of the track)";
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
    if (!this.on || !audioContext || audio.paused || playhead.hold !== null) return;
    const now = playhead.time, end = now + this.LOOKAHEAD;
    if (this.until < now - 0.05 || this.until > end) this.until = now;  // jumped (seek)
    // The timeline's beats: across loop repeats and into the next section.
    for (const { time, beat } of timeline.beatsBetween(this.until, end)) {
      this.click((time - now) / audio.playbackRate, beat === 1);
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
  const source = audioContext.createMediaStreamSource(mic);
  micScope.connect(audioContext, source);
  await startCapture(source);
  return true;
}

function stopMicrophone() {
  stopCapture();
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
});
audio.addEventListener("playing", startRecording);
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
// The take: while the backing track is heard, the mic is captured as raw audio (capture-worklet.js), one stretch
// per Play to Pause, joined end to end. It streams to the server as it comes in (POST /api/live-takes, then
// .../audio every SEND_EVERY s), which separates and transcribes it while you play (services/improv/live_take.py).
// Finish asks for the take as a WAV (.../finish) and hands its URL to /complete as ?recording=, with ?live= so the
// analysis can use that work and only do the last seconds. If streaming fails, Finish builds the WAV here and saves
// it with POST /api/takes instead (then the analysis does it all after Finish).
// ---------------------------------------------------------------------------------------------------------
const MAX_TAKE_SECONDS = 10 * 60;
const SEND_EVERY = 5;  // s
const take = { chunks: [], length: 0, rate: 0, unsent: [], unsentLength: 0, id: null, seq: 0, failed: false,
               sending: Promise.resolve() };
let capturing = false;
let captureNode = null;
let captureLoaded = null;

/** Feed the mic into the capture worklet (its blocks are kept only while `capturing`). */
async function startCapture(source) {
  try {
    captureLoaded ??= audioContext.audioWorklet.addModule(new URL("./capture-worklet.js", import.meta.url));
    await captureLoaded;
    captureNode = new AudioWorkletNode(audioContext, "capture");
    captureNode.port.onmessage = e => { if (capturing) addToTake(e.data); };
    source.connect(captureNode).connect(audioContext.destination);  // its output is silent; connected so it runs
  } catch (e) {
    console.info("The take can't be recorded in this browser:", e.message);
  }
}

function stopCapture() {
  stopRecording();
  captureNode?.disconnect();
  captureNode = null;
}

// Recording starts when the backing is actually heard ("playing"), so the take starts with the backing.
function startRecording() { if (captureNode) capturing = true; }
function stopRecording() {
  capturing = false;
  sendTake();
}

function addToTake(block) {
  take.rate = audioContext.sampleRate;
  if (take.length >= MAX_TAKE_SECONDS * take.rate) return;
  const pcm = new Int16Array(block.length);
  for (let i = 0; i < block.length; i++) {
    const v = Math.max(-1, Math.min(1, block[i]));
    pcm[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  take.chunks.push(pcm);
  take.length += pcm.length;
  take.unsent.push(pcm);
  take.unsentLength += pcm.length;
  if (take.unsentLength >= SEND_EVERY * take.rate) sendTake();
}

function joinPcm(chunks, length) {
  const out = new Int16Array(length);
  let at = 0;
  for (const c of chunks) { out.set(c, at); at += c.length; }
  return out;
}

/** Send what hasn't been sent yet, after what has (one request at a time, in order). */
function sendTake() {
  if (!take.unsentLength || take.failed) return take.sending;
  const body = joinPcm(take.unsent, take.unsentLength);
  take.unsent = [];
  take.unsentLength = 0;
  take.sending = take.sending.then(async () => {
    if (take.failed) return;
    if (!take.id) {
      const r = await fetch("/api/live-takes", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sample_rate: take.rate, instrument: new URLSearchParams(location.search).get("instrument") }),
      });
      if (!r.ok) throw new Error(`starting the take: ${r.status}`);
      take.id = (await r.json()).id;
    }
    const r = await fetch(`/api/live-takes/${take.id}/audio?seq=${take.seq}`, {
      method: "POST", headers: { ...foregroundHeader(), "Content-Type": "application/octet-stream" }, body: body.buffer,
    });
    if (!r.ok) throw new Error(`sending the take: ${r.status}`);
    take.seq++;
  }).catch(e => {
    take.failed = true;  // Finish saves the take the other way
    console.info("The take isn't being analysed while you play:", e.message);
  });
  return take.sending;
}

/** The take as one mono 16-bit WAV. */
function takeWav() {
  const pcm = joinPcm(take.chunks, take.length);
  const view = new DataView(new ArrayBuffer(44));
  const text = (at, s) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + 2 * pcm.length, true); text(8, "WAVE");
  text(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, take.rate, true); view.setUint32(28, 2 * take.rate, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, 2 * pcm.length, true);
  return new Blob([view.buffer, pcm.buffer], { type: "audio/wav" });
}

/** Save the take: {url, live} (live: the id of the take processed while it was played), or null if nothing was
 * recorded. */
async function saveTake() {
  stopRecording();
  if (!take.length) return null;
  await sendTake();
  if (!take.failed && take.id) {
    try {
      const r = await fetch(`/api/live-takes/${take.id}/finish`, { method: "POST" });
      const d = await r.json().catch(() => ({}));
      if (r.ok) return { url: d.url, live: d.live };
    } catch { /* save it the other way */ }
  }
  const form = new FormData();
  form.append("audio", takeWav(), "take.wav");
  const response = await fetch("/api/takes", { method: "POST", body: form });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `request failed (${response.status})`);
  return { url: data.url, live: null };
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
  if (!next.searchParams.has("saved") && !next.searchParams.has("file") && timeline.first.track?.file) {
    next.searchParams.set("backing", timeline.first.track.file);
  }
  // The key the take was played in, for /complete's analysis (which otherwise assumes C major): the start page's
  // choice in the URL, else the backing's (picked at random for "Any"), else the key found in the backing track.
  const key = sessionKey ?? timeline.first.key?.whole;
  if (!next.searchParams.get("key") && key) next.searchParams.set("key", key);
  try {
    if (!withoutTake) {
      loading.show("Saving your take");
      const saved = await saveTake();
      if (saved) next.searchParams.set("recording", saved.url);
      if (saved?.live) next.searchParams.set("live", saved.live);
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
  // The position in the layer at the playhead (back to 0:00 at each repeat of a loop, like the ruler) and its length.
  const L = timeline.layerAt(playhead.time);
  const length = L.period ?? (Number.isFinite(L.until) ? L.until - L.origin : audio.duration || 0);
  clock.textContent = `${formatTime(localTime(L, playhead.time))} / ${formatTime(length)}`;
  requestAnimationFrame(frame);
})();
