"""Règles d'un circuit entier (étape 6.5) : celles qu'il doit respecter, et sa note."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import accumulate, pairwise
from types import MappingProxyType

import numpy as np
import shapely
from shapely.geometry import LineString

from aitraceur.courses.model import Course, CourseBrief, Target, target_of
from aitraceur.legs.catalog import BASIN_M2, FINISH, START, LegCatalog, LegEntry
from aitraceur.legs.traps import Trap, may_trap, reason_fr, trap
from aitraceur.levels.ffco import Color, Levels, course_rules, load_levels
from aitraceur.levels.formats import Format

# Règles, telles qu'elles sont nommées dans un refus.
LEG, SPACING, RUN, TURN_BACK, CLUSTER, CROSSINGS, LENGTH, COUNT, MAX_TIME, LINE_CHANGES, CATCHING, REQUIRED = (
    "jambe", "distance_entre_postes", "distance_a_courir", "retour_sur_ses_pas", "amas", "croisements",
    "longueur", "nombre_de_postes", "duree_maximale", "changements_de_ligne", "lignes_d_arret", "postes_imposes",
)


@dataclass(frozen=True)
class ScoreConfig:
    """Note d'un circuit. Poids de départ gelés pour toute la phase 6 (plan §6.5)."""

    weights: Mapping[str, float] = MappingProxyType(
        {"sommet": 0.45, "fond": 0.20, "variete": 0.20, "couverture": 0.15})
    top_share: float = 1 / 3
    full_length_variation: float = 0.5     # écart-type ÷ moyenne des longueurs de jambe
    turn_deg: float = 45.0                 # changement de cap qui compte
    cells: int = 4                         # grille de couverture, par côté


DEFAULT_SCORE = ScoreConfig()

_SAME_PLACE_M = 5.0
"""Deux itinéraires plus proches que cela sont au même endroit, pour compter les croisements."""

MIN_LINE_ANGLE_DEG = 45.0
"""Angle du trait à un poste, dans les circuits proposés. La FFCO demande d'éviter l'angle aigu sans donner de
chiffre (Principes de traçage, p. 3 et 10) ; un traceur a jugé trop aigus des angles de 33 et 35° (23 décembre
2026). La valeur est source="implementation"."""

MIN_LINE_ANGLE_TOWN_DEG = 30.0
"""En ville, un angle plus serré peut poser un vrai problème de sortie de poste (IOF, Guidelines for Sprint Course
Planning, 2020-2022, p. 16 et 25), du moment qu'on repart par une autre rue : « l'orienteur n'aime pas les allers et
retours » (traceur, 24 décembre 2026 ; `comes_back`). La valeur est source="implementation"."""

TRAPS_WANTED = 3
"""Jambes pièges cherchées dans un orange de ville : l'essai de Sées en a trois, « bien », « bien » et « pas mal » (traceur,
31 décembre 2026). Pas plus : « Neither a puzzle, nor just track running » (IOF, Guidelines for Sprint Course Planning, éd. 2022, p. 13)."""

DULL_CHOICE = 0.2
DULL_EXIT_DEG = 45.0
"""Une jambe de sprint sans question : pas de choix d'itinéraire, et on sort du poste vers le suivant. Il faut en mettre
le moins possible (même guide, p. 11), et « the most obvious way out from a control should not necessarily be the most
favourable one » (p. 8). Les valeurs sont source="implementation"."""

HALF_LONG_M = 400.0
"""En forêt, à partir d'orange : « undvik tråkiga halvlånga sträckor utan vägval », éviter les jambes à moitié longues
et sans choix (fédération suédoise, formation de traceur 2026, 2e rencontre). Une jambe de lecture fine fait en général
moins de 400 m (fédération danoise, cours de traçage 2018, diapositive 53)."""

STRAIGHT_ON_DEG = 20.0
AT_FINISH_M = 100.0
"""« 14 pas trop proche de l'arrivée ? » (traceur, 28 décembre 2026, Sainte-Anne : 88 m). Ni les textes de la FFCO ni ceux de
l'IOF ne l'interdisent ; l'IOF souhaite même que la moyenne distance passe devant le public (Guidelines for Forest Course
Planning, juin 2020, p. 8). En forêt, l'application ne le propose pas. source="plan"."""
AT_FINISH_TOWN_M, PAST_FINISH_TOWN_M = 60.0, 15.0
"""En ville : poste de milieu de circuit « beaucoup trop près de l'arrivée », à 16 et 20 m (traceur, 30 décembre 2026, Sées). La borne
d'arrivée éteint le pointage sans contact : « It is important to avoid that a runner passes the finish area accidentally with an
activated SIAC » (SPORTident AIR+, Information for organisers, p. 3). Aucun texte lu ne donne de distance ; sur neuf circuits de ville
jugés bons, deux ont un tel poste à moins de 60 m et aucun ne passe à moins de 15 m. source="plan"."""
MAX_FLAT_LEGS = 2
"""En ville, à partir du jaune : jambes de suite sans choix d'itinéraire. L'orange moyen de Sées en avait cinq pour finir. Et la jambe
qui mène au dernier poste en offre un. Les neuf circuits de ville jugés bons tiennent la première règle, huit la seconde.
source="implementation"."""
SHARED_GAP_M, SHARED_ENDS_M, MAX_SHARED_M, MAX_SHARED_SHARE = 8.0, 25.0, 100.0, 0.08
"""Repasser dans les mêmes rues : « c'est possible mais ça doit rester très rare sinon c'est pénible à courir » (traceur, 30 décembre
2026). Moins de 100 m par jambe, toutes les jambes d'avant réunies, et 8 % du circuit au plus.
« On a l'impression de tourner en rond » (traceur, 30 décembre 2026) : deux jambes courues au même endroit, dans un sens ou dans
l'autre, à plus de 25 m de leurs bouts. Part du circuit déjà courue : 14 à 20 % pour les trois circuits critiqués à Sées, 2 à 13 %
(6 % au milieu) pour les neuf circuits de ville jugés bons. source="implementation"."""
"""En dessous, le trait ne change pas de direction au poste. « Each control in a Middle Distance course should
have an angle forcing the athlete to change direction » (IOF, Guidelines for Forest Course Planning, juin 2020,
p. 9) ; le guide britannique admet trois postes alignés s'il y a une raison (p. 10). Donc un défaut, pas un
refus. La valeur est source="implementation"."""


