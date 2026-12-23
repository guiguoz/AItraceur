/**
 * Remplace, dans une capture de génération, ce qui décrit la carte par les entrées du
 * registre de symboles. Départ, arrivée, catégorie, distance et nombre de postes ne
 * changent pas : le banc compare ainsi le même circuit demandé, avant et après.
 *
 * Passe par mapFields(), la fonction de l'application : même choix des candidats.
 *
 * Usage : node frontend/scripts/refreshCapture.mjs <capture.json> <entrees.json> <sortie.json>
 * (entrees.json vient de backend/tools/v1_inputs.py)
 */

import { readFile, writeFile } from "node:fs/promises";
import { mapFields } from "../src/services/generationParams.js";

const [capturePath, inputsPath, outPath] = process.argv.slice(2);
if (!outPath) {
  console.error("Usage : node frontend/scripts/refreshCapture.mjs <capture.json> <entrees.json> <sortie.json>");
  process.exit(1);
}

const capture = JSON.parse(await readFile(capturePath, "utf-8"));
const mapInputs = JSON.parse(await readFile(inputsPath, "utf-8"));

// Le cache de segments a été construit avec les anciennes lignes de la carte.
delete capture.segment_cache_id;
const refreshed = { ...capture, ...mapFields({ mapInputs }) };
await writeFile(outPath, JSON.stringify(refreshed), "utf-8");
console.log(
  `${refreshed.candidate_points.length} candidats (sur ${mapInputs.candidate_points.length}), ` +
  `${refreshed.forbidden_zones_polygons.length} zones interdites, ` +
  `${refreshed.building_polygons.length} bâtiments, ${refreshed.ocad_geojson_features.length} lignes`,
);
