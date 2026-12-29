/** « Vérifier l'ensemble » (étape 12.1) : ce que les circuits d'un événement se font les uns aux autres. */

import { useEffect, useRef, useState } from 'react'
import { checkEvent } from '../../services/apiV2.js'
import { progressText } from '../../services/courses.js'
import { eventRequest, fitText, gapText, lacksEnds, mergeStops, placesTexts, shareEnds } from '../../services/event.js'
import RulePage from './RulePage.jsx'

const RULES = {
  postes_proches: 'Postes trop proches', poste_en_double: 'Même élément, deux cercles', niveaux: 'Niveau des catégories',
  couleurs_manquantes: 'Couleurs manquantes', deux_sens: 'Passages dans les deux sens',
  approche_opposee: 'Arrivée face à une sortie de poste', premier_poste_commun: 'Premier poste commun', sens_rotation: 'Sens des circuits',
}
const SHOWN = 4        // remarques d'une même sorte affichées d'emblée

/**
 * @param {{
 *   mapId: string|null, revision: string, circuits: Array, active: object|null, colorEvent: boolean, paces: object|null,
 *   onChange: (circuits: Array) => void,
 *   onShow: (circuitId: string, lnglat: number[]) => void,   ouvre un circuit et amène la carte à cet endroit
 * }} props
 */
export default function EventPanel({ mapId, revision, circuits, active, colorEvent, paces, onChange, onShow }) {
  const [progress, setProgress] = useState(null)
  const [error, setError] = useState(null)
  const [done, setDone] = useState(null)         // { result, ids, skipped, asked }
  const run = useRef(0)
  useEffect(() => () => { run.current += 1 }, [])

  const request = eventRequest(circuits, { colorEvent, paces })
  const keyOf = ({ ids, body }) => JSON.stringify([mapId, revision, ids, body])
  const without = active ? lacksEnds(circuits, active) : []

  const check = async (asked = request) => {
    const mine = ++run.current
    const isCurrent = () => run.current === mine
    setError(null)
    setProgress({ stage_fr: 'Préparation de la carte' })
    try {
      const result = await checkEvent(mapId, asked.body, { onProgress: setProgress, isCurrent })
      if (result) setDone({ ...asked, result, asked: keyOf(asked) })
    } catch (e) {
      if (isCurrent()) setError(e.message)
    } finally {
      if (isCurrent()) setProgress(null)
    }
  }
  const stop = () => { run.current += 1; setProgress(null) }
  const merge = (stops) => {
    const merged = mergeStops(circuits, done.ids, stops)
    onChange(merged)
    check(eventRequest(merged, { colorEvent, paces }))
  }

  return (
    <div className="space-y-2 text-xs text-gray-200">
      {without.length > 0 && (
        <button onClick={() => onChange(shareEnds(circuits, active))} className="w-full px-2 py-1.5 rounded border border-gray-500 hover:bg-gray-600">
{without.length > 1
            ? `Donner ce départ et cette arrivée aux ${without.length} circuits qui n’en ont pas`
            : `Donner ce départ et cette arrivée à « ${without[0].name} »`}
        </button>
      )}
      <button onClick={() => check()} disabled={!mapId || !request.ids.length || Boolean(progress)}
        className="w-full px-3 py-2 rounded bg-blue-600 hover:bg-blue-500 text-white font-medium disabled:opacity-50">
        Vérifier l’ensemble
      </button>
      {!mapId && <p className="text-gray-400">Ouvrez une carte OCAD pour vérifier les circuits.</p>}
      {mapId && !request.ids.length && <p className="text-gray-400">Tracez au moins un circuit : un départ et un poste.</p>}
      {progress && (
        <div className="flex justify-between gap-2 text-blue-400">
          <span role="status">{progressText(progress)}</span>
          <button onClick={stop} className="underline">Arrêter</button>
        </div>
      )}
      {error && <p role="alert" className="text-red-400">{error}</p>}
      {done && !progress && (
        <>
          <button onClick={() => setDone(null)} className="text-blue-300 underline">Masquer le résultat</button>
          <EventResult {...done} stale={done.asked !== keyOf(request)} onMerge={merge} onShow={onShow} />
        </>
      )}
    </div>
  )
}

