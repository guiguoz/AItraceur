import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import EventPanel, { EventResult } from '../components/v2/EventPanel.jsx'
import { CircuitRows, Fit, TemplatePicker } from '../components/v2/EventTable.jsx'
import {
  alongside, arranged, categoriesOf, circuitsFrom, eventRequest, fitText, gapText, lacksEnds, mergeStops, otherControls, parseCategories, placesTexts,
  recategorized, recolored, shareEnds,
} from '../services/event.js'
import { exportStops } from '../services/courseExport.js'

const text = (component, props) => renderToStaticMarkup(createElement(component, props)).replace(/<[^>]+>/g, '|')
const at = (type, order, lng, extra = {}) => ({ id: `${type}${order}${lng}`, type, order, lng, lat: 48, ...extra })
const circuit = (id, controls, extra = {}) => ({ id, name: id, format: 'ld', color: 'violet', categories: [], controls, ...extra })
const START = at('start', 1, 0)
const FINISH = at('finish', 2, 9)

describe('catégories d’un circuit', () => {
  it('se lisent comme on les écrit', () => {
    expect(parseCategories('H60, d65/H21E  H60')).toEqual(['H60', 'D65', 'H21'])
    expect(parseCategories('  ')).toEqual([])
    expect(parseCategories('H60 hommes')).toBeNull()
  })

  it('gardent la première comme référence, et le nom suit', () => {
    const m = circuitsFrom({ format: 'ld' }, [{ name: 'M', categories: ['H60', 'H65'], color: 'violet' }], [])[0]
    expect(m).toMatchObject({ name: 'M – H60, H65', sex: 'H', category: '60', controls: [], status: 'setup' })
    expect(recategorized(m, ['D70'])).toMatchObject({ name: 'M – D70', sex: 'D', category: '70', categories: ['D70'] })
    expect(recategorized({ ...m, name: 'Vétérans' }, [])).toMatchObject({ name: 'Vétérans', sex: null, category: null })
  })

  it('un circuit d’avant le mode compétition en a une', () => {
    expect(categoriesOf({ sex: 'H', category: '21E' })).toEqual(['H21'])
    expect(categoriesOf({ category: null })).toEqual([])
  })

  it('une carte trop facile ne renomme pas un circuit que le traceur a nommé', () => {
    expect(recolored({ name: 'A – H21', format: 'ld', color: 'noir' }, 'violet')).toEqual({ color: 'violet' })
    expect(recolored({ name: 'Noir LD', format: 'ld', color: 'noir' }, 'violet')).toEqual({ color: 'violet', name: 'Violet LD' })
  })
})

describe('départ et arrivée communs', () => {
  it('passent aux nouveaux circuits', () => {
    const [made] = circuitsFrom({ format: 'ld' }, [{ name: 'Q', categories: ['H16'], color: 'violet' }], [circuit('a', []), circuit('b', [FINISH, START])])
    expect(made.controls.map((c) => [c.type, c.order])).toEqual([['start', 1], ['finish', 2]])
  })

  it('ne remplacent pas ceux d’un autre circuit', () => {
    const [a, b, c] = [circuit('a', [START, FINISH]), circuit('b', [at('start', 1, 5)]), circuit('c', [START, FINISH])]
    expect(lacksEnds([a, b, c], a).map((x) => x.id)).toEqual(['b'])
    expect(shareEnds([a, b], a)[1].controls.map((x) => [x.type, x.lng])).toEqual([['start', 5], ['finish', 9]])
  })

  it('une arrivée posée d’avance ne décale pas les numéros', () => {
    const controls = arranged([START, FINISH, at('control', 3, 1), at('control', 4, 2)])
    expect(controls.map((c) => [c.type, c.order])).toEqual([['start', 1], ['control', 2], ['control', 3], ['finish', 4]])
  })
})

describe('recherche commune des jambes', () => {
  it('réunit les circuits de même couleur et de même départ', () => {
    const of = (id, sex, category, extra = {}, controls = [START]) => ({ ...circuit(id, controls, extra), sex, category })
    const h16 = of('a', 'H', '16')
    const all = [h16, of('b', 'D', '16'), of('c', 'H', '60', {}, []), of('d', 'H', '14', { color: 'jaune' }), of('e', 'D', '60', {}, [at('start', 1, 5)])]
    const paces = ['H16', 'D16', 'H60', 'H14', 'D60'].map((category) => ({ category }))
    expect(alongside(all, h16, paces)).toEqual(['D16', 'H60'])
  })
})

