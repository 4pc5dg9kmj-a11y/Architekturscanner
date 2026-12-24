# Grundrissgenerator

Eine einzige HTML-Datei, kein Build, keine Abhängigkeiten (pdf.js wird nur beim
Laden eines PDF-Lageplans nachgeladen). Läuft auf Handy, Tablet und PC.

## Schritt für Schritt (Assistent)

Beim ersten Start (und über „Neues Projekt Schritt für Schritt“) führt ein
Assistent durch das Projekt. Ein neues Projekt beginnt leer; der bisherige
Entwurf bleibt im Tab „Übergabe“ unter „Frühere Stände“ (bis zu sechs, nur in
diesem Browser). „Abbrechen“ stellt den Stand vor dem Assistenten wieder her.
Adresse und Haushalt eines Projekts ändert „Angaben im Assistenten ändern“.

1. **Grundstück** – Adresse eingeben. Das Bundesland wird erkannt (offline aus
   der Postleitzahl, mit laufendem Server exakt über die amtliche Adresssuche),
   damit gilt automatisch die richtige Landesbauordnung (z. B. § 6 HBO in
   Hessen). Grenze: amtliches Flurstück zur Adresse (Server), Datei aus dem
   Geoportal oder Breite × Tiefe.
2. **Bebauungsplan** – GRZ, GFZ, Vollgeschosse, Baugrenze, Dach – oder kein
   B-Plan (§ 34 BauGB).
3. **Haushalt** – Haustyp, Erwachsene, Kinder, Homeoffice, Gast, Küche,
   barrierefrei, Keller. Daraus entsteht das Raumprogramm (Richtwerte nach
   DIN 18011); die Geschosszahl folgt aus Haustyp, B-Plan, Baufenster und GRZ,
   die Geschosse werden flächengleich verteilt.
4. **Entwurfsziel** – schöne Architektur oder möglichst günstig.
5. **Wünsche & Budget** (freiwillig) – Muss, Kann, Fragen, Budget, Termin.
6. **Zusammenfassung** – alle abgeleiteten Vorgaben, dann „Grundriss erzeugen“.

## Amtliche Daten automatisch (ohne eigenen Server)

Die Seite ruft die Dienste direkt aus dem Browser ab – Adresse eingeben genügt:

1. **Adresse → Koordinaten und Bundesland** (Nominatim/OpenStreetMap, 1 Anfrage/s).
2. **Flurstücke und Gebäude** im Umkreis von 70 m aus dem offenen ALKIS-WFS des
   Landes; das Flurstück am Adresspunkt wird übernommen – liegt dort eine
   Straßen-/Wegeparzelle oder ein sehr großes Flurstück, das nächstgelegene
   Baugrundstück (mit Hinweis). Straßenseite, Baufenster und Ausrichtung folgen.
3. **Gelände** (Hangneigung, Raster) aus den AWS Terrain Tiles.
4. Landesbauordnung, Abstandsflächen und Vollgeschossregeln aus dem Bundesland.

| Land | Flurstücke/Gebäude | Stand |
|---|---|---|
| BB, BE, HB, HE, MV, NI, RP, SN, TH | offener ALKIS-WFS | mit echtem Abruf getestet |
| NW | offener ALKIS-WFS | früher getestet; aus dem Test-Rechenzentrum zeitweise nicht erreichbar |
| HH, SH, ST | offener ALKIS-WFS | Adresse aus Diensteverzeichnis, aus dem Test-Rechenzentrum nicht erreichbar |
| BY, BW | nur mit Vereinbarung | Datei aus dem Geoportal laden |
| SL | kein freier WFS bekannt | Datei aus dem Geoportal laden |

In der **Claude-Vorschau** (Artifact) sind Abrufe externer Dienste gesperrt –
dort bitte die Website-Version nutzen oder die Flurstücksdatei laden. Mit
laufendem Server (`/grundriss/`) gehen die Abrufe über den Server
(`scanner/geo.py`, Dienste dort und in `geo_wfs.json` konfigurierbar).

### Als Website veröffentlichen (GitHub Pages)

