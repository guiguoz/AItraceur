import { describe, it, expect } from "vitest";
import { buildMapPackage, MAP_PACKAGE_SCHEMA } from "../services/mapPackage.js";

/** Crée un ocadFile minimal pour les tests. */
function makeMockOcadFile({ georefCode = 2154, scale = 4000, symbols = [], version = 12 } = {}) {
  return {
    header: { version },
    symbols,
    getCrs: () => ({
      easting: 100.0,
      northing: 200.0,
      scale,
      gridId: 7009,
      grivation: 0.75,
      code: georefCode,
      catalog: "EPSG",
      name: "Test CRS",
    }),
  };
}

/** Crée un symbole minimal. */
function makeSym(symNum, type = 2, description = "Sym", lineWidth = null) {
  return { symNum, type, description, lineWidth };
}

/** Crée une feature GeoJSON. */
function makeFeature(geomType, coords, sym, objectIndex) {
  let geometry;
  if (geomType === "Point") geometry = { type: "Point", coordinates: coords };
  else if (geomType === "LineString") geometry = { type: "LineString", coordinates: coords };
  else geometry = { type: "Polygon", coordinates: coords };
  return { type: "Feature", geometry, properties: { sym, objectIndex } };
}

/** GeoJSON minimal avec plusieurs features. */
function makeGeoJson(features) {
  return { type: "FeatureCollection", features };
}

// --- Surface à trou ---
describe("géoréférencement", () => {
  it("la grivation est en degrés, comme son nom l'indique", () => {
    const pkg = buildMapPackage({
      ocadFile: makeMockOcadFile(), objectsGeoJson: makeGeoJson([]),
      fileName: "a.ocd", sha256: "x", parserVersion: "2.1.20",
    });
    expect(pkg.georef.grivation_deg).toBeCloseTo(42.9718, 3);   // 0,75 radian
  });
});

describe("sens d'un symbole ponctuel", () => {
  it("un tiret de pente garde sa direction, comptée depuis le nord de la carte", () => {
    const tick = (ang) => ({ ...makeFeature("Point", [0, 0], 101001, 1), properties: { sym: 101001, objectIndex: 1, ang } });
    const pkg = buildMapPackage({
      ocadFile: makeMockOcadFile({ symbols: [makeSym(101001, 1, "Tiret de pente")] }),
      objectsGeoJson: makeGeoJson([tick(900), tick(-900), tick(undefined), makeFeature("LineString", [[0, 0], [1, 1]], 101001, 2)]),
      fileName: "a.ocd", sha256: "x", parserVersion: "2.1.20",
    });
    // Grivation de 0,75 radian, soit 43°. OCAD tourne dans le sens inverse des aiguilles d'une montre.
    expect(pkg.objects.map((o) => o.a)).toEqual([313, 133, 43, undefined]);
  });
});

describe("buildMapPackage — surface à trou", () => {
  it("garde les deux anneaux d'une surface avec trou", () => {
    const ocadFile = makeMockOcadFile({
      symbols: [makeSym(521000, 4, "Building")],
    });
    const outerRing = [[0.001, 0.001], [100.001, 0.001], [100.001, 50.001], [0.001, 0.001]];
    const innerRing = [[10.001, 10.001], [20.001, 10.001], [20.001, 20.001], [10.001, 10.001]];
    const geojson = makeGeoJson([
      makeFeature("Polygon", [outerRing, innerRing], 521000, 1),
    ]);

    const pkg = buildMapPackage({
      ocadFile,
      objectsGeoJson: geojson,
      fileName: "test.ocd",
      sha256: "a".repeat(64),
      parserVersion: "2.1.20",
    });

    expect(pkg.objects).toHaveLength(1);
    const obj = pkg.objects[0];
    expect(obj.c).toHaveLength(2); // deux anneaux
    expect(obj.c[0]).toHaveLength(4);
    expect(obj.c[1]).toHaveLength(4);
  });
});

