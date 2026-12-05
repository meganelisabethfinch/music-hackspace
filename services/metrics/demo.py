"""Live demo: play an audio file (or listen to the microphone) and plot the metrics as they update.

    python -m services.metrics.demo --file take.wav --instrument guitar
    python -m services.metrics.demo --file solo.wav --backing backing.wav --instrument guitar
    python -m services.metrics.demo --live --backing backing.wav --instrument voice

The audio is fed to MetricsEngine block by block from the playback (or recording) callback, as it is heard,
so the metrics are computed on a rolling basis exactly as they would be for live input.

--backing is analysed for chords before starting; it enables the chord metrics. With --file and no
--backing, the file itself is analysed (fine for a solo-plus-band mix, but the band then also counts as
"the player"). With --live --backing, the backing track is played while the microphone is recorded.

The window shows one dial per metric with its live value (all metrics the inputs allow, or --metrics).
"""
import argparse
import queue

import matplotlib.pyplot as plt
import numpy as np

from services.metrics import backing as backing_analysis
from services.metrics.engine import MetricsEngine
from services.metrics.features import INSTRUMENT_RANGES

BLOCK = 1024  # audio callback size in samples


def read_audio(path: str):
    import soundfile as sf

    return sf.read(path, dtype="float32", always_2d=True)


def file_source(audio: np.ndarray, sr: int, q: "queue.Queue"):
    """Plays the audio; every block that goes to the speakers is also queued for the metrics."""
    import sounddevice as sd

    pos = 0

    def callback(outdata, frames, _time, _status):
        nonlocal pos
        chunk = audio[pos:pos + frames]
        pos += frames
        outdata[:len(chunk)] = chunk
        outdata[len(chunk):] = 0
        if len(chunk):
            q.put(chunk.mean(axis=1))
        if len(chunk) < frames:
            raise sd.CallbackStop

    return sd.OutputStream(samplerate=sr, channels=audio.shape[1], dtype="float32", blocksize=BLOCK,
                           callback=callback)


def mic_source(q: "queue.Queue", backing_audio=None, backing_sr=None):
    """Records the microphone; if backing audio is given, plays it at the same time (headphones!)."""
    import sounddevice as sd

    if backing_audio is None:
        sr = int(sd.query_devices(kind="input")["default_samplerate"])
        return sd.InputStream(samplerate=sr, channels=1, dtype="float32", blocksize=BLOCK,
                              callback=lambda indata, *_: q.put(indata[:, 0].copy())), sr

    pos = 0

    def callback(indata, outdata, frames, _time, _status):
        nonlocal pos
        chunk = backing_audio[pos:pos + frames]
        pos += frames
        outdata[:len(chunk)] = chunk
        outdata[len(chunk):] = 0
        q.put(indata[:, 0].copy())
        if len(chunk) < frames:
            raise sd.CallbackStop

    return sd.Stream(samplerate=backing_sr, channels=(1, backing_audio.shape[1]), dtype="float32",
                     blocksize=BLOCK, callback=callback), backing_sr


class Dials:
    """One dial per metric, showing its live value."""

    def __init__(self, engine: MetricsEngine, title: str):
        self.engine = engine
        self.metrics = engine.metrics
        self.title = title
        n = len(self.metrics)
        cols = min(n, 6)
        rows = -(-n // cols)
        self.fig, axes = plt.subplots(rows, cols, figsize=(2.8 * cols, 2.6 * rows), squeeze=False)
        for ax in axes.flat[n:]:
            ax.axis("off")
        self.fig.suptitle(title)
        self.fills, self.readouts = [], []
        arc = np.linspace(np.pi, 0, 100)
        for i, (ax, m) in enumerate(zip(axes.flat, self.metrics)):
            ax.plot(np.cos(arc), np.sin(arc), color="0.85", lw=12, solid_capstyle="butt")
            lo, hi = m.range
            for frac in (0, 0.5, 1):
                a = np.pi * (1 - frac)
                ax.text(1.25 * np.cos(a), 1.25 * np.sin(a), f"{lo + frac * (hi - lo):g}",
                        ha="center", va="center", fontsize=8, color="0.4")
            self.fills.append(ax.plot([], [], color=f"C{i}", lw=12, solid_capstyle="butt")[0])
            self.readouts.append(ax.text(0, 0.1, "—", ha="center", fontsize=13, fontweight="bold"))
            ax.set_title(m.label, fontsize=9)
            ax.set(xlim=(-1.4, 1.4), ylim=(-0.2, 1.4), aspect="equal")
            ax.axis("off")
        self.fig.tight_layout()

    def draw(self) -> None:
        for m, fill, readout in zip(self.metrics, self.fills, self.readouts):
            value = m.value
            if value is None:
                fill.set_data([], [])
                readout.set_text("—")
                continue
            lo, hi = m.range
            arc = np.linspace(np.pi, np.pi * (1 - np.clip((value - lo) / (hi - lo), 0, 1)), 100)
            fill.set_data(np.cos(arc), np.sin(arc))
            readout.set_text(f"{value:.2f}" if abs(value) < 100 else f"{value:.0f}")
        self.fig.suptitle(f"{self.title}   (t = {self.engine.time:.1f}s)")
        self.fig.canvas.draw_idle()

    @property
    def open(self) -> bool:
        return plt.fignum_exists(self.fig.number)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", help="audio file to play (wav, flac, …)")
    source.add_argument("--live", action="store_true", help="listen to the default input device")
    parser.add_argument("--backing", help="backing track: analysed for chords (enables chord metrics)")
    parser.add_argument("--instrument", default="other", choices=sorted(INSTRUMENT_RANGES))
    parser.add_argument("--window", type=float, default=4.0, help="rolling window in seconds")
    parser.add_argument("--fps", type=float, default=20.0, help="plot refresh rate")
    parser.add_argument("--metrics", nargs="+", help="metric names to show (default: all available)")
    parser.add_argument("--bpm", type=float, help="backing-track tempo, if known (otherwise estimated)")
    args = parser.parse_args()

    backing_path = args.backing or args.file
    backing_audio, backing_sr, backing = None, None, None
    if backing_path:
        backing_audio, backing_sr = read_audio(backing_path)
        backing = backing_analysis.analyse(backing_audio.mean(axis=1), backing_sr, bpm=args.bpm)

    q: "queue.Queue" = queue.Queue()
    if args.file:
        audio, sr = (backing_audio, backing_sr) if backing_path == args.file else read_audio(args.file)
        stream = file_source(audio, sr, q)
    else:
        stream, sr = mic_source(q, backing_audio, backing_sr)

    engine = MetricsEngine(sr, args.instrument, args.window, backing=backing, metrics=args.metrics)
    title = args.file.rsplit("/", 1)[-1] if args.file else "Microphone"
    dash = Dials(engine, title)
    plt.show(block=False)

    try:
        with stream:
            while dash.open and (stream.active or not q.empty()):
                while True:
                    try:
                        engine.push(q.get_nowait())
                    except queue.Empty:
                        break
                dash.draw()
                plt.pause(1 / args.fps)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
