const SAMPLE_COLS = 4
const SAMPLE_ROWS = 4

/** Rang pseudo-aléatoire tiré des seules coordonnées (≈ 1 cm) : ni l'ordre d'entrée ni
 *  l'exécution ne le changent, et il ne favorise aucun côté de la carte. */
function spreadRank(c) {
  let h = Math.imul(Math.round(c.x * 1e7) | 0, 0x9e3779b1) ^ Math.imul(Math.round(c.y * 1e7) | 0, 0x85ebca6b)
  h = Math.imul(h ^ (h >>> 15), 0x2c1b3c6d)
  h = Math.imul(h ^ (h >>> 12), 0x297a2d39)
  return (h ^ (h >>> 15)) >>> 0
}

/**
 * Partage `n` places entre des groupes, en proportion de leur taille (plus forts restes).
 * Un groupe non vide garde au moins une place tant qu'il y a assez de places pour tous.
 */
function shareOut(sizes, n) {
  const total = sizes.reduce((s, v) => s + v, 0)
  if (total <= n) return sizes.slice()
  const floor = sizes.filter(v => v > 0).length <= n ? 1 : 0
  const exact = sizes.map(v => (v * n) / total)
  const quotas = sizes.map((v, i) => (v > 0 ? Math.max(floor, Math.floor(exact[i])) : 0))
  let left = n - quotas.reduce((s, q) => s + q, 0)
  while (left !== 0) {
    const step = Math.sign(left)
    let best = -1
    for (let i = 0; i < sizes.length; i++) {
      const possible = step > 0 ? quotas[i] < sizes[i] : quotas[i] > floor
      if (!possible) continue
      if (best < 0 || step * (exact[i] - quotas[i]) > step * (exact[best] - quotas[best])) best = i
    }
    quotas[best] += step
    left -= step
  }
  return quotas
}

/**
 * Choisit `n` candidats répartis sur la carte (grille 4 × 4), puis entre les rôles de
 * chaque case (jonction, coin, élément ponctuel…), en proportion de leur nombre.
 * Sans le partage par rôle, les coins de bâtiment, les moins « attractifs », disparaîtraient.
 * Déterministe, et indépendant de l'ordre des candidats en entrée.
 *
 * @param {Array<{x: number, y: number, role?: string, isom?: number}>} candidates
 * @param {number} n
 */
export function stratifiedSample(candidates, n) {
  if (candidates.length <= n) return candidates.slice()
  if (n <= 0) return []

  let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity
  for (const c of candidates) {
    xMin = Math.min(xMin, c.x); xMax = Math.max(xMax, c.x)
    yMin = Math.min(yMin, c.y); yMax = Math.max(yMax, c.y)
  }
  const index = (v, min, max, count) =>
    max > min ? Math.min(Math.floor(((v - min) / (max - min)) * count), count - 1) : 0

  const cells = Array.from({ length: SAMPLE_COLS * SAMPLE_ROWS }, () => new Map())
  for (const c of candidates) {
    const cell = cells[index(c.y, yMin, yMax, SAMPLE_ROWS) * SAMPLE_COLS + index(c.x, xMin, xMax, SAMPLE_COLS)]
    const role = String(c.role ?? c.isom ?? '')
    if (!cell.has(role)) cell.set(role, [])
    cell.get(role).push(c)
  }

  const cellSizes = cells.map(cell => [...cell.values()].reduce((s, g) => s + g.length, 0))
  const cellQuotas = shareOut(cellSizes, n)
  return cells.flatMap((cell, i) => {
    const groups = [...cell.keys()].sort().map(role => cell.get(role))
    const quotas = shareOut(groups.map(g => g.length), cellQuotas[i])
    return groups.flatMap((group, k) =>
      group
        .map(c => [spreadRank(c), c])
        .sort(([ra, a], [rb, b]) => ra - rb || a.x - b.x || a.y - b.y)
        .slice(0, quotas[k])
        .map(([, c]) => c)
    )
  })
}

/** Nombre de candidats que le moteur v1 accepte par requête. */
export const MAX_CANDIDATES = 600

/** Mode du pont v1 (seuils de fusion et de taille) pour un type de circuit. */
export const bridgeMode = circuitType => (circuitType === 'sprint' ? 'sprint' : 'forest')

