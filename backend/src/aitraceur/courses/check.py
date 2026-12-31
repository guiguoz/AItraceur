"""« Vérifier mon circuit » : juge un circuit dessiné par le traceur (étape 6.8)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

from aitraceur.courses.constraints import CourseViolation, Rulebook
from aitraceur.courses.map_issue import MapIssue
from aitraceur.courses.model import Course, CourseBrief, target_of
from aitraceur.courses.remarks import Remark, Surroundings, course_remarks
from aitraceur.legs.catalog import (
    FINISH,
    START,
    LegCatalog,
    LegEntry,
    finish_entry,
    leg_entry,
    leg_window,
    near_runs,
    place,
    reach_m,
)
from aitraceur.legs.fit import leg_conformity
from aitraceur.legs.interest import leg_interest
from aitraceur.legs.traps import leg_glances, seeks_traps, wrong_side
from aitraceur.levels.ffco import Levels, LevelSpec
from aitraceur.levels.formats import Format
from aitraceur.routes.context import PHYSICAL, LegContext
from aitraceur.routes.leg import analyze_leg
from aitraceur.routes.timefield import XY
from aitraceur.sites.lines import LineIndex
from aitraceur.sites.model import Site

_SNAP_M = {Format.SPRINT: 8.0, Format.MD: 25.0, Format.LD: 25.0}
"""Un poste dessiné plus près que cela d'un élément de la carte est posé dessus (implementation)."""


@dataclass(frozen=True)
class LegCheck:
    ok: bool
    problems_fr: tuple[str, ...]
    leg: LegEntry | None             # None s'il n'y a pas d'itinéraire


@dataclass(frozen=True)
class CourseCheck:
    sites: tuple[Site, ...]                      # départ, arrivée, puis les postes dans l'ordre
    legs: tuple[LegCheck, ...]                   # dans l'ordre du circuit, liaison d'arrivée comprise
    violations: tuple[CourseViolation, ...]      # règles du circuit entier
    course: Course | None                        # None si une jambe est infaisable
    remarks: tuple[Remark, ...] = ()             # à regarder sur place ; ne changent pas le verdict

    @property
    def ok(self) -> bool:
        return not self.violations and all(leg.ok for leg in self.legs)


def site_at(xy: XY, sites: Sequence[Site], fmt: Format) -> Site | None:
    """L'emplacement que le traceur a voulu : le plus proche, valable de préférence."""
    near = [(s.rejected is not None, math.dist(s.xy, xy), s.id, s) for s in sites if math.dist(s.xy, xy) <= _SNAP_M[fmt]]
    return min(near)[-1] if near else None


def check_course(
    ctx: LegContext, lines: LineIndex, spec: LevelSpec, brief: CourseBrief, levels: Levels,
    *, start_xy: XY, finish_xy: XY, controls: Sequence[Site | XY], around: Surroundings | None = None,
    issue: MapIssue | None = None,
) -> CourseCheck:
    """`controls` : emplacements reconnus, ou simples points s'il n'y a pas d'élément à cet endroit.
    Les points doivent être sur un terrain franchissable. Sans `around`, pas de remarques.
    `issue` : prise de carte ; si sa rue est fermée, `ctx` vient de `with_issue`."""
    placed = [c if isinstance(c, Site) else place(f"point-{k}", "aucun élément", c) for k, c in enumerate(controls, 1)]
    unknown = {k for k, c in enumerate(controls, 1) if not isinstance(c, Site)}
    sites = (place("depart", "départ", start_xy), place("arrivee", "arrivée", finish_xy), *placed)
    stops = [START, *range(2, len(sites)), FINISH]
    guided = [k for k in ctx.cost if k != PHYSICAL]
    bounds, radius_m = leg_window(spec, reach_m(target_of(brief, spec, levels).max_length_m))
    checks, legs, to_finish = [], {}, {}
    for k, (a, b) in enumerate(pairwise(stops), start=1):
        one, two = sites[a], sites[b]
        if one.stand_xy is None or two.stand_xy is None:
            checks.append(LegCheck(False, ("Un des deux postes ne peut pas être atteint.",), None))
            continue
        if one.stand_xy == two.stand_xy:
            checks.append(LegCheck(False, ("Les deux postes sont au même endroit.",), None))
            continue
        # Même fenêtre que le catalogue : une jambe proposée est jugée sur les mêmes itinéraires.
        usual = math.dist(one.stand_xy, two.stand_xy) <= bounds[1]
        found = analyze_leg(one.stand_xy, two.stand_xy, ctx, guided=guided, radius_m=radius_m if usual else None)
        if usual and not found.routes:
            found = analyze_leg(one.stand_xy, two.stand_xy, ctx, guided=guided)
        if not found.routes:
            checks.append(LegCheck(False, ("Aucun itinéraire entre les deux postes.",), None))
            continue
        if b == FINISH:                                # balisée : ni conformité, ni intérêt
            to_finish[a] = finish_entry(a, found, spec)
            checks.append(LegCheck(True, (), to_finish[a]))
            continue
        problems = []
        if k in unknown:
            problems.append("Le poste n'est sur aucun élément reconnu de la carte.")
        elif two.rejected is not None:
            problems.append("Le poste est à un emplacement refusé sur cette carte.")
        verdict = leg_conformity(found, one, two, spec, lines, a_is_start=a == START)
        # Un poste sans élément n'a pas de nature : le reste du jugement sur ce poste n'aurait pas de sens.
        problems += [v.detail_fr for v in verdict.violations if not (k in unknown and v.param.startswith("site_"))]
        interest = leg_interest(found, two, spec, ctx.routes.choice_eps)
        legs[a, b] = leg_entry(a, b, found, spec, interest)
        if seeks_traps(spec):
            reach = radius_m if usual else None
            legs[a, b] = replace(legs[a, b], glances=leg_glances(found, wrong_side(two.stand_xy, ctx, reach), ctx, reach))
        checks.append(LegCheck(not problems, tuple(dict.fromkeys(problems)), legs[a, b]))
    drawn = LegCatalog(
        spec=spec, sites=sites, legs=legs, to_finish=to_finish, examined=len(legs), refused={},
        n_allowed_sites=len(controls), near_run_m=near_runs([s for s in sites if s.stand_xy is not None], spec, ctx, radius_m)
        if all(s.stand_xy is not None for s in sites) else {},
    )
    book = Rulebook(drawn, brief, levels=levels)
    complete = all(c.leg is not None for c in checks)
    violations = [v for v in book.violations(stops) if v.rule != "jambe"]     # déjà dit jambe par jambe
    remarks = () if around is None else course_remarks(
        [sites[i] for i in stops], [c.leg for c in checks], ctx, lines, around.closing(issue), levels,
        radius_of=lambda m: radius_m if m <= bounds[1] else None, issue=issue,
    )
    return CourseCheck(
        sites, tuple(checks), tuple(violations), book.course(stops) if complete and len(stops) > 2 else None, remarks,
    )
