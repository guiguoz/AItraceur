/** Export vers OCAD (étape 11.6) : un fichier avec les circuits, et le numéro de chaque poste. */

import { useState } from 'react'
import { exportCourses } from '../../services/apiV2.js'
import {
  FIRST_CODE, LAST_CODE, downloadText, exportFileName, exportRequest, exportStops, parseFirstCode,
} from '../../services/courseExport.js'

export default function ExportPanel({ mapId, circuit, circuits }) {
  const [all, setAll] = useState(true)
  const [first, setFirst] = useState(String(FIRST_CODE))
  const [state, setState] = useState({})      // { busy } | { error } | { done, asked } : `asked` est la demande servie

  const others = circuits.filter((c) => c.id !== circuit.id && exportStops(c))
  // Dans l'ordre de la liste, quel que soit le circuit affiché : les numéros ne changent pas d'un export à l'autre.
  const chosen = circuits.filter((c) => exportStops(c) && (all || c.id === circuit.id))
  const firstCode = parseFirstCode(first)
  const request = exportRequest(chosen, { mapId, firstCode })
  const asked = JSON.stringify(request)

  const run = async () => {
    setState({ busy: true })
    try {
      const done = await exportCourses(request)
      const fileName = exportFileName(chosen)
      downloadText(done.xml, fileName)
      setState({ done: { ...done, fileName }, asked })
    } catch (e) {
      setState({ error: e.message })
    }
  }

  return (
    <section aria-label="Export vers OCAD" className="mt-2 border-t border-gray-600 pt-3 text-xs text-gray-300">
      <div className="mb-2 flex items-center justify-between gap-2">
        <label htmlFor="export-first-code">Premier numéro de poste</label>
        <input
          id="export-first-code" inputMode="numeric" value={first} onChange={(e) => setFirst(e.target.value)}
          aria-invalid={firstCode === null}
          className="w-14 rounded border border-gray-600 bg-gray-900 px-2 py-1 text-right text-gray-100"
        />
      </div>
      {firstCode === null && (
        <p role="alert" className="mb-2 text-amber-300">Le numéro d’un poste va de {FIRST_CODE} à {LAST_CODE} (règlement FFCO).</p>
      )}
      {others.length > 0 && (
        <label className="mb-2 flex items-start gap-2">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} className="mt-0.5" />
          <span>Avec mes autres circuits ({others.map((c) => c.name).join(', ')}) : un poste commun garde le même numéro.</span>
        </label>
      )}
      <button
        type="button" onClick={run} disabled={state.busy || firstCode === null || !exportStops(circuit)}
        className="w-full rounded-lg border border-gray-600 bg-gray-800 px-4 py-2.5 text-sm font-medium text-gray-200 transition-colors hover:bg-gray-700 disabled:opacity-50"
      >
        {state.busy ? 'Préparation du fichier…' : 'Exporter vers OCAD'}
      </button>
      {!exportStops(circuit) && <p className="mt-1 text-gray-400">Il faut un départ, au moins un poste et une arrivée.</p>}
      {state.error && <p role="alert" className="mt-2 text-red-400">{state.error}</p>}
      {state.done && state.asked === asked && <ExportDone done={state.done} />}
    </section>
  )
}

export function ExportDone({ done: { fileName, controls } }) {
  return (
    <div className="mt-2" role="status">
      <p>
        Fichier « {fileName} » téléchargé. Dans OCAD, ouvrez un projet de mise en page de parcours avec la même carte, puis
        importez ce fichier (IOF XML).
      </p>
      <p className="mt-1 text-gray-400">Ce fichier ne contient pas les définitions : elles sont à faire dans OCAD, d’après cette liste.</p>
      <table className="mt-2 w-full">
        <thead className="sr-only"><tr><th>Numéro</th><th>Élément</th></tr></thead>
        <tbody>
          {controls.map(({ code, label_fr }) => (
            <tr key={code} className="border-t border-gray-700">
              <td className="py-0.5 pr-3 font-medium tabular-nums text-gray-100">{code}</td>
              <td className="py-0.5">{label_fr ?? 'aucun élément reconnu ici'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
