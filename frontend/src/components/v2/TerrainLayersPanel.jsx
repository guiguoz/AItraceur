/**
 * Panneau « Terrain et emplacements » — étape 3.8.
 * Montre où l'on peut courir et où un poste est possible, et pourquoi pas ailleurs.
 */

import { useEffect, useState } from 'react'
import { chooseMaxColor, decideFlag, getSites, getTerrain, getTerrainLayer } from '../../services/apiV2.js'
import { COLORS, FORMATS } from '../../services/levels.js'
import { countRejected, FLAG_LABELS, narrowAccessText, REJECT_LABELS } from '../../services/terrainLabels.js'

const LAYERS = [
  { id: 'forbidden', label: 'Interdit', color: '#d946ef' },
  { id: 'impassable', label: 'Infranchissable', color: '#1f2937' },
  { id: 'inaccessible', label: 'Inaccessible', color: '#dc2626' },
]

/**
 * @param {{
 *   mapId: string,
 *   revision: number,                 change quand la lecture ou les observations changent
 *   level: { format, color } | null,  niveau du circuit actif : quels emplacements y sont admis
 *   onDisplay: (display: { layers: Array, sites: Array|null }) => void,
 *   onCenter: (lnglat: [number, number]) => void,
 *   onMapLevel: (mapLevel: object|null) => void,  niveau maximal de la carte, null tant qu'il est inconnu
 * }} props
 */
