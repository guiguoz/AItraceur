/**
 * Convertit un fichier .ocd en paquet de carte JSON.
 * Usage : node frontend/scripts/ocd2package.mjs <entrée.ocd> <sortie.json>
 */

import { readFile, writeFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { resolve, basename } from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { readOcad, ocadToGeoJson } = await import("ocad2geojson");

// Version de ocad2geojson
const ocadPkg = require("ocad2geojson/package.json");
const parserVersion = ocadPkg.version;

// --- Arguments ---
const [inPath, outPath] = process.argv.slice(2);
if (!inPath || !outPath) {
  console.error("Usage: node frontend/scripts/ocd2package.mjs <entrée.ocd> <sortie.json>");
  process.exit(1);
}

const absIn = resolve(inPath);
const absOut = resolve(outPath);

// --- Lire le fichier ---
const rawData = await readFile(absIn);
const sha256 = createHash("sha256").update(rawData).digest("hex");
const fileName = basename(absIn);

// --- Parser ---
const ocadFile = await readOcad(rawData);
const objectsGeoJson = ocadToGeoJson(ocadFile, { generateSymbolElements: false });

// --- Construire le paquet ---
// Importer buildMapPackage depuis le service frontend
const { buildMapPackage } = await import("../src/services/mapPackage.js");

const pkg = buildMapPackage({ ocadFile, objectsGeoJson, fileName, sha256, parserVersion });

// --- Écrire ---
await writeFile(absOut, JSON.stringify(pkg, null, 2) + "\n", "utf-8");

console.log(`Paquet écrit : ${absOut}`);
console.log(`  ${pkg.symbols.length} symboles, ${pkg.objects.length} objets`);
console.log(`  norme détectée : à confirmer`);
console.log(`  bbox : [${pkg.bbox.join(", ")}]`);
