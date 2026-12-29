/** Mode compétition (étape 12.1) : tous les circuits d'un événement, et leur vérification d'ensemble. */

import { courseRequest, drawnControls } from './courses.js'
import { circuitName, paceCategory } from './levels.js'

/** « H60, d65 » → ['H60', 'D65'] ; vide → [] ; une catégorie illisible → null. */
export function parseCategories(text) {
  const found = text.toUpperCase().split(/[\s,;/+]+/).filter(Boolean).map((t) => t.match(/^([DH])(\d{2})E?$/))
  return found.includes(null) ? null : [...new Set(found.map(([, sex, age]) => sex + age))]
}

/** Catégories d'un circuit ; un circuit d'avant le mode compétition n'en a qu'une. */
export const categoriesOf = (circuit) => circuit.categories
  ?? (circuit.category ? [`${circuit.sex}${parseInt(circuit.category, 10)}`] : [])

/** La première catégorie sert de référence : âge, allure, temps du vainqueur. */
export const withCategories = (circuit, categories) => ({
  ...circuit, categories, sex: categories[0]?.[0] ?? null, category: categories[0]?.slice(1) ?? null,
})

/** « M – H60, H65 » : le règlement veut le nom du circuit et ses catégories sur la carte (art. XII.2.1). */
export const eventName = (name, categories) => (categories.length ? `${name} – ${categories.join(', ')}` : name)

/** Change les catégories, et le nom s'il venait d'elles. */
export function recategorized(circuit, categories) {
  const old = categoriesOf(circuit)
  const changed = withCategories(circuit, categories)
  const suffix = ` – ${old.join(', ')}`
  if (old.length && circuit.name.endsWith(suffix)) return { ...changed, name: eventName(circuit.name.slice(0, -suffix.length), categories) }
  return circuit.name === circuitName(circuit) ? { ...changed, name: circuitName(changed) } : changed
}

/** Couleur imposée par la carte : seul un nom fait de la couleur change avec elle. */
export const recolored = (circuit, color) => ({
  color, ...(circuit.name === circuitName(circuit) && { name: circuitName({ ...circuit, color }) }),
})

const ends = (circuits) => ['start', 'finish'].map(
  (type) => circuits.flatMap((c) => c.controls).find((c) => c.type === type),
).filter(Boolean)

/** Circuits d'un modèle, avec le départ et l'arrivée déjà posés sur un autre circuit. */
export function circuitsFrom(template, rows, existing, newId = () => crypto.randomUUID()) {
  const shared = ends(existing)
  return rows.map(({ name, categories, color }) => withCategories({
    id: newId(), name: eventName(name, categories), format: template.format, color,
    controls: shared.map((c, i) => ({ ...c, order: i + 1 })),
    forbiddenZones: [], status: 'setup', aiSuggestions: [], suggestionIdx: 0,
  }, categories))
}

/** Donne le départ et l'arrivée du circuit ouvert à ceux qui n'en ont pas ; les autres gardent les leurs. */
export function shareEnds(circuits, from) {
  return circuits.map((c) => {
    const missing = ends([from]).filter(({ type }) => !c.controls.some((x) => x.type === type))
    return missing.length ? { ...c, controls: arranged([...c.controls, ...missing]) } : c
  })
}

export const lacksEnds = (circuits, from) => circuits.filter((c) => c.id !== from?.id && shareEnds([c], from)[0] !== c)

const RANK = { start: 0, control: 1, finish: 2 }

/** Départ, postes, arrivée, numérotés à la suite : une arrivée posée d'avance ne décale plus les postes. */
export const arranged = (controls) => controls
  .map((c, i) => [c, i])
  .sort(([a, i], [b, j]) => (RANK[a.type] ?? 1) - (RANK[b.type] ?? 1) || a.order - b.order || i - j)
  .map(([c], i) => ({ ...c, order: i + 1 }))

const places = (circuit) => arranged(circuit.controls).filter((c) => c.type === 'control')
const isTraced = (circuit) => circuit.controls.some((c) => c.type === 'start') && places(circuit).length > 0

