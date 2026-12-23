/**
 * Tests du tile service - AItraceur
 * Lancer : node test.js  (depuis backend/tile-service/)
 *
 * Note : ces tests vérifient le code sans démarrer le serveur (pas de port).
 */

let passed = 0;
let failed = 0;

function ok(label) {
  console.log(`  \x1b[32m✓\x1b[0m ${label}`);
  passed++;
}

function fail(label, detail) {
  console.log(`  \x1b[31m✗\x1b[0m ${label}`);
  if (detail) console.log(`    → ${detail}`);
  failed++;
}

function section(title) {
  console.log(`\n\x1b[33m${title}\x1b[0m`);
}

// ============================================================
// Test 1 : Dépendances critiques
// ============================================================
section('[1/4] Dépendances');

try {
  require('express');
  ok('express chargeable');
} catch (e) { fail('express manquant', e.message); }

try {
  require('sharp');
  ok('sharp chargeable (conversion SVG→PNG)');
} catch (e) { fail('sharp manquant - npm install requis', e.message); }

try {
  require('multer');
  ok('multer chargeable (upload fichiers)');
} catch (e) { fail('multer manquant', e.message); }

try {
  require('proj4');
  ok('proj4 chargeable (conversion CRS)');
} catch (e) { fail('proj4 manquant', e.message); }

try {
  require('ocad2geojson');
  ok('ocad2geojson chargeable (parsing OCAD)');
} catch (e) { fail('ocad2geojson manquant', e.message); }

try {
  require('ocad2tiles');
  ok('ocad2tiles chargeable (rendu tuiles)');
} catch (e) { fail('ocad2tiles manquant', e.message); }

// ============================================================
// Test 2 : Conversion CRS (Lambert-93 → WGS84)
// ============================================================
section('[2/4] Conversion CRS Lambert-93 → WGS84');

try {
  const proj4 = require('proj4');

  // Définition Lambert-93 (EPSG:2154)
  const LAMBERT93 = '+proj=lcc +lat_0=46.5 +lon_0=3 +lat_1=44 +lat_2=49 +x_0=700000 +y_0=6600000 +ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs';
  const WGS84 = 'EPSG:4326';

  // Coordonnées de Paris Lambert-93 : environ [652157, 6862275]
  const [lng, lat] = proj4(LAMBERT93, WGS84, [652157, 6862275]);

  // Paris doit être à environ [2.35, 48.85]
  if (Math.abs(lng - 2.35) < 0.1 && Math.abs(lat - 48.85) < 0.1) {
    ok(`Lambert-93 → WGS84 : [${lng.toFixed(4)}, ${lat.toFixed(4)}] (Paris OK)`);
  } else {
    fail('Conversion Lambert-93 incorrecte', `Obtenu [${lng.toFixed(4)}, ${lat.toFixed(4)}], attendu ~[2.35, 48.85]`);
  }
} catch (e) {
  fail('Erreur conversion CRS', e.message);
}

// ============================================================
// Test 3 : sharp (conversion SVG → PNG)
// ============================================================
section('[3/4] Conversion SVG → PNG (sharp)');

try {
  const sharp = require('sharp');
  // SVG minimal
  const svgBuffer = Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" fill="white"/></svg>');

  sharp(svgBuffer)
    .png()
    .toBuffer()
    .then(png => {
      if (png.length > 0) {
        ok(`SVG → PNG : ${png.length} bytes produits`);
      } else {
        fail('SVG → PNG : buffer vide');
      }
      printSummary();
    })
    .catch(e => {
      fail('SVG → PNG échoué', e.message);
      printSummary();
    });
} catch (e) {
  fail('sharp non disponible', e.message);
  printSummary();
  return;
}

// ============================================================
// Test 4 : Structure de server.js
// ============================================================
section('[4/4] Structure de server.js');

