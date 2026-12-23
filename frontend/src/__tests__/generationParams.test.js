import { describe, it, expect, vi } from 'vitest'
import {
  buildGenerationParams, loadMapInputs, mapFields, MAX_CANDIDATES, stratifiedSample,
} from '../services/generationParams'

const makeBbox = () => ({ min_x: 5.5, min_y: 49.1, max_x: 5.6, max_y: 49.2 })

const makeCircuitWith = (extras = []) => ({
  format: 'sprint',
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
})

// ── 1.3 — Transmission de end_position ──────────────────────────────────────

it('avec un poste finish, end_position est présent dans forestParams et sprintParams', () => {
  const circuit = makeCircuitWith([{ type: 'finish', lat: 49.190, lng: 5.510 }])
  const { forestParams, sprintParams } = buildGenerationParams({ ...baseArgs(), circuit })

  expect(forestParams.end_position).toEqual([5.510, 49.190])
  expect(sprintParams.end_position).toEqual([5.510, 49.190])
})

it('sans poste finish, end_position est absent des deux jeux de paramètres', () => {
  const { forestParams, sprintParams } = buildGenerationParams(baseArgs())

  expect('end_position' in forestParams).toBe(false)
  expect('end_position' in sprintParams).toBe(false)
})

// ── 1.4 — Nombre de postes sans ×1.5 ────────────────────────────────────────

it("forestParams.target_controls égale la valeur d'entrée (pas de ×1.5)", () => {
  const { forestParams } = buildGenerationParams({ ...baseArgs(), circuitParams: { target_controls: 10 } })
  expect(forestParams.target_controls).toBe(10)
})

it('target_controls par défaut = 12 si absent', () => {
  const { forestParams } = buildGenerationParams({ ...baseArgs(), circuitParams: {} })
  expect(forestParams.target_controls).toBe(12)
})

// ── 2.8 — Entrées tirées de la carte chargée ─────────────────────────────────

const triangle = (x, y) => [[x, y], [x + 0.01, y], [x + 0.01, y + 0.01]]

const makeMapInputs = (extra = {}) => ({
  candidate_points: [{ x: 5.51, y: 49.11, isom: 401, role: 'jonction', attractiveness: 0.7 }],
  forbidden_zones_polygons: [triangle(5.52, 49.12)],
  building_polygons: [triangle(5.54, 49.14)],
  line_features: [{ type: 'Feature', properties: { sym: 505 }, geometry: { type: 'LineString', coordinates: [] } }],
  ...extra,
})

it('mapFields envoie tous les emplacements, même au-delà des candidats retenus', () => {
  const candidate_points = Array.from({ length: MAX_CANDIDATES + 50 }, (_, i) => ({ x: 5 + i / 1e4, y: 49, role: 'coin' }))
  const fields = mapFields({ mapInputs: makeMapInputs({ candidate_points }) })
  expect(fields.candidate_points).toHaveLength(MAX_CANDIDATES)
  expect(fields.site_points).toHaveLength(MAX_CANDIDATES + 50)
  expect(fields.site_points[0]).toEqual([5, 49])
  expect('site_points' in mapFields({ mapInputs: null })).toBe(false)
})

