import { renderToStaticMarkup } from 'react-dom/server'
import { createElement } from 'react'
import { describe, expect, it } from 'vitest'
import CircuitCreationModal from '../components/CircuitCreationModal.jsx'
import CoursePanel from '../components/v2/CoursePanel.jsx'
import { MapLevel } from '../components/v2/TerrainLayersPanel.jsx'
import { mapLimit } from '../services/levels.js'

const text = (component, props) => renderToStaticMarkup(createElement(component, props)).replace(/<[^>]+>/g, '')
const reason_fr = '6 % du terrain est à plus de 50 m d’un chemin.'
const easy = { max_color: 'violet', measured: 'violet', chosen: null, reason_fr }

describe('niveau maximal de la carte', () => {
  it('ramène le noir au violet, et le dit', () => {
    const limit = mapLimit(easy, { format: 'md', color: 'noir' })
    expect(limit.color).toBe('violet')
    expect(limit.text).toBe('Cette carte ne permet pas un circuit noir : violet au mieux. '
      + `${reason_fr} Le circuit est donc tracé en violet, et en porte le nom.`)
  })

  it('ne change rien d’autre', () => {
    expect(mapLimit(easy, { format: 'ld', color: 'violet' })).toBeNull()
    expect(mapLimit(easy, { format: 'sprint', color: 'orange' })).toBeNull()
    expect(mapLimit({ ...easy, max_color: 'noir' }, { format: 'md', color: 'noir' })).toBeNull()
    expect(mapLimit(null, { format: 'md', color: 'noir' })).toBeNull()       // carte de ville, ou pas encore mesurée
  })

  it('le traceur peut contredire la mesure, puis y revenir', () => {
    expect(text(MapLevel, { mapLevel: easy })).toContain('Je connais cette carte : autoriser le noir')
    const mine = text(MapLevel, { mapLevel: { ...easy, max_color: 'noir', chosen: 'noir' } })
    expect(mine).toContain('noir (votre choix)')
    expect(mine).toContain('Revenir à la mesure (violet)')
    expect(text(MapLevel, { mapLevel: { ...easy, max_color: 'noir', measured: 'noir' } })).not.toContain('autoriser')
  })

  it('prévient dans le nouveau générateur avant le calcul', () => {
    const circuit = { id: 1, format: 'md', color: 'noir', sex: null, category: null, controls: [] }
    const props = { mapId: 'm', revision: '0', circuit, paces: [], onAdopt() {}, onDisplay() {} }
    expect(text(CoursePanel, { ...props, mapLevel: easy })).toContain('violet au mieux')
    expect(text(CoursePanel, props)).not.toContain('au mieux')
  })

  it('la fenêtre « Nouveau circuit » s’ouvre sans niveaux chargés', () => {
    expect(text(CircuitCreationModal, { levels: null, ageLimits: null, mapLevel: easy })).toContain('Chargement')
  })
})
