/** Itinéraires de la jambe inspectée (étape 5.7) : couleur selon la ligne suivie, le plus rapide en trait plein. */

import { useEffect } from 'react'
import { useMap } from 'react-leaflet'
import L from 'leaflet'
import { pointAlong, SEGMENTS } from '../../services/legs.js'

const PANE = 'legPane'
const latLng = ([lng, lat]) => [lat, lng]

export default function LegOverlay({ points, leg }) {
  const map = useMap()

  useEffect(() => {
    if (!points.length) return undefined
    if (!map.getPane(PANE)) {
      const pane = map.createPane(PANE)
      pane.style.zIndex = 440            // au-dessus des calques du terrain
      pane.style.pointerEvents = 'none'
    }
    const common = { pane: PANE, interactive: false }
    const group = L.layerGroup().addTo(map)
    const routes = (leg?.routes ?? []).map((route, i) => ({ ...route, rank: i + 1 }))
    for (const { segments, rank } of routes.reverse()) {     // le plus rapide par-dessus
      const line = { ...common, dashArray: rank > 1 ? '8 7' : null, lineCap: 'butt' }
      const whole = segments.flatMap((s) => s.coords).map(latLng)
      L.polyline(whole, { ...common, color: '#fff', weight: 8, opacity: 0.85 }).addTo(group)
      for (const { kind, coords } of segments) {
        L.polyline(coords.map(latLng), { ...line, color: SEGMENTS[kind].color, weight: 4 }).addTo(group)
      }
      // Les itinéraires se rejoignent aux deux bouts : chaque numéro est à une place différente.
      const at = latLng(pointAlong(segments.flatMap((s) => s.coords), 0.3 + 0.1 * rank))
      L.marker(at, { ...common, icon: badge(rank) }).addTo(group)
    }
    const ends = leg ? [leg.a, leg.b] : points
    ends.forEach((p, i) => L.circleMarker(latLng(p), {
      ...common, radius: 7, weight: 3, color: i ? '#dc2626' : '#16a34a', fillColor: '#fff', fillOpacity: 0.9,
    }).addTo(group))
    return () => { group.remove() }
  }, [map, points, leg])

  return null
}

const badge = (rank) => L.divIcon({
  className: '', iconSize: [18, 18], iconAnchor: [9, 9],
  html: `<div style="width:18px;height:18px;border-radius:50%;background:#111827;color:#fff;font:bold 11px/18px sans-serif;text-align:center">${rank}</div>`,
})
