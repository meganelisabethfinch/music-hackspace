"""Cutting calls on note boundaries (services/loops/notes.py), on synthetic notes: a decaying tone starting at given times."""
import numpy as np
import pytest

from services.loops import notes

SR = 16000


def play(starts, seconds, freq=440.0, decay=5.0):
    """A note at each start time (s): a sine with a hard attack that decays away."""
    t = np.arange(round(seconds * SR)) / SR
    y = np.zeros_like(t)
    for s in starts:
        m = t >= s
        y[m] += np.sin(2 * np.pi * freq * (t[m] - s)) * np.exp(-(t[m] - s) * decay)
    return y.astype(np.float32)


def test_note_starts_finds_each_note():
    found = notes.note_starts(play([0.5, 1.1, 2.0, 3.2], 4.0), SR)
    assert len(found) == 4 and np.allclose(found, [0.5, 1.1, 2.0, 3.2], atol=0.04)


def test_silence_has_no_notes():
    assert len(notes.note_starts(np.zeros(SR * 2, dtype=np.float32), SR)) == 0


def test_a_call_on_a_note_starts_just_before_it_and_ends_before_the_next_one():
    y = play([0.0, 1.2, 2.4, 3.6, 4.8], 6.0)  # a note on each bar line (1.2 s bars)
    cut = notes.cut_call(y, SR, 2.4, 4.8)
    assert cut.start_clean and cut.end_clean
    assert 2.4 - 0.2 < cut.start <= 2.4 and 4.8 - 0.2 < cut.end <= 4.8  # just before the notes at the lines


def test_a_call_that_would_come_in_on_a_ringing_note_waits_for_the_next_one():
    y = play([0.0, 1.0, 2.0, 3.0, 4.0, 5.0], 6.0, decay=1.0)  # long notes: the one from 2.0 still rings at 2.4
    cut = notes.cut_call(y, SR, 2.4, 4.8)
    assert cut.start_clean and 2.7 < cut.start <= 3.0  # it comes in on the note at 3.0


def test_it_waits_at_most_half_the_call_then_reports_it():
    y = play([0.0, 2.0, 4.5], 6.0, decay=0.5)  # nothing starts between 2.4 and 3.6, and a note is ringing
    cut = notes.cut_call(y, SR, 2.4, 4.8)
    assert not cut.start_clean and cut.start == pytest.approx(2.4)


def test_a_note_chopped_off_at_the_end_is_dropped():
    y = play([0.0, 1.0, 2.0, 3.0, 4.0, 5.0], 6.0, decay=1.0)  # a note from 4.0 is ringing when the call ends at 4.5
    cut = notes.cut_call(y, SR, 2.0, 4.5)
    assert cut.end_clean and 3.8 < cut.end <= 4.0  # the call ends before the note that started at 4.0


def test_the_first_bar_keeps_its_start():
    cut = notes.cut_call(play([0.0, 1.2, 2.4], 3.6), SR, 0.0, 2.4)
    assert cut.start == 0.0 and cut.start_clean
