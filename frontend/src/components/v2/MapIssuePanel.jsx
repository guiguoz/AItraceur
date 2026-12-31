/** Prise de carte à part du départ : cheminement à baliser, sa longueur, et la rue fermée pendant la course au choix. */

import { useEffect, useState } from 'react'
import { getMapIssueWay } from '../../services/apiV2.js'
import { issueRequest, issueTexts } from '../../services/courses.js'
import RulePage from './RulePage.jsx'

/**
 * @param {{
 *   mapId: string, revision: string, circuit: object,
 *   used: boolean,                              le générateur ouvert en tient compte (le nouveau seulement)
 *   onChange: (issue: object|null) => void,     { lat, lng, close }, ou null pour la retirer
 *   onWay: (way: object|null) => void,          cheminement et rue fermée à dessiner
 * }} props
 */
export default function MapIssuePanel({ mapId, revision, circuit, used, onChange, onWay }) {
  const asked = JSON.stringify([mapId, revision, issueRequest(circuit)])
  const [answer, setAnswer] = useState({})       // { asked, found } ou { asked, error } : `asked` est la demande servie

  useEffect(() => {
    onWay(null)
    const [id, , body] = JSON.parse(asked)
    if (!body) return undefined
    let current = true
    getMapIssueWay(id, body)
      .then((found) => { if (current) { setAnswer({ asked, found }); onWay(found) } })
      .catch((e) => { if (current) setAnswer({ asked, error: e.message }) })
    return () => { current = false }
  }, [asked, onWay])
  useEffect(() => () => onWay(null), [onWay])

  const { mapIssue } = circuit
  if (!mapIssue) return null
  return (
    <IssueSummary
      {...(answer.asked === asked ? answer : {})} waiting={issueRequest(circuit) !== null} close={mapIssue.close} used={used}
      onClose={(close) => onChange({ ...mapIssue, close })} onRemove={() => onChange(null)}
    />
  )
}

export function IssueSummary({ found, error, waiting, close, used, onClose, onRemove }) {
  return (
    <section aria-label="Prise de carte" className="mt-3 space-y-2 border-t border-gray-600 pt-3 text-xs text-gray-200">
      <div className="flex justify-between gap-2">
        <h3 className="font-semibold">Prise de carte</h3>
        <button onClick={onRemove} className="text-blue-300 underline">Retirer</button>
      </div>
      {!waiting && <p className="text-gray-400">Placez le départ pour voir le cheminement.</p>}
      {waiting && !found && !error && <p role="status" className="text-blue-400">Recherche du cheminement…</p>}
      {error && <p role="alert" className="text-red-400">{error}</p>}
      {found && issueTexts(found).map((text) => <p key={text}>{text}</p>)}
      {found?.way_m > 0 && <p className="text-gray-400">{found.source_fr} <RulePage url={found.source_url} /></p>}
      <label className="flex items-start gap-2">
        <input type="checkbox" checked={close} onChange={(e) => onClose(e.target.checked)} className="mt-0.5" />
        <span>Fermer cette rue pendant la course : aucun itinéraire n’y passe.</span>
      </label>
      {!used && <p className="text-amber-400">L’ancien générateur n’en tient pas compte.</p>}
    </section>
  )
}