/** Demande de vérification : { ids, skipped, body } ; `ids` retrouve un circuit dans la réponse. */
export function eventRequest(circuits, { colorEvent, paces }) {
  const traced = circuits.filter(isTraced)
  return {
    ids: traced.map((c) => c.id),
    skipped: circuits.filter((c) => !isTraced(c)).map((c) => c.name),
    body: {
      color_event: colorEvent,
      circuits: traced.map((c) => ({
        name: c.name, categories: categoriesOf(c), controls: drawnControls(c),
        brief: courseRequest(c, { paces: paces?.[c.format] ?? [], timed: Boolean(c.category) }),
      })),
    },
  }
}

/** Réunit en un seul poste ceux qu'une remarque désigne, là où se trouve le premier. `ids` : circuits de la réponse. */
export function mergeStops(circuits, ids, stops) {
  const at = (stop) => {
    const circuit = circuits.find((c) => c.id === ids[stop.circuit])
    return circuit && places(circuit)[stop.place - 1]
  }
  const kept = at(stops[0])
  if (!kept) return circuits
  const moved = new Set(stops.slice(1).map(at).filter(Boolean).map((c) => c.id))
  const touched = new Set(stops.slice(1).map((s) => ids[s.circuit]))
  const { lat, lng, siteId } = kept
  return circuits.map((c) => (touched.has(c.id)
    ? { ...c, controls: c.controls.map((x) => (moved.has(x.id) ? { ...x, lat, lng, siteId } : x)) } : c))
}

/**
 * Catégories des autres circuits de même couleur et de même départ : le serveur cherche alors les jambes une seule fois
 * pour tous. Un circuit sans départ prendra sans doute celui-ci.
 */
export function alongside(circuits, active, paces) {
  const at = (circuit, type) => circuit.controls.find((c) => c.type === type)
  const same = (circuit, type) => {
    const [a, b] = [at(circuit, type), at(active, type)]
    return !a || !b || (a.lat === b.lat && a.lng === b.lng)
  }
  const found = circuits
    .filter((c) => c.id !== active.id && c.format === active.format && c.color === active.color && c.category)
    .filter((c) => same(c, 'start') && same(c, 'finish'))
    .map((c) => paceCategory(paces, c))
  return [...new Set(found)].sort()
}

/** Postes des autres circuits, un par emplacement, avec les noms de ceux qui y passent. */
export function otherControls(circuits, active) {
  const known = new Map((active?.controls ?? []).map((c) => [`${c.lat},${c.lng}`, null]))
  for (const circuit of circuits) {
    if (circuit.id === active?.id) continue
    for (const c of circuit.controls) {
      const key = `${c.lat},${c.lng}`
      if (!known.has(key)) known.set(key, { ...c, circuitNames: [] })
      const other = known.get(key)
      if (other && !other.circuitNames.includes(circuit.name)) other.circuitNames.push(circuit.name)
    }
  }
  return [...known.values()].filter(Boolean)
}

// ---------------------------------------------------------------------------
// Textes
// ---------------------------------------------------------------------------

const asked = ([low, high]) => (low === high ? `${low}` : `${low} à ${high}`)

/** « H80 : environ 63 min, au lieu de 50 » ; null si le temps convient ou n'est pas connu. */
export function gapText({ category, asked_min, estimated_min, gap_min, reliability }) {
  if (!gap_min) return null
  const unsure = reliability === 'faible' ? ', estimation peu sûre' : ''
  return `${category} : environ ${estimated_min} min, au lieu de ${asked(asked_min)}${unsure}`
}

/** « H16 : environ 52 min (50 demandées) » */
export function fitText({ category, asked_min, estimated_min }) {
  if (estimated_min == null) return `${category} : aucune course relevée ne donne son allure`
  return `${category} : environ ${estimated_min} min${asked_min ? ` (${asked(asked_min)} demandées)` : ''}`
}

const s = (n) => (n > 1 ? 's' : '')

/** Bilan des postes à poser. */
export function placesTexts({ n, n_visits, n_single }, nCircuits) {
  const lines = [`${n} poste${s(n)} à poser pour ${nCircuits} circuit${s(nCircuits)}.`]
  if (nCircuits > 1) {
    lines.push(n < n_visits
      ? `Sans poste commun, il en faudrait ${n_visits} : ${Math.round(100 * (1 - n / n_visits))} % de moins.`
      : 'Aucun poste commun pour l’instant.')
    if (n_single && n < n_visits) lines.push(`${n_single} ne ser${n_single > 1 ? 'vent' : 't'} qu’à un seul circuit.`)
  }
  return lines
}
