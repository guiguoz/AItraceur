# =============================================
# Point d'entrée FastAPI
# Import KMZ/XML & Affichage Carte
# =============================================

import sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.stderr.reconfigure(encoding='utf-8', errors='replace')

from typing import List, Any, Dict, Optional
from pathlib import Path
import uuid
import tempfile
import math

from fastapi import FastAPI, UploadFile, File, Form, Depends, HTTPException, status, Body
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from src.core.config import settings
from src.api.capture import capture_request
from src.core.database import get_db, engine, Base
from src.models.circuit import Circuit, ControlPoint
from src.models.competition import Competition
from src.schemas.circuit import (
    CircuitResponse,
    CircuitCreate,
    CircuitListResponse,
    ControlPointResponse,
)
from src.services.terrain.lidar_manager import LIDARManager, BoundingBox
from src.services.terrain.terrain_analyzer import TerrainAnalyzer, calculate_runnability_score
from src.services.terrain.osm_fetcher import OSMFetcher, extract_sprint_features
from src.services.terrain.elevation_fetcher import fetch_elevations
from src.services.terrain.overlay_builder import OverlayBuilder
from src.services.terrain.urban_osm_processor import (
    UrbanOSMProcessor,
    UrbanControlDetector,
)
from src.services.optimization.detector import ProblemDetector
from src.services.optimization.route_calculator import (
    RouteCalculator,
    PositionOptimizer,
    estimate_circuit_time,
)

# Sprint 6: Base de connaissances RAG
from src.services.knowledge_base import (
    AIAssistant,
    RAGBuilder,
    DocumentLoader,
    VikazimutScraper,
    OfficialDocuments,
    KnowledgeChunk,
    RouteGadgetScraper,
    RouteAnalyzer,
)

# Sprint 7: Génération de circuits
from src.services.generation import (
    AIGenerator,
    GenerationRequest,
    CircuitScorer,
    compare_circuits,
)

# RouteAI Integration
from src.services.generation import (
    MapProcessor,
    PathFinder,
    TSPSolver,
    GridNode,
)

# Sprint 9: Exports
from src.services.export import (
    export_circuit_to_iof,
    export_circuit_to_gpx,
    export_circuit_to_pdf,
    export_circuit_to_kml,
    export_circuit_to_kmz,
)

# Import: KMZ/KML and IOF XML
from src.services.importers.kml_importer import (
    KMLImporter,
    convert_kmz_to_circuits,
    import_kmz_file,
    import_kml_file,
)
from src.services.importers.iof_importer import (
    IOFImporter,
    convert_iof_to_circuits,
    import_iof_file,
)
from src.services.ocad.terrain_descriptor import (
    describe_course_terrain,
    describe_terrain_around_control,
)
from src.services.knowledge_base.local_rag import LocalRAG
from src.services.controleur.controleur import ControleurSprint
from src.services.controleur.traceur_corrections import apply_corrections
from src.models.contribution import Contribution, ControlFeature  # noqa: F401 — tables ML

# ── Tâches sprint asynchrones (pattern Task-Status) ──────────────────────────
from concurrent.futures import ThreadPoolExecutor as _SprintTPE

_sprint_tasks: dict = {}          # {task_id: {"status": "processing"|"completed"|"error", "result": ...}}
_circuit_tasks: dict = {}         # {task_id: {"status": "processing"|"completed"|"error", ...}}
_sprint_executor = _SprintTPE(max_workers=3)

# Attractivité injectée dans le KDTree du GA pour les balises déjà posées (mode compétition)
# Valeur > features ISOM standard (~0.5–0.85) → biais soft vers zones existantes
EXISTING_CONTROL_ATT: float = 0.95

# ── Cache SegmentSpatialIndex (endpoint preprocess-ocad) ─────────────────────
_seg_index_cache: dict = {}   # {uuid: SegmentSpatialIndex}
_SEG_CACHE_MAX: int = 30


def _normalize_bbox(b: dict) -> dict:
    """Normalise une bbox {min_x, min_y, max_x, max_y} (WGS84) en garantissant min ≤ max."""
    min_x = float(b.get("min_x", -180))
    max_x = float(b.get("max_x", 180))
    min_y = float(b.get("min_y", -90))
    max_y = float(b.get("max_y", 90))
    if min_x > max_x:
        min_x, max_x = max_x, min_x
    if min_y > max_y:
        min_y, max_y = max_y, min_y
    return {"min_x": min_x, "max_x": max_x, "min_y": min_y, "max_y": max_y}


def _cleanup_sprint_tasks(keep: int = 50) -> None:
    """Garde seulement les <keep> dernières tâches sprint en mémoire."""
    if len(_sprint_tasks) > keep:
        oldest = list(_sprint_tasks.keys())[: len(_sprint_tasks) - keep]
        for k in oldest:
            del _sprint_tasks[k]


# =============================================
# Création de l'application FastAPI
# =============================================
app = FastAPI(
    title="AItraceur API",
    description="API pour l'aide au traçage de parcours de course d'orientation",
    version="0.1.0",  # Sprint 1
    docs_url="/docs",
    redoc_url="/redoc",
)


# =============================================
# Configuration CORS
# =============================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # En production, spécifier les origins autorisés
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API v2 — cartes et symboles + pont v1 (enregistrement au niveau module pour les tests)
# Le moteur v2 s'importe sous le nom « aitraceur » : backend/src doit être un dossier de
# recherche, même quand le serveur est lancé par « uvicorn src.main:app » depuis backend/.
_SRC_DIR = str(Path(__file__).resolve().parent)
if _SRC_DIR not in sys.path:
    sys.path.append(_SRC_DIR)
from src.api.v2.courses import router as _courses_v2_router
from src.api.v2.events import router as _events_v2_router
from src.api.v2.export import router as _export_v2_router
from src.api.v2.legs import router as _legs_v2_router
from src.api.v2.levels import router as _levels_v2_router
from src.api.v2.maps import router as _maps_v2_router
from src.api.v2.relief import router as _relief_v2_router
from src.api.v2.terrain import router as _terrain_v2_router
from src.api.v2.v1_bridge import router as _v1_bridge_router
app.include_router(_courses_v2_router)
app.include_router(_events_v2_router)
app.include_router(_export_v2_router)
app.include_router(_legs_v2_router)
app.include_router(_levels_v2_router)
app.include_router(_maps_v2_router)
app.include_router(_relief_v2_router)
app.include_router(_terrain_v2_router)
app.include_router(_v1_bridge_router)

from src.services.generation.registry_zones import is_registry, shrink_rings
from src.services.generation.site_projection import project_controls, site_points, straight_length_m


# =============================================
# Événements de démarrage/arrêt
# =============================================
@app.on_event("startup")
def startup_event():
    """Code exécuté au démarrage de l'application."""
    # Créer les tables si elles n'existent pas
    Base.metadata.create_all(bind=engine)
    print("[OK] Base de donnees initialisee")

    # Créer le dossier d'upload s'il n'existe pas
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[OK] Dossier d'upload: {settings.UPLOAD_DIR}")


    # Router collecte ML / contribution
    from src.api.contribute import router as contribute_router
    app.include_router(contribute_router, prefix="/api/v1", tags=["Collecte ML"])
    print("[OK] Router /contribute charge")

    # Vérification et téléchargement automatique du modèle ML (thread daemon)
    if settings.AITRACEUR_ONLINE:
        import threading
        from src.services.learning.model_updater import check_and_download
        threading.Thread(target=check_and_download, daemon=True, name="ml-model-updater").start()
    _purge_old_heatmap_caches()


@app.on_event("shutdown")
def shutdown_event():
    """Code exécuté à l'arrêt de l'application."""
    print("[X] Application arretee")


# ---------------------------------------------------------------------------
# Helper : cache disque HeatmapCache (évite de rescorer la même carte)
# ---------------------------------------------------------------------------
def _heatmap_disk_cache_path(map_id: str, bbox: tuple, step_px: int, scorer: str) -> Path:
    import hashlib, tempfile
    key = f"{map_id}|{bbox}|{step_px}|{scorer}"
    h = hashlib.md5(key.encode()).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"aitraceur_hmc_{h}"


def _purge_old_heatmap_caches(max_age_s: float = 86400.0) -> None:
    """Supprime les fichiers cache HeatmapCache plus vieux que max_age_s (default 24h)."""
    import tempfile, time
    _tmp = Path(tempfile.gettempdir())
    now = time.time()
    for f in _tmp.glob("aitraceur_hmc_*.npz"):
        try:
            if now - f.stat().st_mtime > max_age_s:
                f.unlink()
        except Exception:
            pass


def _apply_oob_mask(heatmap_cache: "object", oob_polygons: list, mpp: float, dilation_m: float = 5.0) -> None:
    """
    Rasterise les polygones OOB sur heatmap_cache.forbidden_mask (in-place).
    Utilisé par _circuit_impl et _sprint_impl pour uniformiser la logique OOB.
    dilation_m : buffer physique en mètres (5m en sprint, plus en forêt si besoin).
    """
    if not oob_polygons or heatmap_cache is None:
        return
    # Diagnostic input avant traitement
    _p0 = oob_polygons[0][0] if oob_polygons and oob_polygons[0] else None
    print(
        f"[oob-mask-input] polygons={len(oob_polygons)} bbox={heatmap_cache.bbox} "
        f"map_w={heatmap_cache.map_w} map_h={heatmap_cache.map_h} "
        f"first_pt={_p0}",
        flush=True,
    )
    try:
        import numpy as _np_oob
        from PIL import Image as _PILImg, ImageDraw as _PILDraw
        from scipy.ndimage import binary_dilation as _bd_oob
        _mb = heatmap_cache.bbox
        _mw, _mh = heatmap_cache.map_w, heatmap_cache.map_h
        _min_lng, _min_lat, _max_lng, _max_lat = _mb
        _mask_img = _PILImg.new("L", (_mw, _mh), 0)
        _draw = _PILDraw.Draw(_mask_img)
        def _to_px(_lng, _lat):
            return (
                int((_lng - _min_lng) / max(_max_lng - _min_lng, 1e-9) * _mw),
                int((1.0 - (_lat - _min_lat) / max(_max_lat - _min_lat, 1e-9)) * _mh),
            )
        for _poly in oob_polygons:
            _pts = [_to_px(p[0], p[1]) for p in _poly if len(p) >= 2]
            if len(_pts) >= 3:
                _draw.polygon(_pts, fill=255)
        _oob_arr = _np_oob.array(_mask_img, dtype=bool)
        _kpx = max(3, min(20, int(dilation_m / max(mpp, 0.1))))
        _oob_dil = _bd_oob(_oob_arr, structure=_np_oob.ones((_kpx, _kpx), dtype=bool)).astype(bool)
        if heatmap_cache.forbidden_mask is not None:
            heatmap_cache.forbidden_mask = heatmap_cache.forbidden_mask | _oob_dil
        else:
            heatmap_cache.forbidden_mask = _oob_dil
        print(
            f"[oob-mask] dilation={dilation_m}m kernel={_kpx}px "
            f"polygons={len(oob_polygons)} "
            f"mask_fraction={float(heatmap_cache.forbidden_mask.mean()):.3f}",
            flush=True,
        )
    except Exception as _oob_err:
        import traceback as _tb_oob
        print(f"[oob-mask-error] {repr(_oob_err)}", flush=True)
        _tb_oob.print_exc()


# =============================================
# Route: Page d'accueil
# =============================================
@app.get("/")
def root():
    """Page d'accueil de l'API."""
    return {
        "name": "AItraceur API",
        "version": "0.1.0",
        "description": "Aide au traçage de parcours de CO",
        "docs": "/docs",
        "sprint": "Import KMZ/XML & Affichage Carte",
    }


# =============================================
# Route: Health check
# =============================================
@app.get("/health")
def health_check():
    """Vérifie que l'API fonctionne."""
    return {"status": "healthy"}


@app.get("/api/v1/models/status")
def models_status():
    """Statut des modèles ML actifs (CNN ONNX vs XGBoost fallback)."""
    _base = Path(__file__).parents[1]
    cnn_file = (_base / "data" / "models" / "control_scorer_cnn.onnx").exists()
    xgb_file = (_base / "data" / "models" / "patch_scorer_v2.pkl").exists()
    try:
        import onnxruntime as _ort
        ort_ok = True
        ort_version = _ort.__version__
    except ImportError:
        ort_ok = False
        ort_version = None
    cnn_active = cnn_file and ort_ok
    return {
        "cnn_onnx": {
            "file": cnn_file,
            "onnxruntime": ort_ok,
            "onnxruntime_version": ort_version,
            "active": cnn_active,
        },
        "xgboost": {
            "file": xgb_file,
            "active": not cnn_active and xgb_file,
        },
    }


# =============================================
# Route: Upload de carte overlay KMZ/KML
# =============================================
@app.post(
    "/api/v1/maps/upload-overlay",
    summary="Upload une carte overlay KMZ/KML",
    description="""
    Upload un fichier KMZ ou KML contenant une carte overlay.
    
    Le fichier est analysé et les circuits sont extraits pour affichage sur la carte.
    """,
)
async def upload_overlay(
    file: UploadFile = File(..., description="Fichier KMZ ou KML"),
):
    """
    Upload et parse un fichier KMZ/KML pour obtenir les circuits overlay.

    Returns:
        Circuits extraits du fichier KML
    """
    # Valider l'extension
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in [".kmz", ".kml"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Extension '{file_ext}' non supportée. Utiliser .kmz ou .kml",
        )

    # Sauvegarder le fichier temporairement
    unique_filename = f"{uuid.uuid4()}{file_ext}"
    file_path = settings.UPLOAD_DIR / unique_filename

    try:
        content = await file.read()

        if len(content) > settings.MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Fichier trop volumineux (max {settings.MAX_UPLOAD_SIZE / 1024 / 1024} MB)",
            )

        with open(file_path, "wb") as f:
            f.write(content)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erreur lors de la sauvegarde: {str(e)}",
        )

    # Parser le fichier
    importer = KMLImporter()

    try:
        if file_ext == ".kmz":
            result = importer.import_kmz(str(file_path))
            print(
                f"[DEBUG] KMZ import - circuits: {len(result.circuits)}, map_image: {result.map_image is not None}, map_filename: {result.map_filename}"
            )
        else:
            result = importer.import_kml(str(file_path))
            print(
                f"[DEBUG] KML import - circuits: {len(result.circuits)}, map_image: {result.map_image is not None}"
            )

        if result.status != "ok":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=result.error or "Erreur lors du parsing KML",
            )

    except HTTPException:
        raise
    except Exception as e:
        print(f"[DEBUG] Error: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erreur lors du parsing: {str(e)}",
        )

    # Convertir en format AItraceur
    circuits = convert_kmz_to_circuits(result)

    # Préparer l'image de la carte (en base64)
    map_image_base64 = None
    if result.map_image:
        import base64

        map_image_base64 = base64.b64encode(result.map_image).decode("utf-8")

    # Use the GroundOverlay bounds directly from the KML
    bounds = {}
    if result.bounds and result.bounds.get("min_lat"):
        bounds = result.bounds.copy()

        # Do NOT adjust bounds based on image aspect ratio - the KML LatLonBox
        # already defines the exact geographic extent where the image should be placed

    elif result.circuits:
        # Fallback: calculate from circuits
        all_lats = []
        all_lons = []
        for circuit in circuits:
            for control in circuit.get("controls", []):
                if "y" in control and "x" in control:
                    all_lats.append(control["y"])
                    all_lons.append(control["x"])
        if all_lats and all_lons:
            bounds = {
                "min_lat": min(all_lats),
                "max_lat": max(all_lats),
                "min_lon": min(all_lons),
                "max_lon": max(all_lons),
            }

    # Clean up temp file
    try:
        file_path.unlink()
    except:
        pass

    # Return circuits and image
    return {
        "success": True,
        "filename": file.filename,
        "file_size": len(content),
        "circuits_found": len(circuits),
        "circuits": circuits,
        "map_image": map_image_base64,
        "map_filename": result.map_filename,
        "bounds": bounds,
        "rotation": result.rotation if hasattr(result, "rotation") else 0.0,
        "image_width": result.image_width if hasattr(result, "image_width") else 0,
        "image_height": result.image_height if hasattr(result, "image_height") else 0,
        "corners": bounds.get("corners") if bounds else None,
    }


# =============================================
# Route: Liste des circuits
# =============================================
@app.get(
    "/api/v1/circuits",
    response_model=CircuitListResponse,
    summary="Liste tous les circuits",
    description="Retourne la liste de tous les circuits uploadés",
)
def list_circuits(skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    """Liste les circuits avec pagination."""
    # Compter le total
    total = db.query(Circuit).count()

    # Récupérer les circuits
    circuits = db.query(Circuit).offset(skip).limit(limit).all()

    return CircuitListResponse(
        circuits=[CircuitResponse.model_validate(c) for c in circuits],
        total=total,
        page=skip // limit + 1,
        page_size=limit,
    )


# =============================================
# Route: Détails d'un circuit
# =============================================
@app.get(
    "/api/v1/circuits/{circuit_id}",
    response_model=CircuitResponse,
    summary="Détails d'un circuit",
    description="Retourne les détails d'un circuit spécifique",
)
def get_circuit(circuit_id: int, db: Session = Depends(get_db)):
    """Retourne un circuit par son ID."""
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    return CircuitResponse.model_validate(circuit)


# =============================================
# Route: Supprimer un circuit
# =============================================
@app.delete(
    "/api/v1/circuits/{circuit_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprime un circuit",
)
def delete_circuit(circuit_id: int, db: Session = Depends(get_db)):
    """Supprime un circuit et ses postes associés."""
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    db.delete(circuit)
    db.commit()

    return None


# =============================================
# Route: Analyse LIDAR d'un circuit
# =============================================
@app.get(
    "/api/v1/circuits/{circuit_id}/analyze",
    summary="Analyse le terrain avec LIDAR",
    description="Récupère les données LIDAR et calcule la runnabilité",
)
def analyze_circuit_terrain(
    circuit_id: int,
    zone: str = None,
    force_download: bool = False,
    db: Session = Depends(get_db),
):
    """
    Analyse le terrain d'un circuit en utilisant les données LIDAR.

    Args:
        circuit_id: ID du circuit à analyser
        zone: Code zone IGN (ex: "A33" pour Gironde, "A14" pour Calvados)
              Liste des zones: https://geoservices.ign.fr/lidarhd
        force_download: Forcer le téléchargement même si en cache

    Returns:
        Informations sur le terrain et la runnabilité
    """
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Vérifier qu'on a les bounds
    if not circuit.bounds:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le circuit n'a pas d'emprise géographique définie",
        )

    bbox = BoundingBox(
        min_x=circuit.bounds.get("min_x", 0),
        min_y=circuit.bounds.get("min_y", 0),
        max_x=circuit.bounds.get("max_x", 0),
        max_y=circuit.bounds.get("max_y", 0),
    )

    # Vérifier la zone
    if not zone:
        # Retourner les zones disponibles si pas spécifiée
        lidar_manager = LIDARManager()
        available_zones = lidar_manager.list_available_zones()

        return {
            "circuit_id": circuit_id,
            "message": "Veuillez spécifier une zone IGN (ex: zone=A33)",
            "example": "/api/v1/circuits/1/analyze?zone=A33",
            "available_zones": list(available_zones.keys())[:20],
            "more_info": "https://geoservices.ign.fr/lidarhd",
        }

    # Initialiser le gestionnaire LIDAR
    lidar_manager = LIDARManager()

    # Vérifier la couverture
    coverage = lidar_manager.check_zone_coverage(bbox, zone)

    # Récupérer les données LIDAR
    try:
        lidar_data = lidar_manager.get_lidar_data(
            bbox, zone=zone, force_download=force_download
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erreur lors du téléchargement LIDAR: {str(e)}",
        )

    # Initialiser l'analyseur de terrain
    analyzer = TerrainAnalyzer()
    analyzer.load_lidar_data(lidar_data)

    # Générer la carte de runnabilité
    runnability_map = analyzer.generate_runnability_map(bbox)

    return {
        "circuit_id": circuit_id,
        "zone": zone,
        "coverage": coverage,
        "terrain_analysis": {
            "status": lidar_data.status,
            "tiles_downloaded": len(lidar_data.tiles),
            "bounding_box": {
                "min_x": bbox.min_x,
                "min_y": bbox.min_y,
                "max_x": bbox.max_x,
                "max_y": bbox.max_y,
                "width_meters": bbox.width,
                "height_meters": bbox.height,
            },
            "runnability": {
                "resolution_meters": runnability_map.resolution,
                "max_speed_mpm": runnability_map.max_speed,
                "min_speed_mpm": runnability_map.min_speed,
                "grid_size": f"{len(runnability_map.grid)}x{len(runnability_map.grid[0]) if runnability_map.grid else 0}",
            },
            "dtm_available": lidar_data.dtm_path is not None,
            "dsm_available": lidar_data.dsm_path is not None,
            "vegetation_available": lidar_data.vegetation_height_path is not None,
            "slope_available": lidar_data.slope_path is not None,
        },
        "note": "Cette fonctionnalité nécessite un téléchargement réel des tuiles LIDAR depuis geoservices.ign.fr",
    }


# =============================================
# Route: Récupération des données OSM
# =============================================
@app.get(
    "/api/v1/terrain/osm",
    summary="Récupère les données OpenStreetMap",
    description="Récupère les données OSM (routes, bâtiments, zones) pour une zone géographique",
)
def get_osm_data(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    crs: str = "WGS84",
    element_types: str = "highways,buildings,landuse,water,green_areas",
    use_cache: bool = True,
):
    """
    Récupère les données OpenStreetMap pour une zone géographique.

    Args:
        min_x, min_y, max_x, max_y: Coordonnées de la bounding box (en degrés pour WGS84)
        crs: Système de coordonnées (WGS84=lat/lon en degrés, Lambert93=mètres)
        element_types: Types d'éléments à récupérer (séparés par des virgules)
        use_cache: Utiliser le cache si disponible

    Returns:
        Données OSM structurées
    """
    # Créer la bounding box
    try:
        bbox = BoundingBox(min_x=min_x, min_y=min_y, max_x=max_x, max_y=max_y, crs=crs)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Bounding box invalide: {str(e)}",
        )

    # Parser les types d'éléments
    elem_types = [e.strip() for e in element_types.split(",")]

    # Récupérer les données
    fetcher = OSMFetcher()
    osm_data = fetcher.fetch(bbox, element_types=elem_types, use_cache=use_cache)

    # Calculer les facteurs de runnabilité
    runnability_factors = fetcher.get_runability_factors(osm_data)

    return {
        "status": osm_data.status,
        "bounding_box": {
            "min_x": bbox.min_x,
            "min_y": bbox.min_y,
            "max_x": bbox.max_x,
            "max_y": bbox.max_y,
            "crs": bbox.crs,
            "width_degrees": bbox.width,
            "height_degrees": bbox.height,
            "estimated_width_meters": bbox.width_meters,
            "estimated_height_meters": bbox.height_meters,
        },
        "statistics": {
            "total_elements": osm_data.total_elements,
            "roads": len(osm_data.roads),
            "buildings": len(osm_data.buildings),
            "landuse": len(osm_data.landuse),
            "water": len(osm_data.water),
            "green_areas": len(osm_data.green_areas),
            "amenities": len(osm_data.amenities),
            "barriers": len(osm_data.barriers),
            "restricted": len(osm_data.restricted),
        },
        "runnability_factors": runnability_factors,
        "fetched_at": osm_data.fetched_at.isoformat(),
        "note": "Données © OpenStreetMap contributors (ODbL)",
    }


