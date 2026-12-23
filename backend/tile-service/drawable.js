/**
 * Objets qu'ocad2geojson sait dessiner.
 *
 * Certaines cartes (Bayeux 2023) contiennent des surfaces ou des textes dont le symbole est
 * d'un autre type. ocad2geojson 2.1.20 arrête alors tout le rendu (« Symbol mismatch ») : on
 * retire ces objets avant, plutôt que de perdre l'image entière de la carte.
 */

const AREA_OBJECT = 3
const TEXT_OBJECTS = [4, 5, 6]
const AREA_SYMBOL = 3
const TEXT_SYMBOL = 4

/** Vrai si le type du symbole permet de dessiner l'objet. */
function isDrawable(object, symbol) {
  if (!symbol) return true // déjà ignoré par ocad2geojson
  if (object.objType === AREA_OBJECT) return symbol.type === AREA_SYMBOL
  if (TEXT_OBJECTS.includes(object.objType)) return symbol.type === TEXT_SYMBOL
  return true
}

/** Retire du fichier les objets non dessinables ; renvoie leur nombre. */
function dropUndrawable(ocadFile) {
  const symbols = new Map(ocadFile.symbols.map(s => [s.symNum, s]))
  const kept = ocadFile.objects.filter(o => isDrawable(o, symbols.get(o.sym)))
  const dropped = ocadFile.objects.length - kept.length
  if (dropped > 0) ocadFile.objects = kept
  return dropped
}

module.exports = { dropUndrawable }
