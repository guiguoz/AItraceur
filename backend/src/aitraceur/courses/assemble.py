"""Assemblage des circuits à partir du catalogue de jambes (étape 6.6) : recherche en faisceau."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

import numpy as np

from aitraceur.courses.constraints import (
    AFTER_LONG_SHARE,
    FINE_WANTED,
    LONG_BEFORE_SHORT_M,
    MAX_FLAT_LEGS,
    MAX_OUTSIDE,
    MAX_SHORT_LEGS,
    TRAPS_WANTED,
    Rulebook,
)
from aitraceur.courses.model import Course, CourseBrief
from aitraceur.legs.catalog import FINISH, START, LegCatalog, LegEntry
from aitraceur.levels.formats import Format


@dataclass(frozen=True)
class AssembleConfig:
    """source="implementation" """

    beam_width: int = 200
    expand: int = 12                 # successeurs gardés par état
    per_sector: int = 4              # dont, au plus, par secteur de direction
    sectors: int = 8
    temperature: float = 0.0         # 0 : toujours les meilleurs ; plus : tirage (expérience 6.9)
    max_similarity: float = 0.6      # entre deux propositions (indice de Jaccard des postes)
    novelty: float = 0.1             # prime à une jambe qui mène dans une case encore vide
    per_place: int = 5               # états gardés pour un même dernier poste et une même tranche
    slices: int = 12                 # tranches de longueur, sur toute la fourchette
    reuse_cost: float = 0.3          # note retirée à un circuit qui reprend les postes d'un autre
    long_leg_cost: float = 2.0       # note retirée à un état dont les jambes sont trop longues en moyenne
    open_cost: float = 1.0           # note retirée par part manquante de postes sans ligne d'arrêt (violet)
    drawing_cost: float = 0.02       # note retirée par défaut du tracé (`Rulebook.n_flaws`)
    asset_gain: float = 0.06         # note ajoutée par atout (`Rulebook.n_assets`)
    basin_gain: float = 0.12         # pour un choix d'une rive à l'autre : « il aurait fallu » l'exploiter (traceur, 28/12/2026)
    trap_gain: float = 0.08          # par jambe piège d'un sprint orange, trois au plus (`Rulebook.n_traps`)
    fine_gain: float = 0.03          # et par poste dans la zone la plus riche en petit relief, trois au plus
    asset_pull: float = 0.3          # intérêt ajouté à une jambe qui en apporte un, pour qu'elle soit essayée
    shared_cost: float = 0.3         # par part du circuit déjà courue (`Rulebook.shared_m`), en ville
    max_candidates: int = 400


LATE_LURE = 0.5                      # part du circuit d'où l'on cherche le grand choix de la fin (implementation)
LURE_SHARE = 0.12                    # part du circuit à laquelle une telle jambe se fait déjà sentir (implementation)
DEFAULT_ASSEMBLE = AssembleConfig()


@dataclass(frozen=True)
class Assembly:
    courses: tuple[Course, ...]
    reason_fr: str | None = None     # pourquoi il n'y a pas de circuit, ou pourquoi il en manque


@dataclass(frozen=True)
class _State:
    stops: tuple[int, ...]
    legs: tuple[LegEntry, ...]
    cost: float
    blocked: np.ndarray              # postes qu'on ne peut plus ajouter
    near: np.ndarray                 # nombre de postes déjà posés autour de chacun
    n_required: int
    n_changes: int
    n_crossings: int                 # entre itinéraires, pour la règle
    n_flaws: int                     # défauts du tracé (`Rulebook.n_flaws`)
    n_short: int                     # jambes très courtes
    n_long: int                      # longues jambes à vrai choix (`Rulebook.long_weight`)
    late: bool                       # en a une dans le dernier tiers (`Rulebook.is_late_choice`)
    has_group: bool                  # a déjà son petit amas de postes
    n_fine: int                      # postes dans la zone la plus riche en petit relief
    n_traps: int                     # jambes pièges, selon la direction d'arrivée au poste (`Rulebook.trap`)
    questions: frozenset[str]        # ce que le circuit a déjà donné à trancher (`Rulebook.questions`)
    n_setups: int                    # jambes faibles pardonnées parce qu'elles préparent un grand choix
    cells: frozenset[int]
    shared_m: float                  # longueur déjà courue une première fois (`Rulebook.shared_m`)


class _Exits:
    """Jambes qui partent d'un poste, en tableaux."""

    def __init__(self, legs: Sequence[LegEntry], cost: Callable[[LegEntry], float], book: Rulebook, n_sectors: int) -> None:
        self.legs = legs
        self.to = np.array([leg.b for leg in legs], int)
        self.cost = np.array([cost(leg) for leg in legs], float)
        self.interest = np.array([leg.interest for leg in legs], float)
        self.open = np.array([not leg.has_catching for leg in legs], bool)
        self.short = np.array([book.is_short(leg) for leg in legs], bool)
        self.straight_m = np.array([leg.straight_m for leg in legs], float)
        self.long = np.array([book.is_long(leg) for leg in legs], bool)
        self.strategic = np.array([book.is_strategic(leg) for leg in legs], bool)
        last = [book.catalog.to_finish[leg.b] if leg.b in book.homes else None for leg in legs]
        self.home_cost = np.array([math.nan if leg is None else cost(leg) for leg in last], float)
        asked = [book.questions(leg) for leg in legs]
        self.asks = {name: np.array([name in found for found in asked], bool) for name in ("masse", "relief", "bassin")}
        self.fine = np.isin(self.to, list(book.catalog.fine))
        self.baits = np.array([book.may_trap(leg) for leg in legs], bool)
        self.exit_deg = np.array([leg.exit_bearing_deg for leg in legs], float)
        self.sector = (self.exit_deg / 360 * n_sectors).astype(int) % n_sectors


