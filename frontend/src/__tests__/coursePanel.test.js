import { renderToStaticMarkup } from 'react-dom/server'
import { createElement } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { Proposals, Verdict } from '../components/v2/CoursePanel.jsx'
import { IssueSummary } from '../components/v2/MapIssuePanel.jsx'
import LegCard from '../components/v2/LegCard.jsx'
import {
  barAngle, catalogTexts, courseRequest, drawnControls, editorControls, engineFor, interestText, issueRequest, issueTexts, legTexts, missingText, newIssue,
  parseCount, totalsTexts,
} from '../services/courses.js'
import { noteChoice, proposeCourses } from '../services/apiV2.js'

const text = (component, props) => renderToStaticMarkup(createElement(component, props)).replace(/<[^>]+>/g, '|').replaceAll('&#x27;', "'")

const at = (type, order, lng, lat) => ({ id: `${type}${order}`, type, order, lng, lat })
const circuit = {
  format: 'md', color: 'jaune', sex: 'D', category: '16',
  controls: [at('control', 3, 2, 48), at('start', 1, 1, 48), at('control', 2, 1.5, 48)],
}
const paces = [{ category: 'H21' }, { category: 'D16' }]

const leg = (id, extra = {}) => ({
  to: { site_id: id, label_fr: 'rocher', lnglat: [1, 48] }, straight_m: 240, run_m: 262, time_s: 75, climb_m: 6, interest: 0.7,
  reasons_fr: ['deux itinéraires à 4 % d’écart, séparés de 80 m'], route: [[1, 48], [1.1, 48]], ...extra,
})
const course = {
  controls: ['depart', 'a', 'b', 'arrivee'].map((site_id, i) => ({ site_id, label_fr: site_id, lnglat: [1 + i, 48] })),
  legs: [leg('a'), leg('b'), leg('arrivee')], length_m: 2140, run_m: 2480, climb_m: 60, time_s: 1510, n_controls: 2, warnings: [],
}

describe('générateur ouvert', () => {
  it('le nouveau dès que la carte est lue, longue distance comprise', () => {
    expect(engineFor(true, null)).toBe('v2')
  })
  it('un choix fait à la main l’emporte', () => {
    expect([engineFor(true, 'v1'), engineFor(true, 'v2')]).toEqual(['v1', 'v2'])
  })
  it('sans carte lue, l’ancien, même si le nouveau a été choisi', () => {
    expect(engineFor(false, 'v2')).toBe('v1')
  })
})

describe('demande', () => {
  it('sans arrivée posée, le circuit revient au départ', () => {
    const asked = courseRequest(circuit, { paces, timed: true, nControls: [12, 18] })
    expect(asked).toMatchObject({
      format: 'md', color: 'jaune', category: 'D16', n_controls: [12, 18], required: [],
      start: { lnglat: [1, 48] }, finish: { lnglat: [1, 48] },
    })
    expect(courseRequest(circuit, { paces, timed: false, nControls: null }).category).toBeNull()
  })

  it('les postes dessinés partent dans l’ordre du circuit', () => {
    expect(drawnControls(circuit)).toEqual([{ lnglat: [1.5, 48] }, { lnglat: [2, 48] }])
    const adopted = { controls: [{ ...at('control', 1, 1, 48), siteId: 'mur:3' }] }
    expect(drawnControls(adopted)).toEqual([{ lnglat: [1, 48], site_id: 'mur:3' }])
  })

  it('dit ce qui manque', () => {
    expect(missingText([])).toContain('départ')
    expect(missingText(circuit.controls)).toBeNull()
  })

  it('lit le nombre de postes', () => {
    expect([parseCount(''), parseCount('15'), parseCount('12-18'), parseCount('12 à 18')]).toEqual([null, [15, 15], [12, 18], [12, 18]])
    expect([parseCount('18-12'), parseCount('beaucoup'), parseCount('0')]).toEqual([undefined, undefined, undefined])
  })
})

describe('textes', () => {
  it('sépare la longueur annoncée et la distance à courir', () => {
    expect(totalsTexts(course, 'D16')).toEqual(
      ['2 postes', '2,1 km sous le trait', '2,5 km à courir', '60 m de montée', '25 min pour le vainqueur D16'])
    expect(totalsTexts({ ...course, climb_m: null }, null)).toContain('montées inconnues')
  })

  it('décrit une jambe', () => {
    expect(legTexts(leg('a'))).toEqual(['240 m sous le trait', '262 m à courir', '6 m de montée', '1 min 15'])
    expect([0.7, 0.4, 0.1].map(interestText)).toEqual(['jambe forte', 'jambe correcte', 'jambe de liaison'])
  })

  it('résume la recherche', () => {
    const refused = [1, 2, 3, 4].map((n) => ({ rule: `r${n}`, label_fr: `Règle ${n}`, n: 10 - n }))
    const lines = catalogTexts({ n_allowed_sites: 800, n_sites: 300, examined: 5000, conform: 3000, refused })
    expect(lines).toHaveLength(5)
    expect(lines[2]).toBe('9 refusées : règle 1.')
  })
})

