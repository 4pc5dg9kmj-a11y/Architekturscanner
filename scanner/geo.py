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

# Offene WFS-Dienste mit Flurstücken und Gebäuden (Open Data der Vermessungsverwaltungen).
# "status": "geprüft" = von hier aus mit echtem Abruf getestet; "ungeprüft" = Adresse aus den
# Diensteverzeichnissen, aus dem Rechenzentrum nicht erreichbar (TLS-Abbruch) – aus Deutschland
# erreichbar. Bayern und Baden-Württemberg geben ALKIS-Vektordaten nur mit Vereinbarung ab.
# Weitere oder geänderte Dienste in geo_wfs.json eintragen (gleiche Struktur).
_AVE = ["ave:Flurstueck", "ave:GebaeudeBauwerk"]
WFS: dict[str, list[dict]] = {
    "NW": [{"url": "https://www.wfs.nrw.de/geobasis/wfs_nw_alkis_vereinfacht", "types": _AVE, "epsg": 25832, "status": "geprüft"}],
    "BE": [{"url": "https://gdi.berlin.de/services/wfs/alkis_flurstuecke", "types": ["alkis_flurstuecke:flurstuecke"], "epsg": 25833, "status": "geprüft"}],
    "BB": [{"url": "https://isk.geobasis-bb.de/ows/alkis_vereinf_wfs", "types": _AVE, "epsg": 25833, "status": "geprüft"}],
    "SN": [{"url": "https://geodienste.sachsen.de/aaa/public_alkis/vereinf/wfs", "types": _AVE, "epsg": 25833, "status": "geprüft"}],
    "NI": [{"url": "https://opendata.lgln.niedersachsen.de/doorman/noauth/alkis_wfs_einfach", "types": _AVE, "epsg": 25832, "status": "geprüft"}],
    "HB": [{"url": "https://opendata.lgln.niedersachsen.de/doorman/noauth/alkishb_wfs_sf", "types": ["adv:AX_Flurstueck", "adv:AX_Gebaeude"], "epsg": 25832, "status": "geprüft"}],
    "MV": [{"url": "https://www.geodaten-mv.de/dienste/alkis_wfs_einfach", "types": _AVE, "epsg": 25833, "status": "geprüft"}],
    "TH": [{"url": "https://www.geoproxy.geoportal-th.de/geoproxy/services/adv_alkis_wfs", "types": _AVE, "epsg": 25832, "status": "geprüft"}],
    "RP": [{"url": "https://geo5.service24.rlp.de/wfs/alkis_rp.fcgi", "types": _AVE, "epsg": 25832, "status": "geprüft"}],
    "HE": [{"url": "https://www.gds.hessen.de/wfs2/aaa-suite/cgi-bin/alkis/vereinf/wfs", "types": _AVE, "epsg": 25832, "status": "geprüft"}],
    "SH": [{"url": "https://service.gdi-sh.de/WFS_SH_ALKIS_vereinf_OpenGBD", "types": _AVE, "epsg": 25832, "status": "ungeprüft"}],
    "ST": [{"url": "https://www.geodatenportal.sachsen-anhalt.de/wss/service/ST_LVermGeo_ALKIS_WFS_OpenData/guest", "types": _AVE, "epsg": 25832, "status": "ungeprüft"}],
    "HH": [{"url": "https://geodienste.hamburg.de/WFS_HH_ALKIS_vereinfacht", "types": _AVE, "epsg": 25832, "status": "ungeprüft"}],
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


import threading
import time

_geo_lock = threading.Lock()
_geo_queue = threading.BoundedSemaphore(5)  # höchstens fünf wartende Adressanfragen
_geo_last = [0.0]
_geo_cache: dict[str, dict] = {}


def geocode(q: str) -> dict:
    """Adresse → Koordinaten (Nominatim, gedrosselt auf 1 Anfrage/s gemäß Nutzungsrichtlinie, mit Cache)."""
    key = q.strip().lower()
    if key in _geo_cache:
        return _geo_cache[key]
    if not _geo_queue.acquire(blocking=False):  # nicht beliebig viele Anfragen anstauen
        raise RuntimeError("Adresssuche ist ausgelastet, bitte gleich noch einmal versuchen")
    try:
        _geo_lock.acquire()
        if key in _geo_cache:
            return _geo_cache[key]
        wait = 1.1 - (time.time() - _geo_last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            res = _geocode(q)
        finally:
            _geo_last[0] = time.time()
    finally:
        _geo_lock.release()
        _geo_queue.release()
    if len(_geo_cache) > 500:
        _geo_cache.pop(next(iter(_geo_cache)))
    _geo_cache[key] = res
    return res


def _geocode(q: str) -> dict:
    """Adresse oder 'Breite, Länge' -> {lat, lon, land, display}."""
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*", q)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        res = json.loads(_get("https://nominatim.openstreetmap.org/reverse",
                              {"lat": lat, "lon": lon, "format": "jsonv2", "addressdetails": 1, "zoom": 18}))
        if not isinstance(res, dict) or res.get("error"):
            raise LookupError("An dieser Stelle wurde keine Adresse gefunden")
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
    try:
        terrain = gelaende(g["lat"], g["lon"])
    except Exception as exc:  # Gelände ist optional
        terrain = None
        errors.append(f"Gelände: {exc}")
    return {"gml": "<Sammlung>" + "".join(parts) + "</Sammlung>", "origin": origin, "land": land,
            "display": g["display"], "warnings": errors, "gelaende": terrain}


