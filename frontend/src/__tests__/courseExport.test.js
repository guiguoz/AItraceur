import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ExportPanel, { ExportDone } from '../components/v2/ExportPanel.jsx'
import { exportCourses, exportProject } from '../services/apiV2.js'
import {
  base64ToBytes, bytesToBase64, exportFileName, exportRequest, exportStops, parseFirstCode,
} from '../services/courseExport.js'

const text = (component, props) => renderToStaticMarkup(createElement(component, props)).replace(/<[^>]+>/g, '|')
const at = (type, order, lng) => ({ id: `${type}${order}`, type, order, lng, lat: 48 })
const circuit = (id, extra = {}) => ({
  id, name: 'MD jaune', format: 'md',
  controls: [at('control', 3, 2), at('finish', 1, 4), at('control', 2, 1.5), at('start', 4, 1)], ...extra,
})

afterEach(() => vi.unstubAllGlobals())

describe('ce qui part vers OCAD', () => {
  it('met le départ en tête et l’arrivée à la fin, quel que soit l’ordre où ils ont été posés', () => {
    expect(exportStops(circuit('a'))).toEqual([[1, 48], [1.5, 48], [2, 48], [4, 48]])
  })

  it('refuse un circuit sans départ, sans poste ou sans arrivée', () => {
    for (const type of ['start', 'control', 'finish']) {
      expect(exportStops({ controls: circuit('a').controls.filter((c) => c.type !== type) })).toBeNull()
    }
  })

  it('laisse de côté les circuits incomplets et distingue deux circuits du même nom', () => {
    const request = exportRequest([circuit('a'), circuit('b', { controls: [] }), circuit('c')], { mapId: 'm', firstCode: 50 })
    expect(request).toMatchObject({ map_id: 'm', first_code: 50, format: 'md' })
    expect(request.courses.map((c) => c.name)).toEqual(['MD jaune', 'MD jaune (2)'])
    expect(exportRequest([circuit('b', { controls: [] })])).toBeNull()
  })

  it('garde les numéros permis par le règlement', () => {
    expect(['31', ' 101 ', '255', '30', '256', '', 'abc', '3.5'].map(parseFirstCode)).toEqual([31, 101, 255, null, null, null, null, null])
  })

  it('donne un nom de fichier que Windows accepte', () => {
    expect(exportFileName([{ name: 'MD H/D 21 : violet' }])).toBe('MD H D 21 violet.xml')
    expect(exportFileName([circuit('a'), circuit('b')])).toBe('2 circuits.xml')
    expect(exportFileName([{ name: '///' }])).toBe('circuit.xml')
    expect(exportFileName([circuit('a')], 'ocd')).toBe('MD jaune.ocd')
  })

  it('envoie la demande au serveur', async () => {
    const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ xml: '<x/>', controls: [] }) })
    vi.stubGlobal('fetch', fetch)
    expect((await exportCourses(exportRequest([circuit('a')]))).xml).toBe('<x/>')
    expect(fetch.mock.calls[0][0]).toMatch(/\/api\/v2\/courses\/export$/)
    expect(JSON.parse(fetch.mock.calls[0][1].body).map_id).toBeNull()
  })

  it('envoie le projet OCAD vide avec les circuits', async () => {
    const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ project_base64: 'AAE=' }) })
    vi.stubGlobal('fetch', fetch)
    await exportProject(exportRequest([circuit('a')], { mapId: 'm' }), 'rQw=', 'MD jaune.ocd')
    expect(fetch.mock.calls[0][0]).toMatch(/\/api\/v2\/courses\/export-project$/)
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({ map_id: 'm', project_base64: 'rQw=', file_name: 'MD jaune.ocd' })
  })

  it('ne change aucun octet du projet en route', () => {
    const bytes = Uint8Array.from({ length: 100_000 }, (_, i) => (i * 7) % 256)
    expect(base64ToBytes(bytesToBase64(bytes))).toEqual(bytes)
  })
})

describe('panneau d’export', () => {
  it('propose d’ajouter les autres circuits complets', () => {
    const [a, b, c] = [circuit('a'), circuit('b', { name: 'MD violet' }), circuit('c', { name: 'vide', controls: [] })]
    const shown = text(ExportPanel, { mapId: 'm', circuit: a, circuits: [a, b, c] })
    expect(shown).toContain('Exporter vers OCAD')
    expect(shown).toContain('Avec mes autres circuits (MD violet)')
    expect(text(ExportPanel, { mapId: 'm', circuit: a, circuits: [a] })).not.toContain('autres circuits')
  })

  it('ne propose les définitions que pour une carte lue', () => {
    const a = circuit('a')
    expect(text(ExportPanel, { mapId: 'm', circuit: a, circuits: [a] })).toContain('Avec les définitions des postes')
    expect(text(ExportPanel, { mapId: null, circuit: a, circuits: [a] })).not.toContain('Avec les définitions des postes')
  })

  it('dit ce qui manque à un circuit incomplet', () => {
    const empty = circuit('c', { controls: [] })
    expect(text(ExportPanel, { mapId: 'm', circuit: empty, circuits: [empty] })).toContain('Il faut un départ, au moins un poste et une arrivée.')
  })

  it('donne la liste des postes, et prévient que les définitions restent à faire', () => {
    const shown = text(ExportDone, { done: { fileName: 'MD.xml', controls: [{ code: '31', label_fr: 'rocher' }, { code: '32', label_fr: null }] } })
    expect(shown).toContain('|31|')
    expect(shown).toContain('rocher')
    expect(shown).toContain('aucun élément reconnu ici')
    expect(shown).toContain('ne contient pas les définitions')
  })

  it('après un projet rempli, montre ce qui est à vérifier', () => {
    const shown = text(ExportDone, { done: {
      fileName: 'MD.ocd', project: true, warnings: ['Le projet n’a pas de carte en fond'],
      controls: [{ code: '31', label_fr: 'rocher', note_fr: 'à vérifier' }],
    } })
    expect(shown).toContain('Projet « MD.ocd » téléchargé')
    expect(shown).toContain('pas de carte en fond')
    expect(shown).toContain('à vérifier')
    expect(shown).not.toContain('ne contient pas les définitions')
  })
})
