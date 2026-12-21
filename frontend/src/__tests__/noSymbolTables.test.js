/**
 * Test d'architecture (étape 2.9) — aucun fichier v2 de frontend/src
 * ne hardcode des tables de numéros de symboles ISOM.
 *
 * Règle : dans frontend/src (hors __tests__/), aucun fichier ne doit contenir
 * « new Set([ » suivi de trois nombres ou plus compris entre 100 et 799.
 *
 * Exception explicite : App.jsx appartient au moteur v1 (cleanup différé à l'étape 2.10).
 */

import { describe, it, expect } from "vitest";

// Fichiers v1 explicitement exclus — cleanup différé à l'étape 2.10
const V1_LAYER_EXCLUSIONS = new Set(["App.jsx"]);

/**
 * Cherche les occurrences de new Set([ contenant ≥ 3 entiers entre 100 et 799.
 * Renvoie un tableau de messages de violation.
 */
function findSymbolSetLiterals(filePath, source) {
  const violations = [];
  const SET_RE = /new Set\(\[([^\]]*)\]/g;
  let match;
  while ((match = SET_RE.exec(source)) !== null) {
    const inside = match[1];
    const nums = [...inside.matchAll(/\b(\d+)\b/g)]
      .map((m) => parseInt(m[1], 10))
      .filter((n) => n >= 100 && n <= 799);
    if (nums.length >= 3) {
      const lineNo = source.slice(0, match.index).split("\n").length;
      violations.push(
        `${filePath}:${lineNo} — new Set([ avec ${nums.length} codes ISOM : [${nums.slice(0, 6).join(", ")}…]`
      );
    }
  }
  return violations;
}

// import.meta.glob charge tous les fichiers sources (sauf __tests__/) comme chaînes brutes
const sourceFiles = import.meta.glob(
  ["../**/*.{js,jsx}", "!../__tests__/**"],
  { query: "?raw", import: "default", eager: true }
);

describe("noSymbolTables (architecture P2)", () => {
  it("aucun fichier v2 ne hardcode une table new Set([...]) de codes ISOM", () => {
    const violations = [];

    for (const [rawPath, source] of Object.entries(sourceFiles)) {
      // rawPath est du style "../components/v2/MapReadingPanel.jsx"
      const basename = rawPath.split("/").pop();
      if (V1_LAYER_EXCLUSIONS.has(basename)) continue;

      const name = rawPath.replace(/^\.\.\//, ""); // enlever le préfixe "../"
      violations.push(...findSymbolSetLiterals(name, source));
    }

    expect(violations).toEqual([]);
  });
});
