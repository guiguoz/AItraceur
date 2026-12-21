"""
Pont v1 — traduit les données du registre de symboles vers le vocabulaire du moteur v1.
Hors du paquet aitraceur : connaît les codes internes du moteur v1.

GET /api/v2/maps/{map_id}/v1-inputs?mode=sprint|forest
"""

from __future__ import annotations

import math
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from api.v2 import storage
from aitraceur.mapmodel.package import load_map_package, to_wgs84
from aitraceur.symbols.classify import read_map
from aitraceur.symbols.roles import Passability

router = APIRouter()

# ---------------------------------------------------------------------------
# Table de traduction rôle de site → code v1 + attractiveness
# ---------------------------------------------------------------------------

_SITE_TO_V1: dict[str, tuple[int, float, str]] = {
    # (code_v1, attractiveness, description)
    "jonction":       (401, 0.70, "jonction de chemins"),
    "coude":          (404, 0.65, "coude de chemin"),
    "extremite":      (405, 0.60, "extrémité de chemin"),
    "ponctuel":       (301, 0.60, "ponctuel"),
    "petite_surface": (301, 0.60, "petite surface"),
    "coin":           (521, 0.50, "coin de bâtiment"),
}

# Rôles de famille → code v1 spécifique (via famille+site)
_FAMILY_SITE_TO_V1: dict[tuple[str, str | None], tuple[int, float, str]] = {
    ("relief", "ponctuel"):  (107, 1.00, "butte / dépression"),
    ("roche",  "ponctuel"):  (118, 1.00, "rocher"),
    ("eau",    "ponctuel"):  (209, 0.80, "fontaine / source"),
    ("ouvrage","coin"):      (516, 0.50, "coin de clôture ou mur"),
    ("ouvrage","extremite"): (516, 0.50, "extrémité de clôture"),
    ("batiment","coin"):     (521, 0.50, "coin de bâtiment"),
    ("vegetation","coin"):   (301, 0.60, "coin de végétation"),
    ("chemin","jonction"):   (401, 0.70, "jonction de chemins"),
    ("chemin","coude"):      (404, 0.65, "coude de chemin"),
    ("chemin","extremite"):  (405, 0.60, "extrémité de chemin"),
}

# Traduction ligne : famille → code v1
_LINE_CODE_BY_ROLE: dict[tuple[str, str | None], int] = {
    ("chemin", "V1"):   501,
    ("chemin", "V2"):   516,
    ("chemin", "V3"):   505,
    ("chemin", "V4"):   507,
    ("chemin", "V5"):   504,
    ("eau",    None):   305,
    ("vegetation", None): 215,
    ("relief", None):   101,
}

# Seuil de petite surface selon le mode (metres)
_SMALL_SURFACE_MAX_DIM = {"sprint": 30.0, "forest": 50.0}

# Seuil de fusion des candidats
_MERGE_DIST = {"sprint": 3.0, "forest": 10.0}