class Assembler:
    def __init__(self, book: Rulebook, config: AssembleConfig = DEFAULT_ASSEMBLE) -> None:
        self.book, self.config, self.catalog = book, config, book.catalog
        self.cost = book.target.cost
        leaving = defaultdict(list)
        for (a, _), leg in self.catalog.legs.items():
            if not book.follows_road(leg) and not book.follows_street(leg) and not book.passes_finish(leg) and leg.b not in book.easy - book.homes:
                leaving[a].append(leg)
        self.exits = {a: _Exits(legs, self.cost, book, config.sectors) for a, legs in leaving.items()}
        # Aucune jambe ne coûte moins, par mètre à vol d'oiseau : de quoi borner ce qui reste à courir.
        every = [*self.catalog.legs.values(), *self.catalog.to_finish.values()]
        self.rate = min((self.cost(leg) / leg.straight_m for leg in every if leg.straight_m > 0), default=0.0)
        self.to_go = self._to_go()
        self.reached = 0.0
        few = book.brief.n_controls
        self.max_mean_leg_m = book.target.max_length_m / (few[0] + 1) if few else book.spec.mean_leg_m[1]
        crowded = book.neighbours.sum(axis=1) > book.max_cluster
        self.n_long_wanted = book.long_legs.wanted if book.long_legs else 0
        self.max_long = book.long_legs.at_most if book.long_legs else None
        self.wants_late = book.long_legs is not None and book.long_legs.decisive_late
        self.late_from = LATE_LURE * (book.target.low + book.target.high) / 2
        self.groups = book.neighbours & crowded & crowded[:, None]      # paires d'où un petit amas peut naître
        self.lures = self._lures()
        self.avoided = {i for i, s in enumerate(self.catalog.sites) if s.id in set(book.brief.avoid_ids)}

    def _lures(self) -> dict[str, np.ndarray]:
        """Pour chaque question à poser au coureur, combien un poste est près du départ d'une jambe qui la pose : de 1, sur
        place, à 0. Sans ce repère, la recherche passe à côté des quelques jambes qui traversent un bassin."""
        starts = defaultdict(set)
        for exits in self.exits.values():
            for leg in exits.legs:
                if not self.book.is_dull(leg):
                    for name in self.book.questions(leg):
                        starts[name].add(leg.a)
        reach = LURE_SHARE * self.book.target.max_length_m
        return {name: np.clip(1 - self.book.dist[:, sorted(found)].min(axis=1) / reach, 0, 1) for name, found in starts.items()}

    def _to_go(self) -> list[np.ndarray]:
        """Coût minimal de chaque poste à l'arrivée, selon le nombre de postes imposés déjà pris."""
        dist, required = self.book.dist, self.book.required
        rows = [dist[:, FINISH]]
        for rank in reversed(required):
            rows.append(dist[:, rank] + rows[-1][rank])
        return [self.rate * row for row in reversed(rows)]

    def run(self, rng: np.random.Generator, used: Counter | None = None) -> list[tuple[float, tuple[int, ...]]]:
        """Circuits trouvés, du mieux noté au moins bien. `used` : postes des propositions déjà
        retenues, à éviter."""
        n = len(self.catalog.sites)
        blocked = self.book.too_close[START].copy()
        blocked[[START, FINISH, *self.avoided]] = True
        beam = [_State((START,), (), 0.0, blocked, np.zeros(n, int), 0, 0, 0, 0, 0, 0, False, False, 0, 0, frozenset(), 0, frozenset(), 0.0)]
        found: dict[frozenset[int], tuple[float, tuple[int, ...]]] = {}
        limit = self.book.brief.n_controls[1] if self.book.brief.n_controls else n
        while beam and len(beam[0].stops) <= limit:
            grown = [new for state in beam for new in self._grow(state, rng)]
            noted = sorted(((self._note(s, used), s.stops, s) for s in grown), key=lambda x: (-x[0], x[1]))
            for note, _, state in noted:
                if (stops := self._finish(state)) is not None:
                    key, home = frozenset(stops), self.catalog.to_finish[stops[-2]]
                    more = sum(self.book.untidy(leg, home) for leg in state.legs) + self.book.loose_group(stops)
                    total = note - self._lured(state) - self.config.drawing_cost * more
                    if key not in found or found[key][0] < total:
                        found[key] = total, stops
            beam = self._keep(noted)
        return sorted(found.values(), key=lambda x: (-x[0], x[1]))[:self.config.max_candidates]

    def _note(self, state: _State, used: Counter | None) -> float:
        note = self.book.total(self.book.parts(state.legs))
        # Des jambes trop longues mèneraient à un circuit qui manque de postes.
        # Le grand détour d'une rive à l'autre est voulu : il compte comme une jambe ordinaire.
        run = sum(min(leg.route_m, self.max_mean_leg_m) if "bassin" in self.book.questions(leg) else leg.route_m for leg in state.legs)
        extra = run / len(state.legs) / self.max_mean_leg_m - 1
        if extra > 0:
            note -= self.config.long_leg_cost * extra
        note -= self.config.open_cost * self._late(state) + self.config.drawing_cost * state.n_flaws
        note += self.config.asset_gain * (min(state.n_long, self.n_long_wanted) + state.late + state.has_group + len(state.questions - {"bassin"}))
        note += self.config.basin_gain * ("bassin" in state.questions)
        note -= self.config.shared_cost * state.shared_m / sum(leg.route_m for leg in state.legs)
        note += self.config.trap_gain * min(state.n_traps, TRAPS_WANTED)
        note += self._lured(state) + self.config.fine_gain * min(state.n_fine, FINE_WANTED)
        if used:
            note -= self.config.reuse_cost * sum(used[i] > 0 for i in state.stops[1:]) / (len(state.stops) - 1)
        return note

    def _lured(self, state: _State) -> float:
        """Avance donnée à un état qui approche d'une jambe posant une question de plus ; reprise à l'arrivée."""
        close = [lure[state.stops[-1]] for name, lure in self.lures.items() if name not in state.questions]
        return self.config.asset_gain / 2 * float(sum(close))

    def _late(self, state: _State) -> float:
        """Part des postes sans ligne d'arrêt qui manque encore. Sans ce rappel, la recherche s'aperçoit
        à l'arrivée seulement qu'elle n'en a pas pris assez."""
        n = len(state.legs)
        needed = self.book.needed_without_catching(n)
        return max(0, needed - sum(not leg.has_catching for leg in state.legs)) / n if needed else 0.0

    def _grow(self, state: _State, rng: np.random.Generator) -> list[_State]:
        last, book, config = state.stops[-1], self.book, self.config
        exits = self.exits.get(last)
        if exits is None:
            return []
        fits = state.cost + exits.cost + self.to_go[state.n_required][exits.to] <= book.target.high
        ok = ~state.blocked[exits.to]
        for rank in book.required[state.n_required:]:
            ok &= exits.to != rank                         # chacun à son tour
        if state.n_required < len(book.required):
            due = book.required[state.n_required]
            after = self.to_go[state.n_required + 1][due]
            ok |= (exits.to == due) & ~state.blocked[due]
            fits |= (exits.to == due) & (state.cost + exits.cost + after <= book.target.high)
        ok &= fits
        if state.legs:
            back = np.abs((exits.exit_deg - state.legs[-1].approach_bearing_deg) % 360 - 180)
            ok &= back >= book.rules.min_turn_back_deg.value
            line = np.abs((book.bearing[last, exits.to] - book.bearing[last, state.stops[-2]] + 180) % 360 - 180)
            ok &= line >= book.min_line_angle_deg
            if state.n_short == MAX_SHORT_LEGS or state.legs[-1].straight_m < LONG_BEFORE_SHORT_M:
                ok &= ~exits.short
        if book.picky:
            room = bool(state.legs) and (self.max_long is None or state.n_long < self.max_long)
            fine = ~exits.long | (exits.strategic & room)
            if state.legs and book.is_long(state.legs[-1]):
                fine &= exits.straight_m <= AFTER_LONG_SHARE * state.legs[-1].straight_m
            ok &= fine | np.isin(exits.to, book.required)
        rank = np.flatnonzero(ok)
        if not len(rank):
            return []
        fresh = np.array([int(book.cell[b]) not in state.cells for b in exits.to[rank]])
        value = exits.interest[rank] + config.novelty * fresh
        if state.legs and self._late(state) > 0:
            value = value + config.open_cost * exits.open[rank]
        if state.n_long < self.n_long_wanted or (self.wants_late and not state.late and state.cost >= self.late_from):
            value = value + config.asset_pull * exits.strategic[rank]
        if book.max_group and not state.has_group:
            value = value + config.asset_pull * self.groups[last, exits.to[rank]]
        for name, asks in exits.asks.items():
            if name not in state.questions:
                value = value + config.asset_pull * asks[rank]
                if name in self.lures:
                    value = value + config.asset_pull / 2 * self.lures[name][exits.to[rank]]
        if state.n_traps < TRAPS_WANTED and exits.baits[rank].any():
            before = state.legs[-1] if state.legs else None
            value = value + config.asset_pull * np.array([exits.baits[k] and book.trap(before, exits.legs[k]) is not None for k in rank.tolist()])
        if state.n_fine < FINE_WANTED:
            value = value + config.asset_pull * exits.fine[rank]
        if config.temperature > 0:                         # tirage de Gumbel : proba ∝ exp(valeur ÷ T)
            value = value / config.temperature + rng.gumbel(size=len(value))
        chosen, per_sector = [], Counter()
        due = book.required[state.n_required] if state.n_required < len(book.required) else None
        order = rank[np.lexsort((exits.to[rank], -value))]
        if due is not None:                                # le poste imposé passe toujours
            order = [*(k for k in order if exits.to[k] == due), *(k for k in order if exits.to[k] != due)]
        # Un dernier poste possible, quand la longueur y est, passe aussi : il y en a peu, et ils sont souvent faciles.
        total = state.cost + exits.cost + exits.home_cost
        ends = (total >= book.target.low) & (total <= book.target.high)
        for k in order:
            full = len(chosen) >= config.expand or per_sector[exits.sector[k]] == config.per_sector
            if full and exits.to[k] != due and not ends[k]:
                continue
            if (new := self._add(state, exits.legs[k], float(exits.cost[k]), due)) is not None:
                per_sector[exits.sector[k]] += 1
                chosen.append(new)
        return chosen

    def _add(self, state: _State, leg: LegEntry, cost: float, due: int | None) -> _State | None:
        book, b = self.book, leg.b
        if b in book.outside and len(book.outside.intersection(state.stops)) >= MAX_OUTSIDE:
            return None
        if state.stops[-1] in book.easy:                       # bon pour finir, pas au milieu du circuit
            return None
        if len(state.stops) > 1 + book.first_at_finish and state.stops[-1] in book.at_finish:     # de même
            return None
        last = state.legs[-1] if state.legs else None
        if b not in book.required and book.is_flat(leg, last) and len(state.legs) >= MAX_FLAT_LEGS and all(book.flats(state.legs)[-MAX_FLAT_LEGS:]):
            return None
        if book.goes_round(state.legs, leg):
            return None
        if state.legs and book.led_by_path(state.legs[-1]):    # de même
            return None
        if state.legs and (book.comes_back(state.legs[-1], leg) or book.passes_by(state.legs, leg)):
            return None
        changes = state.n_changes + leg.n_midleg_line_changes
        if book.max_line_changes is not None and changes > book.max_line_changes:
            return None
        crossed = state.n_crossings
        for old in state.legs[:-1]:
            crossed += book.crossings(old, leg)
            if crossed > book.max_crossings:
                return None
        flaws = state.n_flaws + book.is_dull(leg) + sum(book.untidy(old, leg) for old in state.legs[:-1])
        setup = False
        if state.legs:
            flaws += book.goes_straight(*state.stops[-2:], b)
            setup = state.n_setups < book.max_setups and book.is_dull(state.legs[-1]) and book.sets_up(state.legs[-1], leg)
            flaws -= setup
        near = state.near + book.neighbours[b]
        blocked = state.blocked | book.too_close[b]
        blocked[b] = True
        grouped = False
        if book.max_group:
            if near[b] > 1:                                # sinon, rien de nouveau
                _places, allowed = book.crowd((*state.stops[1:], b))
                if not allowed:
                    return None
            grouped = not state.has_group and near[state.stops[-1]] > 1 and book.tangles((*state.stops, b))
        else:
            blocked |= near >= book.max_cluster
            for old in (*state.stops[1:], b):              # un amas complet ne reçoit plus personne
                if near[old] > book.max_cluster:
                    return None
                if near[old] == book.max_cluster:
                    blocked |= book.neighbours[old]
        return _State(
            (*state.stops, b), (*state.legs, leg), state.cost + cost, blocked, near,
            state.n_required + (b == due), changes, crossed, flaws, state.n_short + book.is_short(leg),
            state.n_long + book.long_weight(leg), state.late or book.is_late_choice(leg, state.cost + cost), state.has_group or grouped, state.n_fine + (b in book.catalog.fine),
            state.n_traps + (book.trap(last, leg) is not None),
            state.questions | book.questions(leg), state.n_setups + setup,
            state.cells | {int(book.cell[b])}, state.shared_m + sum(book.shared_m(old, leg) for old in state.legs),
        )

    def _finish(self, state: _State) -> tuple[int, ...] | None:
        self.reached = max(self.reached, state.cost)
        last = self.catalog.to_finish.get(state.stops[-1])
        book, n = self.book, len(state.stops) - 1
        if last is None or state.stops[-1] not in book.homes or state.n_required < len(book.required):
            return None
        if book.folds_back(*state.stops[-2:], FINISH) or book.comes_back(state.legs[-1], last) or book.passes_by(state.legs, last) or book.follows_road(last):
            return None
        if book.flats(state.legs)[-1] and state.stops[-1] not in book.required or book.goes_round(state.legs, last):
            return None
        if book.reruns_too_much((*state.legs, last)):
            return None
        total = state.cost + self.cost(last)
        if not book.target.low <= total <= book.target.high:
            return None
        low, high = book.count_range(sum(leg.route_m for leg in (*state.legs, last)))
        if not low <= n <= high:
            return None
        if sum(not leg.has_catching for leg in state.legs) < book.needed_without_catching(n):
            return None
        if book.too_long(sum(leg.time_s for leg in (*state.legs, last))):
            return None
        return (*state.stops, FINISH)

    def _keep(self, noted: Sequence[tuple[float, tuple[int, ...], _State]]) -> list[_State]:
        """Les meilleurs états, sans en laisser trop au même endroit, et en gardant une part du
        faisceau à chaque avancement dans les postes imposés."""
        config, n_required = self.config, len(self.book.required)
        quota = math.ceil(config.beam_width / (n_required + 1))
        width = self.book.target.high / config.slices
        places, progress, seen, kept, spare = Counter(), Counter(), set(), [], []
        for _, _, state in noted:
            same = state.stops[-1], frozenset(state.stops)
            place = state.stops[-1], int(state.cost / width)
            if same in seen or places[place] == config.per_place:
                continue
            seen.add(same)
            places[place] += 1
            if progress[state.n_required] < quota:
                progress[state.n_required] += 1
                kept.append(state)
            else:
                spare.append(state)
        return [*kept, *spare[:config.beam_width - len(kept)]]


