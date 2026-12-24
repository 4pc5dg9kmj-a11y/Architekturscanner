"""Polyphone Notenerkennung mit Spotifys Basic-Pitch (ONNX, laeuft auf der CPU)."""

from __future__ import annotations

import bisect
import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .audio import SR, load_audio


@dataclass
class Note:
    start: float      # Sekunden
    end: float        # Sekunden
    pitch: int        # MIDI-Nummer (60 = c')
    velocity: float   # 0..1

    @property
    def dur(self) -> float:
        return self.end - self.start


@dataclass
class TranscribeParams:
    onset_threshold: float = 0.6   # hoeher = weniger, sicherere Notenanfaenge
    frame_threshold: float = 0.2   # hoeher = kuerzere Noten, weniger Rauschen
    min_velocity: float = 0.35     # leisere (unsichere) Noten werden verworfen
    min_note_ms: float = 80.0      # kuerzere Noten werden verworfen
    min_pitch: int = 21            # A0 (tiefste Klaviertaste)
    max_pitch: int = 108           # C8 (hoechste Klaviertaste)
    remove_ghosts: bool = True     # Geister-Unteroktaven entfernen

    @classmethod
    def from_sensitivity(cls, strictness: float = 0.5, **kw) -> TranscribeParams:
        """Ein Regler fuer alles: 0.2 = viele Noten ... 0.8 = nur deutliche."""
        return cls(onset_threshold=min(0.95, strictness + 0.1),
                   min_velocity=0.7 * strictness, **kw)


# --- Modell -------------------------------------------------------------------
# Vom Paket basic-pitch wird nur die Modelldatei benutzt. Sein Python-Code zieht
# Abhaengigkeiten nach (resampy -> pkg_resources), die ab Python 3.12 fehlen.

_HOP = 256                                # Samples je Ausgabeframe
_WINDOW = 2 * SR - _HOP                   # Eingabelaenge des Modells
_OVERLAP = 30                             # ueberlappende Frames benachbarter Fenster
_STEP = _WINDOW - _OVERLAP * _HOP
_LOWEST = 21                              # MIDI-Nummer der ersten Modellspalte
_FRAME_S = _HOP / SR
_BATCH = 8

_SESSION = None


def _session():
    global _SESSION
    if _SESSION is None:
        import onnxruntime as ort

        spec = importlib.util.find_spec("basic_pitch")
        if spec is None or not spec.submodule_search_locations:
            raise RuntimeError("Das Erkennungsmodell fehlt: "
                               "pip install --no-deps basic-pitch==0.4.0")
        model = Path(spec.submodule_search_locations[0],
                     "saved_models", "icassp_2022", "nmp.onnx")
        _SESSION = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    return _SESSION


@dataclass
class Activations:
    """Rohe Modellausgabe: je Frame und Klaviertaste Klang- und Einsatzstaerke."""

    frames: np.ndarray
    onsets: np.ndarray
    times: np.ndarray    # Zeitpunkt (s) jedes Frames


def infer(y: np.ndarray, progress: Callable[[float], None] | None = None) -> Activations:
    """Modell in ueberlappenden 2-s-Fenstern ueber das ganze Lied laufen lassen."""
    session = _session()
    half = _OVERLAP // 2
    padded = np.concatenate([np.zeros(half * _HOP, np.float32), y.astype(np.float32)])
    starts = np.arange(0, len(padded), _STEP)
    padded = np.concatenate([padded, np.zeros(_WINDOW, np.float32)])
    frames, onsets, times = [], [], []
    for i in range(0, len(starts), _BATCH):
        chunk = starts[i:i + _BATCH]
        x = np.stack([padded[s:s + _WINDOW] for s in chunk])[..., None]
        note, onset = session.run(
            ["StatefulPartitionedCall:1", "StatefulPartitionedCall:2"],
            {"serving_default_input_2:0": x})
        frames.append(note[:, half:-half].reshape(-1, note.shape[2]))
        onsets.append(onset[:, half:-half].reshape(-1, onset.shape[2]))
        local = np.arange(note.shape[1] - 2 * half) * _FRAME_S
        times.append((chunk[:, None] / SR + local[None]).ravel())
        if progress:
            progress(min(1.0, (i + _BATCH) / len(starts)))
    t = np.concatenate(times)
    # Fenster ueberlappen um Bruchteile eines Frames -> Zeit monoton halten
    keep = t < len(y) / SR
    return Activations(np.concatenate(frames)[keep], np.concatenate(onsets)[keep],
                       np.maximum.accumulate(t[keep]))


