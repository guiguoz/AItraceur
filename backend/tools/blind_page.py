"""Page de comparaison à l'aveugle entre le moteur v1 et le moteur v2 (étape 6.11).

    python tools/blind_page.py --briefs briefs.json --v1 v1.json --v2 ../runs/p6_v2/results.jsonl \\
        --renders rendus.json --seeds 0 1 2 --out page.html --key cle.json

- `v1.json` : {nom du circuit : {graine : [[lng, lat], …]}}, départ et arrivée compris.
- `--packages` : dossier des cartes lues par l'application ; donne la définition de chaque poste.
- `rendus.json` : {fichier de carte : {"png": chemin, "southWest": [lat, lng], "northEast": [lat, lng]}}.

Une demande peut porter `pairs`, liste de [graine du moteur v2, graine du moteur v1], qui prime sur `--seeds` : le moteur v1
rend souvent le même circuit pour deux graines, et un circuit revu deux fois trahirait son moteur.

La page ne contient aucun indice du moteur : l'ordre est tiré au hasard et n'est écrit que dans `--key`.
Elle montre des cartes de club : ne pas la mettre dans le dépôt, qui est public.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import random
import sys
from collections import Counter
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

from PIL import Image
from pyproj import Geod, Transformer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aitraceur.courses.check import site_at
from aitraceur.levels.formats import Format
from aitraceur.mapmodel.package import load_map_package
from aitraceur.sites.extract import extract_sites
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import build_terrain
from aitraceur.terrain.reach import compute_reachability

LngLat = tuple[float, float]
_GEOD = Geod(ellps="WGS84")
Image.MAX_IMAGE_PIXELS = None            # rendus de cartes entières, faits par notre service

CIRCLE_M = {"sprint": 12.0, "md": 37.5, "ld": 37.5}
"""Rayon des cercles imprimés : 6 mm au 1:4 000 en sprint, 5 mm au 1:15 000 en forêt."""
MARGIN = 0.08
MAX_SIDE_PX = 2200
MOTIFS = ["amas de postes", "croisements", "jambes sans intérêt", "niveau inadapté", "carte mal exploitée", "autre"]


def _mercator_y(lat: float) -> float:
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


class Render:
    """Une carte entière dessinée, dont chaque pixel a une place sur le globe."""

    def __init__(self, png: str, southWest: list[float], northEast: list[float]) -> None:
        self.image = Image.open(png)
        (self.south, self.west), (self.north, self.east) = southWest, northEast

    def pixel(self, p: LngLat) -> tuple[float, float]:
        top, bottom = _mercator_y(self.north), _mercator_y(self.south)
        return (
            (p[0] - self.west) / (self.east - self.west) * self.image.width,
            (top - _mercator_y(p[1])) / (top - bottom) * self.image.height,
        )

    @property
    def m_per_px(self) -> float:
        middle = math.radians((self.south + self.north) / 2)
        return math.radians(self.east - self.west) * 6_371_000 * math.cos(middle) / self.image.width


def background(render: Render, courses: list[list[LngLat]], circle_m: float) -> tuple[str, float, tuple[float, float], tuple[int, int]]:
    """Le morceau de carte qui contient tous ces circuits : image, échelle, origine, taille."""
    xs, ys = zip(*(render.pixel(p) for course in courses for p in course))
    pad = MARGIN * max(max(xs) - min(xs), max(ys) - min(ys)) + 2 * circle_m / render.m_per_px
    box = (
        max(0, int(min(xs) - pad)), max(0, int(min(ys) - pad)),
        min(render.image.width, int(max(xs) + pad)), min(render.image.height, int(max(ys) + pad)),
    )
    part = render.image.crop(box).convert("RGBA")
    white = Image.new("RGBA", part.size, "white")
    part = Image.alpha_composite(white, part).convert("RGB")
    scale = min(1.0, MAX_SIDE_PX / max(part.size))
    part = part.resize((round(part.width * scale), round(part.height * scale)), Image.LANCZOS)
    out = io.BytesIO()
    part.save(out, "WEBP", quality=80)
    return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode(), scale, box[:2], part.size


def straight_m(course: list[LngLat]) -> float:
    """Longueur sous le trait, en mètres terrain."""
    return sum(abs(_GEOD.inv(*a, *b)[2]) for a, b in pairwise(course))


def _length_fr(course: list[LngLat]) -> str:
    n = len(course) - 2
    return f"{straight_m(course) / 1000:.1f} km, {n} poste{'s' if n > 1 else ''}".replace(".", ",")


def definitions(package: Path, brief: dict) -> Callable[[list[LngLat]], list[str]]:
    """De quoi nommer les postes d'un circuit, les deux moteurs de la même façon."""
    pkg = load_map_package(package)
    reading = read_map(pkg)
    terrain = build_terrain(pkg, reading, allow_unresolved=True)
    sites, fmt = extract_sites(pkg, reading, terrain, compute_reachability(terrain)), Format(brief["format"])
    to_map = Transformer.from_crs("EPSG:4326", f"EPSG:{pkg.georef.epsg}", always_xy=True).transform

    def of(course: list[LngLat]) -> list[str]:
        found = [site_at(to_map(*p), sites, fmt) for p in course[1:-1]]
        return [site.label_fr if site else "élément non reconnu" for site in found]

    return of


