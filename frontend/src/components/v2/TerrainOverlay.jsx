/**
 * Calques du terrain et emplacements de poste sur la carte (étape 3.8).
 *
 * Dessin sur un canevas transparent aux clics : une carte de ville a plus de 30 000
 * emplacements, et le tracé du circuit en dessous doit rester cliquable.
 */

import { useEffect } from 'react'
import { useMap } from 'react-leaflet'
import L from 'leaflet'
import { siteTooltip } from '../../services/terrainLabels.js'
import { nearestSite, visibleSites } from '../../services/siteDisplay.js'

const PANE = 'terrainPane'
const HOVER_PX = 10

const Cross = L.CircleMarker.extend({
  _updatePath() {
    const ctx = this._renderer._ctx
    if (!this._renderer._drawing || this._empty()) return
    const { x, y } = this._point
    const r = this._radius
    ctx.beginPath()
    ctx.moveTo(x - r, y - r); ctx.lineTo(x + r, y + r)
    ctx.moveTo(x - r, y + r); ctx.lineTo(x + r, y - r)
    ctx.lineWidth = this.options.weight
    ctx.strokeStyle = this.options.color
    ctx.stroke()
  },
})

export default function TerrainOverlay({ layers, sites }) {
  const map = useMap()

  // Zones
  useEffect(() => {
    if (!layers.length) return undefined
    const group = L.layerGroup(layers.map(({ geojson, color }) => L.geoJSON(geojson, {
      pane: ensurePane(map), renderer: rendererOf(map), interactive: false,
      style: { color, weight: 1, fillColor: color, fillOpacity: 0.35 },
    }))).addTo(map)
    return () => { group.remove() }
  }, [map, layers])

  // Emplacements visibles à l'écran, redessinés à chaque déplacement
  useEffect(() => {
    if (!sites) return undefined
    const group = L.layerGroup().addTo(map)
    const tooltip = L.tooltip({ direction: 'top', offset: [0, -6] })
    const hint = L.control({ position: 'topright' })
    hint.onAdd = () => {
      const div = L.DomUtil.create('div')
      div.style.cssText = 'background:#fff;color:#222;padding:4px 8px;border-radius:4px;font-size:12px'
      div.textContent = 'Zoomez pour voir tous les emplacements'
      return div
    }
    let visible = []

    const draw = () => {
      group.clearLayers()
      tooltip.remove()
      const b = map.getBounds()
      const { shown, complete } = visibleSites(sites, {
        west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth(),
      })
      visible = shown
      const common = { pane: ensurePane(map), renderer: rendererOf(map), interactive: false, weight: 2 }
      for (const s of shown) {
        const at = [s.lnglat[1], s.lnglat[0]]
        group.addLayer(s.rejected
          ? new Cross(at, { ...common, radius: 4, color: '#6b7280' })
          : L.circleMarker(at, { ...common, radius: complete ? 5 : 2, color: '#16a34a', fill: false }))
      }
      if (complete) hint.remove()
      else hint.addTo(map)
    }

    const hover = (e) => {
      const site = nearestSite(visible, e.containerPoint, HOVER_PX,
        (s) => map.latLngToContainerPoint([s.lnglat[1], s.lnglat[0]]))
      if (!site) { tooltip.remove(); return }
      const text = document.createElement('span')
      text.textContent = siteTooltip(site)
      tooltip.setLatLng([site.lnglat[1], site.lnglat[0]]).setContent(text).addTo(map)
    }

    draw()
    map.on('moveend', draw)
    map.on('mousemove', hover)
    return () => {
      map.off('moveend', draw)
      map.off('mousemove', hover)
      group.remove(); tooltip.remove(); hint.remove()
    }
  }, [map, sites])

  return null
}

function ensurePane(map) {
  if (!map.getPane(PANE)) {
    const pane = map.createPane(PANE)
    pane.style.zIndex = 430            // au-dessus de l'image de la carte, sous les postes
    pane.style.pointerEvents = 'none'
  }
  return PANE
}

function rendererOf(map) {
  map._terrainRenderer ??= L.canvas({ pane: ensurePane(map) })
  return map._terrainRenderer
}