def assemble(catalog: LegCatalog, brief: CourseBrief, config: AssembleConfig = DEFAULT_ASSEMBLE) -> Assembly:
    """Les meilleurs circuits, assez différents les uns des autres. Même graine, mêmes circuits."""
    return propose(Rulebook(catalog, brief), config)


def propose(
    book: Rulebook, config: AssembleConfig = DEFAULT_ASSEMBLE, improve: Callable[[Course], Course] | None = None,
) -> Assembly:
    """`improve` : retouche d'un circuit (étape 6.7), gardée s'il reste différent des précédents."""
    found = _propose(book, config, improve)
    if found.courses or not book.picky:
        return found
    if book.spec.fmt is Format.SPRINT and (plainer := _propose(book.less_varied(), config, improve)).courses:
        return replace(plainer, reason_fr="Sur cette carte, à cette distance, impossible d'éviter les suites de jambes sans vrai choix d'itinéraire.")
    second = _propose(book.relaxed(), config, improve)
    if not second.courses:
        return found
    if book.spec.fmt is Format.SPRINT:
        return replace(second, reason_fr="Sur cette carte, à cette distance, impossible d'éviter à la fois les rues courues deux fois, "
                       "les suites de jambes sans choix et les postes ou les passages trop près de l'arrivée : à vérifier avant usage.")
    return replace(second, reason_fr="Sur cette carte, à cette distance, impossible d'éviter à la fois les jambes très "
                   "courtes, les retours par le même chemin et une arrivée loin d'une main courante.")


