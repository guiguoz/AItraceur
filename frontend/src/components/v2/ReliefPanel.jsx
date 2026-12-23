/** Relief de la carte : le traceur accepte le téléchargement une fois, l'ordinateur le garde. */

import { useEffect, useState } from 'react'
import { downloadRelief, getRelief } from '../../services/apiV2.js'

const POLL_MS = 1500

/**
 * @param {{
 *   mapId: string,
 *   revision: number,            change quand la lecture de la carte change
 *   onArrived: () => void,       le relief vient d'être téléchargé
 * }} props
 */
export default function ReliefPanel({ mapId, revision, onArrived }) {
  const [relief, setRelief] = useState(null)

  useEffect(() => {
    let current = true
    setRelief(null)
    getRelief(mapId)
      .then((r) => { if (current) setRelief(r) })
      .catch(() => {})          // carte pas encore lisible : le panneau de lecture le dit déjà
    return () => { current = false }
  }, [mapId, revision])

  useEffect(() => {
    if (relief?.status !== 'en_cours') return undefined
    const timer = setTimeout(() => {
      getRelief(mapId)
        .then((r) => {
          setRelief(r)
          if (r.status === 'pret') onArrived()
        })
        .catch((e) => setRelief({ ...relief, status: 'erreur', error: e.message }))
    }, POLL_MS)
    return () => clearTimeout(timer)
  }, [relief, mapId, onArrived])

  const download = () => downloadRelief(mapId)
    .then(setRelief)
    .catch((e) => setRelief({ ...relief, status: 'erreur', error: e.message }))

  return relief && <ReliefStatus relief={relief} onDownload={download} />
}

export function ReliefStatus({ relief, onDownload }) {
  const { status, tiles_total, tiles_present, size_mb, coverage, source_fr, error } = relief
  if (status === 'pret') {
    return (
      <p className="text-xs text-gray-400 mb-3">
        Relief : {source_fr}{coverage < 0.995 && `, sur ${Math.round(coverage * 100)} % de la carte`}.
      </p>
    )
  }
  if (status === 'hors_zone') {
    return <p className="text-xs text-gray-400 mb-3">Relief non disponible : l’IGN ne couvre que la France métropolitaine.</p>
  }
  if (status === 'mal_placee') {
    return (
      <p className="text-xs text-amber-400 mb-3">
        Relief non utilisé : les courbes de niveau de la carte ne correspondent pas au terrain à cet endroit. La carte est
        sans doute mal placée : vérifiez son géoréférencement dans OCAD.
      </p>
    )
  }
  if (status === 'en_cours') {
    return <p className="text-xs text-blue-400 mb-3">Téléchargement du relief : {tiles_present} km² sur {tiles_total}…</p>
  }
  return (
    <div className="text-xs mb-3 space-y-1">
      {error && <p role="alert" className="text-red-400">{error}</p>}
      <button onClick={onDownload} className="w-full px-3 py-2 rounded border border-gray-500 hover:bg-gray-600 text-gray-200">
        {error ? 'Réessayer' : 'Télécharger le relief de l’IGN'}
      </button>
      <p className="text-gray-400">
        Pour compter les montées dans les temps. Gratuit, environ {size_mb} Mo, une seule fois par carte. Seule la position
        de la carte est envoyée à l’IGN.
      </p>
    </div>
  )
}