Repository → Settings → Pages → „Deploy from a branch“, Branch
`claude/lucid-cray-ggy1ik` (bzw. nach dem Mergen den Standard-Branch), Ordner
`/ (root)`. Danach läuft der Generator unter
`https://4pc5dg9kmj-a11y.github.io/architekturscanner/grundriss/` – mit
automatischem Datenabruf und als installierbare App.

## Fenster nach Richtlinien

Fenster werden je Raum automatisch bemessen und angeordnet:

- **Fensterfläche ≥ 1/8** der Netto-Grundfläche (Landesbauordnungen, Rohbaumaß).
- **Tageslichtquotient** je Nutzung (Richtwerte: Wohnen, Küche, Kind, Arbeiten
  1,5 %, Schlafen 1,0 %), berechnet aus Fensterfläche, Raumoberflächen und
  Verglasungsanteil.
- **Raumtiefe ≤ 2,5 × Sturzhöhe** bei einseitiger Belichtung, sonst Hinweis.
- **2. Rettungsweg**: in jedem nicht ebenerdigen Geschoss ein Fenster mit
  lichter Öffnung ≥ 0,90 × 1,20 m und Brüstung ≤ 1,20 m.
- Hinweise zu Absturzsicherung (Brüstung < 0,80 m im OG) und sommerlichem
  Wärmeschutz (viel Glas nach Süd/West, DIN 4108-2).
- Erdreich: liegt eine Außenwand im Hang, sitzen Fenster über der
  Geländeoberkante (Oberlicht) oder entfallen; Fenstertüren nur auf
  Geländeniveau. Im Dachgeschoss werden Traufseiten zu Dachflächenfenstern.

Stil (Tab „Gebäude“ oder Assistent):

| Stil | Anordnung |
|---|---|
| Modern | Bandfenster und bodentiefe Verglasung, einheitliche Sturzlinie bis unter die Decke, Wohnen über Eck |
| Klassisch | stehende Einzelfenster in Standardgrößen, symmetrisch, Fenstertür zum Garten |
| Bungalow | liegende Formate, breite Terrassen-Schiebetür, horizontale Betonung |

## Gelände, Hanggeschoss und Vollgeschosse

- **Hangneigung** und Gefällerichtung im Tab „Lage“ oder im Assistenten. Mit
  laufendem Server kommen sie automatisch aus einem freien Geländemodell (AWS
  Terrain Tiles, SRTM/EU-DEM, ca. 30 m Raster – für Neigung geeignet, nicht für
  Höhenkoten; dafür das DGM1 des Landes bzw. den Vermesser nutzen).
- **Höhenlage**: Höhen relativ zum mittleren Gelände am Gebäude. Der
  EG-Fußboden wird automatisch gesetzt – mit Hanggeschoss so hoch wie möglich,
  ohne dass das Untergeschoss zum Vollgeschoss wird. Manuell überschreibbar.
- **Vollgeschoss nach Landesrecht** (vereinfacht): Deckenoberkante im Mittel
  mehr als 1,40 m über Gelände (Bayern 1,20 m, NRW 1,60 m); Dachgeschoss ist
  Vollgeschoss, wenn es auf mehr als 2/3 der Fläche 2,30 m hoch ist (BW, NRW
  3/4; Niedersachsen 1/2 bei 2,20 m). Geprüft werden Vollgeschosse statt
  Geschosse gegen den Bebauungsplan; die GFZ zählt nur Vollgeschosse
  (§ 20 BauNVO).
- **Wohnfläche nach WoFlV**: Dachschrägen < 1 m nicht, 1–2 m zur Hälfte;
  Kellerräume als Zubehör nicht. Der Tab „Regeln“ zeigt, wie viel Wohnfläche
  in Geschossen liegt, die nicht als Vollgeschoss zählen.
- Aufenthaltsräume im UG brauchen die lichte Mindesthöhe (2,40 m, BW 2,30 m)
  und Fenster über Gelände; Hinweis, wenn der Hauseingang eine Außentreppe
  braucht.

## 3D-Ansicht

