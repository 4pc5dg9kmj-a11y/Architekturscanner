"""Tempo, Schlaege, Taktart und Quantisierung der Noten auf ein Notenraster."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d

from .audio import SR
from .transcribe import Note


@dataclass
class BeatGrid:
    beats: np.ndarray        # Zeitpunkte (s) aller Schlaege
    bpm: float
    beats_per_bar: int       # 3 = 3/4, 4 = 4/4, ...
    first_downbeat: int      # Index des ersten Schlags, der eine "1" ist

    def time_to_beat(self, t: np.ndarray | float) -> np.ndarray:
        """Sekunden -> Schlagposition (Gleitkomma), folgt Tempo-Schwankungen."""
        b = self.beats
        idx = np.arange(len(b), dtype=float)
        t = np.asarray(t, dtype=float)
        period_start = b[1] - b[0]
        period_end = b[-1] - b[-2]
        out = np.interp(t, b, idx)
        out = np.where(t < b[0], (t - b[0]) / period_start, out)
        out = np.where(t > b[-1], len(b) - 1 + (t - b[-1]) / period_end, out)
        return out


_HOP = 256
_FPS = SR / _HOP


def onset_envelope(y: np.ndarray, notes: list[Note]) -> np.ndarray:
    """Einsatzstaerke je Frame: Klangaenderung im Spektrum plus erkannte Noten.

    Das Spektrum erfasst auch Schlagzeug, die Noten auch weiche Einsaetze
    (Streicher, Gesang), die im Spektrum kaum auffallen.
    """
    size = 1024
    n = max(len(y) // _HOP + 1, 8)
    padded = np.pad(y, (size // 2, size + _HOP))
    window = np.hanning(size).astype(np.float32)
    # 40 logarithmisch verteilte Frequenzbaender
    edges = np.unique(np.geomspace(2, size // 2, 41).astype(int))
    bands = np.empty((n, len(edges) - 1), np.float32)
    view = np.lib.stride_tricks.sliding_window_view(padded, size)[::_HOP]
    for i in range(0, n, 2048):
        spec = np.abs(np.fft.rfft(view[i:min(i + 2048, n)] * window, axis=1))
        bands[i:i + len(spec)] = np.add.reduceat(spec, edges[:-1], axis=1)
    bands = np.log1p(10 * bands / (bands.mean() + 1e-9))
    flux = np.zeros(n)
    flux[2:] = np.maximum(bands[2:] - bands[:-2], 0).mean(axis=1)

    hits = np.zeros(n)
    if notes:
        at = np.clip(np.rint([x.start * _FPS for x in notes]).astype(int), 0, n - 1)
        np.add.at(hits, at, [x.velocity for x in notes])
        hits = gaussian_filter1d(np.sqrt(hits), 2.0)
    return _normalize(flux) + _normalize(hits)


def _normalize(x: np.ndarray) -> np.ndarray:
    """Oertlichen Mittelwert abziehen und auf Streuung 1 bringen."""
    x = x - gaussian_filter1d(x, _FPS)
    return x / (x.std() + 1e-9)


def _tempo_candidates(env: np.ndarray, count: int = 5) -> list[tuple[float, float]]:
    """Moegliche Tempi (Bewertung, BPM) aus der Selbstaehnlichkeit der Einsaetze."""
    size = 2 * len(env)
    spec = np.fft.rfft(env, size)
    acf = np.fft.irfft(spec * np.conj(spec), size)[:len(env)]
    acf /= np.arange(len(env), 0, -1) * (acf[0] / len(env) + 1e-9)
    acf[int(len(env) * 0.8):] = 0
    bpms = np.geomspace(45, 210, 400)
    lags = 60 * _FPS / bpms
    lag_axis = np.arange(len(acf))
    score = sum(np.interp(lags * k, lag_axis, acf) / 4 for k in (1, 2, 3, 4))
    score *= np.exp(-0.5 * (np.log2(bpms / _TYPICAL_BPM) / 0.9) ** 2)
    peaks = [i for i in range(1, len(bpms) - 1)
             if score[i] >= score[i - 1] and score[i] > score[i + 1]]
    peaks.sort(key=lambda i: -score[i])
    found = [(float(score[i]), float(bpms[i])) for i in peaks[:count]] or [(0.0, 120.0)]
    # Sehr schnelles Tempo, aber das halbe passt fast genauso gut: halbes nehmen.
    # Balladen wuerden sonst mit doppelt so vielen, zerhackten Takten notiert.
    top, fast = found[0]
    if fast > _FAST_BPM:
        for value, bpm in found[1:]:
            if abs(2 * bpm / fast - 1) < 0.04 and value > _HALF_LEVEL * top:
                found.insert(0, (value, bpm))
                break
    return found


_TYPICAL_BPM = 115.0
_FAST_BPM = 140.0
_HALF_LEVEL = 0.8


def _track(env: np.ndarray, bpm: float, stiffness: float = 100.0) -> np.ndarray:
    """Beste Schlagfolge nahe am Tempo ``bpm`` (dynamische Programmierung).

    ``stiffness``: wie stark Abweichungen vom Tempo bestraft werden.
    """
    period = 60 * _FPS / bpm
    env = gaussian_filter1d(env, period / 32)
    env = env / (env.std() + 1e-9)
    offsets = np.arange(-round(1.6 * period), -round(0.6 * period) + 1)
    penalty = -stiffness * np.log(-offsets / period) ** 2
    n = len(env)
    total = env.copy()
    back = np.full(n, -1)
    for t in range(n):
        lo = t + offsets[0]
        first = max(0, -lo)
        if first >= len(offsets):
            continue
        prev = total[lo + first:t + offsets[-1] + 1] + penalty[first:]
        j = int(prev.argmax())
        if prev[j] > 0:
            total[t] += prev[j]
            back[t] = lo + first + j
    tail = max(0, n - round(period))
    t = tail + int(total[tail:].argmax())
    beats = []
    while t >= 0:
        beats.append(t)
        t = back[t]
    return np.array(beats[::-1]) / _FPS


def detect_beats(env: np.ndarray, duration: float,
                 bpm: float | None = None) -> tuple[np.ndarray, float]:
    """Schlagzeitpunkte ermitteln. Mit ``bpm`` ist das Tempo vorgegeben."""
    if bpm is None:
        bpm = _tempo_candidates(env)[0][1]
        beats = _track(env, bpm)
    else:
        beats = _track(env, bpm, stiffness=400.0)
    if len(beats) < 4:
        beats = np.arange(0.0, duration + 60 / bpm, 60 / bpm)
    # Einzelne Schlaege zittern um 1-2 Frames; leicht glaetten
    if len(beats) >= 9:
        smooth = gaussian_filter1d(beats - np.linspace(beats[0], beats[-1], len(beats)), 1.0)
        beats = smooth + np.linspace(beats[0], beats[-1], len(beats))
    period = float(np.median(np.diff(beats)))
    # Tempo ueber die ganze Laenge gemittelt ist genauer als ein Einzelabstand
    gaps = np.diff(beats)
    steady = gaps[np.abs(gaps - period) < 0.15 * period]
    return _extend_beats(beats, duration), 60.0 / float(steady.mean())


def _extend_beats(beats: np.ndarray, duration: float) -> np.ndarray:
    """Schlagraster bis Anfang und Ende des Stuecks fortsetzen."""
    period = float(np.median(np.diff(beats)))
    head = np.arange(beats[0] - period, -period, -period)[::-1]
    tail = np.arange(beats[-1] + period, duration + period, period)
    return np.concatenate([head, beats, tail])


def _beat_strength(notes: list[Note], grid: BeatGrid, env: np.ndarray) -> np.ndarray:
    """Wie sehr klingt jeder Schlag nach einer "Eins"?"""
    n = len(grid.beats)
    start = grid.time_to_beat([x.start for x in notes])
    length = np.clip(grid.time_to_beat([x.end for x in notes]) - start, 0, 4)
    at = np.rint(start).astype(int)
    on_beat = (np.abs(start - at) < 0.2) & (at >= 0) & (at < n)
    pitch = np.array([x.pitch for x in notes])
    vel = np.array([x.velocity for x in notes])

    bass, long = np.zeros(n), np.zeros(n)
    chroma = np.zeros((n, 12))
    low = np.full(n, 999)
    np.minimum.at(low, at[on_beat], pitch[on_beat])
    floor = np.percentile(pitch, 35)
    for i in np.flatnonzero(on_beat):
        b = at[i]
        long[b] = max(long[b], length[i])
        if pitch[i] == low[b] and pitch[i] <= floor:
            bass[b] = max(bass[b], length[i])
    for s, l, p, v in zip(start, length, pitch, vel):       # klingende Toene je Schlag
        for b in range(max(0, int(s + 0.1)), min(n, int(np.ceil(s + l - 0.1)))):
            chroma[b, p % 12] += v * (min(s + l, b + 1) - max(s, b))
    # Harmoniewechsel: Klang ab diesem Schlag gegen Klang davor
    pad = np.pad(chroma, ((2, 2), (0, 0)))
    before = pad[1:-3] + 0.5 * pad[:-4]
    after = pad[2:-2] + 0.5 * pad[3:-1]
    norm = np.linalg.norm(before, axis=1) * np.linalg.norm(after, axis=1)
    change = np.where(norm > 0, 1 - (before * after).sum(1) / (norm + 1e-9), 0)

    frames = np.clip(np.rint(grid.beats * _FPS).astype(int), 0, len(env) - 1)
    loud = maximum_filter1d(env, 5)[frames]
    sounding = (grid.beats >= notes[0].start - 0.1) & (grid.beats <= max(x.start for x in notes) + 0.1)
    total = np.zeros(n)
    for weight, x in zip(_WEIGHTS, (change, bass, long, loud)):
        used = x[sounding]
        total += weight * np.where(sounding, (x - used.mean()) / (used.std() + 1e-9), 0)
    return total


_WEIGHTS = (0.5, 0.4, 1.0, 0.6)   # Harmoniewechsel, Bass, lange Toene, Lautstaerke


def detect_meter(notes: list[Note], beats: np.ndarray, env: np.ndarray,
                 beats_per_bar: int | None = None) -> tuple[int, int]:
    """Taktart (3 oder 4 Schlaege) und Lage der ersten "Eins" bestimmen."""
    if not notes:
        return beats_per_bar or 4, 0
    strength = _beat_strength(notes, BeatGrid(beats, 0, 4, 0), env)
    first = int(np.argmax(beats >= notes[0].start - 0.1))
    last = int(np.searchsorted(beats, max(x.start for x in notes) + 0.1))
    index = np.arange(len(beats))
    inside = (index >= first) & (index < last)
    best = (-np.inf, beats_per_bar or 4, 0)
    for m in ([beats_per_bar] if beats_per_bar else [4, 3]):
        for phase in range(m):
            one = inside & (index % m == phase)
            rest = inside & ~one
            if one.sum() < 2 or rest.sum() < 2:
                continue
            # Unterschied in Standardfehlern, damit 3er- und 4er-Takt vergleichbar sind
            spread = np.sqrt(strength[one].var() / one.sum() + strength[rest].var() / rest.sum())
            score = (strength[one].mean() - strength[rest].mean()) / (spread + 1e-9)
            if m == 4:
                score += _FOUR_BONUS
            if score > best[0]:
                best = (score, m, phase)
    return best[1], best[2]


_FOUR_BONUS = 1.0   # 4/4 ist deutlich haeufiger als 3/4


def build_grid(y: np.ndarray, notes: list[Note], bpm: float | None = None,
               beats_per_bar: int | None = None) -> BeatGrid:
    notes = sorted(notes, key=lambda n: n.start)
    env = onset_envelope(y, notes)
    beats, bpm_est = detect_beats(env, len(y) / SR, bpm)
    m, phase = detect_meter(notes, beats, env, beats_per_bar)
    return BeatGrid(beats=beats, bpm=bpm_est, beats_per_bar=m, first_downbeat=phase)


@dataclass
class QNote:
    """Quantisierte Note: Position/Dauer in Viertelnoten ab Taktanfang 1."""

    offset: float
    dur: float
    pitch: int
    velocity: float


def quantize(notes: list[Note], grid: BeatGrid, division: int = 4,
             triplets: bool = False, origin: float | None = None) -> list[QNote]:
    """Noten auf das Raster legen.

    ``division`` = Unterteilungen je Viertel (4 = Sechzehntel, 2 = Achtel).
    Mit ``triplets`` wird je Note zusaetzlich das Triolenraster geprueft.
    ``origin`` (Sekunden) legt fest, ab wann Takt 1 gesucht wird – so
    bekommen mehrere Spuren denselben Taktbeginn.
    """
    if not notes:
        return []
    starts = grid.time_to_beat([n.start for n in notes])
    ends = grid.time_to_beat([n.end for n in notes])
    # Taktanfang 1 auf den ersten Downbeat legen, der vor der ersten Note liegt
    first = starts.min() if origin is None else float(grid.time_to_beat(origin))
    shift = grid.first_downbeat
    while shift > first + 0.25:
        shift -= grid.beats_per_bar
    starts = starts - shift
    ends = ends - shift

    out: list[QNote] = []
    for n, s, e in zip(notes, starts, ends):
        qs, qe = _snap(s, division, triplets), _snap(e, division, triplets)
        step = 1.0 / division
        if qe - qs < step:
            qe = qs + step
        out.append(QNote(round(qs, 6), round(qe - qs, 6), n.pitch, n.velocity))
    # Doppelte Noten (gleiche Tonhoehe, gleicher Einsatz) zusammenfassen
    uniq: dict[tuple[float, int], QNote] = {}
    for q in out:
        key = (q.offset, q.pitch)
        if key not in uniq or q.dur > uniq[key].dur:
            uniq[key] = q
    return sorted(uniq.values(), key=lambda q: (q.offset, q.pitch))


def _snap(x: float, division: int, triplets: bool) -> float:
    straight = round(x * division) / division
    if not triplets:
        return straight
    trip = round(x * 3) / 3
    # Triole nur, wenn sie klar besser passt
    return trip if abs(x - trip) + 0.02 < abs(x - straight) else straight
