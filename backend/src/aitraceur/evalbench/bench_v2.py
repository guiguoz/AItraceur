"""Banc d'essai du moteur v2 : des circuits demandés, mesurés sans croire le générateur (étape 6.10)."""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from functools import cached_property
from itertools import combinations
from pathlib import Path
from statistics import mean, median

import numpy as np
from pyproj import Transformer

from aitraceur.courses.assemble import AssembleConfig, propose, similarity
from aitraceur.courses.check import check_course
from aitraceur.courses.constraints import Rulebook
from aitraceur.courses.improve import second_look
from aitraceur.courses.model import Course, CourseBrief, target_of
from aitraceur.courses.polish import polish
from aitraceur.evalbench.access import unreachable_counter
from aitraceur.evalbench.metrics import course_metrics, lnglat_to_local_m
from aitraceur.legs.catalog import (
    CatalogConfig,
    LegCatalog,
    build_catalog,
    guided_for,
    reach_m,
    widen,
)
from aitraceur.levels.ffco import Color, LevelSpec, load_levels
from aitraceur.levels.formats import Format
from aitraceur.mapmodel.package import load_map_package
from aitraceur.relief.placement import contours, usable_dtm
from aitraceur.routes.context import LegContext, build_context
from aitraceur.sites.extract import extract_sites
from aitraceur.sites.lines import LineIndex
from aitraceur.sites.model import Site
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import build_terrain
from aitraceur.terrain.reach import compute_reachability, nearest_passable

LngLat = tuple[float, float]


@dataclass(frozen=True)
class BenchBrief:
    """Un circuit à demander. `bbox` : zone sur laquelle compter la couverture, (ouest, sud, est, nord)."""

    name: str
    package: str
    fmt: Format
    color: Color
    start: LngLat
    finish: LngLat
    bbox: tuple[float, float, float, float]
    distance_km: tuple[float, float] | None = None
    category: str | None = None

    @property
    def cluster_radius_m(self) -> float:
        return 60.0 if self.fmt is Format.SPRINT else 150.0     # comme pour le moteur v1 (phase 0)

    def request(self, seed: int = 0) -> CourseBrief:
        return CourseBrief(self.color, self.fmt, category=self.category, distance_km=self.distance_km, seed=seed)


def read_briefs(path: Path) -> list[BenchBrief]:
    """Une liste d'objets JSON, mêmes noms que `BenchBrief` ; `format` au lieu de `fmt`."""
    briefs = []
    for raw in json.loads(path.read_text(encoding="utf-8")):
        fields = {k: tuple(v) if isinstance(v, list) else v for k, v in raw.items() if k not in ("format", "color")}
        briefs.append(BenchBrief(fmt=Format(raw["format"]), color=Color(raw["color"]), **fields))
    return briefs


