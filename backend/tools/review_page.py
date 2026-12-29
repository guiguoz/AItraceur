"""Page où le traceur critique les circuits du moteur v2, jambe par jambe (étape 6.11, avant la comparaison).

    python tools/review_page.py --briefs briefs.json --results ../runs/p6_v2/results.jsonl \\
        --packages cartes/ --renders rendus.json --dtm dtm/ --out page.html

Un circuit par demande : le mieux noté. `--briefs` : comme pour `blind_page.py` ; `--bench-briefs` : comme pour le banc.
Le `id` d'une demande rattache les remarques déjà écrites à son circuit : en donner un nouveau à un circuit refait.
La page montre des cartes de club : ne pas la mettre dans le dépôt, qui est public.
"""

from __future__ import annotations

import argparse
import json
import sys
from itertools import pairwise
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from blind_page import CIRCLE_M, Render, background

from aitraceur.courses.check import CourseCheck, check_course, site_at
from aitraceur.courses.constraints import Rulebook
from aitraceur.evalbench.bench_v2 import Bench, BenchBrief, read_briefs
from aitraceur.legs.catalog import FINISH, LegCatalog
from aitraceur.levels.formats import Format
from aitraceur.routes.leg import analyze_leg

MAX_ROUTES = 3


def best_course(rows: list[dict], name: str) -> dict | None:
    """Le circuit le mieux noté pour cette demande, toutes graines et propositions confondues."""
    found = [c for r in rows if r["name"] == name and r["temperature"] == 0 for c in r["courses"]]
    return max(found, key=lambda c: c["score"], default=None)


def legs_of(bench: Bench, points: list[tuple[float, float]]) -> list[dict]:
    """Chaque jambe : longueur, itinéraires (en longitude et latitude), ce que l'application en pense."""
    brief, fmt = bench.brief, bench.brief.fmt
    controls = [site_at(bench.to_map(*p), bench.sites, fmt) or bench.to_map(*p) for p in points[1:-1]]
    checked = check_course(
        bench.ctx, bench.lines, bench.spec, brief.request(), bench.levels,
        start_xy=bench.start, finish_xy=bench.finish, controls=controls,
    )
    if checked.course is None:
        raise ValueError(f"{brief.name} : une jambe n'a pas d'itinéraire.")
    book = Rulebook(_catalog(bench, checked), brief.request(), levels=bench.levels)
    group = {k + 1 for k in book.crowd(checked.course.controls)[0]}
    legs = []
    for k, ((a, b), leg) in enumerate(zip(pairwise(checked.course.stops), checked.course.legs, strict=True), 1):
        one, two = checked.sites[a], checked.sites[b]
        found = analyze_leg(one.stand_xy, two.stand_xy, bench.ctx)
        best = found.routes[0].time_s
        tags = []
        if b == FINISH:
            tags.append("couloir d'arrivée")
        elif book.is_strategic(leg):
            tags.append("un grand choix du circuit" if fmt is Format.LD else "le grand choix du circuit")
        elif {k - 1, k} <= group:
            tags.append("petit amas de postes")
        elif book.is_dull(leg) and k < len(checked.course.legs) and book.sets_up(leg, checked.course.legs[k]):
            tags.append("prépare le grand choix")
        elif book.is_dull(leg):
            tags.append("l'application la trouve faible")
        legs.append({
            "m": round(leg.straight_m), "to": two.label_fr, "tags": tags,
            "why": "" if b == FINISH else " ; ".join(book.reasons_fr(checked.course.stops, k - 1)),
            "routes": [{"xy": [bench.to_wgs(*p) for p in r.xy], "m": round(r.length_m), "more": round(100 * (r.time_s / best - 1)),
                        "up": None if r.climb_m is None else round(r.climb_m)}
                       for r in (found.ways if brief.fmt is Format.SPRINT else found.routes)[:MAX_ROUTES]],
        })
    return legs


def _catalog(bench: Bench, checked: CourseCheck) -> LegCatalog:
    course = checked.course
    pairs = list(zip(pairwise(course.stops), course.legs, strict=True))
    return LegCatalog(
        spec=bench.spec, sites=checked.sites, legs={k: leg for k, leg in pairs if k[1] != FINISH},
        to_finish={k[0]: leg for k, leg in pairs if k[1] == FINISH}, examined=len(pairs), refused={},
        n_allowed_sites=len(course.controls), near_run_m={},
    )


def panel(raw: dict, course: dict, legs: list[dict], renders: dict, course_id: int) -> dict:
    """Une demande prête à dessiner : le morceau de carte, et tout en pixels de cette image."""
    render, circle_m = Render(**renders[raw["package"]]), CIRCLE_M[raw["format"]]
    everything = [course["points"], *([p for r in leg["routes"] for p in r["xy"]] for leg in legs)]
    image, scale, (x0, y0), size = background(render, everything, circle_m)

    def place(line):
        return [[round((x - x0) * scale, 1), round((y - y0) * scale, 1)] for x, y in map(render.pixel, line)]

    return {
        # `was` : numéro et nombre de jambes des versions précédentes, pour ne pas perdre leurs remarques.
        "id": course_id, "was": raw.get("was", []), "name": raw["name"], "text": raw["label"], "km": round(course["length_m"] / 1000, 1),
        "town": raw["format"] == "sprint", "image": image, "size": size,
        "circle": round(circle_m / render.m_per_px * scale, 1), "points": place(course["points"]),
        "legs": [leg | {"routes": [r | {"xy": place(r["xy"])} for r in leg["routes"]]} for leg in legs],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("briefs", "bench-briefs", "results", "packages", "renders", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--dtm", type=Path, help="dossier des dalles d'altitude ; sans lui, tout est calculé à plat")
    parser.add_argument("--round", type=int, default=1, help="numéro de la page : les remarques d'une autre page ne s'y mêlent pas")
    args = parser.parse_args()
    raws = json.loads(args.briefs.read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in args.results.read_text(encoding="utf-8").splitlines()]
    renders, panels = json.loads(args.renders.read_text(encoding="utf-8")), []
    briefs: dict[str, BenchBrief] = {b.name: b for b in read_briefs(args.bench_briefs)}
    for rank, raw in enumerate(raws):
        course = best_course(rows, raw["name"])
        if course is None:
            print(f"{raw['name']} : pas de circuit", file=sys.stderr)
            continue
        bench = Bench(args.packages / raw["package"], briefs[raw["name"]], dtm_dir=args.dtm)
        panels.append(panel(raw, course, legs_of(bench, course["points"]), renders, raw.get("id", rank)))
        print(f"{raw['name']} : {len(panels[-1]['legs'])} jambes, {'avec' if bench.ctx.features.dtm else 'sans'} relief", flush=True)
    template = (Path(__file__).parent / "review_page.html").read_text(encoding="utf-8")
    data = json.dumps({"round": args.round, "courses": panels}, ensure_ascii=False).replace("</", "<\\/")
    args.out.write_text(template.replace("/*DATA*/null", data), encoding="utf-8")
    print(f"{len(panels)} circuits, page de {args.out.stat().st_size / 1e6:.1f} Mo")


if __name__ == "__main__":
    main()
