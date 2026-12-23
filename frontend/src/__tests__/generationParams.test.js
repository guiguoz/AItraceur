import { describe, it, expect, vi } from 'vitest'
import { buildGenerationParams, stratifiedSample } from '../services/generationParams'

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

it('avec un poste finish, end_position est présent dans forestParams et sprintParams', async () => {
  const circuit = makeCircuitWith([{ type: 'finish', lat: 49.190, lng: 5.510 }])
  const { forestParams, sprintParams } = await buildGenerationParams({ ...baseArgs(), circuit })

  expect(forestParams.end_position).toEqual([5.510, 49.190])
  expect(sprintParams.end_position).toEqual([5.510, 49.190])
})

it('sans poste finish, end_position est absent des deux jeux de paramètres', async () => {
  const { forestParams, sprintParams } = await buildGenerationParams(baseArgs())

  expect('end_position' in forestParams).toBe(false)
  expect('end_position' in sprintParams).toBe(false)
})

// ── 1.4 — Nombre de postes sans ×1.5 ────────────────────────────────────────

it("forestParams.target_controls égale la valeur d'entrée (pas de ×1.5)", async () => {
  const { forestParams } = await buildGenerationParams({ ...baseArgs(), circuitParams: { target_controls: 10 } })
  expect(forestParams.target_controls).toBe(10)
})

it('target_controls par défaut = 12 si absent', async () => {
  const { forestParams } = await buildGenerationParams({ ...baseArgs(), circuitParams: {} })
  expect(forestParams.target_controls).toBe(12)
})

// ── 2.8 — Branchement mapIdV2 ─────────────────────────────────────────────────

describe('mapIdV2', () => {
  it('sans mapIdV2, zones_source est absent et candidats viennent des args', async () => {
    const candidatePoints = [{ x: 5.5, y: 49.1, isom: 209, attractiveness: 0.8 }]
    const { sprintParams } = await buildGenerationParams({ ...baseArgs(), candidatePoints })

    expect('zones_source' in sprintParams).toBe(false)
    expect(sprintParams.candidate_points).toEqual(candidatePoints)
  })

  it('si getV1Inputs échoue, buildGenerationParams rejette avec la même erreur', async () => {
    const mockFn = vi.fn().mockRejectedValue(new Error('réseau hors ligne'))

    await expect(
      buildGenerationParams({ ...baseArgs(), mapIdV2: 'abc123', _getV1InputsFn: mockFn })
    ).rejects.toThrow('réseau hors ligne')
  })

  it('si getV1Inputs retourne 422 (non géoréférencée), rejette avec le message serveur', async () => {
    const errorMsg = "La carte n'est pas géoréférencée : conversion WGS84 impossible."
    const mockFn = vi.fn().mockRejectedValue(new Error(errorMsg))

    await expect(
      buildGenerationParams({ ...baseArgs(), mapIdV2: 'abc123', _getV1InputsFn: mockFn })
    ).rejects.toThrow(errorMsg)
  })

  it('_v2InputsPreloaded fourni → getV1Inputs non appelé (pas de double fetch)', async () => {
    const v2Inputs = {
      candidate_points: [{ x: 2.3, y: 48.8, isom: 401, attractiveness: 0.7 }],
      forbidden_zones_polygons: [],
      line_features: [],
    }
    const mockFn = vi.fn()

    const { sprintParams } = await buildGenerationParams({
      ...baseArgs(),
      mapIdV2: 'abc123',
      _v2InputsPreloaded: v2Inputs,
      _getV1InputsFn: mockFn,
    })

    expect(mockFn).not.toHaveBeenCalled()
    expect(sprintParams.zones_source).toBe('registry')
    expect(sprintParams.candidate_points).toEqual(v2Inputs.candidate_points)
  })

  it('avec mapIdV2, zones_source="registry" et candidats viennent de getV1Inputs', async () => {
    const v2Candidates = [{ x: 2.3, y: 48.8, isom: 401, attractiveness: 0.7 }]
    const v2Forbidden  = [[[2.3, 48.8], [2.31, 48.8], [2.31, 48.81]]]

    const mockFn = vi.fn().mockResolvedValue({
      candidate_points:         v2Candidates,
      forbidden_zones_polygons: v2Forbidden,
      line_features:            [],
    })

    const { sprintParams, forestParams } = await buildGenerationParams({
      ...baseArgs(),
      mapIdV2: 'abc123',
      _getV1InputsFn: mockFn,
    })

    expect(sprintParams.zones_source).toBe('registry')
    expect(forestParams.zones_source).toBe('registry')
    expect(sprintParams.candidate_points).toEqual(v2Candidates)
    expect(sprintParams.forbidden_zones_polygons).toEqual(v2Forbidden)
    expect(mockFn).toHaveBeenCalledWith('abc123')
  })

  it('building_polygons du pont sont fusionnés dans forbidden_zones_polygons', async () => {
    const v2Forbidden = [[[2.3, 48.8], [2.31, 48.8], [2.31, 48.81]]]
    const v2Buildings = [[[2.4, 48.8], [2.41, 48.8], [2.41, 48.81]]]

    const mockFn = vi.fn().mockResolvedValue({
      candidate_points:         [],
      forbidden_zones_polygons: v2Forbidden,
      building_polygons:        v2Buildings,
      line_features:            [],
    })

    const { sprintParams, forestParams } = await buildGenerationParams({
      ...baseArgs(),
      mapIdV2: 'abc123',
      _getV1InputsFn: mockFn,
    })

    expect(sprintParams.forbidden_zones_polygons).toEqual([...v2Forbidden, ...v2Buildings])
    expect(forestParams.forbidden_zones_polygons).toEqual([...v2Forbidden, ...v2Buildings])
  })

  it('sans building_polygons dans la réponse, forbidden_zones_polygons est inchangé', async () => {
    const v2Forbidden = [[[2.3, 48.8], [2.31, 48.8], [2.31, 48.81]]]

    const mockFn = vi.fn().mockResolvedValue({
      candidate_points:         [],
      forbidden_zones_polygons: v2Forbidden,
      line_features:            [],
    })

    const { sprintParams } = await buildGenerationParams({
      ...baseArgs(),
      mapIdV2: 'abc123',
      _getV1InputsFn: mockFn,
    })

    expect(sprintParams.forbidden_zones_polygons).toEqual(v2Forbidden)
  })
})