def decode(act: Activations, params: TranscribeParams) -> list[Note]:
    """Modellausgabe -> Noten (Verfahren wie Basic-Pitch, aber ohne dessen
    wiederholte Suche ueber die ganze Matrix, die bei langen Liedern bremst)."""
    from scipy.signal import argrelmax

    frames, onsets = act.frames.astype(np.float64), act.onsets.astype(np.float64)
    n = len(frames)
    if n < 4:
        return []
    lo, hi = params.min_pitch - _LOWEST, params.max_pitch - _LOWEST + 1
    for m in (frames, onsets):
        m[:, :max(lo, 0)] = 0
        m[:, hi:] = 0
    onsets = _add_inferred_onsets(onsets, frames)
    min_len = round(params.min_note_ms / 1000 / _FRAME_S)
    thresh = params.frame_threshold

    energy = frames.copy()
    found: list[tuple[int, int, int]] = []

    def clear(a: int, b: int, f: int) -> None:
        energy[a:b, max(f - 1, 0):f + 2] = 0

    def run_end(i: int, f: int) -> int:
        """Letzter Frame, bevor der Ton laenger als _RELEASE Frames verstummt."""
        quiet = 0
        while i < n - 1 and quiet < _RELEASE:
            quiet = quiet + 1 if energy[i, f] < thresh else 0
            i += 1
        return i - quiet

    # 1) Noten mit deutlichem Einsatz, von hinten nach vorn
    peaks_t, peaks_f = argrelmax(onsets, axis=0)
    ok = onsets[peaks_t, peaks_f] >= params.onset_threshold
    peaks = sorted(zip(peaks_t[ok].tolist(), peaks_f[ok].tolist()), reverse=True)
    for t, f in peaks:
        if t >= n - 1:
            continue
        end = run_end(t + 1, f)
        if end - t > min_len:
            clear(t, end, f)
            found.append((t, end, f))

    # 2) Uebrige Klangenergie ohne klaren Einsatz (weiche Toene, Gesang)
    rest_t, rest_f = np.nonzero(energy > thresh)
    order = np.argsort(-energy[rest_t, rest_f], kind="stable")
    for t, f in zip(rest_t[order].tolist(), rest_f[order].tolist()):
        if energy[t, f] <= thresh:
            continue                      # gehoert schon zu einer Note
        end = run_end(t + 1, f)
        start, quiet = t - 1, 0
        while start > 0 and quiet < _RELEASE:
            quiet = quiet + 1 if energy[start, f] < thresh else 0
            start -= 1
        start += 1 + quiet
        clear(start, max(end, t + 1), f)
        if end - start > min_len:
            found.append((start, end, f))

    return [Note(float(act.times[a]), float(act.times[min(b, n - 1)]), f + _LOWEST,
                 float(act.frames[a:b, f].mean())) for a, b, f in found]


def decode_line(act: Activations, low: int, high: int, min_note_ms: float = 110.0,
                silence: float = 0.3) -> list[Note]:
    """Einstimmige Linie (Gesang, Bass) aus der Modellausgabe lesen.

    Gesucht wird der wahrscheinlichste durchgehende Tonhoehenverlauf mit Pausen
    (Viterbi). Schleifer, Vibrato und Obertoene zerfallen so nicht in viele
    Einzelnoten wie bei der mehrstimmigen Erkennung.
    """
    lanes = slice(low - _LOWEST, high - _LOWEST + 1)
    frames, onsets = act.frames[:, lanes], act.onsets[:, lanes]
    n, width = frames.shape
    if n < 4:
        return []
    # Zustand 0 = Pause, sonst Tonhoehe
    fit = np.log(np.concatenate([np.full((n, 1), silence), frames], axis=1) + 0.02)
    # Wechsel kosten; weite Spruenge mehr (verhindert Kippen in die Oktave)
    state = np.arange(width + 1)
    cost = _LINE_CHANGE + 0.25 * np.abs(state[:, None] - state[None])
    cost[0, :] = cost[:, 0] = _LINE_CHANGE
    np.fill_diagonal(cost, 0)
    total, back = fit[0].copy(), np.empty((n, width + 1), np.int32)
    for t in range(1, n):
        reach = total[:, None] - cost
        back[t] = reach.argmax(axis=0)
        total = reach[back[t], state] + fit[t]
    path = np.empty(n, np.int32)
    path[-1] = total.argmax()
    for t in range(n - 1, 0, -1):
        path[t - 1] = back[t, path[t]]

    # Abschnitte gleicher Tonhoehe; kurze Zwischentoene (Schleifer) dem Nachbarn geben
    edges = np.flatnonzero(np.diff(path)) + 1
    parts = [[int(a), int(b), int(path[a])]
             for a, b in zip(np.r_[0, edges], np.r_[edges, n])]
    min_len = max(2, round(min_note_ms / 1000 / _FRAME_S))
    line: list[list[int]] = []
    for i, (a, b, state) in enumerate(parts):
        if state and b - a < min_len:
            if i + 1 < len(parts) and parts[i + 1][2]:
                parts[i + 1][0] = a          # gleitet in den naechsten Ton
                continue
            if line and line[-1][1] == a:
                line[-1][1] = b              # klingt am Tonende aus
            continue
        if not state:
            continue
        if line and line[-1][2] == state and a - line[-1][1] <= 1:
            line[-1][1] = b
        else:
            line.append([a, b, state])

    notes = []
    for a, b, state in line:
        f = state - 1
        # Wiederholte Silben auf gleicher Tonhoehe trennen
        cuts, strike = [a], onsets[:, f]
        for t in range(a + min_len, b - min_len):
            if (strike[t] >= _REPEAT and strike[t] == strike[t - 3:t + 4].max()
                    and t - cuts[-1] >= min_len):
                cuts.append(t)
        for c, d in zip(cuts, cuts[1:] + [b]):
            notes.append(Note(float(act.times[c]), float(act.times[min(d, n - 1)]), low + f,
                              float(frames[c:d, f].mean())))
    return notes


