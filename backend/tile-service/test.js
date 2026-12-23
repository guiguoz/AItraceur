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