// --- Arrondi à 0,01 ---
describe("buildMapPackage — arrondi coordonnées", () => {
  it("arrondit les coordonnées au centimètre", () => {
    const ocadFile = makeMockOcadFile({ symbols: [makeSym(505000, 2)] });
    const geojson = makeGeoJson([
      makeFeature("LineString", [[1.23456789, 2.98765432]], 505000, 1),
    ]);
    const pkg = buildMapPackage({
      ocadFile, objectsGeoJson: geojson,
      fileName: "t.ocd", sha256: "b".repeat(64), parserVersion: "2.1.20",
    });
    const coords = pkg.objects[0].c;
    expect(coords[0][0]).toBeCloseTo(1.23, 2);
    expect(coords[0][1]).toBeCloseTo(2.99, 2);
  });
});

// --- kinds ---
describe("buildMapPackage — kinds", () => {
  it("kinds reflète les géométries observées", () => {
    const ocadFile = makeMockOcadFile({
      symbols: [makeSym(521000, 4), makeSym(521001, 4)],
    });
    const geojson = makeGeoJson([
      makeFeature("Polygon", [[[0, 0], [1, 0], [0, 1], [0, 0]]], 521000, 1),
      makeFeature("LineString", [[0, 0], [1, 1]], 521001, 2),
    ]);
    const pkg = buildMapPackage({
      ocadFile, objectsGeoJson: geojson,
      fileName: "t.ocd", sha256: "c".repeat(64), parserVersion: "2.1.20",
    });
    const sym521 = pkg.symbols.find((s) => s.sym_num === 521000);
    expect(sym521.kinds).toContain("A");
    const sym521_1 = pkg.symbols.find((s) => s.sym_num === 521001);
    expect(sym521_1.kinds).toContain("L");
  });

  it("n_objects est exact", () => {
    const ocadFile = makeMockOcadFile({ symbols: [makeSym(405000, 4)] });
    const geojson = makeGeoJson([
      makeFeature("Polygon", [[[0,0],[1,0],[0,1],[0,0]]], 405000, 1),
      makeFeature("Polygon", [[[2,2],[3,2],[2,3],[2,2]]], 405000, 2),
      makeFeature("Polygon", [[[4,4],[5,4],[4,5],[4,4]]], 405000, 3),
    ]);
    const pkg = buildMapPackage({
      ocadFile, objectsGeoJson: geojson,
      fileName: "t.ocd", sha256: "d".repeat(64), parserVersion: "2.1.20",
    });
    const sym = pkg.symbols.find((s) => s.sym_num === 405000);
    expect(sym.n_objects).toBe(3);
  });
});

// --- Carte non géoréférencée ---
describe("buildMapPackage — carte non géoréférencée", () => {
  it("georeferenced=false et epsg=null si code=0", () => {
    const ocadFile = {
      symbols: [],
      header: { version: 11 },
      getCrs: () => ({ easting: 0, northing: 0, scale: 4000, grivation: 0, code: 0 }),
    };
    const pkg = buildMapPackage({
      ocadFile, objectsGeoJson: makeGeoJson([]),
      fileName: "noref.ocd", sha256: "e".repeat(64), parserVersion: "2.1.20",
    });
    expect(pkg.georef.georeferenced).toBe(false);
    expect(pkg.georef.epsg).toBeNull();
  });
});

// --- Déterminisme ---
describe("buildMapPackage — déterminisme", () => {
  it("deux appels identiques produisent le même JSON", () => {
    const ocadFile = makeMockOcadFile({ symbols: [makeSym(401000, 4)] });
    const geojson = makeGeoJson([
      makeFeature("Polygon", [[[0,0],[1,0],[0,1],[0,0]]], 401000, 1),
    ]);
    const args = { ocadFile, objectsGeoJson: geojson, fileName: "t.ocd", sha256: "f".repeat(64), parserVersion: "2.1.20" };
    const json1 = JSON.stringify(buildMapPackage(args));
    const json2 = JSON.stringify(buildMapPackage(args));
    expect(json1).toBe(json2);
  });
});

// --- Schéma ---
describe("buildMapPackage — schéma", () => {
  it("schema est correct", () => {
    const ocadFile = makeMockOcadFile();
    const pkg = buildMapPackage({
      ocadFile, objectsGeoJson: makeGeoJson([]),
      fileName: "t.ocd", sha256: "0".repeat(64), parserVersion: "2.1.20",
    });
    expect(pkg.schema).toBe(MAP_PACKAGE_SCHEMA);
    expect(pkg.schema).toBe("aitraceur.mappackage/1");
  });
});