# =============================================
# Utilitaire: ray casting point-in-polygon
# =============================================
def _point_in_polygon(lat: float, lng: float, feature: dict) -> bool:
    """
    Teste si (lat, lng) est à l'intérieur d'un polygone GeoJSON Feature.
    Algorithme: ray casting. Aucune dépendance externe.
    """
    try:
        geom = feature.get("geometry", {})
        if geom.get("type") not in ("Polygon", "MultiPolygon"):
            return False
        rings = geom.get("coordinates", [[]])
        # Pour MultiPolygon, tester chaque polygone
        if geom.get("type") == "MultiPolygon":
            return any(
                _ray_cast(lat, lng, poly[0])
                for poly in rings
                if poly
            )
        return _ray_cast(lat, lng, rings[0])
    except Exception:
        return False


def _ray_cast(lat: float, lng: float, ring: list) -> bool:
    n, inside = len(ring), False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (
            lng < (xj - xi) * (lat - yi) / (yj - yi) + xi
        ):
            inside = not inside
        j = i
    return inside


# =============================================
# Route: Grille de runnabilité (SRTM + OSM)
# =============================================
@app.post(
    "/api/v1/terrain/runnability-grid",
    summary="Grille de runnabilité terrain",
    description=(
        "Génère une grille GeoJSON de runnabilité en combinant "
        "l'élévation SRTM (OpenTopoData) et le landuse OSM. "
        "Chaque cellule est un polygone avec un score de runnabilité (0-1), "
        "la pente estimée et la hauteur de végétation."
    ),
)
async def get_runnability_grid(request: Dict):
    """
    Paramètres body:
      bounding_box: {min_x (lng), min_y (lat), max_x (lng), max_y (lat)}
      resolution_m: résolution de la grille en mètres (défaut 100)

    Retourne un GeoJSON FeatureCollection.
    """
    bbox_raw = request.get("bounding_box", {})
    res_m = float(request.get("resolution_m", 100))
    res_m = max(50.0, min(500.0, res_m))  # clamp entre 50 et 500 m

    try:
        bbox = BoundingBox(
            min_x=float(bbox_raw["min_x"]),
            min_y=float(bbox_raw["min_y"]),
            max_x=float(bbox_raw["max_x"]),
            max_y=float(bbox_raw["max_y"]),
        )
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"bounding_box invalide: {e}")

    # 1. Générer la grille lat/lng
    METERS_PER_DEG_LAT = 111320.0
    deg_step_lat = res_m / METERS_PER_DEG_LAT
    mid_lat = (bbox.min_y + bbox.max_y) / 2.0
    cos_lat = abs(math.cos(math.radians(mid_lat))) or 1e-9
    deg_step_lng = res_m / (METERS_PER_DEG_LAT * cos_lat)

    lats, lat_cur = [], bbox.min_y
    while lat_cur <= bbox.max_y + deg_step_lat * 0.01:
        lats.append(lat_cur)
        lat_cur += deg_step_lat

    lngs, lng_cur = [], bbox.min_x
    while lng_cur <= bbox.max_x + deg_step_lng * 0.01:
        lngs.append(lng_cur)
        lng_cur += deg_step_lng

    if len(lats) < 2 or len(lngs) < 2:
        raise HTTPException(status_code=400, detail="Zone trop petite pour la résolution choisie")

    # 2. Récupérer les altitudes via OpenTopoData
    grid_points = [(lat, lng) for lat in lats for lng in lngs]
    elevations = fetch_elevations(grid_points)
    elev_grid = [
        [elevations[r * len(lngs) + c] for c in range(len(lngs))]
        for r in range(len(lats))
    ]

    # 3. Récupérer le landuse OSM
    landuse_features: List[Dict] = []
    try:
        fetcher = OSMFetcher()
        osm_data = fetcher.fetch(bbox, element_types=["landuse", "green_areas"])
        landuse_features = osm_data.landuse + osm_data.green_areas
    except Exception as e:
        print(f"[runnability-grid] OSM fetch failed: {e}")

    # Mapping landuse OSM → hauteur de végétation estimée (mètres)
    LANDUSE_VEG_HEIGHT: Dict[str, float] = {
        "forest": 12.0,
        "wood": 12.0,
        "scrub": 3.0,
        "heath": 1.0,
        "grassland": 0.1,
        "meadow": 0.3,
        "farmland": 0.5,
        "wetland": 1.5,
        "orchard": 4.0,
        "vineyard": 1.5,
        "park": 3.0,
        "garden": 1.0,
        "grass": 0.1,
    }

    # 4. Construire les cellules GeoJSON
    features = []
    for r in range(len(lats) - 1):
        for c in range(len(lngs) - 1):
            cell_lat = lats[r] + deg_step_lat / 2.0
            cell_lng = lngs[c] + deg_step_lng / 2.0

            # Pente en % (gradient à partir de l'élévation des voisins)
            dz_lat = elev_grid[r + 1][c] - elev_grid[r][c]
            dz_lng = elev_grid[r][c + 1] - elev_grid[r][c]
            slope = math.sqrt(dz_lat ** 2 + dz_lng ** 2) / res_m * 100.0

            # Hauteur végétation depuis landuse OSM
            veg_height = 0.0
            for lf in landuse_features:
                if _point_in_polygon(cell_lat, cell_lng, lf):
                    tags = lf.get("properties", {}).get("tags", {})
                    lu_type = (
                        tags.get("landuse")
                        or tags.get("natural")
                        or tags.get("leisure")
                        or ""
                    )
                    if lu_type in LANDUSE_VEG_HEIGHT:
                        veg_height = LANDUSE_VEG_HEIGHT[lu_type]
                    break

            score = calculate_runnability_score(slope, veg_height)

            features.append({
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [lngs[c], lats[r]],
                        [lngs[c + 1], lats[r]],
                        [lngs[c + 1], lats[r + 1]],
                        [lngs[c], lats[r + 1]],
                        [lngs[c], lats[r]],
                    ]],
                },
                "properties": {
                    "runnability": round(score, 2),
                    "slope_percent": round(slope, 1),
                    "vegetation_height": round(veg_height, 1),
                    "speed_mpm": round(140.0 * score),
                    "elevation": round(elev_grid[r][c], 1),
                },
            })

    return {
        "type": "FeatureCollection",
        "features": features,
        "grid_size": [len(lats) - 1, len(lngs) - 1],
        "resolution_m": res_m,
        "bbox": bbox_raw,
    }


# =============================================
# Route: Dénivelé du parcours (D+/D-)
# =============================================
@app.post(
    "/api/v1/terrain/course-elevation",
    summary="Dénivelé du parcours (D+/D-)",
    description=(
        "Calcule le dénivelé positif (D+) et négatif (D-) d'un parcours "
        "à partir des coordonnées des postes. Utilise OpenTopoData SRTM 90m. "
        "N postes ≤ 100 = 1 seul batch, réponse quasi-instantanée."
    ),
)
async def get_course_elevation(request: Dict):
    """
    Body:
      controls: [{lat, lng, order}]

    Retourne:
      total_climb_m, total_descent_m, elevations: [{order, lat, lng, elevation}]
    """
    controls_raw = request.get("controls", [])
    if len(controls_raw) < 2:
        raise HTTPException(
            status_code=400,
            detail="Au moins 2 postes sont nécessaires pour calculer le dénivelé",
        )

    # Trier par order
    sorted_controls = sorted(controls_raw, key=lambda c: c.get("order", 0))

    # Fetch élévations (1 seul batch si ≤ 100 postes)
    points = [(float(c["lat"]), float(c["lng"])) for c in sorted_controls]
    elevations = fetch_elevations(points)

    # Calculer D+ et D-
    total_climb = 0.0
    total_descent = 0.0
    for i in range(1, len(elevations)):
        diff = elevations[i] - elevations[i - 1]
        if diff > 0:
            total_climb += diff
        else:
            total_descent += abs(diff)

    return {
        "total_climb_m": round(total_climb),
        "total_descent_m": round(total_descent),
        "elevations": [
            {
                "order": sorted_controls[i].get("order", i + 1),
                "lat": sorted_controls[i]["lat"],
                "lng": sorted_controls[i]["lng"],
                "elevation": round(elevations[i], 1),
            }
            for i in range(len(sorted_controls))
        ],
    }


# =============================================
# Route: Overlay complet (OCAD + OSM + LIDAR)
# =============================================
@app.get(
    "/api/v1/terrain/overlay",
    summary="Construit un overlay combinant OCAD, OSM et LIDAR",
    description="Construit un overlay avec toutes les données disponibles pour affichage",
)
def get_overlay(
    circuit_id: int = None,
    min_x: float = None,
    min_y: float = None,
    max_x: float = None,
    max_y: float = None,
    include_osm: bool = True,
    include_lidar: bool = False,
    db: Session = Depends(get_db),
):
    """
    Construit un overlay avec les données OCAD, OSM et LIDAR.

    Peut utiliser soit:
    - circuit_id: pour récupérer l'emprise depuis un circuit en base
    - min_x, min_y, max_x, max_y: pour spécifier l'emprise directement

    Args:
        circuit_id: ID du circuit (optionnel)
        min_x, min_y, max_x, max_y: Emprise géographique (optionnel)
        include_osm: Inclure les données OSM
        include_lidar: Inclure les données LIDAR (si zone spécifiée)

    Returns:
        Overlay avec toutes les données
    """
    # Déterminer l'emprise
    if circuit_id:
        # Récupérer depuis la base
        circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()
        if not circuit:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Circuit {circuit_id} non trouvé",
            )
        if not circuit.bounds:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le circuit n'a pas d'emprise géographique",
            )
        bbox = BoundingBox(
            min_x=circuit.bounds.get("min_x", 0),
            min_y=circuit.bounds.get("min_y", 0),
            max_x=circuit.bounds.get("max_x", 0),
            max_y=circuit.bounds.get("max_y", 0),
        )
    elif min_x is not None:
        # Utiliser les coordonnées fournies
        try:
            bbox = BoundingBox(min_x=min_x, min_y=min_y, max_x=max_x, max_y=max_y)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Bounding box invalide: {str(e)}",
            )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Veuillez fournir circuit_id ou les coordonnées min_x, min_y, max_x, max_y",
        )

    # Construire l'overlay
    builder = OverlayBuilder()
    overlay = builder.build_overlay(
        bbox=bbox, include_osm=include_osm, include_lidar=include_lidar
    )

    # Obtenir les statistiques
    stats = builder.get_statistics(overlay)

    return {
        "status": overlay.status,
        "bounding_box": stats["bounding_box"],
        "statistics": stats,
        "layers": [layer.name for layer in overlay.layers],
        "runnability_score": overlay.runnability_score,
        "geojson_available": True,
        "note": "Pour récupérer le GeoJSON, ajoutez /geojson à l'endpoint",
    }


# =============================================
# Route: Analyse des problèmes d'un circuit
# =============================================
@app.get(
    "/api/v1/circuits/{circuit_id}/analyze-problems",
    summary="Analyse les problèmes d'un circuit",
    description="Détecte automatiquement les problèmes de sécurité, techniques et de visibilité",
)
def analyze_circuit_problems(
    circuit_id: int, include_osm: bool = False, db: Session = Depends(get_db)
):
    """
    Analyse un circuit et détecte les problèmes.

    Types de problèmes détectés:
    - Sécurité: traversées de routes, zones privées
    - Technique: postes trop proches, interpostes linéaires
    - Visibilité: spoils (postes visibles l'un de l'autre)

    Args:
        circuit_id: ID du circuit à analyser
        include_osm: Inclure les données OSM pour une analyse plus complète

    Returns:
        Rapport d'analyse avec les problèmes détectés
    """
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les postes
    controls = (
        db.query(ControlPoint).filter(ControlPoint.circuit_id == circuit_id).all()
    )

    if not controls:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le circuit n'a pas de postes",
        )

    # Préparer les données des contrôles
    controls_data = [
        {
            "id": c.id,
            "order": c.order,
            "control_number": c.control_number,
            "x": c.x,
            "y": c.y,
            "type": c.point_type,
            "description": c.description,
        }
        for c in controls
    ]

    # Charger les données OSM si demandé
    detector = ProblemDetector()

    if include_osm and circuit.bounds:
        try:
            bbox = BoundingBox(
                min_x=circuit.bounds.get("min_x", 0),
                min_y=circuit.bounds.get("min_y", 0),
                max_x=circuit.bounds.get("max_x", 0),
                max_y=circuit.bounds.get("max_y", 0),
            )
            fetcher = OSMFetcher()
            osm_data = fetcher.fetch(bbox)
            detector.load_osm_data(osm_data)
        except Exception as e:
            print(f"Erreur chargement OSM: {e}")

    # Analyser le circuit
    result = detector.analyze_circuit(
        circuit_id=circuit_id, controls=controls_data, bounds=circuit.bounds
    )

    # Générer le rapport
    report = detector.generate_report(result)

    return report


# =============================================
# Route: Estimation du temps d'un circuit
# =============================================
@app.get(
    "/api/v1/circuits/{circuit_id}/estimate-time",
    summary="Estime le temps de parcours d'un circuit",
    description="Calcule une estimation réaliste du temps de parcours basée sur le terrain",
)
def estimate_circuit_time_endpoint(
    circuit_id: int,
    terrain_type: str = "flat_grass",
    has_paths: bool = True,
    db: Session = Depends(get_db),
):
    """
    Estime le temps de parcours d'un circuit.

    Args:
        circuit_id: ID du circuit
        terrain_type: Type de terrain (flat_grass, light_forest, dense_forest, etc.)
        has_paths: Y a-t-il des chemins practicables ?

    Returns:
        Estimation du temps total et par interposte
    """
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les postes
    controls = (
        db.query(ControlPoint)
        .filter(ControlPoint.circuit_id == circuit_id)
        .order_by(ControlPoint.order)
        .all()
    )

    if not controls:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le circuit n'a pas de postes",
        )

    # Préparer les données
    controls_data = [
        {
            "order": c.order,
            "x": c.x,
            "y": c.y,
        }
        for c in controls
    ]

    # Calculer l'estimation
    result = estimate_circuit_time(controls_data, terrain_type, has_paths)

    return {
        "circuit_id": circuit_id,
        "terrain_type": terrain_type,
        "has_paths": has_paths,
        "estimation": result,
    }


# =============================================
# Route: Analyse d'un interposte spécifique
# =============================================
@app.get(
    "/api/v1/circuits/{circuit_id}/interpost/{from_order}/{to_order}",
    summary="Analyse un interposte spécifique",
    description="Calcule la route et évalue la qualité d'un interposte",
)
def analyze_interpost(
    circuit_id: int,
    from_order: int,
    to_order: int,
    db: Session = Depends(get_db),
):
    """
    Analyse un interposte spécifique.

    Args:
        circuit_id: ID du circuit
        from_order: Numéro du poste de départ
        to_order: Numéro du poste d'arrivée

    Returns:
        Analyse de l'interposte avec route et qualité
    """
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les postes
    controls = (
        db.query(ControlPoint)
        .filter(ControlPoint.circuit_id == circuit_id)
        .order_by(ControlPoint.order)
        .all()
    )

    # Trouver les postes concernés
    from_control = None
    to_control = None

    for c in controls:
        if c.order == from_order:
            from_control = c
        if c.order == to_order:
            to_control = c

    if not from_control:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Poste de départ {from_order} non trouvé",
        )

    if not to_control:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Poste d'arrivée {to_order} non trouvé",
        )

    # Analyser l'interposte
    calculator = RouteCalculator()

    from_data = {
        "order": from_control.order,
        "x": from_control.x,
        "y": from_control.y,
    }
    to_data = {
        "order": to_control.order,
        "x": to_control.x,
        "y": to_control.y,
    }

    analysis = calculator.analyze_interpost(from_data, to_data)

    return {
        "circuit_id": circuit_id,
        "interpost": {
            "from_order": from_order,
            "to_order": to_order,
        },
        "direct_distance": analysis.direct_distance,
        "route_distance": analysis.route_distance,
        "route_time": analysis.route_time,
        "route_quality": analysis.route_quality,
        "choices_available": analysis.choices_available,
        "navigation_difficulty": analysis.navigation_difficulty,
    }


# =============================================
# Sprint 6: Base de connaissances RAG
# =============================================

# Instance globale de l'assistant (à améliorer avec injection de dépendances)
_assistant: AIAssistant = None
_rag_builder: RAGBuilder = None


def get_assistant() -> AIAssistant:
    """Récupère ou crée l'assistant IA."""
    global _assistant, _rag_builder

    if _assistant is None:
        _rag_builder = RAGBuilder(persist_directory="./data/vector_store")
        _assistant = AIAssistant(rag_builder=_rag_builder)

    return _assistant


@app.get(
    "/api/v1/knowledge/stats",
    summary="Statistiques de la base de connaissances",
    description="Retourne les statistiques de l'index vectoriel",
)
def get_knowledge_stats():
    """Retourne les statistiques de la base."""
    assistant = get_assistant()
    stats = assistant.rag.get_stats() if assistant.rag else {}

    return {
        "status": "ok",
        "rag_stats": stats,
    }


@app.post(
    "/api/v1/knowledge/index-document",
    summary="Indexe un document",
    description="Ajoute un document à la base de connaissances",
)
def index_document(
    content: str,
    source: str,
    source_type: str = "document",
):
    """Indexe un document dans le RAG."""
    assistant = get_assistant()

    if not assistant.rag:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RAG non initialisé",
        )

    # Ajouter le document
    from src.services.knowledge_base import KnowledgeChunk
    import uuid

    chunk = KnowledgeChunk(
        chunk_id=str(uuid.uuid4()),
        content=content,
        source=source,
        source_type=source_type,
    )

    success = assistant.rag.add_chunk(chunk)

    return {
        "success": success,
        "chunk_id": chunk.chunk_id,
        "source": source,
    }


@app.get(
    "/api/v1/knowledge/search",
    summary="Recherche dans la base",
    description="Recherche des informations dans la base de connaissances",
)
def search_knowledge(
    query: str,
    n_results: int = 5,
):
    """Recherche dans la base."""
    assistant = get_assistant()

    if not assistant.rag:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RAG non initialisé",
        )

    results = assistant.rag.search(query, n_results=n_results)

    return {
        "query": query,
        "results": [
            {
                "content": r.content[:500],  # Limiter la taille
                "source": r.source,
                "source_type": r.source_type,
                "score": r.score,
            }
            for r in results
        ],
    }


@app.post(
    "/api/v1/knowledge/ingest-docs",
    summary="Ingère les PDF IOF/FFCO dans LocalRAG (Étape 11a)",
    description="Extrait le texte des PDF dans docs/ et docs controleur/, les chunke et les indexe dans LocalRAG. À lancer une fois après chaque ajout de PDF.",
)
def ingest_docs_endpoint():
    """Ingestion des PDF vers pdf_knowledge.jsonl + rechargement LocalRAG."""
    from src.services.knowledge_base.ingest_docs import ingest_all
    result = ingest_all()
    if "error" in result:
        return {"status": "error", **result}
    # Recharger LocalRAG (Singleton) pour prendre en compte les nouveaux chunks
    try:
        rag = LocalRAG()
        rag.reload()
        result["localrag_reloaded"] = True
        result["localrag_total_entries"] = len(rag.qr_list)
    except Exception as e:
        result["localrag_reloaded"] = False
        result["localrag_error"] = str(e)
    return {"status": "ok", **result}


