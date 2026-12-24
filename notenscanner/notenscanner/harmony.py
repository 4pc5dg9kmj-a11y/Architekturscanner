"""Tonart, Akkordsymbole und korrekte Schreibweise (Kreuz/Be) der Noten."""

from __future__ import annotations

import numpy as np

from .rhythm import QNote

# Tonartprofile nach Kostka/Payne (wie haeufig jede Stufe in Dur/Moll klingt).
# Im Vergleichstest treffsicherer als die bekannteren Krumhansl-Profile.
_MAJOR = np.array([.748, .060, .488, .082, .670, .460, .096, .715, .104, .366, .057, .400])
_MINOR = np.array([.712, .084, .474, .618, .049, .460, .105, .747, .404, .067, .133, .330])

# Tonartnamen nach Vorzeichenzahl (Quintenzirkel): Index = Grundton-Tonklasse
_MAJOR_NAMES = ["C", "D-", "D", "E-", "E", "F", "F#", "G", "A-", "A", "B-", "B"]
_MINOR_NAMES = ["c", "c#", "d", "e-", "e", "f", "f#", "g", "g#", "a", "b-", "b"]

# Vorzeichen je Dur-Grundton (positiv = Kreuze, negativ = Be)
_SHARPS_MAJOR = [0, -5, 2, -3, 4, -1, 6, 1, -4, 3, -2, 5]


def pitch_class_histogram(notes: list[QNote]) -> np.ndarray:
    """Klanganteil je Tonklasse. Leise Noten zaehlen wenig: Unter ihnen sind die
    meisten Fehlerkennungen. Sehr lange Toene zaehlen nicht beliebig viel."""
    h = np.zeros(12)
    for n in notes:
        h[n.pitch % 12] += min(n.dur, 3.0) * n.velocity ** 2
    return h


def detect_key(notes: list[QNote]) -> tuple[str, int]:
    """Tonart durch Vergleich mit allen 24 Dur-/Moll-Profilen.

    Rueckgabe: (music21-Tonartname, z. B. "E-" oder "f#", Vorzeichenzahl).
    """
    h = pitch_class_histogram(notes)
    if h.sum() == 0:
        return "C", 0
    # Der tiefste Schlusston ist meist der Grundton (trennt Dur von Paralleltonart)
    end = max(n.offset + n.dur for n in notes)
    final = min((n.pitch for n in notes if n.offset + n.dur > end - 1.5)) % 12
    best = (-2.0, "C", 0)
    for tonic in range(12):
        for profile, names, minor in ((_MAJOR, _MAJOR_NAMES, False),
                                      (_MINOR, _MINOR_NAMES, True)):
            r = np.corrcoef(h, np.roll(profile, tonic))[0, 1] + 0.05 * (tonic == final)
            if r > best[0]:
                rel_major = (tonic + 3) % 12 if minor else tonic
                best = (r, names[tonic], _SHARPS_MAJOR[rel_major])
    return best[1], best[2]


# --- Schreibweise ------------------------------------------------------------

def spell(midi: int, sharps: int) -> str:
    """MIDI-Nummer -> music21-Tonname passend zur Tonart (z. B. 'B-4').

    Auf dem Quintenzirkel werden die zwoelf Toene rund um die Tonart gewaehlt.
    So steht in F-Dur "cis" (Leitton zu d), aber "es" statt "dis".
    """
    lowest = sharps - 3                       # C = 0, G = 1, F = -1, ...
    fifth = lowest + (midi % 12 * 7 - lowest) % 12
    step = "CGDAEBF"[fifth % 7]
    alter = (fifth + 1) // 7
    octave = (midi - alter) // 12 - 1         # his/ces gehoeren zur Nachbaroktave
    return step + ("#" * alter if alter > 0 else "-" * -alter) + str(octave)


# --- Akkordsymbole -----------------------------------------------------------

_CHORDS = {                      # Zusatz -> (Toene, Vorliebe)
    "": ((0, 4, 7), 0.0),
    "m": ((0, 3, 7), 0.0),
    "7": ((0, 4, 7, 10), -0.06),
    "m7": ((0, 3, 7, 10), -0.08),
    "maj7": ((0, 4, 7, 11), -0.08),
    "sus4": ((0, 5, 7), -0.10),
    "dim": ((0, 3, 6), -0.10),
}
_CHANGE_COST = 0.12              # Akkordwechsel muss sich lohnen
_FOREIGN_COST = 0.07             # je Akkordton ausserhalb der Tonart


