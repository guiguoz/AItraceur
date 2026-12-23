/**
 * Panneau « Lecture de la carte » — étape 2.7.
 * Affiche la norme détectée et le classement de chaque symbole.
 */

import { useState } from "react";
import { forceStandard, overrideSymbol } from "../../services/apiV2.js";

const STANDARDS = ["ISOM2017_2", "ISSPROM2019", "ISOM2000", "ISSOM2007"];

const STATUS_LABEL = {
  norme: { label: "norme", color: "#2a7a2a" },
  confirme: { label: "confirmé", color: "#2a7a2a" },
  herite: { label: "hérité", color: "#b07a00" },
  nom: { label: "nom", color: "#b07a00" },
  conflit: { label: "conflit", color: "#c0392b" },
  corrige: { label: "corrigé", color: "#1a6a9a" },
  inconnu: { label: "inconnu", color: "#888" },
  ignore: { label: "ignoré", color: "#bbb" },
};

const ROLE_MODELS = [
  "interdit", "infranchissable", "batiment", "auvent", "zone_pavee",
  "chemin_net", "chemin_peu_visible", "ligne_nette", "ligne_peu_nette",
  "vegetation_V1", "vegetation_V2", "vegetation_V3", "vegetation_V4", "vegetation_V5",
  "eau_franchissable", "ponctuel_evident", "ponctuel_moyen", "ponctuel_fin",
  "courbe_de_niveau", "ignorer",
];

/** Nombre de symboles à confirmer. */
export function countSymbolsToConfirm(symbols) {
  return symbols.filter((s) =>
    ["nom", "conflit", "inconnu", "herite"].includes(s.status)
  ).length;
}

/** Filtre et trie les symboles. */
export function filterSymbols(symbols, showOnlyPending) {
  const pending = ["nom", "conflit", "inconnu", "herite"];
  const list = showOnlyPending ? symbols.filter((s) => pending.includes(s.status)) : symbols;
  return [...list].sort((a, b) => a.sym_num - b.sym_num);
}