@app.post(
    "/api/v1/ocad/analyze",
    summary="Analyse un GeoJSON OCAD (Étape 13c)",
    description="Reçoit le GeoJSON WGS84 parsé côté client, retourne un rapport structuré par catégorie ISOM.",
)
def analyze_ocad_geojson(payload: dict = Body(...)):
    """Rapport d'analyse OCAD : features par catégorie, candidats postes + description IOF colonne D."""
    import json as _json
    from pathlib import Path

    geojson = payload.get("geojson")
    if not geojson or not geojson.get("features"):
        raise HTTPException(status_code=400, detail="geojson manquant ou vide")

    # Charger l'ontologie ISOM + mapping descriptions IOF
    _data_dir = Path(__file__).parent / "data"
    try:
        semantics = _json.loads((_data_dir / "ocad_semantics.json").read_text(encoding="utf-8")).get("symbols", {})
    except Exception:
        semantics = {}
    try:
        ctrl_desc = _json.loads((_data_dir / "control_descriptions.json").read_text(encoding="utf-8"))
        isom_to_desc = ctrl_desc.get("isom_to_description", {})
        att_scores = ctrl_desc.get("attractiveness_score", {"very_high": 1.0, "high": 0.75, "medium": 0.45, "low": 0.15})
    except Exception:
        isom_to_desc = {}
        att_scores = {}

    # Catégories de haut niveau (préfixe code ISOM)
    CATEGORIES = {
        "courbes_niveau": (100, 199, "Courbes de niveau"),
        "rochers_reliefs": (200, 299, "Rochers / reliefs"),
        "eau_marecages": (300, 399, "Eau / marécages"),
        "vegetation": (400, 499, "Végétation"),
        "chemins_sentiers": (500, 519, "Chemins / sentiers"),
        "batiments_urbain": (520, 599, "Bâtiments / urbain"),
        "zones_oob": (700, 799, "Zones hors-limites"),
    }

    by_category = {k: {"count": 0, "isom_codes": set()} for k in CATEGORIES}
    candidate_pts = []

    # Codes avec description IOF définie = bons candidats
    describable_isom = set(int(k) for k in isom_to_desc if k.isdigit())

    for feat in geojson["features"]:
        sym = feat.get("properties", {}).get("sym")
        if not sym:
            continue
        isom = int(sym) // 1000
        geom = feat.get("geometry") or {}

        # Classer par catégorie
        for cat_key, (lo, hi, _) in CATEGORIES.items():
            if lo <= isom <= hi:
                by_category[cat_key]["count"] += 1
                by_category[cat_key]["isom_codes"].add(isom)
                break

        # Candidats postes : tout code ISOM avec une description IOF
        if isom in describable_isom:
            coords = None
            if geom.get("type") == "Point":
                coords = geom["coordinates"]
            elif geom.get("type") == "LineString" and geom.get("coordinates"):
                c = geom["coordinates"]
                coords = c[len(c) // 2]
            elif geom.get("type") == "Polygon" and geom.get("coordinates"):
                c = geom["coordinates"][0]
                coords = c[0] if c else None
            if coords and len(coords) >= 2:
                desc_info = isom_to_desc.get(str(isom), {})
                att_key = desc_info.get("attractiveness", "medium")
                att_score = att_scores.get(att_key, 0.45)
                # Bonus pour jonctions/croisements géométriques
                col_d = desc_info.get("col_d", "")
                if col_d in ("10.1", "10.2"):
                    att_score = min(1.0, att_score + 0.1)
                candidate_pts.append({
                    "lat": round(coords[1], 6),
                    "lng": round(coords[0], 6),
                    "isom": isom,
                    "description": desc_info.get("name_fr", f"ISOM {isom}"),
                    "iof_col_d": col_d,
                    "iof_col_d_name": desc_info.get("name_fr", ""),
                    "col_g_hints": desc_info.get("col_g_hints", []),
                    "attractiveness": round(att_score, 2),
                })

    # Trier par attractivité, garder top 20
    candidate_pts.sort(key=lambda p: -p["attractiveness"])
    top_candidates = candidate_pts[:20]

    # Sérialiser les sets
    by_cat_out = {}
    for k, v in by_category.items():
        by_cat_out[k] = {"count": v["count"], "isom_codes": sorted(v["isom_codes"])}

    total = len(geojson["features"])
    chemins = by_cat_out["chemins_sentiers"]["count"]
    bats = by_cat_out["batiments_urbain"]["count"]
    rochers = by_cat_out["rochers_reliefs"]["count"]
    eau = by_cat_out["eau_marecages"]["count"]
    veg = by_cat_out["vegetation"]["count"]

    # Recommandation type de circuit
    is_sprint = bats > 10 or (bats + chemins) > 40
    terrain_summary = (
        f"{'Terrain urbain' if is_sprint else 'Terrain forêt'} : "
        f"{chemins} chemins/sentiers, {bats} bâtiments/structures, "
        f"{rochers} rochers/reliefs, {eau} eau/marécages, {veg} végétation"
    )
    n_controls = 15 if is_sprint else 12
    circuit_rec = (
        f"Circuit {'sprint' if is_sprint else 'forêt'} recommandé : ~{n_controls} postes, "
        f"jambes {'60-200m' if is_sprint else '150-500m'}"
    )

    return {
        "total_features": total,
        "by_category": by_cat_out,
        "candidate_points_extracted": len(candidate_pts),
        "top_candidates": top_candidates,
        "terrain_summary": terrain_summary,
        "recommendations": circuit_rec,
    }


@app.post(
    "/api/v1/knowledge/ask",
    summary="Pose une question à l'assistant",
    description="Pose une question à l'assistant IA sur le traçage",
)
def ask_assistant(
    question: str,
    context: dict = None,
):
    """Pose une question à l'assistant."""
    assistant = get_assistant()

    response = assistant.ask(question, context=context)

    return {
        "question": question,
        "answer": response.answer,
        "sources": response.sources,
        "model": response.model,
    }


@app.post(
    "/api/v1/knowledge/analyze-circuit",
    summary="Analyse un circuit avec l'IA",
    description="Demande à l'assistant d'analyser un circuit existant",
)
def analyze_circuit_with_ai(
    circuit_id: int,
    question: str = None,
    db: Session = Depends(get_db),
):
    """Analyse un circuit avec l'IA."""
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les problèmes si disponibles
    detector = ProblemDetector()
    controls = (
        db.query(ControlPoint).filter(ControlPoint.circuit_id == circuit_id).all()
    )

    controls_data = [
        {
            "id": c.id,
            "order": c.order,
            "x": c.x,
            "y": c.y,
        }
        for c in controls
    ]

    analysis_result = detector.analyze_circuit(
        circuit_id=circuit_id,
        controls=controls_data,
        bounds=circuit.bounds,
    )

    # Préparer le contexte
    circuit_context = {
        "name": circuit.name,
        "category": circuit.category,
        "length_meters": circuit.length_meters,
        "climb_meters": circuit.climb_meters,
        "number_of_controls": circuit.number_of_controls,
        "technical_level": circuit.technical_level,
        "winning_time_minutes": circuit.winning_time_minutes,
        "problems": [
            {
                "type": p.type,
                "description": p.description,
                "severity": p.severity,
            }
            for p in analysis_result.problems
        ],
    }

    # Poser la question à l'assistant
    assistant = get_assistant()
    response = assistant.analyze_circuit(circuit_context, question)

    return {
        "circuit_id": circuit_id,
        "circuit_name": circuit.name,
        "answer": response.answer,
        "sources": response.sources,
        "problems_count": len(analysis_result.problems),
    }


@app.get(
    "/api/v1/knowledge/official-documents",
    summary="Liste les documents officiels",
    description="Liste les documents officiels IOF et FFCO disponibles",
)
def get_official_documents():
    """Liste les documents officiels."""
    docs = OfficialDocuments.get_all_documents()

    return {
        "iof": docs.get("IOF_DOCUMENTS", {}),
        "ffco": docs.get("FFCO_DOCUMENTS", {}),
    }


@app.post(
    "/api/v1/knowledge/reset-chat",
    summary="Reset la conversation",
    description="Reset l'historique de conversation avec l'assistant",
)
def reset_chat():
    """Reset la conversation."""
    assistant = get_assistant()
    assistant.reset_conversation()

    return {"status": "ok", "message": "Conversation resetée"}


# =============================================
# RouteGadget - Traces GPS
# =============================================


@app.get(
    "/api/v1/knowledge/routegadget/event/{event_id}",
    summary="Récupère un événement RouteGadget",
    description="Récupère les détails d'un événement RouteGadget",
)
def get_routegadget_event(event_id: str):
    """Récupère un événement RouteGadget."""
    scraper = RouteGadgetScraper()
    event = scraper.get_event(event_id)

    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Événement {event_id} non trouvé",
        )

    return {
        "event_id": event.event_id,
        "name": event.name,
        "date": event.date,
        "url": event.url,
        "courses": event.courses,
    }


@app.get(
    "/api/v1/knowledge/routegadget/tracks/{event_id}",
    summary="Récupère les traces d'un événement",
    description="Récupère toutes les traces GPS d'un événement RouteGadget",
)
def get_routegadget_tracks(event_id: str, course: str = None):
    """Récupère les traces d'un événement."""
    scraper = RouteGadgetScraper()
    tracks = scraper.get_tracks(event_id, course)

    return {
        "event_id": event_id,
        "course": course,
        "total_tracks": len(tracks),
        "tracks": [
            {
                "runner": t.runner_name,
                "club": t.club,
                "course": t.course,
                "time": t.time,
            }
            for t in tracks
        ],
    }


@app.get(
    "/api/v1/knowledge/routegadget/routes/{event_id}/{course}",
    summary="Récupère les routes complètes",
    description="Récupère les routes GPS complètes d'un circuit",
)
def get_routegadget_routes(event_id: str, course: str):
    """Récupère toutes les routes d'un circuit."""
    scraper = RouteGadgetScraper()
    tracks = scraper.get_all_routes(event_id, course)

    return {
        "event_id": event_id,
        "course": course,
        "total_routes": len(tracks),
        "routes": [
            {
                "runner": t.runner_name,
                "club": t.club,
                "time": t.time,
                "route_points": len(t.route),
            }
            for t in tracks
        ],
    }


@app.get(
    "/api/v1/knowledge/routegadget/analyze/{event_id}/{course}",
    summary="Analyse les routes d'un circuit",
    description="Analyse les routes populaires d'un circuit",
)
def analyze_routegadget_routes(event_id: str, course: str):
    """Analyse les routes d'un circuit."""
    analyzer = RouteAnalyzer()
    analysis = analyzer.analyze_popular_routes(event_id, course)

    return analysis


@app.post(
    "/api/v1/knowledge/routegadget/index-routes",
    summary="Indexe les routes dans le RAG",
    description="Indexe les traces GPS dans la base de connaissances",
)
def index_routegadget_routes(
    event_id: str,
    course: str = None,
    index_full_routes: bool = False,
):
    """Indexe les routes dans le RAG."""
    scraper = RouteGadgetScraper()
    tracks = scraper.get_tracks(event_id, course)

    # Indexer dans le RAG
    assistant = get_assistant()

    if not assistant.rag:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RAG non initialisé",
        )

    indexed_count = 0
    for track in tracks:
        from src.services.knowledge_base.scrapers.routegadget import (
            export_track_to_text,
        )

        text = export_track_to_text(track)

        chunk = KnowledgeChunk(
            chunk_id=f"rg_{event_id}_{track.runner_name}_{track.course}",
            content=text,
            source=f"routegadget:{event_id}/{track.course}",
            source_type="routegadget",
            metadata={
                "event_id": event_id,
                "runner": track.runner_name,
                "course": track.course,
                "time": track.time,
            },
        )

        if assistant.rag.add_chunk(chunk):
            indexed_count += 1

    return {
        "event_id": event_id,
        "total_tracks": len(tracks),
        "indexed": indexed_count,
    }


# =============================================
# Étape 5d: Analyse multi-GPX consensus
# =============================================


@app.post(
    "/api/v1/analysis/multi-gpx-consensus",
    summary="Analyse multi-GPX consensus",
    description=(
        "Analyse 2-20 fichiers GPX d'une même course CO. "
        "Calcule vitesse/jambe, difficulté, consensus de tracé. "
        "Calibre OCAD_TERRAIN_MULTIPLIERS si le GeoJSON OCAD est fourni."
    ),
)
async def multi_gpx_consensus(
    gpx_files: List[UploadFile] = File(..., description="Fichiers GPX (2-30)"),
    controls_json: Optional[str] = Form(None, description="JSON [{x: lng, y: lat, order: int}, ...]. Si omis, extrait des waypoints <wpt> du premier GPX."),
    ocad_geojson: Optional[str] = Form(None, description="GeoJSON OCAD optionnel (calibration terrain)"),
    snap_radius_m: float = Form(50.0, description="Rayon de snap GPS→poste en mètres"),
    save_calibration: bool = Form(False, description="Persister la calibration dans terrain_calibration.json"),
):
    """Analyse consensus de tracés GPX pour calibration terrain et scoring difficulté.

    Si controls_json est omis, les postes sont extraits automatiquement des waypoints <wpt>
    présents dans le premier fichier GPX (format standard Livelox/OCAD/Garmin).
    """
    import json as _json
    from src.services.analysis.gpx_parser import parse_gpx, extract_waypoints
    from src.services.analysis.multi_gpx_analyzer import analyze_multi_gpx, save_terrain_calibration

    if len(gpx_files) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Minimum 2 fichiers GPX requis pour l'analyse consensus",
        )
    if len(gpx_files) > 30:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum 30 fichiers GPX acceptés",
        )

    # Parser le GeoJSON OCAD optionnel
    geojson_data = None
    if ocad_geojson:
        try:
            geojson_data = _json.loads(ocad_geojson)
        except _json.JSONDecodeError:
            pass

    # Lire et parser chaque GPX (conserver les contenus bruts pour extraction waypoints)
    gpx_tracks = []
    raw_contents = []
    for gpx_file in gpx_files:
        try:
            content = (await gpx_file.read()).decode("utf-8", errors="replace")
            raw_contents.append(content)
            track = parse_gpx(content)
            if track:
                gpx_tracks.append(track)
        except Exception:
            pass

    # Résoudre les contrôles
    controls = []
    if controls_json:
        try:
            controls = _json.loads(controls_json)
            if not isinstance(controls, list) or len(controls) < 2:
                raise ValueError()
        except (ValueError, _json.JSONDecodeError):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="controls_json invalide : liste d'au moins 2 postes [{x, y, order}] requise",
            )
    else:
        # Auto-extraction depuis les waypoints du premier GPX
        for raw in raw_contents:
            wpts = extract_waypoints(raw)
            if len(wpts) >= 2:
                controls = [
                    {"x": w["lon"], "y": w["lat"], "order": i}
                    for i, w in enumerate(wpts)
                ]
                break

    if len(gpx_tracks) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Moins de 2 fichiers GPX valides ont pu être parsés",
        )

    result = analyze_multi_gpx(
        gpx_tracks=gpx_tracks,
        controls=controls,
        ocad_geojson=geojson_data,
        snap_radius_m=snap_radius_m,
    )
    result["controls_source"] = "manual" if controls_json else ("waypoints" if controls else "none")
    result["controls_count"] = len(controls)

    if save_calibration and result.get("terrain_calibration"):
        saved = save_terrain_calibration(
            result["terrain_calibration"],
            result["runners_analyzed"],
            source="multi-gpx",
        )
        result["calibration_saved"] = saved

    return result


@app.post(
    "/api/v1/analysis/routegadget-consensus",
    summary="Analyse consensus depuis RouteGadget",
    description=(
        "Récupère les traces GPS d'un événement RouteGadget et lance l'analyse consensus. "
        "Équivalent de multi-gpx-consensus mais les GPX viennent directement de RouteGadget."
    ),
)
async def routegadget_consensus(
    event_id: str = Form(..., description="ID de l'événement RouteGadget"),
    course_name: str = Form(..., description="Nom du circuit (ex: H21E)"),
    controls_json: str = Form(..., description="JSON [{x: lng, y: lat, order: int}, ...]"),
    snap_radius_m: float = Form(50.0, description="Rayon de snap GPS→poste en mètres"),
    save_calibration: bool = Form(False, description="Persister la calibration terrain"),
):
    """Analyse consensus depuis les traces RouteGadget (GPS inclus)."""
    import json as _json
    from src.services.knowledge_base.scrapers.routegadget import RouteGadgetScraper
    from src.services.analysis.multi_gpx_analyzer import (
        analyze_multi_gpx,
        routegadget_to_trackpoints,
        save_terrain_calibration,
    )

    try:
        controls = _json.loads(controls_json)
        if not isinstance(controls, list) or len(controls) < 2:
            raise ValueError()
    except (ValueError, _json.JSONDecodeError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="controls_json invalide : liste d'au moins 2 postes requise",
        )

    scraper = RouteGadgetScraper()
    try:
        rg_tracks = scraper.get_all_routes(event_id, course_name)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Impossible de récupérer les traces RouteGadget : {e}",
        )

    if len(rg_tracks) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Seulement {len(rg_tracks)} trace(s) récupérée(s) — minimum 2 requis",
        )

    gpx_tracks = [routegadget_to_trackpoints(t.route) for t in rg_tracks]
    gpx_tracks = [t for t in gpx_tracks if len(t) >= 2]

    result = analyze_multi_gpx(
        gpx_tracks=gpx_tracks,
        controls=controls,
        snap_radius_m=snap_radius_m,
    )
    result["source"] = "routegadget"
    result["event_id"] = event_id
    result["course"] = course_name
    result["total_tracks_fetched"] = len(rg_tracks)

    if save_calibration and result.get("terrain_calibration"):
        saved = save_terrain_calibration(
            result["terrain_calibration"],
            result["runners_analyzed"],
            source=f"routegadget:{event_id}/{course_name}",
        )
        result["calibration_saved"] = saved

    return result


# =============================================
# Sprint 7: Génération de circuits
# =============================================


@app.post(
    "/api/v1/generation/sprint-candidates",
    summary="Candidats sprint depuis OSM",
    description="Extrait les intersections de rues et coins de bâtiments depuis OSM pour le mode sprint.",
)
def get_sprint_candidates(body: dict = Body(...)):
    """
    Retourne les candidats postes sprint (intersections + coins bâtiments)
    et les zones OOB (bâtiments) depuis OSM Overpass.

    Corps attendu: { bounding_box: {min_x, min_y, max_x, max_y} }
    """
    bbox = body.get("bounding_box", {})
    if not bbox or not all(k in bbox for k in ("min_x", "min_y", "max_x", "max_y")):
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="bounding_box requis")
    return extract_sprint_features(bbox)


