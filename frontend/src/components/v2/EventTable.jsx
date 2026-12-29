/** Tableau de l'événement (étape 12.1) : ses circuits, leurs catégories, et si elles peuvent courir ensemble. */

import { useEffect, useState } from 'react'
import { fitCategories, getEventTemplates } from '../../services/apiV2.js'
import { categoriesOf, circuitsFrom, gapText, parseCategories, recategorized } from '../../services/event.js'
import { COLORS, FORMATS, levelsOf } from '../../services/levels.js'
import RulePage from './RulePage.jsx'

const FIELD = 'bg-gray-700 border border-gray-600 rounded px-2 py-1 text-white focus:outline-none focus:border-blue-400'

/**
 * @param {{
 *   circuits: Array, levels: Array|null,
 *   onChange: (circuits: Array) => void,
 *   onTemplate: (added: Array, colorEvent: boolean) => void,
 *   onOpen: (id: string) => void, onClose: () => void,
 * }} props
 */
export default function EventTable({ circuits, levels, onChange, onTemplate, onOpen, onClose }) {
  const [templates, setTemplates] = useState([])
  const [fits, setFits] = useState({ asked: '', rows: [] })
  const [error, setError] = useState(null)
  const rows = circuits.map((c) => ({ format: c.format, categories: categoriesOf(c) }))
  const asked = JSON.stringify(rows)

  useEffect(() => {
    let current = true
    getEventTemplates().then((t) => current && setTemplates(t)).catch((e) => current && setError(e.message))
    return () => { current = false }
  }, [])
  useEffect(() => {
    let current = true
    fitCategories(JSON.parse(asked)).then((r) => current && setFits({ asked, rows: r })).catch((e) => current && setError(e.message))
    return () => { current = false }
  }, [asked])

  const change = (id, next) => onChange(circuits.map((c) => (c.id === id ? { ...c, ...next(c) } : c)))

  return (
    <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Tableau de l’événement">
      <div className="bg-gray-800 border border-gray-700 rounded-xl shadow-2xl w-full max-w-4xl max-h-full flex flex-col text-sm text-gray-200">
        <div className="flex items-center justify-between p-4 border-b border-gray-700">
          <h2 className="text-base font-semibold text-white">Tableau de l’événement</h2>
          <button onClick={onClose} className="px-3 py-1.5 rounded bg-gray-700 hover:bg-gray-600">Fermer</button>
        </div>
        <div className="overflow-y-auto p-4 space-y-5">
          {error && <p role="alert" className="text-red-400">{error}</p>}
          {circuits.length > 0 && (
            <CircuitRows circuits={circuits} levels={levels} fits={fits.asked === asked ? fits.rows : []}
              onChange={change} onDelete={(id) => onChange(circuits.filter((c) => c.id !== id))} onOpen={onOpen} />
          )}
          <TemplatePicker templates={templates} started={circuits.length > 0}
            onAdd={(template, chosen) => onTemplate(circuitsFrom(template, chosen, circuits), template.color_event)} />
        </div>
      </div>
    </div>
  )
}