class Bench:
    """Une carte prête, pour un niveau."""

    def __init__(self, package: Path, brief: BenchBrief, dtm_dir: Path | None = None) -> None:
        """`dtm_dir` : dalles d'altitude ; sans elles, ou si la carte n'est pas à sa place, le terrain est plat."""
        self.brief, self.levels = brief, load_levels()
        self.spec: LevelSpec = self.levels.spec(brief.color, brief.fmt)
        pkg = load_map_package(package)
        reading = read_map(pkg)
        terrain = build_terrain(pkg, reading, allow_unresolved=True)
        self.sites: list[Site] = extract_sites(pkg, reading, terrain, compute_reachability(terrain))
        lines_of_level = contours(pkg, reading) if dtm_dir else []
        dtm = usable_dtm(dtm_dir, terrain.mapped_geom, pkg.georef.epsg, lines_of_level)[0] if dtm_dir else None
        self.ctx: LegContext = build_context(pkg, reading, terrain, self.sites, guided=guided_for(self.spec), dtm=dtm)
        self.lines = LineIndex(pkg, reading, terrain.mapped_geom)
        epsg = f"EPSG:{pkg.georef.epsg}"
        self.to_map = Transformer.from_crs("EPSG:4326", epsg, always_xy=True).transform
        self.to_wgs = Transformer.from_crs(epsg, "EPSG:4326", always_xy=True).transform
        self.count_unreachable = unreachable_counter(package)      # recalculé à part : ne croit pas le générateur
        # Comme dans l'application : un départ posé sur un mur ou dans une haie est ramené là où l'on court.
        reach = compute_reachability(terrain, self.to_map(*brief.start))
        self.start, self.finish = (
            terrain.grid.center_of(*cell) if (cell := nearest_passable(terrain.grid, reach.labels == reach.main_label, p, 10.0)) else p
            for p in (self.to_map(*brief.start), self.to_map(*brief.finish))
        )

    def catalog(self, seed: int, config: CatalogConfig | None = None) -> LegCatalog:
        return build_catalog(
            self.ctx, self.lines, self.sites, self.spec, start_xy=self.start, finish_xy=self.finish,
            max_course_m=self.reach_m, seed=seed, config=config,
        )

    @cached_property
    def reach_m(self) -> float:
        return reach_m(target_of(self.brief.request(), self.spec, self.levels).max_length_m)

    def courses(self, catalog: LegCatalog, seed: int, config: AssembleConfig) -> tuple[tuple[Course, ...], str | None]:
        book = Rulebook(catalog, self.brief.request(seed), levels=self.levels)
        found = propose(book, config, improve=lambda c: polish(c, book))
        _, found = second_look(book, found, lambda pairs: widen(catalog, pairs, self.ctx, self.lines, max_course_m=self.reach_m))
        return found.courses, found.reason_fr

    def points(self, catalog: LegCatalog, course: Course) -> list[LngLat]:
        """Départ, postes, arrivée. Les postes sont les éléments eux-mêmes, comme sur la carte."""
        return [self.to_wgs(*catalog.sites[i].xy) for i in course.stops]

    def measure(self, catalog: LegCatalog, course: Course) -> dict:
        """Indicateurs d'un circuit. La conformité est jugée à neuf, jambe par jambe, sans le catalogue."""
        points, brief = self.points(catalog, course), self.brief
        west, south, east, north = brief.bbox
        center = (west + east) / 2, (south + north) / 2
        corners = lnglat_to_local_m([(west, south), (east, north)], center)
        found = course_metrics(
            lnglat_to_local_m(points, center), area_bbox=(*corners[0], *corners[1]), cluster_radius_m=brief.cluster_radius_m,
        )
        checked = check_course(
            self.ctx, self.lines, self.spec, brief.request(), self.levels, start_xy=self.start, finish_xy=self.finish,
            controls=[catalog.sites[i] for i in course.controls],
        )
        return {
            "points": points, "score": round(course.score, 4), "parts": {k: round(v, 3) for k, v in course.parts.items()},
            "run_m": round(course.run_m), "time_s": round(course.time_s),
            "unreachable_hits": self.count_unreachable(points),
            "legs_ok": sum(leg.ok for leg in checked.legs), "legs": len(checked.legs),
            "problems": sorted({p for leg in checked.legs for p in leg.problems_fr} | {v.detail_fr for v in checked.violations}),
            **{k: v for k, v in asdict(found).items() if k not in ("forbidden_hits", "building_hits")},
        }


def proposals_row(bench: Bench, catalog: LegCatalog, seed: int, config: AssembleConfig) -> dict:
    """Trois propositions, leur ressemblance, la durée."""
    t0 = time.monotonic()
    courses, reason = bench.courses(catalog, seed, config)
    return {
        "seed": seed, "temperature": config.temperature, "assemble_s": round(time.monotonic() - t0, 1),
        "reason": reason, "digest": digest(catalog, courses),
        "similarity": round(mean(similarity(a.stops, b.stops) for a, b in combinations(courses, 2)), 3) if len(courses) > 1 else None,
        "courses": [bench.measure(catalog, c) for c in courses],
    }


def digest(catalog: LegCatalog, courses: Sequence[Course]) -> str:
    """Empreinte exacte des propositions : même graine, même empreinte (K5)."""
    text = [([catalog.sites[i].id for i in c.stops], repr(c.score), repr(c.time_s)) for c in courses]
    return hashlib.sha256(repr(text).encode()).hexdigest()[:16]