Knopf „3D“: Gelände mit Höhenlinien, Grundstück und Baufenster, das Gebäude
mit allen Geschossen, Fenstern, Haustür und Dach (Sattel, Walm, Pult, Flach),
Nachbargebäude aus ALKIS halbtransparent. Ziehen dreht, zwei Finger oder
Mausrad zoomen. Eigener Software-Renderer – läuft ohne Bibliothek, auch offline.

## App und Website

Über den Server (`/grundriss/`) ist der Generator eine installierbare Web-App
(PWA: Manifest, Service Worker, Icon) – „Als App installieren“ erscheint im
Kopf, danach startet er im eigenen Fenster und funktioniert offline (Geodaten
brauchen Verbindung). Layout für Handy (Touch, Safe Areas), Tablet und Desktop.

## Bedienung

1. **Raumbuch** (Tab „Räume“): Vorlage wählen oder Räume einfügen (`Küche 12`,
   `2x Kind 13 OG`, Excel-Spalten Name ⇥ Fläche ⇥ Geschoss). Flur und Treppe
   gehören nicht ins Raumbuch – sie werden automatisch geplant.
2. **Räume verschieben**: Raum greifen und auf einen anderen Raum ziehen –
   linke/rechte Hälfte = davor/dahinter, Mitte = tauschen, andere Zone oder
   Stirnseite des Hauses = dorthin verlegen. Den Flur nach oben/unten ziehen,
   die Treppe seitlich (gilt für alle Geschosse).
3. **Regeln** (Tab „Regeln“): Prüfergebnis mit allen Verstößen (antippen springt
   zum Raum), Bundesland/Landesbauordnung, Gebäudeart, Geschosshöhe, Dach,
   GRZ/GFZ/Vollgeschosse aus dem B-Plan, Flurbreite, Türbreite, barrierefrei,
   Treppenform und Laufbreite, Mindestbreiten und Seitenverhältnisse je Nutzung.
4. **Lage** (Tab „Lage“): Flurstück aus dem Geoportal übernehmen
   (GeoJSON, ALKIS-GML/NAS, DXF, KML oder Koordinatenliste) und antippen.
   Straßenseite wird geschätzt; je Kante Straße/Nachbar und Straßenbreite oder
   ein manueller Abstand. Alternativ Lageplan als Bild/PDF kalibrieren und
   Grenze nachzeichnen.
5. **Übergabe** (Tab „Übergabe“): siehe unten.

## Übergabe an das Architekturbüro

- **Planmappe (PDF, A3)**: Deckblatt, Lageplan, bemaßte Grundrisse 1:100, zwei
  Schnitte, vier Ansichten, Flächen und Baurecht, Baubeschreibung, Prüfliste,
  Wünsche und Fotos. Jedes Blatt trägt „Vorentwurf – nicht geprüft“.
- **CAD**: DXF (R12, Meter, Layer) und IFC4 (Wände, Decken, Öffnungen, Räume,
  Dach, Treppe). Die Projektdatei (JSON) enthält den ganzen Entwurf.
- **Paket (ZIP)** oder **Link**: Der Link enthält die Projektdaten selbst, es
  gibt keinen Server. Wer den Link hat, kann den Entwurf öffnen. Fotos stecken
  nur in Paket und Projektdatei.
- **Prüfliste**: Regelverstöße und Hinweise mit Status und Anmerkungen beider
  Seiten. **Varianten** merken, vergleichen, zurückholen. **Stand
  festschreiben** schützt vor versehentlichen Änderungen; das ist keine
  rechtliche Freigabe.

Die App erstellt eine Entwurfsvorlage. Prüfung, Bauvorlagen und Nachweise
bleiben bei der bauvorlageberechtigten Person und den Fachplanern.
Marktkonzept: [docs/MARKTKONZEPT.md](../docs/MARKTKONZEPT.md)

## Entwurfsziel: schöne Architektur oder möglichst günstig

Im Tab „Gebäude“ wählbar; der Plan wird danach neu geplant.

**Schöne Architektur – frei gestalten:** großzügige Fenster, Wohnen über Eck,
zum Garten (weg von der Straße) und zur Sonne, Kopfräume über die ganze
Haustiefe erlaubt. Kosten werden nur angezeigt.

