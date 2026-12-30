/** Export vers OCAD (étape 11.6) : un fichier de circuits, ou un projet OCAD rempli avec les définitions des postes. */

import { useState } from 'react'
import { exportCourses, exportProject } from '../../services/apiV2.js'
import {
  FIRST_CODE, LAST_CODE, MAX_PROJECT_BYTES, base64ToBytes, bytesToBase64, downloadFile, exportFileName, exportRequest, exportStops,
  parseFirstCode,
} from '../../services/courseExport.js'

const BUTTON = 'w-full rounded-lg border border-gray-600 bg-gray-800 px-4 py-2.5 text-sm font-medium text-gray-200 transition-colors hover:bg-gray-700'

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
  const ready = !state.busy && firstCode !== null && Boolean(exportStops(circuit))

  const run = async (make) => {
    setState({ busy: true })
    try {
      setState({ done: await make(), asked })
    } catch (e) {
      setState({ error: e.message })
    }
  }

  const toXml = () => run(async () => {
    const done = await exportCourses(request)
    const fileName = exportFileName(chosen)
    downloadFile(done.xml, fileName)
    return { ...done, fileName }
  })

  const toProject = (file) => run(async () => {
    if (file.size > MAX_PROJECT_BYTES) throw new Error('Ce fichier est trop gros pour un projet vide : est-ce la carte ?')
    const fileName = exportFileName(chosen, 'ocd')
    const project = bytesToBase64(new Uint8Array(await file.arrayBuffer()))
    const { project_base64, ...done } = await exportProject(request, project, fileName)
    downloadFile(base64ToBytes(project_base64), fileName, 'application/octet-stream')
    return { ...done, fileName, project: true }
  })

  return (
    <section aria-label="Export vers OCAD" className="mt-2 border-t border-gray-600 pt-3 text-xs text-gray-300">
      <h3 className="mb-2 text-sm font-medium text-gray-100">Exporter vers OCAD</h3>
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
      {mapId && (
        <>
          <label className={`${BUTTON} block text-center focus-within:ring-2 focus-within:ring-blue-400 ${ready ? 'cursor-pointer' : 'pointer-events-none opacity-50'}`}>
            Avec les définitions des postes…
            <input
              type="file" accept=".ocd" disabled={!ready} className="sr-only" aria-label="Projet OCAD vide"
              onChange={(e) => {
                const file = e.target.files[0]
                e.target.value = ''       // le même fichier doit pouvoir être choisi une deuxième fois
                if (file) toProject(file)
              }}
            />
          </label>
          <p className="mb-3 mt-1 text-gray-400">
            Choisissez un projet OCAD de mise en page de parcours, vide, avec cette carte en fond. L’application en rend une
            copie remplie ; votre projet ne change pas et peut resservir.
          </p>
        </>
      )}
      <button type="button" onClick={toXml} disabled={!ready} className={`${BUTTON} disabled:opacity-50`}>
        Sans les définitions (fichier XML)
      </button>
      {chosen.some((c) => c.mapIssue) && (
        <p className="mt-1 text-gray-400">La prise de carte et son cheminement ne sont pas dans le fichier : dessinez-les dans OCAD.</p>
      )}
      {state.busy && <p role="status" className="mt-1 text-gray-400">Préparation du fichier…</p>}
      {!exportStops(circuit) && <p className="mt-1 text-gray-400">Il faut un départ, au moins un poste et une arrivée.</p>}
      {state.error && <p role="alert" className="mt-2 text-red-400">{state.error}</p>}
      {state.done && state.asked === asked && <ExportDone done={state.done} />}
    </section>
  )
}

export function ExportDone({ done: { fileName, controls, project = false, warnings = [] } }) {
  return (
    <div className="mt-2" role="status">
      {project ? (
        <p>
          Projet « {fileName} » téléchargé : ouvrez-le dans OCAD. Rangez-le dans le même dossier que votre projet vide, pour
          qu’OCAD retrouve la carte.
        </p>
      ) : (
        <>
          <p>
            Fichier « {fileName} » téléchargé. Dans OCAD, ouvrez un projet de mise en page de parcours avec la même carte, puis
            importez ce fichier (IOF XML).
          </p>
          <p className="mt-1 text-gray-400">Ce fichier ne contient pas les définitions : elles sont à faire dans OCAD, d’après cette liste.</p>
        </>
      )}
      {warnings.map((w) => <p key={w} className="mt-1 text-amber-300">{w}</p>)}
      <table className="mt-2 w-full">
        <thead className="sr-only"><tr><th>Numéro</th><th>Élément</th></tr></thead>
        <tbody>
          {controls.map(({ code, label_fr, note_fr }) => (
            <tr key={code} className="border-t border-gray-700 align-top">
              <td className="py-0.5 pr-3 font-medium tabular-nums text-gray-100">{code}</td>
              <td className="py-0.5">
                {label_fr ?? 'aucun élément reconnu ici : définition à faire dans OCAD'}
                {note_fr && <span className="block text-amber-300">{note_fr}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
