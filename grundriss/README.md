# Grundrissgenerator

Eine einzige HTML-Datei, kein Build, keine Abhängigkeiten (pdf.js wird nur beim
Laden eines PDF-Lageplans nachgeladen). Läuft auf Handy, Tablet und PC.

## Schritt für Schritt (Assistent)

Beim ersten Start (und über „Neues Projekt Schritt für Schritt“) führt ein
Assistent durch das Projekt:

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
5. **Zusammenfassung** – alle abgeleiteten Vorgaben, dann „Grundriss erzeugen“.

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
5. **Export**: PNG, SVG, DXF (Layer für Grundstück, Baufenster,
   Abstandsflächen, Wände, Türen, Fenster, Raumstempel), Projekt-JSON.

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
