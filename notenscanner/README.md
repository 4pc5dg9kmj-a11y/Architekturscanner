# 🎼 Notenscanner

Macht aus **MP3-Dateien** (auch WAV, FLAC, OGG, M4A) einen **kompletten Notensatz
des ganzen Lieds**: Melodie, Begleitung und Bass mit Tempo, Taktart, Tonart,
Vorzeichen und Akkordsymbolen. Ausgabe als **PDF**, **MusicXML** (zum
Weiterbearbeiten in MuseScore, Sibelius, Finale, Dorico …) und **MIDI**.

![Weboberfläche](docs/screenshot.png)

## So funktioniert es

| Schritt | Verfahren |
|---|---|
| 1. Instrumente trennen *(optional, Besetzung „Band“)* | [Demucs](https://github.com/facebookresearch/demucs) zerlegt das Lied in Gesang, Bass, Schlagzeug, Rest |
| 2. Noten erkennen | [Basic-Pitch](https://github.com/spotify/basic-pitch) (Spotify) – neuronales Netz für mehrstimmige Musik, läuft auf der CPU (ONNX) |
| 3. Geistertöne entfernen | unsichere, leise Noten und aus Obertönen „erratene“ Unteroktaven werden verworfen |
| 4. Tempo und Schläge | eigenes Beat-Tracking aus Klangänderungen und erkannten Noten; folgt auch Tempo-Schwankungen |
| 5. Taktart und „die Eins“ | Akzentmuster aus Harmoniewechseln, Basstönen, langen Tönen und lauten Einsätzen → 3/4 oder 4/4, inkl. Auftakt. Wandert die „Eins“ im Lied (eingeschobene Kurztakte), wechselt die Taktart an dieser Stelle |
| 6. Quantisieren | Noten auf Sechzehntel- bzw. Achtelraster (optional Triolen) |
| 7. Tonart | Vergleich mit Dur-/Moll-Profilen (Kostka/Payne) → Vorzeichen und richtige Schreibweise (ais/b) |
| 8. Akkordsymbole | beste Gesamtfolge über das ganze Lied (Viterbi), aus der Begleitung, je halbem Takt; wiederholte Strophen werden gemeinsam ausgewertet |
| 9. Notensatz | Melodie-System, Klavier (rechte/linke Hand), Bass → MusicXML/MIDI ([music21](https://web.mit.edu/music21/)), PDF über MuseScore oder LilyPond |

### Besetzungen

- **Melodie + Klavier** (Standard): oberste Stimme als eigenes Melodiesystem, darunter die Begleitung als Klaviersatz
- **Klaviersatz**: alles auf zwei Systemen wie ein Klavierarrangement
- **Leadsheet**: nur Melodie mit Akkordsymbolen
- **Band** (empfohlen für Lieder mit Gesang): Gesang, Klavier/Begleitung und Bass aus getrennten Spuren (benötigt Demucs)
- **Gesang + Akkorde**: getrennte Gesangsstimme mit Akkordsymbolen, wie im Songbook (benötigt Demucs)

## Installation

Voraussetzungen: **Python 3.10 oder neuer** (getestet mit 3.11 – 3.13). **ffmpeg** nur für M4A nötig;
MP3, WAV, FLAC und OGG gehen ohne.

```bash
# Linux / macOS
./install.sh

# Windows
install.bat
```

Optional:

- **PDF-Ausgabe**: [MuseScore](https://musescore.org) *oder* [LilyPond](https://lilypond.org) installieren.
  Ohne beides gibt es MusicXML + MIDI; das MusicXML in MuseScore öffnen und dort drucken.
- **Instrumententrennung** (Besetzung „Band“): `.venv/bin/pip install demucs`
  (mehrere GB Speicherplatz; lädt beim ersten Lauf das Modell herunter; rund 90 Sekunden
  für ein 3½-Minuten-Lied auf 4 CPU-Kernen, mit Grafikkarte schneller).

## Benutzung

### Weboberfläche

```bash
./start.sh        # Windows: start.bat
```

Öffnet <http://127.0.0.1:8001>. MP3 hineinziehen → **Noten erzeugen** → Notenbild
erscheint im Browser, darunter Downloads (PDF, MusicXML, MIDI) und ein Player
zum Anhören des Ergebnisses.

### Kommandozeile

```bash
.venv/bin/python -m notenscanner lied.mp3                      # → ./noten/
.venv/bin/python -m notenscanner *.mp3 -o meine_noten          # viele Lieder auf einmal
.venv/bin/python -m notenscanner lied.mp3 -a klavier --tempo 92 --takt 3/4 --tonart G
.venv/bin/python -m notenscanner lied.mp3 -a band               # mit Demucs
```

| Option | Bedeutung |
|---|---|
| `-a, --satz` | `melodie+klavier` (Standard), `klavier`, `leadsheet`, `band`, `gesang` |
| `--tempo BPM` | Tempo vorgeben statt automatisch |
| `--takt 3/4` | Taktart vorgeben (2/4, 3/4, 4/4, 6/4) |
| `--tonart G` | Tonart vorgeben (`G` = G-Dur, `e` = e-Moll, `B-` = B-Dur, `f#` = fis-Moll) |
| `--raster 8` | gröberes Raster (Achtel) → einfacher zu lesen |
| `--triolen` | Triolen erkennen |
| `--empfindlichkeit 0.6` | höher = nur deutliche Noten, niedriger = mehr Noten |
| `--min-dauer 120` | kürzere Noten (ms) ignorieren |
| `--max-stimmen 3` | höchstens 3 Noten pro Akkord (leichter spielbar) |
| `--ohne-duett` | bei `band`/`gesang` keine zweite Singstimme suchen |
| `--keine-akkorde` | keine Akkordsymbole |
| `--kein-pdf` | nur MusicXML + MIDI |

## Wie genau ist das?

Gemessen an 26 zufällig gezogenen Stücken (Bach, Mozart, Haydn, Beethoven u. a.),
die **nicht** zum Einstellen benutzt wurden. Die MP3s wurden mit einem
Software-Synthesizer aus bekannten Noten erzeugt (Klavier, Streicher,
Band-Klänge, teils mit Schlagzeug). **Echte Aufnahmen sind schwieriger.** An einem
echten Lied mit Sologesang stimmten 95 % der messbaren Tonhöhen mit einem zweiten
Verfahren (CREPE) überein, 94 % der gesungenen Zeit waren mit Noten belegt; für
Duett-Stellen, Rhythmus und Klavier gibt es keine Messung. Zweistimmiger Gesang an zehn
synthetischen Chorsätzen: 63 % statt 33 % der Noten beider Stimmen gefunden, bei
Sologesang keine erfundene Zweitstimme. An einem weiteren Lied stimmten 99 % der
messbaren Gesangstonhöhen, 99 % der gesungenen Zeit waren belegt.

| | Version 1.0 | Version 1.4 |
|---|---|---|
| Gesetzte Noten, die stimmen (Precision) | 68 % | 84 % |
| Gefundene Originalnoten (Recall) | 83 % | 79 % |
| Note **und** Platz im Takt richtig (F1, fertiger Notensatz) | 38 % | 58 % |
| Melodiestimme richtig (F1, bei bekanntem Tempo) | 50 % | 63 % |
| Tempo richtig (±4 %) | 69 % | 100 % (Einstellstücke: 88 %) |
| Taktart richtig (2/4 als 4/4 zählt als richtig) | 62 % | 92 % |
| Vorzeichen (Tonart) richtig | 50 % | 85 % |

Häufigster Restfehler: Das Tempo wird halb oder doppelt so schnell gelesen, oder
die „Eins“ sitzt auf dem falschen Schlag. Dann hilft `--tempo` bzw. `--takt`.
Ein 4-Minuten-Lied braucht rund 15 Sekunden (4 CPU-Kerne, inkl. PDF).

**Ehrlich gesagt:** Automatische Transkription ist nie perfekt. Am besten
klappt es bei Klavier, Gitarre und klar abgemischten Liedern. Bei dichten
Band-Arrangements mit Schlagzeug, Hall und Verzerrung ist die Besetzung
„Band“ (Demucs) deutlich besser, und es werden trotzdem Fehler bleiben. Das
Ergebnis ist ein sehr guter Ausgangspunkt – Feinschliff (Rhythmus-Details,
einzelne falsche Töne) geht am schnellsten, indem man das MusicXML in
MuseScore öffnet und dort korrigiert.

Tipps bei unsauberem Ergebnis:

- Tempo und Taktart selbst angeben (`--tempo`, `--takt`) – dann sitzt das Raster.
- `--raster 8` und `--max-stimmen 3` für ein leichter lesbares Arrangement.
- Bei zu vielen falschen Tönen `--empfindlichkeit 0.6` oder `0.7`.

Bei **Duetten** steht dort, wo zwei Stimmen zugleich singen, die obere im System
„Gesang“ und die untere in „Gesang 2“; wer gerade singt, erkennt das Programm nicht.
Parallelen im Oktavabstand und dritte Stimmen (Chor) fehlen. Kurztakte findet es nur
in längeren Liedern mit klaren Akkordwechseln. Schlagzeug wird nicht notiert.

## Hinweis zum Urheberrecht

Noten von urheberrechtlich geschützten Liedern darf man für den privaten
Gebrauch erstellen; veröffentlichen oder weitergeben ist nur mit Erlaubnis
der Rechteinhaber erlaubt.

## Tests

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest tests
```
