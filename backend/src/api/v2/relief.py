"""API v2 — relief d'une carte : dalles d'altitude de l'IGN, téléchargées une fois à la demande du
traceur puis gardées sur son ordinateur (`{DATA_DIR}/dtm/`). Le moteur ne lit que ces fichiers."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
from fastapi import APIRouter, HTTPException
from scipy import ndimage

from aitraceur.relief.dtm import (
    EPSG,
    TILE_CELLS,
    TILE_M,
    Tile,
    tile_path,
    tiles_covering,
)
from aitraceur.relief.placement import contours, usable_dtm
from api.v2 import leg_store, storage, terrain_store
from api.v2.reading import read_stored_map
from api.v2.terrain_store import MapNotReady, TerrainData

router = APIRouter(prefix="/api/v2/maps/{map_id}/relief", tags=["relief-v2"])

_URL = "https://data.geopf.fr/wms-r/wms"
_LAYERS = (
    "IGNF_LIDAR-HD_MNT_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93",      # laser, pas de 50 cm
    "ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES",                       # RGE ALTI, là où le laser manque
)
_SOURCE_FR = "IGN, LiDAR HD et RGE ALTI, Licence Ouverte 2.0"
_TIMEOUT_S = 30
_ATTEMPTS = 3
_PARALLEL = 4

_NO_DATA_BELOW_M = -500.0
_BLEND_CELLS = 3
"""Au bord d'une zone sans altitude, le serveur mélange les vraies valeurs et le code « absent »."""


class DownloadFailed(Exception):
    """Message prêt pour l'interface."""


_downloads: dict[str, dict] = {}          # carte → {"error"} ; absente si rien n'est en cours
_downloading = threading.Lock()           # une seule carte à la fois : les dalles sont communes


@router.get("")
def get_relief(map_id: str) -> dict:
    """État du relief : `hors_zone`, `absent`, `en_cours`, `erreur`, `pret` ou
    `mal_placee` (les courbes de la carte ne suivent pas le terrain à cet endroit)."""
    data = _data(map_id)
    tiles = tiles_covering(data.geoms["mapped"], data.epsg)
    missing = _missing(tiles)
    task = _downloads.get(map_id)
    out = {
        "tiles_total": len(tiles), "tiles_present": len(tiles) - len(missing),
        "size_mb": round(len(missing) * TILE_CELLS**2 * 4 / 1e6), "coverage": None,
        "source_fr": _SOURCE_FR, "error": None,
    }
    if not tiles:
        return out | {"status": "hors_zone"}
    if not missing:
        pkg, reading, _ = read_stored_map(map_id)
        dtm, misplaced = usable_dtm(storage.dtm_dir(), data.geoms["mapped"], data.epsg, contours(pkg, reading))
        if misplaced:
            return out | {"status": "mal_placee"}
        return out | {"status": "pret", "coverage": round(dtm.coverage, 3) if dtm else 0.0}
    if task is None:
        return out | {"status": "absent"}
    return out | ({"status": "erreur", "error": task["error"]} if task["error"] else {"status": "en_cours"})


@router.post("/download")
def post_download(map_id: str) -> dict:
    """Télécharge les dalles manquantes en tâche de fond ; suivre avec `GET …/relief`."""
    data = _data(map_id)
    tiles = tiles_covering(data.geoms["mapped"], data.epsg)
    if not tiles:
        raise HTTPException(status_code=422, detail="Le relief de l'IGN ne couvre que la France métropolitaine.")
    missing, running = _missing(tiles), _downloads.get(map_id)
    if missing and (running is None or running["error"]):
        _downloads[map_id] = {"error": None}
        threading.Thread(target=_download, args=(map_id, missing), daemon=True).start()
    return get_relief(map_id)


def _data(map_id: str) -> TerrainData:
    if not storage.package_exists(map_id):
        raise HTTPException(status_code=404, detail=f"Carte inconnue : {map_id!r}")
    try:
        return terrain_store.terrain_data(map_id)
    except MapNotReady as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _missing(tiles: list[Tile]) -> list[Tile]:
    return [t for t in tiles if not tile_path(storage.dtm_dir(), t).exists()]


def _download(map_id: str, tiles: list[Tile]) -> None:
    try:
        with _downloading, httpx.Client(timeout=_TIMEOUT_S) as client, ThreadPoolExecutor(_PARALLEL) as pool:
            jobs = [
                pool.submit(lambda t=tile: _save(tile_path(storage.dtm_dir(), t), fetch_tile(client, t)))
                for tile in _missing(tiles)
            ]
            try:
                for job in jobs:
                    job.result()
            finally:
                pool.shutdown(cancel_futures=True)       # après un échec, inutile de continuer
    except DownloadFailed as exc:
        _downloads[map_id] = {"error": str(exc)}
    except Exception as exc:      # l'état ne doit pas rester « en cours » pour toujours
        _downloads[map_id] = {"error": f"Le téléchargement du relief a échoué : {exc}"}
        raise
    else:
        leg_store.forget(map_id)            # les jambes seront recalculées avec les montées
        _downloads.pop(map_id, None)


def _save(path: Path, z: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as out:
        np.save(out, z)
    tmp.replace(path)


def fetch_tile(client: httpx.Client, tile: Tile) -> np.ndarray:
    """Altitudes d'une dalle ; NaN là où l'IGN n'en a pas (la mer, l'étranger)."""
    z = np.full((TILE_CELLS, TILE_CELLS), np.nan, dtype=np.float32)
    for layer in _LAYERS:
        unknown = np.isnan(z)
        if not unknown.any():
            break
        z[unknown] = _fetch(client, layer, tile)[unknown]
    return z


def _fetch(client: httpx.Client, layer: str, tile: Tile) -> np.ndarray:
    xmin, ymin = (v * TILE_M for v in tile)
    params = {
        "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": layer, "STYLES": "",
        "CRS": f"EPSG:{EPSG}", "BBOX": f"{xmin},{ymin},{xmin + TILE_M},{ymin + TILE_M}",
        "WIDTH": TILE_CELLS, "HEIGHT": TILE_CELLS, "FORMAT": "image/x-bil;bits=32",
    }
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            answer = client.get(_URL, params=params)
            answer.raise_for_status()
            break
        except httpx.HTTPError as exc:
            if attempt == _ATTEMPTS:
                raise DownloadFailed(
                    "Le site de l'IGN ne répond pas : vérifiez la connexion Internet, puis réessayez."
                ) from exc
    if len(answer.content) != TILE_CELLS**2 * 4:         # une erreur de l'IGN arrive en texte
        raise DownloadFailed("Le site de l'IGN a renvoyé une réponse inattendue. Réessayez plus tard.")
    z = np.frombuffer(answer.content, dtype="<f4").reshape(TILE_CELLS, TILE_CELLS).copy()
    absent = z < _NO_DATA_BELOW_M
    if absent.any():
        z[ndimage.binary_dilation(absent, iterations=_BLEND_CELLS)] = np.nan
    return z
