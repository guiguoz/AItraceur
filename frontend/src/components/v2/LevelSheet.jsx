/** Fiche d'un niveau : ses règles, et d'où vient chacune. */

import { documentUrl } from '../../services/apiV2.js'
import { COLORS, DISTANCE_KIND, distanceText, FORMATS, paramText } from '../../services/levels.js'

function Source({ citation, text }) {
  if (!citation) return <span className="text-gray-500">{text}</span>
  return (
    <>
      <a href={documentUrl(citation.url)} target="_blank" rel="noreferrer" className="text-blue-400 hover:underline">
        {citation.ref_fr}
      </a>
      <details className="inline-block align-top ml-2">
        <summary className="cursor-pointer text-gray-500 hover:text-gray-300">lire</summary>
        <p className="text-gray-300 italic">{citation.is_table ? citation.quote : `« ${citation.quote} »`}</p>
      </details>
    </>
  )
}

const LONG_VALUE = 20   // caractères : au-delà, la valeur passe sous le nom de la règle

function Row({ label, value, note, children }) {
  const short = value.length <= LONG_VALUE
  return (
    <li className="py-1.5 border-t border-gray-700">
      <div className={short ? 'flex justify-between gap-3' : ''}>
        <span className="text-gray-300">{label}</span>
        <span className={`text-white font-medium ${short ? 'text-right whitespace-nowrap' : 'block'}`}>{value}</span>
      </div>
      {note && <div className="text-gray-400">{note}</div>}
      <div className="text-[11px]">{children}</div>
    </li>
  )
}

/** @param {{ level: object }} props niveau renvoyé par GET /api/v2/levels */
export default function LevelSheet({ level }) {
  const format = FORMATS.find((f) => f.id === level.format).label.toLowerCase()
  const set = level.params.filter((p) => p.value !== null)
  const free = level.params.filter((p) => p.value === null && p.null_fr === 'sans limite')
  return (
    <details className="text-xs bg-gray-700/50 rounded-xl border border-gray-700 p-3">
      <summary className="cursor-pointer text-sm font-semibold text-gray-200">
        Règles du niveau {COLORS[level.color].label.toLowerCase()}, {format}
      </summary>
      <p className="text-gray-400 mt-1">Niveau {level.difficulty_fr}, règles {level.codes.join(', ')}.</p>
      <ul className="mt-2">
        <Row label="Longueur du circuit" value={distanceText(level)} note={DISTANCE_KIND[level.distance_kind]}>
          <Source citation={level.distance_source} />
        </Row>
        {set.map((p) => (
          <Row key={p.name} label={p.label_fr} value={paramText(p)}>
            <Source citation={p.citation} text={p.source_fr} />
          </Row>
        ))}
      </ul>
      {free.length > 0 && (
        <p className="pt-2 border-t border-gray-700 text-gray-400">
          Sans limite à ce niveau : {free.map((p) => p.label_fr.toLowerCase()).join(' ; ')}.
        </p>
      )}
    </details>
  )
}
