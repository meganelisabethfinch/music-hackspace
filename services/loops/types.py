"""Plain data for a session loop: key, tempo grid, call-and-response pattern, sections, and the finished loop."""
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# Same spelling as the start page's ROOTS (start-page/src/lib/jam.ts).
NOTE_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
_ALIASES = {"C#": 1, "D#": 3, "Gb": 6, "G#": 8, "A#": 10, "Cb": 11, "B#": 0, "E#": 5, "Fb": 4}

TRADING_BARS = (1, 2, 4)
MAX_LOOP_SECONDS = 110.0  # the model tops out around 120 s; keep headroom
MAX_SECTIONS = 4          # different sections in one track (each is generated separately); then the track repeats


class LoopError(ValueError):
    """A request that can't be turned into a loop (bad key, tempo, length)."""


@dataclass(frozen=True)
class Key:
    root: int  # pitch class, C = 0
    mode: str  # "major" | "minor"

    @staticmethod
    def parse(text: str) -> "Key":
        """'E major', 'F# minor', 'Bb major' -> Key."""
        try:
            name, mode = text.split()
        except ValueError:
            raise LoopError(f"key must look like 'E major', got {text!r}")
        name = name[0].upper() + name[1:]
        root = NOTE_NAMES.index(name) if name in NOTE_NAMES else _ALIASES.get(name)
        if root is None or mode.lower() not in ("major", "minor"):
            raise LoopError(f"unknown key {text!r}")
        return Key(root, mode.lower())

    def __str__(self) -> str:
        return f"{NOTE_NAMES[self.root]} {self.mode}"

    def relative(self) -> "Key":
        return Key((self.root + 9) % 12, "minor") if self.mode == "major" else Key((self.root + 3) % 12, "major")


@dataclass(frozen=True)
class Grid:
    bpm: float
    key: Key
    beats_per_bar: int = 4

    def __post_init__(self):
        if not 40 <= self.bpm <= 240:
            raise LoopError(f"tempo {self.bpm} BPM is outside 40-240")

    @property
    def bar_seconds(self) -> float:
        return self.beats_per_bar * 60.0 / self.bpm

    def seconds(self, bars: float) -> float:
        return bars * self.bar_seconds


@dataclass(frozen=True)
class Region:
    """A span of the loop in seconds. For calls, `variation` says which of the cycling phrases it is."""
    start: float
    end: float
    bars: Tuple[int, int]  # 1-based first and last bar
    variation: Optional[int] = None

    def to_json(self) -> dict:
        d = {"start": round(self.start, 4), "end": round(self.end, 4), "bars": list(self.bars)}
        if self.variation is not None:
            d["variation"] = self.variation
        return d


@dataclass(frozen=True)
class CallPattern:
    """Trading: the call plays `bars` bars, then the player answers for `bars` bars.
    `variations` different calls play in turn, then the loop (and the calls) repeat."""
    bars: int = 2
    instrument: str = "guitar"
    variations: int = 2

    def __post_init__(self):
        if self.bars not in TRADING_BARS:
            raise LoopError(f"trading bars must be one of {TRADING_BARS}, got {self.bars}")
        if self.variations < 1:
            raise LoopError("variations must be at least 1")

    @property
    def cycle_bars(self) -> int:
        return 2 * self.bars * self.variations

    def calls(self, grid: Grid) -> List[Region]:
        return [self._region(grid, 2 * i * self.bars, i) for i in range(self.variations)]

    def gaps(self, grid: Grid) -> List[Region]:
        return [self._region(grid, (2 * i + 1) * self.bars) for i in range(self.variations)]

    def _region(self, grid: Grid, first_bar: int, variation: Optional[int] = None) -> Region:
        return Region(grid.seconds(first_bar), grid.seconds(first_bar + self.bars),
                      (first_bar + 1, first_bar + self.bars), variation)