describe('passage à l’éditeur', () => {
  it('garde l’ordre, les types et l’emplacement de chaque poste', () => {
    let n = 0
    const controls = editorControls(course, () => `id${n++}`)
    expect(controls.map((c) => c.type)).toEqual(['start', 'control', 'control', 'finish'])
    expect(controls.map((c) => c.order)).toEqual([1, 2, 3, 4])
    expect(controls[1]).toEqual({ id: 'id1', lat: 48, lng: 2, order: 2, siteId: 'a', type: 'control' })
  })
})

describe('affichage', () => {
  const result = {
    target: { text_fr: '23 min à 28 min', source_fr: 'Règlement des compétitions 2027, p. 33' }, reason_fr: null, courses: [course],
    catalog: { n_allowed_sites: 8, n_sites: 8, examined: 40, conform: 20, refused: [] },
  }
  const nothing = () => {}
  const shown = (props) => text(Proposals, {
    result, index: 0, locked: [], category: 'D16', legIndex: null, onIndex: nothing, onLeg: nothing, onLock: nothing,
    onRetry: nothing, onReplace: nothing, onAdopt: nothing, ...props,
  })

  it('une jambe montre les raisons reçues, ou ses problèmes', () => {
    expect(text(LegCard, { title: 'Poste 1 → poste 2', leg: leg('a') })).toContain('deux itinéraires à 4 % d’écart')
    const bad = text(LegCard, { title: 'x', leg: leg('a', { ok: false, problems_fr: ['210 m sans ligne à suivre'] }) })
    expect(bad).toContain('210 m sans ligne à suivre')
    expect(bad).not.toContain('jambe forte')
  })

  it('la liaison vers l’arrivée est balisée, sans intérêt ni bouton', () => {
    const page = shown()
    expect(page).toContain('Poste 2 → arrivée')
    expect(page.split('Itinéraire balisé')).toHaveLength(2)
    expect(page).toContain('Un autre poste |2'.replace('|', ''))
    expect(page).not.toContain('Un autre poste 3')
  })

  it('propose de garder des postes', () => {
    expect(shown()).not.toContain('Reproposer')
    expect(shown({ locked: ['a', 'b'] })).toContain('Reproposer en gardant 2 postes')
  })

  it('explique l’absence de circuit', () => {
    const page = shown({ result: { ...result, courses: [], reason_fr: 'Longueur minimale hors d’atteinte : 2,1 km au plus.' } })
    expect(page).toContain('hors d’atteinte')
    expect(page).not.toContain('Adopter')
  })

  it('le verdict cite la règle et sa source', () => {
    const checked = {
      ok: false, controls: course.controls, totals: course,
      legs: [leg('a', { ok: false, problems_fr: ['trop loin'] }), leg('b', { ok: true }), leg('arrivee', { ok: true })],
      violations: [{ rule: 'distance_entre_postes', detail_fr: 'Poste 1 et Poste 2 sont à 20 m : 30 m au moins.', source_fr: 'Règlement des compétitions 2027, p. 22' }],
    }
    const page = text(Verdict, { checked, category: 'H21', legIndex: null, onLeg: nothing })
    expect(page).toContain('1 jambe à revoir, 1 règle de circuit non respectée')
    expect(page).toContain('p. 22')
  })
  it('montre à part ce qu’il faut regarder, avec la page du règlement', () => {
    const checked = {
      ok: true, totals: course, violations: [], legs: [leg('a', { ok: true }), leg('b', { ok: true }), leg('arrivee', { ok: true })],
      remarks: [
        { rule: 'raccourci_interdit', detail_fr: '1 → 2 : couper ferait gagner environ 25 % du temps.', source_fr: 'Traçage – Principes, p. 8', source_url: '/api/v2/levels/documents/TP#page=8' },
        { rule: 'symbole_non_lu', detail_fr: 'Poste 2 : à moins de 20 m, un symbole…', source_fr: 'choix du plan', source_url: null },
      ],
    }
    const html = renderToStaticMarkup(createElement(Verdict, { checked, category: 'H21', legIndex: null, onLeg: () => {} }))
    expect(html).toContain('Le circuit respecte les règles vérifiées.')
    expect(html).toContain('À regarder avant de valider')
    expect(html.match(/<a /g)).toHaveLength(1)
    expect(html).toContain('/api/v2/levels/documents/TP#page=8')
  })
  it('donne la page citée par un problème de jambe, hors du bouton', () => {
    const bad = leg('a', { ok: false, problems_fr: ['trop loin', '120 m sans ligne'], problem_urls: [null, 'https://exemple.fr/x#page=5'] })
    const html = renderToStaticMarkup(createElement(LegCard, { title: 'x', leg: bad }))
    expect(html.match(/<a /g)).toHaveLength(1)
    expect(html.indexOf('<a ')).toBeGreaterThan(html.indexOf('</button>'))
  })
})