def _circuit_impl(body: dict) -> dict:
    """Logique de génération MD/LD — appelée en synchrone ou depuis un thread."""
    bounding_box = body.get("bounding_box", {})
    category = body.get("category", "H21E")
    technical_level = body.get("technical_level", "TD3")
    circuit_type = body.get("circuit_type", "md")
    target_length_m = float(body.get("target_length_m", 4000))
    target_climb_m = float(body.get("target_climb_m", 200))
    target_controls = int(body.get("target_controls", 10))
    winning_time_minutes = float(body.get("winning_time_minutes", 30))
    map_id  = body.get("map_id", None)
    ocad_sw = body.get("ocad_sw", None)
    ocad_ne = body.get("ocad_ne", None)
    force_mode = body.get("force_mode", None)
    method = body.get("method", "hybrid")
    num_variants = int(body.get("num_variants", 3))
    map_context = body.get("map_context")
    start_position_raw = body.get("start_position")
    _ep_raw = body.get("end_position")
    end_position_raw: Optional[tuple] = (
        (float(_ep_raw[0]), float(_ep_raw[1]))
        if isinstance(_ep_raw, (list, tuple)) and len(_ep_raw) >= 2
        else None
    )
    forbidden_zones_polygons = list(body.get("forbidden_zones_polygons") or [])
    # Registre v2 : voir _sprint_impl. Les bâtiments restent hors du masque raster.
    _zones_from_registry = is_registry(body)
    building_zones: list = []
    if _zones_from_registry:
        forbidden_zones_polygons = shrink_rings(forbidden_zones_polygons)
        building_zones = shrink_rings(body.get("building_polygons") or [])
    required_controls_raw = body.get("required_controls") or []
    candidate_points = list(body.get("candidate_points") or [])

    if not settings.AITRACEUR_ONLINE and not candidate_points:
        return {
            "error": "Génération hors ligne : chargez une carte OCAD, ou activez le mode en ligne (AITRACEUR_ONLINE=1) pour utiliser OpenStreetMap.",
        }

    _seg_cache_id = body.get("segment_cache_id")
    _seg_index_circuit = _seg_index_cache.get(_seg_cache_id) if _seg_cache_id else None
    _raw_features = list(body.get("ocad_geojson_features") or [])
    if _seg_cache_id and _seg_index_circuit is None:
        print(f"[circuit] WARNING segment_cache_id {_seg_cache_id[:8]} evicted — rebuild depuis features", flush=True)
    if _raw_features and _seg_index_circuit is None:
        from src.services.ocad.geojson_extractor import extract_line_segments as _extract_segs
        _bbox_lat = (bounding_box.get("min_y", 48.0) + bounding_box.get("max_y", 48.0)) / 2
        ocad_line_segments = _extract_segs(_raw_features, center_lat=_bbox_lat)
        if _seg_cache_id and ocad_line_segments:
            from src.services.generation.perceptual_model import build_segment_index as _bsi_c
            import json as _json_c, pathlib as _pl_c
            _isom_path_c = _pl_c.Path(__file__).parent / "services" / "knowledge_base" / "isom_semantics.json"
            _isom_c = _json_c.loads(_isom_path_c.read_text(encoding="utf-8")) if _isom_path_c.exists() else {}
            _seg_index_circuit = _bsi_c(ocad_line_segments, _isom_c, center_lat=_bbox_lat)
            if len(_seg_index_cache) >= _SEG_CACHE_MAX:
                _seg_index_cache.pop(next(iter(_seg_index_cache)))
            _seg_index_cache[_seg_cache_id] = _seg_index_circuit
    else:
        ocad_line_segments = []
    existing_controls = body.get("existing_controls", [])  # mode compétition
    _raw_scale = body.get("map_scale")
    map_scale: Optional[int] = None
    if _raw_scale is not None:
        try:
            _s = int(_raw_scale)
            map_scale = _s if 1000 <= _s <= 50000 else None
        except (ValueError, TypeError):
            pass
    _raw_w_dist = body.get("w_dist_override")
    w_dist_override: Optional[float] = None
    if _raw_w_dist is not None:
        try:
            w_dist_override = float(_raw_w_dist)
        except (ValueError, TypeError):
            pass
    _raw_seed = body.get("ga_seed")
    ga_seed: Optional[int] = None
    if _raw_seed is not None:
        try:
            ga_seed = int(_raw_seed)
        except (ValueError, TypeError):
            pass
    _raw_wdiv = body.get("w_diversity_mult")
    w_diversity_mult: float = 1.0
    if _raw_wdiv is not None:
        try:
            w_diversity_mult = float(_raw_wdiv)
        except (ValueError, TypeError):
            pass

    _raw_latent = body.get("latent_regime")
    latent_regime: Optional[str] = str(_raw_latent).strip() if _raw_latent else None

    _n_isom = sum(1 for cp in candidate_points if cp.get("isom"))
    print(f"[circuit] candidate_points: {len(candidate_points)} total, {_n_isom} avec isom", flush=True)

    # Mode compétition : injecter les balises existantes comme candidats haute-attractivité
    # att > features ISOM standard (~0.5–0.85) → GA biaisé vers zones existantes (soft mode)
    if existing_controls:
        for _ec in existing_controls:
            candidate_points.append({
                "x": float(_ec.get("lng", 0)),
                "y": float(_ec.get("lat", 0)),
                "isom": None,
                "attractiveness": EXISTING_CONTROL_ATT,
                "_existing": True,
            })
        print(f"[circuit] Mode compétition : {len(existing_controls)} balises existantes injectées (att={EXISTING_CONTROL_ATT})", flush=True)

    # Mode sprint : enrichir depuis OSM si peu de candidats OCAD
    if (circuit_type == "sprint" or technical_level in ("TD1", "TD2")) and len(candidate_points) < 50 and bounding_box:
        try:
            sprint_data = extract_sprint_features(bounding_box)
            osm_candidates = sprint_data.get("candidates", [])
            if _zones_from_registry:
                # Les bâtiments viennent de la carte : ceux d'OSM ne s'y superposent pas.
                from src.services.generation.candidate_merge import merge_candidates as _merge_cands
                candidate_points = _merge_cands(
                    candidate_points, osm_candidates,
                    forbidden_zones_polygons + building_zones, limit=600,
                )
            else:
                candidate_points = (candidate_points + osm_candidates)[:600]
                for poly in sprint_data.get("oob_polygons", []):
                    if len(poly) >= 3:
                        forbidden_zones_polygons.append(poly)
            print(f"[generate] Sprint mode: {len(osm_candidates)} candidats OSM ajoutés")
        except Exception as e:
            print(f"[generate] Sprint OSM enrichment failed (non bloquant): {e}")

    forbidden_zones = [
        {"coordinates": polygon}
        for polygon in forbidden_zones_polygons + building_zones
        if isinstance(polygon, list) and len(polygon) >= 3
    ]

    request = GenerationRequest(
        bounding_box=bounding_box,
        category=category,
        technical_level=technical_level,
        circuit_type=circuit_type,
        target_length_m=target_length_m,
        target_climb_m=target_climb_m,
        target_controls=target_controls,
        winning_time_minutes=winning_time_minutes,
        map_context=map_context,
        forbidden_zones=forbidden_zones,
        required_controls=required_controls_raw,
        candidate_points=candidate_points,
        start_position=tuple(start_position_raw) if start_position_raw and len(start_position_raw) >= 2 else None,
        end_position=end_position_raw,
        map_scale=map_scale,
        ocad_line_segments=ocad_line_segments,
        segment_index=_seg_index_circuit,
        w_dist_override=w_dist_override,
        ga_seed=ga_seed,
        w_diversity_mult=w_diversity_mult,
        latent_regime=latent_regime,
    )

    # ── HeatmapCache CNN (même logique que _sprint_impl) ──────────────────────
    # Branche OCAD si map_id fourni, sinon MapAnt, sinon fallback ISOM.
    heatmap_cache = None
    if bounding_box or map_id:
        try:
            from src.services.learning.ocad_patch_scorer import OcadPatchScorer as _OPS, CnnPatchScorer as _CPS
            _scorer_v2 = _OPS.load()
            _cnn_scorer = _CPS.load()
            if _scorer_v2 is not None:
                _mapant_result = None
                if map_id and ocad_sw and ocad_ne:
                    try:
                        from src.services.learning.ocad_pipeline import fetch_ocad_image as _fetch_ocad
                        import math as _m2
                        _map_img = _fetch_ocad(map_id, timeout=10)
                        _sw, _ne = ocad_sw, ocad_ne
                        _bbox_wgs84 = (_sw[1], _sw[0], _ne[1], _ne[0])
                        _lat_c = (_sw[0] + _ne[0]) / 2
                        _lng_delta = abs(_ne[1] - _sw[1])
                        _width_m = _m2.radians(_lng_delta) * 6371000 * _m2.cos(_m2.radians(_lat_c))
                        _mpp = _width_m / _map_img.width if _map_img.width > 0 else 0.5
                        _mapant_result = (_map_img, _bbox_wgs84, _mpp)
                        print(f"[circuit] OCAD PNG ({_map_img.width}×{_map_img.height}px, mpp={_mpp:.2f}m)", flush=True)
                    except Exception as _ocad_err:
                        print(f"[circuit] OCAD PNG ÉCHEC: {_ocad_err} → fallback MapAnt", flush=True)

                if _mapant_result is None and bounding_box and settings.AITRACEUR_ONLINE:
                    import concurrent.futures as _cfs
                    with _cfs.ThreadPoolExecutor(max_workers=1) as _mex:
                        _mapant_fut = _mex.submit(_fetch_mapant_bbox_image, bounding_box, 15)
                        try:
                            _mapant_result = _mapant_fut.result(timeout=30)
                        except _cfs.TimeoutError:
                            _mapant_result = None
                    print(f"[circuit] MapAnt {'OK' if _mapant_result else 'timeout → fallback ISOM'}", flush=True)

                if _mapant_result is not None:
                    _map_img, _bbox_wgs84, _mpp = _mapant_result
                    # Budget fixe de patches → step_px adaptatif selon taille image
                    _MAX_PATCHES = {"sprint": 2500, "md": 1600, "ld": 900, "foret": 900}.get(
                        (circuit_type or "").lower(), 1600
                    )
                    import math as _math_hm
                    _step_px = max(6, int(_math_hm.sqrt(_map_img.width * _map_img.height / _MAX_PATCHES)))
                    _scorer_key = "cnn" if _cnn_scorer is not None else "xgb"
                    _hmc_path = _heatmap_disk_cache_path(map_id or "", _bbox_wgs84, _step_px, _scorer_key)
                    if _hmc_path.with_suffix(".npz").exists():
                        from src.services.learning.ocad_patch_scorer import HeatmapCache as _HMC
                        heatmap_cache = _HMC.load(_hmc_path)
                        print(f"[circuit] HeatmapCache cache hit {heatmap_cache.scores.shape}", flush=True)
                    else:
                        print(f"[circuit] HeatmapCache step_px={_step_px} (mpp={_mpp:.2f}m, budget={_MAX_PATCHES}px)", flush=True)
                        heatmap_cache = _scorer_v2.build_heatmap_cache(
                            map_img=_map_img,
                            bbox=_bbox_wgs84,
                            mpp=_mpp,
                            step_px=_step_px,
                            force_mode=force_mode,
                            candidate_points=candidate_points or [],
                            cnn_scorer=_cnn_scorer,
                            ocad_forbidden_mode=(map_id is not None),
                        )
                        heatmap_cache.save(_hmc_path)
                        print(f"[circuit] HeatmapCache CNN {heatmap_cache.scores.shape}", flush=True)
                    # OOB vectoriel appliqué après chargement/construction (même logique que sprint)
                    _apply_oob_mask(heatmap_cache, forbidden_zones_polygons, _mpp)
        except Exception as _hm_err:
            print(f"[circuit] HeatmapCache exception: {_hm_err} → fallback ISOM", flush=True)

    # ── ElevationCache (SRTM/IGN — terme G fitness D+) ───────────────────────
    elevation_cache = None
    if not settings.AITRACEUR_ONLINE:
        print("[offline] build_elevation_cache ignoré", flush=True)
    elif bounding_box:
        try:
            from src.services.terrain.lidar_manager import build_elevation_cache as _build_elev
            elevation_cache = _build_elev(bounding_box, n_cols=30, n_rows=30, timeout=20)
        except Exception as _elev_err:
            print(f"[circuit] ElevationCache exception: {_elev_err} → terme G désactivé", flush=True)

    # ── DEM Enrichissement candidate_points (skip TD1) ───────────────────────
    _td_level = int(str(technical_level).replace("TD", "")) if technical_level else 0
    if _td_level > 1 and candidate_points:
        try:
            import json as _json
            from pathlib import Path as _Path
            from src.services.terrain.lidar_manager import enrich_candidates_with_prominence as _enrich_prom
            _pr_path = _Path(__file__).parent / "services" / "knowledge_base" / "placement_rules.json"
            _dem_cfg = _json.loads(_pr_path.read_text(encoding="utf-8")).get("dem_enrichment", {})
            if _dem_cfg:
                _enrich_prom(candidate_points, _dem_cfg)
        except Exception as _dem_err:
            print(f"[circuit] DEM enrichissement non bloquant: {_dem_err}", flush=True)

    # ── RouteAnalyzer OSM (termes E + N forêt) ────────────────────────────────
    # Active la diversité Jaccard (Terme E) ET le choix chemin longeant (Terme N)
    # pour les circuits forêt/MD/LD. Non bloquant.
    _route_analyzer_circuit = None
    _ct_lower = (circuit_type or "md").lower()
    if not settings.AITRACEUR_ONLINE:
        print("[offline] RouteAnalyzer OSM ignoré", flush=True)
    elif bounding_box and _ct_lower not in ("sprint",):
        try:
            from src.services.terrain.osm_fetcher import extract_sprint_features as _ext_osm
            from src.services.optimization.route_analyzer import RouteAnalyzer as _RA
            _osm_fw = _ext_osm(bounding_box)
            _hw = _osm_fw.get("highway_ways", [])
            if _hw:
                _route_analyzer_circuit = _RA(_hw)
                print(
                    f"[circuit] RouteAnalyzer: {_route_analyzer_circuit.node_count} nœuds / "
                    f"{_route_analyzer_circuit.edge_count} arêtes OSM",
                    flush=True,
                )
        except Exception as _ra_err:
            print(f"[circuit] RouteAnalyzer non bloquant: {_ra_err}", flush=True)

    if heatmap_cache is not None or elevation_cache is not None or _route_analyzer_circuit is not None:
        import dataclasses as _dc
        request = _dc.replace(
            request,
            heatmap_cache=heatmap_cache,
            elevation_cache=elevation_cache,
            route_analyzer=_route_analyzer_circuit,
        )

    generator = AIGenerator()
    circuits = generator.generate(request, method=method, num_variants=num_variants)

    # ── Mode compétition : snap post-GA sur balises existantes (seuil 15m) ──────
    if existing_controls and circuits:
        import math as _math_c
        def _hav_c(y1, x1, y2, x2):
            R = 6371000
            dlat = _math_c.radians(y2 - y1)
            dlng = _math_c.radians(x2 - x1)
            a = _math_c.sin(dlat/2)**2 + _math_c.cos(_math_c.radians(y1)) * _math_c.cos(_math_c.radians(y2)) * _math_c.sin(dlng/2)**2
            return R * 2 * _math_c.asin(_math_c.sqrt(a))
        _SNAP_M = 15
        _bbox = _normalize_bbox(bounding_box) if bounding_box else {}
        for _circ in circuits:
            _n_reused = 0
            for _ctrl in _circ.controls:
                if _ctrl.get("type") in ("start", "finish"):
                    continue
                for _ex in existing_controls:
                    if _hav_c(_ctrl["y"], _ctrl["x"], float(_ex.get("lat", 0)), float(_ex.get("lng", 0))) <= _SNAP_M:
                        _nx, _ny = float(_ex["lng"]), float(_ex["lat"])
                        # Micro-guardrail : revert si hors bbox ou en zone interdite
                        _in_bbox = (
                            _bbox.get("min_x", -180) <= _nx <= _bbox.get("max_x", 180) and
                            _bbox.get("min_y", -90) <= _ny <= _bbox.get("max_y", 90)
                        )
                        _forbidden = False
                        if heatmap_cache is not None:
                            try:
                                _forbidden = heatmap_cache.is_forbidden(_nx, _ny)
                            except Exception:
                                pass
                        if not _in_bbox or _forbidden:
                            print(f"[circuit] snap revert ({_nx:.5f},{_ny:.5f}) in_bbox={_in_bbox} forbidden={_forbidden}", flush=True)
                            break  # position invalide → pas de snap
                        _ctrl["x"] = _nx
                        _ctrl["y"] = _ny
                        _ctrl["reused"] = True
                        _ctrl["reused_from"] = _ex.get("circuitName", "")
                        _n_reused += 1
                        break
            if _n_reused:
                print(f"[circuit] Mode compétition : {_n_reused} poste(s) réutilisé(s)", flush=True)
    # ────────────────────────────────────────────────────────────────────────────

    # ── Retour sur les emplacements réels de la carte (registre v2) ──────────
    _sites = site_points(body)
    _chosen = [tuple(p[:2]) for p in (request.start_position, request.end_position) if p]
    _chosen += [(float(c["lng"]), float(c["lat"])) for c in required_controls_raw]
    _moves: list = []
    for _circ in circuits:
        _before_m = straight_length_m(_circ.controls)
        _circ.controls, _n_proj, _n_rem = project_controls(
            _circ.controls, _sites, "sprint" if circuit_type == "sprint" else "forest", keep=_chosen,
        )
        if _before_m > 0:
            _circ.total_length_m *= straight_length_m(_circ.controls) / _before_m
        _moves.append((_n_proj, _n_rem))
    _n_projected, _n_removed = _moves[0] if _moves else (0, 0)

    # ── Navigation quality (meilleur circuit, post-snap) ─────────────────────
    _circ_nav_quality: list = []
    _circ_nav_summary: dict = {}
    _circ_ga = getattr(generator, "_last_ga", None)
    if circuits and _circ_ga is not None and _circ_ga._ocad_tree is not None:
        _best_c = circuits[0]
        _best_xy = [(ctrl["x"], ctrl["y"]) for ctrl in _best_c.controls]
        _c_nav_scores = _circ_ga.compute_nav_scores(_best_xy)
        _best_c.nav_scores = _c_nav_scores
        _td_key_c = f"TD{technical_level}" if not str(technical_level).startswith("TD") else technical_level
        for _i, _ns in enumerate(_c_nav_scores):
            _as = _ns.get("attack"); _cs = _ns.get("catch"); _hs = _ns.get("handrail")
            _active = [s for s in [_as, _cs, _hs] if s is not None]
            _circ_nav_quality.append({
                "from_idx": _i, "to_idx": _i + 1,
                "attack_score": round(_as, 2) if _as is not None else None,
                "catch_score": round(_cs, 2) if _cs is not None else None,
                "handrail_score": round(_hs, 2) if _hs is not None else None,
                "nav_score": round(sum(_active) / len(_active), 2) if _active else None,
            })
        _att_v = [n["attack_score"] for n in _circ_nav_quality if n["attack_score"] is not None]
        _cat_v = [n["catch_score"] for n in _circ_nav_quality if n["catch_score"] is not None]
        _hr_v  = [n["handrail_score"] for n in _circ_nav_quality if n["handrail_score"] is not None]
        _circ_nav_summary = {
            "mean_attack":   round(sum(_att_v) / len(_att_v), 2) if _att_v else None,
            "mean_catch":    round(sum(_cat_v) / len(_cat_v), 2) if _cat_v else None,
            "mean_handrail": round(sum(_hr_v) / len(_hr_v), 2) if _hr_v else None,
            "td_level": _td_key_c,
        }

    return {
        "request": {
            "category": category,
            "technical_level": technical_level,
            "target_length_m": target_length_m,
            "target_controls": target_controls,
            "method": method,
        },
        "circuits_generated": len(circuits),
        "n_projected": _n_projected,
        "n_removed": _n_removed,
        "navigation_quality": _circ_nav_quality,
        "nav_summary": _circ_nav_summary,
        "circuits": [
            {
                "id": c.id,
                "controls": c.controls,
                "total_length_m": c.total_length_m,
                "total_climb_m": c.total_climb_m,
                "estimated_time_minutes": c.estimated_time_minutes,
                "score": c.score,
                "generation_method": c.generation_method,
                "description": c.description,
                "label": c.label,
                "profile_title": c.profile_title,
                "scenario": c.scenario,
            }
            for c in circuits
        ],
    }


def _run_circuit_task(task_id: str, body: dict) -> None:
    """Worker thread pour génération MD/LD asynchrone."""
    try:
        result = _circuit_impl(body)
        _circuit_tasks[task_id] = {"status": "completed", **result}
    except Exception as e:
        _circuit_tasks[task_id] = {"status": "error", "error": str(e)}


@app.post(
    "/api/v1/generation/generate-circuit",
    status_code=202,
    summary="Génère un circuit MD/LD (async)",
    description="Retourne un task_id immédiatement. Poller /circuit-status/{task_id}.",
)
def generate_circuit_async(body: dict = Body(...)):
    task_id = str(uuid.uuid4())
    capture_request("circuit", body)
    _circuit_tasks[task_id] = {"status": "processing"}
    _sprint_executor.submit(_run_circuit_task, task_id, body)
    return {"task_id": task_id, "status": "processing"}


@app.get(
    "/api/v1/generation/circuit-status/{task_id}",
    summary="Statut d'une génération MD/LD",
)
def get_circuit_status(task_id: str):
    if task_id not in _circuit_tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    return _circuit_tasks[task_id]


@app.post(
    "/api/v1/generation/preprocess-ocad",
    summary="Pré-traite les features OCAD en index spatial",
    description=(
        "Accepte ocad_geojson_features (LineString filtrées), construit un SegmentSpatialIndex "
        "en mémoire et retourne un segment_cache_id UUID. Le GA réutilise l'index sans retransmettre "
        "les features. Cache LRU 30 entrées — TTL implicite par rotation."
    ),
)
def preprocess_ocad(payload: dict = Body(...)):
    import json as _json
    import pathlib as _pl
    from src.services.ocad.geojson_extractor import extract_line_segments as _exs
    from src.services.generation.perceptual_model import build_segment_index as _bsi

    raw_features = list(payload.get("ocad_geojson_features") or [])
    center_lat = float(payload.get("center_lat", 48.0))

    _sem_path = _pl.Path(__file__).parent / "services" / "knowledge_base" / "isom_semantics.json"
    isom_sem = _json.loads(_sem_path.read_text(encoding="utf-8")) if _sem_path.exists() else {}

    segments = _exs(raw_features, center_lat=center_lat)
    index = _bsi(segments, isom_sem, center_lat=center_lat)

    cache_id = str(uuid.uuid4())
    _seg_index_cache[cache_id] = index
    if len(_seg_index_cache) > _SEG_CACHE_MAX:
        _seg_index_cache.pop(next(iter(_seg_index_cache)))

    return {"segment_cache_id": cache_id, "segment_count": index.segment_count}


@app.post(
    "/api/v1/generation/generate",
    summary="Génère des circuits",
    description="Génère des circuits automatiquement avec GA et/ou IA",
)
def generate_circuits(body: dict = Body(...)):
    """Endpoint synchrone conservé pour compatibilité."""
    return _circuit_impl(body)


@app.post(
    "/api/v1/generation/score",
    summary="Score un circuit",
    description="Évalue la qualité d'un circuit existant",
)
def score_circuit(
    controls: list,
    target_length: float = None,
    target_climb: float = None,
    category: str = None,
):
    """
    Score un circuit.

    Args:
        controls: Liste des postes [{x, y, order, ...}]
        target_length: Longueur cible
        target_climb: D+ cible
        category: Catégorie

    Returns:
        Score détaillé
    """
    scorer = CircuitScorer()
    result = scorer.score(controls, target_length, target_climb, category)

    return {
        "total_score": result.total_score,
        "grade": result.grade,
        "breakdown": {
            "length_score": result.breakdown.length_score,
            "climb_score": result.breakdown.climb_score,
            "control_distance_score": result.breakdown.control_distance_score,
            "variety_score": result.breakdown.variety_score,
            "balance_score": result.breakdown.balance_score,
            "safety_score": result.breakdown.safety_score,
        },
        "iof": {
            "td_grade": result.iof.td_grade,
            "td_label": result.iof.td_label,
            "pd_grade": result.iof.pd_grade,
            "pd_label": result.iof.pd_label,
            "climb_ratio": round(result.iof.climb_ratio, 4),
            "dog_legs": result.iof.dog_legs,
            "too_close_controls": result.iof.too_close_controls,
            "iof_valid": result.iof.iof_valid,
            "compliance_score": round(result.iof.compliance_score, 1),
        },
        "strengths": result.strengths,
        "suggestions": result.suggestions,
    }


@app.get(
    "/api/v1/categories",
    summary="Tables officielles FFCO/IOF par type de circuit",
    description="Retourne ffco_categories.json — distances, TD, temps gagnants par catégorie.",
)
def get_categories():
    """Expose les tables FFCO officielles pour le frontend (remplace les constantes hardcodées)."""
    try:
        from src.services.rules.ffco_rules_engine import get_engine as _get_engine
        engine = _get_engine()
        return engine._categories
    except Exception as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=f"Erreur chargement catégories : {exc}")


@app.post(
    "/api/v1/generation/terrain-analyze",
    summary="Analyse terrain + évaluation ffco-iof-v7",
    description=(
        "Génère la description terrain structurée d'un parcours à partir des "
        "features OCAD/GeoJSON, puis l'envoie au modèle local ffco-iof-v7 pour "
        "une évaluation IOF experte."
    ),
)
def terrain_analyze(
    controls: list,
    ocad_features: list,
    category: str = None,
    target_length_m: float = None,
):
    """
    Analyse terrain d'un circuit via ffco-iof-v7.

    Args:
        controls: [{x, y, number, order}, ...]
        ocad_features: GeoJSON features de la carte OCAD
        category: catégorie (ex: 'M21E', 'HM', 'Blanc')
        target_length_m: longueur cible en mètres

    Returns:
        terrain_description (str) + expert_evaluation (str)
    """
    # 1. Description terrain structurée (ontologie ISOM 2017)
    terrain_desc = describe_course_terrain(
        controls=controls,
        ocad_features=ocad_features,
        category=category,
        target_length_m=target_length_m,
    )

    # 2. Évaluation par ffco-iof-v7 (modèle local Ollama)
    expert_eval = None
    model_used = None
    try:
        local_rag = LocalRAG()
        question = (
            f"Évalue ce parcours selon les règles IOF ISOM 2017 et donne "
            f"des suggestions concrètes d'amélioration :\n\n{terrain_desc}"
        )
        answer, sources = local_rag.query(question)
        expert_eval = answer
        model_used = "ffco-iof-v7 (local)"
    except Exception as e:
        expert_eval = f"Modèle local indisponible : {str(e)}"
        model_used = "unavailable"

    return {
        "terrain_description": terrain_desc,
        "expert_evaluation": expert_eval,
        "model": model_used,
    }


@app.post(
    "/api/v1/generation/compare",
    summary="Compare plusieurs circuits",
    description="Compare plusieurs circuits et les classe",
)
def compare_circuits_endpoint(circuits: list):
    """
    Compare plusieurs circuits.

    Args:
        circuits: Liste de circuits à comparer

    Returns:
        Comparaison
    """
    result = compare_circuits(circuits)

    return result


# =============================================
# RouteAI - Path Finding & Map Processing
# =============================================


@app.post(
    "/api/v1/routeai/create-grid",
    summary="Crée une grille depuis OSM",
    description="Crée une grille de navigation depuis les données OSM",
)
def create_grid_from_osm(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    resolution: float = 10.0,
):
    """
    Crée une grille de navigation depuis OSM.
    """
    # Charger OSM data (simulation)
    # Dans la réalité, récupérer depuis /api/v1/terrain/osm
    osm_data = {
        "roads": [],
        "buildings": [],
    }

    bounding_box = {
        "min_x": min_x,
        "min_y": min_y,
        "max_x": max_x,
        "max_y": max_y,
    }

    processor = MapProcessor()
    success = processor.load_from_osm(osm_data, bounding_box, resolution)

    return {
        "success": success,
        "width": processor.width,
        "height": processor.height,
        "resolution": resolution,
    }


