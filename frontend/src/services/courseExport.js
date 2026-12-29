/** Export des circuits vers OCAD (étape 11.6) : ce qui peut partir, et ce que l'on dit au traceur. */

export const FIRST_CODE = 31
export const LAST_CODE = 255
export const MAX_PROJECT_BYTES = 20_000_000      // comme le serveur ; un projet vide pèse un demi-mégaoctet

const POINTS = ['start', 'control', 'finish']

/** Départ, postes dans l'ordre, arrivée, en [lng, lat] ; null s'il manque le départ, un poste ou l'arrivée. */
export function exportStops(circuit) {
  const [starts, controls, finishes] = POINTS.map((type) => circuit.controls.filter((c) => c.type === type))
  if (!starts.length || !controls.length || !finishes.length) return null
  controls.sort((a, b) => a.order - b.order)
  return [starts[0], ...controls, finishes[0]].map(({ lng, lat }) => [lng, lat])
}

/** Deux circuits du même nom se confondraient dans OCAD : le deuxième devient « nom (2) ». */
function uniqueName(circuits, i) {
  const before = circuits.slice(0, i).filter((c) => c.name === circuits[i].name).length
  return before ? `${circuits[i].name} (${before + 1})` : circuits[i].name
}

/** Demande envoyée au serveur : les circuits complets seulement, null s'il n'y en a pas. */
export function exportRequest(circuits, { mapId = null, firstCode = FIRST_CODE } = {}) {
  const complete = circuits.filter(exportStops)
  if (!complete.length) return null
  return {
    map_id: mapId,
    first_code: firstCode,
    format: complete[0].format ?? 'md',
    courses: complete.map((c, i) => ({ name: uniqueName(complete, i), stops: exportStops(c) })),
  }
}

/** « 101 » → 101 ; un numéro que le règlement refuse → null. */
export function parseFirstCode(text) {
  const n = /^\d{2,3}$/.test(text.trim()) ? Number(text) : NaN
  return n >= FIRST_CODE && n <= LAST_CODE ? n : null
}

/** Nom de fichier accepté par Windows. */
export function exportFileName(circuits, extension = 'xml') {
  const name = circuits.length === 1 ? circuits[0].name : `${circuits.length} circuits`
  return `${name.replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ').trim() || 'circuit'}.${extension}`
}

/** `data` : texte ou octets. */
export function downloadFile(data, fileName, type = 'application/xml') {
  const url = URL.createObjectURL(new Blob([data], { type }))
  const link = Object.assign(document.createElement('a'), { href: url, download: fileName })
  link.click()
  URL.revokeObjectURL(url)
}

export function bytesToBase64(bytes) {
  let text = ''
  // Par morceaux : `fromCharCode` n'accepte pas des centaines de milliers d'arguments.
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return btoa(text)
}

export function base64ToBytes(text) {
  return Uint8Array.from(atob(text), (c) => c.charCodeAt(0))
}
