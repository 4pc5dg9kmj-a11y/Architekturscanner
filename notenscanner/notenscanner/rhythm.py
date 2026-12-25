"""Tempo, Schlaege, Taktart und Quantisierung der Noten auf ein Notenraster."""

from __future__ import annotations

from dataclasses import dataclass, field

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
    bars: list[int] = field(default_factory=list)   # Schlagindex jeder "1"; leer = regelmaessig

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


def _thirds_share(beats: np.ndarray, notes: list[Note]) -> float:
    """Anteil der Einsaetze zwischen den Schlaegen, die auf Dritteln statt Haelften liegen."""
    at = BeatGrid(beats, 0, 4, 0).time_to_beat([n.start for n in notes]) % 1
    thirds = np.sum((np.abs(at - 1 / 3) < 0.08) | (np.abs(at - 2 / 3) < 0.08))
    half = 2 * np.sum(np.abs(at - 0.5) < 0.08)           # halb so breites Fenster wie oben
    return float(thirds / (thirds + half + 1e-9))


def _fix_dotted(env: np.ndarray, duration: float, notes: list[Note],
                beats: np.ndarray, bpm: float) -> tuple[np.ndarray, float]:
    """Tempo auf das 1,5-fache heben, wenn punktierte Noten als Schlag gelten.

    Beim Muster 3+3+2 klingt jede dritte Achtel betont. Haelt man sie fuer den
    Schlag, fallen alle uebrigen Noten auf Drittel. Bei echten Triolen passt das
    schnellere Tempo dagegen viel schlechter als das gefundene.
    """
    found = _tempo_candidates(env)
    faster = [b for v, b in found
              if abs(b / bpm / 1.5 - 1) < 0.04 and v > _DOTTED_LEVEL * found[0][0]]
    if not faster or len(notes) < 40 or _thirds_share(beats, notes) < _THIRDS:
        return beats, bpm
    other = _track(env, faster[0])
    if len(other) < 8 or _thirds_share(other, notes) > 1 - _THIRDS:
        return beats, bpm
    return detect_beats(env, duration, faster[0])


_THIRDS = 0.62
_DOTTED_LEVEL = 0.7


def _bass_changes(notes: list[Note], bass: list[Note] | None = None) -> np.ndarray:
    """Zeitpunkte, an denen die Bassstimme einen neuen Ton nimmt.

    Ohne getrennte Bassstimme gelten die tiefsten Noten als Bass.
    """
    if not notes:
        return np.zeros(0)
    floor = np.percentile([n.pitch for n in notes], 25)
    if bass:
        notes, floor = sorted(bass, key=lambda n: n.start), 127
    line: list[Note] = []
    for n in notes:
        if n.pitch > floor:
            continue
        if line and n.start - line[-1].start < 0.06:      # gleichzeitig: der tiefere
            if n.pitch < line[-1].pitch:
                line[-1] = n
        else:
            line.append(n)
    return np.array([b.start for a, b in zip(line, line[1:]) if a.pitch % 12 != b.pitch % 12])


def _fix_offbeat(beats: np.ndarray, changes: np.ndarray) -> np.ndarray:
    """Raster um einen halben Schlag verschieben, wenn es auf "und" liegt.

    Bei "Bass - Akkord - Bass - Akkord" sind die Akkorde oft lauter als der Bass,
    dann rastet die Schlagsuche auf den Nachschlaegen ein. Der Bass wechselt
    seinen Ton aber fast immer auf dem Schlag.
    """
    at = BeatGrid(beats, 0, 4, 0).time_to_beat(changes) % 1
    on = np.sum((at < 0.17) | (at > 0.83))
    off = np.sum(np.abs(at - 0.5) < 0.17)
    if off < _OFFBEAT_MIN or off < _OFFBEAT_RATIO * on:
        return beats
    middle = (beats[:-1] + beats[1:]) / 2
    return np.concatenate([[middle[0] - (beats[1] - beats[0])], middle])


_OFFBEAT_MIN = 12
_OFFBEAT_RATIO = 2.0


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