// --- Largeur des lignes ---
describe("buildMapPackage — largeur de ligne", () => {
  const widthOf = (sym) => buildMapPackage({
    ocadFile: makeMockOcadFile({ symbols: [sym] }), objectsGeoJson: makeGeoJson([]),
    fileName: "t.ocd", sha256: "d".repeat(64), parserVersion: "2.1.20",
  }).symbols[0].line_width_mm;

  it("trait simple : largeur du trait", () => {
    expect(widthOf({ ...makeSym(501100, 2, "Limite", 12), doubleLine: { dblMode: 0, dblWidth: 0 } })).toBe(0.12);
  });

  it("chemin dessiné en double trait, trait principal nul : largeur du remplissage", () => {
    // Valeurs du symbole 501.11 « Chemin pavé, 2 m » d'une carte de ville réelle
    expect(widthOf({ ...makeSym(501011, 2, "Chemin pavé, 2 m", 0), doubleLine: { dblMode: 1, dblWidth: 62 } })).toBe(0.62);
  });

  it("symbole qui n'est pas une ligne : null", () => {
    expect(widthOf(makeSym(521000, 3, "Bâtiment", null))).toBeNull();
  });
});

// --- Aplat blanc posé sur le dessin ---
describe("buildMapPackage — rang d'impression", () => {
  const colors = [
    { rgbArray: [255, 255, 255], renderOrder: 3 },
    { rgbArray: [0, 0, 0], renderOrder: 8 },
    { rgbArray: [255, 170, 0], renderOrder: 20 },
  ];
  const read = (sym) => buildMapPackage({
    ocadFile: { ...makeMockOcadFile({ symbols: [sym] }), colors }, objectsGeoJson: makeGeoJson([]),
    fileName: "t.ocd", sha256: "e".repeat(64), parserVersion: "2.1.20",
  }).symbols[0];

  it("aplat blanc : rang de sa couleur", () => {
    const s = read({ ...makeSym(1005, 3), fillOn: true, fillColor: 0, nColors: 1, colors: [0, 0] });
    expect([s.white_fill_order, s.top_order]).toEqual([3, 3]);
  });

  it("aplat de couleur, ou surface sans aplat : pas un blanc", () => {
    expect(read({ ...makeSym(401000, 3), fillOn: true, fillColor: 2, nColors: 1, colors: [2] }).white_fill_order).toBeNull();
    expect(read({ ...makeSym(113000, 3), fillOn: false, fillColor: 0, nColors: 1, colors: [0] }).white_fill_order).toBeNull();
  });

  it("symbole à plusieurs couleurs : la plus haute", () => {
    expect(read({ ...makeSym(502000, 2), nColors: 2, colors: [2, 1, 0] }).top_order).toBe(8);
  });

  it("fichier sans table de couleurs : null", () => {
    const s = buildMapPackage({
      ocadFile: makeMockOcadFile({ symbols: [makeSym(405000, 3)] }), objectsGeoJson: makeGeoJson([]),
      fileName: "t.ocd", sha256: "f".repeat(64), parserVersion: "2.1.20",
    }).symbols[0];
    expect([s.white_fill_order, s.top_order]).toEqual([null, null]);
  });
});

// --- Barbes des talus et des falaises ---
describe("buildMapPackage — côté des barbes", () => {
  const sideOf = (primSymElements) => buildMapPackage({
    ocadFile: makeMockOcadFile({ symbols: [{ ...makeSym(201001, 2, "Falaise", 52), primSymElements }] }),
    objectsGeoJson: makeGeoJson([]), fileName: "t.ocd", sha256: "a".repeat(64), parserVersion: "2.1.20",
  }).symbols[0].tag_side;

  it("barbe d'une vraie carte, sous l'axe du trait : le bas est à droite", () => {
    expect(sideOf([{ type: 1, coords: [[0, 0], [0, -87]] }])).toBe(-1);
    expect(sideOf([{ type: 1, coords: [[0, 0], [0, 87]] }])).toBe(1);
  });

  it("pas de barbe, point rond, ou barbes des deux côtés : on ne sait pas", () => {
    expect(sideOf(undefined)).toBeNull();
    expect(sideOf([{ type: 4, coords: [[0, 0]] }])).toBeNull();
    expect(sideOf([{ type: 1, coords: [[0, -40], [0, 40]] }])).toBeNull();
  });
});
