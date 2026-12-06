# Metrics for improvisation quality

Metrics for an amateur improvising over a backing track, computed **from audio** and **live** (rolling
windows with cheap updates). Code: `services/metrics/` (the metrics themselves in `metrics.py`).

## The evidence in brief

- **Only one study ties features to judged quality: [1] (NIME 2015).** It used MIDI jazz piano: 88 solos
  over one 16-bar progression, rated by 4 expert judges. Its best features correlate at |ρ| ≈ 0.54–0.57,
  and they are statistics over the **whole solo** (mean, std, skew), not short windows.
- **[4] shows audio descriptors can predict expert ratings** (musicality r = 0.73), but for students
  playing *notated etudes*, not improvising.
- **[2] gives professional reference ranges** for two harmony metrics. These are descriptive, with no
  ratings attached.
- **[3] gives measures designed for novices**, validated only by simulation (no ratings). It is also the
  source of the **inverted-U** argument: most measures rise with control of a technique, then fall with
  overuse. So show a **range, not "higher is better"**.
- **No public audio dataset of improvisations with quality ratings was found.** Jazz audio corpora
  ([6], FILOSAX, PiJAMA) carry annotations but no ratings. Weighting or validating these metrics will need
  our own ratings; [2]'s live-dial rating method (§4.2) is a template.

## Pre-processing levels

Each metric is tagged with the processing it needs. Lower levels are cheaper and work for more instruments.

| Level | Adds | How | When | Instruments |
|---|---|---|---|---|
| **A** | chroma (12 pitch classes), loudness | STFT per frame (`FeatureExtractor`) ✅ | live | any |
| **B** | note onsets | spectral flux + adaptive peak picking, Bello 2005 / Dixon 2006 (`OnsetDetector`) ✅ | live | any (onset times only, not which notes) |
| **C** | beat grid | beat tracking on the **backing track**: dynamic programming on a spectral-flux envelope (Ellis 2007, as in librosa), tempo from autocorrelation unless the BPM is given (`backing.track_beats`) ✅. [6] used madmom's DBN tracker | offline | n/a |
| **D** | chords, chord-change times, key | chord templates on backing chroma, Fujishima 1999, sevenths as [2]; key by Krumhansl–Schmuckler (`backing.py`) ✅ | offline | n/a |
| **E** | note pitches | YIN (de Cheveigné & Kawahara 2002) per frame, median pitch after each onset (`PitchTracker`, `NoteTracker`) ✅. Alternatives: pYIN; PESTO (streaming, < 10 ms); SwiftF0. CREPE is accurate but heavy, and its smoothing is non-causal | live | **monophonic only**: voice, wind, single-line guitar. Off by default for piano and keys |
| **F** | full polyphonic notes | Onsets-and-Frames-style transcription (piano-specific) or Basic Pitch (general) | **not streaming** | piano reasonable; guitar and others unreliable. **Avoided.** |

Because of this, the harmony and rhythm metrics are designed to need **only A–D**. Chroma counts each
pitch class by energy, so it works for chords and single lines alike, with no transcription. Only the
melody metrics need E.

**Assumption:** the performer is on their own channel, with the backing track in headphones. Backing
leaking into the mic contaminates chroma and onsets, and live source separation is too costly.

## Metrics, by strength of evidence for quality

✅ implemented in `services/metrics/metrics.py` (class name in the notes). All are on by default in
`MetricsEngine`; `/session` shows the four with the strongest evidence (`SESSION_METRICS` in `app.py`).

