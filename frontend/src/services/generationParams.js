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
  const effectiveForbidden   = v2Inputs ? v2Inputs.forbidden_zones_polygons : oobZones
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
    candidate_points:    effectiveCandidates.slice(0, 600),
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
    candidate_points:    effectiveCandidates.slice(0, 600),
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