describe('vérification d’ensemble', () => {
  const a = circuit('a', [START, at('control', 2, 1, { siteId: '1:2:3' }), at('control', 3, 2), FINISH], { sex: 'H', category: '60', categories: ['H60', 'H65'] })
  const b = circuit('b', [START, at('control', 2, 1.1), FINISH])
  const empty = circuit('vide', [START, FINISH])

  it('n’envoie que les circuits tracés', () => {
    const { ids, skipped, body } = eventRequest([empty, a, b], { colorEvent: false, paces: { ld: [{ category: 'H60' }] } })
    expect(ids).toEqual(['a', 'b'])
    expect(skipped).toEqual(['vide'])
    expect(body.circuits[0]).toMatchObject({ categories: ['H60', 'H65'], brief: { category: 'H60', color: 'violet' } })
    expect(body.circuits[0].controls).toEqual([{ lnglat: [1, 48], site_id: '1:2:3' }, { lnglat: [2, 48] }])
    expect(body.circuits[1].brief.category).toBeNull()
  })

  it('réunit deux postes, que l’export numérote alors une seule fois', () => {
    const merged = mergeStops([empty, a, b], ['a', 'b'], [{ circuit: 0, place: 1 }, { circuit: 1, place: 1 }])
    expect(merged[2].controls[1]).toMatchObject({ lng: 1, siteId: '1:2:3', id: b.controls[1].id })
    expect(exportStops(merged[2])[1]).toEqual(exportStops(a)[1])
    expect(merged[1]).toBe(a)
    expect(mergeStops([a], ['parti'], [{ circuit: 0, place: 1 }])).toEqual([a])
  })

  it('montre une seule fois un poste commun aux autres circuits', () => {
    const c = circuit('c', [START, at('control', 2, 1)])
    const shown = otherControls([a, b, c], b)
    expect(shown.map((x) => [x.lng, x.circuitNames])).toEqual([[1, ['a', 'c']], [2, ['a']]])
  })

  const finding = (rule, fault, extra = {}) => ({
    rule, fault, detail_fr: `détail ${rule}`, merge: false, source_fr: 'Traçage – Principes, p. 10', source_url: null,
    stops: [{ circuit: 0, place: 1, lnglat: [1, 48] }], ...extra,
  })
  const result = {
    places: { n: 3, n_visits: 5, n_single: 1 },
    circuits: [
      { name: 'a', ok: false, n_problems: 2, n_controls: 3, length_m: 4321, climb_m: null, fits: [{ category: 'H60', asked_min: [50, 50], estimated_min: 62, gap_min: 7 }] },
      { name: 'b', ok: true, n_problems: 0, n_controls: 2, length_m: null, climb_m: null, fits: [] },
    ],
    findings: [finding('postes_proches', true, { merge: true }), ...Array.from({ length: 6 }, () => finding('deux_sens', false))],
  }

  it('sépare ce qui est à corriger de ce qui est à regarder', () => {
    const shown = text(EventResult, { result, ids: ['a', 'b'], skipped: ['vide'], stale: false })
    expect(shown).toContain('À corriger (1)')
    expect(shown).toContain('À regarder (6)')
    expect(shown).toContain('En faire un seul poste')
    expect(shown).toContain('Voir les 2 autres')
    expect(shown).toContain('Pas encore tracés : vide')
    expect(shown).toContain('4,3 km')
    expect(shown).toContain('H60 : environ 62 min (50 demandées)')
  })

  it('ne propose plus de réunir des postes après un changement', () => {
    const shown = text(EventResult, { result, ids: ['a', 'b'], skipped: [], stale: true })
    expect(shown).toContain('Relancez-la')
    expect(shown).not.toContain('En faire un seul poste')
  })

  it('dit ce qui manque pour vérifier', () => {
    const props = { revision: '', active: null, colorEvent: false, paces: null }
    expect(text(EventPanel, { ...props, mapId: null, circuits: [a] })).toContain('Ouvrez une carte OCAD')
    expect(text(EventPanel, { ...props, mapId: 'm', circuits: [empty] })).toContain('Tracez au moins un circuit')
    expect(text(EventPanel, { ...props, mapId: 'm', circuits: [a, empty, circuit('b', [START])], active: a })).toContain('cette arrivée à « b »')
  })

  it('résume les postes à poser', () => {
    expect(placesTexts({ n: 58, n_visits: 203, n_single: 11 }, 18)).toEqual([
      '58 postes à poser pour 18 circuits.', 'Sans poste commun, il en faudrait 203 : 71 % de moins.', '11 ne servent qu’à un seul circuit.',
    ])
    expect(placesTexts({ n: 8, n_visits: 8, n_single: 8 }, 2)[1]).toBe('Aucun poste commun pour l’instant.')
    expect(placesTexts({ n: 1, n_visits: 1, n_single: 1 }, 1)).toEqual(['1 poste à poser pour 1 circuit.'])
  })
})

describe('tableau de l’événement', () => {
  const fit = (category, gap_min, estimated_min = 50) => ({ category, asked_min: [50, 50], estimated_min, gap_min, reliability: 'faible', color: 'violet' })

  it('dit quand deux catégories ne vont pas ensemble', () => {
    expect(gapText(fit('H80', 9, 64))).toBe('H80 : environ 64 min, au lieu de 50, estimation peu sûre')
    expect(gapText(fit('H60', 0))).toBeNull()
    expect(fitText({ category: 'H10', asked_min: [20, 20], estimated_min: null })).toContain('aucune course relevée')
    expect(text(Fit, { color: 'violet', fit: { colors: ['violet', 'noir'], fits: [fit('H16', 0), fit('H80', 9, 64)] } }))
      .toMatch(/Niveaux différents : \|?violet et noir.*H80 : environ 64 min/)
    expect(text(Fit, { color: 'orange', fit: { colors: ['violet'], fits: [fit('H60', 0)] } })).toContain('Le règlement demande violet')
    expect(text(Fit, { color: 'violet', fit: { colors: ['violet'], fits: [fit('H60', 0), fit('H65', 0)] } })).toContain('50 min, compatibles')
  })

  it('liste les circuits et les modèles', () => {
    const shown = renderToStaticMarkup(createElement(CircuitRows, {
      circuits: [circuit('M', [START, at('control', 2, 1)], { categories: ['H60', 'H65'] })], levels: [{ format: 'ld', color: 'violet' }], fits: [],
    }))
    expect(shown).toContain('value="H60 H65"')
    expect(text(TemplatePicker, { templates: [{ id: 'x', label_fr: 'Championnat', circuits: [] }], started: false })).toContain('Partir d’un modèle')
  })
})
