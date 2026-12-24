/**
 * Niveaux FFCO côté interface : noms, choix possibles, limites d'âge, réglages de génération.
 * Les règles et leurs sources viennent du serveur (GET /api/v2/levels) ; rien n'est recopié ici.
 */

export const FORMATS = [
  { id: 'sprint', label: 'Sprint', short: 'Sprint' },
  { id: 'md', label: 'Moyenne distance', short: 'MD' },
  { id: 'ld', label: 'Longue distance', short: 'LD' },
]

export const COLORS = {
  vert:   { label: 'Vert',   hex: '#16a34a' },
  bleu:   { label: 'Bleu',   hex: '#2563eb' },
  jaune:  { label: 'Jaune',  hex: '#eab308' },
  orange: { label: 'Orange', hex: '#f97316' },
  violet: { label: 'Violet', hex: '#9333ea' },
  noir:   { label: 'Noir',   hex: '#111827' },
}

const ORDER = Object.keys(COLORS)

/** Niveaux d'un format, du plus facile au plus difficile. */
export const levelsOf = (levels, format) => levels.filter((l) => l.format === format)

export const findLevel = (levels, format, color) =>
  levels.find((l) => l.format === format && l.color === color) ?? null

/** Format d'une carte sans circuit, d'après sa norme. */
export const defaultFormat = (standard) => (/^ISSP?R?OM/.test(standard) ? 'sprint' : 'md')

/** « Bleu MD », « Bleu MD H12 » */
export function circuitName({ format, color, sex, category }) {
  const short = FORMATS.find((f) => f.id === format)?.short ?? format
  return [COLORS[color]?.label ?? color, short, category && `${sex}${category}`].filter(Boolean).join(' ')
}

// ---------------------------------------------------------------------------
// Limites d'âge
// ---------------------------------------------------------------------------

/** Ligne du tableau des âges pour une catégorie (« 12 », « 21E ») ; null pour un adulte. */
function ageRow(ageLimits, category) {
  const age = parseInt(category, 10)
  return ageLimits?.rows.find((r) => age <= r.max_age) ?? null
}

/** Avertissement si la couleur dépasse ce que la FFCO permet à cet âge ; null sinon. */
export function ageWarning(ageLimits, category, color) {
  const row = category ? ageRow(ageLimits, category) : null
  if (!row || ORDER.indexOf(color) <= ORDER.indexOf(row.color)) return null
  const label = (c) => COLORS[c].label.toLowerCase()
  const source = ageLimits.source.ref_fr
  if (color === row.color_if_acquired) {
    return `À ${category} ans, le niveau ${label(color)} est réservé aux jeunes qui l’ont déjà acquis (${source}).`
  }
  return `Trop difficile à ${category} ans : le maximum est ${label(row.color)}, `
    + `ou ${label(row.color_if_acquired)} si ce niveau est déjà acquis (${source}).`
}

// ---------------------------------------------------------------------------
// Niveau maximal de la carte
// ---------------------------------------------------------------------------

/**
 * Couleur tracée à la place de celle demandée, quand la carte est trop facile ; null si elle convient.
 * `mapLevel` : { max_color, reason_fr } de GET …/terrain, null pour une carte de ville.
 */
export function mapLimit(mapLevel, { format, color }) {
  if (!mapLevel || format === 'sprint' || ORDER.indexOf(color) <= ORDER.indexOf(mapLevel.max_color)) return null
  return { color: mapLevel.max_color, text: limitText(color, mapLevel.max_color, mapLevel.reason_fr) }
}

/** Prévient que le circuit n'aura pas la couleur demandée. */
export function limitText(asked, color, reason) {
  const label = (c) => COLORS[c].label.toLowerCase()
  return `Cette carte ne permet pas un circuit ${label(asked)} : ${label(color)} au mieux. ${reason} `
    + `Le circuit est donc tracé en ${label(color)}, et en porte le nom.`
}

// ---------------------------------------------------------------------------
// Allure des catégories
// ---------------------------------------------------------------------------

/** Catégorie dont l'allure sert au calcul : celle du circuit si des courses la renseignent, sinon H21. */
export function paceCategory(paces, circuit) {
  const wanted = circuit?.category ? `${circuit.sex}${parseInt(circuit.category, 10)}` : null
  return paces.some((p) => p.category === wanted) ? wanted : 'H21'
}

/** Pourquoi l'allure d'une catégorie est peu sûre ; null si elle est correcte. */
export function paceWarning({ category, n_races, reliability }) {
  if (n_races <= 2) return `Temps peu sûr pour ${category} : ${n_races === 1 ? 'une seule course relevée' : 'deux courses relevées seulement'}.`
  if (reliability === 'faible') return `Temps peu sûr pour ${category} : il varie beaucoup d’une course à l’autre.`
  return null
}

