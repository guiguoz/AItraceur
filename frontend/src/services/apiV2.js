/**
 * Client API v2 — cartes et symboles.
 * Toutes les fonctions retournent la réponse JSON (throw en cas d'erreur HTTP).
 */

const BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

async function _fetch(path, opts = {}) {
  const resp = await fetch(`${BASE}${path}`, opts);
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const json = await resp.json();
      detail = json.detail ?? detail;
    } catch {}
    throw new Error(detail);
  }
  return resp.json();
}

/**
 * Envoie un paquet de carte (Blob ou File) au serveur.
 * @returns {{ map_id: string, created: boolean, n_objects: number }}
 */
export async function uploadMapPackage(packageBlob) {
  const form = new FormData();
  form.append("package", packageBlob, "map_package.json");
  return _fetch("/api/v2/maps", { method: "POST", body: form });
}

/**
 * Récupère la lecture de la carte (détection norme + symboles classés).
 * @returns {{ map_id, detection, symbols, n_unknown_symbols, n_unknown_objects }}
 */
export async function getMapReading(mapId) {
  return _fetch(`/api/v2/maps/${mapId}/reading`);
}

/**
 * Force ou libère la norme d'une carte.
 * @param {string|null} standard - "ISOM2017_2" | "ISSPROM2019" | "ISOM2000" | "ISSOM2007" | null
 */
export async function forceStandard(mapId, standard) {
  return _fetch(`/api/v2/maps/${mapId}/standard`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ standard }),
  });
}

/**
 * Récupère les entrées v1 (candidats, zones interdites, lignes) depuis le registre v2.
 * @param {string} mapId
 * @returns {{ forbidden_zones_polygons, building_polygons, candidate_points, line_features }}
 */
export async function getV1Inputs(mapId) {
  return _fetch(`/api/v2/maps/${mapId}/v1-inputs`);
}

/**
 * Corrige le rôle d'un symbole.
 * @param {string|null} role - modèle de rôle ou null pour supprimer
 * @param {boolean} remember - mémoriser pour les autres cartes
 */
