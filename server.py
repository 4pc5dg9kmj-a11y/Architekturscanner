"""Architekturscanner – Webserver.

Start:  python server.py   (dann http://localhost:8000 oeffnen)
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from scanner.dxf_export import export_dxf
from scanner.vectorize import VectorizeParams, decode_image, pdf_to_image, vectorize

ROOT = Path(__file__).parent
MAX_UPLOAD = 40 * 1024 * 1024
app = FastAPI(title="Architekturscanner")


@app.post("/api/vectorize")
def api_vectorize(  # ohne async: läuft im Threadpool und blockiert andere Anfragen nicht
    file: UploadFile = File(...),
    min_len: float = Form(12.0),
    merge_gap: float = Form(8.0),
    angle_snap_deg: float = Form(4.0),
    corner_snap: float = Form(7.0),
    max_dim: int = Form(3000),
    corners: str = Form(""),        # JSON: [[x,y],[x,y],[x,y],[x,y]] oder leer
    with_ocr: bool = Form(True),
    pdf_page: int = Form(0),
):
    values = (min_len, merge_gap, angle_snap_deg, corner_snap)
    if not all(math.isfinite(v) and 0 <= v <= 1000 for v in values) or not 200 <= max_dim <= 8000 or not 0 <= pdf_page <= 1000:
        return JSONResponse({"error": "Ungültige Einstellung."}, status_code=400)
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        return JSONResponse({"error": "Datei ist größer als 40 MB."}, status_code=413)
    try:
        if (file.filename or "").lower().endswith(".pdf") or data[:5] == b"%PDF-":
            img = pdf_to_image(data, page=pdf_page)
        else:
            img = decode_image(data)
    except Exception as exc:
        return JSONResponse({"error": f"Datei konnte nicht gelesen werden: {exc}"},
                            status_code=400)

    params = VectorizeParams(
        min_len=min_len, merge_gap=merge_gap, angle_snap_deg=angle_snap_deg,
        corner_snap=corner_snap, max_dim=max_dim,
    )
    corner_pts = None
    if corners:
        try:
            corner_pts = json.loads(corners)
        except (ValueError, RecursionError):
            corner_pts = None
        if not (isinstance(corner_pts, list) and len(corner_pts) == 4 and all(
                isinstance(p, list) and len(p) == 2 and _in_bild(p, img.shape)
                for p in corner_pts)):
            return JSONResponse({"error": "Es werden genau vier Eckpunkte benötigt."}, status_code=400)
    result = vectorize(img, params, corners=corner_pts, with_ocr=with_ocr)
    return JSONResponse(result)


def _in_bild(p, shape) -> bool:
    """Eckpunkt liegt im Bild oder höchstens ein Viertel daneben (begrenzt den Speicher)."""
    return all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and -0.25 * n <= v <= 1.25 * n
        for v, n in zip(p, (shape[1], shape[0]))
    )


@app.post("/api/export-dxf")
def api_export_dxf(project: dict):
    try:
        dxf_bytes = export_dxf(project)
    except Exception as exc:
        return JSONResponse({"error": f"DXF-Export fehlgeschlagen: {exc}"},
                            status_code=400)
    return Response(
        content=dxf_bytes,
        media_type="application/dxf",
        headers={"Content-Disposition": 'attachment; filename="plan.dxf"'},
    )


@app.get("/")
async def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/grundriss")
async def grundriss_ohne_slash():
    return RedirectResponse("/grundriss/")  # Service Worker und Manifest gelten nur unterhalb von /grundriss/


@app.get("/grundriss/")
async def grundriss():
    return FileResponse(ROOT / "grundriss" / "index.html")


@app.get("/api/geo/ping")
def geo_ping():
    return {"ok": True}


@app.get("/api/geo/flurstuecke")
def geo_flurstuecke(q: str, land: str | None = None):
    """Flurstücke rund um eine Adresse vom Geodienst des Landes (ALKIS-WFS)."""
    from scanner.geo import flurstuecke

    try:
        return flurstuecke(q, land)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


@app.get("/api/geo/gelaende")
def geo_gelaende(q: str):
    """Geländeraster und Hangneigung an einer Adresse (freies Geländemodell)."""
    from scanner.geo import gelaende_adresse

    try:
        return gelaende_adresse(q)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


@app.get("/grundriss/manifest.webmanifest")
async def grundriss_manifest():
    return FileResponse(ROOT / "grundriss" / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/grundriss/sw.js")
async def grundriss_sw():
    return FileResponse(ROOT / "grundriss" / "sw.js", media_type="text/javascript", headers={"Service-Worker-Allowed": "/"})


@app.get("/grundriss/icon.svg")
async def grundriss_icon():
    return FileResponse(ROOT / "grundriss" / "icon.svg", media_type="image/svg+xml")


app.mount("/static",StaticFiles(directory=ROOT / "static"), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