// ---------------------------------------------------------------------------
// Fiche de niveau
// ---------------------------------------------------------------------------

const LINE_NAMES = {
  L1: 'nettes (chemins, murs, clôtures…)',
  L2: 'moins nettes (talus, ruisseaux, lisières…)',
  L3: 'discrètes (limites de végétation…)',
}
const SPEED_NAMES = {
  V1: 'course rapide', V2: 'course facile', V3: 'course ralentie', V4: 'marche', V5: 'progression difficile',
}

const number = (v) => String(v).replace('.', ',')

/** Valeur d'une règle, telle que le traceur la lit. */
export function paramText({ kind, value, unit, null_fr }) {
  if (value === null) return null_fr
  const withUnit = (text) => (unit ? `${text}${unit === '°' ? '' : ' '}${unit}` : text)
  switch (kind) {
    case 'bool': return value ? 'oui' : 'non'
    case 'share': return `${Math.round(value * 100)} %`
    case 'range': return withUnit(`${number(value[0])} à ${number(value[1])}`)
    case 'number': return withUnit(number(value))
    case 'line': return 'oui'
    case 'lines': return value.map((c) => LINE_NAMES[c]).join(', ')
    case 'speeds': return value.map((c) => SPEED_NAMES[c]).join(', ')
    default: return value
  }
}

export const distanceText = ({ distance_km: [min, max] }) => `${number(min)} à ${number(max)} km`

export const DISTANCE_KIND = {
  effort: 'longueur annoncée, mesurée sous le trait, 100 m de montée comptant pour 1 km',
  course: 'longueur annoncée, mesurée sous le trait',
}

// ---------------------------------------------------------------------------
// Circuits
// ---------------------------------------------------------------------------

/**
 * Circuit enregistré avant les niveaux FFCO : `type` valait sprint, md, ld ou couleur, et seule
 * la catégorie d'âge fixait la difficulté.
 */
export function upgradeCircuit(circuit, ageLimits) {
  if (circuit.format) return circuit
  const { type, color, ...rest } = circuit
  // Les circuits de couleur prenaient les distances de la moyenne distance.
  if (type === 'couleur') return { ...rest, format: 'md', color: (color ?? 'Vert').toLowerCase() }
  const format = FORMATS.some((f) => f.id === type) ? type : 'md'
  const [easiest, hardest] = format === 'sprint' ? ['bleu', 'orange'] : ['vert', 'noir']
  const wanted = ageRow(ageLimits, circuit.category)?.color ?? hardest
  const rank = Math.min(Math.max(ORDER.indexOf(wanted), ORDER.indexOf(easiest)), ORDER.indexOf(hardest))
  return { ...rest, format, color: ORDER[rank] }
}

/** Temps du vainqueur au championnat de France : { minutes: [min, max], color, source } ; null sans texte. */
export function winnerTime(winnerTimes, { format, category }) {
  const table = category ? winnerTimes?.[format] : null
  const row = table?.rows.find((r) => r.age === parseInt(category, 10))
  return row ? { ...row, source: table.source } : null
}

/** « 25 min », « 12 à 15 min », et la couleur du règlement si le circuit en a une autre. */
export function winnerTimeText({ minutes: [min, max], color }, circuitColor) {
  const text = min === max ? `${min} min` : `${min} à ${max} min`
  return color === circuitColor ? text : `${text}, sur un circuit ${COLORS[color].label.toLowerCase()}`
}

const middle = ([min, max]) => (min + max) / 2

/**
 * Réglages de génération d'un circuit ; null tant que les niveaux ne sont pas chargés.
 * Avec une catégorie d'âge, longueur et nombre de postes viennent du tableau des catégories
 * (`categories`), dont la source n'est pas vérifiée : `indicative` le signale. Le temps du
 * vainqueur vient du règlement des compétitions s'il en donne un pour cette catégorie.
 */
export function circuitParams(circuit, levels, categories = null, winnerTimes = null) {
  const level = levels && findLevel(levels, circuit.format, circuit.color)
  if (!level) return null
  const name = circuit.category ? `${circuit.sex}${circuit.category}` : null
  const row = name ? categories?.[circuit.format]?.[name] : null
  const winner = winnerTime(winnerTimes, circuit)
  return {
    technical_level: level.v1_technical_level,
    category: name ?? `Couleur-${COLORS[circuit.color].label}`,
    target_length_m: Math.round((row ? middle([row.min_m, row.max_m]) : middle(level.distance_km) * 1000) / 50) * 50,
    target_controls: row?.target_controls ?? level.v1_target_controls,
    winning_time_minutes: winner ? Math.round(middle(winner.minutes))
      : row ? Math.round(middle(row.winning_min)) : level.v1_winning_time_minutes,
    winner,
    indicative: Boolean(row),
  }
}
