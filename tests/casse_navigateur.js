// Partie complète du Casse dans de vrais navigateurs (4 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/casse_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre de braquages choisi part avec le lancement, chacun lit SON objectif et SON repérage ;
//   2. ni objectif, ni force, ni choix, ni poche des autres n'arrive sur un téléphone avant la révélation ;
//   3. se placer se voit chez les autres, se servir ne se voit pas, page rechargée sans rien perdre ;
//   4. le voleur est compté sans être nommé, la fouille le trouve, son magot revient sur la table ;
//   5. au partage, deux mains sur le même lot font une bagarre, seul on l'emporte ;
//   6. les comptes affichés sont ceux du serveur, un retardataire entre au braquage suivant ;
//   7. la partie va au bout, le classement suit les briques, « Rejouer » relance ;
//   8. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const PAGE = 'http://localhost:8765/casse-3d-jeu.html';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const ROLES = require('../casse_config.json').roles;
const attendre = ms => new Promise(r => setTimeout(r, ms));
async function etat(code) { return (await fetch(`${API}/test/etat/${code}`)).json(); }

async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) {
    const r = await test();
    if (r) return r;
    await attendre(120);
  }
  throw new Error('délai dépassé : ' + quoi);
}

(async () => {
  if (!await pagePubliee(PAGE)) { console.log('Page pas encore publiée : passé.'); return; }
  const nav = await chromium.launch(CAPTURES ? { args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] } : {});
  const erreurs = [], resultats = [];
  const verifier = (ok, quoi) => resultats.push([ok ? 'OK' : 'ÉCHEC', quoi]);
  // En captures, un seul téléphone dessine la 3D : la machine n'a pas de carte graphique.
  const nouvelle = async (dessiner = false) => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    await equiper(ctx, { dessiner });
    const p = await ctx.newPage();
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    p.recus = [];
    p.on('websocket', ws => ws.on('framereceived', f => { try { p.recus.push(JSON.parse(f.payload)); } catch (e) { /* pas du JSON */ } }));
    return p;
  };
  const capture = async (p, nom, delai = 1500) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await attendre(delai);
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  const lire = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').textContent), motif);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif) => {
    await p.waitForFunction(m => [...document.querySelectorAll('#panneau button')].some(b => new RegExp(m).test(b.textContent) && !b.disabled), motif);
    await p.evaluate(m => [...document.querySelectorAll('#panneau button')].find(b => new RegExp(m).test(b.textContent) && !b.disabled).click(), motif);
  };
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };

  const noms = ['Alice', 'Bruno', 'Chloe', 'David'];
  const pages = [];
  for (let k = 0; k < 4; k++) pages.push(await nouvelle(!!CAPTURES && k === 0));
  const [A, B, C, D] = pages;
  await A.goto(PAGE);
  await capture(A, '0-accueil', 4000);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 4; k++) {
    await rejoindre(pages[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const phase = (ph, test = () => true) => attendreQue(async () => {
    const e = await etat(code);
    return e.phase === ph && e.ca && test(e.ca) && e.ca;
  }, 100000, ph);
  const sonner = (s = 0) => fetch(`${API}/test/ca_echeance/${code}/${s}`);
  const TITRES = { serrure: 'La serrure', alarme: 'L.alarme', gardien: 'Le gardien', laser: 'Les lasers' };
  // Le placement qui passe tous les obstacles (il en existe toujours un, casse.py, _exiger). Placer au hasard
  // remplissait parfois la jauge avant la fin : braquage raté, et pas de fouille.
  const planParfait = (x) => {
    for (let k = 0; k < x.obstacles.length ** 4; k++) {
      const postes = [0, 1, 2, 3].map(i => Math.floor(k / x.obstacles.length ** i) % x.obstacles.length);
      const force = o => postes.reduce((s, q, i) => s + (q !== o ? 0 : ROLES[x.roles[i]].type === x.obstacles[o].type ? 2 : 1), 0);
      if (x.obstacles.every((o, j) => force(j) >= o.besoin)) return postes;
    }
    throw new Error('aucun placement ne passe');
  };
  // Chacun va à son obstacle, puis bosse ou se sert.
  const salle = async (n, postes, choix) => {
    const e = await phase('salle', x => x.salle === n);
    if (!postes) postes = planParfait(e);
    await Promise.all(pages.map((p, i) => appuyer(p, TITRES[e.obstacles[postes[i]].type])));
    await attendreQue(async () => (await etat(code)).ca.postes.join() === postes.join(), 15000, 'tout le monde est placé');
    if (n === 0) return e;
    await Promise.all(pages.map((p, i) => appuyer(p, choix[i] === 'servir' ? '^Me servir' : '^Bosser')));
    return e;
  };

  // 1. Réglage, objectif et repérage.
  await appuyer(A, '^3$');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('salle');
  verifier(e.nb_coups === 3 && e.obstacles.length === 2, '3 braquages demandés, ' + e.nb_coups + ' reçus, deux obstacles à quatre');
  await Promise.all(pages.map((p, i) => lire(p, e.objectifs[i].texte.replace(/[.?]/g, '.'))));
  await Promise.all(pages.map((p, i) => lire(p, '/ ' + e.obstacles[e.indices[i][0]].besoin + 'tu le sais')));
  verifier(true, 'chacun lit son objectif et la force qu’il a repérée');
  const bons = await Promise.all(pages.map((p, i) => p.evaluate(() => document.querySelectorAll('.force-ca .sait').length).then(n => n === e.indices[i].length)));
  verifier(bons.every(Boolean), 'personne ne lit une force qu’il n’a pas repérée');

  // 3. On se place : tout le monde le voit. Alice se sert, personne ne le voit.
  await salle(0, [0, 0, 1, 1]);
  await lire(D, 'Alice.*Bruno');
  await capture(A, '1-salle');
  await appuyer(A, '^Me servir');
  await attendreQue(async () => (await etat(code)).ca.choix[0] === 'servir', 10000, 'Alice se sert');
  await A.goto(PAGE + '?salon=' + code);
  await A.waitForFunction(() => [...document.querySelectorAll('#panneau button.choisi')].some(b => /^Me servir/.test(b.textContent)));
  verifier(true, 'page rechargée : la place et le choix sont toujours là');
  // 2. Rien de secret chez les autres.
  const objectifs = e.objectifs.map(o => o.texte);
  const cles = ['objectifs', 'indices', 'choix', 'poches', 'larcins', 'boulots', 'montres'];
  const fuites = pages.flatMap((p, i) => p.recus.filter(m => m.type === 'ca_prive' ? m.index !== i || objectifs.some((o, j) => j !== i && o !== objectifs[i] && JSON.stringify(m).includes(o))
    : m.type.startsWith('ca_') && (cles.some(c => c in m) || objectifs.some(o => JSON.stringify(m).includes(o)) || (m.obstacles || []).some(o => 'besoin' in o))));
  verifier(!fuites.length, 'ni objectif, ni force, ni choix des autres' + (fuites.length ? ' : ' + JSON.stringify(fuites[0]).slice(0, 200) : ''));
  await Promise.all([B, C, D].map(p => appuyer(p, '^Bosser')));

  // 4. Le compte des voleurs, puis la fouille.
  e = await phase('obstacles');
  await lire(B, 'Quelqu’un s’est servi');
  await capture(A, '2-obstacles', 2600);
  verifier(e.obstacles.length === 2 && e.poches.join() === '3,0,0,0', 'un voleur, trois briques dans sa poche');
  await salle(1, null, ['bosser', 'bosser', 'bosser', 'bosser']);
  await salle(2, null, ['bosser', 'bosser', 'bosser', 'bosser']);
  await phase('fouille');
  await lire(C, 'Salle 1.*Alice, Bruno.*1 voleur');
  await capture(A, '3-fouille', 1500);
  await Promise.all([appuyer(A, '^Bruno$'), appuyer(B, '^Alice$'), appuyer(C, '^Alice$'), appuyer(D, '^Personne$')]);
  e = await phase('verdict');
  verifier(e.verdict.fouilles.length === 1 && e.verdict.fouilles[0].joueur === 0 && e.verdict.fouilles[0].coupable, 'Alice est fouillée : poches pleines');
  await Promise.all([lire(B, 'Alice : 3 briques dans les poches'), lire(A, 'Toi : 3 briques dans les poches')]);
  await capture(A, '4-verdict', 1200);

  // 5. Le partage : Bruno et Chloé sur le même lot, David seul.
  e = await phase('partage');
  await lire(A, 'Pincé : tu regardes ce tour');
  const lots = [...e.table].sort((a, b) => b.valeur - a.valeur);
  const bouton = async (p, id) => {      // même ordre que l'écran : du plus gros au plus petit
    const t = [...(await etat(code)).ca.table].sort((a, b) => b.valeur - a.valeur), k = t.findIndex(l => l.id === id);
    await p.waitForFunction(() => document.querySelectorAll('.grille-ca button:not(:disabled)').length > 1);
    await p.evaluate(k => document.querySelectorAll('.grille-ca button')[k].click(), k);
  };
  await capture(B, '5-partage', 500);
  await capture(A, '5-partage-scene', 1500);
  const seul = lots.length > 1;
  await bouton(B, lots[0].id); await bouton(C, lots[0].id);
  if (seul) await bouton(D, lots[1].id); else await appuyer(D, '^Rien');
  e = await phase('mains');
  verifier(e.mains.bagarre && !e.sacs[1].length && !e.sacs[2].length, 'Bruno et Chloé sur le même lot : bagarre');
  verifier(!seul || e.sacs[3][0].id === lots[1].id, 'David, seul sur le sien, l’emporte');
  await lire(A, 'Bagarre : Bruno, Chloe');
  await capture(A, '6-mains', 1300);
  await capture(A, '7-bagarre', 600);
  // La suite : on ne montre plus rien, on file.
  e = await attendreQue(async () => { const x = await etat(code); return (x.phase === 'bilan' || (x.phase === 'partage' && x.ca.tour === 2)) && x; }, 20000, 'tour 2');
  if (e.phase === 'partage') await Promise.all(pages.map(p => appuyer(p, '^Rien')));

  // 6. Les comptes, puis un retardataire.
  e = await phase('bilan');
  await Promise.all(pages.map((p, i) => lire(p, '\\+' + e.bilan.lignes[i].total + ' brique')));
  const vues = await B.evaluate(() => [...document.querySelectorAll('#joueurs .info')].map(x => parseInt(x.textContent.split('🧱')[1], 10)));
  verifier(vues.join() === e.points.join(), 'briques affichées : ' + vues.join(', '));
  await capture(A, '8-comptes', 2400);
  const E = await nouvelle();
  await rejoindre(E, code, 'Emma');
  e = await attendreQue(async () => { const x = (await etat(code)).ca; return x.points.length === 5 && x; }, 20000, 'Emma dans la partie');
  pages.push(E); noms.push('Emma');
  verifier(e.points[4] === Math.min(...e.points.slice(0, 4)), 'Emma part avec les briques du dernier : ' + e.points[4]);
  await Promise.all(pages.map(p => appuyer(p, 'Braquage suivant')));
  e = await phase('salle', x => x.coup === 1);
  await lire(E, 'Ton objectif secret');
  verifier(e.obstacles.length === 3 && !!e.objectifs[4], 'à cinq, trois obstacles, et Emma a son objectif');
  await capture(A, '9-salle-a-cinq', 3500);

  // 7. Jusqu'au bout, en faisant sonner les chronos.
  for (let n = 0; n < 120; n++) {
    const x = await etat(code);
    if (x.phase === 'fin') break;
    if (x.phase === 'salle' && n % 2) await A.evaluate(() => { const b = document.querySelector('.obstacle-ca'); if (b) b.click(); });
    await sonner();
    await attendre(250);
  }
  e = await phase('fin');
  await fermerResultat(A);
  await lire(A, 'Nombre de braquages');
  const lignes = await A.evaluate(() => [...document.querySelectorAll('#panneau .ligne-ca > b')].map(x => parseInt(x.textContent.replace(/\D/g, ''), 10)));
  verifier(lignes.length === 5 && lignes.join() === [...e.points].sort((x, y) => y - x).join(), 'classement dans l’ordre des briques : ' + lignes.join(', '));
  await capture(A, '10-fin', 3000);
  await appuyer(A, '^Rejouer$');
  e = await phase('salle');
  verifier(e.points.join() === '0,0,0,0,0' && e.nb_coups === 3, 'Rejouer relance une partie à cinq');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([x, q]) => console.log(x.padEnd(6), q));
  const echecs = resultats.filter(x => x[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
