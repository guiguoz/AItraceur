import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import LevelPicker from '../components/v2/LevelPicker'
import LevelSheet from '../components/v2/LevelSheet'
import { ageWarning, circuitName, circuitParams, paramText, upgradeCircuit, winnerTime, winnerTimeText } from '../services/levels'
import { siteStyle, visibleSites } from '../services/siteDisplay'
import { siteTooltip } from '../services/terrainLabels'

const FOREST = ['vert', 'bleu', 'jaune', 'orange', 'violet', 'noir']
const source = { ref_fr: 'Guide des circuits de couleur, p. 5', quote: 'Bleu 2 - 3 km', is_table: false, url: '/api/v2/levels/documents/GC#page=5' }
const level = (format, color, extra = {}) => ({
  format, color, difficulty_fr: 'facile', codes: ['T4', 'T5'], distance_km: [2, 3], distance_kind: 'effort',
  distance_source: source, params: [], v1_technical_level: `v1-${color}`, v1_target_controls: 10,
  v1_winning_time_minutes: 32, ...extra,
})
const LEVELS = [
  ...['bleu', 'jaune', 'orange'].map((c) => level('sprint', c)),
  ...['md', 'ld'].flatMap((f) => FOREST.map((c) => level(f, c))),
]
const AGES = {
  rows: [
    { max_age: 10, color: 'vert', color_if_acquired: 'bleu' },
    { max_age: 12, color: 'bleu', color_if_acquired: 'jaune' },
    { max_age: 14, color: 'jaune', color_if_acquired: 'orange' },
    { max_age: 16, color: 'orange', color_if_acquired: 'violet' },
    { max_age: 18, color: 'orange', color_if_acquired: 'violet' },
  ],
  source: { ref_fr: 'Règles techniques et de sécurité, p. 9' },
}

describe('LevelPicker', () => {
  const html = (format) => renderToStaticMarkup(
    createElement(LevelPicker, { levels: LEVELS, format, color: 'bleu', onChange: () => {} }))
  const shown = (text) => ['Vert', 'Bleu', 'Jaune', 'Orange', 'Violet', 'Noir'].filter((c) => text.includes(c))

  it('ne propose que trois couleurs en sprint, six en forêt', () => {
    expect(shown(html('sprint'))).toEqual(['Bleu', 'Jaune', 'Orange'])
    expect(shown(html('md'))).toHaveLength(6)
  })

  it('passe à la couleur existante la plus proche quand on choisit le sprint', () => {
    const chosen = []
    const element = LevelPicker({ levels: LEVELS, format: 'md', color: 'vert', onChange: (c) => chosen.push(c) })
    const formats = element.props.children[0].props.children[1].props.children
    formats.find((b) => b.key === 'sprint').props.onClick()
    expect(chosen).toEqual([{ format: 'sprint', color: 'bleu' }])
  })
})

describe('LevelSheet', () => {
  it('montre la valeur, la phrase de la FFCO et un lien vers la page', () => {
    const params = [
      { name: 'a', kind: 'number', unit: 'm', value: 100, null_fr: 'sans limite', label_fr: 'Plus long passage', citation: source, source_fr: '' },
      { name: 'b', kind: 'number', unit: 'm', value: 30, null_fr: 'sans limite', label_fr: 'Distance au chemin', citation: null, source_fr: 'choix du plan' },
      { name: 'c', kind: 'number', unit: null, value: null, null_fr: 'sans limite', label_fr: 'Virages', citation: null, source_fr: 'choix du plan' },
      { name: 'd', kind: 'number', unit: null, value: null, null_fr: 'sans objet', label_fr: 'Rien à dire', citation: null, source_fr: 'choix du plan' },
    ]
    const html = renderToStaticMarkup(createElement(LevelSheet, { level: level('md', 'bleu', { params }) }))
    expect(html).toContain('100 m')
    expect(html).toMatch(/href="http[^"]*\/api\/v2\/levels\/documents\/GC#page=5"/)
    expect(html).toContain('« Bleu 2 - 3 km »')
    expect(html).toContain('choix du plan')
    expect(html).toContain('Sans limite à ce niveau : virages.')
    expect(html).not.toContain('Rien à dire')
  })
})

it.each([
  [{ kind: 'bool', value: false }, 'non'],
  [{ kind: 'share', value: 0.333 }, '33 %'],
  [{ kind: 'range', value: [80, 450], unit: 'm' }, '80 à 450 m'],
  [{ kind: 'number', value: 2.5 }, '2,5'],
  [{ kind: 'number', value: 0, unit: 'm' }, '0 m'],
  [{ kind: 'number', value: 45, unit: '°' }, '45°'],
  [{ kind: 'number', value: null, null_fr: 'sans limite' }, 'sans limite'],
  [{ kind: 'speeds', value: ['V1', 'V4'] }, 'course rapide, marche'],
  [{ kind: 'choice', value: 'simple' }, 'simple'],
])('paramText %o', (param, text) => {
  expect(paramText(param)).toBe(text)
})