def _chord_changes(notes: list[Note], beats: np.ndarray) -> np.ndarray:
    """1 an jedem Schlag, an dem die Begleitung den Akkord wechselt, sonst 0."""
    from . import harmony            # harmony braucht QNote von hier

    grid = BeatGrid(beats, 0, 1, 0)
    q = quantize(notes, grid, origin=float(beats[0]))
    names = harmony.chord_sequence(q, np.arange(len(beats) + 1), harmony.detect_key(q)[1],
                                   repeats=False)
    return np.array([0.0] + [float(a != b) for a, b in zip(names, names[1:])])


def track_bars(strength: np.ndarray, m: int) -> tuple[list[int], float]:
    """Taktanfaenge suchen, die mitwandern duerfen (Viterbi).

    Lieder schieben gern einen halben Takt ein, und die Schlagsuche kann sich
    um einen Schlag verzaehlen. Mit starrer Zaehlung staende ab dort alles
    falsch im Takt. Ein kuerzerer Takt kostet, muss sich also deutlich lohnen.
    Rueckgabe: Schlagindizes der "Eins" und Bewertung.
    """
    n = len(strength)
    emit = np.zeros((n, m))
    emit[:, 0] = strength
    if m == 4:
        emit[:, 2] = 0.4 * strength      # auch die "Drei" ist betont
    # Kosten, wenn nach Position k schon wieder eine "Eins" kommt
    cut = np.array([0.0 if k == m - 1 else _HALF_BAR if m == 4 and k == 1 else _ODD_BAR
                    for k in range(m)])
    total = emit[0].copy()
    back = np.zeros((n, m), int)
    for t in range(1, n):
        into_one = total - cut
        back[t] = np.arange(m) - 1
        back[t, 0] = into_one.argmax()
        total = np.concatenate([[into_one.max()], total[:-1]]) + emit[t]
    path = [int(total.argmax())]
    for t in range(n - 1, 0, -1):
        path.append(int(back[t, path[-1]]))
    path.reverse()
    ones = [t for t, p in enumerate(path) if p == 0]
    # Ein einzelner uebriger Schlag verlaengert den Takt davor (5/4 statt 4/4 + 1/4)
    bars = [t for i, t in enumerate(ones)
            if i == 0 or i + 1 == len(ones) or ones[i + 1] - t > 1]
    return bars, float(total.max())


_HALF_BAR = 7.0
_ODD_BAR = 10.0


def build_grid(y: np.ndarray, notes: list[Note], bpm: float | None = None,
               beats_per_bar: int | None = None, bass: list[Note] | None = None) -> BeatGrid:
    """Schlagraster samt Taktart. ``bass``: Bassstimme, falls getrennt bekannt."""
    notes = sorted(notes, key=lambda n: n.start)
    env = onset_envelope(y, notes)
    beats, bpm_est = detect_beats(env, len(y) / SR, bpm)
    if not notes:
        return BeatGrid(beats, bpm_est, beats_per_bar or 4, 0)
    if bpm is None:
        beats, bpm_est = _fix_dotted(env, len(y) / SR, notes, beats, bpm_est)
    beats = _fix_offbeat(beats, _bass_changes(notes, bass))
    m, phase = detect_meter(notes, beats, env, beats_per_bar)
    grid = BeatGrid(beats=beats, bpm=bpm_est, beats_per_bar=m, first_downbeat=phase)
    strength = _beat_strength(notes, grid, env)
    changes = _chord_changes(notes, beats)
    strength = strength / (strength.std() + 1e-9)
    strength += (changes - changes.mean()) / (changes.std() + 1e-9)
    # Feste Zaehlung bleibt, solange die wandernde nicht klar besser passt
    bars, _ = track_bars(strength, m)
    if any(b - a != m for a, b in zip(bars, bars[1:])):
        grid.bars, grid.first_downbeat = bars, bars[0]
    return grid


