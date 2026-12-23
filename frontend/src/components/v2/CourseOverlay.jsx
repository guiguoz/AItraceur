/** Circuit proposé, en construction ou vérifié (étape 6.8) : postes, liaisons, itinéraires. */

import { useEffect } from 'react'
import { useMap } from 'react-leaflet'
import L from 'leaflet'

const PANE = 'coursePane'
const PURPLE = '#9b2cae'         // couleur des circuits, comme dans l'éditeur
const latLng = ([lng, lat]) => [lat, lng]

/** `shown` : { course, legIndex, options } ; `options` : jambes proposées au départ du dernier poste. */
export default function CourseOverlay({ shown }) {
  const map = useMap()

  useEffect(() => {
    if (!shown) return undefined
    if (!map.getPane(PANE)) {
      const pane = map.createPane(PANE)
      pane.style.zIndex = 445            // au-dessus de l'inspecteur de jambe
      pane.style.pointerEvents = 'none'
    }
    const common = { pane: PANE, interactive: false }
    const group = L.layerGroup().addTo(map)
    const { course, legIndex, options } = shown
    const path = (leg, style) => leg.route && L.polyline(leg.route.map(latLng), { ...common, ...style }).addTo(group)

    course.legs.forEach((leg, i) => {
      const bad = leg.ok === false
      path(leg, { color: bad ? '#dc2626' : '#2563eb', weight: 3, opacity: legIndex == null || options ? 0.6 : 0.25 })
      const ends = [course.controls[i], course.controls[i + 1]].map((c) => latLng(c.lnglat))
      L.polyline(ends, { ...common, color: PURPLE, weight: 2, opacity: 0.8 }).addTo(group)
    })
    if (options) {
      options.forEach((leg, i) => {
        path(leg, { color: '#f59e0b', weight: i === legIndex ? 6 : 3, opacity: i === legIndex ? 1 : 0.7 })
        L.marker(latLng(leg.to.lnglat), { ...common, icon: badge(i + 1, '#b45309') }).addTo(group)
      })
    } else if (legIndex != null && course.legs[legIndex]) {
      path(course.legs[legIndex], { color: '#fff', weight: 9, opacity: 0.9 })
      path(course.legs[legIndex], { color: '#2563eb', weight: 5, opacity: 1 })
    }
    const last = course.controls.length - 1
    course.controls.forEach(({ lnglat }, i) => {
      const circle = (radius) => L.circleMarker(latLng(lnglat), { ...common, radius, weight: 2.5, color: PURPLE, fill: false }).addTo(group)
      if (i === 0) L.marker(latLng(lnglat), { ...common, icon: TRIANGLE }).addTo(group)
      else if (i === last && !course.open) { circle(8); circle(12) } else {
        circle(11)
        L.marker(latLng(lnglat), { ...common, icon: number(i) }).addTo(group)
      }
    })
    return () => { group.remove() }
  }, [map, shown])

  return null
}

const TRIANGLE = L.divIcon({
  className: '', iconSize: [28, 28], iconAnchor: [14, 16],
  html: `<svg width="28" height="28" viewBox="0 0 28 28"><polygon points="14,2 26,24 2,24" fill="none" stroke="${PURPLE}" stroke-width="2.5"/></svg>`,
})

const number = (n) => L.divIcon({
  className: '', iconSize: [24, 18], iconAnchor: [-9, 20],
  html: `<div style="color:${PURPLE};font:bold 15px/18px sans-serif;text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 3px #fff">${n}</div>`,
})

const badge = (n, color) => L.divIcon({
  className: '', iconSize: [20, 20], iconAnchor: [10, 10],
  html: `<div style="width:20px;height:20px;border-radius:50%;background:${color};color:#fff;font:bold 12px/20px sans-serif;text-align:center">${n}</div>`,
})