@app.post(
    "/api/v1/routeai/find-path",
    summary="Trouve un chemin optimal",
    description="Calcule le chemin optimal entre deux points avec Dijkstra/A*",
)
def find_path(
    start_x: float,
    start_y: float,
    end_x: float,
    end_y: float,
    method: str = "a_star",
):
    """
    Trouve le chemin optimal entre deux points.
    """
    # Créer un pathfinder
    # Note: Dans la réalité, utiliser la grille créée précédemment
    processor = MapProcessor()
    pathfinder = PathFinder(processor)

    # Créer une grille vide pour la démo
    processor.width = 100
    processor.height = 100
    processor.grid = []
    for y in range(100):
        row = []
        for x in range(100):
            node = GridNode(x=x, y=y, cost=0.5, terrain_type="forest", walkable=True)
            row.append(node)
        processor.grid.append(row)

    pathfinder.grid = processor

    result = pathfinder.find_path(
        (start_x, start_y),
        (end_x, end_y),
        method=method,
    )

    if not result:
        return {
            "success": False,
            "message": "Aucun chemin trouvé",
        }

    return {
        "success": True,
        "method": method,
        "path_length": len(result.path),
        "distance": result.distance,
        "time_estimate": result.time_estimate,
        "path": [
            {"x": p[0], "y": p[1]}
            for p in result.path[:100]  # Limiter à 100 points
        ],
    }


@app.post(
    "/api/v1/routeai/solve-tsp",
    summary="Résout le TSP",
    description="Ordonne les postes en utilisant le solveur TSP",
)
def solve_tsp(
    controls: List[Dict[str, Any]],
    start_x: float = None,
    start_y: float = None,
    method: str = "nearest",
):
    """
    Résout le problème du voyageur de commerce.
    """
    # Convertir en points
    points = [(c["x"], c["y"]) for c in controls]

    if start_x is not None and start_y is not None:
        start = (start_x, start_y)
    else:
        start = None

    solver = TSPSolver()
    ordered = solver.solve(points, start=start, method=method)

    # Calculer la distance totale
    total_dist = 0
    for i in range(len(ordered) - 1):
        dx = ordered[i + 1][0] - ordered[i][0]
        dy = ordered[i + 1][1] - ordered[i][1]
        total_dist += math.sqrt(dx * dx + dy * dy)

    return {
        "success": True,
        "method": method,
        "total_controls": len(ordered),
        "total_distance": total_dist,
        "ordered_controls": [
            {"order": i + 1, "x": p[0], "y": p[1]} for i, p in enumerate(ordered)
        ],
    }


@app.post(
    "/api/v1/routeai/route-through-controls",
    summary="Route à travers plusieurs postes",
    description="Calcule la route complète à travers tous les postes",
)
def route_through_controls(
    controls: List[Dict[str, Any]],
    method: str = "a_star",
):
    """
    Calcule la route à travers plusieurs postes.
    """
    # Extraire les points
    points = [(c["x"], c["y"]) for c in controls]

    if not points:
        return {"success": False, "message": "Aucun contrôle"}

    # Créer la grille
    processor = MapProcessor()
    processor.width = 200
    processor.height = 200
    processor.grid = []
    for y in range(200):
        row = []
        for x in range(200):
            node = GridNode(x=x, y=y, cost=0.5, terrain_type="forest", walkable=True)
            row.append(node)
        processor.grid.append(row)

    pathfinder = PathFinder(processor)

    # Trouver le chemin à travers tous les points
    result = pathfinder.find_path_with_waypoints(points, method=method)

    if not result:
        return {"success": False, "message": "Aucun chemin trouvé"}

    return {
        "success": True,
        "method": method,
        "total_distance": result.distance,
        "time_estimate": result.time_estimate,
        "path_points": len(result.path),
    }


# =============================================
# Sprint 8: Support Urbain/Sprint
# =============================================


@app.get(
    "/api/v1/terrain/urban-runnability",
    summary="Calcule la runnability urbaine",
    description="Calcule la runnability pour un environnement urbain/sprint",
)
def get_urban_runnability(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    resolution: float = 5.0,
):
    """
    Calcule la runnability pour un environnement urbain.
    """
    # Créer la bounding box
    bbox = BoundingBox(min_x=min_x, min_y=min_y, max_x=max_x, max_y=max_y)

    # Récupérer les données OSM
    fetcher = OSMFetcher()
    osm_data = fetcher.fetch(bbox)

    # Calculer la runnability urbaine
    processor = UrbanOSMProcessor()
    processor.load_osm_data(
        {
            "roads": osm_data.roads,
            "buildings": osm_data.buildings,
            "barriers": osm_data.barriers,
            "green_areas": osm_data.green_areas,
        }
    )

    runnability = processor.calculate_runnability(
        bounding_box={"min_x": min_x, "min_y": min_y, "max_x": max_x, "max_y": max_y},
        resolution=resolution,
    )

    return {
        "bounding_box": {
            "min_x": min_x,
            "min_y": min_y,
            "max_x": max_x,
            "max_y": max_y,
        },
        "resolution": resolution,
        "paved_percentage": runnability.paved_percentage,
        "obstacle_count": runnability.obstacle_count,
        "avg_speed_mpm": runnability.avg_speed_mpm,
    }


@app.get(
    "/api/v1/terrain/urban-valid-positions",
    summary="Trouve les positions valides pour postes",
    description="Trouve les positions valides pour les postes en environnement urbain",
)
def get_valid_positions(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    num_positions: int = 20,
):
    """
    Trouve les positions valides pour les postes en sprint.
    """
    # Récupérer OSM
    bbox = BoundingBox(min_x=min_x, min_y=min_y, max_x=max_x, max_y=max_y)
    fetcher = OSMFetcher()
    osm_data = fetcher.fetch(bbox)

    # Trouver les positions
    detector = UrbanControlDetector()
    detector.load_osm_data(
        {
            "roads": osm_data.roads,
            "buildings": osm_data.buildings,
            "barriers": osm_data.barriers,
            "restricted": osm_data.restricted,
        }
    )

    positions = detector.find_valid_positions(
        bounding_box={"min_x": min_x, "min_y": min_y, "max_x": max_x, "max_y": max_y},
        num_positions=num_positions,
    )

    return {
        "bounding_box": {
            "min_x": min_x,
            "min_y": min_y,
            "max_x": max_x,
            "max_y": max_y,
        },
        "valid_positions": positions,
        "total": len(positions),
    }


@app.get(
    "/api/v1/terrain/safety-zones",
    summary="Zones de sécurité urbaines",
    description="Retourne les zones de sécurité à éviter en sprint",
)
def get_safety_zones(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
):
    """
    Retourne les zones de sécurité à éviter en sprint.
    """
    bbox = BoundingBox(min_x=min_x, min_y=min_y, max_x=max_x, max_y=max_y)
    fetcher = OSMFetcher()
    osm_data = fetcher.fetch(bbox)

    processor = UrbanOSMProcessor()
    processor.load_osm_data(
        {
            "roads": osm_data.roads,
            "restricted": osm_data.restricted,
        }
    )

    zones = processor.get_safety_zones()

    return {
        "safety_zones": zones,
        "total": len(zones),
    }


@app.post(
    "/api/v1/circuits/{circuit_id}/analyze-sprint",
    summary="Analyse un circuit sprint",
    description="Analyse un circuit sprint selon les règles ISSprOM",
)
def analyze_sprint_circuit(
    circuit_id: int,
    db: Session = Depends(get_db),
):
    """
    Analyse un circuit sprint selon les règles ISSprOM 2019.
    """
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les postes
    controls = (
        db.query(ControlPoint)
        .filter(ControlPoint.circuit_id == circuit_id)
        .order_by(ControlPoint.order)
        .all()
    )

    # Préparer les données
    controls_data = [
        {
            "id": c.id,
            "order": c.order,
            "x": c.x,
            "y": c.y,
        }
        for c in controls
    ]

    # Analyser avec le détecteur urbain
    fetcher = OSMFetcher()
    bbox = BoundingBox(
        min_x=circuit.bounds.get("min_x", 0),
        min_y=circuit.bounds.get("min_y", 0),
        max_x=circuit.bounds.get("max_x", 0),
        max_y=circuit.bounds.get("max_y", 0),
    )
    osm_data = fetcher.fetch(bbox)

    detector = UrbanControlDetector()
    detector.load_osm_data(
        {
            "roads": osm_data.roads,
            "buildings": osm_data.buildings,
            "barriers": osm_data.barriers,
            "restricted": osm_data.restricted,
        }
    )

    issues = detector.check_sprint_rules(controls_data, category="sprint")

    return {
        "circuit_id": circuit_id,
        "circuit_name": circuit.name,
        "environment": "sprint",
        "standard": "ISSprOM 2019",
        "issues": issues,
        "total_issues": len(issues),
    }


# =============================================
# Sprint 9: Exports (IOF, GPX, PDF)
# =============================================


@app.get(
    "/api/v1/circuits/{circuit_id}/export/iof",
    summary="Exporte en IOF XML",
    description="Exporte le circuit au format IOF XML 3.0",
)
def export_circuit_iof(circuit_id: int, db: Session = Depends(get_db)):
    """Exporte un circuit en format IOF XML."""
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les contrôles
    controls = (
        db.query(ControlPoint)
        .filter(ControlPoint.circuit_id == circuit_id)
        .order_by(ControlPoint.order)
        .all()
    )

    # Préparer les données
    circuit_data = {
        "id": circuit.id,
        "name": circuit.name,
        "length_meters": circuit.length_meters,
        "climb_meters": circuit.climb_meters,
    }

    controls_data = [
        {
            "order": c.order,
            "x": c.x,
            "y": c.y,
            "code": c.symbol_code,
            "description": c.description,
        }
        for c in controls
    ]

    # Exporter
    xml_content = export_circuit_to_iof(circuit_data, controls_data)

    return {
        "format": "IOF XML 3.0",
        "circuit_id": circuit_id,
        "circuit_name": circuit.name,
        "xml": xml_content,
    }


@app.get(
    "/api/v1/circuits/{circuit_id}/export/gpx",
    summary="Exporte en GPX",
    description="Exporte le circuit au format GPX",
)
def export_circuit_gpx(circuit_id: int, db: Session = Depends(get_db)):
    """Exporte un circuit en format GPX."""
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les contrôles
    controls = (
        db.query(ControlPoint)
        .filter(ControlPoint.circuit_id == circuit_id)
        .order_by(ControlPoint.order)
        .all()
    )

    # Préparer les données
    circuit_data = {
        "id": circuit.id,
        "name": circuit.name,
        "category": circuit.category,
    }

    controls_data = [
        {
            "order": c.order,
            "x": c.x,
            "y": c.y,
            "description": c.description or f"Contrôle {c.order}",
        }
        for c in controls
    ]

    # Exporter
    gpx_content = export_circuit_to_gpx(circuit_data, controls_data)

    return {
        "format": "GPX 1.1",
        "circuit_id": circuit_id,
        "circuit_name": circuit.name,
        "gpx": gpx_content,
    }


@app.get(
    "/api/v1/circuits/{circuit_id}/export/pdf",
    summary="Exporte en PDF",
    description="Exporte le circuit en PDF",
)
def export_circuit_pdf(circuit_id: int, db: Session = Depends(get_db)):
    """Exporte un circuit en format PDF."""
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les contrôles
    controls = (
        db.query(ControlPoint)
        .filter(ControlPoint.circuit_id == circuit_id)
        .order_by(ControlPoint.order)
        .all()
    )

    # Préparer les données
    circuit_data = {
        "id": circuit.id,
        "name": circuit.name,
        "category": circuit.category,
        "technical_level": circuit.technical_level,
        "length_meters": circuit.length_meters,
        "climb_meters": circuit.climb_meters,
        "winning_time_minutes": circuit.winning_time_minutes,
    }

    controls_data = [
        {
            "order": c.order,
            "description": c.description or f"Contrôle {c.order}",
        }
        for c in controls
    ]

    # Exporter
    pdf_content = export_circuit_to_pdf(circuit_data, controls_data)

    return {
        "format": "PDF",
        "circuit_id": circuit_id,
        "circuit_name": circuit.name,
        "note": "PDF content returned as base64",
        "content_length": len(pdf_content),
    }


@app.get(
    "/api/v1/circuits/{circuit_id}/export/all",
    summary="Exporte en tous formats",
    description="Exporte le circuit en IOF, GPX et PDF",
)
def export_circuit_all(circuit_id: int, db: Session = Depends(get_db)):
    """Exporte un circuit dans tous les formats."""
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les contrôles
    controls = (
        db.query(ControlPoint)
        .filter(ControlPoint.circuit_id == circuit_id)
        .order_by(ControlPoint.order)
        .all()
    )

    # Préparer les données
    circuit_data = {
        "id": circuit.id,
        "name": circuit.name,
        "category": circuit.category,
        "technical_level": circuit.technical_level,
        "length_meters": circuit.length_meters,
        "climb_meters": circuit.climb_meters,
        "winning_time_minutes": circuit.winning_time_minutes,
    }

    controls_data = [
        {
            "order": c.order,
            "x": c.x,
            "y": c.y,
            "code": c.symbol_code,
            "description": c.description or f"Contrôle {c.order}",
        }
        for c in controls
    ]

    # Exporter dans tous les formats
    iof_xml = export_circuit_to_iof(circuit_data, controls_data)
    gpx = export_circuit_to_gpx(circuit_data, controls_data)
    pdf = export_circuit_to_pdf(circuit_data, controls_data)

    return {
        "circuit_id": circuit_id,
        "circuit_name": circuit.name,
        "formats": {
            "iof": {
                "format": "IOF XML 3.0",
                "content": iof_xml,
            },
            "gpx": {
                "format": "GPX 1.1",
                "content": gpx,
            },
            "pdf": {
                "format": "PDF",
                "content_length": len(pdf),
            },
        },
    }


# =============================================
# Sprint 9b: Import KMZ/KML et IOF XML
# =============================================


@app.post(
    "/api/v1/circuits/upload-kmz",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    summary="Upload un fichier KMZ/KML",
    description="""
    Upload un fichier KMZ ou KML et le parse pour extraire les circuits.
    
    KMZ est le format Google Earth compressé.
    KML est le format Google Earth XML.
    """,
)
async def upload_kmz(
    file: UploadFile = File(..., description="Fichier KMZ ou KML"),
    db: Session = Depends(get_db),
):
    """
    Upload et parse un fichier KMZ ou KML.
    """
    # Valider l'extension
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in [".kmz", ".kml"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Extension '{file_ext}' non supportée. Utiliser .kmz ou .kml",
        )

    # Sauvegarder le fichier
    unique_filename = f"{uuid.uuid4()}{file_ext}"
    file_path = settings.UPLOAD_DIR / unique_filename

    try:
        content = await file.read()

        if len(content) > settings.MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Fichier trop volumineux (max {settings.MAX_UPLOAD_SIZE / 1024 / 1024} MB)",
            )

        with open(file_path, "wb") as f:
            f.write(content)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erreur lors de la sauvegarde: {str(e)}",
        )

    # Importer selon le type
    importer = KMLImporter()

    try:
        if file_ext == ".kmz":
            result = importer.import_kmz(str(file_path))
        else:
            result = importer.import_kml(str(file_path))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erreur lors de l'import: {str(e)}",
        )

    if result.status != "ok":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result.error or "Erreur lors de l'import",
        )

    # Convertir en circuits AItraceur
    circuits_data = convert_kmz_to_circuits(result)

    # Sauvegarder en base
    saved_circuits = []
    total_controls = 0

    for circuit_data in circuits_data:
        # Calculer les bounds
        x_coords = [c["x"] for c in circuit_data.get("controls", [])]
        y_coords = [c["y"] for c in circuit_data.get("controls", [])]

        bounds = {}
        if x_coords and y_coords:
            bounds = {
                "min_x": min(x_coords),
                "min_y": min(y_coords),
                "max_x": max(x_coords),
                "max_y": max(y_coords),
            }

        # Créer le circuit
        db_circuit = Circuit(
            name=circuit_data.get("name", "Circuit import"),
            category="imported",
            technical_level="TD3",
            length_meters=0,  # À calculer
            climb_meters=0,
            winning_time_minutes=0,
            number_of_controls=len(circuit_data.get("controls", [])),
            source_file=file.filename,
            bounds=bounds,
            crs="WGS84",
        )
        db.add(db_circuit)
        db.flush()

        # Créer les contrôles
        for ctrl in circuit_data.get("controls", []):
            db_control = ControlPoint(
                circuit_id=db_circuit.id,
                order=ctrl.get("order", 1),
                control_number=ctrl.get("order", 1),
                x=ctrl.get("x", 0),
                y=ctrl.get("y", 0),
                symbol_code=ctrl.get("code", ""),
                point_type="control",
                description=ctrl.get("description", ""),
            )
            db.add(db_control)
            total_controls += 1

        saved_circuits.append(db_circuit)

    db.commit()

    return {
        "success": True,
        "message": f"{len(circuits_data)} circuit(s) importé(s) avec succès",
        "filename": file.filename,
        "file_size": len(content),
        "format": "KMZ" if file_ext == ".kmz" else "KML",
        "circuits_found": len(circuits_data),
        "total_controls": total_controls,
        "has_map_image": result.map_image is not None,
        "map_image": None,  # Base64 encoded image - could be returned if requested
        "circuits": [
            {
                "id": c.id,
                "name": c.name,
                "number_of_controls": c.number_of_controls,
            }
            for c in saved_circuits
        ],
    }





@app.post(
    "/api/v1/circuits/upload-iof",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    summary="Upload un fichier IOF XML",
    description="""
    Upload un fichier IOF XML et le parse pour extraire les circuits.
    
    IOF XML est le standard international pour les données de CO.
    """,
)
async def upload_iof(
    file: UploadFile = File(..., description="Fichier IOF XML"),
    db: Session = Depends(get_db),
):
    """
    Upload et parse un fichier IOF XML.
    """
    # Valider l'extension
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in [".xml", ".iofx"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Extension '{file_ext}' non supportée. Utiliser .xml",
        )

    # Sauvegarder le fichier
    unique_filename = f"{uuid.uuid4()}{file_ext}"
    file_path = settings.UPLOAD_DIR / unique_filename

    try:
        content = await file.read()

        if len(content) > settings.MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Fichier trop volumineux (max {settings.MAX_UPLOAD_SIZE / 1024 / 1024} MB)",
            )

        with open(file_path, "wb") as f:
            f.write(content)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erreur lors de la sauvegarde: {str(e)}",
        )

    # Importer
    importer = IOFImporter()

    try:
        result = importer.import_file(str(file_path))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erreur lors de l'import: {str(e)}",
        )

    if result.status != "ok":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result.error or "Erreur lors de l'import",
        )

    # Convertir en circuits AItraceur
    circuits_data = convert_iof_to_circuits(result)

    # Sauvegarder en base
    saved_circuits = []
    total_controls = 0

    for circuit_data in circuits_data:
        # Calculer les bounds
        x_coords = [c["x"] for c in circuit_data.get("controls", [])]
        y_coords = [c["y"] for c in circuit_data.get("controls", [])]

        bounds = {}
        if x_coords and y_coords:
            bounds = {
                "min_x": min(x_coords),
                "min_y": min(y_coords),
                "max_x": max(x_coords),
                "max_y": max(y_coords),
            }

        # Créer le circuit
        db_circuit = Circuit(
            name=circuit_data.get("name", "Circuit import"),
            category="imported",
            technical_level="TD3",
            length_meters=circuit_data.get("length_meters", 0),
            climb_meters=circuit_data.get("climb_meters", 0),
            winning_time_minutes=0,
            number_of_controls=len(circuit_data.get("controls", [])),
            source_file=file.filename,
            bounds=bounds,
            crs="WGS84",  # ou Lambert93 selon les données
        )
        db.add(db_circuit)
        db.flush()

        # Créer les contrôles
        for ctrl in circuit_data.get("controls", []):
            db_control = ControlPoint(
                circuit_id=db_circuit.id,
                order=ctrl.get("order", 1),
                control_number=ctrl.get("order", 1),
                x=ctrl.get("x", 0),
                y=ctrl.get("y", 0),
                symbol_code=ctrl.get("code", ""),
                point_type="control",
                description=ctrl.get("description", ""),
            )
            db.add(db_control)
            total_controls += 1

        saved_circuits.append(db_circuit)

    db.commit()

    event_name = result.event.name if result.event else "Import IOF"

    return {
        "success": True,
        "message": f"{len(circuits_data)} circuit(s) importé(s) avec succès",
        "filename": file.filename,
        "file_size": len(content),
        "format": "IOF XML 3.0",
        "event_name": event_name,
        "circuits_found": len(circuits_data),
        "total_controls": total_controls,
        "circuits": [
            {
                "id": c.id,
                "name": c.name,
                "length_meters": c.length_meters,
                "climb_meters": c.climb_meters,
                "number_of_controls": c.number_of_controls,
            }
            for c in saved_circuits
        ],
    }


# =============================================
# Import IOF Course Data XML (OCAD export)
# =============================================


