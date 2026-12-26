// Images des jeux sur l'accueil (table-de-jeu/icons/jeux/<jeu>.webp) : pour chaque jeu, une vraie
// partie avec des bots, photographiée sans l'interface (seulement la scène 3D).
// À relancer quand le décor d'un jeu change.
//
// Prérequis : python tests/serveur_essai.py (127.0.0.1:8000), le site sur http://localhost:8765
// (dossier table-de-jeu), et ffmpeg pour la conversion en WebP.
// Usage : node tests/vignettes_accueil.js <dossier de sortie> [jeu ...]
//   CDN_LOCAL=<dossier> : paquets npm three et qrious décompressés.
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const VUE = { width: 960, height: 600 };
const SORTIE = [640, 400];
// bots : joueurs autour de la table ; tours : actions jouées avant la photo ; vue : la caméra (position,
// point visé, angle). Une photo prise à un moment peu parlant (carte en vol, main vide) se refait.
const COULEUR = { noir: 0, rouge: 1, orange: 2, jaune: 3 };   // rang dans la palette du Gribouillophone
const JEUX = {
  kinito: { page: 'kinito-3d-jeu.html', bots: 4, tours: 1, vue: [-0.15, 1.4, 1.75, -0.12, 0.1, 0.95, 42] },
  beerbattle: { page: 'beerbattle-3d-jeu.html', bots: 4, tours: 8, vue: [-0.9, 0.95, 1.9, 0.1, 0.15, -0.4, 45] },
  buckshot: { page: 'buckshot-3d-jeu.html', bots: 3, tours: 2, vue: [0.6, 1.35, 2.1, 0, 0.1, -0.3, 42] },
  picolopoly: { page: 'picolopoly-3d-jeu.html', bots: 4, tours: 10, vue: [8, 4, 9, 3.5, 0, 3, 45] },
  menteur: { page: 'menteur-3d-jeu.html', bots: 4, tours: 3, vue: [0.6, 1.35, 2.1, 0, 0.1, -0.3, 42] },
  casino: { page: 'casino-3d-jeu.html', bots: 3, tours: 2, vue: [0, 1.7, 1.5, 0, 0, -0.15, 40] },
  undercover: { page: 'undercover-3d-jeu.html', bots: 4, tours: 3, vue: [0, 1.7, 1.5, 0, 0, -0.15, 40] },
  telephone: { page: 'telephone-jeu.html', bots: 3, tours: 0, dessin: true },
  conquete: { page: 'conquete-3d-jeu.html', bots: 3, tours: 12, vue: [0.9, 1.1, 1.6, 0, 0, -0.1, 42] },
  justepinte: { page: 'justepinte-3d-jeu.html', bots: 4, tours: 1, attente: 14000, vue: [0, 1.7, 1.5, 0, 0, -0.15, 40] },
  quidenous: { page: 'quidenous-3d-jeu.html', bots: 4, tours: 1, vue: [-0.7, 1.1, 2.6, 0, 0.55, -0.5, 50] },
  mime: { page: 'mime-3d-jeu.html', bots: 9, tours: 0, attente: 9000, vue: [-0.9, 1.5, 3.6, 0, 0.85, -0.6, 46] },
  bombe: { page: 'bombe-3d-jeu.html', bots: 6, tours: 0, attente: 7500, vue: [-1.1, 1.5, 3.4, 0, 0.5, -0.3, 44] },
  encheres: { page: 'encheres-3d-jeu.html', bots: 6, tours: 0, attente: 9000, vue: [-0.9, 1.6, 3.9, 0, 1.0, -0.9, 46] },
  poste: { page: 'poste-3d-jeu.html', bots: 7, tours: 1, attente: 5000, vue: [1.3, 1.9, 5.2, -0.1, 0.9, -0.6, 44] },
  petitbac: { page: 'petitbac-3d-jeu.html', bots: 5, tours: 0, attente: 14000, vue: [0.5, 1.5, 3.1, 0, 0.55, -0.4, 50] },
  tournee: { page: 'tournee-3d-jeu.html', bots: 3, tours: 3, reglage: '[data-plateau]', vue: [0, 3.2, 4.2, 0, 0.4, 0, 45] },
  loupgarou: { page: 'loupgarou-3d-jeu.html', bots: 6, tours: 2, vue: [0.5, 0.85, 1.9, 0, 0.3, -0.4, 48] },
  pichenette: { page: 'pichenette-3d-jeu.html', bots: 3, tours: 2, vue: [-0.9, 0.8, 1.7, 0, 0, 0, 45] },
  baratin: { page: 'baratin-3d-jeu.html', bots: 6, tours: 1, attente: 15000, vue: [0.75, 1.45, 2.9, 0.02, 1.32, -0.6, 45] },
  pacte: { page: 'pacte-3d-jeu.html', bots: 3, tours: 0, attente: 3000, vue: [-0.7, 1.5, 2.9, 0, 0.25, -0.1, 42] },
  // En partie, le mini-jeu couvre la scène : photo dans la salle d'attente, où les colonnes sont déjà montées.
  eclair: { page: 'eclair-3d-jeu.html', bots: 3, tours: 0, salle: true, vue: [-0.7, 2.1, 6.0, 0, 2.02, 0, 40] },
  bourse: { page: 'bourse-3d-jeu.html', bots: 4, tours: 0, attente: 3000, vue: [-1.5, 1.3, 3.1, -0.1, 0.85, 0, 46] },
  casse: { page: 'casse-3d-jeu.html', bots: 4, tours: 0, attente: 6000, vue: [-1.3, 1.5, 4.6, 0, 1.05, 0, 42] },
  blackout: { page: 'blackout-3d-jeu.html', bots: 4, tours: 0, attente: 3000, vue: [-1.5, 1.75, 6.0, 0.1, 0.42, 0.6, 38] },
  patrons: { page: 'patrons-3d-jeu.html', bots: 3, tours: 0, attente: 3000, vue: [-0.75, 1.15, 2.7, 0.05, 0.55, -0.5, 40] },
  comptoirs: { page: 'comptoirs-3d-jeu.html', bots: 1, tours: 24, attente: 2500, vue: [-1.3, 2.2, 3.9, -0.15, 0, 0.1, 44] },
  // Dans la salle d'attente, la toile montre un dessin fini : une pinte, un trait par couleur.
  faussaire: { page: 'faussaire-3d-jeu.html', bots: 3, tours: 0, salle: true, vue: [-0.6, 1.7, 3.6, 0, 1.2, -0.6, 44] },
  curseur: { page: 'curseur-3d-jeu.html', bots: 7, tours: 3, attente: 26000, vue: [-0.7, 1.7, 5.0, 0, 1.05, -0.3, 44] },
  coupdefeu: { page: 'coupdefeu-3d-jeu.html', bots: 4, tours: 0, attente: 3000, vue: [-0.75, 1.15, 3.3, 0, 0.82, -0.4, 46] },
};
// Les jeux « En parallèle » n'ont pas de table : ils ont leur propre prise de vue (plus bas).
const PARALLELES = { enquete: photographierEnquete, bingo: photographierBingo, tirage: photographierTirage };
const [dossier, ...choix] = process.argv.slice(2);
if (!dossier) { console.error('Usage : node tests/vignettes_accueil.js <dossier de sortie> [jeu ...]'); process.exit(1); }
fs.mkdirSync(dossier, { recursive: true });
const attendre = ms => new Promise(r => setTimeout(r, ms));
const etat = async code => (await fetch(`${API}/test/etat/${code}`)).json();

