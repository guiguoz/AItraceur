/**
 * Panneau « Inspecter une jambe » — étape 5.7.
 * Deux clics sur la carte : les itinéraires possibles, leur temps et ce qu'ils demandent.
 */

import { useEffect, useState } from 'react'
import { inspectLeg, prepareLegs } from '../../services/apiV2.js'
import { approachTexts, choiceText, routeFacts, SEGMENTS, timeText } from '../../services/legs.js'
import { COLORS } from '../../services/levels.js'

/**
 * @param {{
 *   mapId: string,
 *   revision: number,                    change quand la lecture ou les observations changent
 *   level: { format, color },            niveau qui donne l'allure
 *   active: boolean,                     les clics sur la carte choisissent les points
 *   points: Array<[number, number]>,     points choisis, [lng, lat], deux au plus
 *   onActiveChange: (active: boolean) => void,
 *   onLeg: (leg: object|null) => void,   itinéraires à dessiner
 * }} props
 */
export default function LegInspector({ mapId, revision, level, active, points, onActiveChange, onLeg }) {
  const [ready, setReady] = useState(false)
  const [error, setError] = useState(null)
  const [leg, setLeg] = useState(null)
  const { format, color } = level

  useEffect(() => { setReady(false) }, [mapId, revision])

  useEffect(() => {
    if (!active || ready) return undefined
    let current = true
    setError(null)
    prepareLegs(mapId, () => current)
      .then(() => { if (current) setReady(true) })
      .catch((e) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [active, ready, mapId, revision])

  useEffect(() => {
    setLeg(null)
    if (!active || !ready || points.length < 2) return undefined
    let current = true
    setError(null)
    inspectLeg(mapId, points, { format, color })
      .then((found) => { if (current) setLeg(found) })
      .catch((e) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [active, ready, mapId, points, format, color])

  useEffect(() => { onLeg(leg) }, [leg, onLeg])
  useEffect(() => () => onLeg(null), [mapId, onLeg])   // carte fermée ou changée

  return (
    <div className="text-xs space-y-2 text-gray-200">
      <button
        onClick={() => onActiveChange(!active)}
        aria-pressed={active}
        className={`w-full px-3 py-2 rounded border ${active
          ? 'bg-blue-600 border-blue-400 text-white' : 'border-gray-500 hover:bg-gray-600'}`}
      >
        {active ? 'Arrêter l’inspection' : 'Inspecter une jambe'}
      </button>
      {!active && <p className="text-gray-400">Deux clics sur la carte ou sur des postes : les itinéraires possibles, leur temps et leurs repères.</p>}
      {active && error && <p role="alert" className="text-red-400">{error}</p>}
      {active && !error && !leg && <p className="text-blue-400">{waitingText(ready, points.length)}</p>}
      {active && leg && <LegReport leg={leg} color={color} />}
    </div>
  )
}

function waitingText(ready, nPoints) {
  if (!ready) return 'Préparation de la carte…'
  return ['Cliquez sur le départ de la jambe.', 'Cliquez sur l’arrivée.'][nPoints] ?? 'Recherche des itinéraires…'
}

export function LegReport({ leg, color }) {
  const kinds = Object.keys(SEGMENTS).filter((k) => leg.routes.some((r) => r.segments.some((s) => s.kind === k)))
  return (
    <div className="space-y-2">
      <p className="text-gray-400">À vol d’oiseau : {Math.round(leg.straight_m)} m</p>
      <ol className="space-y-2">
        {leg.routes.map((route, i) => (
          <li key={i} className="p-2 rounded border border-gray-600">
            <p className="font-semibold">
              Itinéraire {i + 1} : {timeText(route.time_s)}
              {i > 0 && <span className="font-normal text-gray-400"> (+{Math.round(route.gap * 100)} %)</span>}
            </p>
            <p className="text-gray-300">{routeFacts(route).join(' · ')}</p>
          </li>
        ))}
      </ol>
      <p>{choiceText(leg)}</p>
      <ul className="space-y-1">
        {approachTexts(leg).map((text) => <li key={text}>{text}</li>)}
      </ul>
      {kinds.length > 0 && (
        <ul className="text-gray-300" aria-label="Couleurs des itinéraires">
          {kinds.map((k) => (
            <li key={k} className="flex items-center gap-2">
              <span className="inline-block w-5 h-1 rounded" style={{ background: SEGMENTS[k].color }} />
              {SEGMENTS[k].label}
            </li>
          ))}
        </ul>
      )}
      <p className="text-gray-400">
        Trait plein : le plus rapide. Tirets : les autres. Temps à l’allure {COLORS[color].label.toLowerCase()} ({leg.pace.source_fr}),
        sans le relief : bons pour comparer deux itinéraires, pas pour prévoir un temps de course.
      </p>
      <p className="text-blue-400">Cliquez sur un nouveau départ pour une autre jambe.</p>
    </div>
  )
}