@app.post(
    "/api/v1/circuits/upload-xml",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    summary="Upload un fichier XML Course Data",
    description="""
    Upload un fichier XML exporté par OCAD (Course Data).
    Ce fichier contient les circuits avec coordonnées GPS.
    """,
)
async def upload_xml_course_data(
    file: UploadFile = File(..., description="Fichier XML OCAD"),
    db: Session = Depends(get_db),
):
    """
    Upload et parse un fichier XML Course Data (OCAD export).
    """
    # Valider l'extension
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in [".xml", ".courses.xml"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Extension '{file_ext}' non supportée. Utiliser .xml",
        )

    # Sauvegarder le fichier
    unique_filename = f"{uuid.uuid4()}{file_ext}"
    file_path = settings.UPLOAD_DIR / unique_filename

    try:
        content = await file.read()

        if len(content) > settings.MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Fichier trop volumineux (max {settings.MAX_UPLOAD_SIZE / 1024 / 1024} MB)",
            )

        with open(file_path, "wb") as f:
            f.write(content)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erreur lors de la sauvegarde: {str(e)}",
        )

    # Importer avec le nouveau parser
    from src.services.importers.iof_xml_importer import IOFXMLImporter

    try:
        importer = IOFXMLImporter()
        race_data = importer.parse(file_path)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erreur lors du parsing XML: {str(e)}",
        )

    # Convertir en circuits AItraceur
    saved_circuits = []
    total_controls = 0

    for course in race_data.courses:
        # Construire la liste des contrôles dans l'ordre
        controls_data = []
        for ctrl_id in course.controls:
            if ctrl_id in race_data.controls:
                ctrl = race_data.controls[ctrl_id]
                # Déterminer le type
                if ctrl.control_type == "Start":
                    point_type = "start"
                elif ctrl.control_type == "Finish":
                    point_type = "finish"
                else:
                    point_type = "control"

                controls_data.append(
                    {
                        "lat": ctrl.lat,
                        "lng": ctrl.lng,
                        "point_type": point_type,
                    }
                )

        # Calculer les bounds
        lats = [c["lat"] for c in controls_data]
        lngs = [c["lng"] for c in controls_data]

        bounds = {}
        if lats and lngs:
            bounds = {
                "min_x": min(lngs),
                "min_y": min(lats),
                "max_x": max(lngs),
                "max_y": max(lats),
            }

        # Créer le circuit
        db_circuit = Circuit(
            name=course.name,
            category="imported",
            technical_level="TD3",
            length_meters=course.length_meters,
            climb_meters=course.climb_meters,
            winning_time_minutes=0,
            number_of_controls=len(controls_data),
            source_file=file.filename,
            bounds=bounds,
            crs="WGS84",
        )
        db.add(db_circuit)
        db.flush()

        # Créer les contrôles
        for i, ctrl_data in enumerate(controls_data):
            db_control = ControlPoint(
                circuit_id=db_circuit.id,
                order=i + 1,
                control_number=i + 1,
                x=ctrl_data["lng"],  # Longitude = x
                y=ctrl_data["lat"],  # Latitude = y
                symbol_code="201.1",
                point_type=ctrl_data["point_type"],
            )
            db.add(db_control)
            total_controls += 1

        saved_circuits.append(db_circuit)

    db.commit()

    # Retrieve circuits with control points from database
    circuits_response = []
    for c in saved_circuits:
        # Query control points for this circuit
        controls = (
            db.query(ControlPoint)
            .filter(ControlPoint.circuit_id == c.id)
            .order_by(ControlPoint.order)
            .all()
        )

        circuits_response.append(
            {
                "id": c.id,
                "name": c.name,
                "category": c.category,
                "length_meters": c.length_meters,
                "climb_meters": c.climb_meters,
                "number_of_controls": c.number_of_controls,
                "control_points": [
                    {
                        "id": ctrl.id,
                        "order": ctrl.order,
                        "control_number": ctrl.control_number,
                        "x": ctrl.x,
                        "y": ctrl.y,
                        "lat": ctrl.y,  # Latitude from database
                        "lng": ctrl.x,  # Longitude from database
                        "symbol_code": ctrl.symbol_code,
                        "point_type": ctrl.point_type,
                    }
                    for ctrl in controls
                ],
            }
        )

    return {
        "success": True,
        "message": f"{len(race_data.courses)} circuit(s) importé(s) avec succès",
        "filename": file.filename,
        "file_size": len(content),
        "format": "IOF XML Course Data",
        "circuits_found": len(race_data.courses),
        "total_controls": total_controls,
        "circuits": circuits_response,
    }


# =============================================
# Export KMZ (Google Earth)
# =============================================


@app.get(
    "/api/v1/circuits/{circuit_id}/export/kml",
    summary="Exporte en KML",
    description="Exporte le circuit au format KML (Google Earth)",
)
def export_circuit_kml(circuit_id: int, db: Session = Depends(get_db)):
    """Exporte un circuit en format KML."""
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les contrôles
    controls = (
        db.query(ControlPoint)
        .filter(ControlPoint.circuit_id == circuit_id)
        .order_by(ControlPoint.order)
        .all()
    )

    # Préparer les données
    circuit_data = {
        "id": circuit.id,
        "name": circuit.name,
        "category": circuit.category,
    }

    controls_data = [
        {
            "order": c.order,
            "x": c.x,
            "y": c.y,
            "description": c.description or f"Contrôle {c.order}",
        }
        for c in controls
    ]

    # Exporter
    kml_content = export_circuit_to_kml(circuit_data, controls_data)

    return {
        "format": "KML",
        "circuit_id": circuit_id,
        "circuit_name": circuit.name,
        "kml": kml_content,
    }


@app.get(
    "/api/v1/circuits/{circuit_id}/export/kmz",
    summary="Exporte en KMZ",
    description="Exporte le circuit au format KMZ (Google Earth compressé)",
)
def export_circuit_kmz(
    circuit_id: int, color: str = "blue", db: Session = Depends(get_db)
):
    """Exporte un circuit en format KMZ."""
    # Récupérer le circuit
    circuit = db.query(Circuit).filter(Circuit.id == circuit_id).first()

    if not circuit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Circuit {circuit_id} non trouvé",
        )

    # Récupérer les contrôles
    controls = (
        db.query(ControlPoint)
        .filter(ControlPoint.circuit_id == circuit_id)
        .order_by(ControlPoint.order)
        .all()
    )

    # Préparer les données
    circuit_data = {
        "id": circuit.id,
        "name": circuit.name,
        "category": circuit.category,
    }

    controls_data = [
        {
            "order": c.order,
            "x": c.x,
            "y": c.y,
            "description": c.description or f"Contrôle {c.order}",
        }
        for c in controls
    ]

    # Exporter
    kmz_content = export_circuit_to_kmz(circuit_data, controls_data, color=color)

    # Retourner en base64 pour éviter les problèmes de caractères
    import base64

    kmz_b64 = base64.b64encode(kmz_content).decode("utf-8")

    return {
        "format": "KMZ",
        "circuit_id": circuit_id,
        "circuit_name": circuit.name,
        "color": color,
        "kmz_base64": kmz_b64,
        "note": "Contenu encodé en base64 - télécharger et décompresser pour utiliser dans Google Earth",
    }


# =============================================
# ÉTAPE 10c — Dialogue Traceur ↔ Contrôleur
# =============================================


def _fetch_mapant_bbox_image(
    bounding_box: dict,
    zoom: int = 15,
) -> "tuple | None":
    """
    Assemble une image PIL depuis les tuiles MapAnt couvrant la bounding_box.

    Retourne (PIL.Image, bbox_wgs84, mpp) ou None si indisponible.
    bbox_wgs84 = (min_lng, min_lat, max_lng, max_lat) de l'image assemblée
    mpp = mètres par pixel à ce zoom.
    """
    try:
        import io
        import math
        from PIL import Image as _PILImage
        from src.services.terrain.mapant_fetcher import (
            MapantFetcher, lat_lon_to_tile, tile_to_lat_lon, meters_per_pixel,
        )

        min_x = bounding_box.get("min_x", 0)
        min_y = bounding_box.get("min_y", 0)
        max_x = bounding_box.get("max_x", 0)
        max_y = bounding_box.get("max_y", 0)
        if min_x == max_x or min_y == max_y:
            return None

        # Tuiles couvrant la bbox
        tx_min, ty_max = lat_lon_to_tile(min_y, min_x, zoom)  # SW → tuile NW
        tx_max, ty_min = lat_lon_to_tile(max_y, max_x, zoom)  # NE → tuile SE
        # Sécurité : limiter à 16×16 tuiles (évite les bbox trop grandes)
        if (tx_max - tx_min + 1) * (ty_max - ty_min + 1) > 256:
            return None

        fetcher = MapantFetcher(zoom=zoom, use_cache=True)
        TILE_PX = 256
        n_cols = tx_max - tx_min + 1
        n_rows = ty_max - ty_min + 1
        canvas = _PILImage.new("RGB", (n_cols * TILE_PX, n_rows * TILE_PX), (255, 255, 255))

        for row, ty in enumerate(range(ty_min, ty_max + 1)):
            for col, tx in enumerate(range(tx_min, tx_max + 1)):
                tile_bytes = fetcher.fetch_tile(tx, ty, z=zoom)
                if tile_bytes:
                    tile_img = _PILImage.open(io.BytesIO(tile_bytes)).convert("RGB")
                    canvas.paste(tile_img, (col * TILE_PX, row * TILE_PX))

        # WGS84 bounds de l'image assemblée (coins des tuiles extrêmes)
        lat_nw, lng_nw = tile_to_lat_lon(tx_min, ty_min, zoom)
        lat_se, lng_se = tile_to_lat_lon(tx_max + 1, ty_max + 1, zoom)
        bbox_wgs84 = (lng_nw, lat_se, lng_se, lat_nw)  # (min_lng, min_lat, max_lng, max_lat)

        mid_lat = (min_y + max_y) / 2
        mpp = meters_per_pixel(mid_lat, zoom)

        return canvas, bbox_wgs84, mpp

    except Exception as e:
        import logging
        logging.getLogger(__name__).debug("_fetch_mapant_bbox_image failed: %s", e)
        return None