def catalog_digest(catalog: LegCatalog) -> str:
    text = [(k, repr(leg)) for legs in (catalog.legs, catalog.to_finish) for k, leg in legs.items()]
    return hashlib.sha256(repr((text, [s.id for s in catalog.sites], catalog.refused)).encode()).hexdigest()[:16]


def run(
    briefs: Sequence[BenchBrief], packages: Path, seeds: Sequence[int], temperatures: Sequence[float], out_dir: Path,
    *, twice: bool = False,
) -> None:
    """Une ligne de `results.jsonl` par carte, graine et tirage. `twice` : refait le premier catalogue
    de chaque carte pour vérifier qu'il est identique."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "results.jsonl").open("a", encoding="utf-8") as out:
        for brief in briefs:
            bench = Bench(packages / brief.package, brief)
            for seed in seeds:
                t0 = time.monotonic()
                catalog = bench.catalog(seed)
                row = {
                    "name": brief.name, "format": brief.fmt.value, "color": brief.color.value,
                    "catalog_s": round(time.monotonic() - t0, 1), "conform": len(catalog.legs), "examined": catalog.examined,
                    "interest_median": round(float(np.median([leg.interest for leg in catalog.legs.values()] or [0.0])), 3),
                }
                if twice and seed == seeds[0]:
                    row["catalog_identical"] = catalog_digest(bench.catalog(seed)) == catalog_digest(catalog)
                for temperature in temperatures:
                    config = replace(AssembleConfig(), temperature=temperature)
                    found = proposals_row(bench, catalog, seed, config)
                    again, _ = bench.courses(catalog, seed, config)
                    row |= found | {"identical": digest(catalog, again) == found["digest"]}
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
                    out.flush()
                    print(f"[banc] {brief.name} graine {seed} tirage {temperature} : {len(found['courses'])} circuit(s), "
                          f"catalogue {row['catalog_s']} s, assemblage {found['assemble_s']} s", flush=True)
    rows = [json.loads(line) for line in (out_dir / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    (out_dir / "summary.md").write_text(summary(rows), encoding="utf-8")


_HEAD = ("Circuit", "Tirage", "Inatteignables (K1)", "Postes groupés (K2)", "Paires < 30 m", "Croisements", "Allers-retours",
         "Couverture (K4)", "Identiques (K5)", "Jambes conformes (K6)", "Ressemblance", "Meilleure note",
         "Propositions", "Catalogue (s)", "Assemblage (s)")


def summary(rows: Sequence[dict]) -> str:
    """Tableau par circuit demandé : médianes sur les graines et les propositions, pires cas pour K1, K5 et K6."""
    lines = ["| " + " | ".join(_HEAD) + " |", "|" + "---|" * len(_HEAD)]
    for name, temperature in dict.fromkeys((r["name"], r["temperature"]) for r in rows):
        mine = [r for r in rows if (r["name"], r["temperature"]) == (name, temperature)]
        courses = [c for r in mine for c in r["courses"]]
        alike = [r["similarity"] for r in mine if r["similarity"] is not None]
        same = all(r["identical"] and r.get("catalog_identical", True) for r in mine)

        def mid(key, courses=courses):
            return median(c[key] for c in courses) if courses else math.nan

        cells = (
            name, temperature, sum(c["unreachable_hits"] for c in courses), mid("max_in_radius"), mid("n_pairs_below_30m"),
            mid("crossings"), mid("doglegs"), f"{mid('coverage_4x4'):.2f}", "oui" if same else "non",
            f"{sum(c['legs_ok'] for c in courses)} / {sum(c['legs'] for c in courses)}",
            f"{mean(alike):.2f}" if alike else "", f"{mean(r['courses'][0]['score'] for r in mine if r['courses']):.3f}" if courses else "",
            f"{len(courses)} sur {3 * len(mine)}", round(median(r["catalog_s"] for r in mine)), round(median(r["assemble_s"] for r in mine)),
        )
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    return "\n".join(lines) + "\n"
