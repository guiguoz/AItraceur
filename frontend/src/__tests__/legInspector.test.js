import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LegReport } from '../components/v2/LegInspector'
import { inspectLeg, legWays, prepareLegs } from '../services/apiV2'
import { approachTexts, choiceText, pointAlong, routeFacts, timeText, townWays } from '../services/legs'
import { defaultFormat, paceCategory, paceWarning } from '../services/levels'

const route = (time_s, gap, kind = 'L1') => ({
  time_s, gap, length_m: 355.2, climb_m: null, line_share: 0.82, max_offline_m: 40.4, n_turns: 3,
  segments: [{ kind, coords: [[0, 0], [1, 1]] }],
})
const LEG = {
  a: [0, 0], b: [1, 1], straight_m: 310, routes: [route(112, 0), route(118, 0.054, 'hors_ligne')],
  n_choices: 2, choice_eps: 0.15, attack: { dist_m: 60, label: 'jonction de chemins' },
  catching: { dist_m: 35, label: 'ruisseau', line_class: 'L2' }, barrier_at_control: false, flags: [],
  pace: { category: 'D16', factor: 1.38, n_races: 6, reliability: 'bonne', source_fr: '11 courses' },
}

describe('textes de la jambe', () => {
  it('arrondit les temps à 5 s', () => {
    expect(timeText(112)).toBe('environ 1 min 50')
    expect(timeText(62)).toBe('environ 1 min')
    expect(timeText(64)).toBe('environ 1 min 05')
    expect(timeText(118.9)).toBe('environ 2 min')
    expect(timeText(1)).toBe('environ 5 s')
  })

  it('décrit un itinéraire', () => {
    expect(routeFacts(route(1, 0))).toEqual([
      '355 m', 'le long d’une ligne 82 %', 'plus long passage sans rien suivre 40 m', '3 changements de direction',
    ])
    expect(routeFacts({ ...route(1, 0), max_offline_m: 0, n_turns: 1 }).slice(2)).toEqual(['1 changement de direction'])
  })

  it('donne la montée si le relief est connu', () => {
    expect(routeFacts({ ...route(1, 0), climb_m: 12.4 })[1]).toBe('12 m de montée')
    expect(routeFacts({ ...route(1, 0), climb_m: 0 })[1]).toBe('0 m de montée')
  })

  it('compte les choix', () => {
    expect(choiceText(LEG)).toBe('2 itinéraires à moins de 15 % du plus rapide.')
    expect(choiceText({ ...LEG, n_choices: 1 })).toMatch(/^Un seul itinéraire/)
    expect(choiceText({ ...LEG, n_choices: 0, routes: [] })).toMatch(/^Aucun itinéraire/)
  })

  it('décrit l’approche du poste', () => {
    expect(approachTexts(LEG)).toEqual([
      'Point d’attaque : jonction de chemins, à 60 m du poste.', 'Ligne d’arrêt : ruisseau, 35 m derrière le poste.',
    ])
    expect(approachTexts({ ...LEG, attack: null, catching: null, barrier_at_control: true, flags: ['multi_niveaux'] }))
      .toHaveLength(4)
    expect(approachTexts({ ...LEG, attack: { dist_m: 0, label: 'coin de bâtiment' } })[0]).toMatch(/lui-même un élément facile/)
    expect(approachTexts({ ...LEG, routes: [] })).toEqual([])
  })
})

describe('place du numéro', () => {
  it('selon la longueur, pas selon le nombre de points', () => {
    const at = pointAlong([[0, 0], [0, 1], [0, 1], [0, 1.1], [0, 4]], 0.5)
    expect(at[0]).toBe(0)
    expect(at[1]).toBeCloseTo(2)
    expect(pointAlong([[2, 0], [4, 0]], 0.4)[0]).toBeCloseTo(2.8)
    expect(pointAlong([[1, 1], [1, 1]], 0.5)).toEqual([1, 1])
  })
})

describe('LegReport', () => {
  it('montre les mesures, l’écart et la source de l’allure, sans avis', () => {
    const html = renderToStaticMarkup(createElement(LegReport, { leg: LEG }))
    expect(html).toContain('Itinéraire 2 : environ 2 min')
    expect(html).toContain('(+5 %)')
    expect(html).toContain('vainqueur D16 : 1,38 fois celui de H21 (11 courses)')
    expect(html).not.toContain('peu sûr')
    expect(html).toContain('(11 courses). Montées non comptées')
    expect(html).toContain('sans ligne à suivre')
    expect(html).not.toContain('ligne discrète')       // légende : seulement ce qui est dessiné
    expect(html).not.toMatch(/conforme|bon |mauvais/i)
  })
})