export function EventResult({ result, ids, skipped, stale, onMerge, onShow }) {
  const faults = result.findings.filter((f) => f.fault)
  const others = result.findings.filter((f) => !f.fault)
  const list = { ids, stale, onMerge, onShow }
  return (
    <div className="space-y-3">
      {stale && <p role="status" className="text-amber-400">Les circuits ont changé depuis cette vérification. Relancez-la.</p>}
      <ul className="text-gray-300">
        {placesTexts(result.places, result.circuits.length).map((t) => <li key={t}>{t}</li>)}
        {skipped.length > 0 && <li className="text-gray-400">Pas encore tracés : {skipped.join(' ; ')}.</li>}
      </ul>
      {faults.length > 0 && <Findings title={`À corriger (${faults.length})`} findings={faults} {...list} />}
      {others.length > 0 && <Findings title={`À regarder (${others.length})`} findings={others} {...list} />}
      {!result.findings.length && result.circuits.length > 1 && <p className="text-green-400">Rien à signaler entre ces circuits.</p>}
      <Circuits circuits={result.circuits} />
    </div>
  )
}

function Findings({ title, findings, ...list }) {
  const rules = [...new Set(findings.map((f) => f.rule))]
  return (
    <section>
      <h3 className="font-semibold text-white mb-1">{title}</h3>
      {rules.map((rule) => <OneRule key={rule} rule={rule} findings={findings.filter((f) => f.rule === rule)} {...list} />)}
    </section>
  )
}

function OneRule({ rule, findings, ids, stale, onMerge, onShow }) {
  const [all, setAll] = useState(false)
  const shown = all ? findings : findings.slice(0, SHOWN)
  const { source_fr, source_url } = findings[0]
  return (
    <div className="mb-2">
      <h4 className="font-medium text-gray-300">{RULES[rule] ?? rule}</h4>
      <ul className="space-y-1.5">
        {shown.map((f, i) => (
          <li key={i} className="rounded border border-gray-600 px-2 py-1.5">
            <p>{f.detail_fr}</p>
            <p className="flex gap-3">
              {f.stops.length > 0 && !stale && (
                <button className="text-blue-300 underline" onClick={() => onShow(ids[f.stops[0].circuit], f.stops[0].lnglat)}>Voir sur la carte</button>
              )}
              {f.merge && !stale && <button className="text-blue-300 underline" onClick={() => onMerge(f.stops)}>En faire un seul poste</button>}
            </p>
          </li>
        ))}
      </ul>
      {findings.length > SHOWN && !all && (
        <button onClick={() => setAll(true)} className="mt-1 text-blue-300 underline">{findings.length - SHOWN > 1 ? `Voir les ${findings.length - SHOWN} autres` : 'Voir la dernière'}</button>
      )}
      <p className="text-gray-400">{source_fr} <RulePage url={source_url} /></p>
    </div>
  )
}

function Circuits({ circuits }) {
  return (
    <section>
      <h3 className="font-semibold text-white mb-1">Circuit par circuit</h3>
      <ul className="space-y-1.5">
        {circuits.map((c, i) => (
          <li key={i} className="rounded border border-gray-600 px-2 py-1.5">
            <p className="flex justify-between gap-2">
              <span className="font-medium text-white">{c.name}</span>
              <span className="tabular-nums text-gray-400 whitespace-nowrap">
                {c.n_controls} p.{c.length_m != null && `, ${(c.length_m / 1000).toFixed(1).replace('.', ',')} km`}{c.climb_m != null && `, ${c.climb_m} m`}
              </span>
            </p>
            {c.fits.map((f) => <p key={f.category} className={gapText(f) ? 'text-amber-400' : 'text-gray-400'}>{fitText(f)}</p>)}
            {!c.ok && (
              <p className="text-amber-400">
                {c.n_problems} remarque{c.n_problems > 1 ? 's' : ''} sur ce circuit seul : ouvrez-le, puis « Vérifier ».
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}