// Three.js servi avec deux crochets : window.photo.vue = [x, y, z, cible x, y, z, angle] impose la
// caméra, et les étiquettes (sprites : prénoms, scores) ne sont plus dessinées.
function pourPhoto(source) {
  const remplacer = (s, a, b) => { if (!s.includes(a)) throw new Error('Three.js a changé : ' + a); return s.replace(a, b); };
  source = remplacer(source, 'this.render = function ( scene, camera ) {', `this.render = function ( scene, camera ) {
    if ( camera && camera.isPerspectiveCamera && window.photo ) {
      const v = window.photo.vue;
      if ( v ) {
        camera.clearViewOffset(); camera.fov = v[ 6 ]; camera.position.set( v[ 0 ], v[ 1 ], v[ 2 ] );
        camera.lookAt( v[ 3 ], v[ 4 ], v[ 5 ] ); camera.updateProjectionMatrix(); camera.updateMatrixWorld();
      }
      window.photo.camera = [ ...camera.position.toArray(), ...camera.getWorldDirection( new Vector3() ).toArray(), camera.fov ];
    }`);
  return remplacer(source, '\n\t\t\t\t} else if ( object.isSprite ) {', '\n\t\t\t\t} else if ( object.isSprite && ! ( window.photo && ! window.photo.etiquettes ) ) {');
}