| # | Metric | What it tells the player | Evidence linked to quality | Other sources | Needs | |
|---|---|---|---|---|---|---|
| 9 | **Swing (beat–upbeat ratio)** | how much you swing your eighths | **strongest group in [1]**: short-swing share, 4 of the top 10 (skew −0.571, mean +0.564, kurtosis −0.553, mean on chords +0.548) | [5] [6] [7] definition and pro values | B + C | ✅ |
| 5 | **Voice leading at chord changes** | whether you carry a guide tone (3rd/7th) across the change | [1]: guide-tone skew −0.564, 1st-difference kurtosis −0.542; pentatonic std −0.546 | — | A + D | ✅ |
| 3b | **Chord-tone consistency** | how steadily you use chord tones (std of #3, long window) | [1]: chord-tone std −0.543 (consistent = better) | — | A + D | ✅ |
| 2 | **Fits the chord** | share of notes in the current chord's scale | [1]: diatonic share mean +0.536 (approximate match, see notes) | [2] pros 0.78–0.83 | A + D | ✅ |
| 7 | **Note density** | how busy you're playing (notes/s) | [1]: mean +0.535 | [3] mean IOI | B | ✅ |
| 14 | **Timing steadiness** | how steady your timing is | [4]: best single score-independent descriptor for musicality (IOI-histogram resolution, adj. R² = 0.18), but on notated etudes | — | B + C | ✅ |
| 10 | **Dynamics** | how much your loudness varies | [4]: amplitude-envelope spikes in the musicality top 10 (etudes) | [3]: novices' velocity entropy much lower than the references | B + attack loudness | ✅ |
| 3 | **Chord tones** | share on the chord's 1-3-5-7 | level not tested; its std is #3b | [2] pros 0.50–0.54 | A + D | ✅ |
| 1 | **In key / chromaticism** | share of notes in the song's key | — | [2] scale match as a ballpark | A + D (key) | ✅ |
| 4 | **Clash notes** | share on avoid tones and dissonant tones | — (defined in [1], not in its top 10) | — | A + D | ✅ |
| 6 | **Match to the backing** | KL divergence between your chroma and the backing's; needs no chord recognition | — | [3] KL divergence | A (+ backing chroma) | ✅ |
| 8 | **Rhythmic variability** | CV of time between notes | — | [3] Fig. 6D; novices 0.6–1.3 | B | ✅ |
| 13 | **Pitch / rhythm variety** | entropy of the notes and rhythms used | — | [3] Figs. 4 and 7; novices ~1.5–2.6 nats | pitch: A · rhythm: B | ✅ |
| 11 | **Interval size** | steps vs. leaps | — | [3] Fig. 6A; novices ~1–3+ semitones | **E** | ✅ |
| 12 | **Repetition** | repeated notes and reused fragments | — | [3] Fig. 6B; [2] §6 n-grams | **E** | ✅ |

Numbering is historical: the old shortlist ran 1 to 13, and 3b and 14 were added from the audio
literature.

**After the session** (`/complete`), the top five rows above (swing, voice leading, chord-tone consistency, fits
the chord, note density) are measured again over the whole take, on the **lead instrument's transcribed notes**
(MuScriptor; Basic Pitch without it) and the backing's madmom chords: `services/improv/quality.py`. Notes are closer
to [1]'s MIDI than chroma, and whole-take statistics are what [1] correlated with the ratings.

## Notes per metric

Classes: 9 `Swing` · 5 `VoiceLeading` (guide mean; pentatonic std) · 3b `Spread(ChordToneShare)` ·
2 `ChordFit` · 7 `NoteDensity` · 14 `TimingSpread` · 10 `Dynamics` · 3 `ChordToneShare` · 1 `InKeyShare` ·
4 `ClashShare` · 6 `BackingMatch` · 8 `RhythmicVariability` · 13 `PitchClassEntropy`, `RhythmEntropy` ·
11 `IntervalSize` · 12 `RepeatedNotes`, `FragmentReuse`. `Spread` gives the std of any metric over a long
window.

**9. Swing.** BUR = duration of the long eighth ÷ the short one, per beat, from the onsets between
consecutive beats ([7]: t_a, a single upbeat t_ab, t_b). 1 = even eighths, 2 = triplet swing. Discard
ratios outside 0.25–4 ([5], used by [6], [7]). Show the rolling median (log2), and its spread over a long
window.
- **References:** piano soloists in [6] §5.3.1 have a density peak at log2 BUR **0.37**. [6]'s ratio
  column disagrees with its log2 column, so use log2. Swing falls with tempo: −0.14 log2 per SD of BPM
  (§5.3.2).
- **Caveats:**
  - [1]'s feature is a share of an IOI histogram (dotted ¾ + ¼ beat), not the BUR. BUR is the audio
    literature's standard equivalent.
  - Onset errors propagate strongly into swing ratios [8].
  - For non-jazz tracks, read it as a style profile.
- **Live update:** O(1) per beat.

**5. Voice leading.** In a ~2-beat window around each chord change (D), take the chroma share on guide
tones (3rd, 7th) **common to both chords** ([1] §3.4.2), plus a pentatonic variant. The value is
undefined when the chords share none, and the series is sparse (one value per change). [1]'s winning
statistics are skew, kurtosis and std, so it is only meaningful over a long window (many changes).

**3b. Chord-tone consistency.** The std of per-segment (e.g. 0.5 s) chord-tone shares over 30–60 s or
the whole session. Lower goes with higher ratings in [1].

**2. Fits the chord / 3. Chord tones.** The chroma share on the current chord's scale or tones, using
the chord-scale system of [2] §5.1. Professionals ([2] Table 1, 8 bebop saxophonists) score 0.78–0.83
and 0.50–0.54.
- **Approximate match:** [1]'s feature 9 counts only notes inside *played chords* ("chd"), and [2]
  measures the share of *time* on symbolic notes. Our version is the share of chroma *energy*, harmonics
  included. Comparable, not identical.

**7. Note density.** Onsets per second in a rolling window. For amateurs, *control* of density probably
matters more than its level (the inverted U).

**14. Timing steadiness.** [4] uses the resolution of the IOI histogram. For improvisation over a band,
we use the std (ms) of the offsets of beat-marking onsets from the beat grid (C) instead, since uniform
note lengths would penalise rhythmic variety.

**10. Dynamics.** The std of onset loudness, measured on the ~40 ms attack window. Absolute level depends on mic gain, so use
variation only, or change relative to the start of the session.

**11, 12. Interval size, repetition.** These need pitch tracking (E), so they are monophonic only.
Octave errors inflate interval size. Repetition is the share of repeated pitches, and the share of
recent interval n-grams (transposition-invariant, [2] §6) already heard in the session.

**13. Variety.** Shannon entropy of the normalised chroma (pitch) or binned IOIs (rhythm). On full
mixes chroma entropy saturates near 1 because harmonics and other instruments leak in; a shorter window
gives more range.

## Windows and summary statistics

[1]'s correlations are with summary statistics over the **whole performance**. So each metric can be
shown at two horizons:
- **Live:** about 4 s, for immediate feedback.
- **Long:** 30–60 s or the session so far, which is what correlates with quality.

Statistics of a metric's time series (mean, std, skew, kurtosis, and the same for its first difference)
update cheaply:

| Statistic | Rolling method | Cost |
|---|---|---|
| mean, std, skew, kurtosis | running sums of x, x², x³, x⁴ (add new, subtract expired); stable variant, resync occasionally | O(1) |
| min, max | monotonic deque | O(1) amortised |
| median | two heaps | O(log n) |
| first difference | previous value, fed into its own running statistics | O(1) |
| entropy | bin counts + running Σ c·log c | O(1) |

**Combining metrics** ([3] Discussion):
- make each measure monotonic;
- use absolute change where direction doesn't matter;
- weight by inverse variance;
- add quadratic terms for the inverted U.

Fitting the weights needs ratings we don't have yet.

## References

- **[1]** Gregorio, Rosen, Caro & Kim, *Descriptors for Perception of Quality in Jazz Piano Improvisation*,
  NIME 2015. [PDF](https://www.nime.org/proceedings/2015/nime2015_331.pdf)
  - **Method:** ~600 MIDI features, of which 227 have p < .05. Top 10 in Table 2 (PDF p. 5). PCA to 8
    dimensions + OLS, LOOCV MAE 0.62 on a 1–7 scale. The reported RMSE (0.59) is lower than the MAE,
    which is impossible, so one figure is a typo.
  - **Conclusion:** harmonic-function features were "consistently among the most informative".
  - **Not usable from audio:** chord asynchrony and chord-only variants (need polyphonic transcription);
    note duration (needs offsets).
- **[2]** Haviv Hakimi, Bhonker & El-Yaniv, *BebopNet: Deep Neural Models for Personalized Jazz
  Improvisations*, ISMIR 2020. [PDF](https://program.ismir2020.net/static/final_papers/132.pdf)
  - Table 1: chord match 0.50–0.54 and scale match 0.78–0.83 for 8 professional saxophonists.
  - §6: n-gram overlap. §4.2: continuous ratings with a live dial (ratings lag the music and are noisy).
- **[3]** Dean, Chmiel, Radnan, Taylor & MacRitchie, *AMMRI: a computational assessment tool for music
  novices' replication and improvisation tasks*, JNMR 51(4–5), 262–277, 2022.
  [doi](https://doi.org/10.1080/09298215.2023.2270973)
  - **Data:** novices aged 65–80; single-line MIDI melodies; validated by simulation, with no quality ratings.
  - **Quality is discussed only as future work:**
    - p. 267: "potentially predictive of … 'quality/accuracy'";
    - pp. 273–274: inverted U, quadratic terms;
    - p. 276: "quality" means achieving a technique.
- **[4]** Georgia Tech student-audition studies on audio, using Florida Bandmasters Association (FBA)
  audition data with ratings of musicality, note accuracy, rhythmic accuracy and tone quality:
  - Wu et al., *Towards the Objective Assessment of Music Performances*, ICMPC 2016:
    score-independent features predict musicality at r = 0.73, R² = 0.53 (alto sax).
  - Vidwans et al., *Objective Descriptors for the Assessment of Student Music Performances*, AES 2017.
  - Gururani, Pati, Wu & Lerch, *Analysis of Objective Descriptors for Music Performance Assessment*,
    ICMPC 2018: Table 3 descriptor rankings; IOI-histogram resolution is the best single descriptor.
  - **Pipeline:** autocorrelation pitch tracker; notes and onsets from the pitch contour.
  - [PDFs](https://musicinformatics.gatech.edu/)
- **[5]** Corcoran & Frieler, *Playing It Straight: Analyzing Jazz Soloists' Swing Eighth-note
  Distributions with the Weimar Jazz Database*, Music Perception 38(4), 372–385, 2021.
  doi:10.1525/mp.2021.38.4.372. Not read directly; cited via [6] and [7].
- **[6]** Cheston, Schlichting, Cross & Harrison, *Jazz Trio Database*, TISMIR 7(1), 144–158, 2024.
  [doi](https://doi.org/10.5334/tismir.186)
  - **Audio pipeline:** source separation; madmom onsets per stem; beats on the mix; beats matched to
    onsets within −1/32 to +1/16 of a note.
  - **Swing:** §5.3.
- **[7]** AMADS `beat_upbeat_ratio`: definition and outlier bounds.
  [docs](https://music-computing.github.io/amads/reference/time/swing)
- **[8]** Dittmar, Pfleiderer & Müller, *Automated Estimation of Ride Cymbal Swing Ratios in Jazz
  Recordings*, ISMIR 2015. Read via its abstract only: onset errors propagate into swing ratios, and a
  log-lag autocorrelation avoids onset detection.
- **Methods:** Fujishima 1999 (chord templates); Bello et al. 2005 and Dixon 2006 (onset detection);
  BeatNet (ISMIR 2021), BEAST, Beat This! Live (online beat tracking); pYIN, CREPE, PESTO, SwiftF0
  (pitch tracking); Basic Pitch (polyphonic transcription).
