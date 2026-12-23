/** Échelle d'une carte OCAD : 4000 pour 1:4 000, null si le fichier ne la donne pas. */

function normalizeScale(raw) {
  const candidate = raw?.value ?? raw?.scale ?? raw
  let parsed
  if (typeof candidate === 'string') {
    const m = candidate.match(/(\d[\d\s]*)\s*$/)     // « 1:10 000 »
    parsed = m ? parseInt(m[1].replace(/\s/g, ''), 10) : null
  } else {
    parsed = candidate != null ? Math.round(candidate) : null
  }
  if (!Number.isFinite(parsed)) return null
  return parsed >= 1000 && parsed <= 50000 ? parsed : null
}

/**
 * Selon la version d'OCAD, l'échelle est dans les réglages, ou seulement dans le système de
 * coordonnées (`crs`, rendu par `getCrs()`) : c'est le cas de la carte du Dôme.
 */
export function readMapScale(ocadMap, crs) {
  const setup = ocadMap.setup
  const candidates = [
    setup?.scales?.[0], setup?.Scale, setup?.scale, ocadMap.header?.scale, crs?.scale,
  ]
  for (const raw of candidates) {
    const scale = normalizeScale(raw)
    if (scale) return scale
  }
  return null
}
