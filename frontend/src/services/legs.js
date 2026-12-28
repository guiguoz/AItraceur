/** Inspecteur de jambe (étape 5.7) : textes et couleurs. Des mesures, aucun avis sur la jambe. */

/** Ce que le coureur suit le long de l'itinéraire. */
export const SEGMENTS = {
  L1: { label: 'ligne nette (chemin, mur, clôture…)', color: '#1d4ed8' },
  L2: { label: 'ligne moins nette (talus, ruisseau, lisière…)', color: '#0891b2' },
  L3: { label: 'ligne discrète', color: '#7c3aed' },
  ouvert: { label: 'terrain ouvert, sans ligne', color: '#f59e0b' },
  hors_ligne: { label: 'sans ligne à suivre', color: '#dc2626' },
}

export const FLAG_TEXTS = {
  multi_niveaux: 'Un itinéraire passe par un endroit à plusieurs niveaux (pont, tunnel, passerelle) : à vérifier sur la carte.',
}

const metres = (m) => `${Math.round(m)} m`
const percent = (share) => `${Math.round(share * 100)} %`

/** « environ 1 min 50 » : à 5 s près, les vitesses ne sont pas encore calées sur de vrais coureurs. */
export function timeText(seconds) {
  const total = Math.max(5, Math.round(seconds / 5) * 5)
  const [min, s] = [Math.floor(total / 60), total % 60]
  if (!min) return `environ ${s} s`
  return `environ ${min} min${s ? ` ${String(s).padStart(2, '0')}` : ''}`
}

/** Mesures d'un itinéraire, dans l'ordre où le traceur les lit. */
export function routeFacts({ length_m, climb_m, line_share, max_offline_m, n_turns }) {
  return [
    metres(length_m),
    climb_m != null && `${metres(climb_m)} de montée`,
    `le long d’une ligne ${percent(line_share)}`,
    max_offline_m >= 1 && `plus long passage sans rien suivre ${metres(max_offline_m)}`,
    `${n_turns} changement${n_turns > 1 ? 's' : ''} de direction`,
  ].filter(Boolean)
}

export function choiceText({ n_choices, choice_eps, routes }) {
  if (!routes.length) return 'Aucun itinéraire : on ne peut pas aller d’un point à l’autre.'
  if (n_choices < 2) return `Un seul itinéraire à moins de ${percent(choice_eps)} du plus rapide.`
  return `${n_choices} itinéraires à moins de ${percent(choice_eps)} du plus rapide.`
}

/** Phrases sur l'approche du poste. */
export function approachTexts({ attack, catching, barrier_at_control, flags, routes }) {
  if (!routes.length) return []
  const attackText = !attack ? 'Pas de point d’attaque facile avant le poste.'
    : attack.dist_m < 1 ? `Le poste est lui-même un élément facile (${attack.label}).`
      : `Point d’attaque : ${attack.label}, à ${metres(attack.dist_m)} du poste.`
  return [
    attackText,
    catching
      ? `Ligne d’arrêt : ${catching.label}, ${metres(catching.dist_m)} derrière le poste.`
      : 'Pas de ligne d’arrêt derrière le poste.',
    barrier_at_control && 'Le poste touche un obstacle infranchissable : le bon côté compte.',
    ...flags.map((f) => FLAG_TEXTS[f] ?? f),
  ].filter(Boolean)
}

/** Point à cette part de la longueur du tracé (0 : départ, 1 : arrivée). Coordonnées [lng, lat]. */
export function pointAlong(coords, share) {
  const east = Math.cos((coords[0][1] * Math.PI) / 180)     // un degré de longitude est plus court
  const lengths = coords.slice(1).map((p, i) => Math.hypot((p[0] - coords[i][0]) * east, p[1] - coords[i][1]))
  let left = share * lengths.reduce((a, b) => a + b, 0)
  for (let i = 0; i < lengths.length; i++) {
    if (lengths[i] > 0 && left <= lengths[i]) {
      const t = left / lengths[i]
      return coords[i].map((v, k) => v + t * (coords[i + 1][k] - v))
    }
    left -= lengths[i]
  }
  return coords[coords.length - 1]
}

const WAYS = ['#0a6cf0', '#e8590c', '#0b8f4d']             // du plus court au plus long
const SHARES = Array.from({ length: 41 }, (_, i) => 0.1 + 0.02 * i)

/**
 * Itinéraires d'une jambe en ville, du plus court au plus long : trois au plus, chacun avec sa distance.
 * Le traceur veut « des distances pas des temps sur ces traits » (28 décembre 2026).
 * Un détour que personne ne prendrait n'est pas montré : « aucun coureur ne fera ça » (traceur, même jour).
 * `at` : place de l'étiquette, là où l'itinéraire est le plus loin des autres.
 */
export function townWays({ routes }) {
  const ways = routes.filter((r) => r.natural !== false).sort((a, b) => a.length_m - b.length_m).slice(0, WAYS.length)
    .map(({ length_m, segments }) => ({ text: metres(length_m), coords: segments.flatMap((s) => s.coords) }))
    .filter(({ coords }) => coords.length > 1)
  const sampled = ways.map(({ coords }) => SHARES.map((share) => pointAlong(coords, share)))
  return ways.map((way, i) => {
    const others = sampled.filter((_, k) => k !== i).flat()
    const alone = ([x, y]) => Math.min(...others.map(([u, v]) => Math.hypot((x - u) * Math.cos((y * Math.PI) / 180), y - v)))
    const at = others.length ? sampled[i].reduce((best, p) => (alone(p) > alone(best) ? p : best)) : pointAlong(way.coords, 0.5)
    return { ...way, color: WAYS[i], at }
  })
}