// Le Gribouillophone n'a pas de scène 3D : on dessine pour de vrai sur sa feuille (un chat et sa pinte).
// Traits en pour cent de la feuille ; c : couleur de la palette, e : épaisseur (0 fin, 1 moyen, 2 gros).
async function dessiner(p) {
  await p.setViewportSize({ width: 960, height: 1400 });
  await p.locator('#champ-texte').fill('Un chat qui commande une pinte');
  await p.getByRole('button', { name: 'Valider' }).click();
  await p.locator('canvas.toile').waitFor({ timeout: 90000 });
  const cercle = (x, y, rx, ry, de = 0, a = 360) => {
    const pts = [];
    for (let d = de; d <= a; d += 12) pts.push([x + rx * Math.cos(d * Math.PI / 180), y + ry * Math.sin(d * Math.PI / 180)]);
    return pts;
  };
  const hachures = (x0, x1, y0, y1, pas) => { const pts = []; let g = true; for (let y = y0; y <= y1; y += pas) { pts.push(g ? [x0, y] : [x1, y], g ? [x1, y] : [x0, y]); g = !g; } return pts; };
  const TRAITS = [
    { c: COULEUR.orange, e: 2, pts: hachures(22, 46, 38, 64, 4) },
    { c: COULEUR.jaune, e: 2, pts: hachures(66, 80, 46, 76, 4) },
    { c: COULEUR.noir, e: 1, pts: cercle(34, 50, 17, 20) },
    { c: COULEUR.noir, e: 1, pts: [[19, 40], [18, 20], [28, 32]] },
    { c: COULEUR.noir, e: 1, pts: [[40, 32], [50, 20], [49, 40]] },
    { c: COULEUR.noir, e: 1, pts: cercle(28, 46, 1.6, 2.4) },
    { c: COULEUR.noir, e: 1, pts: cercle(40, 46, 1.6, 2.4) },
    { c: COULEUR.rouge, e: 1, pts: [[32.5, 53], [35.5, 53], [34, 55.5], [32.5, 53]] },
    { c: COULEUR.noir, e: 0, pts: cercle(31, 57, 3, 4, 0, 170) },
    { c: COULEUR.noir, e: 0, pts: cercle(37, 57, 3, 4, 10, 180) },
    { c: COULEUR.noir, e: 0, pts: [[22, 53], [9, 49]] }, { c: COULEUR.noir, e: 0, pts: [[22, 56], [9, 58]] },
    { c: COULEUR.noir, e: 0, pts: [[46, 53], [58, 49]] }, { c: COULEUR.noir, e: 0, pts: [[46, 56], [58, 58]] },
    { c: COULEUR.noir, e: 1, pts: [[63, 40], [64.5, 80], [81.5, 80], [83, 40]] },
    { c: COULEUR.noir, e: 1, pts: cercle(83, 58, 8, 11, -80, 80) },
    { c: COULEUR.noir, e: 1, pts: [...cercle(66, 38, 4.5, 6, 140, 330), ...cercle(73, 35, 5, 7, 200, 340), ...cercle(80, 38, 4.5, 6, 210, 400), [63, 41]] },
  ];
  const b = await p.locator('canvas.toile').boundingBox();
  let couleur = null, epaisseur = null;
  for (const t of TRAITS) {
    if (t.c !== couleur) { await p.locator('.pastille').nth(t.c).click(); couleur = t.c; }
    if (t.e !== epaisseur) { await p.locator('.outil').nth(t.e).click(); epaisseur = t.e; }
    const ici = ([x, y]) => [b.x + b.width * x / 100, b.y + b.height * y / 100];
    await p.mouse.move(...ici(t.pts[0]));
    await p.mouse.down();
    for (const q of t.pts.slice(1)) await p.mouse.move(...ici(q), { steps: 2 });
    await p.mouse.up();
  }
}