@router.get("/api/v2/maps/{map_id}/v1-inputs")
async def get_v1_inputs(
    map_id: str,
    mode: Literal["sprint", "forest"] = Query("sprint"),
) -> dict:
    """Génère les entrées WGS84 compatibles moteur v1."""
    if not storage.package_exists(map_id):
        raise HTTPException(status_code=404, detail=f"Carte inconnue : {map_id!r}")

    pkg_dict = storage.load_package(map_id)
    pkg = load_map_package(pkg_dict)

    if not pkg.georef.georeferenced:
        raise HTTPException(
            status_code=422,
            detail="La carte n'est pas géoréférencée : conversion WGS84 impossible."
        )

    forced = storage.load_forced_standard(map_id)
    overrides_raw = storage.load_overrides(map_id)
    overrides = {int(k): v for k, v in overrides_raw.items()}
    reading = read_map(pkg, forced_standard=forced, overrides=overrides)

    # Index sym_num → semantics (seulement les symboles classés)
    sem_by_sym: dict[int, object] = {
        sym_num: r.semantics
        for sym_num, r in reading.readings.items()
        if r.semantics is not None and r.status not in ("ignore",)
    }

    forbidden_zones: list[list[list[float]]] = []
    building_polygons: list[list[list[float]]] = []
    raw_candidates: list[dict] = []
    line_features: list[dict] = []
    chemin_line_geoms: list = []  # pour détection de jonctions sans sommet commun

    for obj in pkg.objects:
        sem = sem_by_sym.get(obj.sym_num) if obj.sym_num is not None else None
        if sem is None:
            continue

        # --- Surfaces ---
        if obj.kind == "A" and obj.geom is not None:
            if sem.passability in (Passability.FORBIDDEN, Passability.IMPASSABLE):
                if sem.family != "batiment":
                    rings = _polygon_to_rings_wgs84(obj.geom, pkg)
                    forbidden_zones.extend(rings)
                else:
                    rings = _polygon_to_rings_wgs84(obj.geom, pkg)
                    building_polygons.extend(rings)
                    # Coins des bâtiments → candidats
                    raw_candidates.extend(_building_corners(obj.geom, pkg, sem))
            elif sem.site == "petite_surface":
                max_dim = _SMALL_SURFACE_MAX_DIM[mode]
                if _surface_max_dim(obj.geom) <= max_dim:
                    ctr = obj.geom.centroid
                    if ctr and not ctr.is_empty:
                        pts = to_wgs84(pkg, [(ctr.x, ctr.y)])
                        lng, lat = pts[0]
                        raw_candidates.append({
                            "x": lng, "y": lat,
                            "isom": 301,
                            "attractiveness": 0.60,
                            "description": "petite surface",
                            "role": "petite_surface",
                        })

        # --- Lignes ---
        elif obj.kind == "L" and obj.geom is not None:
            if sem.passability in (Passability.FORBIDDEN, Passability.IMPASSABLE):
                # Pas de candidat sur une ligne infranchissable mais on peut avoir des coins
                if sem.site in ("coin", "extremite"):
                    raw_candidates.extend(_line_endpoints(obj.geom, pkg, sem))
            elif sem.family in ("chemin", "eau", "vegetation", "relief"):
                v1_code = _line_role_to_v1_code(sem)
                if v1_code is not None:
                    geojson_coords = _coords_to_lnglat(obj.geom, pkg)
                    if len(geojson_coords) >= 2:
                        line_features.append({
                            "type": "Feature",
                            "geometry": {"type": "LineString", "coordinates": geojson_coords},
                            "properties": {"sym": v1_code},
                        })
                if sem.site in ("jonction", "coude", "extremite"):
                    raw_candidates.extend(_line_endpoints(obj.geom, pkg, sem))
                if sem.family == "chemin":
                    chemin_line_geoms.append(obj.geom)

        # --- Points ---
        elif obj.kind == "P" and obj.geom is not None and sem.site:
            if obj.geom.is_empty:
                continue
            pts = to_wgs84(pkg, [(obj.geom.x, obj.geom.y)])
            lng, lat = pts[0]
            v1_code, att, desc = _site_to_v1(sem)
            raw_candidates.append({
                "x": lng, "y": lat,
                "isom": v1_code,
                "attractiveness": att,
                "description": desc,
                "role": sem.site,
            })

    # Jonctions entre chemins sans sommet commun (intersections intérieures)
    raw_candidates.extend(_find_line_junctions(chemin_line_geoms, pkg))

    # Filtrer les candidats en zone interdite
    forbidden_geoms = [obj.geom for obj in pkg.objects
                       if obj.kind == "A" and obj.sym_num in sem_by_sym
                       and sem_by_sym[obj.sym_num].passability in (Passability.FORBIDDEN, Passability.IMPASSABLE)]

    candidates = _filter_in_forbidden(raw_candidates, forbidden_geoms, pkg)
    candidates = _merge_nearby(candidates, _MERGE_DIST[mode])

    return {
        "forbidden_zones_polygons": forbidden_zones,
        "building_polygons": building_polygons,
        "candidate_points": candidates,
        "line_features": line_features,
    }


