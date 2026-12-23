import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { ReliefStatus } from '../components/v2/ReliefPanel'

const html = (relief) => renderToStaticMarkup(createElement(ReliefStatus, {
  relief: { tiles_total: 12, tiles_present: 3, size_mb: 9, coverage: null, source_fr: 'IGN', error: null, ...relief },
}))

describe('ReliefStatus', () => {
  it('demande avant de télécharger, avec la taille et ce qui est envoyé', () => {
    const text = html({ status: 'absent' })
    expect(text).toContain('<button')
    expect(text).toContain('9 Mo')
    expect(text).toContain('position')
  })

  it('suit le téléchargement', () => {
    expect(html({ status: 'en_cours' })).toContain('3 km² sur 12')
  })

  it('cite la source, et la part couverte si elle est incomplète', () => {
    expect(html({ status: 'pret', coverage: 1 })).toMatch(/Relief : IGN\./)
    expect(html({ status: 'pret', coverage: 0.88 })).toContain('88 % de la carte')
  })

  it('dit pourquoi il n’y a pas de relief', () => {
    expect(html({ status: 'hors_zone' })).not.toContain('<button')
    expect(html({ status: 'mal_placee' })).toContain('mal placée')
    const failed = html({ status: 'erreur', error: 'Le site ne répond pas.' })
    expect(failed).toContain('Le site ne répond pas.')
    expect(failed).toContain('Réessayer')
  })
})