# Ce que l'application évite dans les circuits qu'elle propose, à la demande de deux traceurs (23 et 24 décembre 2026).
# Dans un circuit du traceur, ce ne sont pas des fautes.
SHORT_LEG_M = 150.0
MAX_SHORT_LEGS = 2                   # « Ok pour des postes proches pour déboussoler le coureur, mais pas autant »
LONG_BEFORE_SHORT_M = 300.0          # une jambe courte sert à casser le rythme d'une jambe plus longue (implementation)
SAME_WAY_M = 20.0                    # arriver et repartir à moins de cela, à `GATE_M` du poste : même chemin (implementation)
ALONG_ROAD_M = 50.0
ALONG_ROAD_SHARE = 0.25
"""En forêt, on traverse une route mais on ne la suit pas : « 6-7 la route, non » (traceur, 28 décembre 2026, 245 m sur 508
le long d'une route). « a fast route choice should not only be a road choice » (IOF, Guidelines for Forest Course Planning,
juin 2020, p. 12). Une longue jambe
garde donc le droit d'offrir un itinéraire qui prend un peu la route. La carte ne dit pas si des voitures y passent.
Les deux seuils, à dépasser ensemble, sont source="implementation"."""
ALONG_STREET_M, ALONG_STREET_DETOUR = 150.0, 1.2
"""En ville, une jambe de cette longueur, sans choix, où l'on court presque droit vers le poste : « sans intérêt, on longe la
route » (traceur, 28 décembre 2026, Port-en-Bessin 8 → 9 : 229 m sous le trait, 253 m à courir). Les cinq autres jambes sans choix
de plus de 100 m des trois villes, jugées bonnes, demandent 1,29 à 1,73 fois le trait. source="implementation"."""
FINE_WANTED = 3                      # postes cherchés dans la zone la plus riche en petit relief (implementation)
PASS_BY_M = 60.0
PASS_BY_TOWN_M = 20.0
"""Ne pas repasser près d'un poste du circuit : « on a donc l'impression de faire un aller et retour » (traceur, 24 décembre
2026, itinéraire à 32 m du poste précédent). En forêt, vaut pour tous les postes, déjà pris ou à venir : dans 21 circuits
de championnats de ligue (2025 et 2026), aucun trait ne passe à moins de 60 m d'un autre poste (`A5_conseils_de_tracage.md` §6).
En ville, seulement pour le poste d'avant et celui d'après ; 20 m est source="implementation".
Exception : « sur un interposte très complexe, passer par une balise (déjà prise ou à prendre plus tard) pour construire
l'itinéraire » (traceur, 24 décembre 2026). « Très complexe » est lu comme `is_strategic`, longue et à vrai choix ; le trait
et les postes d'avant et d'après restent interdits (implementation)."""
RUN_IN_M = (20.0, 150.0)
"""Du dernier poste à l'arrivée : au moins tant à vol d'oiseau, au plus tant à courir. Le règlement ne fixe pas de longueur : itinéraire balisé, « les 20 derniers mètres
en ligne droite » (règlement des compétitions 2027, p. 22). 300 m a été jugé « beaucoup trop long » par le traceur
(24 décembre 2026) ; 150 m est source="implementation"."""
RUN_IN_TOWN_M = (20.0, 100.0)
"""En ville, plus court : 149 m remis en question par le traceur (30 décembre 2026, Sées). source="implementation"."""
NEAREST_HOMES = 3                    # derniers postes admis si aucun n'est à cette distance (implementation)
RUN_IN_LINE_SHARE = 0.8              # part de ce couloir qui suit une main courante (implementation)


@dataclass(frozen=True)
class LongLegs:
    """Les longues jambes d'un format : celles qui portent les grands choix de l'épreuve."""

    from_m: float                    # longueur à partir de laquelle une jambe est longue
    share: float                     # ou cette part du circuit, s'il est court (implementation)
    wanted: int                      # combien l'application en cherche
    at_most: int | None              # combien elle en propose au plus
    decisive_late: bool = False      # en chercher une vers la fin
    max_share: float = math.inf      # au-delà de cette part du circuit, l'application n'en propose pas


LONG_LEGS = {
    Format.MD: LongLegs(from_m=800.0, share=0.15, wanted=1, at_most=1),
    Format.LD: LongLegs(from_m=1500.0, share=0.10, wanted=3, at_most=None, decisive_late=True, max_share=0.20),
}
VERY_LONG_SHARE = 0.15
"""Longue distance : « plusieurs grands interpostes ou parfois un très grand interposte décisif » (traceur, 29 décembre 2026).
Au-delà des 10 à 15 % habituels du guide IOF (p. 12), une jambe compte pour deux. La FFCO en recommande « au moins deux »
(Principes de traçage, §3.10.3) ; l'application en cherche jusqu'à trois (implementation).
Jamais plus de 20 % : « can sometimes be 20% if the terrain allows it » (même page)."""
LATE_SHARE = 2 / 3
"""« Decisive points in skill levels in later parts when physical elements are more important » (IOF, même guide, p. 12) ;
« vers la fin » est lu comme le dernier tiers (implementation)."""
MAX_SETUPS = 2
SAME_SECTOR = 1.5
"""Dans le petit amas d'un sprint, on court au plus cette fois la distance à vol d'oiseau : au-delà, une haie ou un mur
sépare les postes, qui ne sont plus « dans un même secteur ». source="traceur, 28/12/2026" (Bayeux, 5 → 6 : 30 m, 53 à courir)."""
MAX_OUTSIDE = 2
"""« Trop de postes dans des champs » (traceur, même jour ; cinq sur quinze). À Bayeux, deux postes loin des maisons ne l'ont
pas gêné. Un poste est hors de la ville selon `LegCatalog.outside`."""
SETUP_SHARE = 0.5
"""Un poste de peu d'intérêt est bienvenu s'il amène au bon endroit pour le grand choix qui suit (traceur, 28 décembre
2026) : « a few very good legs joined by short links designed to enhance the legs rather than a larger number of even
but lesser quality legs » (IOF, Guidelines for Forest Course Planning, juin 2020, §3.4.1 ; FFCO, Principes de traçage,
§3.4.1). La liaison est courte : au plus la moitié du grand choix, source="implementation"."""
AROUND_M2, AROUND_SHARE = 10_000.0, 0.5
CLIMB_GAP_M = 8.0
"""Deux questions que la carte peut poser au coureur, à chercher quand elle s'y prête : contourner une grande masse
impénétrable d'un côté ou de l'autre, au moins la moitié de la plus grosse de la carte (« je passe à l'ouest ou je passe à l'est »), et rester à flanc ou monter jusqu'au
chemin (traceur, 28 décembre 2026). Les seuils sont source="implementation"."""
DULL_PATH_SHARE = 0.4
"""En violet et en noir, une jambe sans choix qui suit un chemin sur 40 % est faible (« trop de chemin »). Valeur calée sur
71 jambes jugées par le traceur le 28 décembre 2026 (P6.md)."""
MIN_CHOICE = 0.5
AFTER_LONG_SHARE = 0.5
"""Moyenne distance : « suivant les possibilités […] un poste à poste plus long (800 à 1000 m) proposant des choix
d'itinéraires afin de rompre la monotonie technique » (FFCO, Principes de traçage, p. 13) ; une seule, et seulement si
la carte s'y prête (traceur, 24 décembre 2026).
Longue distance : deux longues jambes ou plus, de 1,5 à 3,5 km selon le terrain, 10 à 15 % du circuit chacune ; pas
dès le départ ; des jambes plus courtes ensuite (IOF, Guidelines for Forest Course Planning, p. 10 à 12). Les trois plus longs
circuits de Saint-Sever 2026 (8 à 12 km) ont chacun une jambe de 14 à 17 % et une autre de 9 à 12 %.
Le choix minimal (`LegEntry.choice`) et « deux fois plus courte ensuite » sont source="implementation"."""