describe('format sans circuit', () => {
  it('suit la norme de la carte', () => {
    expect(defaultFormat('ISSPROM2019')).toBe('sprint')
    expect(defaultFormat('ISSOM2007')).toBe('sprint')
    expect(defaultFormat('ISOM2017_2')).toBe('md')
    expect(defaultFormat('ISOM2000')).toBe('md')
  })
})

describe('allure des catégories', () => {
  const pace = (category, n_races = 5, reliability = 'bonne') => ({ category, n_races, reliability })
  const PACES = [pace('D16'), pace('H21')]

  it('prend celle du circuit, ou H21 si aucune course ne la renseigne', () => {
    expect(paceCategory(PACES, { sex: 'D', category: '16' })).toBe('D16')
    expect(paceCategory(PACES, { sex: 'H', category: '21E' })).toBe('H21')
    expect(paceCategory(PACES, { sex: 'H', category: '10' })).toBe('H21')
    expect(paceCategory(PACES, { sex: null, category: null })).toBe('H21')
    expect(paceCategory([], null)).toBe('H21')
  })

  it('signale celles qui reposent sur trop peu de courses', () => {
    expect(paceWarning(pace('H21'))).toBeNull()
    expect(paceWarning(pace('D80', 1, 'faible'))).toMatch(/une seule course/)
    expect(paceWarning(pace('H40', 2, 'moyenne'))).toMatch(/deux courses/)
    expect(paceWarning(pace('H12', 6, 'faible'))).toMatch(/varie beaucoup/)
  })
})

describe('appels au serveur', () => {
  afterEach(() => vi.unstubAllGlobals())
  const answers = (...bodies) => vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => bodies.shift() })))

  it('attend la fin de la préparation', async () => {
    answers({ task_id: 't', status: 'processing' }, { task_id: 't', status: 'processing' }, { task_id: 't', status: 'done' })
    await prepareLegs('m', () => true, 0)
    expect(fetch).toHaveBeenCalledTimes(3)
    expect(fetch.mock.calls[2][0]).toMatch(/\/api\/v2\/maps\/m\/prepare\/t$/)
  })

  it('dit pourquoi la préparation a échoué', async () => {
    answers({ task_id: 't', status: 'error', error: 'norme non reconnue' })
    await expect(prepareLegs('m', () => true, 0)).rejects.toThrow('norme non reconnue')
  })

  it('envoie les deux points et la catégorie', async () => {
    answers(LEG)
    await inspectLeg('m', [[1, 2], [3, 4]], { format: 'md', category: 'D16', autre: 1 })
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ a: { lnglat: [1, 2] }, b: { lnglat: [3, 4] }, format: 'md', category: 'D16' })
  })
})

describe('itinéraires d’une jambe en ville', () => {
  const way = (length_m, coords) => ({ length_m, time_s: 60, segments: [{ kind: 'L1', coords }] })

  it('trois au plus, du plus court au plus long, avec leur distance et sans temps', () => {
    const routes = [
      way(212.4, [[0, 0], [0, 0.001], [0.002, 0.001], [0.002, 0]]), way(180.2, [[0, 0], [0.002, 0]]),
      way(300, [[0, 0], [0, -0.002], [0.002, -0.002], [0.002, 0]]), way(400, [[0, 0], [0.002, 0]]),
    ]
    const ways = townWays({ routes })
    expect(ways.map((w) => w.text)).toEqual(['180 m', '212 m', '300 m'])
    expect(new Set(ways.map((w) => w.color)).size).toBe(3)
    expect(ways[1].at[1]).toBeCloseTo(0.001)          // sur la partie que les autres ne suivent pas
    expect(townWays({ routes: [routes[1]] })[0].at).toEqual([0.001, 0])
    expect(townWays({ routes: [] })).toEqual([])
    // Un détour que personne ne prendrait.
    expect(townWays({ routes: [routes[1], routes[0], { ...routes[2], natural: false }] }).map((w) => w.text)).toEqual(['180 m', '212 m'])
  })

  it('demande la jambe par ses emplacements quand il y en a', async () => {
    const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => LEG })
    vi.stubGlobal('fetch', fetch)
    await legWays('carte', { site_id: 'depart', lnglat: [1, 48] }, { site_id: 'mur:3', lnglat: [2, 48] }, 'sprint')
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ a: { lnglat: [1, 48] }, b: { site_id: 'mur:3' }, format: 'sprint' })
    vi.unstubAllGlobals()
  })
})
