"""Remplit un projet OCAD vide avec des circuits et les définitions de leurs postes.

L'IOF XML ne porte pas les définitions ; un projet OCAD (`.ocd`), si. Le traceur crée dans OCAD un projet de mise en page
de parcours avec sa carte en fond, et l'application en rend une copie remplie. Le format n'est pas documenté pour ces
objets : il a été relevé sur des projets d'OCAD 2020, et un projet rempli de cette façon s'ouvre bien dans OCAD (traceur,
29 décembre 2026). Rien n'est retiré du projet reçu, sauf le chemin d'origine rangé dans l'en-tête.
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from aitraceur.io.iofxml import ExportedStop, map_mm
from aitraceur.mapmodel.package import GeoRef
from aitraceur.sites.definitions import Definition, Mark

_MARK = 0x0CAD
_PROJECT = 1                    # type de fichier : 0 pour une carte
_MIN_VERSION = 12
_SYMBOLS_AT, _OBJECTS_AT, _STRINGS_AT, _NAME_AT = 8, 12, 32, 36
_PER_BLOCK = 256
_COURSE, _BACKGROUND, _VIEW, _GEOREF = 2, 8, 1030, 1039     # types des textes de réglage
_COURSE_SYMBOL, _DEFINITION_SYMBOL = 1, 2                   # rôle d'un symbole dans un projet de parcours
_START, _CONTROL, _FINISH = 0, 1, 2
_KIND_OF = {"S": _START, "F": _FINISH}
_LEAD = {_START: ("00", "s"), _CONTROL: ("10", "c"), _FINISH: ("30", "f")}
_FAR_MM = 3000.0                # implementation : aucune feuille ne mesure trois mètres
_OLE_EPOCH = datetime(1899, 12, 30, tzinfo=UTC)
_DIGIT = (1, 8, 4, 7, 3, 6, 2, 5)      # nord, nord-est, est… : dernier chiffre des symboles orientés d'OCAD


class NotAnEmptyProject(ValueError):
    """Le fichier ne convient pas ; le message est destiné au traceur."""


@dataclass(frozen=True)
class FilledProject:
    data: bytes
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class _Symbol:
    number: int
    kind: int
    extent: int                 # centièmes de millimètre
    color: int


def fill_project(
    project: bytes, *, stops: Sequence[ExportedStop], courses: Sequence[tuple[str, Sequence[str]]],
    definitions: Mapping[str, Definition], sheet: GeoRef, to_map: Callable[[float, float], tuple[float, float]],
    created: datetime, file_name: str,
) -> FilledProject:
    """`courses` : nom et codes de chaque circuit. `sheet` : la carte lue ; `to_map` : longitude, latitude → ses mètres."""
    try:
        return _fill(_File(project), stops, courses, definitions, sheet, to_map, created, file_name)
    except (struct.error, UnicodeDecodeError, IndexError) as exc:
        raise NotAnEmptyProject("Ce projet OCAD est abîmé ou incomplet.") from exc


def _fill(f: _File, stops, courses, definitions, sheet, to_map, created, file_name) -> FilledProject:
    warnings = []
    used = {number for number, _ in f.objects()}
    course_symbols, known = f.symbols()
    if f.strings(_COURSE) or any(s.number in used for group in course_symbols.values() for s in group):
        raise NotAnEmptyProject("Ce projet contient déjà des postes ou des circuits : partez d'un projet vide.")
    if any(kind not in course_symbols for kind in _LEAD):
        raise NotAnEmptyProject("Ce projet n'a pas les symboles de départ, de poste et d'arrivée.")
    if not f.strings(_BACKGROUND):
        warnings.append("Le projet n'a pas de carte en fond : ajoutez-la dans OCAD.")

    place = _project_sheet(f, sheet)
    spots = [map_mm(to_map(*s.lnglat), place) for s in stops]
    if any(abs(v) > _FAR_MM for xy in spots for v in xy):
        raise NotAnEmptyProject("Ce projet n'est pas placé au même endroit que la carte : créez-le avec cette carte en fond.")

    missing: set[str] = set()
    for stop, xy in zip(stops, spots):
        kind = _KIND_OF.get(stop.code[0], _CONTROL)
        lead, letter = _LEAD[kind]
        columns = _columns(definitions.get(stop.code), known, missing)
        text = "\t".join([lead + stop.code, "Y" + letter, "a" + stop.code, *columns])
        f.add_object(course_symbols[kind][0], xy, text, _ole_days(created))
    for name, codes in courses:
        marks = [_LEAD[_KIND_OF.get(code[0], _CONTROL)][1] + code for code in codes]
        f.add_string(_COURSE, "\t".join([" ".join(name.split()), *marks]))
    if missing:
        warnings.append(f"Symboles de définition absents de ce projet, laissés vides : {', '.join(sorted(missing))}.")

    xs, ys = zip(*spots)
    f.set_fields(_VIEW, x=f"{(min(xs) + max(xs)) / 2:.6f}", y=f"{(min(ys) + max(ys)) / 2:.6f}")
    f.rename(file_name)
    return FilledProject(bytes(f.data), tuple(warnings))


def _project_sheet(f: _File, sheet: GeoRef) -> GeoRef:
    """Où le projet place sa feuille. Un projet sans repère prend celui de la carte, à la même échelle."""
    found = f.strings(_GEOREF)
    fields = _fields(found[0]) if found else {}
    try:
        scale = round(float(fields.get("m", 0)))
        easting, northing, turn = (float(fields.get(k, 0)) for k in "xya")
    except ValueError as exc:
        raise NotAnEmptyProject("Ce projet OCAD est abîmé ou incomplet.") from exc
    if easting or northing:
        if scale <= 0:
            raise NotAnEmptyProject("Ce projet n'a pas d'échelle.")
        return GeoRef(True, sheet.epsg, scale, easting, northing, turn)
    if scale != sheet.scale:
        raise NotAnEmptyProject(
            f"Ce projet est au 1:{scale} et la carte au 1:{sheet.scale} : créez-le avec cette carte en fond."
        )
    return sheet


def ocad_number(mark: Mark) -> str:
    """Numéro du symbole dans OCAD : « 5.11 » → « 5.011 » ; orienté au nord-est, « 12.5 » → « 12.508 »."""
    group, item = mark.number.split(".")
    if group == "0":            # case C : 0.10x pour nord, est, sud, ouest ; 0.20x pour les directions du milieu ; 0.500
        return f"0.{100 * int(item) if mark.way is None else 100 * (1 + mark.way % 2) + _DIGIT[mark.way]}"
    if mark.way is None:
        return f"{group}.{int(item):03d}"
    return f"{group}.{100 * int(item) + _DIGIT[mark.way]}"


def _columns(definition: Definition | None, known: frozenset[int], missing: set[str]) -> list[str]:
    if definition is None:
        return []
    out = []
    for letter, mark in (
        ("c", definition.which), ("d", definition.element), ("e", definition.nature),
        ("f", definition.meeting), ("g", definition.where),
    ):
        if mark is None:
            continue
        number = ocad_number(mark)
        group, item = number.split(".")
        if 1000 * int(group) + int(item) in known:
            out.append(letter + number)
        else:
            missing.add(number)
    return out


def _fields(text: str) -> dict[str, str]:
    return {part[0]: part[1:] for part in text.split("\t")[1:] if part}


def _ole_days(when: datetime) -> float:
    """Date d'OCAD : jours depuis le 30 décembre 1899, à l'heure locale."""
    return (when.replace(tzinfo=UTC) - _OLE_EPOCH).total_seconds() / 86400


class _File:
    """Un fichier OCAD 12 ou plus récent : des index chaînés par blocs de 256 entrées, et des données placées n'importe où."""

    def __init__(self, data: bytes) -> None:
        if len(data) < 48 or struct.unpack_from("<H", data)[0] != _MARK:
            raise NotAnEmptyProject("Ce fichier n'est pas un fichier OCAD.")
        if struct.unpack_from("<H", data, 4)[0] < _MIN_VERSION:
            raise NotAnEmptyProject("Ce projet vient d'une ancienne version : enregistrez-le au format OCAD 12 ou plus récent.")
        if data[2] != _PROJECT:
            raise NotAnEmptyProject(
                "Ce fichier est une carte. Il faut un projet de mise en page de parcours, avec cette carte en fond."
            )
        self.data = bytearray(data)

    def _u32(self, at: int) -> int:
        return struct.unpack_from("<I", self.data, at)[0]

    def _blocks(self, header_at: int) -> Iterator[int]:
        at, seen = self._u32(header_at), set()
        while at:
            if at in seen:
                raise NotAnEmptyProject("Ce projet OCAD est abîmé ou incomplet.")
            seen.add(at)
            yield at
            at = self._u32(at)

    def _entries(self, header_at: int, size: int) -> Iterator[int]:
        for block in self._blocks(header_at):
            yield from range(block + 4, block + 4 + size * _PER_BLOCK, size)

    def symbols(self) -> tuple[dict[int, list[_Symbol]], frozenset[int]]:
        """Symboles de parcours par genre, du plus petit numéro au plus grand ; et numéros des symboles de définition."""
        course: dict[int, list[_Symbol]] = {}
        definitions = set()
        for entry in self._entries(_SYMBOLS_AT, 4):
            at = self._u32(entry)
            if not at:
                continue
            number, shape = struct.unpack_from("<iB", self.data, at + 4)
            role, kind = struct.unpack_from("<BB", self.data, at + 13)
            extent, _, _, _, color = struct.unpack_from("<iIHHH", self.data, at + 16)
            if role == _DEFINITION_SYMBOL:
                definitions.add(number)
            elif role == _COURSE_SYMBOL and shape == 1 and kind in _LEAD:
                course.setdefault(kind, []).append(_Symbol(number, kind, extent, color))
        return {k: sorted(v, key=lambda s: s.number) for k, v in course.items()}, frozenset(definitions)

    def objects(self) -> Iterator[tuple[int, int]]:
        """Numéro de symbole et place de chaque objet qui n'est pas effacé."""
        for entry in self._entries(_OBJECTS_AT, 40):
            at, _, number = struct.unpack_from("<IIi", self.data, entry + 16)
            if at and self.data[entry + 30]:
                yield number, at

    def strings(self, kind: int) -> list[str]:
        return [self._text(entry) for entry in self._string_entries(kind)]

    def _string_entries(self, kind: int) -> list[int]:
        return [e for e in self._entries(_STRINGS_AT, 16) if self._u32(e) and struct.unpack_from("<i", self.data, e + 8)[0] == kind]

    def _text(self, entry: int) -> str:
        at, room = struct.unpack_from("<II", self.data, entry)
        return bytes(self.data[at:at + room]).split(b"\0")[0].decode("utf-8")

    def _append(self, data: bytes) -> int:
        self.data.extend(bytes(-len(self.data) % 4))
        at = len(self.data)
        self.data.extend(data)
        return at

    def _free_entry(self, header_at: int, size: int, pos_at: int) -> int:
        """Une entrée libre de l'index ; un bloc de plus quand tous sont pleins."""
        for entry in self._entries(header_at, size):
            if not self._u32(entry + pos_at):
                return entry
        last = [header_at, *self._blocks(header_at)][-1]
        block = self._append(bytes(4 + size * _PER_BLOCK))
        struct.pack_into("<I", self.data, last, block)
        return block + 4

    def add_string(self, kind: int, text: str) -> None:
        data = _padded(text.encode("utf-8") + b"\0")
        entry = self._free_entry(_STRINGS_AT, 16, 0)
        struct.pack_into("<IIii", self.data, entry, self._append(data), len(data), kind, 0)

    def set_fields(self, kind: int, **values: str) -> None:
        """Change des champs d'un texte de réglage ; sans effet si le projet n'a pas ce texte."""
        for entry in self._string_entries(kind)[:1]:
            head, *parts = self._text(entry).split("\t")
            parts = [p[0] + values[p[0]] if p and p[0] in values else p for p in parts]
            data = _padded("\t".join([head, *parts]).encode("utf-8") + b"\0")
            struct.pack_into("<II", self.data, entry, self._append(data), len(data))

    def add_object(self, symbol: _Symbol, xy_mm: tuple[float, float], text: str, days: float) -> None:
        x, y = (round(v * 100) for v in xy_mm)          # centièmes de millimètre, décalés de 8 bits
        data = _padded(text.encode("utf-16-le") + b"\0\0")
        color = symbol.color if symbol.kind == _CONTROL else 0          # comme OCAD 2020 l'écrit
        body = struct.pack(
            "<iBBhihhiidIdIHHHBB", symbol.number, 1, 0, 0, color, 0, 0, -1, 0, days, 0, days, 1, 0, len(data) // 8, 0, 1, 0,
        ) + struct.pack("<ii", x << 8, y << 8) + data
        at = self._append(body)
        r = symbol.extent
        entry = self._free_entry(_OBJECTS_AT, 40, 16)
        struct.pack_into(
            "<4iIIiBBBBhhhBB", self.data, entry, (x - r) << 8, (y - r) << 8, (x + r) << 8, (y + r) << 8, at, len(body),
            symbol.number, 1, 0, 1, 1, symbol.color, 0, 0, 0, 0,
        )

    def rename(self, file_name: str) -> None:
        """L'en-tête garde le chemin du fichier d'origine : le nom de la copie prend sa place."""
        at, room = struct.unpack_from("<II", self.data, _NAME_AT)
        if not at or at + room > len(self.data):
            return
        name = file_name.encode("utf-8")[:max(0, room - 1)].decode("utf-8", "ignore").encode("utf-8")
        self.data[at:at + room] = name + bytes(room - len(name))


def _padded(data: bytes) -> bytes:
    return data + bytes(-len(data) % 64)