@dataclass(frozen=True)
class CourseViolation:
    rule: str
    detail_fr: str
    source_fr: str
    stops: tuple[int, ...] = ()      # places dans le circuit (0 : départ) des postes en cause


class Rulebook:
    """Les règles appliquées à un catalogue et à une demande. Les postes sont désignés par leur rang
    dans le catalogue."""

    def __init__(
        self, catalog: LegCatalog, brief: CourseBrief, *, levels: Levels | None = None, score: ScoreConfig = DEFAULT_SCORE,
        picky: bool = True, varied: bool = True,
    ) -> None:
        """`picky` : évite aussi ce que `n_unwanted` compte. Une petite carte ne le permet pas toujours.
        `varied` : en ville, évite en plus les suites de jambes sans choix (`n_flat_runs`)."""
        self.picky, self.varied = picky, picky and varied
        self.catalog, self.brief, self.spec, self.score = catalog, brief, catalog.spec, score
        self.levels = levels or load_levels()
        self.target: Target = target_of(brief, self.spec, self.levels)
        self.rules = course_rules(self.spec.fmt)
        self.max_cluster = brief.max_cluster if brief.max_cluster is not None else self.rules.max_cluster.value
        # Un petit amas est permis une fois en sprint, sauf si le traceur a fixé lui-même la limite.
        self.max_group = self.rules.max_group.value if brief.max_cluster is None else None
        self.max_crossings = brief.max_crossings if brief.max_crossings is not None else self.rules.max_crossings.value
        self.required = self._ranks(brief.required_ids)
        self._crossings: dict[tuple[tuple[int, int], tuple[int, int]], int] = {}
        self._lines: dict[tuple[int, int], LineString] = {}
        self._shared: dict[tuple[tuple[int, int], tuple[int, int]], float] = {}
        self._traps: dict[tuple[int, int, float | None], Trap | None] = {}

    def relaxed(self) -> Rulebook:
        return Rulebook(self.catalog, self.brief, levels=self.levels, score=self.score, picky=False)

    def less_varied(self) -> Rulebook:
        """Le même livre, sans la règle sur les suites de jambes sans choix : la première à céder."""
        return Rulebook(self.catalog, self.brief, levels=self.levels, score=self.score, picky=self.picky, varied=False)

    def _ranks(self, ids: Sequence[str]) -> tuple[int, ...]:
        rank = {s.id: i for i, s in enumerate(self.catalog.sites)}
        if missing := [i for i in ids if i not in rank]:
            raise ValueError(f"Postes imposés absents du catalogue : {', '.join(missing)}")
        return tuple(rank[i] for i in ids)

    @cached_property
    def xy(self) -> np.ndarray:
        return np.array([s.xy for s in self.catalog.sites], float)

    @cached_property
    def dist(self) -> np.ndarray:
        return np.hypot(*(self.xy[:, None] - self.xy[None]).transpose(2, 0, 1))

    @cached_property
    def too_close(self) -> np.ndarray:
        """Paires de postes interdites dans un même circuit, balise de départ comprise."""
        r = self.rules
        close = self.dist < r.min_spacing_m.value
        if r.min_spacing_similar_m.value is not None:
            labels = np.array([s.label_fr for s in self.catalog.sites])
            close |= (self.dist < r.min_spacing_similar_m.value) & (labels[:, None] == labels[None])
        if r.min_run_m.value is not None:
            for (i, j), run in self.catalog.near_run_m.items():
                if run < r.min_run_m.value:
                    close[i, j] = close[j, i] = True
        close[FINISH] = close[:, FINISH] = False
        np.fill_diagonal(close, False)
        return close

    @cached_property
    def neighbours(self) -> np.ndarray:
        """Postes assez proches pour former un amas ; un poste est voisin de lui-même."""
        near = self.dist <= self.rules.cluster_radius_m.value
        near[[START, FINISH]] = near[:, [START, FINISH]] = False
        return near

    def leg(self, a: int, b: int) -> LegEntry | None:
        return self.catalog.to_finish.get(a) if b == FINISH else self.catalog.legs.get((a, b))

    def turns_back(self, arriving: LegEntry, leaving: LegEntry) -> bool:
        gap = angle(leaving.exit_bearing_deg, arriving.approach_bearing_deg + 180)
        return gap < self.rules.min_turn_back_deg.value

    @property
    def min_line_angle_deg(self) -> float:
        return MIN_LINE_ANGLE_DEG if self._forest else MIN_LINE_ANGLE_TOWN_DEG

    def folds_back(self, a: int, b: int, c: int) -> bool:
        """Au poste `b`, le trait repart presque par où il est arrivé, même si les itinéraires diffèrent.
        L'application ne le propose pas ; dans un circuit du traceur, ce n'est pas une faute. Vers l'arrivée aussi :
        sinon on passe devant elle pour aller au dernier poste, et on en revient."""
        return (c != FINISH or self.picky) and angle(self.bearing[b, a], self.bearing[b, c]) < self.min_line_angle_deg

    def goes_straight(self, a: int, b: int, c: int) -> bool:
        """Le trait passe le poste `b` presque sans tourner."""
        return c != FINISH and angle(self.bearing[a, b], self.bearing[b, c]) < STRAIGHT_ON_DEG

    def comes_back(self, arriving: LegEntry, leaving: LegEntry) -> bool:
        """Peut-on, sans y perdre, repartir par le chemin où l'on est arrivé ? `turns_back` ne regarde que
        l'itinéraire le plus rapide ; ici comptent aussi ceux qui le valent presque."""
        return self.picky and any(
            math.dist(p, q) < SAME_WAY_M for p in arriving.arrives_by for q in leaving.leaves_by
        )

    @cached_property
    def easy(self) -> frozenset[int]:
        """En violet et en noir, postes trop faciles, au bord d'un chemin : seulement comme dernier poste."""
        return self.catalog.easy - set(self.required) if self.picky else frozenset()

    @cached_property
    def at_finish(self) -> frozenset[int]:
        """Postes tout près de l'arrivée : seulement comme dernier poste, ou comme premier (`first_at_finish`)."""
        if not self.picky:
            return frozenset()
        close = set(np.flatnonzero(self.dist[FINISH] < (AT_FINISH_M if self._forest else AT_FINISH_TOWN_M)).tolist())
        return frozenset(close - {START, FINISH} - set(self.required))

    @cached_property
    def first_at_finish(self) -> bool:
        """Le premier poste peut-il être tout près de l'arrivée ? En ville, seulement si l'on part de là."""
        return self._forest or self.dist[START, FINISH] < AT_FINISH_TOWN_M

    def passes_finish(self, leg: LegEntry) -> bool:
        """En ville, la jambe fait-elle passer le coureur devant l'arrivée avant la fin ?"""
        return (leg.a, leg.b) in self._past_finish

    @cached_property
    def _past_finish(self) -> frozenset[tuple[int, int]]:
        if not self.picky or self._forest or not self.catalog.legs:
            return frozenset()
        legs = [leg for leg in self.catalog.legs.values() if not {leg.a, leg.b} & set(self.required)]
        gaps = shapely.distance([LineString(leg.route_xy) for leg in legs], shapely.Point(self.xy[FINISH]))
        from_there = self.dist[START, FINISH] < PAST_FINISH_TOWN_M
        return frozenset((leg.a, leg.b) for leg, gap in zip(legs, gaps, strict=True) if gap < PAST_FINISH_TOWN_M and not (from_there and leg.a == START))

    def is_flat(self, leg: LegEntry, before: LegEntry | None = None) -> bool:
        """En ville, à partir du jaune : une jambe sans choix d'itinéraire, liaison vers l'arrivée comprise. Un piège donne
        aussi quelque chose à trancher ; il dépend de la jambe d'avant."""
        return (
            self.varied and not self._forest and self.spec.color is not Color.BLEU and leg.choice < DULL_CHOICE
            and self.trap(before, leg) is None
        )

    def flats(self, legs: Sequence[LegEntry]) -> list[bool]:
        return [self.is_flat(leg, legs[k - 1] if k else None) for k, leg in enumerate(legs)]

    def trap(self, before: LegEntry | None, leg: LegEntry) -> Trap | None:
        """Le piège que tend cette jambe au coureur qui arrive par la jambe d'avant (`None` : il part)."""
        if not leg.glances or leg.b == FINISH:
            return None
        key = leg.a, leg.b, None if before is None else before.approach_bearing_deg
        if key not in self._traps:
            self._traps[key] = trap(leg.glances, key[2])
        return self._traps[key]

    def may_trap(self, leg: LegEntry) -> bool:
        return leg.b != FINISH and may_trap(leg.glances)

    def n_traps(self, legs: Sequence[LegEntry]) -> int:
        """Jambes pièges du circuit ; au-delà de `TRAPS_WANTED`, une de plus n'apporte rien."""
        return min(TRAPS_WANTED, sum(self.trap(legs[k - 1] if k else None, leg) is not None for k, leg in enumerate(legs)))

    def n_flat_runs(self, legs: Sequence[LegEntry]) -> int:
        """Jambes de trop dans une suite sans choix, et jambe sans choix vers le dernier poste. `legs` : tout le circuit."""
        flat = self.flats(legs)
        free = [leg.b not in self.required for leg in legs]
        late = len(legs) > 1 and flat[-2] and free[-2]
        return late + sum(all(flat[k - MAX_FLAT_LEGS:k + 1]) and free[k] for k in range(MAX_FLAT_LEGS, len(legs) - 1))

    def shared_m(self, one: LegEntry, two: LegEntry) -> float:
        """En ville, longueur de `two` courue au même endroit que `one`, à l'écart des postes de `two`."""
        if not self.picky or self._forest:
            return 0.0
        key = ((one.a, one.b), (two.a, two.b))
        if key not in self._shared:
            line = self._line(two)
            at = np.arange(SHARED_ENDS_M, line.length - SHARED_ENDS_M, 4.0)
            gaps = shapely.distance(shapely.line_interpolate_point(line, at), self._line(one)) if len(at) else at
            self._shared[key] = 4.0 * int((gaps < SHARED_GAP_M).sum())
        return self._shared[key]

    def goes_round(self, done: Sequence[LegEntry], leg: LegEntry) -> bool:
        """Cette jambe repasse-t-elle longuement là où les précédentes sont passées ? Un poste imposé peut le demander."""
        must = set(self.required)
        if {leg.a, leg.b} & must:
            return False
        return sum(self.shared_m(old, leg) for old in done if not {old.a, old.b} & must) >= MAX_SHARED_M

    def reruns_too_much(self, legs: Sequence[LegEntry]) -> bool:
        """Le circuit entier repasse-t-il trop au même endroit ? Des postes imposés peuvent le demander."""
        return not self.required and self.shared_total(legs) > MAX_SHARED_SHARE * sum(leg.route_m for leg in legs)

    def shared_total(self, legs: Sequence[LegEntry]) -> float:
        return sum(self.shared_m(one, two) for k, two in enumerate(legs) for one in legs[:k])

    @cached_property
    def outside(self) -> frozenset[int]:
        """En sprint : postes dans les champs, loin des maisons."""
        return self.catalog.outside - set(self.required) if self.picky else frozenset()

    def n_fine(self, controls: Sequence[int]) -> int:
        """Postes dans la zone la plus riche en petit relief ; au-delà de `FINE_WANTED`, un de plus n'apporte rien."""
        return min(FINE_WANTED, len(self.catalog.fine.intersection(controls)))

    def led_by_path(self, leg: LegEntry) -> bool:
        """Le chemin amène le coureur au poste, à quelques mètres près."""
        return (
            self.picky and leg.path_ends_near and leg.b in self.catalog.by_path and leg.b not in self.required
        )

    @cached_property
    def big_mass_m2(self) -> float:
        """À partir de quelle surface une zone impénétrable est grosse, sur cette carte."""
        return max(AROUND_M2, AROUND_SHARE * max((leg.around_m2 for leg in self.catalog.legs.values()), default=0.0))

    def questions(self, leg: LegEntry) -> frozenset[str]:
        """Ce que la jambe demande au coureur de trancher, dès le niveau où il choisit ses itinéraires."""
        if leg.b == FINISH:
            return frozenset()
        if not self._forest:
            return frozenset({"bassin"} if leg.around_m2 >= BASIN_M2 else ())
        if self.long_legs is None:
            return frozenset()
        asked = {"masse": leg.around_m2 >= self.big_mass_m2, "relief": leg.climb_gap_m >= CLIMB_GAP_M}
        return frozenset(name for name, found in asked.items() if found)

    def follows_road(self, leg: LegEntry) -> bool:
        """En forêt, la jambe se court le long d'une route. Permis pour aller à un poste imposé ou en repartir."""
        return self.picky and self._forest and leg.road_m > max(ALONG_ROAD_M, ALONG_ROAD_SHARE * leg.route_m) and not {leg.a, leg.b} & set(self.required)

    def follows_street(self, leg: LegEntry) -> bool:
        """En ville, une longue jambe toute droite et sans choix. Permis vers l'arrivée, pour un poste imposé ou en repartant."""
        return (
            self.picky and not self._forest and leg.b != FINISH and leg.choice < DULL_CHOICE and leg.straight_m >= ALONG_STREET_M
            and leg.route_m <= ALONG_STREET_DETOUR * leg.straight_m and not {leg.a, leg.b} & set(self.required)
        )

    @cached_property
    def _near_routes(self) -> dict[tuple[int, int], frozenset[int]]:
        """Postes près desquels passe l'itinéraire de chaque jambe."""
        return self._near([leg.route_xy for leg in self._all_legs])

    @cached_property
    def _near_lines(self) -> dict[tuple[int, int], frozenset[int]]:
        """Postes près desquels passe le trait de chaque jambe ; en ville, le trait traverse les murs et ne compte pas."""
        return self._near([self.xy[[leg.a, leg.b]] for leg in self._all_legs]) if self._forest else dict.fromkeys(self._near_routes, frozenset())

    @cached_property
    def _all_legs(self) -> list[LegEntry]:
        return [*self.catalog.legs.values(), *self.catalog.to_finish.values()]

    def _near(self, lines: Sequence) -> dict[tuple[int, int], frozenset[int]]:
        found: list[set[int]] = [set() for _ in lines]
        near = PASS_BY_M if self._forest else PASS_BY_TOWN_M
        met = shapely.STRtree(shapely.points(self.xy)).query([shapely.linestrings(xy) for xy in lines], predicate="dwithin", distance=near)
        for k, site in zip(*met.tolist(), strict=True):
            found[k].add(site)
        return {(leg.a, leg.b): frozenset(sites - {START, FINISH, leg.a, leg.b}) for leg, sites in zip(self._all_legs, found, strict=True)}

    def _shunned(self, leg: LegEntry) -> frozenset[int]:
        """Postes que cette jambe ne doit pas approcher, hors du poste d'avant et de celui d'après. Sur le grand choix du
        circuit, l'itinéraire peut passer par un poste : le coureur s'en sert pour construire sa route."""
        lines = self._near_lines[leg.a, leg.b]
        return lines if self.is_strategic(leg) else lines | self._near_routes[leg.a, leg.b]

    def passes_by(self, done: Sequence[LegEntry], leg: LegEntry) -> bool:
        """Cette jambe passe-t-elle près d'un poste déjà pris, ou son but est-il près d'une jambe déjà faite ?"""
        if not self.picky or not done:
            return False
        last = done[-1]
        both = [(leg, last.a), (last, leg.b)]
        if any(site in self._near_routes[one.a, one.b] | self._near_lines[one.a, one.b] for one, site in both if site not in self.required):
            return True
        if not self._forest:
            return False
        shunned = self._shunned(leg)
        return any(
            (old.a in shunned and old.a not in self.required) or (leg.b in self._shunned(old) and leg.b not in self.required)
            for old in done
        )

    def landmarks(self, stops: Sequence[int], place: int) -> tuple[int, ...]:
        """Places des postes par lesquels on peut construire l'itinéraire de la jambe `place` (0 : du départ au 1),
        si c'est le grand choix du circuit."""
        a, b = stops[place], stops[place + 1]
        if not self._forest or b == FINISH or not self.is_strategic(self.leg(a, b)):
            return ()
        near = self._near_routes[a, b]
        return tuple(k for k, site in enumerate(stops) if site in near)

    def reasons_fr(self, stops: Sequence[int], place: int) -> tuple[str, ...]:
        """Raisons de la jambe, avec celles qui dépendent du reste du circuit."""
        told = tuple(
            f"passe près du poste {k}, {'déjà pris' if k < place else 'à prendre plus tard'} : un repère pour construire l'itinéraire"
            for k in self.landmarks(stops, place)
        )
        leg = self.leg(stops[place], stops[place + 1])
        if self._forest and leg.road_m > ALONG_ROAD_M:
            told = (f"suit une route sur {leg.road_m:.0f} m", *told)
        questions = self.questions(leg)
        if "relief" in questions:
            told = (f"rester à niveau ou monter : {leg.climb_gap_m:.0f} m de montée d'écart", *told)
        if "bassin" in questions:
            told = ("un bassin à passer d'un côté ou de l'autre", *told)
        if "masse" in questions:
            told = ("une grande zone presque impénétrable à contourner d'un côté ou de l'autre", *told)
        after = self.leg(*stops[place + 1:place + 3]) if place + 2 < len(stops) else None
        if after is not None and self.is_dull(leg) and self.sets_up(leg, after):
            told = ("prépare le grand choix qui suit", *told)
        if (found := self.trap(self.leg(*stops[place - 1:place + 1]) if place else None, leg)) is not None:
            told = (reason_fr(found), *told)
        return told + leg.reasons_fr

    @cached_property
    def limits_short_legs(self) -> bool:
        """En vert et en bleu, les jambes courtes sont la règle ; un nombre de postes imposé peut en demander."""
        return self.picky and self._forest and self.spec.color not in (Color.VERT, Color.BLEU) and self.brief.n_controls is None

    def is_short(self, leg: LegEntry) -> bool:
        return self.limits_short_legs and leg.straight_m < SHORT_LEG_M and leg.b not in self.required

    @cached_property
    def homes(self) -> frozenset[int]:
        """Derniers postes possibles : assez près de l'arrivée et, en forêt, au départ d'une main courante qui y
        mène ; à défaut de main courante, assez près ; à défaut, les plus proches."""
        every = self.catalog.to_finish
        if not self.picky:
            return frozenset(every)
        low, high = RUN_IN_M if self._forest else RUN_IN_TOWN_M
        near = {a for a, leg in every.items() if leg.straight_m >= low and leg.route_m <= high}
        along = {a for a in near if every[a].line_share >= RUN_IN_LINE_SHARE} if self._forest else set()
        beyond = sorted((leg.route_m, a) for a, leg in every.items() if leg.route_m > high)
        nearest = {a for _, a in beyond[:NEAREST_HOMES]} or set(every)
        return frozenset((along or near or nearest) | (every.keys() & set(self.required[-1:])))

    @cached_property
    def long_legs(self) -> LongLegs | None:
        """None en sprint et aux niveaux où l'on ne cherche pas encore de grands choix d'itinéraires."""
        return LONG_LEGS.get(self.spec.fmt) if self.spec.color in (Color.ORANGE, Color.VIOLET, Color.NOIR) else None

    @cached_property
    def likely_length_m(self) -> float:
        """Longueur, sous le trait, d'un circuit de la durée ou de l'effort demandés sur ce terrain. `max_length_m` est bien
        plus grande avec une catégorie : elle suppose une course en ligne droite sur la route."""
        rate = [self.target.cost(leg) / leg.straight_m for leg in self.catalog.legs.values() if leg.straight_m > 0]
        return min(self.target.max_length_m, self.target.high / float(np.median(rate))) if rate else self.target.max_length_m

    def is_long(self, leg: LegEntry) -> bool:
        kind = self.long_legs
        return kind is not None and leg.straight_m >= min(kind.from_m, kind.share * self.likely_length_m)

    def is_strategic(self, leg: LegEntry) -> bool:
        """Longue, et avec un vrai choix d'itinéraire qui ne se résume pas à suivre un chemin."""
        return self.is_long(leg) and leg.straight_m <= self.long_legs.max_share * self.likely_length_m \
            and leg.choice >= MIN_CHOICE and not leg.easy

    def long_weight(self, leg: LegEntry) -> int:
        """Ce que pèse une jambe parmi les grands choix cherchés : une très grande, en longue distance, en vaut deux."""
        if not self.is_strategic(leg):
            return 0
        return 1 + (self.long_legs.at_most is None and leg.straight_m >= VERY_LONG_SHARE * self.likely_length_m)

    def is_late_choice(self, leg: LegEntry, done: float) -> bool:
        """Un grand choix qui se termine dans le dernier tiers du circuit. `done` : durée ou effort au bout de cette jambe."""
        late = LATE_SHARE * (self.target.low + self.target.high) / 2
        return self.long_legs is not None and self.long_legs.decisive_late and done >= late and self.is_strategic(leg)

    def misplaced_long(self, legs: Sequence[LegEntry]) -> int:
        """Longues jambes de trop, sans vrai choix, placées dès le départ ou suivies d'une jambe presque aussi longue.
        `legs` : sans la liaison vers l'arrivée. Un poste imposé peut en demander une."""
        if self.long_legs is None or not self.picky:
            return 0
        long = [self.is_long(leg) and leg.b not in self.required for leg in legs]
        good = [self.is_strategic(leg) for leg in legs]
        limit = self.long_legs.at_most
        return (
            sum(is_long and not is_good for is_long, is_good in zip(long, good, strict=True))
            + (0 if limit is None else max(0, sum(good) - limit))
            + sum(long[:1])
            + sum(two.straight_m > AFTER_LONG_SHARE * one.straight_m for (one, two), is_long in zip(pairwise(legs), long, strict=False) if is_long)
        )

    def crowd(self, controls: Sequence[int]) -> tuple[set[int], bool]:
        """Places des postes trop groupés, et si ce groupe est permis : en sprint, une fois, des postes qui se suivent."""
        close = self.neighbours[np.ix_(controls, controls)]
        places = set(np.flatnonzero(close[close.sum(axis=1) > self.max_cluster].any(axis=0)).tolist())
        allowed = self.max_group is not None and max(places, default=0) - min(places, default=0) < self.max_group
        return places, not places or allowed

    def tangles(self, stops: Sequence[int]) -> bool:
        """Le petit amas de postes déboussole-t-il ? « J'aurais mis ces postes dans un même secteur, et je les aurais fait
        se croiser » (traceur, 28 décembre 2026) : on passe droit de l'un à l'autre, et les traits se coupent."""
        places, allowed = self.crowd([s for s in stops if s not in (START, FINISH)])
        if not places or not allowed:
            return False
        shift = int(stops[0] == START)
        first, last = min(places) + shift, max(places) + shift
        legs = [self.leg(a, b) for a, b in pairwise(stops[max(0, first - 1):last + 2])]
        inside = legs[int(first > 0):][:last - first]
        if any(leg.route_m > SAME_SECTOR * leg.straight_m for leg in inside):
            return False
        return any(self.lines_cross(one, two) for k, one in enumerate(legs) for two in legs[k + 2:])

    def loose_group(self, stops: Sequence[int]) -> bool:
        """Un petit amas permis, mais qui ne déboussole personne."""
        return bool(self.max_group) and bool(self.crowd([s for s in stops if s not in (START, FINISH)])[0]) and not self.tangles(stops)

    def n_assets(self, stops: Sequence[int]) -> int:
        """Ce que l'application cherche à offrir quand la carte s'y prête : les longues jambes à vrai choix, un
        contournement, un choix entre le flanc et le chemin, les postes de la zone la plus riche en petit relief, en
        forêt ; le petit amas d'un sprint, s'il déboussole ; les pièges d'un sprint orange."""
        legs = [self.leg(a, b) for a, b in pairwise(stops[:-1])]
        long, questions = sum(map(self.long_weight, legs)), frozenset().union(*map(self.questions, legs))
        long = min(long, self.long_legs.wanted if self.long_legs else 0)
        done = accumulate(map(self.target.cost, legs))
        late = any(self.is_late_choice(leg, total) for leg, total in zip(legs, done, strict=True))
        return long + late + len(questions) + self.tangles(stops) + self.n_fine(stops[1:-1]) + self.n_traps(legs)

    def n_unwanted(self, stops: Sequence[int]) -> int:
        """Combien de choses l'application évite de proposer dans ce circuit, dont toutes les jambes existent."""
        legs = [self.leg(a, b) for a, b in pairwise(stops)]
        short = [self.is_short(leg) for leg in legs[:-1]]
        return (
            sum(self.folds_back(one.a, one.b, two.b) or self.comes_back(one, two) for one, two in pairwise(legs))
            + max(0, sum(short) - MAX_SHORT_LEGS)
            + sum(two and one.straight_m < LONG_BEFORE_SHORT_M for one, two in zip(legs, short[1:], strict=False))
            + (stops[-2] not in self.homes)
            + self.misplaced_long(legs[:-1])
            + sum(map(self.follows_road, legs))
            + sum(map(self.follows_street, legs))
            + len(self.easy.intersection(stops[1:-2]))
            + len(self.at_finish.intersection(stops[1 + self.first_at_finish:-2]))
            + sum(map(self.passes_finish, legs))
            + self.n_flat_runs(legs)
            + sum(self.goes_round(legs[:k], leg) for k, leg in enumerate(legs))
            + self.reruns_too_much(legs)
            + max(0, len(self.outside.intersection(stops[1:-1])) - MAX_OUTSIDE)
            + sum(map(self.led_by_path, legs[:-2]))
            + sum(self.passes_by(legs[:k], leg) for k, leg in enumerate(legs))
        )

    @cached_property
    def bearing(self) -> np.ndarray:
        """Direction du trait de chaque poste vers chaque autre, en degrés depuis le nord."""
        east, north = (self.xy[None] - self.xy[:, None]).transpose(2, 0, 1)
        return np.degrees(np.arctan2(east, north)) % 360

    def lines_cross(self, one: LegEntry, two: LegEntry) -> bool:
        """Les traits de ces deux jambes se coupent-ils sur la carte ? Permis, mais à éviter à intérêt égal."""
        if {one.a, one.b} & {two.a, two.b}:
            return False
        a, b, c, d = (self.xy[i].tolist() for i in (one.a, one.b, two.a, two.b))
        return _side(a, b, c) != _side(a, b, d) and _side(c, d, a) != _side(c, d, b)

    def untidy(self, one: LegEntry, two: LegEntry) -> bool:
        """En forêt, deux traits qui se coupent gênent la lecture. En sprint, de petites boucles qui se croisent
        sont bienvenues (IOF, Guidelines for Sprint Course Planning, p. 25). Une grande jambe à vrai choix peut être coupée :
        elle l'est dans trois des sept exemples donnés par le traceur le 28 décembre 2026."""
        return self._forest and self.lines_cross(one, two) and not (self.is_strategic(one) or self.is_strategic(two))

    def is_dull(self, leg: LegEntry) -> bool:
        """En forêt : trop facile pour le niveau, ou assez longue et sans choix. En sprint : ni choix, ni sortie de
        poste trompeuse."""
        if self._forest or leg.b == FINISH:
            plain = self.long_legs is not None and leg.b != FINISH and leg.straight_m >= HALF_LONG_M
            on_path = self.spec.color in (Color.VIOLET, Color.NOIR) and leg.path_m >= DULL_PATH_SHARE * leg.route_m
            return leg.easy or ((plain or on_path) and leg.b != FINISH and leg.choice < DULL_CHOICE)
        return leg.choice < DULL_CHOICE and angle(leg.exit_bearing_deg, self.bearing[leg.a, leg.b]) < DULL_EXIT_DEG

    @property
    def max_setups(self) -> int:
        """Combien de jambes faibles un circuit peut avoir pour préparer un grand choix : une en sprint et en moyenne distance, deux en
        longue. En sprint : « si le poste 13 est là pour améliorer la qualité du futur 13-14, pourquoi pas, sinon bof »
        (traceur, 28 décembre 2026)."""
        return min(self.long_legs.wanted, MAX_SETUPS) if self.long_legs else int(not self._forest)

    def sets_up(self, one: LegEntry, two: LegEntry) -> bool:
        """La jambe `one`, courte, amène au départ du grand choix `two`, bien plus long : on ne lui reproche pas d'être faible."""
        great = self.is_strategic(two) if self._forest else two.choice >= MIN_CHOICE and two.b != FINISH
        return great and one.straight_m <= SETUP_SHARE * two.straight_m

    def n_flaws(self, legs: Sequence[LegEntry]) -> int:
        """Traits qui se croisent, postes sans changement de direction, jambes sans intérêt pour le niveau, sauf
        celle qui prépare un grand choix."""
        crossed = sum(self.untidy(one, two) for k, one in enumerate(legs) for two in legs[k + 2:])
        straight = sum(self.goes_straight(one.a, one.b, two.b) for one, two in pairwise(legs))
        excused = sum(self.is_dull(one) and self.sets_up(one, two) for one, two in pairwise(legs))
        # Une ou deux fois par circuit, pas plus : « le mieux étant d'avoir le max d'interpostes top » (traceur, même jour).
        stops = (legs[0].a, *(leg.b for leg in legs)) if legs else ()
        return crossed + straight + self.loose_group(stops) + sum(map(self.is_dull, legs)) - min(excused, self.max_setups)

    def crossings(self, one: LegEntry, two: LegEntry) -> int:
        """Combien de fois deux itinéraires passent d'un côté à l'autre l'un de l'autre."""
        key = ((one.a, one.b), (two.a, two.b))
        if key not in self._crossings:
            self._crossings[key] = self._crossings[key[::-1]] = count_crossings(self._line(one), self._line(two))
        return self._crossings[key]

    def _line(self, leg: LegEntry) -> LineString:
        key = leg.a, leg.b
        if key not in self._lines:
            self._lines[key] = LineString(leg.route_xy)
        return self._lines[key]

    # --- Vérification d'un circuit entier ---

    def violations(self, stops: Sequence[int]) -> list[CourseViolation]:
        """Tout ce qui ne va pas. `stops` : départ, postes, arrivée. Cette vérification ne partage pas
        ses calculs avec l'assembleur, pour servir de contrôle."""
        r, stops = self.rules, list(stops)
        controls = stops[1:-1]
        found = []

        def refuse(rule: str, detail: str, source: str, *places: int) -> None:
            found.append(CourseViolation(rule, detail, source, places))

        legs = [self.leg(a, b) for a, b in pairwise(stops)]
        for k, leg in enumerate(legs):
            if leg is None:
                refuse(LEG, f"Jambe {k + 1} : elle ne convient pas en {self.spec.color.value}.", "niveau", k, k + 1)

        for i, a in enumerate(stops[:-1]):
            for j in range(i + 1, len(stops) - 1):
                b = stops[j]
                names = f"{_name(i)} et {_name(j)}"
                if a == b:
                    refuse(SPACING, f"Le poste {i} revient au poste {j}.", r.min_spacing_m.source_fr, i, j)
                    continue
                gap = math.dist(self.catalog.sites[a].xy, self.catalog.sites[b].xy)
                similar = self.catalog.sites[a].label_fr == self.catalog.sites[b].label_fr
                run = self.catalog.near_run_m.get((min(a, b), max(a, b)), math.inf)
                if gap < r.min_spacing_m.value:
                    refuse(SPACING, f"{names} sont à {gap:.0f} m : {r.min_spacing_m.value} m au moins.", r.min_spacing_m.source_fr, i, j)
                elif similar and r.min_spacing_similar_m.value and gap < r.min_spacing_similar_m.value:
                    refuse(
                        SPACING, f"{names} sont à {gap:.0f} m sur des éléments semblables : "
                        f"{r.min_spacing_similar_m.value} m au moins.", r.min_spacing_similar_m.source_fr, i, j,
                    )
                elif r.min_run_m.value and run < r.min_run_m.value:
                    refuse(
                        RUN, f"{names} sont à {run:.0f} m en courant : {r.min_run_m.value} m au moins.",
                        r.min_run_m.source_fr, i, j,
                    )

        crowds = {}
        for k in range(1, len(stops) - 1):
            before, after = legs[k - 1], legs[k]
            # Le balisage vers l'arrivée impose la sortie du dernier poste : rien à y redire.
            if before and after and stops[k + 1] != FINISH and self.turns_back(before, after):
                refuse(
                    TURN_BACK, f"Au {_name(k).lower()}, on repart par où l'on est arrivé.", r.min_turn_back_deg.source_fr, k,
                )
            around = [
                m for m in range(1, len(stops) - 1)
                if math.dist(self.catalog.sites[stops[m]].xy, self.catalog.sites[stops[k]].xy) <= r.cluster_radius_m.value
            ]
            if len(around) > self.max_cluster:
                crowds[k] = around
        group = sorted({m for around in crowds.values() for m in around})
        if group and not (self.max_group and group[-1] - group[0] < self.max_group):
            once = f", sauf une fois {self.max_group} postes qui se suivent" if self.max_group else ""
            for k, around in crowds.items():
                refuse(
                    CLUSTER, f"{len(around)} postes à moins de {r.cluster_radius_m.value} m du {_name(k).lower()} : "
                    f"{self.max_cluster} au plus{once}.", r.max_cluster.source_fr, *around,
                )

        drawn = [(k, leg) for k, leg in enumerate(legs) if leg is not None]
        met = [
            (k, m, n) for x, (k, one) in enumerate(drawn) for m, two in drawn[x + 1:]
            if m > k + 1 and two.b != FINISH and (n := count_crossings(LineString(one.route_xy), LineString(two.route_xy)))
        ]
        if (total := sum(n for *_, n in met)) > self.max_crossings:
            which = ", ".join(f"{k + 1} et {m + 1}" for k, m, _ in met)
            refuse(CROSSINGS, f"{total} croisements entre les jambes ({which}) : {self.max_crossings} au plus.", r.max_crossings.source_fr)

        if None not in legs:
            total = sum(map(self.target.cost, legs))
            if not self.target.low <= total <= self.target.high:
                show, climbs = self.target.show, self.target.kind == "effort" and any(leg.climb_m for leg in legs)
                refuse(
                    LENGTH,
                    f"Le circuit fait {show(total)}{', montées comprises (100 m de montée comptent comme 1 km)' if climbs else ''} : "
                    f"il faut {show(self.target.low)} à {show(self.target.high)}.",
                    self.target.source_fr,
                )
            time_s = sum(leg.time_s for leg in legs)
            if self.too_long(time_s):
                limit = self.spec.param("max_time_min")
                refuse(MAX_TIME, f"{time_s / 60:.0f} min pour le vainqueur : {limit.value} min au plus.", limit.source_fr)
            low, high = self.count_range(sum(leg.route_m for leg in legs))
            if not low <= len(controls) <= high:
                source = "demande du traceur" if self.brief.n_controls else "choix du plan"
                refuse(COUNT, f"{len(controls)} postes : il en faut {low} à {high} pour cette longueur.", source)

        n = sum(leg.n_midleg_line_changes for leg in legs[:-1] if leg)
        if self.max_line_changes is not None and n > self.max_line_changes:
            refuse(
                LINE_CHANGES, f"{n} changements de ligne entre deux postes : {self.max_line_changes} au plus.",
                self.spec.param("max_midleg_line_changes_course").source_fr,
            )
        without = sum(not leg.has_catching for leg in legs[:-1] if leg)
        if without < (needed := self.needed_without_catching(len(controls))):
            refuse(
                CATCHING, f"{without} postes sur {len(controls)} sans ligne d'arrêt : il en faut {needed}.",
                self.spec.param("catching_absent_min_share").source_fr,
            )
        places = [stops.index(i) if i in stops else None for i in self.required]
        if None in places or places != sorted(places):
            refuse(REQUIRED, "Les postes imposés doivent être tous présents, dans l'ordre demandé.", "demande du traceur")
        return found

    def count_range(self, run_m: float) -> tuple[int, int]:
        """Nombre de postes attendu pour un circuit où l'on court cette distance, si le traceur ne l'a pas dit."""
        if self.brief.n_controls:
            return self.brief.n_controls
        low, high = self.spec.mean_leg_m
        return max(1, math.ceil(run_m / high) - 1), max(1, math.floor(run_m / low) - 1)

    def too_long(self, time_s: float) -> bool:
        """Au-delà de la durée maximale des jeunes. Avec une catégorie, son temps du vainqueur suffit."""
        limit = self.spec.get("max_time_min") if self._forest else None
        return self.target.kind != "temps" and limit is not None and time_s > limit * 60

    @property
    def max_line_changes(self) -> int | None:
        return self.spec.get("max_midleg_line_changes_course") if self._forest else None

    def needed_without_catching(self, n_controls: int) -> int:
        """Postes sans ligne d'arrêt qu'il faut à ce niveau (un tiers est écrit 0,333)."""
        share = self.spec.get("catching_absent_min_share") if self._forest else None
        return math.ceil(round(share * n_controls, 1)) if share else 0

    @property
    def _forest(self) -> bool:
        return self.spec.fmt.domain == "forest"

    # --- Note ---

    @cached_property
    def cell(self) -> np.ndarray:
        """Case de chaque emplacement, dans une grille posée sur la zone utile."""
        low, high = self.xy.min(axis=0), self.xy.max(axis=0)
        n = self.score.cells
        col = np.minimum(((self.xy - low) / np.maximum(high - low, 1e-9) * n).astype(int), n - 1)
        return col[:, 1] * n + col[:, 0]

    @cached_property
    def useful_cells(self) -> int:
        """Cases où un poste est possible."""
        return max(1, len(set(self.cell[2:].tolist())))

    def parts(self, legs: Sequence[LegEntry]) -> dict[str, float]:
        """Composantes de la note, 0 à 1. `legs` : sans la liaison vers l'arrivée."""
        c = self.score
        interest = sorted((leg.interest for leg in legs), reverse=True)
        top = interest[:math.ceil(len(interest) * c.top_share)]
        mean = sum(leg.straight_m for leg in legs) / len(legs)
        spread = math.sqrt(sum((leg.straight_m - mean) ** 2 for leg in legs) / len(legs)) / mean
        turns = [
            angle(two.exit_bearing_deg, one.approach_bearing_deg) >= c.turn_deg
            for one, two in pairwise(legs)
        ]
        cells = {int(self.cell[leg.b]) for leg in legs}
        return {
            "sommet": sum(top) / len(top),
            "fond": sum(interest) / len(interest),
            "variete": 0.5 * min(1.0, spread / c.full_length_variation) + (0.5 * sum(turns) / len(turns) if turns else 0.0),
            "couverture": len(cells) / self.useful_cells,
        }

    def total(self, parts: Mapping[str, float]) -> float:
        return sum(self.score.weights[name] * value for name, value in parts.items())

    def course(self, stops: Sequence[int]) -> Course:
        """Le circuit, sa note et ses avertissements. Toutes ses jambes doivent exister."""
        legs = tuple(self.leg(a, b) for a, b in pairwise(stops))
        parts = self.parts(legs[:-1])
        run = sum(leg.route_m for leg in legs)
        climb = None if any(leg.climb_m is None for leg in legs) else sum(leg.climb_m for leg in legs)
        limit = self.levels.climb_limit
        warnings = [*self.catalog.warnings, *self.target.warnings]
        if climb is None:
            warnings.append("Relief inconnu : les montées ne sont pas comptées.")
        elif climb > limit.max_share * run:
            warnings.append(
                f"{climb:.0f} m de montée, soit {100 * climb / run:.1f} % de la distance à courir : ".replace(".", ",")
                + f"{limit.max_share:.0%} au plus sont recommandés ({limit.citation.ref_fr})."
            )
        return Course(
            stops=tuple(stops), site_ids=tuple(self.catalog.sites[i].id for i in stops), legs=legs,
            length_m=sum(leg.straight_m for leg in legs), run_m=run, climb_m=climb, time_s=sum(leg.time_s for leg in legs) * self.target.factor,
            score=self.total(parts), parts=MappingProxyType(parts), warnings=tuple(warnings),
        )