try {
  const fs = require('fs');
  const code = fs.readFileSync('./server.js', 'utf8');

  if (code.includes('app.post') && code.includes('/upload')) {
    ok('Endpoint POST /upload présent');
  } else {
    fail('Endpoint POST /upload absent de server.js');
  }

  if (code.includes('app.get') && code.includes('/health')) {
    ok('Endpoint GET /health présent');
  } else {
    fail('Endpoint GET /health absent de server.js');
  }

  if (code.includes('sharp')) {
    ok('sharp utilisé dans server.js');
  } else {
    fail('sharp non utilisé dans server.js');
  }

  if (code.includes('renderSvg') || code.includes('ocad2tiles')) {
    ok('ocad2tiles utilisé pour le rendu');
  } else {
    fail('ocad2tiles non utilisé dans server.js');
  }
} catch (e) {
  fail('Impossible de lire server.js', e.message);
}

// ============================================================
// Test 5 : Résolution adaptative (resolution.js)
// ============================================================
section('[5/5] Résolution adaptative');

try {
  const { chooseResolution, pixelCount } = require('./resolution');
  const MAX_PX = 200_000_000;

  const cases = [
    { w: 600,   h: 600,   expectedRes: 0.1,  label: '600×600m (sprint)' },
    { w: 2107,  h: 2045,  minRes: 0.29, maxRes: 0.30, label: '2107×2045m (Forêt de Caen — le cas qui plantait)' },
    { w: 4163,  h: 3083,  expectedRes: 0.5,  label: '4163×3083m (Bayeux)' },
    { w: 8000,  h: 8000,  expectedRes: 2,    label: '8000×8000m' },
    { w: 20000, h: 20000, expectedRes: 3,    label: '20000×20000m' },
  ];

  cases.forEach(({ w, h, expectedRes, minRes, maxRes, label }) => {
    const res = chooseResolution(w, h);
    const px  = pixelCount(w, h, res);

    if (expectedRes !== undefined) {
      if (Math.abs(res - expectedRes) < 0.0001) {
        ok(`${label} → ${res} m/px`);
      } else {
        fail(`${label} : résolution incorrecte`, `obtenu ${res}, attendu ${expectedRes}`);
      }
    } else {
      if (res >= minRes && res <= maxRes) {
        ok(`${label} → ${res.toFixed(4)} m/px`);
      } else {
        fail(`${label} : résolution hors plage [${minRes}, ${maxRes}]`, `obtenu ${res}`);
      }
    }

    if (px <= MAX_PX) {
      ok(`  pixels ≤ 200 Mpx : ${(px / 1_000_000).toFixed(1)} Mpx`);
    } else {
      fail(`  pixels > 200 Mpx`, `${(px / 1_000_000).toFixed(1)} Mpx`);
    }
  });
} catch (e) {
  fail('Impossible de charger resolution.js', e.message);
}

// ============================================================
// Objets dont le symbole est d'un autre type (carte de Bayeux)
// ============================================================
section('Objets non dessinables');
try {
  const { dropUndrawable } = require('./drawable');
  const file = {
    symbols: [{ symNum: 1, type: 3 }, { symNum: 2, type: 2 }, { symNum: 3, type: 4 }, { symNum: 4, type: 1 }],
    objects: [
      { objType: 3, sym: 1 }, // surface avec symbole de surface
      { objType: 3, sym: 2 }, // surface avec symbole de ligne : arrêtait tout le rendu
      { objType: 5, sym: 3 }, // texte avec symbole de texte
      { objType: 5, sym: 4 }, // texte avec symbole ponctuel : arrêtait tout le rendu
      { objType: 2, sym: 2 }, // ligne
      { objType: 3, sym: 9 }, // symbole absent : déjà ignoré par ocad2geojson
    ],
  };
  const dropped = dropUndrawable(file);
  const kept = file.objects.map(o => `${o.objType}/${o.sym}`).join(' ');
  if (dropped === 2 && kept === '3/1 5/3 2/2 3/9') ok('2 objets retirés, les autres gardés');
  else fail('Mauvais tri des objets', `${dropped} retirés, restent ${kept}`);
} catch (e) {
  fail('Impossible de charger drawable.js', e.message);
}

