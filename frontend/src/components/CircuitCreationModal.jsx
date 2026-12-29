import { useState } from 'react'
import LevelPicker from './v2/LevelPicker'
import { ageWarning, circuitName, distanceText, findLevel, FORMATS, mapLimit } from '../services/levels'

const CATEGORIES = [
  '10', '12', '14', '16', '18', '20', '21', '21E',
  '35', '40', '45', '50', '55', '60', '65', '70', '75', '80',
]

/** Fenêtre « Nouveau circuit ». À monter à chaque ouverture : elle repart alors des valeurs de départ. */
export default function CircuitCreationModal({
  levels, ageLimits, levelsError, mapLevel = null, onClose, onCreateCircuit, competitionMode = false, existingCircuitCount = 0,
}) {
  const [{ format, color }, setChoice] = useState({ format: 'md', color: 'bleu' })
  const [sex, setSex] = useState('H')
  const [category, setCategory] = useState('')

  const limit = mapLimit(mapLevel, { format, color })
  const allowedColor = limit?.color ?? color        // la couleur du circuit, celle que la carte permet
  const circuit = { format, color: allowedColor, sex: category ? sex : null, category: category || null }
  const name = circuitName(circuit)
  const level = levels && findLevel(levels, format, allowedColor)
  const warning = ageWarning(ageLimits, category, allowedColor)

  return (
    <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-50 flex items-center justify-center p-4">
      <div className="bg-gray-800 border border-gray-700 rounded-2xl shadow-2xl w-full max-w-sm max-h-full overflow-y-auto">

        {/* Header */}
        <div className="flex items-center justify-between p-5 border-b border-gray-700">
          <h2 className="text-base font-semibold text-white">Nouveau circuit</h2>
          <button onClick={onClose} aria-label="Fermer" className="text-gray-400 hover:text-white transition-colors">
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        <div className="p-5 space-y-4">
          {/* Guide mode compétition */}
          {competitionMode && (
            <div className="rounded-lg bg-blue-900/40 border border-blue-700/50 px-3 py-2 text-xs text-blue-300">
              {existingCircuitCount === 0
                ? 'Le départ et l’arrivée de ce circuit serviront aux suivants.'
                : 'Le départ et l’arrivée du premier circuit sont repris. Pour un poste commun, cliquez sur un cercle gris avec l’outil « Poste ».'}
            </div>
          )}

          {!levels && (
            <p className={`text-sm ${levelsError ? 'text-red-400' : 'text-blue-400'}`}>
              {levelsError
                ? `Les niveaux FFCO n’ont pas pu être chargés : ${levelsError} Vérifiez que le serveur est lancé, puis rouvrez cette fenêtre.`
                : 'Chargement des niveaux FFCO…'}
            </p>
          )}

          {levels && (
            <>
              <LevelPicker levels={levels} format={format} color={color} onChange={setChoice} />

              <div>
                <label htmlFor="age-category" className="text-xs font-medium text-gray-400 uppercase tracking-wider block mb-2">
                  Catégorie d’âge (facultatif)
                </label>
                <div className="flex gap-2">
                  <select
                    id="age-category"
                    value={category}
                    onChange={e => setCategory(e.target.value)}
                    className="flex-1 bg-gray-700 border border-gray-600 text-white rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:border-blue-500"
                  >
                    <option value="">Aucune</option>
                    {CATEGORIES.map(cat => (
                      <option key={cat} value={cat}>{sex}{cat}</option>
                    ))}
                  </select>
                  {category && [['H', 'Homme'], ['D', 'Dame']].map(([s, label]) => (
                    <button
                      key={s}
                      type="button"
                      aria-pressed={sex === s}
                      onClick={() => setSex(s)}
                      className={`px-3 rounded-lg text-sm font-medium border ${
                        sex === s
                          ? 'bg-blue-600 text-white border-blue-500'
                          : 'bg-gray-700 text-gray-300 border-gray-600 hover:border-gray-500'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {[limit?.text, warning].filter(Boolean).map((text) => (
                <div key={text} role="alert" className="rounded-lg border border-amber-600/60 bg-amber-900/30 px-3 py-2 text-xs text-amber-200">
                  {text}
                </div>
              ))}

              {/* Résumé */}
              <div className="bg-blue-900/20 border border-blue-700/30 rounded-xl p-3 text-center">
                <p className="text-xl font-bold text-white tracking-wide">{name}</p>
                <p className="text-xs text-blue-400">
                  {FORMATS.find(f => f.id === format).label}, {distanceText(level)} ({level.distance_source.ref_fr})
                </p>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="flex gap-3 p-5 pt-0">
          <button
            onClick={onClose}
            className="flex-1 py-2.5 rounded-lg bg-gray-700 hover:bg-gray-600 text-gray-300 text-sm font-medium transition-colors"
          >
            Annuler
          </button>
          <button
            disabled={!levels}
            onClick={() => onCreateCircuit({ name, ...circuit })}
            className="flex-1 py-2.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold transition-colors disabled:opacity-50"
          >
            Créer
          </button>
        </div>
      </div>
    </div>
  )
}
