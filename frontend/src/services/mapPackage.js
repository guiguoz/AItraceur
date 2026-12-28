/**
 * Construction du paquet de carte aitraceur.mappackage/1.
 * Fonction pure : aucune dépendance au DOM ni à l'environnement navigateur.
 */

export const MAP_PACKAGE_SCHEMA = "aitraceur.mappackage/1";

/** Type OCAD d'un symbole de surface. */
const AREA_SYMBOL = 3;

const GEOM_TO_KIND = {
  Point: "P",
  LineString: "L",
  Polygon: "A",
};

/** Arrondit un nombre à n décimales (par défaut 2 = centimètre). */
function round(v, n = 2) {
  const f = 10 ** n;
  return Math.round(v * f) / f;
}

/**
 * Largeur dessinée d'un symbole de ligne, en millimètres de carte (null si ce n'en est pas un).
 * Un chemin dessiné par deux bords et un remplissage a souvent un trait principal nul : sa
 * largeur est alors celle du remplissage.
 */
function lineWidth(sym) {
  if (sym.lineWidth == null) return null;
  const fill = sym.doubleLine?.dblMode ? sym.doubleLine.dblWidth ?? 0 : 0;
  return round(Math.max(sym.lineWidth, fill) / 100, 4);
}

/**
 * Rang d'impression de l'aplat blanc d'une surface (0 = imprimé par-dessus tout), ou null.
 * Les cartographes posent parfois un aplat blanc sur le dessin pour en cacher un morceau.
 */
function whiteFillOrder(sym, colors) {
  if (sym.type !== AREA_SYMBOL || !sym.fillOn) return null;
  const color = colors?.[sym.fillColor];
  if (!color?.rgbArray?.every((v) => v === 255)) return null;
  return color.renderOrder ?? null;
}

/** Rang d'impression de la couleur la plus haute d'un symbole, ou null si on ne la connaît pas. */
function topOrder(sym, colors) {
  const used = (sym.colors ?? []).slice(0, sym.nColors ?? 0);
  const orders = used.map((i) => colors?.[i]?.renderOrder).filter((o) => o != null);
  return orders.length ? Math.min(...orders) : null;
}

/** Type OCAD d'un trait dans le dessin d'un symbole. */
const LINE_ELEMENT = 1;

/**
 * De quel côté d'une ligne sont ses barbes, donc le bas d'une falaise ou d'un talus : 1 à gauche du sens de dessin,
 * -1 à droite, null sans barbe d'un seul côté.
 */
function tagSide(sym) {
  const ys = (sym.primSymElements ?? [])
    .filter((e) => e.type === LINE_ELEMENT)
    .flatMap((e) => (e.coords ?? []).map((c) => c[1]));
  if (ys.some((y) => y > 0) === ys.some((y) => y < 0)) return null;
  return ys.some((y) => y > 0) ? 1 : -1;
}

/**
 * Où pointe le haut d'un symbole ponctuel, en degrés depuis le nord de la carte projetée, sens des aiguilles d'une montre.
 * OCAD compte l'angle en dixièmes de degré, dans l'autre sens, depuis le haut de la feuille.
 */
function pointBearing(angle, grivation) {
  const deg = -(angle ?? 0) / 10 + ((grivation ?? 0) * 180) / Math.PI;
  return round(((deg % 360) + 360) % 360, 1);
}

/** Arrondit récursivement toutes les coordonnées d'un tableau imbriqué. */
function roundCoords(coords, n = 2) {
  if (typeof coords[0] === "number") {
    return [round(coords[0], n), round(coords[1], n)];
  }
  return coords.map((c) => roundCoords(c, n));
}

/**
 * Construit un paquet de carte à partir d'un fichier OCAD parsé.
 *
 * @param {object} opts
 * @param {object} opts.ocadFile     - Objet retourné par readOcad()
 * @param {object} opts.objectsGeoJson - GeoJSON retourné par ocadToGeoJson() (applyCrs=true)
 * @param {string} opts.fileName     - Nom du fichier source (sans chemin)
 * @param {string} opts.sha256       - Empreinte SHA-256 du fichier (hex 64 chars)
 * @param {string} opts.parserVersion - Version d'ocad2geojson (ex. "2.1.20")
 * @returns {object} Paquet de carte conforme au schéma aitraceur.mappackage/1
 */
