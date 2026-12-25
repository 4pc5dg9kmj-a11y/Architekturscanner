"""Tests:  python -m pytest tests"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from notenscanner import harmony, pipeline, rhythm, score
from notenscanner.rhythm import QNote
from notenscanner.transcribe import Note, remove_ghost_octaves


def test_spell_follows_key_signature():
    assert harmony.spell(70, sharps=-2) == "B-4"   # B-Dur: b
    assert harmony.spell(70, sharps=2) == "A#4"    # D-Dur: ais
    assert harmony.spell(60, sharps=0) == "C4"
    assert harmony.spell(61, sharps=-1) == "C#4"   # F-Dur/d-Moll: cis, nicht des
    assert harmony.spell(63, sharps=-1) == "E-4"
    assert harmony.spell(71, sharps=-6) == "C-5"   # Ges-Dur: ces
    assert harmony.spell(60, sharps=7) == "B#3"    # Cis-Dur: his


def test_line_decoder_ignores_vibrato_and_octave_blips():
    from notenscanner.transcribe import Activations, decode_line, drop_bleed

    frames = np.full((300, 88), 0.02)
    frames[20:120, 60 - 21] = 0.8
    frames[60:65, 61 - 21] = 0.85                  # Vibrato-Ausschlag
    frames[80:86, 72 - 21] = 0.9                   # kurz in die Oktave gekippt
    frames[150:250, 64 - 21] = 0.8
    act = Activations(frames, np.zeros_like(frames), np.arange(300) * 256 / 22050)
    notes = decode_line(act, 41, 84)
    assert [n.pitch for n in notes] == [60, 64]

    y = np.ones(300 * 256, np.float32)
    y[:130 * 256] = 0.01                           # erste Note ist nur Uebersprechen
    assert [n.pitch for n in drop_bleed(notes, y)] == [64]


def test_band_mode_keeps_voice_and_bass_apart(tmp_path, monkeypatch):
    from notenscanner import audio

    t = np.arange(22050 * 6) / 22050
    def tone(midi):
        f = 440 * 2 ** ((midi - 69) / 12)
        pulse = np.exp(-3 * (t % 0.5))
        return (0.4 * pulse * (np.sin(2 * np.pi * f * t) + .4 * np.sin(4 * np.pi * f * t))).astype("f4")
    import soundfile as sf
    paths = {}
    for name, midi in (("vocals", 69), ("bass", 41), ("other", 60), ("drums", 45)):
        paths[name] = tmp_path / f"{name}.wav"
        sf.write(paths[name], tone(midi), 22050)
    monkeypatch.setattr(audio, "separate", lambda *_: audio.Stems(paths))
    if importlib.util.find_spec("basic_pitch") is None:
        pytest.skip("Modell fehlt")
    res = pipeline.run(paths["vocals"], tmp_path / "out", pipeline.Options(arrangement="band"),
                       pdf=False)
    from music21 import converter

    parts = converter.parse(str(res.musicxml)).parts
    assert [p.partName for p in parts] == ["Gesang", "Klavier", "Klavier", "Bass"]
    pitches = [{x.midi for x in p.recurse().pitches} for p in
               (parts[0].recurse().getElementsByClass("Note").stream(),
                parts[3].recurse().getElementsByClass("Note").stream())]
    assert pitches == [{69}, {41}]


def test_detect_key_major_and_minor():
    c_major = [QNote(i, 1, p, 0.8) for i, p in enumerate([60, 62, 64, 65, 67, 69, 71, 72, 67, 64, 60])]
    assert harmony.detect_key(c_major) == ("C", 0)
    a_minor = [QNote(i, 1, p, 0.8) for i, p in enumerate([57, 60, 64, 57, 59, 60, 62, 64, 56, 57, 69, 57])]
    name, sharps = harmony.detect_key(a_minor)
    assert name == "a" and sharps == 0


def test_chord_names():
    assert harmony.chord_name([QNote(0, 2, p, 0.8) for p in (48, 64, 67)], 0) == "C"
    assert harmony.chord_name([QNote(0, 2, p, 0.8) for p in (45, 60, 64)], 0) == "Am"
    assert harmony.chord_name([QNote(0, 2, p, 0.8) for p in (43, 59, 62, 65)], 0) == "G7"
    assert harmony.chord_name([QNote(0, 2, p, 0.8) for p in (46, 62, 65)], -1) == "B-"


def test_quantize_follows_beats():
    beats = np.arange(0, 10, 0.5)  # 120 BPM
    grid = rhythm.BeatGrid(beats, 120, 4, 0)
    notes = [Note(0.01, 0.49, 60, 0.8), Note(0.52, 0.74, 62, 0.8), Note(0.76, 1.0, 64, 0.8)]
    q = rhythm.quantize(notes, grid)
    assert [(n.offset, n.dur) for n in q] == [(0.0, 1.0), (1.0, 0.5), (1.5, 0.5)]


def test_quantize_starts_bar_at_downbeat():
    beats = np.arange(0, 10, 0.5)
    grid = rhythm.BeatGrid(beats, 120, 4, 1)   # die "1" liegt auf Schlag 1
    q = rhythm.quantize([Note(0.0, 0.5, 60, 0.8), Note(0.5, 1.0, 62, 0.8)], grid)
    # Auftakt: erster Ton auf Zaehlzeit 4 des (leeren) ersten Takts
    assert q[0].offset == 3.0 and q[1].offset == 4.0


def test_ghost_octave_below_is_removed_but_real_octave_kept():
    notes = [Note(0, 1, 72, 0.8), Note(0.01, 1, 60, 0.3),     # Geist
             Note(2, 3, 72, 0.7), Note(2.0, 3, 60, 0.7)]      # echte Oktave
    kept = remove_ghost_octaves(notes)
    assert [(n.start, n.pitch) for n in kept] == [(0, 72), (2, 72), (2.0, 60)]


def test_events_close_small_gaps_and_limit_polyphony():
    notes = [QNote(0, 0.75, 60, 0.8), QNote(1, 1, 62, 0.8)]
    ev = score.to_events(notes, "chords", 5)
    assert ev[0] == (0, 1, [60])
    many = [QNote(0, 1, p, v) for p, v in [(60, .9), (64, .8), (67, .7), (70, .2), (72, .6)]]
    assert score.to_events(many, "chords", 3)[0][2] == [60, 64, 67]


def test_melody_extraction_skips_lower_notes_under_held_tone():
    notes = [QNote(0, 2, 79, 0.8), QNote(0, 1, 64, 0.6), QNote(1, 1, 64, 0.6), QNote(2, 1, 81, 0.8)]
    melody, accomp = score.extract_melody(notes)
    assert [n.pitch for n in melody] == [79, 81]
    assert len(accomp) == 2


def test_melody_prefers_upper_voice_over_louder_accompaniment():
    notes = [QNote(0, 1, 73, 0.5), QNote(0, 1, 64, 0.6), QNote(0, 1, 57, 0.8)]
    assert [n.pitch for n in score.extract_melody(notes)[0]] == [73]


def test_chord_symbols_do_not_add_rests(tmp_path):
    """Symbole mitten im Takt hatten Pausen erzeugt, die ueber den Noten lagen."""
    from music21 import converter

    roots = [48, 53, 55, 57]           # Akkordwechsel alle zwei Schlaege
    melody = [QNote(i, 1, 72 + i % 3, 0.8) for i in range(16)]
    chords = [QNote(i * 2, 2, roots[i % 4] + d, 0.8) for i in range(8) for d in (0, 4, 7)]
    sc = score.build_score(score.ScoreSpec("T", "", 100, 4, "C", 0, staves=[
        score.StaffSpec("Melodie", melody, "treble", "top"),
        score.StaffSpec("Klavier", chords, "bass", group="Klavier")]))
    path = tmp_path / "t.musicxml"
    sc.write("musicxml", fp=str(path))
    part = converter.parse(str(path)).parts[0]
    symbols = list(part.recurse().getElementsByClass("ChordSymbol"))
    assert {float(c.offset) for c in symbols} == {0.0, 2.0}
    assert not list(part.recurse().getElementsByClass("Rest"))
    assert not list(part.recurse().getElementsByClass("Voice"))


def test_chord_sequence_ignores_passing_notes_and_stays_in_key():
    song = [(53, 57, 60), (58, 62, 65), (60, 64, 67), (53, 57, 60)]      # F Bb C F
    notes = [QNote(i * 2, 2, p, 0.7) for i, c in enumerate(song) for p in c]
    notes += [QNote(i * 2, 2, c[0] - 12, 0.7) for i, c in enumerate(song)]
    notes += [QNote(0.5, 0.5, 66, 0.5), QNote(3, 0.5, 71, 0.5)]           # Stoertoene
    assert harmony.chord_sequence(notes, [0, 2, 4, 6, 8], -1) == ["F", "B-", "C", "F"]


def test_leadsheet_chords_use_accompaniment():
    """Akkorde wurden im Leadsheet nur aus der Melodie geraten."""
    melody = [QNote(i, 1, 72, 0.8) for i in range(4)]
    accomp = [QNote(0, 4, p, 0.8) for p in (41, 53, 57, 60)]
    sc = score.build_score(score.ScoreSpec("T", "", 100, 4, "F", -1, staves=[
        score.StaffSpec("Melodie", melody, "treble", "top")], harmony_notes=melody + accomp))
    assert [c.figure for c in sc.recurse().getElementsByClass("ChordSymbol")] == ["F"]


def test_german_key_labels():
    assert [pipeline._key_label(k) for k in ("A-", "f#", "B-", "B", "e-")] == \
        ["As-Dur", "fis-Moll", "B-Dur", "H-Dur", "es-Moll"]


def test_build_score_has_measures_and_parts():
    notes = [QNote(i * 0.5, 0.5, 60 + (i % 8), 0.7) for i in range(32)]
    bass = [QNote(i * 4.0, 4, 48, 0.7) for i in range(4)]
    spec = score.ScoreSpec("Test", "", 100, 4, "C", 0, staves=[
        score.StaffSpec("Melodie", notes, "treble", "top"),
        score.StaffSpec("Klavier", [], "treble", group="Klavier"),
        score.StaffSpec("Klavier", bass, "bass", group="Klavier"),
    ])
    sc = score.build_score(spec)
    assert len(sc.parts) == 3
    assert len(sc.parts[0].getElementsByClass("Measure")) == 4


# --- Ende-zu-Ende: synthetisches Lied mit bekannter Melodie --------------------

def _synth_song(path: Path, bpm: float = 100.0) -> list[int]:
    import soundfile as sf

    sr, beat = 22050, 60 / bpm
    melody = [72, 74, 76, 77, 79, 77, 76, 74, 72, 76, 79, 84, 79, 76, 72, 72]
    y = np.zeros(int((len(melody) + 2) * beat * sr))
    for i, m in enumerate(melody):
        t = np.arange(int(beat * 0.9 * sr)) / sr
        f = 440 * 2 ** ((m - 69) / 12)
        tone = np.exp(-t * 3) * (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t))
        s = int(i * beat * sr)
        y[s:s + len(tone)] += 0.5 * tone
    sf.write(path, y, sr)
    return melody


needs_model = pytest.mark.skipif(importlib.util.find_spec("basic_pitch") is None,
                                 reason="Modell (basic-pitch) fehlt")


@needs_model
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg fehlt")
def test_end_to_end_mp3(tmp_path):
    wav = tmp_path / "lied.wav"
    melody = _synth_song(wav)
    mp3 = tmp_path / "lied.mp3"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), str(mp3)], check=True)

    res = pipeline.run(mp3, tmp_path / "out", pipeline.Options(arrangement="leadsheet"),
                       pdf=False)
    assert res.musicxml.exists() and res.midi.exists()
    assert abs(res.bpm - 100) < 5
    assert res.key == "C-Dur"

    from music21 import converter

    sc = converter.parse(str(res.musicxml))
    got = [n.pitch.midi for n in sc.parts[0].recurse().notes if n.isNote]
    hits = sum(a == b for a, b in zip(got, melody))
    assert hits >= 0.8 * len(melody), got


@needs_model
def test_note_sounding_until_the_very_end():
    """Ein Ton, der erst am Dateiende abbricht, darf nicht zum Absturz fuehren."""
    from notenscanner.transcribe import transcribe

    t = np.arange(22050 * 2) / 22050
    y = np.concatenate([np.zeros(4000), 0.5 * np.sin(2 * np.pi * 440 * t)]).astype(np.float32)
    assert 69 in {n.pitch for n in transcribe(y)}


def test_no_fragile_dependencies_are_imported():
    """librosa/numba/resampy haben neue Installationen lahmgelegt (pkg_resources)."""
    code = ("import sys, notenscanner.pipeline, notenscanner.transcribe as t; t._session();"
            "bad = {'librosa', 'numba', 'resampy', 'basic_pitch', 'pkg_resources'};"
            "sys.exit(', '.join(bad & set(sys.modules)) or 0)")
    if importlib.util.find_spec("basic_pitch") is None:
        code = code.replace("t._session();", "")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=Path(__file__).parent.parent)
    assert proc.returncode == 0, proc.stderr


# --- Rhythmus: Takt und "Eins" -------------------------------------------------

def _pattern(bpm: float, meter: int, pickup: int, bars: int = 12):
    """Bass + Akkordwechsel auf der Eins, Melodie auf jedem Schlag."""
    beat = 60 / bpm
    notes, chords = [], [(48, 64, 67), (53, 65, 69), (55, 62, 71), (48, 64, 67)]
    for i in range(bars * meter + pickup):
        t = 0.3 + i * beat
        k = i - pickup
        notes.append(Note(t, t + beat * .9, 72 + i * 5 % 7, 0.6))
        if k >= 0 and k % meter == 0:
            notes += [Note(t, t + beat * meter * .95, p, 0.6) for p in chords[k // meter % 4]]
    y = np.zeros(int((notes[-1].end + 1) * 22050), np.float32)
    for n in notes:
        a = int(n.start * 22050)
        y[a:a + 2000] += 0.2 * np.hanning(2000) * np.sin(np.arange(2000) * 0.05 * n.pitch / 60)
    return y, notes


def test_fast_pulse_of_a_ballad_is_notated_at_half_tempo():
    """Achtel-Puls mit Akkordwechsel alle 4 Schlaege: 84 BPM, nicht 168."""
    y, notes = _pattern(168, 8, 0)
    assert abs(rhythm.build_grid(y, notes).bpm - 84) < 2


@pytest.mark.parametrize("bpm", [84, 120])
@pytest.mark.parametrize("meter,pickup", [(4, 0), (4, 1), (4, 3), (3, 0), (3, 1)])
def test_meter_tempo_and_pickup(bpm, meter, pickup):
    y, notes = _pattern(bpm, meter, pickup)
    grid = rhythm.build_grid(y, notes)
    assert abs(grid.bpm / bpm - 1) < 0.02
    assert grid.beats_per_bar == meter
    q = rhythm.quantize(notes, grid)
    basses = [n.offset for n in q if n.pitch < 60]
    assert all(b % meter == 0 for b in basses)


def test_given_tempo_is_used():
    y, notes = _pattern(120, 4, 0)
    assert abs(rhythm.build_grid(y, notes, bpm=60).bpm - 60) < 1.5


def _beats(n, gap=0.5):
    return np.arange(n) * gap


def test_bar_tracking_finds_inserted_half_bar():
    """Eingeschobener 2/4-Takt: Danach muss die "Eins" weiter stimmen."""
    strength = np.full(162, -0.5)
    ones = list(range(0, 80, 4)) + list(range(82, 162, 4))      # Takt ab 80 hat nur 2 Schlaege
    ones.insert(20, 80)
    strength[ones] = 1.5
    bars, _ = rhythm.track_bars(strength, 4)
    lengths = np.diff(bars)
    assert (lengths == 2).sum() == 1 and set(lengths) == {2, 4}
    assert bars[0] == 0 and bars[-1] == ones[-1]
    # Ohne Kurztakt bleibt die Zaehlung starr
    regular = np.full(160, -0.5)
    regular[::4] = 1.5
    assert set(np.diff(rhythm.track_bars(regular, 4)[0])) == {4}


def test_irregular_bars_become_time_signature_changes():
    notes = [QNote(float(i), 1, 60 + i % 5, 0.8) for i in range(14)]
    sc = score.build_score(score.ScoreSpec(
        "T", "", 100, 4, "C", 0, staves=[score.StaffSpec("M", notes, "treble", "top")],
        bars=[(0.0, 4), (4.0, 2), (6.0, 4), (10.0, 4)]))
    measures = list(sc.parts[0].getElementsByClass("Measure"))
    assert [m.duration.quarterLength for m in measures] == [4, 2, 4, 4]
    assert len(sc.recurse().getElementsByClass("ChordSymbol")) > 0


def test_offbeat_grid_moves_to_bass_notes():
    beats = _beats(40)
    changes = beats[:-1] + 0.25                                  # Bass immer auf "und"
    assert np.allclose(rhythm._fix_offbeat(beats, changes)[1:], changes)
    assert np.array_equal(rhythm._fix_offbeat(beats, beats[1:]), beats)


def test_sung_notes_prefer_simple_rhythm():
    grid = rhythm.BeatGrid(_beats(20), 120, 4, 0)
    sung = [0.0, 0.58, 1.14, 1.5, 1.86, 3.13]                    # gemeint: 0 .5 1 1.5 2 3
    notes = [Note(t / 2, t / 2 + 0.2, 65, 0.8) for t in sung]
    assert [n.offset for n in rhythm.quantize(notes, grid, line=True)] == [0, .5, 1, 1.5, 2, 3]


def test_second_voice_only_in_duets():
    from notenscanner.transcribe import Activations, decode_line, decode_second_line, sort_voices

    frames = np.full((800, 88), 0.02)
    frames[20:400, 67 - 21] = 0.8
    frames[400:780, 69 - 21] = 0.8
    act = Activations(frames, np.zeros_like(frames), np.arange(800) * 256 / 22050)
    first = decode_line(act, 41, 84)
    assert decode_second_line(act, first, 41, 84) == []
    frames[20:400, 76 - 21] = 0.7                                # zweite Stimme darueber
    frames[400:780, 60 - 21] = 0.7                               # und darunter
    second = decode_second_line(act, first, 41, 84)
    upper, lower = sort_voices(first, second)
    assert [n.pitch for n in upper] == [76, 69] and [n.pitch for n in lower] == [67, 60]


def test_low_instrument_fills_are_not_sung():
    from notenscanner.transcribe import drop_fills

    line = [Note(i * 0.5, i * 0.5 + 0.4, p, 0.8) for i, p in enumerate((69, 71, 56, 56, 68, 57))]
    assert [n.pitch for n in drop_fills(line)] == [69, 71, 68, 57]


def test_pdf_chord_line_keeps_time_over_empty_bars():
    """musicxml2ly schob Akkorde nach Pausentakten zusammen; eigene Zeile zaehlt richtig."""
    melody = [QNote(12, 4, 69, 0.8)]                             # drei leere Takte voraus
    accomp = [QNote(4 * i, 4, p, 0.8) for i, c in
              enumerate(((54, 57, 61), (57, 61, 64), (59, 62, 66), (52, 56, 59))) for p in c]
    spec = score.ScoreSpec("T", "", 100, 4, "f#", 3, staves=[
        score.StaffSpec("Gesang", melody, "treble", "voice")], harmony_notes=accomp)
    chords = score.chord_symbols(spec)
    assert sum(c[2] for c in chords) == 16
    assert pipeline._lily_chords(chords) == r"\chordmode { fis4*4:m a4*4 b4*4:m e4*4 }"
    assert pipeline._lily_chords([(0, 0, 2.0, None), (0, 2, 2.0, "E-maj7")]) == \
        r"\chordmode { s4*2 ees4*2:maj7 }"


def test_repeated_verses_correct_each_other_but_keep_real_differences():
    rng = np.random.default_rng(1)
    verse = [(0, 4, 7), (9, 0, 4), (5, 9, 0), (7, 11, 2), (2, 5, 9), (7, 11, 2), (4, 7, 11), (9, 0, 4)] * 2
    names = ["C", "Am", "F", "G", "Dm", "G", "Em", "Am"] * 2
    prog = [list(verse) for _ in range(4)]
    prog[2][5], wanted = (5, 9, 0), names * 4                    # eine echte Abweichung: F statt G
    wanted[2 * 16 + 5] = "F"
    notes = []
    for k, chord in enumerate(c for v in prog for c in v):
        notes += [QNote(2 * k, 2, 60 + p, 0.7) for p in chord if rng.random() > 0.3]
        notes += [QNote(2 * k, 2, 36 + chord[0], 0.7)]
        notes += [QNote(2 * k, 1, 60 + int(rng.choice([0, 2, 4, 5, 7, 9, 11])), 0.6)]
    edges = np.arange(65) * 2
    def hits(**kw):
        return sum(a == b for a, b in zip(harmony.chord_sequence(notes, edges, 0, **kw), wanted))
    assert hits() > hits(repeats=False)
    assert harmony.chord_sequence(notes, edges, 0)[37] == "F"


def test_bass_gaps_are_filled_from_accompaniment():
    from notenscanner.transcribe import fill_bass

    bass = [Note(0, 1, 33, 0.8), Note(4, 5, 35, 0.8)]
    other = [Note(0, 1, 45, 0.7),                                # Bass spielt selbst: bleibt
             Note(2, 3, 42, 0.7), Note(2, 3, 49, 0.7),           # Luecke: nur der tiefste Ton
             Note(2, 3, 64, 0.7)]
    line, rest = fill_bass(bass, other)
    assert [n.pitch for n in line] == [33, 42, 35]
    assert [n.pitch for n in rest] == [45, 49, 64]


def test_dotted_pattern_is_not_taken_for_the_beat():
    """3+3+2-Muster bei 130 BPM wurde als 87 BPM gelesen."""
    from notenscanner.audio import SR

    def grid(eighth, hits, length):
        y, notes = np.zeros(int(SR * eighth * length) + SR), []
        rng = np.random.default_rng(0)
        for i in range(length):
            if i % 8 in hits:
                a = int(i * eighth * SR)
                y[a:a + 800] += rng.normal(size=800) * np.linspace(1, 0, 800) * hits[i % 8]
                notes.append(Note(i * eighth, i * eighth + 0.2, 50 + i % 8, hits[i % 8]))
        env = rhythm.onset_envelope(y, notes)
        beats = np.arange(0, len(y) / SR, eighth * 3)        # punktierte Viertel als Schlag
        return rhythm._fix_dotted(env, len(y) / SR, notes, beats, 60 / (eighth * 3))[1]

    eighth = 60 / 130 / 2
    assert abs(grid(eighth, {0: 1.0, 2: .4, 3: .9, 4: .5, 6: .9}, 160) - 130) < 3
