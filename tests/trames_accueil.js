// Affiches de l'accueil (table-de-jeu/icons/jeux/<jeu>-trame.webp) : la photo de chaque jeu, passée
// en gros points noirs sur fond transparent, comme une affiche de concert. La couleur vient de la carte.
// À relancer après vignettes_accueil.js. Ni serveur ni réseau : tout se passe dans le navigateur.
//
// Usage : node tests/trames_accueil.js ../table-de-jeu/icons/jeux [jeu ...]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const TAILLE = [640, 400];
const POINT = 6.7;                 // écart entre deux points, en pixels de l'image
// centre du cadrage (0 à 1), part de la photo gardée, clarté (moins de 1 : plus clair, plus de 1 : plus foncé)
const DEFAUT = { x: 0.5, y: 0.5, part: 0.95, clarte: 1 };
const CADRAGES = {
  kinito: { x: 0.62, y: 0.7, part: 0.72, clarte: 1.5 },
  beerbattle: { x: 0.5, y: 0.2, part: 0.5, clarte: 0.8 },
  buckshot: { x: 0.5, y: 0.62, part: 0.7 },
  picolopoly: { x: 0.4, y: 0.6, part: 0.75, clarte: 1.5 },
  menteur: { clarte: 1.5 },
  conquete: { clarte: 1.5 },
  justepinte: { clarte: 1.5 },
  quidenous: { clarte: 0.65 },
  telephone: { clarte: 0.65 },
  tournee: { x: 0.3, y: 0, part: 0.5, clarte: 0.65 },
  poste: { x: 0.42, y: 0.55, part: 0.78 },
  bingo: { clarte: 2.2 },
  bombe: { x: 0.42, y: 0.55, part: 0.78 },
  eclair: { x: 0.5, y: 0.45, part: 0.9 },
  bourse: { x: 0.5, y: 0.6, part: 0.95, clarte: 0.6 },
  casse: { x: 0.5, y: 0.55, part: 0.95, clarte: 0.7 },
  blackout: { x: 0.45, y: 0.4, part: 0.72, clarte: 2.2 },
  patrons: { x: 0.5, y: 0.5, part: 0.95 },
  comptoirs: { clarte: 1.2 },
  faussaire: { x: 0.5, y: 0.45, part: 0.9 },
  curseur: {},
  coupdefeu: { x: 0.45, y: 0.6, part: 0.85, clarte: 1.7 },
};

const [dossier, ...choix] = process.argv.slice(2);
if (!dossier) { console.error('Usage : node tests/trames_accueil.js <dossier des photos> [jeu ...]'); process.exit(1); }
const jeux = choix.length ? choix
  : fs.readdirSync(dossier).filter((f) => f.endsWith('.webp') && !f.endsWith('-trame.webp')).map((f) => f.slice(0, -5));

(async () => {
  const navigateur = await chromium.launch();
  const page = await navigateur.newPage();
  for (const jeu of jeux) {
    const photo = 'data:image/webp;base64,' + fs.readFileSync(path.join(dossier, jeu + '.webp')).toString('base64');
    const trame = await page.evaluate(async ({ photo, taille: [L, H], point, cadrage }) => {
      const img = new Image();
      img.src = photo;
      await img.decode();
      const toile = () => Object.assign(document.createElement('canvas'), { width: L, height: H });
      const l = img.width * cadrage.part, h = img.height * cadrage.part;
      const x = Math.min(Math.max(cadrage.x * img.width - l / 2, 0), img.width - l);
      const y = Math.min(Math.max(cadrage.y * img.height - h / 2, 0), img.height - h);
      const lire = (filtre) => {
        const c = toile().getContext('2d', { willReadFrequently: true });
        c.filter = filtre;
        c.drawImage(img, x, y, l, h, 0, 0, L, H);
        const d = c.getImageData(0, 0, L, H).data, gris = new Float32Array(L * H);
        for (let i = 0; i < gris.length; i++) gris[i] = (0.3 * d[4 * i] + 0.59 * d[4 * i + 1] + 0.11 * d[4 * i + 2]) / 255;
        return gris;
      };
      // Contraste local : les objets se détachent même sur un décor de la même clarté.
      const net = lire('none'), flou = lire('blur(28px)');
      const v = net.map((g, i) => g + 0.9 * (g - flou[i]));
      const tri = Float32Array.from(v).sort();
      const noir = tri[Math.floor(tri.length * 0.03)], blanc = tri[Math.floor(tri.length * 0.97)];
      const sortie = toile(), c = sortie.getContext('2d'), pixels = c.createImageData(L, H);
      const k = Math.PI / point * Math.SQRT1_2;
      for (let i = 0; i < v.length; i++) {
        const px = i % L, py = (i / L) | 0;
        const clair = Math.pow(Math.min(1, Math.max(0, (v[i] - noir) / (blanc - noir))), cadrage.clarte);
        const seuil = (Math.cos((px + py) * k) * Math.cos((py - px) * k) + 1) / 2;
        // Quatre niveaux d'opacité suffisent pour des bords nets, et l'image pèse deux fois moins.
        const encre = Math.min(1, Math.max(0, (seuil - clair) * 5 + 0.5));
        pixels.data.set([22, 20, 19, 85 * Math.round(3 * encre)], 4 * i);
      }
      c.putImageData(pixels, 0, 0);
      return sortie.toDataURL('image/webp', 0.6);
    }, { photo, taille: TAILLE, point: POINT, cadrage: { ...DEFAUT, ...CADRAGES[jeu] } });
    const sortie = path.join(dossier, jeu + '-trame.webp');
    fs.writeFileSync(sortie, Buffer.from(trame.split(',')[1], 'base64'));
    console.log(`${jeu} : ${Math.round(fs.statSync(sortie).size / 1024)} ko`);
  }
  await navigateur.close();
})().catch((e) => { console.error(e); process.exit(1); });
