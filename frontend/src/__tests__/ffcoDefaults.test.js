import { FALLBACK_COLOR } from '../services/ffcoDefaults'

const TD_ORDER = { TD1: 1, TD2: 2, TD3: 3, TD4: 4, TD5: 5 }
const COLOR_ORDER = ['Vert', 'Bleu', 'Jaune', 'Orange', 'Violet', 'Noir']

test('FALLBACK_COLOR contient toutes les couleurs dans le bon ordre', () => {
  for (const name of COLOR_ORDER) {
    expect(FALLBACK_COLOR[name]).toBeDefined()
  }
})

test('td ne décroît jamais de Vert à Noir', () => {
  const tds = COLOR_ORDER.map(c => TD_ORDER[FALLBACK_COLOR[c].technical_level])
  for (let i = 0; i < tds.length - 1; i++) {
    expect(tds[i]).toBeLessThanOrEqual(tds[i + 1])
  }
})