describe('calcul en tâche de fond', () => {
  const answer = (body) => Promise.resolve({ ok: true, json: () => Promise.resolve(body) })

  it('attend la fin et suit l’avancement', async () => {
    const steps = [
      { task_id: 't', status: 'processing', stage_fr: 'Recherche', done: 0, total: 10 },
      { task_id: 't', status: 'processing', stage_fr: 'Recherche', done: 5, total: 10 },
      { task_id: 't', status: 'done', result: { courses: [] } },
    ]
    vi.stubGlobal('fetch', vi.fn(() => answer(steps.shift())))
    const seen = []
    const result = await proposeCourses('m', {}, { onProgress: (t) => seen.push(t.done), waitMs: 0 })
    expect(result).toEqual({ courses: [] })
    expect(seen).toEqual([0, 5])
    vi.unstubAllGlobals()
  })

  it('donne l’erreur du serveur, et rien si le traceur est passé à autre chose', async () => {
    vi.stubGlobal('fetch', vi.fn(() => answer({ task_id: 't', status: 'error', error: 'Départ : point hors de la carte.' })))
    await expect(proposeCourses('m', {}, { waitMs: 0 })).rejects.toThrow('hors de la carte')
    vi.stubGlobal('fetch', vi.fn(() => answer({ task_id: 't', status: 'processing' })))
    expect(await proposeCourses('m', {}, { waitMs: 0, isCurrent: () => false })).toBeNull()
    vi.unstubAllGlobals()
  })

  it('ne gêne pas le traceur si un choix n’a pas pu être enregistré', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('serveur arrêté'))))
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    await noteChoice('m', { format: 'md', color: 'jaune' }, { kind: 'adopted', siteIds: ['depart', 'arrivee'] })
    expect(warn).toHaveBeenCalledOnce()
    warn.mockRestore()
    vi.unstubAllGlobals()
  })
})

describe('prise de carte', () => {
  const issue = { lat: 48.1, lng: 1.2, close: true }

  it('part avec la demande, seulement si elle est posée', () => {
    const asked = (c) => courseRequest(c, { paces, timed: false, nControls: null })
    expect(asked(circuit)).not.toHaveProperty('map_issue')
    expect(asked({ ...circuit, mapIssue: issue })).toMatchObject({ map_issue: { lnglat: [1.2, 48.1] }, close_way: true })
  })

  it('attend le départ pour demander le cheminement', () => {
    expect(issueRequest(circuit)).toBeNull()
    expect(issueRequest({ controls: [], mapIssue: issue })).toBeNull()
    expect(issueRequest({ ...circuit, mapIssue: issue })).toEqual({ start: { lnglat: [1, 48] }, map_issue: { lnglat: [1.2, 48.1] }, close_way: true })
  })

  it('ferme la rue d’office en ville, et garde le choix du traceur ensuite', () => {
    expect([newIssue(issue, { format: 'sprint' }).close, newIssue(issue, { format: 'ld' }).close]).toEqual([true, false])
    expect(newIssue({ lat: 1, lng: 2 }, { format: 'sprint', mapIssue: { close: false } })).toEqual({ lat: 1, lng: 2, close: false })
  })

  it('le trait est en travers du cheminement', () => {
    expect([barAngle(null), barAngle([[1, 48], [1, 48.1]]), barAngle([[1, 48], [1.1, 48]])]).toEqual([0, 0, 90])
  })

  it('dit la longueur à baliser, à part du circuit', () => {
    expect(issueTexts({ way_m: 67, closed: [[]] })).toHaveLength(2)
    expect(issueTexts({ way_m: 0, closed: [] })[0]).toContain('rien à baliser')
    const found = { way_m: 67, closed: [], source_fr: 'Règles techniques, p. 8', source_url: 'https://exemple.fr' }
    const shown = text(IssueSummary, { found, waiting: true, close: false, used: false })
    for (const part of ['67 m', 'ne compte pas', 'p. 8', 'Fermer cette rue', 'ancien générateur']) expect(shown).toContain(part)
  })
})
