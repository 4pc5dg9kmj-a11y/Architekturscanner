# Grundrissgenerator

Eine einzige HTML-Datei, kein Build, keine Abhängigkeiten (pdf.js wird nur beim
Laden eines PDF-Lageplans nachgeladen).

## Bedienung

1. **Raumbuch**: Vorlage wählen oder Räume einfügen (`Küche 12`, `2x Kind 13 OG`,
   Excel-Spalten Name ⇥ Fläche ⇥ Geschoss).
2. **Räume verschieben**: Raum greifen und auf die Seite eines anderen Raums
   ziehen → er dockt dort an. Raummitte → beide tauschen. Außen an den
   Gebäuderand → Raum über die ganze Seite. Antippen wählt den Raum
   (Nutzung, „soll angrenzen an“).
3. **Gebäude**: Griffe ✥ verschieben, ↔/↕ Breite/Tiefe, ⟳ drehen (rastet an
   Grundstückskanten ein). Kubatur automatisch oder fest.
4. **Lageplan**: Bild/PDF laden → Maßstab kalibrieren (2 Punkte + Länge) →
   Grenze nachzeichnen → Abstände für alle Kanten oder je Kante (Modus
   „Grundstück“, Kante antippen). Baufenster = Grundstück minus Abstände.
5. **Export**: PNG, SVG, DXF, Projekt-JSON.

## Prinzip

Jedes Geschoss ist ein *Schnittbaum* (slicing tree): das Gebäuderechteck wird
rekursiv horizontal/vertikal geteilt, die Teilungen sind flächenproportional.
Dadurch ist der Plan immer lückenlos, und jede Ziehbewegung ist eine einfache
Baumoperation (entfernen + neben Zielraum einfügen bzw. tauschen). Varianten
entstehen aus zufälligen Bäumen, bewertet nach Raumproportionen, Mindestbreiten
und Nachbarschaftswünschen.