export function buildMapPackage({ ocadFile, objectsGeoJson, fileName, sha256, parserVersion }) {
  // --- Géoréférencement ---
  const crs = ocadFile.getCrs ? ocadFile.getCrs() : {};
  const isGeoref = !!(crs.code && crs.code !== 0);
  const georef = {
    georeferenced: isGeoref,
    epsg: isGeoref ? crs.code : null,
    scale: crs.scale ?? 0,
    easting: round(crs.easting ?? 0, 1),
    northing: round(crs.northing ?? 0, 1),
    grivation_deg: round(((crs.grivation ?? 0) * 180) / Math.PI, 4),   // getCrs() la donne en radians
  };

  // --- Source ---
  const ocadVersion = ocadFile.header?.version ?? null;
  const source = {
    format: "ocd",
    file_name: fileName,
    sha256,
    parser: `ocad2geojson@${parserVersion}`,
    ocad_version: ocadVersion,
  };

  // --- Symboles : inventaire ---
  const symMap = new Map(); // symNum → {code, name, symType, kinds, lineWidthMm}
  for (const sym of ocadFile.symbols ?? []) {
    const symNum = sym.symNum;
    if (symNum === undefined || symNum === null) continue;
    const major = Math.floor(symNum / 1000);
    const minor = symNum % 1000;
    const code = minor === 0 ? `${major}.0` : `${major}.${minor}`;
    const lineWidthMm = lineWidth(sym);
    symMap.set(symNum, {
      sym_num: symNum,
      code,
      major,
      minor,
      name: sym.description ?? "",
      sym_type: sym.type ?? null,
      kinds: new Set(),
      line_width_mm: lineWidthMm,
      tag_side: tagSide(sym),
      white_fill_order: whiteFillOrder(sym, ocadFile.colors),
      top_order: topOrder(sym, ocadFile.colors),
      _n_objects: 0,
    });
  }

  // --- Objets ---
  let unknownCount = 0;
  const objects = [];
  let idx = 0;
  for (const feature of objectsGeoJson.features ?? []) {
    const geomType = feature.geometry?.type;
    const kind = GEOM_TO_KIND[geomType];
    if (!kind) continue; // MultiPolygon, etc. ignorés (très rare)

    const sym = feature.properties?.sym ?? null;
    const oi = feature.properties?.objectIndex ?? null;

    // Exclure les textes (sym correspond à un symbole de type texte)
    // → déterminé par le fait que la géométrie est un Point et le symbole est text
    // On exclut en se basant sur le type de géométrie : on garde Point/Line/Polygon seulement

    let coords = feature.geometry.coordinates;
    // Arrondir les coordonnées
    coords = roundCoords(coords);

    if (sym !== null && symMap.has(sym)) {
      symMap.get(sym).kinds.add(kind);
      symMap.get(sym)._n_objects++;
    } else if (sym !== null) {
      unknownCount++;
    } else {
      unknownCount++;
    }

    const object = { i: idx, oi, s: sym, k: kind, c: coords };
    if (kind === "P") object.a = pointBearing(feature.properties?.ang, crs.grivation);
    objects.push(object);
    idx++;
  }

  // --- Bbox ---
  let xmin = Infinity, ymin = Infinity, xmax = -Infinity, ymax = -Infinity;
  for (const obj of objects) {
    _collectCoordsBounds(obj.c, (x, y) => {
      if (x < xmin) xmin = x;
      if (y < ymin) ymin = y;
      if (x > xmax) xmax = x;
      if (y > ymax) ymax = y;
    });
  }
  const bbox =
    xmin === Infinity
      ? [0, 0, 0, 0]
      : [round(xmin), round(ymin), round(xmax), round(ymax)];

  // --- Liste triée des symboles ---
  const symbols = Array.from(symMap.values())
    .sort((a, b) => a.sym_num - b.sym_num)
    .map((s) => ({
      sym_num: s.sym_num,
      code: s.code,
      major: s.major,
      minor: s.minor,
      name: s.name,
      sym_type: s.sym_type,
      kinds: Array.from(s.kinds).sort(),
      line_width_mm: s.line_width_mm,
      tag_side: s.tag_side,
      white_fill_order: s.white_fill_order,
      top_order: s.top_order,
      n_objects: s._n_objects,
    }));

  return {
    schema: MAP_PACKAGE_SCHEMA,
    source,
    georef,
    bbox,
    symbols,
    objects,
    n_unknown_symbols: unknownCount,
  };
}

/** Visite récursivement les coordonnées et appelle cb(x, y) pour chaque point. */
function _collectCoordsBounds(coords, cb) {
  if (coords === null || coords === undefined) return;
  if (typeof coords[0] === "number") {
    cb(coords[0], coords[1]);
  } else {
    for (const c of coords) _collectCoordsBounds(c, cb);
  }
}
