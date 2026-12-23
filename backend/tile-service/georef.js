/**
 * Pose l'image d'une carte OCAD sur le fond web.
 *
 * Leaflet étire une image sur un rectangle aligné nord-sud. Or les axes d'une carte suivent
 * ceux de sa projection (Lambert-93, tournés de 2 à 3° en Normandie) ou le nord magnétique :
 * sans rotation, le coin d'une carte de ville tombe à plus de 100 m de sa vraie place.
 */

const EARTH_RADIUS_M = 6378137
const RAD = Math.PI / 180

const toMercator = ([lng, lat]) => [
  EARTH_RADIUS_M * lng * RAD,
  EARTH_RADIUS_M * Math.log(Math.tan(Math.PI / 4 + (lat * RAD) / 2)),
]
const fromMercator = ([x, y]) => [
  x / EARTH_RADIUS_M / RAD,
  (2 * Math.atan(Math.exp(y / EARTH_RADIUS_M)) - Math.PI / 2) / RAD,
]

/**
 * @param {object} p
 * @param {number[]} p.extent       [xmin, ymin, xmax, ymax], projection de la carte (mètres)
 * @param {number} p.resolution     mètres de terrain par pixel
 * @param {function} p.toProjected  coordonnées OCAD → projection de la carte
 * @param {function} p.toMap        projection de la carte → coordonnées OCAD
 * @param {function} p.toLngLat     projection de la carte → [lng, lat]
 * @returns {{width: number, height: number, matrix: number[],
 *            bounds: {southWest: number[], northEast: number[]}}}
 *   `matrix` : coordonnées SVG de la carte (y vers le bas) → pixels, à la façon de SVG (a b c d e f)
 */
function placeOnWebMap({ extent, resolution, toProjected, toMap, toLngLat }) {
  const [xmin, ymin, xmax, ymax] = extent
  const project = c => toMercator(toLngLat(c))
  const corners = [[xmin, ymin], [xmax, ymin], [xmax, ymax], [xmin, ymax]].map(project)
  const west = Math.min(...corners.map(c => c[0]))
  const east = Math.max(...corners.map(c => c[0]))
  const south = Math.min(...corners.map(c => c[1]))
  const north = Math.max(...corners.map(c => c[1]))

  // Un mètre de terrain vaut plus d'un mètre de Mercator : on garde la résolution au sol.
  const diagonal = Math.hypot(corners[2][0] - corners[0][0], corners[2][1] - corners[0][1])
  const perPixel = (resolution * diagonal) / Math.hypot(xmax - xmin, ymax - ymin)

  // À l'échelle d'une carte, les deux projections ne diffèrent que d'une rotation et d'un
  // agrandissement : trois points suffisent, pris autour du centre.
  const pixel = c => {
    const [x, y] = project(toProjected(c))
    return [(x - west) / perPixel, (north - y) / perPixel]
  }
  const [cx, cy] = toMap([(xmin + xmax) / 2, (ymin + ymax) / 2])
  const step = 10000
  const [p0, px, py] = [[cx, cy], [cx + step, cy], [cx, cy - step]].map(pixel)
  const [a, b] = [(px[0] - p0[0]) / step, (px[1] - p0[1]) / step]
  const [c, d] = [(py[0] - p0[0]) / step, (py[1] - p0[1]) / step]
  // Le SVG d'ocad2geojson retourne l'axe y : le point (cx, cy) y est dessiné en (cx, -cy).
  const matrix = [a, b, c, d, p0[0] - a * cx + c * cy, p0[1] - b * cx + d * cy]

  const [swLng, swLat] = fromMercator([west, south])
  const [neLng, neLat] = fromMercator([east, north])
  return {
    width: Math.ceil((east - west) / perPixel),
    height: Math.ceil((north - south) / perPixel),
    matrix,
    bounds: { southWest: [swLat, swLng], northEast: [neLat, neLng] },
  }
}

/** Applique la position calculée au SVG d'ocad2tiles : dimensions, cadre et dessin ensemble. */
function applyPlacement(svg, { width, height, matrix }) {
  svg.setAttribute('width', String(width))
  svg.setAttribute('height', String(height))
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`)
  svg.getElementsByTagName('g')[0].setAttribute('transform', `matrix(${matrix.join(' ')})`)
}

module.exports = { placeOnWebMap, applyPlacement, toMercator }
