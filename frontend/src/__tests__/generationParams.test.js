import { buildGenerationParams } from '../services/generationParams'

const makeBbox = () => ({ min_x: 5.5, min_y: 49.1, max_x: 5.6, max_y: 49.2 })

const makeCircuitWith = (extras = []) => ({
  type: 'sprint',
  controls: [
    { type: 'start',  lat: 49.18, lng: 5.50 },
    { type: 'control', lat: 49.182, lng: 5.502 },
    ...extras,
  ],
  forbiddenZones: [],
})

const baseArgs = () => ({
  circuit: makeCircuitWith(),
  circuitParams: { target_controls: 14, target_length_m: 2800, technical_level: 'TD3' },
  bbox: makeBbox(),
  candidatePoints: [],
  oobZones: [],
})

// ── 1.3 — Transmission de end_position ──────────────────────────────────────

test('avec un poste finish, end_position est présent dans forestParams et sprintParams', () => {
  const circuit = makeCircuitWith([{ type: 'finish', lat: 49.190, lng: 5.510 }])
  const { forestParams, sprintParams } = buildGenerationParams({ ...baseArgs(), circuit })

  expect(forestParams.end_position).toEqual([5.510, 49.190])
  expect(sprintParams.end_position).toEqual([5.510, 49.190])
})

test('sans poste finish, end_position est absent des deux jeux de paramètres', () => {
  const { forestParams, sprintParams } = buildGenerationParams(baseArgs())

  expect('end_position' in forestParams).toBe(false)
  expect('end_position' in sprintParams).toBe(false)
})

// ── 1.4 — Nombre de postes sans ×1.5 ────────────────────────────────────────

test('forestParams.target_controls égale la valeur d\'entrée (pas de ×1.5)', () => {
  const { forestParams } = buildGenerationParams({ ...baseArgs(), circuitParams: { target_controls: 10 } })
  expect(forestParams.target_controls).toBe(10)
})

test('target_controls par défaut = 12 si absent', () => {
  const { forestParams } = buildGenerationParams({ ...baseArgs(), circuitParams: {} })
  expect(forestParams.target_controls).toBe(12)
})
