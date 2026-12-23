"""Amtliche Flurstücke (ALKIS) für den Grundrissgenerator abrufen.

Ablauf: Adresse -> Koordinate (Nominatim/OpenStreetMap) -> Bundesland ->
UTM-Koordinate (ETRS89, Zone 32 bzw. 33) -> WFS-GetFeature (BBOX) beim
Geodienst des Landes. Das Ergebnis (GML) wird unverändert an den Browser
gegeben; dort werden die Flurstücke gelesen und zur Auswahl angezeigt.

Die WFS-Adressen der Länder ändern sich gelegentlich. Sie lassen sich ohne
Codeänderung über die Datei ``geo_wfs.json`` im Projektordner anpassen bzw.
ergänzen (gleiche Struktur wie ``WFS`` unten).
"""
from __future__ import annotations

import json
import math
import re
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Architekturscanner-Grundriss/1.0"
TIMEOUT = 25

STATES = {
    "Baden-Württemberg": "BW", "Bayern": "BY", "Berlin": "BE", "Brandenburg": "BB", "Bremen": "HB",
    "Hamburg": "HH", "Hessen": "HE", "Mecklenburg-Vorpommern": "MV", "Niedersachsen": "NI",
    "Nordrhein-Westfalen": "NW", "Rheinland-Pfalz": "RP", "Saarland": "SL", "Sachsen": "SN",
    "Sachsen-Anhalt": "ST", "Schleswig-Holstein": "SH", "Thüringen": "TH",
}
# Länder, deren amtliche Lagebezugssystem-Zone 33 ist
ZONE33 = {"BE", "BB", "MV", "SN"}

# Offene WFS-Dienste mit Flurstücken (Open Data). Weitere Länder in geo_wfs.json ergänzen.
WFS: dict[str, list[dict]] = {
    "NW": [
        {"url": "https://www.wfs.nrw.de/geobasis/wfs_nw_alkis_vereinfacht", "version": "2.0.0",
         "types": ["ave:Flurstueck", "ave:GebaeudeBauwerk"], "epsg": 25832},
    ],
    "BE": [
        {"url": "https://gdi.berlin.de/services/wfs/alkis_flurstuecke", "version": "2.0.0",
         "types": ["alkis_flurstuecke:flurstuecke"], "epsg": 25833},
    ],
}


def _load_config() -> dict[str, list[dict]]:
    cfg = dict(WFS)
    f = Path(__file__).resolve().parent.parent / "geo_wfs.json"
    if f.exists():
        cfg.update(json.loads(f.read_text(encoding="utf-8")))
    return cfg


def _get(url: str, params: dict) -> bytes:
    full = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    req = urllib.request.Request(full, headers={"User-Agent": UA, "Accept-Language": "de"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def geocode(q: str) -> dict:
    """Adresse oder 'Breite, Länge' -> {lat, lon, land, display}."""
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*", q)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        res = json.loads(_get("https://nominatim.openstreetmap.org/reverse",
                              {"lat": lat, "lon": lon, "format": "jsonv2", "addressdetails": 1, "zoom": 18}))
        res["lat"], res["lon"] = lat, lon
    else:
        found = json.loads(_get("https://nominatim.openstreetmap.org/search",
                                {"q": q, "format": "jsonv2", "addressdetails": 1, "countrycodes": "de", "limit": 1}))
        if not found:
            raise LookupError("Adresse nicht gefunden")
        res = found[0]
    addr = res.get("address", {})
    state = addr.get("state") or addr.get("city") or ""
    return {"lat": float(res["lat"]), "lon": float(res["lon"]), "land": STATES.get(state), "display": res.get("display_name", q)}


def to_utm(lat: float, lon: float, zone: int) -> tuple[float, float]:
    """Geographische Koordinaten (GRS80) -> UTM Rechtswert/Hochwert."""
    a, f, k0 = 6378137.0, 1 / 298.257222101, 0.9996
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    phi, lam = math.radians(lat), math.radians(lon)
    lam0 = math.radians(zone * 6 - 183)
    n = a / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    t = math.tan(phi) ** 2
    c = ep2 * math.cos(phi) ** 2
    aa = math.cos(phi) * (lam - lam0)
    e4, e6 = e2 * e2, e2 ** 3
    m = a * ((1 - e2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * phi
             - (3 * e2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * math.sin(2 * phi)
             + (15 * e4 / 256 + 45 * e6 / 1024) * math.sin(4 * phi)
             - (35 * e6 / 3072) * math.sin(6 * phi))
    x = k0 * n * (aa + (1 - t + c) * aa ** 3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * ep2) * aa ** 5 / 120) + 500000.0
    y = k0 * (m + n * math.tan(phi) * (aa * aa / 2 + (5 - t + 9 * c + 4 * c * c) * aa ** 4 / 24
                                       + (61 - 58 * t + t * t + 600 * c - 330 * ep2) * aa ** 6 / 720))
    return x, y


def flurstuecke(q: str, land_hint: str | None = None, radius: float = 70.0) -> dict:
    """Flurstücke rund um eine Adresse als GML abrufen."""
    g = geocode(q)
    land = g["land"] or land_hint
    cfg = _load_config()
    services = cfg.get(land or "", [])
    if not services:
        raise LookupError(f"Für {land or 'dieses Bundesland'} ist kein offener Flurstücks-WFS hinterlegt "
                          "(geo_wfs.json ergänzen) – bitte die Flurstücksdatei aus dem Geoportal laden.")
    parts, errors, origin = [], [], None
    for s in services:
        epsg = int(s.get("epsg", 25833 if land in ZONE33 else 25832))
        e, n = to_utm(g["lat"], g["lon"], 33 if epsg % 100 == 33 else 32)
        origin = origin or [e, n]
        bbox = f"{e - radius},{n - radius},{e + radius},{n + radius},urn:ogc:def:crs:EPSG::{epsg}"
        for typ in s["types"]:
            params = {"SERVICE": "WFS", "REQUEST": "GetFeature", "VERSION": s.get("version", "2.0.0"),
                      "TYPENAMES": typ, "TYPENAME": typ, "BBOX": bbox, "SRSNAME": f"urn:ogc:def:crs:EPSG::{epsg}",
                      "COUNT": 300}
            try:
                txt = _get(s["url"], params).decode("utf-8", "replace")
                if "ExceptionReport" in txt[:2000]:
                    raise RuntimeError(re.sub(r"<[^>]+>", " ", txt)[:300].strip())
                parts.append(re.sub(r"^<\?xml[^>]*\?>", "", txt.strip()))
            except Exception as exc:  # ein fehlender Gebäude-Layer soll den Abruf nicht verhindern
                errors.append(f"{typ}: {exc}")
    if not parts:
        raise RuntimeError("WFS-Abruf fehlgeschlagen: " + "; ".join(errors))
    return {"gml": "<Sammlung>" + "".join(parts) + "</Sammlung>", "origin": origin, "land": land,
            "display": g["display"], "warnings": errors}
