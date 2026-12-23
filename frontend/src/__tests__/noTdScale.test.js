import { expect, it } from 'vitest'

const FILES = import.meta.glob(['../**/*.{js,jsx,css}', '!../__tests__/**'], { query: '?raw', import: 'default', eager: true })

/** L'échelle TD1–TD5 est britannique : l'interface ne parle que des couleurs FFCO. */
it('aucune trace de l’échelle TD dans l’interface', () => {
  expect(Object.keys(FILES).length).toBeGreaterThan(20)
  const found = Object.keys(FILES).filter((path) => /\bTD ?[1-5]\b/.test(FILES[path]))
  expect(found).toEqual([])
})