**Möglichst günstig bauen** – eingearbeitete Kostenregeln:

| Regel | Warum es spart |
|---|---|
| Deckenspannweite ≤ 5,0 m (einstellbar) | einfache Decke (ca. 18–20 cm) ohne Unterzug, tragende Flurwände übereinander |
| Nassräume gebündelt und übereinander | ein Installationsstrang statt mehrerer (je Strang ca. 4.500 €) |
| Kompakter Baukörper, Rechteck ohne Versprünge | wenig Außenwand und Ecken je m² Wohnfläche |
| Zweigeschossig statt Bungalow | Dach und Bodenplatte verteilen sich auf mehr Fläche |
| Geschosse gleich groß („Geschosse ausgleichen“) | keine gebaute Leerfläche |
| Fenster nur nach Bedarf (≥ 1/8 der Fläche) | Fenster kosten ein Vielfaches der Wand |
| Außenmaße im 12,5-cm-Mauerwerksraster | weniger Zuschnitt und Verschnitt |
| Gerade Treppe, Satteldach, Bodenplatte statt Keller | jeweils die günstigere Bauart |
| Kurzer, nicht zu breiter Flur | weniger Verkehrsfläche |

Eine **Grobkostenschätzung** (KG 300 + 400 nach DIN 276, Elementmethode mit
Richtwerten, Preisstand 2026, ± 25 %, Preisniveau der Region einstellbar)
zeigt Kosten je Bauteil, €/m² BGF und Nutzfläche sowie die Kostentreiber mit
geschätzter Ersparnis. Sie ersetzt keine Kostenberechnung.

## Live-Abruf amtlicher Flurstücke

Mit laufendem Server (`python server.py`, dann <http://localhost:8000/grundriss>)
erscheint im Tab „Lage“ ein Adressfeld. Der Server sucht die Adresse
(OpenStreetMap/Nominatim), erkennt das Bundesland, rechnet nach UTM
(ETRS89) um und lädt die Flurstücke ringsum vom ALKIS-WFS des Landes
(`scanner/geo.py`). Hinterlegt sind die offenen Dienste von NRW und Berlin;
weitere Länder lassen sich in `geo_wfs.json` ergänzen:

```json
{ "BY": [{ "url": "https://…/wfs", "version": "2.0.0", "types": ["…:Flurstueck"], "epsg": 25832 }] }
```

## Prinzip

Jedes Geschoss folgt einem **Erschließungstyp**: Mittelflur (Zweibund) mit
tiefer Wohnzone und schmaler Nebenzone, oder Seitenflur (Einbund). Große Räume
können als Kopfraum über die ganze Tiefe liegen. Der Flur hat die eingestellte
lichte Breite; die Treppe (nach DIN 18065 berechnet) liegt in allen Geschossen
übereinander. Das Regelwerk prüft:

- Zugang: jeder Raum hat eine Tür (≥ Türbreite) zu Flur oder Diele; erlaubte
  Durchgänge (Küche über Wohnen, Ankleide/Elternbad über Schlafen, Speisekammer
  über Küche oder frei gewählt „Zugang über“)
- Hauseingang an der Außenwand von Diele oder Flur, möglichst zur Straße
- Mindestbreiten und max. Seitenverhältnis je Nutzung (kein „Schlauch“),
  barrierefrei mit Bewegungsflächen nach DIN 18040-2
- Belichtung: Aufenthaltsräume brauchen Außenwand für Fenster ≥ 1/8 der Fläche
- Flurbreite ≥ 1,00 m (barrierefrei 1,20 m), Treppenlaufbreite, Anschluss an den Flur
- Abstandsflächen nach der gewählten Landesbauordnung (Faktor · H, Mindestmaß;
  an Straßen bis zur Straßenmitte), Baufenster, GRZ, GFZ, Vollgeschosse

Varianten entstehen zufällig und werden nach diesen Regeln bewertet; Türen und
Fenster werden automatisch gesetzt. Alle Werte sind Planungsrichtwerte ohne
Gewähr – Bebauungsplan und Bauaufsicht gehen vor.