def angle(a_deg: float, b_deg: float) -> float:
    gap = abs(a_deg - b_deg) % 360
    return min(gap, 360 - gap)


def _side(a: Sequence[float], b: Sequence[float], p: Sequence[float]) -> bool:
    return (b[0] - a[0]) * (p[1] - a[1]) > (b[1] - a[1]) * (p[0] - a[0])


def _name(place: int) -> str:
    return "Départ" if place == 0 else f"Poste {place}"


def count_crossings(one: LineString, two: LineString) -> int:
    """Croisements de deux itinéraires. Se toucher, ou partager un chemin puis repartir du même côté,
    n'est pas se croiser ; le partager puis repartir de l'autre côté l'est, une fois."""
    if not one.intersects(two):
        return 0
    shared = one.buffer(_SAME_PLACE_M).intersection(two.buffer(_SAME_PLACE_M))
    return sum(_swaps(one, two, zone) for zone in shapely.get_parts(shared) if zone.area > 0)


def _swaps(one: LineString, two: LineString, zone: shapely.Polygon) -> bool:
    """Les deux itinéraires traversent-ils la zone commune en changeant de côté ?"""
    ring = LineString(zone.exterior.coords)
    ends = []
    for line in (one, two):
        met = [p for p in shapely.get_parts(line.intersection(ring)) if p.geom_type == "Point"]
        if len(met) < 2:
            return False               # l'un des deux part de là, ou y finit
        met.sort(key=line.project)
        ends.append(sorted((ring.project(met[0]), ring.project(met[-1]))))
    (a, b), (c, d) = ends
    return (a < c < b) != (a < d < b)