# ---------------------------------------------------------------------------
# Helpers géométriques
# ---------------------------------------------------------------------------

def _polygon_to_rings_wgs84(geom, pkg) -> list[list[list[float]]]:
    """Extrait les anneaux d'un polygone en WGS84."""
    rings = []
    try:
        import shapely.geometry as sg
        if geom.geom_type == "Polygon":
            polys = [geom]
        elif geom.geom_type in ("MultiPolygon",):
            polys = list(geom.geoms)
        else:
            return rings
        for poly in polys:
            coords = list(poly.exterior.coords)
            pts = to_wgs84(pkg, [(x, y) for x, y in coords])
            rings.append([[lng, lat] for lng, lat in pts])
    except Exception:
        pass
    return rings


def _coords_to_lnglat(geom, pkg) -> list[list[float]]:
    try:
        coords = list(geom.coords)
        pts = to_wgs84(pkg, [(x, y) for x, y in coords])
        return [[lng, lat] for lng, lat in pts]
    except Exception:
        return []


def _building_corners(geom, pkg, sem) -> list[dict]:
    """Extrait les coins d'un bâtiment (angle ≥ 60°, côtés ≥ 3m)."""
    candidates = []
    try:
        coords = list(geom.exterior.coords)[:-1]  # fermeture retirée
        n = len(coords)
        for i in range(n):
            p0 = coords[(i - 1) % n]
            p1 = coords[i]
            p2 = coords[(i + 1) % n]
            angle = _angle_deg(p0, p1, p2)
            d1 = _dist_m(p0, p1)
            d2 = _dist_m(p1, p2)
            if angle >= 60 and d1 >= 3 and d2 >= 3:
                pts = to_wgs84(pkg, [p1])
                lng, lat = pts[0]
                candidates.append({
                    "x": lng, "y": lat,
                    "isom": 521, "attractiveness": 0.50,
                    "description": "coin de bâtiment", "role": "coin",
                })
    except Exception:
        pass
    return candidates


def _line_endpoints(geom, pkg, sem) -> list[dict]:
    """Extrémités d'une ligne → candidats."""
    candidates = []
    try:
        coords = list(geom.coords)
        v1_code, att, desc = _site_to_v1(sem)
        for pt in [coords[0], coords[-1]]:
            pts = to_wgs84(pkg, [pt])
            lng, lat = pts[0]
            candidates.append({
                "x": lng, "y": lat,
                "isom": v1_code, "attractiveness": att,
                "description": desc, "role": "extremite",
            })
    except Exception:
        pass
    return candidates


def _find_line_junctions(line_geoms: list, pkg) -> list[dict]:
    """Détecte les jonctions de chemin sans sommet commun (intersections intérieures).

    Utilisé pour les croisements où (300,200) est à l'intérieur des deux lignes :
    _line_endpoints ne les voit pas car ce n'est pas un endpoint.
    """
    if len(line_geoms) < 2:
        return []
    try:
        candidates = []
        n = len(line_geoms)
        for i in range(n):
            g1 = line_geoms[i]
            for j in range(i + 1, n):
                g2 = line_geoms[j]
                if not g1.intersects(g2):
                    continue
                inter = g1.intersection(g2)
                pts = []
                if inter.geom_type == "Point":
                    pts = [inter]
                elif inter.geom_type == "MultiPoint":
                    pts = list(inter.geoms)
                elif inter.geom_type == "GeometryCollection":
                    for geom in inter.geoms:
                        if geom.geom_type == "Point":
                            pts.append(geom)
                g1_ep = {list(g1.coords)[0], list(g1.coords)[-1]}
                g2_ep = {list(g2.coords)[0], list(g2.coords)[-1]}
                for pt in pts:
                    tup = (pt.x, pt.y)
                    # Sommet partagé par les deux lignes → déjà traité par _line_endpoints
                    if tup in g1_ep and tup in g2_ep:
                        continue
                    try:
                        wgs_pts = to_wgs84(pkg, [(pt.x, pt.y)])
                        lng, lat = wgs_pts[0]
                        candidates.append({
                            "x": lng, "y": lat,
                            "isom": 401,
                            "attractiveness": 0.70,
                            "description": "jonction de chemins",
                            "role": "jonction",
                        })
                    except Exception:
                        pass
        return candidates
    except Exception:
        return []