def bar_lines(grid: BeatGrid, origin: float, end: float) -> list[tuple[float, int]]:
    """Takte als (Beginn, Laenge) in Vierteln, gezaehlt wie in ``quantize``."""
    m = grid.beats_per_bar
    start = _first_bar(grid, float(grid.time_to_beat(origin)))
    inner = [b for b in grid.bars if b >= start] or [start]
    if inner[0] != start:
        inner = list(range(start, inner[0], m)) + inner
    stop = float(grid.time_to_beat(end))
    while inner[-1] + m < stop:
        inner.append(inner[-1] + m)
    lengths = [b - a for a, b in zip(inner, inner[1:])] + [m]
    return [(float(a - start), n) for a, n in zip(inner, lengths) if a < stop]


def _first_bar(grid: BeatGrid, first: float) -> int:
    """Schlagindex der letzten "Eins" vor (oder knapp nach) Schlag ``first``."""
    before = [b for b in grid.bars if b <= first + 0.12]
    if before:
        return before[-1]
    shift = grid.first_downbeat
    while shift > first + 0.12:
        shift -= grid.beats_per_bar
    return shift


@dataclass
class QNote:
    """Quantisierte Note: Position/Dauer in Viertelnoten ab Taktanfang 1."""

    offset: float
    dur: float
    pitch: int
    velocity: float


def quantize(notes: list[Note], grid: BeatGrid, division: int = 4,
             triplets: bool = False, origin: float | None = None,
             line: bool = False) -> list[QNote]:
    """Noten auf das Raster legen.

    ``division`` = Unterteilungen je Viertel (4 = Sechzehntel, 2 = Achtel).
    Mit ``triplets`` wird je Note zusaetzlich das Triolenraster geprueft.
    ``origin`` (Sekunden) legt fest, ab wann Takt 1 gesucht wird – so
    bekommen mehrere Spuren denselben Taktbeginn.
    ``line``: einzelne, frei gesungene Stimme; siehe ``_snap_line``.
    """
    if not notes:
        return []
    notes = sorted(notes, key=lambda n: n.start)
    starts = grid.time_to_beat([n.start for n in notes])
    ends = grid.time_to_beat([n.end for n in notes])
    # Taktanfang 1 auf den ersten Downbeat legen, der vor der ersten Note liegt
    first = starts.min() if origin is None else float(grid.time_to_beat(origin))
    shift = _first_bar(grid, first)
    starts = starts - shift
    ends = ends - shift

    snapped = (_snap_line(starts, division) if line and not triplets
               else [_snap(s, division, triplets) for s in starts])
    out: list[QNote] = []
    for n, qs, e in zip(notes, snapped, ends):
        qs = max(qs, 0.0)                # Auftakt kurz vor Takt 1 nicht davor setzen
        qe = _snap(e, division, triplets)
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


def _snap_line(starts: np.ndarray, division: int) -> list[float]:
    """Einsaetze einer Singstimme auf das Raster legen.

    Gesang liegt selten genau auf dem Schlag. Statt jede Note einzeln zu runden,
    wird die wahrscheinlichste Folge gesucht (Viterbi): nah am Gehoerten, aber
    lieber auf Schlag und Achtel als auf ein Sechzehntel dazwischen, und nie
    zwei Noten auf demselben Platz.
    """
    def cost(place: int, x: float) -> float:
        beat = place % division
        weight = 0.0 if beat == 0 else 1.0 if 2 * beat == division else 3.0
        return ((place / division - x) / _SINGER_SPREAD) ** 2 / 2 + weight

    options = [range(int(np.floor(x * division)) - 1, int(np.floor(x * division)) + 3)
               for x in starts]
    best = [cost(c, starts[0]) for c in options[0]]
    back: list[list[int]] = []
    for prev, cur, x in zip(options, options[1:], starts[1:]):
        step, origin = [], []
        for c in cur:
            reach = [b + (0 if c > p else _SAME_PLACE) for p, b in zip(prev, best)]
            i = int(np.argmin(reach))
            step.append(reach[i] + cost(c, x))
            origin.append(i)
        best = step
        back.append(origin)
    i = int(np.argmin(best))
    path = [options[-1][i]]
    for origin, opts in zip(reversed(back), reversed(options[:-1])):
        i = origin[i]
        path.append(opts[i])
    return [p / division for p in reversed(path)]


_SINGER_SPREAD = 0.1   # uebliche Abweichung vom Schlag (in Schlaegen)
_SAME_PLACE = 50.0