describe('limites d’âge', () => {
  it('ne dit rien quand la couleur convient, ou sans catégorie', () => {
    expect(ageWarning(AGES, '12', 'bleu')).toBeNull()
    expect(ageWarning(AGES, '12', 'vert')).toBeNull()
    expect(ageWarning(AGES, '21E', 'noir')).toBeNull()
    expect(ageWarning(AGES, '20', 'noir')).toBeNull()
    expect(ageWarning(AGES, '', 'noir')).toBeNull()
    expect(ageWarning(null, '12', 'noir')).toBeNull()
  })

  it('distingue le niveau suivant, permis s’il est acquis, des autres', () => {
    expect(ageWarning(AGES, '12', 'jaune')).toBe(
      'À 12 ans, le niveau jaune est réservé aux jeunes qui l’ont déjà acquis (Règles techniques et de sécurité, p. 9).')
    expect(ageWarning(AGES, '12', 'orange')).toMatch(/^Trop difficile à 12 ans : le maximum est bleu, ou jaune si/)
    expect(ageWarning(AGES, '18', 'noir')).toMatch(/le maximum est orange, ou violet si/)
  })
})

describe('circuits', () => {
  it('nomme un circuit', () => {
    expect(circuitName({ format: 'md', color: 'bleu' })).toBe('Bleu MD')
    expect(circuitName({ format: 'ld', color: 'vert', sex: 'D', category: '10' })).toBe('Vert LD D10')
  })

  it('tire ses réglages du niveau', () => {
    expect(circuitParams({ format: 'md', color: 'bleu' }, LEVELS)).toEqual({
      technical_level: 'v1-bleu', category: 'Couleur-Bleu', target_length_m: 2500, target_controls: 10,
      winning_time_minutes: 32, winner: null, indicative: false,
    })
  })

  it('prend la longueur de la catégorie d’âge, en le signalant, sans changer le niveau', () => {
    const categories = { md: { H12: { min_m: 2000, max_m: 3200, target_controls: 9, winning_min: [20, 25] } } }
    const params = circuitParams({ format: 'md', color: 'bleu', sex: 'H', category: '12' }, LEVELS, categories)
    expect(params).toMatchObject({ technical_level: 'v1-bleu', category: 'H12', target_length_m: 2600, target_controls: 9, indicative: true })
  })

  it('prend le temps du vainqueur dans le règlement', () => {
    const times = { md: { rows: [{ age: 12, minutes: [25, 25], color: 'bleu' }], source } }
    const circuit = { format: 'md', color: 'bleu', sex: 'D', category: '12' }
    expect(circuitParams(circuit, LEVELS, null, times)).toMatchObject({ winning_time_minutes: 25, winner: { source } })
    expect(winnerTimeText(winnerTime(times, circuit), 'bleu')).toBe('25 min')
    expect(winnerTimeText(winnerTime(times, circuit), 'vert')).toBe('25 min, sur un circuit bleu')
    expect(winnerTimeText({ minutes: [12, 15], color: 'orange' }, 'orange')).toBe('12 à 15 min')
    expect(winnerTime(times, { format: 'md', category: '14' })).toBeNull()
    expect(winnerTime({ ld: { rows: [{ age: 21, minutes: [80, 80], color: 'noir' }], source } }, { format: 'ld', category: '21E' }).minutes).toEqual([80, 80])
  })

  it('attend que les niveaux soient chargés', () => {
    expect(circuitParams({ format: 'md', color: 'bleu' }, null)).toBeNull()
  })

  it.each([
    [{ type: 'couleur', color: 'Orange' }, 'md', 'orange'],
    [{ type: 'sprint', sex: 'H', category: '10' }, 'sprint', 'bleu'],
    [{ type: 'sprint', sex: 'H', category: '21' }, 'sprint', 'orange'],
    [{ type: 'ld', sex: 'D', category: '14' }, 'ld', 'jaune'],
    [{ type: 'md', sex: 'H', category: '21E' }, 'md', 'noir'],
  ])('reprend un circuit enregistré avant : %o', (old, format, color) => {
    const circuit = upgradeCircuit({ id: 'x', controls: [], ...old }, AGES)
    expect(circuit).toMatchObject({ id: 'x', format, color })
    expect(circuit).not.toHaveProperty('type')
    expect(upgradeCircuit(circuit, AGES)).toBe(circuit)
  })
})

describe('emplacements admis', () => {
  const site = (id, extra) => ({ id, lnglat: [0, 0], label: 'rocher', rejected: null, ...extra })

  it('dit pourquoi un emplacement ne convient pas au niveau', () => {
    expect(siteTooltip(site(1, { allowed: false, detail_fr: 'difficulté 4, au plus 2 en vert' })))
      .toBe('Rocher — pas à ce niveau : difficulté 4, au plus 2 en vert')
    expect(siteTooltip(site(1, { allowed: true, detail_fr: '' }))).toBe('Rocher')
  })

  it('rond plein seulement si admis', () => {
    expect([siteStyle({ allowed: true }).fill, siteStyle({ allowed: false }).fill, siteStyle({}).fill]).toEqual([true, false, false])
  })

  it('montre d’abord les emplacements admis quand il y en a trop', () => {
    const sites = Array.from({ length: 20 }, (_, i) => site(i, { allowed: i % 5 === 0 }))
    const { shown, complete } = visibleSites(sites, { west: -1, south: -1, east: 1, north: 1 }, 10)
    expect(complete).toBe(false)
    expect(shown.map((s) => s.id)).toEqual([0, 5, 10, 15])
  })
})
