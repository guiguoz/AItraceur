/** Nouveau générateur (étape 6.8) : demande envoyée au serveur, textes, passage à l'éditeur de circuit. */

import { paceCategory } from './levels.js'

const ofType = (controls, type) => controls.find((c) => c.type === type)
const inOrder = (controls) => controls.filter((c) => c.type === 'control').sort((a, b) => a.order - b.order)
const point = ({ lng, lat }) => ({ lnglat: [lng, lat] })

/**
 * Générateur ouvert : le nouveau dès que la carte est lue, sauf en longue distance, dont les règles restent à revoir (V44).
 * Un choix fait à la main l'emporte. Sans carte lue, seul l'ancien sait travailler.
 */
export const defaultEngine = (format) => (format === 'ld' ? 'v1' : 'v2')
export const engineFor = (ready, format, chosen) => (ready ? chosen ?? defaultEngine(format) : 'v1')

/** Ce qui manque au circuit pour lancer une recherche ; null si tout est là. */
export function missingText(controls) {
  return ofType(controls, 'start') ? null : 'Placez d’abord le départ sur la carte (outil « Départ »).'
}

/**
 * Demande du traceur. Sans arrivée posée, le circuit revient au départ.
 * `timed` : la longueur suit le temps du vainqueur de la catégorie, sinon la distance de la couleur.
 */
export function courseRequest(circuit, { paces, timed, nControls, locked = [], seed = 0 }) {
  const start = ofType(circuit.controls, 'start')
  return {
    format: circuit.format,
    color: circuit.color,
    start: point(start),
    finish: point(ofType(circuit.controls, 'finish') ?? start),
    category: timed ? paceCategory(paces, circuit) : null,
    n_controls: nControls,
    required: locked,
    seed,
  }
}

/** Postes dessinés par le traceur, dans l'ordre du circuit ; ceux d'une proposition gardent leur emplacement. */
export const drawnControls = (circuit) => inOrder(circuit.controls)
  .map((c) => (c.siteId ? { ...point(c), site_id: c.siteId } : point(c)))

/** « 12-18 » → [12, 18] ; « 15 » → [15, 15] ; vide → null ; autre chose → undefined. */
export function parseCount(text) {
  if (!text.trim()) return null
  const found = text.trim().match(/^(\d{1,2})(?:\s*(?:-|à)\s*(\d{1,2}))?$/)
  if (!found) return undefined
  const [low, high] = [Number(found[1]), Number(found[2] ?? found[1])]
  return low > 0 && low <= high ? [low, high] : undefined
}

/** Le circuit proposé, au format de l'éditeur. `siteId` retrouve l'emplacement sur la carte. */
export function editorControls(course, newId = () => crypto.randomUUID()) {
  const last = course.controls.length - 1
  return course.controls.map(({ site_id, lnglat: [lng, lat] }, i) => ({
    id: newId(), lat, lng, order: i + 1, siteId: site_id,
    type: i === 0 ? 'start' : i === last ? 'finish' : 'control',
  }))
}

// ---------------------------------------------------------------------------
// Textes
// ---------------------------------------------------------------------------

const km = (m) => `${(m / 1000).toFixed(1).replace('.', ',')} km`

/** « 14 min » : arrondi à la minute, la vitesse de base n'est qu'un ordre de grandeur. */
export const minutesText = (s) => `${Math.max(1, Math.round(s / 60))} min`

/** Résumé d'un circuit : ce que le traceur annonce, puis ce que l'on court. */
export function totalsTexts({ length_m, run_m, climb_m, time_s, n_controls }, category) {
  return [
    `${n_controls} poste${n_controls > 1 ? 's' : ''}`,
    `${km(length_m)} sous le trait`,
    `${km(run_m)} à courir`,
    climb_m == null ? 'montées inconnues' : `${climb_m} m de montée`,
    `${minutesText(time_s)} pour le vainqueur ${category ?? 'H21'}`,
  ]
}

export function legTexts({ straight_m, run_m, climb_m, time_s }) {
  const [min, s] = [Math.floor(time_s / 60), Math.round(time_s % 60)]
  return [
    `${straight_m} m sous le trait`,
    `${run_m} m à courir`,
    climb_m ? `${climb_m} m de montée` : null,
    min ? `${min} min ${String(s).padStart(2, '0')}` : `${s} s`,
  ].filter(Boolean)
}

/** Intérêt d'une jambe en mots : la note sert à comparer, elle n'est pas une mesure. */
export function interestText(interest) {
  if (interest >= 0.6) return 'jambe forte'
  return interest >= 0.35 ? 'jambe correcte' : 'jambe de liaison'
}

export function progressText({ stage_fr, done, total }) {
  return total ? `${stage_fr} : ${Math.round((100 * done) / total)} %` : `${stage_fr}…`
}

/** Bilan de la recherche des jambes, avec les refus les plus fréquents. */
export function catalogTexts({ n_allowed_sites, n_sites, examined, conform, refused }) {
  return [
    `${n_allowed_sites} emplacements possibles à ce niveau, ${n_sites} gardés autour du départ.`,
    `${examined} jambes examinées, ${conform} conviennent.`,
    ...refused.slice(0, 3).map(({ label_fr, n }) => `${n} refusées : ${label_fr.toLowerCase()}.`),
  ]
}
