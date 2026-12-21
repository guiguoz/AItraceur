/**
 * buildGenerationParams — construit les objets de paramètres pour les deux
 * modes de génération (forêt et sprint) à partir des états App courants.
 *
 * @returns {{ forestParams: object, sprintParams: object }}
 */
export function buildGenerationParams({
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
}) {
  const startControl  = circuit.controls.find(c => c.type === 'start')
  const finishControl = circuit.controls.find(c => c.type === 'finish')

  const ocadMapFields = ocadMapId && ocadBounds
    ? { map_id: ocadMapId, ocad_sw: ocadBounds.southWest, ocad_ne: ocadBounds.northEast }
    : {}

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
    forbidden_zones_polygons: oobZones,
    required_controls: circuit.controls
      .filter(c => c.type === 'control')
      .map(c => ({ lat: c.lat, lng: c.lng })),
    candidate_points:    candidatePoints.slice(0, 600),
    ...(segmentCacheId ? { segment_cache_id: segmentCacheId } : {}),
    ocad_geojson_features: ocadLineFeatures,
    ...ocadMapFields,
    ...(ocadScale != null ? { map_scale: ocadScale } : {}),
  }

  const sprintParams = {
    bounding_box: bbox,
    ...circuitParams,
    ...(startControl  && { start_position: [startControl.lng,  startControl.lat]  }),
    ...(finishControl && { end_position:   [finishControl.lng, finishControl.lat] }),
    forbidden_zones_polygons: oobZones,
    candidate_points:    candidatePoints.slice(0, 600),
    ...(segmentCacheId ? { segment_cache_id: segmentCacheId } : {}),
    ocad_geojson_features: ocadLineFeatures,
    existing_controls: competitionMode
      ? getAllExistingControls().map(c => ({ lat: c.lat, lng: c.lng, circuitName: c.circuitName }))
      : [],
    ...(forceMode !== 'auto'
      ? { force_mode: forceMode }
      : detectedMode ? { force_mode: detectedMode } : {}),
    ...ocadMapFields,
    ...(ocadScale != null ? { map_scale: ocadScale } : {}),
  }

  return { forestParams, sprintParams }
}