# ---------------------------------------------------------------- Gelände
# Freies Geländemodell: AWS Terrain Tiles (Terrarium-Kodierung, weltweit; in Deutschland aus
# SRTM/EU-DEM, Auflösung ca. 30 m – für die Hangneigung eines Grundstücks ausreichend, für
# Höhenkoten nicht: dafür das DGM1 des Landesvermessungsamts verwenden).
TERRAIN_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
_tiles: dict[tuple[int, int, int], list[list[float]]] = {}


def _png_rgb(data: bytes) -> list[bytes]:
    """Minimaler PNG-Decoder für 8-Bit-RGB/RGBA ohne Interlacing (Terrarium-Kacheln)."""
    import struct
    import zlib
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("keine PNG-Datei")
    pos, idat, w = 8, b"", 0
    while pos < len(data):
        ln, typ = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, inter = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (2, 6) or inter:
                raise ValueError("PNG-Format nicht unterstützt")
            bpp = 3 if ctype == 2 else 4
        elif typ == b"IDAT":
            idat += body
        pos += 12 + ln
    raw, stride, rows, prev = zlib.decompress(idat), w * bpp, [], bytearray(w * bpp)
    for r in range(h):
        f, line = raw[r * (stride + 1)], bytearray(raw[r * (stride + 1) + 1:(r + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if f == 1: line[i] = (line[i] + a) & 255
            elif f == 2: line[i] = (line[i] + b) & 255
            elif f == 3: line[i] = (line[i] + ((a + b) >> 1)) & 255
            elif f == 4:
                p = a + b - c; pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(bytes(line) if bpp == 3 else bytes(v for k, v in enumerate(line) if k % 4 != 3))
        prev = line
    return rows


def _tile(z: int, x: int, y: int) -> list[list[float]]:
    key = (z, x, y)
    if key not in _tiles:
        req = urllib.request.Request(TERRAIN_URL.format(z=z, x=x, y=y), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            rows = _png_rgb(r.read())
        _tiles[key] = [[row[i] * 256 + row[i + 1] + row[i + 2] / 256 - 32768 for i in range(0, len(row), 3)] for row in rows]
        if len(_tiles) > 64:
            _tiles.pop(next(iter(_tiles)))
    return _tiles[key]


def hoehe(lat: float, lon: float, z: int = 15) -> float:
    """Geländehöhe (m ü. NN, bilinear interpoliert)."""
    n = 2 ** z
    fx = (lon + 180) / 360 * n * 256
    fy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n * 256
    px, py = fx - 0.5, fy - 0.5
    x0, y0 = math.floor(px), math.floor(py)

    def at(X: int, Y: int) -> float:
        t = _tile(z, X // 256, Y // 256)
        return t[Y % 256][X % 256]
    dx, dy = px - x0, py - y0
    return (at(x0, y0) * (1 - dx) * (1 - dy) + at(x0 + 1, y0) * dx * (1 - dy)
            + at(x0, y0 + 1) * (1 - dx) * dy + at(x0 + 1, y0 + 1) * dx * dy)


def gelaende(lat: float, lon: float, radius: float = 60.0, step: float = 10.0) -> dict:
    """Höhenraster um einen Punkt und ausgeglichene Ebene (Hangneigung, Fallrichtung).

    Lokale Koordinaten wie im Grundrissgenerator: x nach Osten, y nach Süden (Meter)."""
    k = int(radius // step)
    my = 110540.0
    mx = 111320.0 * math.cos(math.radians(lat))
    grid, pts = [], []
    for j in range(-k, k + 1):
        row = []
        for i in range(-k, k + 1):
            x, y = i * step, j * step
            h = hoehe(lat - y / my, lon + x / mx)
            row.append(h)
            if math.hypot(x, y) <= 40:
                pts.append((x, y, h))
        grid.append(row)
    # Ebene z = a + bx·x + by·y nach kleinsten Quadraten (Grundstücksbereich ±40 m)
    n = len(pts)
    sx = sum(p[0] for p in pts); sy = sum(p[1] for p in pts); sz = sum(p[2] for p in pts)
    sxx = sum(p[0] ** 2 for p in pts); syy = sum(p[1] ** 2 for p in pts); sxy = sum(p[0] * p[1] for p in pts)
    sxz = sum(p[0] * p[2] for p in pts); syz = sum(p[1] * p[2] for p in pts)
    # kleines 3x3-Gleichungssystem per Cramerscher Regel
    m = [[n, sx, sy], [sx, sxx, sxy], [sy, sxy, syy]]
    v = [sz, sxz, syz]

    def det(a):
        return (a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1]) - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
                + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]))
    d = det(m) or 1.0
    sol = []
    for c in range(3):
        mc = [row[:] for row in m]
        for r in range(3):
            mc[r][c] = v[r]
        sol.append(det(mc) / d)
    a, bx, by = sol
    slope = math.hypot(bx, by) * 100
    fall = math.degrees(math.atan2(-by, -bx))  # Richtung bergab in lokalen Koordinaten
    base = round(a, 2)
    return {"hoehe": base, "neigung": round(slope, 1), "richtung": round(fall, 1), "step": step, "k": k,
            "z": [[round(h - base, 2) for h in row] for row in grid],
            "quelle": "AWS Terrain Tiles (SRTM/EU-DEM, ca. 30 m Raster)"}


def gelaende_adresse(q: str) -> dict:
    g = geocode(q)
    out = gelaende(g["lat"], g["lon"])
    out.update({"land": g["land"], "display": g["display"]})
    return out