// ============================================================
// Image posée sur le fond web : chaque point de la carte à sa vraie place
// ============================================================
section('Image et coordonnées');
try {
  const proj4 = require('proj4');
  const { placeOnWebMap, toMercator } = require('./georef');
  proj4.defs('TEST:L93', '+proj=lcc +lat_0=46.5 +lon_0=3 +lat_1=49 +lat_2=44 +x_0=700000 +y_0=6600000 +ellps=GRS80 +units=m +no_defs');
  const toLngLat = c => proj4('TEST:L93', 'EPSG:4326').forward(c);

  // Carte au 1:4 000 près de Caen ; coordonnées OCAD en centièmes de mm (4 cm de terrain).
  [0, 8.2].forEach(grivationDeg => {
    const g = (grivationDeg * Math.PI) / 180;
    const [X0, Y0, k] = [456000, 6903000, 0.04];
    const toProjected = ([x, y]) => [
      X0 + k * (x * Math.cos(g) + y * Math.sin(g)), Y0 + k * (y * Math.cos(g) - x * Math.sin(g))];
    const toMap = ([X, Y]) => {
      const [u, v] = [(X - X0) / k, (Y - Y0) / k];
      return [u * Math.cos(g) - v * Math.sin(g), u * Math.sin(g) + v * Math.cos(g)];
    };
    const extent = [454681, 6902310, 457278, 6904302];
    const resolution = 0.5;
    const { width, height, matrix, bounds } = placeOnWebMap({ extent, resolution, toProjected, toMap, toLngLat });
    const [a, b, c, d, e, f] = matrix;
    const sw = toMercator([bounds.southWest[1], bounds.southWest[0]]);
    const ne = toMercator([bounds.northEast[1], bounds.northEast[0]]);

    let worst = 0;
    let inside = true;
    for (const X of [extent[0], 456000, extent[2]]) {
      for (const Y of [extent[1], 6903500, extent[3]]) {
        const [mx, my] = toMap([X, Y]);
        const drawn = [a * mx - c * my + e, b * mx - d * my + f]; // le SVG retourne l'axe y
        const [wx, wy] = toMercator(toLngLat([X, Y]));
        const shown = [((wx - sw[0]) / (ne[0] - sw[0])) * width, ((ne[1] - wy) / (ne[1] - sw[1])) * height];
        worst = Math.max(worst, Math.hypot(drawn[0] - shown[0], drawn[1] - shown[1]) * resolution);
        inside = inside && drawn[0] > -1 && drawn[1] > -1 && drawn[0] < width + 1 && drawn[1] < height + 1;
      }
    }
    if (worst < 1 && inside) ok(`Écart maximal ${worst.toFixed(2)} m (grivation ${grivationDeg}°)`);
    else fail(`Image décalée (grivation ${grivationDeg}°)`, `${worst.toFixed(1)} m, dans l'image : ${inside}`);
  });

  // Un cadre resté aux anciennes dimensions agrandirait et décalerait tout le dessin.
  const { DOMParser } = require('xmldom');
  const { applyPlacement } = require('./georef');
  const svg = new DOMParser().parseFromString(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9" width="9" height="9"><g transform="scale(2)"/></svg>',
    'image/svg+xml').documentElement;
  applyPlacement(svg, { width: 20, height: 10, matrix: [1, 2, 3, 4, 5, 6] });
  const got = ['width', 'height', 'viewBox'].map(n => svg.getAttribute(n)).concat(
    svg.getElementsByTagName('g')[0].getAttribute('transform')).join(' | ');
  if (got === '20 | 10 | 0 0 20 10 | matrix(1 2 3 4 5 6)') ok('Dimensions, cadre et dessin suivent ensemble');
  else fail('Position mal appliquée au SVG', got);
} catch (e) {
  fail('Impossible de vérifier la position de l\'image', e.message);
}

// ============================================================
// Résumé (appelé après les tests async de sharp)
// ============================================================
function printSummary() {
  const total = passed + failed;
  console.log('\n\x1b[34m============================================\x1b[0m');
  if (failed === 0) {
    console.log(`\x1b[32m  ✓ Tout est OK (${passed}/${total} tests passés)\x1b[0m`);
  } else {
    console.log(`\x1b[33m  ⚠ ${failed} problème(s) sur ${total} tests\x1b[0m`);
  }
  console.log('\x1b[34m============================================\x1b[0m\n');
  if (failed > 0) process.exit(1);
}