def _propose(book: Rulebook, config: AssembleConfig, improve: Callable[[Course], Course] | None) -> Assembly:
    search, rng = Assembler(book, config), np.random.default_rng(book.brief.seed)
    if START not in search.exits:
        return Assembly((), "Aucune jambe permise à ce niveau ne quitte le départ.")
    if not book.catalog.to_finish:
        return Assembly((), "Aucun poste possible n'est assez près de l'arrivée.")
    kept: list[Course] = []
    used: Counter = Counter()
    while len(kept) < book.brief.n_proposals:
        new = next(
            (stops for _, stops in search.run(rng, used)
             if all(similarity(stops, c.stops) <= config.max_similarity for c in kept)), None,
        )
        if new is None:
            break
        course = book.course(new)
        if improve is not None:
            better = improve(course)
            if all(similarity(better.stops, c.stops) <= config.max_similarity for c in kept):
                course = better
        kept.append(course)
        used.update(course.controls)
    kept.sort(key=lambda c: (-c.score, c.stops))
    if len(kept) == book.brief.n_proposals:
        return Assembly(tuple(kept))
    if kept:
        return Assembly(tuple(kept), f"Seulement {len(kept)} circuit(s) assez différent(s) pour cette demande.")
    return Assembly((), _why_none(book, search))


def _why_none(book: Rulebook, search: Assembler) -> str:
    target = book.target
    if search.reached < target.low * 0.9:
        return (
            f"Longueur minimale hors d'atteinte : {target.show(search.reached)} au plus, "
            f"pour {target.show(target.low)} demandés."
        )
    if book.required:
        return "Aucun circuit ne passe par tous les postes imposés dans l'ordre en respectant les règles."
    return "Aucun circuit de cette longueur ne respecte toutes les règles et ne revient à l'arrivée."


def similarity(one: Sequence[int], two: Sequence[int]) -> float:
    """Part des postes communs (indice de Jaccard), départ et arrivée exclus."""
    a, b = set(one[1:-1]), set(two[1:-1])
    return len(a & b) / len(a | b) if a | b else 1.0
