"""Aus quantisierten Noten einen Notensatz (music21-Partitur) bauen."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from .harmony import chord_sequence, spell
from .rhythm import QNote


@dataclass
class StaffSpec:
    """Ein Notensystem der Partitur."""

    name: str
    notes: list[QNote]
    clef: str = "treble"          # treble, bass, treble8vb, bass8vb
    mode: str = "chords"          # chords | top (Melodie) | voice (Gesang) | bottom (Bass)
    group: str | None = None      # gleiche Gruppe = mit Akkolade verbunden
    instrument: str = "Piano"     # music21-Instrumentklasse


@dataclass
class ScoreSpec:
    title: str
    composer: str
    bpm: float
    beats_per_bar: int
    key_name: str
    sharps: int
    staves: list[StaffSpec] = field(default_factory=list)
    chord_symbols: bool = True
    harmony_notes: list[QNote] | None = None   # Noten fuer die Akkorde (sonst alle)
    max_poly: int = 5
    bars: list[tuple[float, int]] = field(default_factory=list)   # (Beginn, Laenge); leer = gleich lang

    def bar_list(self) -> list[tuple[float, int]]:
        """Alle Takte bis zum Schluss, auch unregelmaessige."""
        end = max((n.offset + n.dur for s in self.staves for n in s.notes), default=4.0)
        bars = [b for b in self.bars if b[0] < end - 1e-6] or [(0.0, self.beats_per_bar)]
        while sum(bars[-1]) < end - 1e-6:
            bars.append((float(sum(bars[-1])), self.beats_per_bar))
        return bars


# --- Noten fuer ein System aufbereiten --------------------------------------

def to_events(notes: list[QNote], mode: str, max_poly: int,
              min_dur: float = 0.25) -> list[tuple[float, float, list[int]]]:
    """Ueberlappende Noten in eine lesbare Folge (Einsatz, Dauer, Tonhoehen)."""
    by_onset: dict[float, list[QNote]] = defaultdict(list)
    for n in notes:
        by_onset[n.offset].append(n)
    onsets = sorted(by_onset)
    events = []
    for i, t in enumerate(onsets):
        group = by_onset[t]
        nxt = onsets[i + 1] if i + 1 < len(onsets) else None
        if mode in ("top", "voice"):
            group = [_top(group)]
        elif mode == "bottom":
            group = [min(group, key=lambda n: n.pitch)]
        elif len(group) > max_poly:
            group = sorted(group, key=lambda n: -n.velocity)[:max_poly]
        durs = sorted(n.dur for n in group)
        dur = durs[len(durs) // 2]
        if nxt is not None:
            gap = nxt - (t + dur)
            # gebundenes Spiel: kleine Luecken bis zum naechsten Einsatz schliessen
            if gap <= 0 or gap <= max(0.5 if mode == "voice" else 0.25, 0.34 * dur):
                dur = nxt - t
        if mode == "voice" and (nxt is None or t + dur < nxt):
            # Vor einer Pause endet der Ton auf einem Achtel, nicht dazwischen
            dur = math.ceil((t + dur) * 2 - 1e-6) / 2 - t
        dur = max(dur, min_dur if nxt is None or nxt - t >= min_dur else nxt - t)
        events.append((t, dur, sorted({n.pitch for n in group})))
    return events


def split_hands(notes: list[QNote], split: int = 60) -> tuple[list[QNote], list[QNote]]:
    """Klaviersatz: Noten auf rechte/linke Hand verteilen.

    Grundsaetzlich am c' getrennt; bei weiten Griffen bleibt eine Note bei
    der Hand, deren Akkord sie naeher ist.
    """
    rh, lh = [], []
    by_onset: dict[float, list[QNote]] = defaultdict(list)
    for n in notes:
        by_onset[n.offset].append(n)
    for group in by_onset.values():
        group.sort(key=lambda n: n.pitch)
        lo = [n for n in group if n.pitch < split]
        hi = [n for n in group if n.pitch >= split]
        # Eine Hand greift hoechstens eine None (14 Halbtoene) - der Rest wandert
        while len(hi) > 1 and hi[-1].pitch - hi[0].pitch > 14 and hi[0].pitch < split + 5:
            lo.append(hi.pop(0))
        while len(lo) > 1 and lo[-1].pitch - lo[0].pitch > 14 and lo[-1].pitch > split - 5:
            hi.insert(0, lo.pop())
        rh += hi
        lh += lo
    return rh, lh


_MELODY_LEVEL = 0.5   # leiser als die Haelfte des lautesten Tons = eher Fehlerkennung


def _top(group: list[QNote]) -> QNote:
    """Hoechste Note, die nicht deutlich leiser ist als die lauteste."""
    loud = max(n.velocity for n in group)
    return max((n for n in group if n.velocity >= _MELODY_LEVEL * loud), key=lambda n: n.pitch)


def extract_melody(notes: list[QNote], min_pitch: int = 55) -> tuple[list[QNote], list[QNote]]:
    """Melodie (oberste Stimme) von der Begleitung trennen."""
    by_onset: dict[float, list[QNote]] = defaultdict(list)
    for n in notes:
        by_onset[n.offset].append(n)
    melody, rest = [], []
    for t in sorted(by_onset):
        group = by_onset[t]
        top = _top(group)
        # Klingt die Melodie noch und der neue Ton liegt tiefer, ist er Begleitung
        held = melody and melody[-1].offset + melody[-1].dur > t + 1e-6
        if held and top.pitch < melody[-1].pitch - 2:
            rest += group
        elif top.pitch >= min_pitch:
            melody.append(top)
            rest += [n for n in group if n is not top]
        else:
            rest += group
    return melody, rest


# --- Partitur ---------------------------------------------------------------

def build_score(spec: ScoreSpec):
    from music21 import (chord, clef, harmony, instrument, key, layout, metadata,
                         meter, note, stream, tempo)

    score = stream.Score()
    score.insert(0, metadata.Metadata())
    score.metadata.movementName = spec.title
    score.metadata.composer = spec.composer or "Transkription: Notenscanner"

    bars = spec.bar_list()
    total = float(sum(bars[-1]))

    groups: dict[str, list] = defaultdict(list)
    first = True
    for st in spec.staves:
        part = stream.PartStaff() if st.group else stream.Part()
        part.partName = st.name
        inst = getattr(instrument, st.instrument, instrument.Piano)()
        inst.partName = st.name
        inst.partAbbreviation = st.name[:3] + "." + st.name[-2:] * st.name[-1].isdigit()
        part.partAbbreviation = inst.partAbbreviation
        part.insert(0, inst)
        part.insert(0, {"bass": clef.BassClef, "treble8vb": clef.Treble8vbClef,
                        "bass8vb": clef.Bass8vbClef}
                    .get(st.clef, clef.TrebleClef)())
        part.insert(0, key.KeySignature(spec.sharps))
        current = None
        for offset, length in bars:
            if length != current:
                part.insert(offset, meter.TimeSignature(f"{length}/4"))
                current = length
        if first:
            part.insert(0, tempo.MetronomeMark(number=round(spec.bpm)))

        for t, d, pitches in to_events(st.notes, st.mode, spec.max_poly):
            names = [spell(p, spec.sharps) for p in pitches]
            el = note.Note(names[0]) if len(names) == 1 else chord.Chord(names)
            el.quarterLength = d
            part.insert(t, el)

        first = False

        # Luecken und das Ende bis zum letzten Taktstrich mit Pausen fuellen
        part.makeRests(fillGaps=True, inPlace=True, timeRangeFromBarDuration=False,
                       refStreamOrTimeRange=[0.0, total])
        score.insert(0, part)
        if st.group:
            groups[st.group].append(part)

    for name, parts in groups.items():
        sg = layout.StaffGroup(parts, name=name, abbreviation=name[:3] + ".",
                               symbol="brace", barTogether=True)
        score.insert(0, sg)

    score.makeNotation(inPlace=True)
    # Erst jetzt: Vor der Takteinteilung eingefuegte Symbole gelten in music21 als
    # klingende Akkorde und erzeugen Pausen, die ueber den Noten liegen.
    if spec.chord_symbols and score.parts:
        _add_chord_symbols(score.parts[0], chord_symbols(spec), harmony)
    return score


def chord_symbols(spec: ScoreSpec) -> list[tuple[int, float, float, str | None]]:
    """Akkorde je halbem Takt als (Taktnummer ab 0, Stelle im Takt, Dauer, Name)."""
    notes = spec.harmony_notes or [n for st in spec.staves for n in st.notes]
    spots = []
    for i, (_, length) in enumerate(spec.bar_list()):
        spots += [(i, 0.0, 2.0), (i, 2.0, length - 2.0)] if length >= 4 else [(i, 0.0, float(length))]
    edges = np.cumsum([0.0] + [dur for *_, dur in spots])
    names = chord_sequence(notes, edges, spec.sharps)
    return [(*spot, name) for spot, name in zip(spots, names)]


def _add_chord_symbols(part, chords, harmony) -> None:
    """Akkordsymbole eintragen, nur bei Akkordwechsel."""
    prev = None
    measures = list(part.getElementsByClass("Measure"))
    for bar, pos, _, name in chords:
        if name and name != prev:
            try:
                cs = harmony.ChordSymbol(name)
            except Exception:  # unbekanntes Symbol
                continue
            cs.writeAsChord = False
            measures[bar].insert(pos, cs)
            prev = name