// ── stratifiedSample ──────────────────────────────────────────────────────────

describe('stratifiedSample', () => {
  it('retourne une copie de tous les candidats si n >= length', () => {
    const c = [{ x: 0, y: 0, attractiveness: 1 }, { x: 1, y: 1, attractiveness: 0.5 }]
    expect(stratifiedSample(c, 5)).toEqual(c)
    expect(stratifiedSample(c, 2)).toEqual(c)
  })

  it('retourne un tableau vide si n = 0', () => {
    const c = [{ x: 0, y: 0 }]
    expect(stratifiedSample(c, 0)).toEqual([])
  })

  it('retourne exactement n candidats quand length > n', () => {
    const candidates = Array.from({ length: 100 }, (_, i) => ({
      x: i % 10, y: Math.floor(i / 10), attractiveness: i * 0.01,
    }))
    expect(stratifiedSample(candidates, 50)).toHaveLength(50)
    expect(stratifiedSample(candidates, 1)).toHaveLength(1)
  })

  it('résultat déterministe — deux appels identiques donnent le même tableau', () => {
    const candidates = Array.from({ length: 200 }, (_, i) => ({
      x: (i * 7) % 100, y: (i * 11) % 100, attractiveness: (i * 13 % 100) / 100,
    }))
    expect(stratifiedSample(candidates, 80)).toEqual(stratifiedSample(candidates, 80))
  })

  it('couvre toutes les cases pour un semis uniforme 4×4', () => {
    const candidates = []
    for (let row = 0; row < 4; row++) {
      for (let col = 0; col < 4; col++) {
        for (let k = 0; k < 100; k++) {
          candidates.push({ x: col + k * 0.001, y: row + k * 0.001, attractiveness: 0.5 })
        }
      }
    }
    const sampled = stratifiedSample(candidates, 160)
    expect(sampled).toHaveLength(160)
    const covered = new Set(sampled.map(c => `${Math.floor(c.x)},${Math.floor(c.y)}`))
    expect(covered.size).toBe(16)
  })
})
