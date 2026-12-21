/**
 * Sonde OCD — étape 2.3.0
 * Usage : node frontend/scripts/probe_ocd.mjs <fichier.ocd>
 *
 * Affiche les clés réelles présentes sur :
 *   - getCrs()
 *   - ocadFile.setup (scale, etc.)
 *   - colors[0]
 *   - une définition de symbole de chaque type (point, ligne, surface, texte)
 *   - properties d'un objet GeoJSON (par type de géométrie)
 */

import { readFile } from "node:fs/promises";
import { createReadStream } from "node:fs";
import { resolve } from "node:path";

// Chercher ocad2geojson dans node_modules depuis la racine frontend
const { readOcad, ocadToGeoJson } = await import("ocad2geojson");

const filePath = resolve(process.argv[2] ?? "");
if (!filePath || !process.argv[2]) {
  console.error("Usage: node frontend/scripts/probe_ocd.mjs <fichier.ocd>");
  process.exit(1);
}

console.log(`\n=== Sonde OCD : ${filePath} ===\n`);

const data = await readFile(filePath);
const ocadFile = await readOcad(data);

// --- CRS ---
console.log("### ocadFile.getCrs() :");
const crs = ocadFile.getCrs ? ocadFile.getCrs() : "(getCrs non disponible)";
console.log(JSON.stringify(crs, null, 2));

// --- Setup / scale ---
console.log("\n### ocadFile.setup (clés) :");
const setup = ocadFile.setup ?? {};
console.log("  clés :", Object.keys(setup).join(", "));
const scale =
  setup.scales?.[0] ?? setup.Scale ?? setup.scale ?? ocadFile.header?.scale ?? "(non trouvé)";
console.log("  scale déduit :", scale);

// --- Colors ---
console.log("\n### ocadFile.colors[0] :");
const color0 = ocadFile.colors?.[0] ?? ocadFile.colorTable?.[0];
if (color0) {
  console.log(JSON.stringify(color0, null, 2));
} else {
  console.log("  (aucune couleur)");
}

// --- Définitions de symboles par type ---
console.log("\n### Définitions de symboles (un de chaque type) :");
const symbols = ocadFile.symbols ?? [];
const typeNames = { 1: "point", 2: "ligne", 4: "surface", 8: "texte" };
const seen = new Set();
for (const sym of symbols) {
  const typeName = typeNames[sym.type];
  if (typeName && !seen.has(typeName)) {
    seen.add(typeName);
    console.log(`\n  [${typeName}] symNum=${sym.symNum}, type=${sym.type}`);
    console.log("  clés :", Object.keys(sym).join(", "));
    // Montrer symNum, description, colors si présent
    for (const k of ["symNum", "description", "numberString", "type", "flags",
                      "lineWidth", "minSize", "iconBits"]) {
      if (sym[k] !== undefined) console.log(`    ${k}:`, JSON.stringify(sym[k]));
    }
  }
}

// --- Objets GeoJSON ---
console.log("\n### Properties d'objets GeoJSON (un de chaque type de géométrie) :");
const geojson = ocadToGeoJson(ocadFile, { generateSymbolElements: false });
const geoSeen = new Set();
for (const feature of geojson.features ?? []) {
  const geomType = feature.geometry?.type;
  if (geomType && !geoSeen.has(geomType)) {
    geoSeen.add(geomType);
    console.log(`\n  [${geomType}]`);
    console.log("  properties clés :", Object.keys(feature.properties ?? {}).join(", "));
    const p = feature.properties ?? {};
    for (const k of ["sym", "objectIndex", "type", "element", "code"]) {
      if (p[k] !== undefined) console.log(`    ${k}:`, JSON.stringify(p[k]));
    }
    // Montrer un exemple de coordonnées
    const coords = feature.geometry.coordinates;
    const sample = Array.isArray(coords?.[0]) ? coords[0]?.[0] ?? coords[0] : coords;
    console.log("  coords[0] sample :", sample);
  }
}

console.log("\n=== Fin de sonde ===");
