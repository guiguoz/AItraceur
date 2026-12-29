/** Une jambe proposée ou vérifiée : mesures, raisons de son intérêt, problèmes (étape 6.8). */

import { interestText, legTexts } from '../../services/courses.js'
import RulePage from './RulePage.jsx'

/**
 * @param {{
 *   title: string,
 *   leg: object,                     jambe du serveur ; `ok`, `problems_fr` et `problem_urls` après une vérification
 *   selected?: boolean,
 *   onSelect?: () => void,           clic sur la jambe
 *   marked?: boolean,                liaison balisée vers l'arrivée : pas d'intérêt à donner
 *   children?: import('react').ReactNode,
 * }} props
 */
export default function LegCard({ title, leg, selected = false, onSelect, marked = false, children }) {
  const bad = leg.ok === false
  const interest = !marked && !bad && leg.interest != null ? interestText(leg.interest) : null
  const reasons = marked ? [] : (leg.reasons_fr ?? []).filter((text) => text !== interest)
  return (
    <li className={`p-2 rounded border ${bad ? 'border-red-500' : selected ? 'border-blue-400 bg-blue-900/30' : 'border-gray-600'}`}>
      <button type="button" onClick={onSelect} aria-pressed={selected} className="w-full text-left">
        <span className="font-semibold">{title}</span>
        {interest && <span className="text-gray-400"> · {interest}</span>}
        {leg.route && <span className="block text-gray-300">{legTexts(leg).join(' · ')}</span>}
        {marked && <span className="block text-gray-400">Itinéraire balisé jusqu’à l’arrivée</span>}
        {reasons.map((text) => <span key={text} className="block text-gray-400">{text}</span>)}
      </button>
      {(leg.problems_fr ?? []).map((text, i) => (
        <span key={text} className="block text-red-300">{text} <RulePage url={leg.problem_urls?.[i]} /></span>
      ))}
      {children}
    </li>
  )
}
