/** Lien vers la page du règlement qu'une remarque cite ; rien si la règle ne vient pas d'un texte. */

import { documentUrl } from '../../services/apiV2.js'

/** @param {{ url?: string|null, children?: import('react').ReactNode }} props */
export default function RulePage({ url, children = 'lire la page' }) {
  if (!url) return null
  return <a href={documentUrl(url)} target="_blank" rel="noreferrer" className="text-blue-400 hover:underline">{children}</a>
}