def _angle_deg(p0, p1, p2) -> float:
    """Angle en degrés au sommet p1 (entre p0→p1→p2)."""
    ax, ay = p1[0] - p0[0], p1[1] - p0[1]
    bx, by = p2[0] - p1[0], p2[1] - p1[1]
    dot = ax * bx + ay * by
    mag_a = math.sqrt(ax**2 + ay**2)
    mag_b = math.sqrt(bx**2 + by**2)
    if mag_a < 1e-10 or mag_b < 1e-10:
        return 0.0
    cos_a = max(-1.0, min(1.0, dot / (mag_a * mag_b)))
    return math.degrees(math.acos(cos_a))


def _dist_m(p0, p1) -> float:
    return math.sqrt((p1[0] - p0[0])**2 + (p1[1] - p0[1])**2)


def _surface_max_dim(geom) -> float:
    """Plus grande dimension d'une surface (mètres)."""
    try:
        b = geom.bounds  # (xmin, ymin, xmax, ymax)
        return max(b[2] - b[0], b[3] - b[1])
    except Exception:
        return 9999.0


def _site_to_v1(sem) -> tuple[int, float, str]:
    key = (sem.family, sem.site)
    if key in _FAMILY_SITE_TO_V1:
        return _FAMILY_SITE_TO_V1[key]
    if sem.site in _SITE_TO_V1:
        return _SITE_TO_V1[sem.site]
    return (301, 0.50, sem.site or "")


def _line_role_to_v1_code(sem) -> int | None:
    spd = sem.speed.value if sem.speed else None
    key = (sem.family, spd)
    return _LINE_CODE_BY_ROLE.get(key, _LINE_CODE_BY_ROLE.get((sem.family, None)))


def _filter_in_forbidden(candidates: list[dict], forbidden_geoms, pkg) -> list[dict]:
    """Retire les candidats situés strictement à l'intérieur d'une zone interdite."""
    if not forbidden_geoms or not pkg.georef.georeferenced or pkg.georef.epsg is None:
        return candidates
    try:
        from pyproj import Transformer
        from shapely.geometry import Point
        from shapely.ops import unary_union
        union = unary_union([g for g in forbidden_geoms if g and not g.is_empty])
        # Réduire de 1 cm pour ne pas filtrer les points exactement sur la frontière
        # (la reprojection pyproj introduit des erreurs d'arrondi qui peuvent décaler un
        # point de frontière vers l'intérieur d'une fraction de millimètre).
        union_strict = union.buffer(-0.01)
        t = Transformer.from_crs("EPSG:4326", f"EPSG:{pkg.georef.epsg}", always_xy=True)
        result = []
        for c in candidates:
            px, py = t.transform(c["x"], c["y"])
            if not union_strict.contains(Point(px, py)):
                result.append(c)
        return result
    except Exception:
        return candidates


def _merge_nearby(candidates: list[dict], dist_m: float) -> list[dict]:
    """Fusionne les candidats à moins de dist_m degrés (approximation WGS84)."""
    if not candidates:
        return []
    # 1 degré ≈ 111 km → dist_m / 111000 degrés
    dist_deg = dist_m / 111000.0
    merged: list[dict] = []
    used = [False] * len(candidates)
    for i, c in enumerate(candidates):
        if used[i]:
            continue
        used[i] = True
        group = [c]
        for j in range(i + 1, len(candidates)):
            if used[j]:
                continue
            d = math.sqrt((c["x"] - candidates[j]["x"])**2 + (c["y"] - candidates[j]["y"])**2)
            if d < dist_deg:
                group.append(candidates[j])
                used[j] = True
        # Prendre le candidat avec la meilleure attractiveness
        best = max(group, key=lambda g: g["attractiveness"])
        merged.append(best)
    return merged