export default function TerrainLayersPanel({ mapId, revision, level = null, onDisplay, onCenter, onMapLevel }) {
  const [terrain, setTerrain] = useState(null)
  const [error, setError] = useState(null)
  const [shown, setShown] = useState({})        // calque → affiché
  const [data, setData] = useState({})          // calque → GeoJSON, « sites » → liste
  const [decided, setDecided] = useState(0)     // choix faits ici : le terrain est à recalculer
  const [narrowIndex, setNarrowIndex] = useState(0)
  const [busy, setBusy] = useState(false)

  // Terrain recalculé si besoin, puis ce qui est affiché est relu.
  useEffect(() => {
    let current = true
    setTerrain(null)
    setError(null)
    setData({})
    setNarrowIndex(0)
    getTerrain(mapId)
      .then((t) => { if (current) setTerrain(t) })
      .catch((e) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [mapId, revision, decided])

  const mapLevel = terrain?.map_level ?? null
  useEffect(() => {
    onMapLevel(mapLevel)
    return () => onMapLevel(null)
  }, [mapLevel, onMapLevel])

  // Autre niveau : les emplacements admis changent, pas les zones.
  const format = level?.format
  const color = level?.color
  useEffect(() => { setData((prev) => ({ ...prev, sites: undefined })) }, [format, color])

  useEffect(() => {
    if (!terrain) return undefined
    let current = true
    const missing = Object.keys(shown).filter((id) => shown[id] && !data[id])
    for (const id of missing) {
      const load = id === 'sites' ? getSites(mapId, format && { format, color }).then((r) => r.sites) : getTerrainLayer(mapId, id)
      load
        .then((value) => { if (current) setData((prev) => ({ ...prev, [id]: value })) })
        .catch((e) => { if (current) setError(e.message) })
    }
    return () => { current = false }
  }, [mapId, terrain, shown, data, format, color])

  useEffect(() => {
    onDisplay({
      layers: LAYERS.filter((l) => shown[l.id] && data[l.id]).map((l) => ({ ...l, geojson: data[l.id] })),
      sites: shown.sites ? data.sites ?? null : null,
    })
  }, [shown, data, onDisplay])

  // Carte fermée ou changée : rien ne doit rester dessiné.
  useEffect(() => () => onDisplay({ layers: [], sites: null }), [mapId, onDisplay])

  async function save(work) {
    setBusy(true)
    try {
      await work()
    } catch (e) {
      setError(`Votre choix n'a pas été enregistré : ${e.message}`)
    } finally {
      setBusy(false)
    }
  }

  const handleDecision = (flag, decision) => save(async () => {
    await decideFlag(mapId, flag, decision)
    setDecided((n) => n + 1)
  })
  const handleMaxColor = (color) => save(async () => {
    const map_level = await chooseMaxColor(mapId, color)
    setTerrain((prev) => ({ ...prev, map_level }))
  })

  if (error) return <p className="text-xs text-red-400">{error}</p>
  if (!terrain) return <p className="text-xs text-blue-400">Calcul du terrain en cours… (jusqu’à 30 secondes la première fois)</p>

  const narrow = narrowAccessText(terrain.narrow_access.length)
  const toggle = (id) => setShown((prev) => ({ ...prev, [id]: !prev[id] }))
  const checkbox = (id, label, color) => (
    <label key={id} className="flex items-center gap-2 text-gray-200 cursor-pointer">
      <input type="checkbox" checked={!!shown[id]} onChange={() => toggle(id)} />
      <span className="inline-block w-3 h-3 rounded-sm border border-gray-500" style={{ background: color }} />
      {label}
      {shown[id] && !data[id] && <span className="text-blue-400">…</span>}
    </label>
  )

  return (
    <div className="text-xs space-y-3">
      {mapLevel && <MapLevel mapLevel={mapLevel} busy={busy} onChoose={handleMaxColor} />}
      <div className="space-y-1">
        {LAYERS.map((l) => checkbox(l.id, l.label, l.color))}
        {checkbox('sites', `Emplacements de poste (${terrain.n_sites} possibles, ${terrain.n_rejected} refusés)`, '#16a34a')}
      </div>

      {shown.sites && data.sites && (
        <div className="text-gray-400">
          {format ? (
            <p>
              <span className="text-gray-200">
                {data.sites.filter((s) => s.allowed).length} admis en {COLORS[color].label.toLowerCase()},{' '}
                {FORMATS.find((f) => f.id === format).label.toLowerCase()}.
              </span>{' '}
              Rond vert plein : admis. Rond violet vide : possible, mais pas à ce niveau. Croix grise : refusé.
              Passez la souris dessus pour savoir pourquoi.
            </p>
          ) : (
            <p>
              Rond vert : possible. Croix grise : refusé, passez la souris dessus pour savoir pourquoi.
              Créez un circuit pour voir les emplacements admis à son niveau.
            </p>
          )}
          <ul className="mt-1">
            {countRejected(data.sites).map(([reason, n]) => (
              <li key={reason}>{n} : {REJECT_LABELS[reason] ?? reason}</li>
            ))}
          </ul>
        </div>
      )}

      {narrow && (
        <div className="p-2 rounded border border-amber-600/60 bg-amber-900/30 text-amber-200">
          {narrow}. À vérifier sur le terrain.
          <button
            onClick={() => {
              onCenter(terrain.narrow_access[narrowIndex])
              setNarrowIndex((narrowIndex + 1) % terrain.narrow_access.length)
            }}
            className="block mt-1 underline hover:text-white"
          >
            Voir sur la carte ({narrowIndex + 1}/{terrain.narrow_access.length})
          </button>
        </div>
      )}

      {Object.entries(terrain.decisions).map(([flag, decision]) => (
        <div key={flag} className="p-2 rounded border border-gray-600 text-gray-200">
          {FLAG_LABELS[flag]} : peut-on passer ?
          <div className="flex gap-2 mt-1">
            {[['libre', 'Oui'], ['interdit', 'Non']].map(([value, label]) => (
              <button
                key={value}
                disabled={busy}
                aria-pressed={decision === value}
                onClick={() => handleDecision(flag, decision === value ? null : value)}
                className={`px-3 py-1 rounded border ${decision === value
                  ? 'bg-blue-600 border-blue-400 text-white' : 'border-gray-500 hover:bg-gray-600'}`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      ))}

      {terrain.warnings.length > 0 && (
        <ul className="text-amber-300/90 list-disc pl-4 space-y-1">
          {terrain.warnings.map((w) => <li key={w}>{w}</li>)}
        </ul>
      )}
    </div>
  )
}

/** Niveau maximal de la carte en forêt. La mesure vient de trois cartes : le traceur peut la contredire. */
export function MapLevel({ mapLevel: { max_color, measured, chosen, reason_fr }, busy = false, onChoose }) {
  const label = (color) => COLORS[color].label.toLowerCase()
  return (
    <div className="p-2 rounded border border-gray-600 text-gray-200">
      <p>
        Niveau maximal de cette carte : <span className="font-semibold text-white">{label(max_color)}</span>
        {chosen && ' (votre choix)'}
      </p>
      <p className="text-gray-400">{reason_fr}</p>
      {chosen
        ? <button disabled={busy} onClick={() => onChoose(null)} className="mt-1 underline">Revenir à la mesure ({label(measured)})</button>
        : measured !== 'noir' && (
          <button disabled={busy} onClick={() => onChoose('noir')} className="mt-1 underline">
            Je connais cette carte : autoriser le noir
          </button>
        )}
    </div>
  )
}
