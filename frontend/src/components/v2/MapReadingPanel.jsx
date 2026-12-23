/**
 * Panneau « Lecture de la carte » — étape 2.7.
 * Affiche la norme détectée et le classement de chaque symbole.
 */

import { useState } from "react";
import { forceStandard, overrideSymbol } from "../../services/apiV2.js";

const STANDARDS = ["ISOM2017_2", "ISSPROM2019", "ISOM2000", "ISSOM2007"];

const STATUS_LABEL = {
  norme: { label: "norme", color: "#2a7a2a" },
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
  const filteredSymbols = filterSymbols(symbols, showOnlyPending);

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
          style={{ marginTop: 6, fontSize: "0.8em" }}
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

      {/* Tableau des symboles */}
      <div style={{ maxHeight: 360, overflow: "auto" }}>
      <table style={{ width: "100%", fontSize: "0.75em", borderCollapse: "collapse" }}>
        <thead>
          <tr style={{ background: "#f0f0f0" }}>
            <th style={TH}>Code</th>
            <th style={TH}>Nom</th>
            <th style={TH}>Objets</th>
            <th style={TH}>Compris comme</th>
            <th style={TH}>Statut</th>
            <th style={TH}>Corriger</th>
          </tr>
        </thead>
        <tbody>
          {filteredSymbols.map((sym) => {
            const st = STATUS_LABEL[sym.status] ?? { label: sym.status, color: "#888" };
            const role = sym.family
              ? `${sym.family}${sym.passability ? ` / ${sym.passability}` : ""}`
              : "—";
            return (
              <tr
                key={sym.sym_num}
                title={sym.note}
                onClick={() => onSelectSymbol?.(sym.sym_num)}
                style={{ cursor: "pointer" }}
              >
                <td style={TD}>{sym.code}</td>
                <td style={TD}>{sym.name}</td>
                <td style={{ ...TD, textAlign: "right" }}>{sym.n_objects}</td>
                <td style={TD}>{role}</td>
                <td style={{ ...TD, color: st.color, fontWeight: "bold" }}>{st.label}</td>
                <td style={TD} onClick={(e) => e.stopPropagation()}>
                  {sym.status !== "ignore" && (
                    <select
                      value={sym.role ?? ""}
                      onChange={(e) => handleOverride(sym.sym_num, e.target.value || null)}
                      disabled={loading}
                      style={{ fontSize: "0.9em", maxWidth: 130 }}
                    >
                      <option value="">— aucune correction —</option>
                      {ROLE_MODELS.map((r) => (
                        <option key={r} value={r}>{r}</option>
                      ))}
                    </select>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
    </div>
  );
}

const TH = {
  padding: "3px 6px",
  textAlign: "left",
  borderBottom: "1px solid #ccc",
  whiteSpace: "nowrap",
};
const TD = {
  padding: "2px 6px",
  borderBottom: "1px solid #eee",
  verticalAlign: "middle",
};