def _sprint_impl(task_id: str, body: dict) -> None:
    """Corps du pipeline sprint — appelé depuis _run_sprint_task (thread de fond)."""
    import time as _time
    _t0 = _time.time()
    _tag = f"[sprint {task_id[:8]}]"
    print(f"{_tag} [START] debut pipeline", flush=True)

    from src.services.generation.ai_generator import AIGenerator, GenerationRequest
    from src.services.terrain.osm_fetcher import extract_sprint_features

    bounding_box = body.get("bounding_box", {})
    category = body.get("category", "elite")
    target_length_m = float(body.get("target_length_m", 2200))
    target_controls = int(body.get("target_controls", 15))
    winning_time_minutes = int(body.get("winning_time_minutes", 12))
    technical_level = body.get("technical_level", "TD2")
    max_iterations = min(int(body.get("max_iterations", 8)), 8)
    candidate_points = body.get("candidate_points", [])

    if not settings.AITRACEUR_ONLINE and not candidate_points:
        return {
            "error": "Génération hors ligne : chargez une carte OCAD, ou activez le mode en ligne (AITRACEUR_ONLINE=1) pour utiliser OpenStreetMap.",
            "dialogue": [],
        }

    forbidden_zones = body.get("forbidden_zones_polygons", [])
    start_position = body.get("start_position", None)
    _ep_sprint = body.get("end_position")
    end_position_sprint: Optional[tuple] = (
        (float(_ep_sprint[0]), float(_ep_sprint[1]))
        if isinstance(_ep_sprint, (list, tuple)) and len(_ep_sprint) >= 2
        else None
    )
    existing_controls = body.get("existing_controls", [])  # mode compétition
    force_mode = body.get("force_mode", None)  # "sprint" | "forest" | None (auto)
    map_id = body.get("map_id", None)        # mapId du tile service (PNG OCAD rendu)
    ocad_sw = body.get("ocad_sw", None)      # [lat, lng] coin SW de la carte OCAD
    ocad_ne = body.get("ocad_ne", None)      # [lat, lng] coin NE de la carte OCAD
    _raw_scale_s = body.get("map_scale")
    map_scale: Optional[int] = None
    if _raw_scale_s is not None:
        try:
            _s = int(_raw_scale_s)
            map_scale = _s if 1000 <= _s <= 50000 else None
        except (ValueError, TypeError):
            pass
    _raw_seed_s = body.get("ga_seed")
    ga_seed: Optional[int] = None
    if _raw_seed_s is not None:
        try:
            ga_seed = int(_raw_seed_s)
        except (ValueError, TypeError):
            pass
    _seg_cache_id_s = body.get("segment_cache_id")
    _seg_index_sprint = _seg_index_cache.get(_seg_cache_id_s) if _seg_cache_id_s else None
    _raw_features_s = list(body.get("ocad_geojson_features") or [])
    if _seg_cache_id_s and _seg_index_sprint is None:
        print(f"[sprint] WARNING segment_cache_id {_seg_cache_id_s[:8]} evicted — rebuild depuis features", flush=True)
    if _raw_features_s and _seg_index_sprint is None:
        from src.services.ocad.geojson_extractor import extract_line_segments as _extract_segs_s
        _bbox_lat_s = (bounding_box.get("min_y", 48.0) + bounding_box.get("max_y", 48.0)) / 2
        ocad_line_segments_sprint = _extract_segs_s(_raw_features_s, center_lat=_bbox_lat_s)
        if _seg_cache_id_s and ocad_line_segments_sprint:
            from src.services.generation.perceptual_model import build_segment_index as _bsi_s
            import json as _json_s, pathlib as _pl_s
            _isom_path_s = _pl_s.Path(__file__).parent / "services" / "knowledge_base" / "isom_semantics.json"
            _isom_s = _json_s.loads(_isom_path_s.read_text(encoding="utf-8")) if _isom_path_s.exists() else {}
            _seg_index_sprint = _bsi_s(ocad_line_segments_sprint, _isom_s, center_lat=_bbox_lat_s)
            if len(_seg_index_cache) >= _SEG_CACHE_MAX:
                _seg_index_cache.pop(next(iter(_seg_index_cache)))
            _seg_index_cache[_seg_cache_id_s] = _seg_index_sprint
    else:
        ocad_line_segments_sprint = []

    dialogue = []
    # Zones et bâtiments du registre v2 : contours resserrés pour que leurs bords (coins de
    # maison sur la rue) restent des emplacements de poste. Les bâtiments ne vont pas dans
    # le masque raster, qui déborde de 5 m et condamnerait leurs coins.
    _zones_from_registry = is_registry(body)
    building_zones = shrink_rings(body.get("building_polygons") or []) if _zones_from_registry else []
    oob_polygons = shrink_rings(forbidden_zones) if _zones_from_registry else list(forbidden_zones)
    route_analyzer = None  # construit après OSM si highway_ways disponibles

    # ── Étape 1b : Enrichissement OSM — toujours (fusion OCAD + OSM) ──────────
    # Les candidats OCAD arrivent via body["candidate_points"] ; on fusionne
    # avec les candidats OSM (intersections piétonnes Overpass) quel que soit
    # leur nombre, pour combiner les deux sources de connaissance terrain.
    # Zones du registre v2 : pas de bâtiments OSM en plus, ni de détection par couleur dans
    # le HeatmapCache.
    ocad_candidates_count = len(candidate_points)
    if not settings.AITRACEUR_ONLINE:
        print(f"{_tag} [offline] enrichissement OSM ignoré", flush=True)
    elif bounding_box:
        try:
            osm_result = extract_sprint_features(bounding_box, include_buildings=not _zones_from_registry)
            osm_candidates = osm_result.get("candidates") or []
            if not _zones_from_registry:
                oob_polygons = oob_polygons + (osm_result.get("oob_polygons") or [])

            # Fusion OCAD + OSM : filtre OOB et déduplication
            from src.services.generation.candidate_merge import merge_candidates as _merge_cands
            candidate_points = _merge_cands(
                candidate_points, osm_candidates, oob_polygons + building_zones,
                dedup_deg=0.00009, limit=800,
            )

            # Sauvegarde disque pour profiling Mode B (chargée par scripts/profile_ga.py)
            try:
                import json as _jcpts, hashlib as _hcpts
                _bbox_k = f"{bounding_box.get('min_x',0):.4f},{bounding_box.get('min_y',0):.4f},{bounding_box.get('max_x',0):.4f},{bounding_box.get('max_y',0):.4f}"
                _cpts_path = Path(tempfile.gettempdir()) / f"aitraceur_cpts_{_hcpts.md5(_bbox_k.encode()).hexdigest()[:12]}.json"
                _cpts_path.write_text(
                    _jcpts.dumps({
                        "candidate_points": candidate_points,
                        "ocad_line_segments": ocad_line_segments_sprint,
                        "bbox": bounding_box,
                    }),
                    encoding="utf-8",
                )
            except Exception:
                pass

            # ── Construire RouteAnalyzer depuis les ways piétons OSM ──────────
            highway_ways = osm_result.get("highway_ways") or []
            if highway_ways:
                try:
                    from src.services.optimization.route_analyzer import RouteAnalyzer
                    route_analyzer = RouteAnalyzer(highway_ways)
                    dialogue.append({
                        "role": "system", "step": 0,
                        "message": (
                            f"RouteAnalyzer : graphe {route_analyzer.node_count} nœuds / "
                            f"{route_analyzer.edge_count} tronçons OSM"
                        )
                    })
                except Exception as re:
                    dialogue.append({"role": "system", "step": 0, "message": f"RouteAnalyzer indisponible : {re}"})

            dialogue.append({
                "role": "system",
                "step": 0,
                "message": (
                    f"Candidats fusionnés : {ocad_candidates_count} OCAD + {len(osm_candidates)} OSM "
                    f"→ {len(candidate_points)} total (déduplication 10m)"
                )
            })
        except Exception as e:
            dialogue.append({"role": "system", "step": 0, "message": f"OSM indisponible : {e}"})
    elif not candidate_points:
        dialogue.append({"role": "system", "step": 0, "message": "Aucun candidat ni bounding_box — génération aléatoire"})

    # ── Étape 1c : Construction HeatmapCache V2 (optionnel) ────────────────────
    # Branche OCAD : image PNG depuis le tile service (priorité si map_id fourni)
    # Branche MapAnt : fallback si pas de map_id (forêt/LD/MD sans .ocd uploadé)
    # Fallback silencieux → heatmap_cache = None → comportement ISOM identique à avant.
    heatmap_cache = None
    if bounding_box or map_id:
        try:
            print(f"{_tag} {_time.time()-_t0:.1f}s [...] chargement scorer V2...", flush=True)
            from src.services.learning.ocad_patch_scorer import OcadPatchScorer as _OPS, CnnPatchScorer as _CPS
            _scorer_v2 = _OPS.load()
            _cnn_scorer = _CPS.load()
            if _cnn_scorer is None:
                import logging as _log_hm; _log_hm.getLogger(__name__).warning(
                    "[sprint] CNN ONNX non disponible — fallback XGBoost V3 actif"
                )
            if _scorer_v2 is not None:
                _mapant_result = None
                if map_id and ocad_sw and ocad_ne:
                    # ── Branche OCAD : PNG tile service → normalize ──────────────
                    try:
                        print(f"{_tag} {_time.time()-_t0:.1f}s [...] fetch OCAD PNG...", flush=True)
                        from src.services.learning.ocad_pipeline import fetch_ocad_image as _fetch_ocad
                        import math as _math
                        _map_img = _fetch_ocad(map_id, timeout=10)
                        # bbox WGS84 depuis les paramètres frontend
                        _sw, _ne = ocad_sw, ocad_ne  # [lat, lng]
                        _bbox_wgs84 = (_sw[1], _sw[0], _ne[1], _ne[0])  # (min_lng, min_lat, max_lng, max_lat)
                        # mpp = distance haversine / largeur image
                        import math as _m2
                        _lat_c = (_sw[0] + _ne[0]) / 2
                        _lng_delta = abs(_ne[1] - _sw[1])
                        _width_m = _m2.radians(_lng_delta) * 6371000 * _m2.cos(_m2.radians(_lat_c))
                        _mpp = _width_m / _map_img.width if _map_img.width > 0 else 0.5
                        _mapant_result = (_map_img, _bbox_wgs84, _mpp)
                        print(f"{_tag} {_time.time()-_t0:.1f}s [OK] OCAD PNG ({_map_img.width}x{_map_img.height}px, mpp={_mpp:.2f}m)", flush=True)
                    except Exception as _ocad_err:
                        print(f"{_tag} [WARN] OCAD PNG ECHEC: {_ocad_err} -> fallback MapAnt", flush=True)

                if _mapant_result is None and bounding_box and settings.AITRACEUR_ONLINE:
                    # ── Branche MapAnt (fallback) ────────────────────────────────
                    print(f"{_tag} {_time.time()-_t0:.1f}s [...] fetch MapAnt tiles...", flush=True)
                    import concurrent.futures as _cfs
                    with _cfs.ThreadPoolExecutor(max_workers=1) as _mex:
                        _mapant_fut = _mex.submit(_fetch_mapant_bbox_image, bounding_box, 15)
                        try:
                            _mapant_result = _mapant_fut.result(timeout=30)
                        except _cfs.TimeoutError:
                            import logging as _log
                            _log.getLogger(__name__).warning("MapAnt fetch timeout (>30s) — skipping heatmap cache")
                            _mapant_result = None
                    print(f"{_tag} {_time.time()-_t0:.1f}s {'[OK] MapAnt OK' if _mapant_result else '[WARN] MapAnt None/timeout'}", flush=True)

                if _mapant_result is not None:
                    _map_img, _bbox_wgs84, _mpp = _mapant_result
                    # Budget fixe de patches → step_px adaptatif ; sprint urbain plus dense
                    _MAX_PATCHES = 2500 if force_mode == "urban" else 1600
                    import math as _math_hm
                    _step_px = max(6, int(_math_hm.sqrt(_map_img.width * _map_img.height / _MAX_PATCHES)))
                    _scorer_key = "cnn" if _cnn_scorer is not None else "xgb"
                    _hmc_path = _heatmap_disk_cache_path(map_id or "", _bbox_wgs84, _step_px, _scorer_key)
                    if _hmc_path.with_suffix(".npz").exists():
                        from src.services.learning.ocad_patch_scorer import HeatmapCache as _HMC
                        heatmap_cache = _HMC.load(_hmc_path)
                        print(f"{_tag} {_time.time()-_t0:.1f}s [OK] HeatmapCache cache hit {heatmap_cache.scores.shape}", flush=True)
                    else:
                        print(f"{_tag} {_time.time()-_t0:.1f}s [...] build_heatmap_cache step_px={_step_px} (mpp={_mpp:.2f}m, budget={_MAX_PATCHES}px)...", flush=True)
                        heatmap_cache = _scorer_v2.build_heatmap_cache(
                            map_img=_map_img,
                            bbox=_bbox_wgs84,
                            mpp=_mpp,
                            step_px=_step_px,
                            force_mode=force_mode,
                            candidate_points=candidate_points or [],
                            cnn_scorer=_cnn_scorer,
                            ocad_forbidden_mode=_zones_from_registry,
                        )
                        heatmap_cache.save(_hmc_path)
                        print(f"{_tag} {_time.time()-_t0:.1f}s [OK] HeatmapCache OK {heatmap_cache.scores.shape}", flush=True)
                    # ── OOBMask : rasterisation des polygones OOB OSM ──────────────────
                    _apply_oob_mask(heatmap_cache, oob_polygons, _mpp)
                    # ────────────────────────────────────────────────────────────────────
                    dialogue.append({
                        "role": "system", "step": 0,
                        "message": (
                            f"HeatmapCache V2 : grille {heatmap_cache.scores.shape[1]}×"
                            f"{heatmap_cache.scores.shape[0]} "
                            f"(score moyen {heatmap_cache.scores.mean():.3f})"
                        )
                    })
        except Exception as _hm_err:
            print(f"{_tag} {_time.time()-_t0:.1f}s [WARN] HeatmapCache exception: {_hm_err}", flush=True)
            dialogue.append({
                "role": "system", "step": 0,
                "message": f"HeatmapCache indisponible (fallback ISOM) : {_hm_err}"
            })

    # Le masque raster est fait : à partir d'ici, moteur et contrôleur refusent aussi
    # l'intérieur des bâtiments.
    oob_polygons = oob_polygons + building_zones

    # ── Étape 2 : Génération initiale ──────────────────────────────────────────
    # FFCORulesEngine : source de vérité unique pour les seuils IOF/FFCO
    try:
        from src.services.rules.ffco_rules_engine import get_engine as _get_engine
        _rules_engine = _get_engine()
    except Exception as _re_err:
        print(f"{_tag} [WARN] FFCORulesEngine non charge : {_re_err}", flush=True)
        _rules_engine = None

    # ElevationCache (SRTM/IGN — terme G fitness D+)
    _elevation_cache = None
    if bounding_box:
        try:
            from src.services.terrain.lidar_manager import build_elevation_cache as _build_elev_s
            _elevation_cache = _build_elev_s(bounding_box, n_cols=30, n_rows=30, timeout=20)
        except Exception as _elev_err:
            print(f"{_tag} ElevationCache exception: {_elev_err} -> terme G desactive", flush=True)

    # ── DEM Enrichissement candidate_points (skip TD1) ───────────────────────
    _td_level_s = int(str(technical_level).replace("TD", "")) if technical_level else 0
    if _td_level_s > 1 and candidate_points:
        try:
            import json as _json_s
            from pathlib import Path as _Path_s
            from src.services.terrain.lidar_manager import enrich_candidates_with_prominence as _enrich_prom_s
            _pr_path_s = _Path_s(__file__).parent / "services" / "knowledge_base" / "placement_rules.json"
            _dem_cfg_s = _json_s.loads(_pr_path_s.read_text(encoding="utf-8")).get("dem_enrichment", {})
            if _dem_cfg_s:
                _enrich_prom_s(candidate_points, _dem_cfg_s)
        except Exception as _dem_err_s:
            print(f"{_tag} DEM enrichissement non bloquant: {_dem_err_s}", flush=True)

    # Mode compétition : injecter les balises existantes comme candidats haute-attractivité
    if existing_controls:
        for _ec in existing_controls:
            candidate_points.append({
                "x": float(_ec.get("lng", 0)),
                "y": float(_ec.get("lat", 0)),
                "isom": None,
                "attractiveness": EXISTING_CONTROL_ATT,
                "_existing": True,
            })
        print(f"{_tag} Mode compétition : {len(existing_controls)} balises injectées (att={EXISTING_CONTROL_ATT})", flush=True)

    generator = AIGenerator()
    gen_request = GenerationRequest(
        bounding_box=bounding_box,
        category=category,
        technical_level=technical_level,
        circuit_type="sprint",
        target_length_m=target_length_m,
        target_controls=target_controls,
        winning_time_minutes=winning_time_minutes,
        candidate_points=candidate_points,
        forbidden_zones=oob_polygons,
        start_position=start_position,
        end_position=end_position_sprint,
        heatmap_cache=heatmap_cache,
        elevation_cache=_elevation_cache,
        route_analyzer=route_analyzer,   # re-ranker choix d'itinéraire sprint
        rules_engine=_rules_engine,
        map_scale=map_scale,
        ocad_line_segments=ocad_line_segments_sprint,
        segment_index=_seg_index_sprint,
        latent_regime=str(body.get("latent_regime")).strip() if body.get("latent_regime") else None,
        ga_seed=ga_seed,
    )

    print(f"{_tag} {_time.time()-_t0:.1f}s [...] GA generate ({len(candidate_points)} candidats)...", flush=True)
    try:
        gen_result = generator.generate(gen_request)
        print(f"{_tag} {_time.time()-_t0:.1f}s [OK] GA OK ({len(gen_result[0].controls) if gen_result else 0} controls)", flush=True)
    except Exception as e:
        print(f"{_tag} {_time.time()-_t0:.1f}s [ERR] GA exception: {e}", flush=True)
        return {"error": f"Génération initiale échouée : {e}", "dialogue": dialogue}

    # Convertir les postes générés (x/y → lat/lng pour le contrôleur)
    def _to_latlng(controls_raw):
        out = []
        for i, c in enumerate(controls_raw):
            out.append({
                "lat": c.get("y", c.get("lat", 0)),
                "lng": c.get("x", c.get("lng", 0)),
                "type": c.get("type", "control"),
                "order": c.get("order", i + 1),
                "feature_type": c.get("feature_type", c.get("type_feature", "")),
                **{k: v for k, v in c.items() if k not in ("x", "y", "lat", "lng")},
            })
        return out

    def _to_xy(controls_latlng):
        out = []
        for c in controls_latlng:
            out.append({
                "x": c.get("lng", c.get("x", 0)),
                "y": c.get("lat", c.get("y", 0)),
                **{k: v for k, v in c.items() if k not in ("lat", "lng")},
            })
        return out

    if not gen_result:
        return {"error": "Génération initiale : aucun circuit produit", "dialogue": dialogue}

    best_circuit = gen_result[0]
    best_controls = best_circuit.controls if hasattr(best_circuit, "controls") else (best_circuit.get("controls", []) if isinstance(best_circuit, dict) else [])

    # ── Détection circuit impossible / incomplet ────────────────────────────────
    _generation_warning = None
    _distance_ratio = 1.0
    if best_controls and target_length_m > 0:
        from src.services.generation.geo_utils import m_per_deg_lng as _m_per_deg_lng
        _actual_len = sum(
            math.sqrt(
                ((best_controls[i+1].get("x", 0) - best_controls[i].get("x", 0))
                 * _m_per_deg_lng((best_controls[i].get("y", 0) + best_controls[i+1].get("y", 0)) / 2.0)) ** 2 +
                ((best_controls[i+1].get("y", 0) - best_controls[i].get("y", 0)) * 111320) ** 2
            )
            for i in range(len(best_controls) - 1)
        ) if len(best_controls) >= 2 else 0.0
        _distance_ratio = round(_actual_len / target_length_m, 3)

        _inner_controls = best_controls[1:-1] if len(best_controls) > 2 else []
        _forbidden_count = 0
        if heatmap_cache is not None and _inner_controls:
            _forbidden_count = sum(
                1 for c in _inner_controls
                if heatmap_cache.is_forbidden(
                    c.get("x", 0) if isinstance(c, dict) else getattr(c, "x", 0),
                    c.get("y", 0) if isinstance(c, dict) else getattr(c, "y", 0),
                )
            )
        _forbidden_fraction = _forbidden_count / len(_inner_controls) if _inner_controls else 0.0

        # Maillon 2 : test géométrique _is_in_forbidden_zone() sur le circuit final
        _oob_hits = 0
        _ga_diag = getattr(generator, "_last_ga", None)
        if _ga_diag is not None and oob_polygons and _inner_controls:
            def _get_lng(c):
                return c.get("lng", c.get("x", 0)) if isinstance(c, dict) else getattr(c, "lng", getattr(c, "x", 0))
            def _get_lat(c):
                return c.get("lat", c.get("y", 0)) if isinstance(c, dict) else getattr(c, "lat", getattr(c, "y", 0))
            _oob_hits = sum(
                1 for c in _inner_controls
                if _ga_diag._is_in_forbidden_zone(_get_lng(c), _get_lat(c), oob_polygons)
            )
        print(
            f"[forbidden-debug] inner={len(_inner_controls)} "
            f"mask={_forbidden_count} fraction={_forbidden_fraction:.2f} "
            f"| oob_polygons={len(oob_polygons)} oob_hits={_oob_hits}",
            flush=True,
        )
        if _forbidden_fraction >= 0.9:
            # Avertissement (pas d'erreur) — forbidden_mask trop agressive sur carte urbaine
            _generation_warning = (
                f"Avertissement : {_forbidden_count}/{len(_inner_controls)} postes en zone potentiellement interdite "
                f"(espaces verts/eau). Circuit généré mais à vérifier."
            )
        elif _distance_ratio < 0.70:
            _generation_warning = (
                f"Distance partielle : {_actual_len:.0f}m générés sur {target_length_m:.0f}m "
                f"demandés ({_distance_ratio*100:.0f}%). "
                f"Zone géographique probablement insuffisante pour cette catégorie."
            )
            print(f"{_tag} [WARN] {_generation_warning}", flush=True)
    # ────────────────────────────────────────────────────────────────────────────

    best_latlng = _to_latlng(best_controls)

    # ── Mode compétition : snapping sur les postes des circuits existants ──────
    def _haversine_m(lat1, lng1, lat2, lng2):
        R = 6371000
        dlat = math.radians(lat2 - lat1)
        dlng = math.radians(lng2 - lng1)
        a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng/2)**2
        return R * 2 * math.asin(math.sqrt(a))

    SNAP_THRESHOLD_M = 15
    _snap_bbox = _normalize_bbox(bounding_box) if bounding_box else {}
    n_reused = 0
    if existing_controls:
        for ctrl in best_latlng:
            if ctrl.get("type") in ("start", "finish"):
                continue
            for ex in existing_controls:
                d = _haversine_m(ctrl["lat"], ctrl["lng"], ex.get("lat", 0), ex.get("lng", 0))
                if d <= SNAP_THRESHOLD_M:
                    _nlng, _nlat = ex.get("lng", 0), ex.get("lat", 0)
                    # Micro-guardrail : revert si hors bbox ou en zone interdite
                    _in_bbox = (
                        _snap_bbox.get("min_x", -180) <= _nlng <= _snap_bbox.get("max_x", 180) and
                        _snap_bbox.get("min_y", -90) <= _nlat <= _snap_bbox.get("max_y", 90)
                    )
                    _forbidden = False
                    if heatmap_cache is not None:
                        try:
                            _forbidden = heatmap_cache.is_forbidden(_nlng, _nlat)
                        except Exception:
                            pass
                    if not _in_bbox or _forbidden:
                        print(f"{_tag} snap revert ({_nlng:.5f},{_nlat:.5f}) in_bbox={_in_bbox} forbidden={_forbidden}", flush=True)
                        break  # position invalide → pas de snap
                    ctrl["lat"] = _nlat
                    ctrl["lng"] = _nlng
                    ctrl["reused"] = True
                    ctrl["reused_from"] = ex.get("circuitName", "")
                    n_reused += 1
                    break
        if n_reused:
            dialogue.append({"role": "system", "step": 1,
                             "message": f"Mode compétition : {n_reused} poste(s) réutilisé(s) depuis circuits existants"})

    total_dist_m = sum(
        __import__("math").hypot(
            (best_latlng[i + 1]["lng"] - best_latlng[i]["lng"]) * 111320 * math.cos(math.radians(best_latlng[i]["lat"])),
            (best_latlng[i + 1]["lat"] - best_latlng[i]["lat"]) * 110540
        )
        for i in range(len(best_latlng) - 1)
    ) if len(best_latlng) > 1 else 0

    if len(best_latlng) >= 3:
        _gaw_inner = best_latlng[1:-1]
        _gaw_lngs = [c["lng"] for c in _gaw_inner]
        _gaw_lats = [c["lat"] for c in _gaw_inner]
        _gaw_mean_lat = sum(_gaw_lats) / len(_gaw_lats)
        _gaw_cos = math.cos(math.radians(_gaw_mean_lat))
        _gaw_mean_lng = sum(_gaw_lngs) / len(_gaw_lngs)
        _gaw_std_x_m = math.sqrt(sum((x - _gaw_mean_lng)**2 for x in _gaw_lngs) / len(_gaw_lngs)) * 111111 * _gaw_cos
        _gaw_std_y_m = math.sqrt(sum((y - _gaw_mean_lat)**2 for y in _gaw_lats) / len(_gaw_lats)) * 111111
        print(
            f"[ga-winner] controls={len(best_latlng)} dist={total_dist_m:.0f}m "
            f"std=({_gaw_std_x_m:.0f}m,{_gaw_std_y_m:.0f}m)",
            flush=True,
        )

    _ga_for_comp = getattr(generator, "_last_ga", None)
    if _ga_for_comp is not None and gen_result:
        _pop_comps: list = []
        for _rank, _gr in enumerate(gen_result[:min(5, len(gen_result))]):
            try:
                _gc_ctrl = [(c["x"], c["y"]) for c in _gr.controls]
                _comp = _ga_for_comp.fitness_components(_gc_ctrl)
                _pop_comps.append(_comp)
                print(
                    f"[ga-components] rank={_rank} total={_gr.score:.1f} "
                    f"terrain={_comp['terrain']:.0f} sprint_leg={_comp['sprint_leg']:.0f} "
                    f"length={_comp['length']:.0f} coverage={_comp['coverage']:.0f} "
                    f"cluster={_comp.get('cluster', 0):.0f} "
                    f"td={_comp['td']:.0f} equity={_comp['equity']:.0f} "
                    f"alternation={_comp['alternation']:.0f} variety={_comp['variety']:.0f}",
                    flush=True,
                )
            except Exception as _gce:
                print(f"[ga-components] ERR rank={_rank}: {_gce}", flush=True)
        # [ga-pop] : range de chaque composante sur le top-N — révèle quels termes discriminent réellement
        if len(_pop_comps) >= 2:
            _keys = ["terrain", "sprint_leg", "length", "coverage", "cluster", "equity", "alternation"]
            _range_parts = []
            for _k in _keys:
                _vals = [c.get(_k, 0) for c in _pop_comps]
                _range_parts.append(f"{_k}=[{min(_vals):.0f}..{max(_vals):.0f}]")
            print(f"[ga-pop] n={len(_pop_comps)} " + " ".join(_range_parts), flush=True)

    dialogue.append({
        "role": "traceur",
        "step": 1,
        "message": f"Circuit initial généré : {len(best_latlng)} postes, ~{total_dist_m:.0f}m"
    })

    # ── Boucle traceur ↔ contrôleur ───────────────────────────────────────────
    controleur = ControleurSprint(circuit_type="sprint")
    current_controls = best_latlng
    final_report = None
    _prev_error_count = None
    _stagnation_streak = 0

    for iteration in range(1, max_iterations + 1):
        _ctrl_n_before = len(current_controls)
        print(f"{_tag} {_time.time()-_t0:.1f}s [...] controleur iter {iteration}/{max_iterations}...", flush=True)
        report = controleur.validate(
            current_controls,
            oob_polygons=oob_polygons,
            circuit_config={"category": category},
            route_analyzer=route_analyzer,
        )
        final_report = report

        # Message contrôleur
        if report.error_count == 0 and report.warning_count == 0:
            dialogue.append({
                "role": "controleur",
                "step": iteration,
                "message": f"✅ Aucune issue — Score {report.global_score:.0f}/100. Circuit conforme IOF + FFCO."
            })
            print(
                f"[controller-debug] iter={iteration} VALID "
                f"errors=0 warnings=0 infos={report.info_count} score={report.global_score:.1f}",
                flush=True,
            )
            break
        else:
            error_codes = " | ".join(
                f"❌ {i.code} P{i.control_index + 1}" for i in report.issues if i.severity == "ERROR"
            )
            warn_codes = " | ".join(
                f"⚠️ {i.code} P{i.control_index + 1}" for i in report.issues if i.severity == "WARNING"
            )
            msg_parts = []
            if error_codes:
                msg_parts.append(error_codes)
            if warn_codes:
                msg_parts.append(warn_codes)
            dialogue.append({
                "role": "controleur",
                "step": iteration,
                "message": f"Score {report.global_score:.0f}/100 — {' | '.join(msg_parts)}"
            })

        # Détecter l'oscillation C01 : si error_count stagne 3 itérations, inutile de continuer
        if report.error_count > 0:
            if report.error_count == _prev_error_count:
                _stagnation_streak += 1
            else:
                _stagnation_streak = 0
            _prev_error_count = report.error_count
            if _stagnation_streak >= 3:
                print(
                    f"[controller-debug] iter={iteration} STAGNANT errors={report.error_count} "
                    f"streak={_stagnation_streak} — arrêt anticipé",
                    flush=True,
                )
                break

        # Arrêter si plus d'erreurs (warnings tolérés)
        if report.error_count == 0:
            _warn_codes = [i.code for i in report.issues if i.severity == "WARNING"]
            _warn_dist = {}
            for _wc in _warn_codes:
                _warn_dist[_wc] = _warn_dist.get(_wc, 0) + 1
            print(
                f"[controller-debug] iter={iteration} VALID "
                f"errors=0 warnings={report.warning_count} infos={report.info_count} score={report.global_score:.1f} "
                f"warn_codes={_warn_dist}",
                flush=True,
            )
            break

        # Appliquer les corrections
        corrected, corr_messages = apply_corrections(
            current_controls,
            report.issues,
            candidate_points,
            oob_polygons=oob_polygons,
            bounding_box=bounding_box,
        )

        _ctrl_n_after = len(corrected)
        _err_codes = [i.code for i in report.issues if i.severity == "ERROR"]
        print(
            f"[controller-debug] iter={iteration} "
            f"controls_before={_ctrl_n_before} controls_after={_ctrl_n_after} "
            f"removed={_ctrl_n_before - _ctrl_n_after} "
            f"errors={_err_codes} warnings={report.warning_count}",
            flush=True,
        )

        if corr_messages:
            dialogue.append({
                "role": "traceur",
                "step": iteration,
                "message": " | ".join(corr_messages)
            })
        else:
            # Aucune correction possible — arrêter pour éviter une boucle infinie
            dialogue.append({
                "role": "traceur",
                "step": iteration,
                "message": "Aucune correction automatique disponible — circuit retourné en l'état."
            })
            break

        current_controls = corrected

    # ── Clip de sécurité bbox ──────────────────────────────────────────────────
    # Supprime tout poste (hors start/finish) qui serait sorti de la bbox après corrections
    if bounding_box:
        _mn_x = bounding_box.get("min_x", -180)
        _mx_x = bounding_box.get("max_x", 180)
        _mn_y = bounding_box.get("min_y", -90)
        _mx_y = bounding_box.get("max_y", 90)
        _margin = 0.001  # ~100m de tolérance
        filtered = []
        for ctrl in current_controls:
            if ctrl.get("type") in ("start", "finish"):
                filtered.append(ctrl)
            elif (_mn_x - _margin <= ctrl["lng"] <= _mx_x + _margin and
                  _mn_y - _margin <= ctrl["lat"] <= _mx_y + _margin):
                filtered.append(ctrl)
        if len(filtered) < len(current_controls):
            n_removed = len(current_controls) - len(filtered)
            dialogue.append({
                "role": "system", "step": 99,
                "message": f"Clip bbox : {n_removed} poste(s) hors-carte supprimé(s)."
            })
            current_controls = filtered

        # Sécurité : si le clip a trop vidé les postes intérieurs, restaurer le circuit initial
        _inner_after_clip = [c for c in current_controls if c.get("type") not in ("start", "finish")]
        _inner_original = [c for c in best_latlng if c.get("type") not in ("start", "finish")] if best_latlng else []
        _min_inner = max(3, len(_inner_original) // 2)
        if best_latlng and len(_inner_after_clip) < _min_inner:
            current_controls = best_latlng
            dialogue.append({
                "role": "system", "step": 99,
                "message": f"Clip bbox : {len(_inner_after_clip)}/{len(_inner_original)} postes conservés — circuit initial restauré (qualité dégradée)."
            })

    # ── Retour sur les emplacements réels de la carte (registre v2) ──────────
    _sites = site_points(body)
    _chosen = [tuple(p[:2]) for p in (start_position, end_position_sprint) if p]
    _on_sites, _n_projected, _n_removed = project_controls(
        _to_xy(current_controls), _sites, "sprint", keep=_chosen,
    )
    if _n_projected or _n_removed:
        current_controls = _to_latlng(_on_sites)
        if target_length_m > 0:
            _distance_ratio = round(straight_length_m(_on_sites) / target_length_m, 3)
        dialogue.append({
            "role": "system", "step": 99,
            "message": f"Emplacements de la carte : {_n_projected} poste(s) déplacé(s), {_n_removed} retiré(s)."
        })
        final_report = controleur.validate(
            current_controls, oob_polygons=oob_polygons,
            circuit_config={"category": category}, route_analyzer=route_analyzer,
        )

    # ── Navigation quality (post-corrections, sur circuit final) ─────────────
    # Calcul nav_scores une seule fois sur le circuit final — utilise la même GA
    # avec son KDTree ISOM déjà initialisé. Neutre (vide) si KDTree absent.
    _nav_quality: list = []
    _nav_summary: dict = {}
    _final_nav_scores: list = []
    _ga = getattr(generator, "_last_ga", None)
    if _ga is not None and _ga._ocad_tree is not None:
        _final_xy = [(c["lng"], c["lat"]) for c in current_controls]
        _final_nav_scores = _ga.compute_nav_scores(_final_xy)
        _td_key = f"TD{technical_level}" if not str(technical_level).startswith("TD") else technical_level
        for _i, _ns in enumerate(_final_nav_scores):
            _as = _ns.get("attack")
            _cs = _ns.get("catch")
            _hs = _ns.get("handrail")
            _active = [s for s in [_as, _cs, _hs] if s is not None]
            _nav_score = round(sum(_active) / len(_active), 2) if _active else None
            _nav_quality.append({
                "from_idx": _i,
                "to_idx": _i + 1,
                "attack_score": round(_as, 2) if _as is not None else None,
                "catch_score": round(_cs, 2) if _cs is not None else None,
                "handrail_score": round(_hs, 2) if _hs is not None else None,
                "nav_score": _nav_score,
            })
        _att_vals = [n.get("attack") for n in _final_nav_scores if n.get("attack") is not None]
        _cat_vals = [n.get("catch") for n in _final_nav_scores if n.get("catch") is not None]
        _hr_vals  = [n.get("handrail") for n in _final_nav_scores if n.get("handrail") is not None]
        _nav_summary = {
            "mean_attack":   round(sum(_att_vals) / len(_att_vals), 2) if _att_vals else None,
            "mean_catch":    round(sum(_cat_vals) / len(_cat_vals), 2) if _cat_vals else None,
            "mean_handrail": round(sum(_hr_vals) / len(_hr_vals), 2) if _hr_vals else None,
            "td_level": _td_key,
        }
        # Passer nav_scores au dernier rapport contrôleur pour C14/C15
        # + td1_path_distances pour C17 (TD1 uniquement, calcul léger sur KDTree)
        _td1_path_dist = _ga.compute_td1_path_distances(_final_xy) if hasattr(_ga, "compute_td1_path_distances") else {}
        _circuit_cfg = {"category": category, "nav_scores": _final_nav_scores, "td_level": _td_key}
        if _td1_path_dist:
            _circuit_cfg["td1_path_distances"] = _td1_path_dist
        if final_report is not None:
            _loop_score = final_report.global_score
            _final_report_with_nav = controleur.validate(
                current_controls,
                oob_polygons=oob_polygons,
                circuit_config=_circuit_cfg,
                route_analyzer=route_analyzer,
            )
            _final_report_with_nav.global_score = _loop_score
            final_report = _final_report_with_nav

    # ── Profiling parcours ────────────────────────────────────────────────────
    _course_profile_dict: dict = {}
    _map_profile_dict: dict = {}
    _exploitation_profile_dict: dict = {}
    try:
        import dataclasses as _prof_dc
        import numpy as _prof_np
        from src.services.generation.profiling import (
            compute_course_profile as _ccp,
            compute_map_profile as _cmp,
            compute_exploitation_profile as _cep,
        )
        _bb = bounding_box
        _bbox_t = (_bb.get("min_x", 0.0), _bb.get("min_y", 0.0), _bb.get("max_x", 0.0), _bb.get("max_y", 0.0))
        _ctrl_t = [(c["lng"], c["lat"]) for c in current_controls]
        if _ga is not None:
            _legs_m_prof = _ga._leg_distances_m(_ctrl_t)
        else:
            _lng = _prof_np.array([c[0] for c in _ctrl_t])
            _lat = _prof_np.array([c[1] for c in _ctrl_t])
            _R = 6_371_000.0
            _dlat = _prof_np.radians(_lat[1:] - _lat[:-1])
            _dlng = _prof_np.radians(_lng[1:] - _lng[:-1])
            _a = _prof_np.sin(_dlat/2)**2 + _prof_np.cos(_prof_np.radians(_lat[:-1]))*_prof_np.cos(_prof_np.radians(_lat[1:]))*_prof_np.sin(_dlng/2)**2
            _legs_m_prof = _R * 2.0 * _prof_np.arctan2(_prof_np.sqrt(_a), _prof_np.sqrt(1.0 - _a))
        _mp = _cmp(
            _bbox_t,
            heatmap_cache=heatmap_cache,
            elevation_cache=_elevation_cache,
            route_analyzer=route_analyzer,
            candidate_points=candidate_points,
            ocad_line_segments=ocad_line_segments_sprint,
        )
        _cp = _ccp(
            _ctrl_t, _legs_m_prof, _bbox_t,
            heatmap_cache=heatmap_cache,
            elevation_cache=_elevation_cache,
            route_analyzer=route_analyzer,
        )
        _ep = _cep(_cp, _mp, _ctrl_t, _legs_m_prof, elevation_cache=_elevation_cache)
        _course_profile_dict = _prof_dc.asdict(_cp)
        _map_profile_dict = _prof_dc.asdict(_mp)
        _exploitation_profile_dict = _prof_dc.asdict(_ep)
    except Exception as _prof_err:
        print(f"{_tag} WARN profiling: {_prof_err}", flush=True)

    # ── Diversification — 3 circuits aux profils distincts ───────────────────
    _circuits_array: list = []
    if gen_result and len(gen_result) >= 2 and _map_profile_dict:
        try:
            from src.services.generation.profiling import select_diverse_circuits as _sdc
            import dataclasses as _div_dc
            _cands = gen_result[:10]
            _pool: list = []
            for _circ in _cands:
                _ct_i = [(c["x"], c["y"]) for c in _circ.controls]
                if _ga is not None:
                    _lm_i = _ga._leg_distances_m(_ct_i)
                else:
                    _lng_i = _prof_np.array([c[0] for c in _ct_i])
                    _lat_i = _prof_np.array([c[1] for c in _ct_i])
                    _dlat_i = _prof_np.radians(_lat_i[1:] - _lat_i[:-1])
                    _dlng_i = _prof_np.radians(_lng_i[1:] - _lng_i[:-1])
                    _a_i = (_prof_np.sin(_dlat_i/2)**2
                            + _prof_np.cos(_prof_np.radians(_lat_i[:-1]))
                            * _prof_np.cos(_prof_np.radians(_lat_i[1:]))
                            * _prof_np.sin(_dlng_i/2)**2)
                    _lm_i = 6_371_000.0 * 2.0 * _prof_np.arctan2(_prof_np.sqrt(_a_i), _prof_np.sqrt(1.0 - _a_i))
                _cp_i = _ccp(
                    _ct_i, _lm_i, _bbox_t,
                    heatmap_cache=heatmap_cache,
                    elevation_cache=_elevation_cache,
                )
                _ep_i = _cep(_cp_i, _mp, _ct_i, _lm_i, elevation_cache=_elevation_cache)
                _pool.append((_circ, _cp_i, _ep_i))

            _diverse = _sdc([(_c, _cp_) for _c, _cp_, _ in _pool], n_select=3)
            for _dc_circ, _dc_cp in _diverse:
                _dc_ep = next(ep_ for c_, cp_, ep_ in _pool if c_ is _dc_circ)
                _dc_controls, _, _ = project_controls(_dc_circ.controls, _sites, "sprint", keep=_chosen)
                _circuits_array.append({
                    "controls": [{"x": c["x"], "y": c["y"], "type": c.get("type", "control"), "order": c.get("order", i)} for i, c in enumerate(_dc_controls)],
                    "score": round(float(getattr(_dc_circ, "score", 0.0)), 3),
                    "fitness": round(float(getattr(_dc_circ, "fitness", 0.0)), 3),
                    "course_profile": _div_dc.asdict(_dc_cp),
                    "exploitation_profile": _div_dc.asdict(_dc_ep),
                    "label": getattr(_dc_circ, "label", []),
                    "profile_title": getattr(_dc_circ, "profile_title", ""),
                    "scenario": getattr(_dc_circ, "scenario", "standard"),
                })
                try:
                    import math as _math_dbg, numpy as _np_dbg
                    _dbg_ctrls = [(c["x"], c["y"]) for c in _dc_circ.controls]
                    _dbg_inner = _dbg_ctrls[1:-1]
                    _dbg_ncross = _ga._count_leg_crossings(_dbg_ctrls) if _ga else 0
                    _W_CROSS = 2.0
                    _cross_contrib = _dbg_ncross * _W_CROSS

                    if _dbg_inner and heatmap_cache is not None:
                        _dbg_ai_vals = [heatmap_cache.query(p[0], p[1]) for p in _dbg_inner]
                        _dbg_ai_mean = sum(_dbg_ai_vals) / len(_dbg_ai_vals)
                        _W_AI = 15.0 if getattr(heatmap_cache, 'is_flat_signal', False) else 30.0
                        _ai_contrib = _W_AI * _dbg_ai_mean
                    else:
                        _dbg_ai_mean = _ai_contrib = 0.0
                        _W_AI = 0.0

                    # Terme B : pénalité distance — le plus dominant (W_DIST=40)
                    from src.services.generation.geo_utils import m_per_deg_lng as _m_per_deg_lng_dbg
                    _dbg_legs_m = [
                        _math_dbg.sqrt(
                            ((_dbg_ctrls[i+1][0]-_dbg_ctrls[i][0])
                             * _m_per_deg_lng_dbg((_dbg_ctrls[i][1]+_dbg_ctrls[i+1][1])/2.0))**2 +
                            ((_dbg_ctrls[i+1][1]-_dbg_ctrls[i][1])*111320)**2
                        )
                        for i in range(len(_dbg_ctrls)-1)
                    ]
                    _dbg_total_m = sum(_dbg_legs_m)
                    _dbg_ratio = _dbg_total_m / max(float(target_length_m), 1)
                    _dist_contrib = 40.0 * abs(1.0 - _dbg_ratio)

                    if len(_dbg_inner) >= 2:
                        _bw = max(_bbox_t[2] - _bbox_t[0], 1e-9)
                        _bh = max(_bbox_t[3] - _bbox_t[1], 1e-9)
                        _dbg_spread = (
                            float(_np_dbg.std([p[0] for p in _dbg_inner])) / _bw
                            + float(_np_dbg.std([p[1] for p in _dbg_inner])) / _bh
                        ) / 2
                    else:
                        _dbg_spread = 0.0

                    _dbg_bbox_d = {"min_x": _bbox_t[0], "min_y": _bbox_t[1], "max_x": _bbox_t[2], "max_y": _bbox_t[3]}
                    _dbg_shape_raw = _ga._compute_shape_score(_dbg_ctrls, _dbg_bbox_d, heatmap_cache) if _ga else 0.0
                    _W_SHAPE = 15.0
                    _shape_contrib = _W_SHAPE * _dbg_shape_raw

                    print(
                        f"[fitness-debug] score={_dc_circ.score:.1f} dist={_dbg_total_m:.0f}m "
                        f"| A(ai)={_ai_contrib:.1f} "
                        f"| B(dist)=-{_dist_contrib:.1f} "
                        f"| H(shape)={_shape_contrib:.1f} "
                        f"| cross=-{_cross_contrib:.1f} "
                        f"| geo_spread={_dbg_spread:.3f} "
                        f"| label={getattr(_dc_circ, 'label', [])!r}",
                        flush=True,
                    )
                    _cos_lat = _math_dbg.cos(_math_dbg.radians((_bbox_t[1] + _bbox_t[3]) / 2))
                    _bbox_w_m = int(max(_bbox_t[2] - _bbox_t[0], 1e-9) * 111111 * _cos_lat)
                    _bbox_h_m = int(max(_bbox_t[3] - _bbox_t[1], 1e-9) * 111111)
                    _std_x_m = int(float(_np_dbg.std([p[0] for p in _dbg_inner])) * 111111 * _cos_lat) if len(_dbg_inner) >= 2 else 0
                    _std_y_m = int(float(_np_dbg.std([p[1] for p in _dbg_inner])) * 111111) if len(_dbg_inner) >= 2 else 0
                    print(
                        f"[coverage-debug] bbox={_bbox_w_m}m x {_bbox_h_m}m "
                        f"std=({_std_x_m}m,{_std_y_m}m) geo_spread={_dbg_spread:.3f}",
                        flush=True,
                    )
                except Exception as _dbg_err:
                    print(f"[fitness-debug] ERR {_dbg_err}", flush=True)
        except Exception as _div_err:
            print(f"{_tag} WARN diversification: {_div_err}", flush=True)

    # ── Résultat ─────────────────────────────────────────────────────────────
    final_report_dict = controleur.to_dict(final_report) if final_report else {}
    final_report_dict["iterations_used"] = len([d for d in dialogue if d["role"] == "traceur"])

    _fc_inner = [c for c in current_controls if c.get("type") not in ("start", "finish")]
    _fc_start = next((c for c in current_controls if c.get("type") == "start"), None)
    _fc_finish = next((c for c in current_controls if c.get("type") == "finish"), None)
    _fc_dist = sum(
        math.sqrt(
            ((current_controls[i + 1]["lng"] - current_controls[i]["lng"]) * 111320 * math.cos(math.radians(current_controls[i]["lat"]))) ** 2
            + ((current_controls[i + 1]["lat"] - current_controls[i]["lat"]) * 110540) ** 2
        )
        for i in range(len(current_controls) - 1)
    ) if len(current_controls) > 1 else 0
    _fc_s = f"({_fc_start['lat']:.5f},{_fc_start['lng']:.5f})" if _fc_start else "None"
    _fc_f = f"({_fc_finish['lat']:.5f},{_fc_finish['lng']:.5f})" if _fc_finish else "None"
    print(
        f"[final-circuit] controls={len(current_controls)} inner={len(_fc_inner)} "
        f"distance={_fc_dist:.0f}m start={_fc_s} finish={_fc_f}",
        flush=True,
    )
    print(f"{_tag} {_time.time()-_t0:.1f}s [OK] DONE is_valid={final_report.is_valid if final_report else False} score={final_report.global_score if final_report else 0:.3f}", flush=True)
    _sprint_tasks[task_id] = {
        "status": "completed",
        "result": {
            "controls": _to_xy(current_controls),
            "controleur_report": final_report_dict,
            "dialogue": dialogue,
            "iterations": final_report_dict.get("iterations_used", 0),
            "is_valid": final_report.is_valid if final_report else False,
            "score": final_report.global_score if final_report else 0,
            "leg_route_choices": gen_result[0].leg_route_choices if gen_result else [],
            "navigation_quality": _nav_quality,
            "nav_summary": _nav_summary,
            "warning": _generation_warning,
            "n_projected": _n_projected,
            "n_removed": _n_removed,
            "distance_ratio": _distance_ratio,
            "course_profile": _course_profile_dict,
            "map_profile": _map_profile_dict,
            "exploitation_profile": _exploitation_profile_dict,
            "circuits": _circuits_array,
        },
        "_ga": getattr(generator, "_last_ga", None),         # pour endpoint nav-context
        "_route_analyzer": route_analyzer,                   # pour fallback sans KDTree
    }


def _run_sprint_task(task_id: str, body: dict) -> None:
    """Wrapper try/except pour _sprint_impl — exécuté dans ThreadPoolExecutor."""
    try:
        result = _sprint_impl(task_id, body)
        if isinstance(result, dict) and result.get("error"):
            _sprint_tasks[task_id] = {"status": "error", "result": result}
        elif _sprint_tasks.get(task_id, {}).get("status") == "processing":
            _sprint_tasks[task_id] = {
                "status": "error",
                "result": {"error": "Fin de traitement sans résultat.", "dialogue": []},
            }
    except Exception as _exc:
        _sprint_tasks[task_id] = {
            "status": "error",
            "result": {"error": str(_exc), "dialogue": []}
        }


@app.post(
    "/api/v1/generation/generate-sprint",
    status_code=202,
    summary="Génération sprint (asynchrone) — retourne task_id immédiatement",
)
def generate_sprint_with_validation(body: dict = Body(...)):
    """Lance le pipeline sprint en arrière-plan et retourne un task_id."""
    capture_request("sprint", body)
    task_id = str(uuid.uuid4())
    _sprint_tasks[task_id] = {"status": "processing", "result": None}
    _cleanup_sprint_tasks()
    _sprint_executor.submit(_run_sprint_task, task_id, body)
    return {"task_id": task_id, "status": "processing"}


@app.get(
    "/api/v1/generation/sprint-status/{task_id}",
    summary="Statut d'une tâche sprint asynchrone",
)
def get_sprint_status(task_id: str):
    """Retourne processing / completed / error. Inclut le résultat quand completed."""
    task = _sprint_tasks.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task["status"] == "processing":
        return {"task_id": task_id, "status": "processing"}
    _result = task.get("result") or {}
    return {"task_id": task_id, "status": task["status"], **_result}


# ── Étape 10f — Itinéraires entre deux postes ──────────────────────────────

@app.post(
    "/api/v1/terrain/routes-between",
    summary="Itinéraires OSM entre deux postes (Yen's k-shortest)",
    description="Retourne les k meilleures routes OSM entre deux postes, avec distances et score de diversité.",
)
def routes_between_controls(body: dict = Body(...)):
    """
    Body: { from: {lat, lng}, to: {lat, lng}, bbox: {min_x, min_y, max_x, max_y}, k: 3 }
    Retourne: { routes: [{rank, distance_m, waypoints}], diversity_score, is_dogleg }
    """
    from src.services.optimization.route_analyzer import RouteAnalyzer as _RouteAnalyzer

    pt_from = body.get("from", {})
    pt_to = body.get("to", {})
    bbox = body.get("bbox", {})
    k = int(body.get("k", 3))

    lat_f, lng_f = float(pt_from["lat"]), float(pt_from["lng"])
    lat_t, lng_t = float(pt_to["lat"]), float(pt_to["lng"])

    # Construire la bbox autour des 2 postes avec marge 500m (~0.0045°)
    margin = 0.006
    computed_bbox = {
        "min_x": min(lng_f, lng_t) - margin,
        "min_y": min(lat_f, lat_t) - margin,
        "max_x": max(lng_f, lng_t) + margin,
        "max_y": max(lat_f, lat_t) + margin,
    }
    effective_bbox = bbox if bbox else computed_bbox

    # Fetch OSM
    sprint_data = extract_sprint_features(effective_bbox)
    highway_ways = sprint_data.get("highway_ways", [])

    if not highway_ways:
        return {"routes": [], "diversity_score": 0.0, "is_dogleg": False, "error": "Aucune rue OSM dans la bbox"}

    ra = _RouteAnalyzer(highway_ways)

    # k meilleures routes
    raw_routes = ra.get_k_routes(lng_f, lat_f, lng_t, lat_t, k=k)
    routes = []
    for i, path in enumerate(raw_routes):
        dist = ra.route_length_m(path)
        routes.append({
            "rank": i + 1,
            "distance_m": round(dist, 1),
            "waypoints": [[node[0], node[1]] for node in path],  # [lng, lat]
        })

    # Diversity + dogleg
    diversity = ra.route_diversity_score(lng_f, lat_f, lng_t, lat_t, k=k)
    c_from = {"lat": lat_f, "lng": lng_f}
    c_to = {"lat": lat_t, "lng": lng_t}

    return {
        "routes": routes,
        "diversity_score": round(diversity, 3),
        "is_dogleg": False,  # dogleg only meaningful for 3 consecutive controls
    }


# =============================================
# Nav Context — highlight visuel par jambe
# =============================================

@app.post(
    "/api/v1/generation/nav-context",
    summary="Contexte de navigation pour un leg (point d'attaque, arrêt, main courante, route, décisions)",
)
def get_nav_context(body: dict = Body(...)):
    """
    Body: {
      task_id: str | null,   # ID du sprint généré (pour réutiliser le GA + RouteAnalyzer)
      from: {lat, lng},
      to: {lat, lng},
      bbox: {min_x, min_y, max_x, max_y}  # optionnel — pour construire RouteAnalyzer à la volée
    }
    """
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as _FuturesTimeout
    from src.services.optimization.route_analyzer import RouteAnalyzer as _RouteAnalyzer

    pt_from = body.get("from", {})
    pt_to = body.get("to", {})
    task_id = body.get("task_id")

    from_lng, from_lat = float(pt_from.get("lng", 0)), float(pt_from.get("lat", 0))
    to_lng, to_lat = float(pt_to.get("lng", 0)), float(pt_to.get("lat", 0))

    # ── Récupérer GA + RouteAnalyzer depuis la tâche sprint ──────────────────
    _ga = None
    _ra = None
    if task_id and task_id in _sprint_tasks:
        task = _sprint_tasks[task_id]
        _ga = task.get("_ga")
        _ra = task.get("_route_analyzer")

    # ── Fallback : construire un RouteAnalyzer depuis OSM si absent ───────────
    if _ra is None:
        bbox = body.get("bbox", {})
        if not bbox:
            margin = 0.006
            bbox = {
                "min_x": min(from_lng, to_lng) - margin,
                "min_y": min(from_lat, to_lat) - margin,
                "max_x": max(from_lng, to_lng) + margin,
                "max_y": max(from_lat, to_lat) + margin,
            }
        try:
            _osm = extract_sprint_features(bbox)
            _hw = _osm.get("highway_ways", [])
            if _hw:
                _ra = _RouteAnalyzer(_hw)
        except Exception:
            pass

    # ── Calcul avec timeout 8s ────────────────────────────────────────────────
    def _compute():
        if _ga is not None:
            if _ga._route_analyzer is None and _ra is not None:
                _ga._route_analyzer = _ra
            return _ga.compute_nav_context(from_lng, from_lat, to_lng, to_lat)

        ctx = {
            "attack_point": None,
            "catching_feature": None,
            "handrail_samples": [],
            "optimal_route": [],
            "decision_points": [],
            "credible_routes": None,
        }
        if _ra is not None:
            try:
                path = _ra.find_optimal_route(from_lng, from_lat, to_lng, to_lat)
                if path:
                    ctx["optimal_route"] = [{"lng": n[0], "lat": n[1]} for n in path]
                ctx["decision_points"] = _ra.get_decision_point_coords(
                    from_lng, from_lat, to_lng, to_lat
                )
                div = _ra.route_diversity_info(from_lng, from_lat, to_lng, to_lat)
                ctx["credible_routes"] = div.get("credible_routes")
            except Exception:
                pass
        return ctx

    with ThreadPoolExecutor(max_workers=1) as _pool:
        try:
            return _pool.submit(_compute).result(timeout=8.0)
        except _FuturesTimeout:
            raise HTTPException(status_code=408, detail="nav-context: timeout")


# =============================================
# Mode Compétition — Save / Load
# =============================================

@app.get(
    "/api/v1/competition/",
    summary="Liste toutes les compétitions sauvegardées",
)
def list_competitions(db: Session = Depends(get_db)):
    """Retourne id, name, created_at pour chaque compétition."""
    rows = db.query(Competition).order_by(Competition.created_at.desc()).all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "updated_at": c.updated_at.isoformat() if c.updated_at else None,
        }
        for c in rows
    ]