def default_variations(bars: int, min_loop_bars: int = 8) -> int:
    """Enough different calls that the loop is at least `min_loop_bars` long: 1s -> 4, 2s -> 2, 4s -> 2."""
    return max(2, -(-min_loop_bars // (2 * bars)))


@dataclass(frozen=True)
class Style:
    """What the backing should sound like. `prompt` is sent to the model as is."""
    prompt: str
    artists: Tuple[str, ...] = ()
    genres: Tuple[str, ...] = ()


@dataclass(frozen=True)
class LoopSpec:
    style: Style
    grid: Grid
    instrument: str  # the player's instrument (session-page ids: guitar, piano, sax, ...)
    call: Optional[CallPattern] = None  # None = play-along mode, backing only
    bars: int = 8  # loop length when there is no call; with a call the loop is one call cycle
    seed: Optional[int] = None
    # Sections: each is its own loop (a steady groove, own seed) repeated for section_bars, and each joins the
    # next (the last joins the first) through an inpainted transition. 1 = a single loop, no transitions.
    sections: int = 1
    section_bars: Optional[int] = None  # a multiple of loop_bars; None = loop_bars

    @property
    def loop_bars(self) -> int:
        """One section's loop (the unit that is generated)."""
        return self.call.cycle_bars if self.call else self.bars

    @property
    def bars_per_section(self) -> int:
        return self.section_bars or self.loop_bars

    @property
    def total_bars(self) -> int:
        return self.sections * self.bars_per_section

    @property
    def seconds(self) -> float:
        return self.grid.seconds(self.loop_bars)

    def validate(self) -> None:
        if not 1 <= self.sections <= MAX_SECTIONS:
            raise LoopError(f"sections must be 1-{MAX_SECTIONS}, got {self.sections}")
        if self.bars_per_section % self.loop_bars:
            raise LoopError(f"section length {self.bars_per_section} bars is not a whole number of "
                            f"{self.loop_bars}-bar loops")
        if self.seconds > MAX_LOOP_SECONDS:
            raise LoopError(f"loop would be {self.seconds:.0f} s ({self.loop_bars} bars at {self.grid.bpm:g} BPM); "
                            f"the limit is {MAX_LOOP_SECONDS:.0f} s. Use fewer bars or a faster tempo.")


@dataclass
class LoopCheck:
    """Measured on the generated audio. `None` means not measured."""
    bpm_found: Optional[float] = None
    bpm_ok: Optional[bool] = None
    key_found: Optional[str] = None
    key_ok: Optional[bool] = None
    key_fit: Optional[float] = None  # backing: share of pitch energy on the key's scale notes
    backing_attempts: Optional[int] = None
    lead_key: Optional[str] = None  # the key the calls were made in and checked against: the backing's (None for drums)
    call_key_fits: Optional[List[float]] = None  # one per call variation, after retries
    calls_in_key: Optional[bool] = None  # None for drums (no key)
    calls_on_tempo: Optional[bool] = None  # every call's solo take is on the target tempo
    calls_clean: Optional[bool] = None  # every call comes in on a note and ends without chopping one off
    call_attempts: Optional[int] = None  # solo takes used for the calls
    tail_ok: Optional[bool] = None  # backing's last bar isn't fading out (the model likes to write an ending)

    def to_json(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class Loop:
    id: str
    spec: LoopSpec
    backend: str
    sample_rate: int
    seconds: float
    backing_path: str
    mix_path: str
    call_path: Optional[str] = None
    calls: List[Region] = field(default_factory=list)
    gaps: List[Region] = field(default_factory=list)
    sections: List[Region] = field(default_factory=list)     # variation = section index (0-based)
    transitions: List[Region] = field(default_factory=list)  # inpainted joins; the last one leads back to the start
    prompts: dict = field(default_factory=dict)
    check: LoopCheck = field(default_factory=LoopCheck)
    warnings: List[str] = field(default_factory=list)
    timings: dict = field(default_factory=dict)  # seconds spent per step

    def to_json(self, url_for_path=lambda p: p) -> dict:
        s = self.spec
        return {
            "id": self.id, "backend": self.backend, "seed": s.seed,
            "bpm": s.grid.bpm, "key": str(s.grid.key), "bars": s.total_bars, "seconds": round(self.seconds, 4),
            "loop_bars": s.loop_bars, "section_bars": s.bars_per_section,
            "bar_seconds": s.grid.bar_seconds, "instrument": s.instrument,
            "trading_bars": s.call.bars if s.call else None,
            "backing_url": url_for_path(self.backing_path),
            "call_url": url_for_path(self.call_path) if self.call_path else None,
            "mix_url": url_for_path(self.mix_path),
            "call_regions": [r.to_json() for r in self.calls],
            "gap_regions": [r.to_json() for r in self.gaps],
            "section_regions": [r.to_json() for r in self.sections],
            "transition_regions": [r.to_json() for r in self.transitions],
            "prompts": self.prompts, "check": self.check.to_json(), "warnings": self.warnings,
            "timings": {k: round(v, 2) for k, v in self.timings.items()},
        }
