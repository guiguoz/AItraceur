/** Choix du niveau FFCO : le format d'abord, puis les couleurs qui existent dans ce format. */

import { COLORS, FORMATS, levelsOf } from '../../services/levels.js'

const LABEL = 'text-xs font-medium text-gray-400 uppercase tracking-wider block mb-2'
const button = (selected) => `py-2 px-2 rounded-lg text-sm font-medium transition-all border ${selected
  ? 'bg-blue-600 text-white border-blue-400' : 'bg-gray-700 text-gray-300 border-gray-600 hover:border-gray-500'}`

/**
 * @param {{
 *   levels: Array, format: string, color: string,
 *   onChange: (choice: { format: string, color: string }) => void,
 * }} props
 */
export default function LevelPicker({ levels, format, color, onChange }) {
  const choices = levelsOf(levels, format)

  function pickFormat(next) {
    const colors = levelsOf(levels, next).map((l) => l.color)
    // Vert n'existe pas en sprint : on prend le niveau le plus proche qui existe.
    const order = Object.keys(COLORS)
    const distance = (c) => Math.abs(order.indexOf(c) - order.indexOf(color))
    onChange({ format: next, color: [...colors].sort((a, b) => distance(a) - distance(b))[0] })
  }

  return (
    <>
      <div>
        <span className={LABEL}>Format</span>
        <div className="grid grid-cols-3 gap-2">
          {FORMATS.map((f) => (
            <button key={f.id} type="button" aria-pressed={f.id === format} onClick={() => pickFormat(f.id)}
              className={button(f.id === format)}>
              {f.label}
            </button>
          ))}
        </div>
      </div>
      <div>
        <span className={LABEL}>Couleur</span>
        <div className="grid grid-cols-3 gap-2">
          {choices.map((l) => (
            <button key={l.color} type="button" aria-pressed={l.color === color}
              onClick={() => onChange({ format, color: l.color })} className={button(l.color === color)}>
              <span className="inline-block w-3 h-3 mr-1.5 rounded-full border border-white/60 align-[-1px]"
                style={{ background: COLORS[l.color].hex }} />
              {COLORS[l.color].label}
              <span className="block text-[11px] font-normal opacity-80">{l.difficulty_fr}</span>
            </button>
          ))}
        </div>
      </div>
    </>
  )
}