@app.post(
    "/api/v1/competition/save",
    summary="Sauvegarde ou met à jour une compétition",
)
def save_competition(body: dict = Body(...), db: Session = Depends(get_db)):
    """
    Body: { id?: string, name: string, data: { circuits, activeCircuitId, ocadMapId, ocadBounds } }
    Crée si id absent, met à jour sinon. Retourne { id }.
    """
    from datetime import datetime as _dt

    comp_id = body.get("id")
    name = body.get("name", "Compétition sans nom")
    data = body.get("data", {})

    if comp_id:
        comp = db.query(Competition).filter(Competition.id == comp_id).first()
        if comp:
            comp.name = name
            comp.data = data
            comp.updated_at = _dt.utcnow()
        else:
            comp = Competition(id=comp_id, name=name, data=data)
            db.add(comp)
    else:
        comp = Competition(name=name, data=data)
        db.add(comp)

    db.commit()
    db.refresh(comp)
    return {"id": comp.id}


@app.get(
    "/api/v1/competition/{competition_id}",
    summary="Charge une compétition sauvegardée",
)
def load_competition(competition_id: str, db: Session = Depends(get_db)):
    """Retourne la compétition complète (id, name, data)."""
    comp = db.query(Competition).filter(Competition.id == competition_id).first()
    if comp is None:
        raise HTTPException(status_code=404, detail="Compétition introuvable")
    return {
        "id": comp.id,
        "name": comp.name,
        "created_at": comp.created_at.isoformat() if comp.created_at else None,
        "updated_at": comp.updated_at.isoformat() if comp.updated_at else None,
        "data": comp.data,
    }


@app.delete(
    "/api/v1/competition/{competition_id}",
    status_code=204,
    summary="Supprime une compétition",
)
def delete_competition(competition_id: str, db: Session = Depends(get_db)):
    """Supprime la compétition et retourne 204."""
    comp = db.query(Competition).filter(Competition.id == competition_id).first()
    if comp is None:
        raise HTTPException(status_code=404, detail="Compétition introuvable")
    db.delete(comp)
    db.commit()