async function contexte(nav, code, nom, vue, dsf = 1) {
  const ctx = await nav.newContext({ viewport: vue, deviceScaleFactor: dsf });
  await ctx.route(/cdn\.jsdelivr\.net\/npm\/three@[^/]+\/(.*)$/, async (r) => {
    // Version lisible de Three.js, même si la page charge la version compacte : pourPhoto y cherche du texte.
    const url = r.request().url().replace('.module.min.js', '.module.js');
    const fichier = url.match(/three@[^/]+\/(.*)$/)[1];
    const source = process.env.CDN_LOCAL ? fs.readFileSync(path.join(process.env.CDN_LOCAL, 'three/package', fichier), 'utf8')
      : await (await fetch(url)).text();
    await r.fulfill({ body: /three\.module\.js$/.test(fichier) ? pourPhoto(source) : source, contentType: 'application/javascript' });
  });
  if (process.env.CDN_LOCAL) {
    await ctx.route(/qrious\.min\.js$/, (r) => r.fulfill({ path: path.join(process.env.CDN_LOCAL, 'qrious/package/dist/qrious.min.js'), contentType: 'application/javascript' }));
  }
  await ctx.addInitScript(([c, n]) => {
    window.photo = { vue: null, etiquettes: false };
    localStorage.setItem('shield.nom', JSON.stringify(n));
    localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
    localStorage.setItem('shield.leger.propose', '1');
    localStorage.setItem('shield.leger', 'false');
    localStorage.setItem('shield.fete', JSON.stringify('non'));
  }, [code, nom]);
  return ctx;
}

function enWebp(png, nom) {
  const f = path.join(dossier, nom + '.webp');
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', png, '-vf',
    `scale=${SORTIE[0]}:${SORTIE[1]}:force_original_aspect_ratio=increase:flags=lanczos,crop=${SORTIE[0]}:${SORTIE[1]}`,
    '-c:v', 'libwebp', '-quality', '78', f]);
  fs.unlinkSync(png);
  console.log(nom + ' : ' + Math.round(fs.statSync(f).size / 1024) + ' Ko');
}

// Enquête : le manoir en 3D, tel que l'écran de l'enquête le montre.
async function photographierEnquete(nav, code) {
  const ctx = await contexte(nav, code, 'Lea', VUE);
  const p = await ctx.newPage();
  await p.goto(SITE + 'enquete.html');
  const pack = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'enquetes', 'manoir.json'), 'utf8'));
  await p.evaluate(async (pack) => {
    window.photo.vue = [3.6, 5.2, 6.6, 0.2, 0, 0.5, 38];
    const { creerManoir3D } = await import('./commun/manoir3d.js');
    const d = document.createElement('div');
    d.style.cssText = 'position:fixed;inset:0;z-index:999999;background:#000';
    document.body.appendChild(d);
    const manoir = creerManoir3D(d, pack);
    manoir.reprendre();
  }, pack);
  await attendre(6000);
  await p.screenshot({ path: path.join(dossier, 'enquete.png'), timeout: 120000 });
  await ctx.close();
}

