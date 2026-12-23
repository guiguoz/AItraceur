import { describe, expect, it } from 'vitest'
import { nearestSite, visibleSites } from '../services/siteDisplay.js'
import { countRejected, narrowAccessText, REJECT_LABELS, siteTooltip } from '../services/terrainLabels.js'

const site = (lng, lat, rejected = null, label = 'coin de bâtiment') => ({ lnglat: [lng, lat], rejected, label })
const WINDOW = { west: 0, south: 0, east: 10, north: 10 }

describe('emplacements affichés', () => {
  it('seulement ceux de la fenêtre', () => {
    const { shown, complete } = visibleSites([site(1, 1), site(11, 1), site(5, -1)], WINDOW)
    expect(shown).toEqual([site(1, 1)])
    expect(complete).toBe(true)
  })

  it('trop nombreux : une partie des valables, et le signale', () => {
    const many = Array.from({ length: 100 }, (_, i) => site(i / 10, 5, i % 2 ? 'interdit' : null))
    const { shown, complete } = visibleSites(many, WINDOW, 20)
    expect(complete).toBe(false)
    expect(shown.length).toBeLessThanOrEqual(20)
    expect(shown.length).toBeGreaterThan(10)
    expect(shown.every((s) => !s.rejected)).toBe(true)
  })

  it('sous la souris : le plus proche, ou rien', () => {
    const toPoint = (s) => ({ x: s.lnglat[0], y: s.lnglat[1] })
    const sites = [site(0, 0), site(8, 0)]
    expect(nearestSite(sites, { x: 6, y: 0 }, 10, toPoint)).toBe(sites[1])
    expect(nearestSite(sites, { x: 30, y: 0 }, 10, toPoint)).toBeNull()
  })
})

describe('textes', () => {
  it('info-bulle avec le motif de refus', () => {
    expect(siteTooltip(site(0, 0))).toBe('Coin de bâtiment')
    expect(siteTooltip(site(0, 0, 'interdit'))).toBe('Coin de bâtiment — refusé : en zone interdite')
  })

  it('tous les motifs du serveur ont un texte', () => {
    // Même liste que REJECT_REASONS, backend/src/aitraceur/sites/model.py
    expect(Object.keys(REJECT_LABELS).sort()).toEqual([
      'bord_de_carte', 'hors_zone', 'inaccessible', 'interdit', 'multi_niveaux',
      'symbole_a_confirmer', 'terrain_absent', 'terrain_inaccessible',
    ])
  })

  it('passages étroits', () => {
    expect(narrowAccessText(0)).toBeNull()
    expect(narrowAccessText(1)).toMatch(/^1 zone accessible seulement/)
    expect(narrowAccessText(2)).toMatch(/^2 zones accessibles seulement/)
  })

  it('refus comptés par motif', () => {
    expect(countRejected([site(0, 0), site(0, 0, 'interdit'), site(0, 0, 'hors_zone'), site(0, 0, 'interdit')]))
      .toEqual([['interdit', 2], ['hors_zone', 1]])
  })
})
