/** Choix des emplacements à dessiner et à décrire sous la souris. */

/** Au-delà, l'écran serait couvert de marques et le navigateur ralentirait. */
export const MAX_VISIBLE_SITES = 4000

/**
 * Emplacements dans la fenêtre. S'il y en a trop, un sur k, valables d'abord : on voit
 * encore où sont les emplacements possibles (ou admis, si un niveau est choisi).
 */
export function visibleSites(sites, { west, south, east, north }, max = MAX_VISIBLE_SITES) {
  const inside = sites.filter(({ lnglat: [lng, lat] }) => lng >= west && lng <= east && lat >= south && lat <= north)
  if (inside.length <= max) return { shown: inside, complete: true }
  const valid = inside.filter((s) => !s.rejected)
  // Les emplacements admis au niveau choisi passent avant les autres.
  const useful = valid.some((s) => s.allowed) ? valid.filter((s) => s.allowed) : valid
  const step = Math.ceil(useful.length / max)
  return { shown: useful.filter((_, i) => i % step === 0), complete: false }
}

/** Rond plein : admis au niveau du circuit. Rond vide : possible, mais pas à ce niveau (ou aucun niveau choisi). */
export function siteStyle({ allowed }) {
  if (allowed === false) return { color: '#7c3aed', fill: false }   // ni l'orange du relief, ni le vert des arbres
  return { color: '#16a34a', fill: allowed === true, fillOpacity: 0.85 }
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
