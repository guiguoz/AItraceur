import { describe, it, expect } from "vitest";
import { countSymbolsToConfirm, filterSymbols } from "../components/v2/MapReadingPanel.jsx";

/** Fabrique un symbole minimal. */
function sym(sym_num, status) {
  return { sym_num, status, code: `${sym_num}.0`, name: "Test", n_objects: 1 };
}

const SAMPLE = [
  sym(521000, "norme"),
  sym(520000, "inconnu"),
  sym(515000, "conflit"),
  sym(516000, "nom"),
  sym(522000, "herite"),
  sym(709000, "ignore"),
  sym(401000, "corrige"),
];

describe("countSymbolsToConfirm", () => {
  it("compte uniquement les statuts à confirmer", () => {
    expect(countSymbolsToConfirm(SAMPLE)).toBe(4); // inconnu, conflit, nom, herite
  });

  it("retourne 0 si tout est classé", () => {
    const all_known = [
      sym(1, "norme"), sym(2, "corrige"), sym(3, "ignore"),
    ];
    expect(countSymbolsToConfirm(all_known)).toBe(0);
  });
});

describe("filterSymbols", () => {
  it("retourne tous les symboles si showOnlyPending=false", () => {
    const result = filterSymbols(SAMPLE, false);
    expect(result).toHaveLength(SAMPLE.length);
  });

  it("ne retourne que les symboles à confirmer si showOnlyPending=true", () => {
    const result = filterSymbols(SAMPLE, true);
    expect(result.every((s) => ["nom", "conflit", "inconnu", "herite"].includes(s.status))).toBe(true);
    expect(result).toHaveLength(4);
  });

  it("trie par sym_num croissant", () => {
    const shuffled = [sym(300, "norme"), sym(100, "norme"), sym(200, "norme")];
    const result = filterSymbols(shuffled, false);
    expect(result.map((s) => s.sym_num)).toEqual([100, 200, 300]);
  });

  it("ne modifie pas le tableau original", () => {
    const original = [sym(300, "norme"), sym(100, "norme")];
    filterSymbols(original, false);
    expect(original[0].sym_num).toBe(300); // ordre inchangé
  });
});