export async function overrideSymbol(mapId, symNum, role, remember = false) {
  return _fetch(`/api/v2/maps/${mapId}/symbols/${symNum}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role, remember }),
  });
}

function _put(path, body) {
  return _fetch(path, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Résumé du terrain : surfaces, avertissements, passages étroits, choix du traceur. */
export const getTerrain = (mapId) => _fetch(`/api/v2/maps/${mapId}/terrain`);

/** Calque GeoJSON : forbidden, impassable, inaccessible, mapped ou flagged. */
export const getTerrainLayer = (mapId, layer) => _fetch(`/api/v2/maps/${mapId}/terrain/layers/${layer}`);

/**
 * Emplacements de poste, y compris les refusés et leur motif. Avec un niveau ({ format, color }),
 * chaque emplacement valable dit s'il y est admis (`allowed`), sinon pourquoi (`detail_fr`).
 */
export const getSites = (mapId, level = null) => _fetch(
  `/api/v2/maps/${mapId}/sites?rejected=1${level ? `&format=${level.format}&color=${level.color}` : ""}`
);

/** Niveaux FFCO : { levels, age_limits }. */
export const getLevels = () => _fetch("/api/v2/levels");

/** Adresse complète d'un texte cité, qu'il soit sur ce serveur ou en ligne. */
export const documentUrl = (url) => (url.startsWith("/") ? `${BASE}${url}` : url);

/** Tranche un cas (« voie_ferree », « circulation », « saisonnier ») : "libre", "interdit" ou null. */
export const decideFlag = (mapId, flag, decision) => _put(`/api/v2/maps/${mapId}/flags/${flag}`, { decision });

/** Couleur la plus difficile que la carte permet, choisie par le traceur ; null pour revenir à la mesure. */
export const chooseMaxColor = (mapId, color) => _put(`/api/v2/maps/${mapId}/max-color`, { color });

/** Remplace les observations de terrain de la carte. `exported` vient d'exportToJson(). */
export const putObservations = (mapId, exported) => _put(`/api/v2/maps/${mapId}/observations`, exported);

function _post(path, body) {
  return _fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });
}

/** Prépare la carte pour l'inspecteur de jambe ; se termine quand elle est prête. */
export async function prepareLegs(mapId, isCurrent = () => true, waitMs = 500) {
  let task = await _post(`/api/v2/maps/${mapId}/prepare`);
  while (task.status === "processing" && isCurrent()) {
    await new Promise((resolve) => setTimeout(resolve, waitMs));
    task = await _fetch(`/api/v2/maps/${mapId}/prepare/${task.task_id}`);
  }
  if (task.status === "error") throw new Error(task.error);
}

/** Relief de la carte : { status, tiles_total, tiles_present, size_mb, coverage, source_fr, error }. */
export const getRelief = (mapId) => _fetch(`/api/v2/maps/${mapId}/relief`);

/** Fait télécharger les altitudes de l'IGN qui manquent ; suivre avec getRelief. */
export const downloadRelief = (mapId) => _post(`/api/v2/maps/${mapId}/relief/download`);

/** Itinéraires entre deux points [lng, lat], à l'allure d'une catégorie ({ format, category }). */
export const inspectLeg = (mapId, [a, b], { format, category }) =>
  _post(`/api/v2/maps/${mapId}/leg`, { a: { lnglat: a }, b: { lnglat: b }, format, category });

/** Itinéraires entre deux postes d'un circuit. L'emplacement prime sur les coordonnées : il dit de quel côté du mur on est. */
export const legWays = (mapId, a, b, format) => {
  const end = ({ site_id, lnglat }) => (/^(depart|arrivee|point-\d+)$/.test(site_id) ? { lnglat } : { site_id });
  return _post(`/api/v2/maps/${mapId}/leg`, { a: end(a), b: end(b), format });
};

// ---------------------------------------------------------------------------
// Nouveau générateur de circuits (étape 6.8)
// ---------------------------------------------------------------------------

/** Suit un calcul de circuit jusqu'au bout ; null si l'écran n'en a plus besoin. */
async function _runCourseTask(mapId, path, body, { onProgress, isCurrent = () => true, waitMs = 700 } = {}) {
  let task = await _post(`/api/v2/maps/${mapId}/${path}`, body);
  while (task.status === "processing") {
    if (!isCurrent()) return null;
    onProgress?.(task);
    await new Promise((resolve) => setTimeout(resolve, waitMs));
    task = await _fetch(`/api/v2/maps/${mapId}/course-tasks/${task.task_id}`);
  }
  if (task.status === "error") throw new Error(task.error);
  return isCurrent() ? task.result : null;
}

/** Propose des circuits : { catalog, target, courses, reason_fr }. */
export const proposeCourses = (mapId, brief, options) => _runCourseTask(mapId, "courses", brief, options);

/** Cherche les bonnes jambes seulement, pour le mode pas à pas : { catalog_id, … }. */
export const buildCatalog = (mapId, brief, options) => _runCourseTask(mapId, "catalog", brief, options);

/** Juge un circuit dessiné : { ok, controls, legs, violations, remarks, totals }. */
export const checkCourse = (mapId, brief, controls, options) =>
  _runCourseTask(mapId, "courses/check", { brief, controls }, options);

/** Meilleures jambes au départ du dernier poste posé : { legs, to_finish }. */
export const nextLegs = (mapId, catalogId, brief, placed) =>
  _post(`/api/v2/maps/${mapId}/catalogs/${catalogId}/next-legs`, { brief, placed });

/** « Un autre poste ici » : { courses }, où seul le poste `place` change. */
export const alternativesAt = (mapId, catalogId, brief, siteIds, place) =>
  _post(`/api/v2/maps/${mapId}/catalogs/${catalogId}/alternatives`, { brief, site_ids: siteIds, place });

/** Garde la trace d'un choix du traceur ({ kind, siteIds, offered, place, ok }). Ne gêne jamais l'écran. */
export const noteChoice = (mapId, { format, color, category }, { kind, siteIds, ...rest }) =>
  _post(`/api/v2/maps/${mapId}/choices`, { kind, format, color, category, site_ids: siteIds, ...rest })
    .catch((e) => console.warn("Choix non enregistré :", e.message));

/** Fichier IOF XML 3.0 des circuits : { xml, controls: [{ code, label_fr }], courses }. */
export const exportCourses = (request) => _post("/api/v2/courses/export", request);

// ---------------------------------------------------------------------------
// Mode compétition (étape 12.1)
// ---------------------------------------------------------------------------

/** Modèles d'événement : [{ id, label_fr, format, color_event, source_fr, source_url, circuits }]. */
export const getEventTemplates = () => _fetch("/api/v2/events/templates").then((r) => r.templates);

/** Temps de chaque catégorie avant de tracer, pour [{ format, categories }] : [{ fits, colors }]. */
export const fitCategories = (rows) => _post("/api/v2/events/fit", { circuits: rows }).then((r) => r.circuits);

/** Juge tous les circuits ensemble : { circuits, findings, places }. */
export const checkEvent = (mapId, body, options) => _runCourseTask(mapId, "events/check", body, options);