def chord_sequence(notes: list[QNote], edges: np.ndarray, sharps: int,
                   repeats: bool = True) -> list[str | None]:
    """Akkord je Abschnitt zwischen ``edges`` (in Vierteln), als beste Gesamtfolge.

    Statt jeden Abschnitt einzeln zu raten, wird die ganze Folge gesucht, die
    gut klingt, selten wechselt und moeglichst in der Tonart bleibt (Viterbi).
    ``repeats``: gleiche Stellen wiederholter Strophen gemeinsam auswerten.
    """
    edges = np.asarray(edges, dtype=float)
    segments = len(edges) - 1
    if segments < 1:
        return []
    chroma = np.zeros((segments, 12))
    bass = np.zeros((segments, 12))
    for n in notes:
        for k in range(max(0, int(np.searchsorted(edges, n.offset, "right")) - 1), segments):
            share = min(n.offset + n.dur, edges[k + 1]) - max(n.offset, edges[k])
            if share <= 0:
                break
            weight = share * n.velocity ** 2
            chroma[k, n.pitch % 12] += weight
            if n.pitch < 52:
                bass[k, n.pitch % 12] += weight

    if repeats:
        chroma, bass = _share_repeats(chroma, bass)

    names, tones, bias = [], [], []
    scale = {(7 * i + 7 * sharps - 7) % 12 for i in range(7)}
    for root in range(12):
        for suffix, (steps, liking) in _CHORDS.items():
            pcs = [(root + i) % 12 for i in steps]
            names.append(spell(root + 60, sharps)[:-1] + suffix)   # "B-" = Bb
            mask = np.zeros(12)
            mask[pcs] = 1 / np.sqrt(len(pcs))
            tones.append(mask)
            bias.append(liking - _FOREIGN_COST * sum(p not in scale for p in pcs))
    masks, liked = np.array(tones), np.array(bias)
    roots = np.repeat(np.arange(12), len(_CHORDS))

    # Leise Abschnitte zaehlen weniger, damit dort der Nachbarakkord weiterklingt
    size = np.linalg.norm(chroma, axis=1, keepdims=True)
    typical = np.median(size[size > 0]) if (size > 0).any() else 1.0
    trust = np.minimum(size / typical, 1.0)
    fit = (chroma / (size + 1e-9)) @ masks.T
    low = bass / (bass.sum(axis=1, keepdims=True) + 1e-9)
    local = trust * (fit + liked + 0.25 * low[:, roots])

    total, back = local[:1].copy(), []
    for k in range(1, segments):
        stay = total[-1]
        jump = int(stay.argmax())
        change = stay[jump] - _CHANGE_COST
        back.append(np.where(stay >= change, np.arange(len(names)), jump))
        total = np.vstack([total, np.maximum(stay, change) + local[k]])
    path = [int(total[-1].argmax())]
    for step in reversed(back):
        path.append(int(step[path[-1]]))
    path.reverse()
    first = int(np.argmax(size[:, 0] > 0))
    # Geraeusche vor dem Einsatz ergeben gern einen tonartfremden ersten Akkord
    if roots[path[first]] not in scale:
        first = next((k for k in range(first, segments) if path[k] != path[first]), first)
    return [names[c] if k >= first and (size > 0).any() else None
            for k, c in enumerate(path)]


def _share_repeats(chroma: np.ndarray, bass: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Gleiche Stellen wiederholter Strophen gemeinsam auswerten.

    Eine Strophe hat meist dieselben Akkorde wie die naechste, die Fehler der
    Notenerkennung sind aber jedes Mal andere. Als Wiederholung gilt nur, was
    samt seiner Umgebung aehnlich klingt.
    """
    n = len(chroma)
    if n < 4 * _CONTEXT:
        return chroma, bass
    joint = np.hstack([chroma, bass])
    unit = joint / (np.linalg.norm(joint, axis=1, keepdims=True) + 1e-9)
    same = unit @ unit.T
    # Mittlere Aehnlichkeit entlang der Diagonale: die Nachbarn muessen mitpassen
    around, count = np.zeros((n, n)), np.zeros((n, n))
    for d in range(-_CONTEXT, _CONTEXT + 1):
        a, b = max(0, -d), min(n, n - d)
        around[a:b, a:b] += same[a + d:b + d, a + d:b + d]
        count[a:b, a:b] += 1
    around /= count
    weight = np.clip((around - _REPEAT_LEVEL) / (1 - _REPEAT_LEVEL), 0, 1)
    # Klingt die Stelle selbst anders, zaehlt sie trotz passender Umgebung nicht;
    # ein anderer Basston heisst: anderer Akkord (Refrain weicht von Strophe ab)
    weight *= same > _SPOT_LEVEL
    low = bass / (np.linalg.norm(bass, axis=1, keepdims=True) + 1e-9)
    silent = bass.sum(axis=1) == 0
    weight *= (low @ low.T > _BASS_LEVEL) | silent[:, None] | silent[None]
    near = np.abs(np.arange(n)[:, None] - np.arange(n)[None]) < _CONTEXT
    weight[near] = 0
    np.fill_diagonal(weight, 1)
    weight /= weight.sum(axis=1, keepdims=True)
    return weight @ chroma, weight @ bass


_CONTEXT = 6            # Abschnitte Umgebung je Seite
_REPEAT_LEVEL = 0.55    # ab dieser Aehnlichkeit gilt eine Stelle als Wiederholung


_SPOT_LEVEL = 0.55
_BASS_LEVEL = 0.3


def chord_name(notes: list[QNote], sharps: int) -> str | None:
    """Akkord einer einzelnen Notengruppe."""
    if not notes:
        return None
    end = max(n.offset + n.dur for n in notes)
    return chord_sequence(notes, np.array([0.0, end]), sharps)[0]