// Bingo : une vraie grille à deux joueurs, avec quelques cases cochées.
async function photographierBingo(nav, code) {
  const pages = [];
  for (const nom of ['Lea', 'Max']) {
    const p = await (await contexte(nav, code, nom, { width: 420, height: 900 }, 2)).newPage();
    await p.goto(SITE + 'bingo.html');
    pages.push(p);
    const b = p.getByRole('button', { name: nom === 'Lea' ? 'Créer le bingo' : 'Je joue' });
    await b.click({ timeout: 8000 }).catch(() => {});   // Max est parfois inscrit tout seul
    await attendre(1000);
  }
  const p = pages[0];
  await p.getByRole('button', { name: 'Lancer le bingo' }).click();
  await p.locator('.case').first().waitFor({ timeout: 20000 });
  // Une case à la fois : le serveur impose une pause entre deux cases cochées.
  const cochees = () => p.locator('.case.provisoire, .case.definitive').count();
  for (const i of [1, 4, 6]) {
    const avant = await cochees();
    for (let k = 0; k < 40 && await cochees() === avant; k++) { await p.locator('.case').nth(i).click(); await attendre(1500); }
  }
  await attendre(11000);   // le « annuler » de la dernière case disparaît
  const grille = await p.locator('.case').first().evaluate((c) => { const r = c.parentElement.getBoundingClientRect(); return { x: r.x + scrollX, y: r.y + scrollY, width: r.width, height: r.width * 0.625 }; });
  await p.screenshot({ path: path.join(dossier, 'bingo.png'), clip: grille, fullPage: true });
  for (const q of pages) await q.context().close();
}

// Tirage des récipients : le cadeau et les confettis de son animation.
async function photographierTirage(nav, code) {
  const ctx = await contexte(nav, code, 'Lea', { width: 320, height: 200 }, 2);
  const p = await ctx.newPage();
  await p.goto(SITE + 'tirage.html');
  // Le vrai paquet et le vrai salon de la page : son dessin est lu dans tirage.html.
  const dessin = (await (await fetch(SITE + 'tirage.html')).text()).match(/const CADEAU = ([\s\S]*?);\n/)[1];
  const cadeau = require('vm').runInNewContext(dessin);
  await p.evaluate((cadeau) => {
    document.body.textContent = '';
    const d = document.createElement('div');
    d.style.cssText = 'position:fixed;inset:0;display:grid;place-items:center;background:#97333a url(icons/salon-noel.svg) 50% 88% / 108%';
    d.innerHTML = '<div class="cadeau" style="width:138px"></div>';
    d.firstChild.innerHTML = cadeau;
    document.body.appendChild(d);
    window.Fete.confettis({ duree: 0, densite: 30 });
  }, cadeau);
  await attendre(4000);
  await p.screenshot({ path: path.join(dossier, 'tirage.png') });
  await ctx.close();
}