export function CircuitRows({ circuits, levels, fits, onChange, onDelete, onOpen }) {
  return (
    <table className="w-full">
      <thead>
        <tr className="text-left text-xs text-gray-400">
          {['Nom', 'Format', 'Couleur', 'Catégories', 'Temps des vainqueurs', 'Postes'].map((t) => <th key={t} className="font-medium pb-2 pr-3">{t}</th>)}
          <th><span className="sr-only">Actions</span></th>
        </tr>
      </thead>
      <tbody>
        {circuits.map((c, i) => (
          <tr key={c.id} className="border-t border-gray-700 align-top">
            <td className="py-2 pr-3">
              <input aria-label={`Nom du circuit ${i + 1}`} value={c.name} className={`${FIELD} w-44`}
                onChange={(e) => onChange(c.id, () => ({ name: e.target.value }))} />
            </td>
            <td className="py-3 pr-3 text-gray-400">{FORMATS.find((f) => f.id === c.format)?.short ?? c.format}</td>
            <td className="py-2 pr-3">
              <select aria-label={`Couleur de ${c.name}`} value={c.color} className={FIELD}
                onChange={(e) => onChange(c.id, () => ({ color: e.target.value }))}>
                {(levels ? levelsOf(levels, c.format).map((l) => l.color) : [c.color]).map((color) => (
                  <option key={color} value={color}>{COLORS[color].label}</option>
                ))}
              </select>
            </td>
            <td className="py-2 pr-3">
              <Categories key={categoriesOf(c).join()} name={c.name} categories={categoriesOf(c)}
                onChange={(categories) => onChange(c.id, (old) => recategorized(old, categories))} />
            </td>
            <td className="py-3 pr-3 text-xs"><Fit fit={fits[i]} color={c.color} /></td>
            <td className="py-3 pr-3 tabular-nums">{c.controls.filter((x) => x.type === 'control').length}</td>
            <td className="py-2 whitespace-nowrap text-right">
              <button onClick={() => onOpen(c.id)} aria-label={`Ouvrir ${c.name}`} className="px-2 py-1 rounded bg-blue-600 hover:bg-blue-500 text-white">Ouvrir</button>
              <DeleteButton circuit={c} onDelete={() => onDelete(c.id)} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** Un circuit déjà tracé ne part pas d'un seul clic. */
function DeleteButton({ circuit, onDelete }) {
  const [sure, setSure] = useState(false)
  const traced = circuit.controls.some((c) => c.type === 'control')
  return (
    <button onClick={() => (traced && !sure ? setSure(true) : onDelete())} onBlur={() => setSure(false)}
      aria-label={`${sure ? 'Confirmer la suppression de' : 'Supprimer'} ${circuit.name}`}
      className={`ml-2 px-2 py-1 rounded ${sure ? 'bg-red-600 text-white' : 'text-gray-400 hover:text-white'}`}>
      {sure ? 'Supprimer vraiment' : 'Supprimer'}
    </button>
  )
}

function Categories({ name, categories, onChange }) {
  const [text, setText] = useState(categories.join(' '))
  const parsed = parseCategories(text)
  const commit = () => { if (parsed && parsed.join() !== categories.join()) onChange(parsed) }
  return (
    <>
      <input aria-label={`Catégories de ${name}`} value={text} placeholder="H60 H65" aria-invalid={parsed === null} className={`${FIELD} w-40`}
        onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === 'Enter') commit() }} />
      {parsed === null && <p role="alert" className="text-xs text-amber-400 mt-1">Écrivez par exemple « H60 D60 ».</p>}
    </>
  )
}

export function Fit({ fit, color }) {
  if (!fit?.fits.length) return null
  const gaps = fit.fits.map(gapText).filter(Boolean)
  const label = (c) => COLORS[c].label.toLowerCase()
  return (
    <>
      {fit.colors.length > 1 && <p className="text-amber-400">Niveaux différents : {fit.colors.map(label).join(' et ')}.</p>}
      {fit.colors.length === 1 && fit.colors[0] !== color && <p className="text-amber-400">Le règlement demande {label(fit.colors[0])}.</p>}
      {gaps.length > 0
        ? <div className="text-amber-400">Au mieux, en les réunissant :<ul>{gaps.map((g) => <li key={g}>{g}</li>)}</ul></div>
        : <p className="text-gray-400">{timesText(fit.fits)}</p>}
    </>
  )
}

/** Ce que le règlement demande, une seule fois si c'est le même temps pour toutes. */
function timesText(fits) {
  const times = [...new Set(fits.map((f) => f.asked_min && [...new Set(f.asked_min)].join(' à ')))]
  if (times.includes(null)) return 'Le règlement ne donne pas tous les temps.'
  return `${times.join(' et ')} min${fits.length > 1 ? ', compatibles' : ''}`
}

export function TemplatePicker({ templates, started, onAdd }) {
  const [id, setId] = useState('')
  const [removed, setRemoved] = useState([])
  const template = templates.find((t) => t.id === id)
  const chosen = template?.circuits.filter((c) => !removed.includes(c.name)) ?? []
  const toggle = (name) => setRemoved(removed.includes(name) ? removed.filter((n) => n !== name) : [...removed, name])
  return (
    <section className="space-y-3">
      <label className="flex items-center gap-2">
        {started ? 'Ajouter les circuits d’un modèle' : 'Partir d’un modèle'}
        <select value={id} onChange={(e) => { setId(e.target.value); setRemoved([]) }} className={FIELD}>
          <option value="">Choisir…</option>
          {templates.map((t) => <option key={t.id} value={t.id}>{t.label_fr}</option>)}
        </select>
      </label>
      {template && (
        <>
          <p className="text-xs text-gray-400">
            {template.source_fr} <RulePage url={template.source_url} />. Décochez les circuits dont vous n’avez pas besoin.{' '}
            <button className="text-blue-400 hover:underline"
              onClick={() => setRemoved(chosen.length ? template.circuits.map((c) => c.name) : [])}>
              {chosen.length ? 'Tout décocher' : 'Tout cocher'}
            </button>
          </p>
          <ul className="grid grid-cols-2 sm:grid-cols-3 gap-x-4 gap-y-1">
            {template.circuits.map((c) => (
              <li key={c.name}>
                <label className="flex items-baseline gap-2">
                  <input type="checkbox" checked={!removed.includes(c.name)} onChange={() => toggle(c.name)} />
                  <span className="w-2.5 h-2.5 rounded-full border border-gray-500 shrink-0" style={{ background: COLORS[c.color].hex }} />
                  <span><span className="font-medium text-white">{c.name}</span> {c.categories.join(', ')}{c.outside && ' (hors championnat)'}</span>
                </label>
              </li>
            ))}
          </ul>
          <button disabled={!chosen.length} onClick={() => { onAdd(template, chosen); setId('') }}
            className="px-3 py-2 rounded bg-blue-600 hover:bg-blue-500 text-white font-medium disabled:opacity-50">
            Créer {chosen.length} circuit{chosen.length > 1 ? 's' : ''}
          </button>
        </>
      )}
    </section>
  )
}
