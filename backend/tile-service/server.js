const express = require('express')
const cors = require('cors')
const multer = require('multer')
const path = require('path')
const fs = require('fs')
const { readOcad } = require('ocad2geojson')
const OcadTiler = require('ocad-tiler')
const { renderSvg } = require('ocad2tiles')
const { XMLSerializer } = require('xmldom')
const sharp = require('sharp')
const { chooseResolution } = require('./resolution')
const { dropUndrawable } = require('./drawable')
const { placeOnWebMap, applyPlacement } = require('./georef')
const proj4 = require('proj4')

// Kûti : EPSG:3301 (Estonie) — proj4 ne connaît que les zones UTM WGS84
proj4.defs('EPSG:3301', '+proj=lcc +lat_0=57.5175539305556 +lon_0=24 +lat_1=59.3333333333333 +lat_2=58 +x_0=500000 +y_0=6375000 +ellps=GRS80 +units=m +no_defs +type=crs')

// Lambert-93
proj4.defs('EPSG:2154', '+proj=lcc +lat_0=46.5 +lon_0=3 +lat_1=49 +lat_2=44 +x_0=700000 +y_0=6600000 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs +type=crs')

const app = express()
app.use(cors())

const UPLOAD_DIR = path.join(__dirname, 'uploads')
const RENDER_DIR = path.join(__dirname, 'renders')
fs.mkdirSync(UPLOAD_DIR, { recursive: true })
fs.mkdirSync(RENDER_DIR, { recursive: true })

const upload = multer({ dest: UPLOAD_DIR })

app.post('/upload', upload.single('file'), async (req, res) => {
  try {
    const mapId = path.parse(req.file.filename).name
    const inputPath = req.file.path

    // Rename to .ocd (multer strips extension)
    const ocdPath = inputPath + '.ocd'
    fs.renameSync(inputPath, ocdPath)

    console.log(`[render] Reading OCAD file ${mapId}...`)
    const ocadFile = await readOcad(ocdPath)
    const dropped = dropUndrawable(ocadFile)
    if (dropped > 0) console.warn(`[render] ${dropped} objet(s) ignoré(s) : symbole d'un autre type`)
    const tiler = new OcadTiler(ocadFile)
    const crs = ocadFile.getCrs()

    console.log(`[render] CRS:`, crs)
    console.log(`[render] Bounds (native):`, tiler.bounds)

    // Render full map as single PNG
    const outputPath = path.join(RENDER_DIR, `${mapId}.png`)
    const extent = tiler.bounds

    // Adaptive resolution — voir resolution.js pour la formule.
    const extentW = extent[2] - extent[0]
    const extentH = extent[3] - extent[1]
    const RESOLUTION = chooseResolution(extentW, extentH)
    console.log(`[render] Extent ${Math.round(extentW)}×${Math.round(extentH)}m → resolution ${RESOLUTION}m/px`)

    // Use renderSvg directly (not render()) to avoid an oversized intermediate raster.
    // render() internally uses svgResolution = min(R, scale/15000) which at scale 1:5000
    // gives 0.333 m/px → ~300Mpx SVG, exceeding Sharp's pixel limit.
    const svg = renderSvg(tiler, extent, RESOLUTION, { fill: 'white', applyGrivation: true })
    const toLngLat = lngLatConverter(extent, crs)
    let boundsWgs84
    if (toLngLat) {
      const placed = placeOnWebMap({
        extent, resolution: RESOLUTION, toLngLat,
        toProjected: c => crs.toProjectedCoord(c), toMap: c => crs.toMapCoord(c),
      })
      applyPlacement(svg, placed)
      boundsWgs84 = placed.bounds
    } else {
      console.warn('[render] Unknown CRS, returning native bounds as-is')
      boundsWgs84 = { southWest: [extent[1], extent[0]], northEast: [extent[3], extent[2]] }
    }
    console.log(`[render] Bounds (WGS84):`, boundsWgs84)
    const xml = new XMLSerializer().serializeToString(svg)
    await sharp(Buffer.from(xml)).png().toFile(outputPath)
    console.log(`[render] Image saved: ${outputPath}`)

    res.json({
      mapId,
      imageUrl: `/renders/${mapId}.png`,
      bounds: boundsWgs84,
      nativeBounds: extent,
      crs: crs,
      status: 'ok',
    })
  } catch (err) {
    console.error('[render] Error:', err)
    res.status(500).json({ error: err.message })
  }
})

// Serve rendered images
app.use('/renders', express.static(RENDER_DIR, {
  maxAge: '1d',
  immutable: true,
}))

app.get('/health', (req, res) => res.json({ status: 'ok' }))

/** Conversion projection de la carte → [lng, lat] ; null si la projection est inconnue. */
function lngLatConverter(extent, crs) {
  let source = crs && crs.code ? `EPSG:${crs.code}` : null

  // Sans code, des coordonnées qui ressemblent à du Lambert-93 en sont.
  if (!source) {
    const x = (extent[0] + extent[2]) / 2
    const y = (extent[1] + extent[3]) / 2
    if (x > 100000 && x < 1300000 && y > 6000000 && y < 7200000) source = 'EPSG:2154'
  }
  if (!source) return null
  try {
    const { forward } = proj4(source, 'EPSG:4326')
    return c => forward(c)
  } catch (err) {
    console.error('[render] Proj4 conversion failed:', err.message)
    return null
  }
}

const PORT = process.env.TILE_PORT || 8089
app.listen(PORT, () => {
  console.log(`[render] OCAD render service on http://localhost:${PORT}`)
})
