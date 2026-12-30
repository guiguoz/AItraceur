/** Prise de carte, cheminement balisé en tirets et rue fermée : les signes violets de l'ISSprOM (702, 707, 709). */

import { useEffect } from 'react'
import { useMap } from 'react-leaflet'
import L from 'leaflet'
import { barAngle } from '../../services/courses.js'

const PANE = 'mapIssuePane'
const PURPLE = '#9b2cae'
const latLng = ([lng, lat]) => [lat, lng]

/** `issue` : { lat, lng } ; `way` : { way, closed } du serveur, ou null tant qu'il n'a pas répondu. */
export default function MapIssueOverlay({ issue, way }) {
  const map = useMap()

  useEffect(() => {
    if (!issue) return undefined
    if (!map.getPane(PANE)) {
      const pane = map.createPane(PANE)
      pane.style.zIndex = 444            // sous les circuits
      pane.style.pointerEvents = 'none'
    }
    const common = { pane: PANE, interactive: false }
    const group = L.layerGroup().addTo(map)
    for (const ring of way?.closed ?? []) {
      L.polygon(ring.map(latLng), { ...common, color: PURPLE, weight: 1.5, fillColor: PURPLE, fillOpacity: 0.25 }).addTo(group)
    }
    if (way?.way.length) {
      const line = way.way.map(latLng)
      L.polyline(line, { ...common, color: '#fff', weight: 6, opacity: 0.8 }).addTo(group)
      L.polyline(line, { ...common, color: PURPLE, weight: 3, dashArray: '9 6', lineCap: 'butt' }).addTo(group)
    }
    L.marker([issue.lat, issue.lng], { ...common, icon: bar(barAngle(way?.way)) }).addTo(group)
    return () => { group.remove() }
  }, [map, issue, way])

  return null
}

const bar = (angle) => L.divIcon({
  className: '', iconSize: [28, 28], iconAnchor: [14, 14],
  html: `<svg width="28" height="28" viewBox="0 0 28 28"><g transform="rotate(${angle} 14 14)">`
    + '<line x1="2" y1="14" x2="26" y2="14" stroke="#fff" stroke-width="8"/>'
    + `<line x1="3" y1="14" x2="25" y2="14" stroke="${PURPLE}" stroke-width="5"/></g></svg>`,
})
