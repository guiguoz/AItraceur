import { describe, it, expect, vi } from 'vitest'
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
})