def build(
    briefs: list[dict], v1: dict, v2: list[dict], renders: dict, seeds: list[int], rng: random.Random,
    old_seeds: list[int] | None = None, define: Callable[[dict], Callable[[list[LngLat]], list[str]]] | None = None,
) -> tuple[list, list, list]:
    """Fonds de carte, comparaisons mélangées, et clé : où est le moteur v2 dans chacune. `old_seeds` : graines
    du moteur v1 à mettre en face, pour ne pas remontrer un circuit déjà jugé."""
    maps, pairs = [], []
    for brief in briefs:
        name = brief["name"]
        both = []
        for seed, old_seed in brief.get("pairs") or zip(seeds, old_seeds or seeds, strict=True):
            old = v1.get(name, {}).get(str(old_seed))
            new = next((r["courses"][0]["points"] for r in v2 if (r["name"], r["seed"]) == (name, seed) and r["courses"]), None)
            if old is None or new is None:
                print(f"{name}, graine {seed} : pas de circuit pour l'un des moteurs, comparaison laissée de côté", file=sys.stderr)
                continue
            if any(old == o or new == n for _, o, n in both):
                raise ValueError(f"{name}, graine {seed} : un circuit déjà montré reviendrait, ce qui trahirait son moteur")
            both.append((seed, old, new))
        if not both:
            continue
        render, circle_m = Render(**renders[brief["package"]]), CIRCLE_M[brief["format"]]
        data, scale, (x0, y0), size = background(render, [c for _, old, new in both for c in (old, new)], circle_m)

        def place(course, render=render, scale=scale, x0=x0, y0=y0):
            return [[round((x - x0) * scale, 1), round((y - y0) * scale, 1)] for x, y in map(render.pixel, course)]

        maps.append({"image": data, "size": size, "circle": round(circle_m / render.m_per_px * scale, 1)})
        names = define(brief) if define else lambda course: []
        pairs += [{"map": len(maps) - 1, "text": brief["label"], "seed": seed, "name": name, "v1": (place(old), names(old), _length_fr(old)),
                   "v2": (place(new), names(new), _length_fr(new))} for seed, old, new in both]
    rng.shuffle(pairs)
    sides = ["A", "B"] * (len(pairs) // 2 + 1)           # autant de fois à gauche qu'à droite
    sides = sides[:len(pairs)]
    rng.shuffle(sides)
    shown, key = [], []
    for n, (pair, side) in enumerate(zip(pairs, sides), 1):
        a, b = (pair["v2"], pair["v1"]) if side == "A" else (pair["v1"], pair["v2"])
        shown.append({"map": pair["map"], "text": pair["text"], "A": a[0], "B": b[0], "names": {"A": a[1], "B": b[1]},
                      "sizes": {"A": a[2], "B": b[2]}})
        key.append({"n": n, "name": pair["name"], "seed": pair["seed"], "v2": side})
    return maps, shown, key


def tally(key: list[dict], answers: str) -> dict:
    """Dépouille « 1A 2B 3N… » (N : aucun des deux). Lettres minuscules : motifs, dans l'ordre de `MOTIFS`."""
    sides = {k["n"]: k["v2"] for k in key}
    wins, neither, motifs, n = 0, 0, Counter(), 0
    for word in answers.split():
        digits = "".join(c for c in word if c.isdigit())
        choice, marks = word[len(digits)], word[len(digits) + 1:]
        n += 1
        neither += choice == "N"
        wins += choice == sides[int(digits)]
        motifs.update(MOTIFS["abcdef".index(m)] for m in marks)
    chosen = n - neither
    return {"answers": n, "v2_wins": wins, "chosen": chosen, "neither": neither,
            "k7": wins / chosen if chosen else None, "neither_share": neither / n if n else None, "motifs": dict(motifs)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("briefs", "v1", "v2", "renders", "out", "key"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    parser.add_argument("--v1-seeds", type=int, nargs="+", help="graines du moteur v1, si ce ne sont pas les mêmes")
    parser.add_argument("--packages", type=Path)
    parser.add_argument("--draw", type=int, default=0, help="graine du mélange")
    args = parser.parse_args()
    read = lambda path: json.loads(path.read_text(encoding="utf-8"))
    v2 = [json.loads(line) for line in args.v2.read_text(encoding="utf-8").splitlines()]
    v2 = [row for row in v2 if row["temperature"] == 0]
    define = (lambda brief: definitions(args.packages / brief["package"], brief)) if args.packages else None
    maps, shown, key = build(
        read(args.briefs), read(args.v1), v2, read(args.renders), args.seeds, random.Random(args.draw), args.v1_seeds, define,
    )
    template = (Path(__file__).parent / "blind_page.html").read_text(encoding="utf-8")
    data = json.dumps({"maps": maps, "pairs": shown, "motifs": MOTIFS, "round": args.draw + 1}, ensure_ascii=False).replace("</", "<\\/")
    args.out.write_text(template.replace("/*DATA*/null", data), encoding="utf-8")
    args.key.write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(shown)} comparaisons sur {len(maps)} demandes, page de {args.out.stat().st_size / 1e6:.1f} Mo")


if __name__ == "__main__":
    main()