/**
 * Entrées de génération tirées de la carte chargée, via le registre de symboles v2.
 *
 * Sans carte OCAD : null (génération sur fond OpenStreetMap, comme avant).
 * Avec une carte OCAD que le registre n'a pas pu lire : erreur, avec un message pour le
 * traceur. Il ne faut jamais générer en silence sans emplacements ni zones interdites.
 */
export async function loadMapInputs({ hasOcadMap, mapIdV2, mapErrorV2 = null, circuitType, getV1Inputs }) {
  if (!hasOcadMap) return null
  if (mapErrorV2) {
    throw new Error(`La carte n'a pas pu être lue : ${mapErrorV2} Génération annulée. Rechargez la carte.`)
  }
  if (!mapIdV2) {
    throw new Error('La carte est encore en cours de lecture. Réessayez dans quelques secondes.')
  }
  try {
    return await getV1Inputs(mapIdV2, bridgeMode(circuitType))
  } catch (err) {
    throw new Error(`La carte n'a pas pu être lue : ${err.message} Génération annulée.`)
  }
}

/** Champs de requête du moteur v1 qui décrivent la carte. */
export function mapFields({ mapInputs, userZones = [], candidatePoints = [], osmZones = [] }) {
  if (!mapInputs) {
    return {
      forbidden_zones_polygons: [...userZones, ...osmZones],
      candidate_points: stratifiedSample(candidatePoints, MAX_CANDIDATES),
      ocad_geojson_features: [],
    }
  }
  return {
    forbidden_zones_polygons: [...userZones, ...mapInputs.forbidden_zones_polygons],
    // À part : l'intérieur est interdit, mais un coin de bâtiment est un bon poste.
    building_polygons: mapInputs.building_polygons,
    candidate_points: stratifiedSample(mapInputs.candidate_points, MAX_CANDIDATES),
    ocad_geojson_features: mapInputs.line_features,
    zones_source: 'registry',
  }
}

/**
 * buildGenerationParams — construit les objets de paramètres pour les deux
 * modes de génération (forêt et sprint) à partir des états App courants.
 *
 * `mapInputs` vient de loadMapInputs(). S'il est null, les candidats et les zones sont
 * ceux d'OpenStreetMap (`candidatePoints`, `osmZones`).
 *
 * @returns {{ forestParams: object, sprintParams: object }}
 */
export function buildGenerationParams({
  circuit,
  circuitParams,
  bbox,
  mapInputs = null,
  candidatePoints = [],
  osmZones = [],
  mapContext = null,
  forceMode = 'auto',
  detectedMode = null,
  ocadMapId = null,
  ocadBounds = null,
  ocadScale = null,
  competitionMode = false,
  getAllExistingControls = () => [],
}) {
  const startControl  = circuit.controls.find(c => c.type === 'start')
  const finishControl = circuit.controls.find(c => c.type === 'finish')

  const shared = {
    ...(startControl  && { start_position: [startControl.lng,  startControl.lat]  }),
    ...(finishControl && { end_position:   [finishControl.lng, finishControl.lat] }),
    ...mapFields({ mapInputs, userZones: circuit.forbiddenZones ?? [], candidatePoints, osmZones }),
    ...(ocadMapId && ocadBounds
      ? { map_id: ocadMapId, ocad_sw: ocadBounds.southWest, ocad_ne: ocadBounds.northEast }
      : {}),
    ...(ocadScale != null ? { map_scale: ocadScale } : {}),
  }

  const forestParams = {
    bounding_box:    bbox,
    method:          'genetic',
    num_variants:    1,
    circuit_type:    circuit.type,
    ...circuitParams,
    target_controls: circuitParams.target_controls ?? 12,
    ...(mapContext && { map_context: mapContext }),
    required_controls: circuit.controls
      .filter(c => c.type === 'control')
      .map(c => ({ lat: c.lat, lng: c.lng })),
    ...shared,
  }

  const sprintParams = {
    bounding_box: bbox,
    ...circuitParams,
    existing_controls: competitionMode
      ? getAllExistingControls().map(c => ({ lat: c.lat, lng: c.lng, circuitName: c.circuitName }))
      : [],
    ...(forceMode !== 'auto'
      ? { force_mode: forceMode }
      : detectedMode ? { force_mode: detectedMode } : {}),
    ...shared,
  }

  return { forestParams, sprintParams }
}
