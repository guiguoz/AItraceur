/** Choix des emplacements à dessiner et à décrire sous la souris. */

/** Au-delà, l'écran serait couvert de marques et le navigateur ralentirait. */
export const MAX_VISIBLE_SITES = 4000

/**
 * Emplacements dans la fenêtre. S'il y en a trop, un sur k, valables d'abord : on voit
 * encore où sont les emplacements possibles.
 */
export function visibleSites(sites, { west, south, east, north }, max = MAX_VISIBLE_SITES) {
  const inside = sites.filter(({ lnglat: [lng, lat] }) => lng >= west && lng <= east && lat >= south && lat <= north)
  if (inside.length <= max) return { shown: inside, complete: true }
  const valid = inside.filter((s) => !s.rejected)
  const step = Math.ceil(valid.length / max)
  return { shown: valid.filter((_, i) => i % step === 0), complete: false }
}

/** L'emplacement le plus proche du curseur, à moins de `maxPx` pixels ; sinon null. */
export function nearestSite(sites, point, maxPx, toPoint) {
  let best = null
  let bestDist = maxPx
  for (const s of sites) {
    const p = toPoint(s)
    const d = Math.hypot(p.x - point.x, p.y - point.y)
    if (d <= bestDist) { best = s; bestDist = d }
  }
  return best
}