async function photographier(nav, jeu) {
  const conf = JEUX[jeu];
  const code = (await (await fetch(API + '/creer-salon')).json()).code;
  const ctx = await contexte(nav, code, 'Admin01', VUE);
  const p = await ctx.newPage();
  p.on('pageerror', e => console.log('   erreur JS : ' + e.message));
  await p.goto(SITE + conf.page + '?salon=' + code, { timeout: 120000 });
  for (let i = 0; i < 60 && !(await etat(code)).joueurs?.length; i++) await attendre(500);
  for (let i = 0; i < conf.bots; i++) { await fetch(`${API}/salon/${code}/bots/ajouter?par=Admin01`); await attendre(300); }
  await attendre(1500);
  // Un réglage de la salle d'attente (le plateau de La Tournée), choisi avant de lancer.
  if (conf.reglage) await p.evaluate(sel => { const b = document.querySelector(sel); if (b) b.click(); }, conf.reglage);
  for (let i = 0; i < 20 && !conf.salle && !(await etat(code)).en_partie; i++) {
    await p.evaluate(() => {
      const re = /D.marrer la partie|D.marrer le quiz|Ouvrir le casino|Lancer la partie|Coup d.envoi|Allumer la m.che|^Remplacer$/;
      const b = [...document.querySelectorAll('button, [role=button]')].find(x => re.test(x.textContent) && !x.disabled && x.offsetParent !== null);
      if (b) b.click();
    });
    await attendre(1500);
  }
  if (!conf.salle && !(await etat(code)).en_partie) throw new Error('la partie ne démarre pas');
  for (let i = 0; i < conf.tours; i++) { await fetch(`${API}/test/jouer/${code}/Admin01`); await attendre(2500); }

  if (conf.dessin) await dessiner(p);

  // Seule la scène reste : tout ce qui n'est pas (ou ne contient pas) le grand canvas est caché,
  // et la caméra se recadre sur la table dans la vue entière.
  await p.evaluate(() => {
    const grand = [...document.querySelectorAll('canvas')].sort((a, b) => b.width * b.height - a.width * a.height)[0];
    const st = document.createElement('style');
    st.textContent = '#overlay, #panneau, #bandeau, #joueurs, #vignette, #calque-minijeu { display: none !important; }';
    document.head.appendChild(st);
    const cacher = () => document.querySelectorAll('body *').forEach((e) => {
      if (e !== grand && !e.contains(grand) && !e.matches('canvas.toile') && !/^(SCRIPT|STYLE)$/.test(e.tagName)) e.style.setProperty('visibility', 'hidden', 'important');
    });
    cacher(); setInterval(cacher, 100);
    window.dispatchEvent(new Event('resize'));
  });
  await attendre(conf.attente || 6000);
  if (process.env.ESSAI) console.log('   caméra du jeu : ' + await p.evaluate(() => window.photo && window.photo.camera && window.photo.camera.map(n => +n.toFixed(2)).join(', ')));
  // ESSAI=<fichier json { jeu: [vue, ...] }> : une photo par vue proposée, pour choisir le cadrage.
  const vues = process.env.ESSAI ? JSON.parse(fs.readFileSync(process.env.ESSAI))[jeu] || [null] : [conf.vue || null];
  for (let k = 0; k < vues.length; k++) {
    if (process.env.ESSAI && process.env.JOUER) fetch(`${API}/test/jouer/${code}/Admin01`);
    await p.evaluate((v) => { window.photo.vue = v; }, vues[k]);
    await attendre(1500);
    const nom = path.join(dossier, jeu + (process.env.ESSAI ? '-' + k : ''));
    if (conf.dessin) await p.locator('canvas.toile').screenshot({ path: nom + '.png' });
    else await p.screenshot({ path: nom + '.png', timeout: 120000 });
    if (process.env.ESSAI) continue;
    enWebp(nom + '.png', jeu);
  }
  await ctx.close();
}

(async () => {
  const nav = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  let echecs = 0;
  for (const jeu of choix.length ? choix : [...Object.keys(JEUX), ...Object.keys(PARALLELES)]) {
    try {
      if (PARALLELES[jeu]) {
        await PARALLELES[jeu](nav, (await (await fetch(API + '/creer-salon')).json()).code);
        enWebp(path.join(dossier, jeu + '.png'), jeu);
      } else await photographier(nav, jeu);
    } catch (e) { echecs++; console.log(jeu + ' : ÉCHEC, ' + e.message); }
  }
  await nav.close();
  process.exit(echecs ? 1 : 0);
})();