_LINE_CHANGE = 7.0   # Tonwechsel muss deutlich sein
_REPEAT = 0.45       # Einsatzstaerke, ab der ein gehaltener Ton neu ansetzt

_RELEASE = 11   # Frames (~0,13 s), die ein Ton kurz abfallen darf


def _add_inferred_onsets(onsets: np.ndarray, frames: np.ndarray) -> np.ndarray:
    """Ploetzliche Anstiege der Klangstaerke als zusaetzliche Einsaetze werten."""
    rise = np.zeros_like(frames)
    rise[2:] = np.minimum(frames[2:] - frames[1:-1], frames[2:] - frames[:-2])
    np.maximum(rise, 0, out=rise)
    peak = rise.max()
    return np.maximum(onsets, rise * onsets.max() / peak) if peak > 0 else onsets


def transcribe(source: str | Path | np.ndarray, params: TranscribeParams | None = None,
               progress: Callable[[float], None] | None = None,
               line: bool = False) -> list[Note]:
    """Audiodatei oder Mono-Signal (22050 Hz) -> erkannte Noten (Zeit in Sekunden).

    Mit ``line`` wird eine einzelne Stimme (Gesang, Bass) verfolgt.
    """
    params = params or TranscribeParams()
    y = source if isinstance(source, np.ndarray) else load_audio(source)
    if line:
        notes = decode_line(infer(y, progress), params.min_pitch, params.max_pitch,
                            min_note_ms=max(params.min_note_ms, 110.0))
        return drop_bleed(notes, y)
    notes = [n for n in decode(infer(y, progress), params)
             if n.velocity >= params.min_velocity]
    notes.sort(key=lambda n: (n.start, n.pitch))
    if params.remove_ghosts:
        notes = remove_ghost_octaves(notes)
    return notes


# --- Nachbearbeitung ------------------------------------------------------------

def drop_bleed(notes: list[Note], y: np.ndarray, level: float = 0.12) -> list[Note]:
    """Leise Reste anderer Instrumente aus einer getrennten Spur entfernen."""
    if not notes:
        return notes
    loud = np.array([np.sqrt(np.mean(y[int(n.start * SR):int(n.end * SR) + 1] ** 2))
                     for n in notes])
    limit = level * np.percentile(loud, 75)
    return [n for n, x in zip(notes, loud) if x >= limit]


def remove_ghost_octaves(notes: list[Note], ratio: float = 0.85) -> list[Note]:
    """Geistertoene eine Oktave unter einer gespielten Note entfernen.

    Die Erkennung meldet zu manchen Noten zusaetzlich die tiefere Oktave
    (der Grundton wird aus den Obertoenen "erraten"). Solche Paare setzen
    gleichzeitig ein und der Geisterton ist leiser. Echte Oktavgriffe sind
    meist gleich laut und bleiben erhalten. (Messung an Klavieraufnahmen:
    Genauigkeit +6 Prozentpunkte, Trefferquote unveraendert.)
    """
    order = sorted(range(len(notes)), key=lambda k: notes[k].start)
    starts = [notes[k].start for k in order]
    keep = []
    for a in notes:
        lo_idx = bisect.bisect_left(starts, a.start - _TOGETHER)
        hi_idx = bisect.bisect_right(starts, a.start + _TOGETHER)
        ghost = any(notes[j].pitch - a.pitch == 12 and a.velocity < notes[j].velocity * ratio
                    for j in order[lo_idx:hi_idx])
        keep.append(not ghost)
    return [n for n, k in zip(notes, keep) if k]


_TOGETHER = 0.05  # Sekunden: "gleichzeitiger" Einsatz