export default function MapReadingPanel({ mapId, reading, onReadingChanged, onSelectSymbol }) {
  const [showOnlyPending, setShowOnlyPending] = useState(false);
  const [showStandardPicker, setShowStandardPicker] = useState(false);
  const [remember, setRemember] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  if (!reading) return null;

  const { detection, symbols } = reading;
  const toConfirm = countSymbolsToConfirm(symbols);
  const objectsToConfirm = filterSymbols(symbols, true).reduce((n, s) => n + s.n_objects, 0);
  const filteredSymbols = filterSymbols(symbols, showOnlyPending).filter((s) => s.n_objects > 0);

  async function handleForceStandard(std) {
    setLoading(true);
    setError(null);
    try {
      await forceStandard(mapId, std);
      setShowStandardPicker(false);
      await onReadingChanged?.();
    } catch (e) {
      setError(`La norme n'a pas pu être changée : ${e.message}`);
    } finally {
      setLoading(false);
    }
  }

  async function handleOverride(symNum, role) {
    setLoading(true);
    setError(null);
    try {
      await overrideSymbol(mapId, symNum, role || null, remember);
      await onReadingChanged?.();
    } catch (e) {
      setError(`La correction n'a pas été enregistrée : ${e.message}`);
    } finally {
      setLoading(false);
    }
  }

  const confidencePct = Math.round(detection.confidence * 100);
  const needsConfirmation = detection.needs_confirmation;

  return (
    <div className="map-reading-panel" style={{ padding: 8, background: "#fff", color: "#222", borderRadius: 6 }}>
      {error && <p style={{ color: "#c0392b", fontSize: "0.85em", marginBottom: 6 }}>{error}</p>}
      {/* Bandeau norme */}
      <div style={{
        background: needsConfirmation ? "#fff3cd" : "#d4edda",
        border: `1px solid ${needsConfirmation ? "#ffc107" : "#c3e6cb"}`,
        borderRadius: 4,
        padding: "8px 12px",
        marginBottom: 8,
      }}>
        <strong>
          Norme reconnue : {detection.standard ?? "inconnue"}
        </strong>
        {detection.standard && (
          <span style={{ color: "#666", marginLeft: 8 }}>
            (confiance {confidencePct}%)
          </span>
        )}
        <div style={{ fontSize: "0.85em", color: "#555", marginTop: 4 }}>
          {detection.evidence.slice(0, 3).join(" · ")}
        </div>
        <button
          onClick={() => setShowStandardPicker(!showStandardPicker)}
          style={{ marginTop: 6, fontSize: "0.8em", border: "1px solid #999", borderRadius: 4, padding: "2px 8px" }}
        >
          Ce n'est pas la bonne norme
        </button>
        {showStandardPicker && (
          <div style={{ marginTop: 6, display: "flex", gap: 6, flexWrap: "wrap" }}>
            {STANDARDS.map((s) => (
              <button
                key={s}
                onClick={() => handleForceStandard(s)}
                style={{
                  fontWeight: s === detection.standard ? "bold" : "normal",
                  fontSize: "0.8em",
                }}
                disabled={loading}
              >
                {s}
              </button>
            ))}
            <button onClick={() => handleForceStandard(null)} style={{ fontSize: "0.8em" }}>
              Auto-détection
            </button>
          </div>
        )}
      </div>

      {/* Compteur symboles à confirmer */}
      {toConfirm > 0 && (
        <div style={{
          background: "#fff3cd",
          border: "1px solid #ffc107",
          borderRadius: 4,
          padding: "4px 10px",
          marginBottom: 8,
          fontSize: "0.9em",
          fontWeight: "bold",
        }}>
          {toConfirm} symbole{toConfirm > 1 ? "s" : ""} ({objectsToConfirm} objet{objectsToConfirm > 1 ? "s" : ""}) à confirmer
        </div>
      )}

      {/* Filtre */}
      <label style={{ fontSize: "0.85em", display: "block", marginBottom: 6 }}>
        <input
          type="checkbox"
          checked={showOnlyPending}
          onChange={(e) => setShowOnlyPending(e.target.checked)}
          style={{ marginRight: 4 }}
        />
        Afficher uniquement les symboles à confirmer
      </label>
      <label style={{ fontSize: "0.85em", display: "block", marginBottom: 6 }}>
        <input
          type="checkbox"
          checked={remember}
          onChange={(e) => setRemember(e.target.checked)}
          style={{ marginRight: 4 }}
        />
        Retenir mes corrections pour mes autres cartes
      </label>

      {/* Symboles utilisés par la carte — sur deux lignes, le panneau est étroit */}
      <ul style={{ maxHeight: 360, overflowY: "auto", listStyle: "none", margin: 0, padding: 0, fontSize: "0.8em" }}>
        {filteredSymbols.map((sym) => {
          const st = STATUS_LABEL[sym.status] ?? { label: sym.status, color: "#888" };
          return (
            <li
              key={sym.sym_num}
              title={sym.note}
              onClick={() => onSelectSymbol?.(sym.sym_num)}
              style={{ cursor: "pointer", padding: "5px 2px", borderBottom: "1px solid #eee" }}
            >
              <div>
                <strong>{sym.code}</strong> {sym.name || "(sans nom)"}{" "}
                <span style={{ color: "#777" }}>× {sym.n_objects}</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                <span>{describeRole(sym)}</span>
                <span style={{ color: st.color, fontWeight: "bold" }}>{st.label}</span>
              </div>
              {sym.status !== "ignore" && (
                <select
                  aria-label={`Corriger ${sym.code}`}
                  value={sym.role ?? ""}
                  onClick={(e) => e.stopPropagation()}
                  onChange={(e) => handleOverride(sym.sym_num, e.target.value || null)}
                  disabled={loading}
                  style={{ width: "100%", marginTop: 3, background: "#fff", border: "1px solid #ccc", borderRadius: 3 }}
                >
                  <option value="">Corriger…</option>
                  {ROLE_MODELS.map((r) => (
                    <option key={r} value={r}>{r.replaceAll("_", " ")}</option>
                  ))}
                </select>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** « Compris comme » : famille et passage, en clair. */
function describeRole(sym) {
  if (!sym.family) return "non compris";
  return [sym.family, sym.passability].filter(Boolean).join(", ").replaceAll("_", " ");
}
