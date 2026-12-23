/** Textes du panneau « Terrain et emplacements ». */

export const REJECT_LABELS = {
  symbole_a_confirmer: 'symbole à confirmer dans « Lecture de la carte »',
  terrain_absent: 'absent sur le terrain, d’après votre observation',
  terrain_inaccessible: 'inaccessible sur le terrain, d’après votre observation',
  hors_zone: 'hors de la carte',
  bord_de_carte: 'trop près du bord de la carte',
  interdit: 'en zone interdite',
  multi_niveaux: 'passage sur deux niveaux',
  inaccessible: 'on ne peut pas y aller sans traverser un interdit ou un obstacle',
}

export const FLAG_LABELS = {
  voie_ferree: 'Voies ferrées',
  circulation: 'Routes à grande circulation',
  saisonnier: 'Cultures',
}

const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1)

/** Info-bulle d'un emplacement. */
export function siteTooltip(site) {
  const name = capitalize(site.label)
  if (site.rejected) return `${name} — refusé : ${REJECT_LABELS[site.rejected] ?? site.rejected}`
  return site.allowed === false ? `${name} — pas à ce niveau : ${site.detail_fr}` : name
}

/** « 2 zones accessibles seulement par un passage étroit » ; null s'il n'y en a pas. */
export function narrowAccessText(n) {
  if (!n) return null
  return n === 1
    ? '1 zone accessible seulement par un passage étroit'
    : `${n} zones accessibles seulement par un passage étroit`
}

/** Nombre d'emplacements refusés par motif, du plus fréquent au moins fréquent. */
export function countRejected(sites) {
  const counts = new Map()
  for (const s of sites) if (s.rejected) counts.set(s.rejected, (counts.get(s.rejected) ?? 0) + 1)
  return [...counts].sort((a, b) => b[1] - a[1])
}
