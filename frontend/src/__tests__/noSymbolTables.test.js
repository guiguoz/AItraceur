/**
 * Test d'architecture (étape 2.9) — aucun fichier de frontend/src
 * ne hardcode des tables de numéros de symboles ISOM.
 *
 * Règle : dans frontend/src (hors __tests__/), aucun fichier ne doit contenir :
 *   • « new Set([ » suivi de trois nombres ou plus compris entre 100 et 799
 *   • un tableau littéral « [n, n, n, ...] » de trois codes ISOM ou plus
 *
 * Exception : les lignes contenant « noqa:symbol-table » sont ignorées
 * (pont-de-secours pour extractOobZones, v1 layer exclusions, etc.).
 */

import { describe, it, expect } from "vitest";

const V1_LAYER_EXCLUSIONS = new Set();

/** Lignes contenant le marqueur d'exception. */
const NOQA_MARKER = "noqa:symbol-table";

/**
 * Cherche les occurrences de new Set([ contenant ≥ 3 entiers entre 100 et 799.
 * Les lignes portant le marqueur NOQA sont ignorées.
 * Renvoie un tableau de messages de violation.
 */
function findSymbolSetLiterals(filePath, source) {
  const violations = [];
  const lines = source.split("\n");
  const SET_RE = /new Set\(\[([^\]]*)\]/g;
  let match;
  while ((match = SET_RE.exec(source)) !== null) {
    const lineNo = source.slice(0, match.index).split("\n").length;
    if (lines[lineNo - 1]?.includes(NOQA_MARKER)) continue;
    const inside = match[1];
    const nums = [...inside.matchAll(/\b(\d+)\b/g)]
      .map((m) => parseInt(m[1], 10))
      .filter((n) => n >= 100 && n <= 799);
    if (nums.length >= 3) {
      violations.push(
        `${filePath}:${lineNo} — new Set([ avec ${nums.length} codes ISOM : [${nums.slice(0, 6).join(", ")}…]`
      );
    }
  }
  return violations;
}

/**
 * Cherche les tableaux littéraux [a, b, c, ...] contenant ≥ 3 entiers entre 100 et 799.
 * Ne signale pas les tableaux déjà couverts par findSymbolSetLiterals (new Set([...)).
 * Les lignes portant le marqueur NOQA sont ignorées.
 */
function findSymbolArrayLiterals(filePath, source) {
  const violations = [];
  const lines = source.split("\n");
  // Correspond à [...] qui n'est pas précédé de "new Set("
  const ARR_RE = /(?<!new Set\()\[([^\]]{6,})\]/g;
  let match;
  while ((match = ARR_RE.exec(source)) !== null) {
    const lineNo = source.slice(0, match.index).split("\n").length;
    if (lines[lineNo - 1]?.includes(NOQA_MARKER)) continue;
    const inside = match[1];
    const nums = [...inside.matchAll(/\b(\d+)\b/g)]
      .map((m) => parseInt(m[1], 10))
      .filter((n) => n >= 100 && n <= 799);
    if (nums.length >= 3) {
      violations.push(
        `${filePath}:${lineNo} — tableau [ avec ${nums.length} codes ISOM : [${nums.slice(0, 6).join(", ")}…]`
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
      const basename = rawPath.split("/").pop();
      if (V1_LAYER_EXCLUSIONS.has(basename)) continue;

      const name = rawPath.replace(/^\.\.\//, "");
      violations.push(...findSymbolSetLiterals(name, source));
    }

    expect(violations).toEqual([]);
  });

  it("aucun fichier v2 ne hardcode un tableau littéral [...] de codes ISOM", () => {
    const violations = [];

    for (const [rawPath, source] of Object.entries(sourceFiles)) {
      const basename = rawPath.split("/").pop();
      if (V1_LAYER_EXCLUSIONS.has(basename)) continue;

      const name = rawPath.replace(/^\.\.\//, "");
      violations.push(...findSymbolArrayLiterals(name, source));
    }

    expect(violations).toEqual([]);
  });
});
