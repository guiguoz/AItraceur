# Mesures P2 — Sonde OCD (étape 2.3.0)

Date : 2026-12-21  
Commande : `node frontend/scripts/probe_ocd.mjs <carte.ocd>`

## Cartes testées

| Carte | Norme attendue | Échelle |
|-------|----------------|---------|
| `OCAD/Dome_4000_V3.ocd` | ISSprOM 2019 | 1:4000 |
| `OCAD/La Forêt de Caen 2022 modifiée (05-2026).ocd` | ISOM 2017-2 | 1:10000 |

## getCrs()

Clés présentes : `easting`, `northing`, `scale`, `gridId`, `grivation`, `code`, `catalog`, `name`, `grid`

```json
{
  "easting": 456000,
  "northing": 6903000,
  "scale": 4000,
  "gridId": 7009,
  "grivation": 0,
  "code": 2154,
  "catalog": "EPSG",
  "name": "RGF93 / Lambert-93",
  "grid": [7009, 2154, "EPSG", "RGF93 / Lambert-93"]
}
```

**Constat** : `grivation` est en degrés décimaux (0 ici, Lambert-93 est proche du nord vrai). La valeur dans CLAUDE.md ("radians") était incorrecte pour cette carte — à vérifier sur cartes inclinées. `scale` est fiable ici.

## ocadFile.setup

Clés présentes : **(aucune)** pour ces deux cartes. Le scale ne peut pas être lu depuis `setup` — il faut `getCrs().scale`.

## colors[0]

Absentes sur Dome (sprint), présentes sur Caen (forêt) :

```json
{
  "number": 0,
  "cmyk": [0, 100, 100, 0],
  "name": "Red",
  "rgb": "rgb(255, 46, 23)",
  "renderOrder": 0,
  "rgbArray": {"0": 255, "1": 46, "2": 23}
}
```

Clés : `number`, `cmyk`, `name`, `rgb`, `renderOrder`, `rgbArray`.

## Définition de symbole

### type=1 (point)
Clés : `warnings, size, symNum, number, otp, flags, selected, status, preferredDrawingTool, csMode, csObjType, csCdFlags, extent, filePos, group, nColors, colors, description, iconBits, symbolTreeGroup, type, dataSize, elements`

Champs utiles : `symNum` (entier, ex. 104000), `type` (1), `description` (nom français), `flags`.

### type=2 (ligne)
Champs supplémentaires : `lineColor, lineWidth, lineStyle, ...`  
`lineWidth` est en **1/100 mm** (ex. `lineWidth: 18` = 0,18 mm pour la courbe de niveau).

### type=4 (texte sur la carte Dome ; type=4 = texte dans OCAD)
Champs supplémentaires : `fontName, fontColor, fontSize, weight, italic, ...`

**Constat** : les types OCAD (1=P, 2=L, 4=T, 8=A selon la librairie ocad2geojson) diffèrent des types OOM (1=P, 2=L, 4=A, 8=T). Seuls les types des *objets GeoJSON* importent pour le paquet de carte (Point, LineString, Polygon).

## Properties d'un objet GeoJSON

Clés : `sym, otp, unicode, ang, col, lineWidth, diamFlags, serverObjectId, height, creationDate, multirepresentationId, modificationDate, nItem, nText, nObjectString, nDatabaseString, objectStringType, res1, text, objectString, databaseString, objectIndex`

Champs utiles pour le paquet de carte :
- `sym` : entier = numéro complet du symbole (`major × 1000 + minor`), ex. `401000`, `506001`
- `objectIndex` : entier, ID stable de l'objet dans le fichier OCAD

## Coordonnées

Type `Polygon` → `coordinates[0][0]` = `[455814.52, 6903275.12]` (**plain JS array**, mètres Lambert-93)  
Type `Point` → `coordinates` = `[456305.32, 6903389.2]`  
Type `LineString` → `coordinates[0]` = `[456126.52, 6902925.8]`

**Constat** : les coordonnées sont des tableaux `[x, y]` ordinaires en mètres Lambert-93 (EPSG 2154) dès lors que `applyCrs: true` (défaut). Elles peuvent être arrondies au centimètre sans perte visible.

## Schéma adapté pour le paquet de carte

Ces observations confirment le schéma prévu en 2.3.1 :
- `sym` (integer) → `s` dans le paquet, décodage : `major = floor(s/1000)`, `minor = s%1000`, `code = "major.minor"`
- `objectIndex` (integer) → `oi` dans le paquet
- Coordonnées déjà en mètres projetés → arrondies à `0.01`
- `lineWidth` → `line_width_mm = lineWidth / 100` (1/100 mm dans OCAD)
- `getCrs().scale` → `georef.scale`
- `getCrs().grivation` → `georef.grivation_deg` (en degrés décimaux)
- `getCrs().code` → 0 si non géoréférencée, sinon code EPSG
