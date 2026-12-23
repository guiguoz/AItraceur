/**
 * Échantillonnage spatial stratifié : nCols × nRows cellules, quota proportionnel
 * à la densité de chaque cellule, tri par attractiveness desc dans chaque cellule.
 * Déterministe — même entrée → même sortie.
 *
 * @param {Array<{x: number, y: number, attractiveness?: number}>} candidates
 * @param {number} n
 * @param {number} [nCols=4]
 * @param {number} [nRows=4]
 * @returns {Array}
 */
export function stratifiedSample(candidates, n, nCols = 4, nRows = 4) {
  if (candidates.length <= n) return candidates.slice()
  if (n <= 0 || !candidates.length) return []

  let xMin = candidates[0].x, xMax = xMin
  let yMin = candidates[0].y, yMax = yMin
  for (const c of candidates) {
    if (c.x < xMin) xMin = c.x; else if (c.x > xMax) xMax = c.x
    if (c.y < yMin) yMin = c.y; else if (c.y > yMax) yMax = c.y
  }
  const dx = xMax > xMin ? xMax - xMin : 1
  const dy = yMax > yMin ? yMax - yMin : 1

  const nCells = nCols * nRows
  const cells = Array.from({ length: nCells }, () => [])
  for (const c of candidates) {
    const col = Math.min(Math.floor((c.x - xMin) / dx * nCols), nCols - 1)
    const row = Math.min(Math.floor((c.y - yMin) / dy * nRows), nRows - 1)
    cells[row * nCols + col].push(c)
  }
  for (const cell of cells) {
    cell.sort((a, b) =>
      (b.attractiveness ?? 0) - (a.attractiveness ?? 0) || a.x - b.x || a.y - b.y
    )
  }

  const total = candidates.length
  const quotas = cells.map(cell => Math.floor(cell.length * n / total))
  const remainder = n - quotas.reduce((s, q) => s + q, 0)
  if (remainder > 0) {
    const eligible = cells
      .map((cell, i) => i)
      .filter(i => cells[i].length > quotas[i])
      .sort((i, j) => cells[j].length - cells[i].length || i - j)
    for (let k = 0; k < remainder; k++) quotas[eligible[k]]++
  }

  const result = []
  for (let i = 0; i < nCells; i++) {
    for (let k = 0, take = Math.min(quotas[i], cells[i].length); k < take; k++) {
      result.push(cells[i][k])
    }
  }
  return result
}

/**
 * buildGenerationParams — construit les objets de paramètres pour les deux
 * modes de génération (forêt et sprint) à partir des états App courants.
 *
 * Quand mapIdV2 est fourni, les candidats et zones interdites sont récupérés
 * depuis le registre v2 (GET /api/v2/maps/{id}/v1-inputs) et zones_source est
 * positionné à "registry" pour que _sprint_impl ignore fetch_ocad_forbidden_zones.
 *
 * @returns {Promise<{ forestParams: object, sprintParams: object }>}
 */
export async function buildGenerationParams({
  circuit,
  circuitParams,
  bbox,
  candidatePoints,
  oobZones,
  ocadLineFeatures = [],
  mapContext = null,
  segmentCacheId = null,
  forceMode = 'auto',
  detectedMode = null,
  ocadMapId = null,
  ocadBounds = null,
  ocadScale = null,
  competitionMode = false,
  getAllExistingControls = () => [],
  mapIdV2 = null,
  _getV1InputsFn = null,
  _v2InputsPreloaded = null,
}) {
  // Récupérer les entrées v2 si un mapIdV2 est fourni.
  // Si _v2InputsPreloaded est déjà disponible (pré-fetch de l'appelant), on l'utilise
  // directement pour éviter un double appel réseau.
  // Si la requête échoue, l'erreur se propage vers l'appelant pour qu'il affiche
  // un message visible (ne pas générer silencieusement sans candidats v2).
  let v2Inputs = _v2InputsPreloaded ?? null
  if (!v2Inputs && mapIdV2) {
    const fn = _getV1InputsFn ?? (await import('./apiV2.js')).getV1Inputs
    v2Inputs = await fn(mapIdV2)
  }

  const effectiveCandidates  = v2Inputs ? v2Inputs.candidate_points       : candidatePoints
  const effectiveForbidden   = v2Inputs
    ? [...v2Inputs.forbidden_zones_polygons, ...(v2Inputs.building_polygons ?? [])]
    : oobZones
  const effectiveLineFeatures = v2Inputs ? v2Inputs.line_features           : ocadLineFeatures

  const startControl  = circuit.controls.find(c => c.type === 'start')
  const finishControl = circuit.controls.find(c => c.type === 'finish')

  const ocadMapFields = ocadMapId && ocadBounds
    ? { map_id: ocadMapId, ocad_sw: ocadBounds.southWest, ocad_ne: ocadBounds.northEast }
    : {}

  const zonesSourceField = v2Inputs ? { zones_source: 'registry' } : {}

  const forestParams = {
    bounding_box:    bbox,
    method:          'genetic',
    num_variants:    1,
    circuit_type:    circuit.type,
    ...circuitParams,
    target_controls: circuitParams.target_controls ?? 12,
    ...(mapContext   && { map_context: mapContext }),
    ...(startControl  && { start_position: [startControl.lng,  startControl.lat]  }),
    ...(finishControl && { end_position:   [finishControl.lng, finishControl.lat] }),
    forbidden_zones_polygons: effectiveForbidden,
    required_controls: circuit.controls
      .filter(c => c.type === 'control')
      .map(c => ({ lat: c.lat, lng: c.lng })),
    candidate_points:    stratifiedSample(effectiveCandidates, 600),
    ...(segmentCacheId ? { segment_cache_id: segmentCacheId } : {}),
    ocad_geojson_features: effectiveLineFeatures,
    ...ocadMapFields,
    ...(ocadScale != null ? { map_scale: ocadScale } : {}),
    ...zonesSourceField,
  }

  const sprintParams = {
    bounding_box: bbox,
    ...circuitParams,
    ...(startControl  && { start_position: [startControl.lng,  startControl.lat]  }),
    ...(finishControl && { end_position:   [finishControl.lng, finishControl.lat] }),
    forbidden_zones_polygons: effectiveForbidden,
    candidate_points:    stratifiedSample(effectiveCandidates, 600),
    ...(segmentCacheId ? { segment_cache_id: segmentCacheId } : {}),
    ocad_geojson_features: effectiveLineFeatures,
    existing_controls: competitionMode
      ? getAllExistingControls().map(c => ({ lat: c.lat, lng: c.lng, circuitName: c.circuitName }))
      : [],
    ...(forceMode !== 'auto'
      ? { force_mode: forceMode }
      : detectedMode ? { force_mode: detectedMode } : {}),
    ...ocadMapFields,
    ...(ocadScale != null ? { map_scale: ocadScale } : {}),
    ...zonesSourceField,
  }

  return { forestParams, sprintParams }
}