describe('loadMapInputs', () => {
  const args = (extra = {}) => ({
    hasOcadMap: true, mapIdV2: 'abc123',
    getV1Inputs: vi.fn().mockResolvedValue(makeMapInputs()), ...extra,
  })

  it('sans carte OCAD : null, et aucun appel au serveur', async () => {
    const a = args({ hasOcadMap: false, mapIdV2: null })
    expect(await loadMapInputs(a)).toBeNull()
    expect(a.getV1Inputs).not.toHaveBeenCalled()
  })

  it('avec une carte lue : les entrées du pont', async () => {
    const a = args()
    expect(await loadMapInputs(a)).toEqual(makeMapInputs())
    expect(a.getV1Inputs).toHaveBeenCalledWith('abc123')
  })

  it('carte refusée par le registre : erreur avec la cause, pas de génération sans zones', async () => {
    const a = args({ mapIdV2: null, mapErrorV2: 'Fichier illisible.' })
    await expect(loadMapInputs(a)).rejects.toThrow(/n'a pas pu être lue.*Fichier illisible/)
    expect(a.getV1Inputs).not.toHaveBeenCalled()
  })

  it('carte encore en lecture : erreur qui invite à réessayer', async () => {
    await expect(loadMapInputs(args({ mapIdV2: null }))).rejects.toThrow(/en cours de lecture/)
  })

  it('serveur en échec : erreur avec le message du serveur', async () => {
    const getV1Inputs = vi.fn().mockRejectedValue(new Error("La carte n'est pas géoréférencée."))
    await expect(loadMapInputs(args({ getV1Inputs }))).rejects.toThrow(/pas géoréférencée/)
  })
})

describe('champs de la carte dans la requête', () => {
  it('avec une carte lue : zones, bâtiments, lignes et candidats du registre, dans les deux modes', () => {
    const mapInputs = makeMapInputs()
    const { forestParams, sprintParams } = buildGenerationParams({ ...baseArgs(), mapInputs })
    for (const params of [forestParams, sprintParams]) {
      expect(params.zones_source).toBe('registry')
      expect(params.candidate_points).toEqual(mapInputs.candidate_points)
      expect(params.ocad_geojson_features).toEqual(mapInputs.line_features)
      expect(params.forbidden_zones_polygons).toEqual(mapInputs.forbidden_zones_polygons)
      expect(params.building_polygons).toEqual(mapInputs.building_polygons)
    }
  })

  it('les zones dessinées par le traceur restent interdites avec une carte lue', () => {
    const drawn = triangle(5.5, 49.1)
    const mapInputs = makeMapInputs()
    const circuit = { ...makeCircuitWith(), forbiddenZones: [drawn] }
    const { sprintParams } = buildGenerationParams({ ...baseArgs(), circuit, mapInputs })
    expect(sprintParams.forbidden_zones_polygons).toEqual([drawn, ...mapInputs.forbidden_zones_polygons])
  })

  it('avec une carte lue, rien ne vient d’OpenStreetMap', () => {
    const fields = mapFields({
      mapInputs: makeMapInputs(),
      candidatePoints: [{ x: 1, y: 1 }], osmZones: [triangle(1, 1)],
    })
    expect(fields).toEqual(mapFields({ mapInputs: makeMapInputs() }))
  })

  it('sans carte : candidats et zones d’OpenStreetMap, sans la mention du registre', () => {
    const candidatePoints = [{ x: 5.5, y: 49.1, isom: 209, attractiveness: 0.8 }]
    const osmZones = [triangle(5.5, 49.1)]
    const { sprintParams } = buildGenerationParams({ ...baseArgs(), candidatePoints, osmZones })
    expect(sprintParams.candidate_points).toEqual(candidatePoints)
    expect(sprintParams.forbidden_zones_polygons).toEqual(osmZones)
    expect('zones_source' in sprintParams).toBe(false)
    expect('building_polygons' in sprintParams).toBe(false)
  })

  it(`jamais plus de ${MAX_CANDIDATES} candidats`, () => {
    const candidate_points = Array.from({ length: 2000 }, (_, i) => ({ x: i % 50, y: Math.floor(i / 50), role: 'coin' }))
    const { sprintParams } = buildGenerationParams({ ...baseArgs(), mapInputs: makeMapInputs({ candidate_points }) })
    expect(sprintParams.candidate_points).toHaveLength(MAX_CANDIDATES)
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

  /** Semis dense à l'ouest (coins peu « attractifs », jonctions), presque vide à l'est. */
  const town = () => {
    const out = []
    for (let i = 0; i < 3000; i++) {
      out.push({ x: (i * 37 % 1000) / 1000, y: (i * 91 % 997) / 997 * 4, role: 'coin', attractiveness: 0.3 })
    }
    for (let i = 0; i < 300; i++) {
      out.push({ x: (i * 53 % 1009) / 1009, y: (i * 17 % 991) / 991 * 4, role: 'jonction', attractiveness: 0.9 })
    }
    out.push({ x: 4, y: 0, role: 'ponctuel', attractiveness: 0.5 })
    return out
  }

  it('une case presque vide garde son candidat', () => {
    expect(stratifiedSample(town(), 600).some(c => c.x === 4)).toBe(true)
  })

  it('les rôles gardent leur part : les coins ne sont pas évincés par les jonctions', () => {
    const sampled = stratifiedSample(town(), 600)
    const corners = sampled.filter(c => c.role === 'coin').length
    expect(corners / 600).toBeGreaterThan(0.85)
    expect(corners / 600).toBeLessThan(0.95)
  })

  it("l'ordre d'entrée ne change pas la sélection", () => {
    const key = list => list.map(c => `${c.x},${c.y},${c.role}`).sort()
    const all = town()
    expect(key(stratifiedSample([...all].reverse(), 600))).toEqual(key(stratifiedSample(all, 600)))
  })

  it('dans une case, aucun côté n’est favorisé', () => {
    const sampled = stratifiedSample(town(), 600).filter(c => c.x < 1)
    const west = sampled.filter(c => c.x < 0.5).length / sampled.length
    expect(west).toBeGreaterThan(0.42)
    expect(west).toBeLessThan(0.58)
  })
})
