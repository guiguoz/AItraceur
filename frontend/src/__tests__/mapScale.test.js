import { describe, expect, it } from 'vitest'
import { readMapScale } from '../services/mapScale.js'

describe('échelle de la carte', () => {
  it('dans les réglages, sous toutes ses formes', () => {
    expect(readMapScale({ setup: { scales: [{ value: 4000 }] } })).toBe(4000)
    expect(readMapScale({ setup: { scales: ['1:10 000'] } })).toBe(10000)
    expect(readMapScale({ setup: { Scale: 15000 } })).toBe(15000)
  })

  it('absente des réglages : celle du système de coordonnées (carte du Dôme)', () => {
    expect(readMapScale({ setup: { scales: [] } }, { scale: 4000 })).toBe(4000)
    expect(readMapScale({}, { scale: 3999.9999 })).toBe(4000)
    expect(readMapScale({ setup: { scale: 1 } }, { scale: 5000 })).toBe(5000)
  })

  it('inconnue ou invraisemblable', () => {
    expect(readMapScale({}, null)).toBeNull()
    expect(readMapScale({ setup: { scale: 1 } }, { scale: 0 })).toBeNull()
  })
})
