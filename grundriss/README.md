# Grundrissgenerator

Eine einzige HTML-Datei, kein Build, keine Abhängigkeiten (pdf.js wird nur beim
Laden eines PDF-Lageplans nachgeladen). Läuft auf Handy, Tablet und PC.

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
