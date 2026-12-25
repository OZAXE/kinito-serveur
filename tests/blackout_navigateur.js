// Partie complète de Black-out dans de vrais navigateurs (4 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/blackout_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre d'années choisi part avec le lancement, chacun lit la météo annoncée et l'état du réseau ;
//   2. ni prix, ni chantier, ni argent des autres, ni vraie météo n'arrive sur un téléphone avant la clôture ;
//   3. prix au doigt et au curseur, chantier choisi puis annulé, centrale trop chère éteinte, page rechargée ;
//   4. à la clôture, chacun lit son gain (ou le black-out), et les fortunes affichées sont celles du serveur ;
//   5. le graphique dessine toutes les centrales offertes ;
//   6. un retardataire entre et joue tout de suite ;
//   7. la partie va au bout, le classement suit les fortunes, « Rejouer » relance ;
//   8. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const PAGE = 'http://localhost:8765/blackout-3d-jeu.html';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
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
  // Les quatre boutons de construction : 0 solaire, 1 éolien, 2 nucléaire, 3 gaz.
  const construire = async (p, k) => {
    await p.waitForFunction(() => document.querySelectorAll('.chantiers-bl button').length === 4);
    await p.evaluate((n) => document.querySelectorAll('.chantiers-bl button')[n].click(), k);
  };
  const mettre = async (p, prix) => {
    await p.waitForSelector('.prix-bl input');
    await p.evaluate((v) => { const r = document.querySelector('.prix-bl input'); r.value = v; r.dispatchEvent(new Event('input', { bubbles: true })); }, prix);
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
  const phase = (ph, saison) => attendreQue(async () => {
    const e = await etat(code);
    return e.phase === ph && e.bl && (!saison || e.bl.saison === saison - 1) && e.bl;
  }, 100000, ph + ' ' + (saison || ''));
  const ordre = (i, prix, construire) => attendreQue(async () => {
    const b = (await etat(code)).bl;
    return b.prix[i] === prix && (b.ordres[i]?.construire ?? null) === construire;
  }, 10000, noms[i] + ' : ' + prix + ' €, chantier ' + construire);
  const valider = (qui = pages) => Promise.all(qui.map(p => appuyer(p, '^Valider$')));
  const suivant = (qui = pages) => Promise.all(qui.map(p => appuyer(p, 'Saison suivante|Voir le résultat')));

  // 1. Réglage, météo, réseau.
  await appuyer(A, '^3 ans$');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('marche', 1);
  verifier(e.nb_saisons === 12, '3 ans demandés, ' + e.nb_saisons + ' saisons reçues');
  const TITRES = { saison: 'Temps de saison', soleil: 'Grand soleil', vent: 'Vent fort', tempete: 'Tempête', grisaille: 'Grisaille sans vent', froid: 'Vague de froid', canicule: 'Canicule' };
  await Promise.all(pages.map(p => lire(p, TITRES[e.annonce] + ' : annonce')));
  await lire(A, 'La ville veut20 MW');
  verifier(true, 'chacun lit la météo annoncée et ce que la ville veut');

  // 3. Les ordres. Au départ : 60 M€, seul le gaz (50 M€) est à portée.
  verifier(await A.evaluate(() => [...document.querySelectorAll('.chantiers-bl button')].map(b => b.disabled).join()) === 'true,true,true,false', 'trop cher : solaire, éolien et nucléaire sont éteints');
  await mettre(A, 12);
  await construire(A, 3);
  await ordre(0, 12, 3);
  await lire(A, 'En caisse10 M€');
  await construire(A, 3);
  await ordre(0, 12, null);
  await construire(A, 3);
  await appuyer(A, '^\\+$');
  await ordre(0, 13, 3);
  verifier(true, 'curseur, plus, chantier choisi, annulé, repris');
  await A.goto(PAGE + '?salon=' + code);
  await lire(A, 'En caisse10 M€');
  await lire(A, 'Ton prix 13 €');
  verifier(true, 'page rechargée : le prix et le chantier sont toujours là');
  await mettre(B, 9); await mettre(C, 11); await mettre(D, 20);
  await ordre(1, 9, null); await ordre(2, 11, null); await ordre(3, 20, null);
  await capture(A, '1-marche');
  // 2. Rien de secret chez les autres avant la clôture.
  const cles = ['ordres', 'prix', 'argent', 'meteo', 'pic', 'construire'];
  const fuites = pages.flatMap((p, i) => p.recus.filter(m => m.type === 'bl_prive' ? m.index !== i || m.meteo : cles.some(c => c in m)));
  verifier(!fuites.length, 'ni prix, ni chantier, ni argent des autres, ni vraie météo' + (fuites.length ? ' : ' + JSON.stringify(fuites[0]).slice(0, 200) : ''));
  await valider();
  if (CAPTURES) { await phase('cloture', 1); await capture(A, '2-meteo', 900); await capture(A, '3-appel', 2600); }
  e = await phase('bilan', 1);

  // 4 et 5. Le bilan : une première saison à 20 MW demandés pour 23 offerts au mieux.
  const c = e.cloture;
  verifier(c.lances.join() === '3,,,' && e.parcs[0][3] === 2, 'le gaz d’Alice tourne tout de suite');
  if (c.panne) await Promise.all(pages.map(p => lire(p, 'Il manquait ' + (c.demande - c.production) + ' MW')));
  else await Promise.all(pages.map((p, i) => lire(p, c.gains[i] ? '\\+' + c.gains[i] + ' M€' : 'Tu n’as rien gagné')));
  verifier(true, c.panne ? 'black-out annoncé à tous' : 'chacun lit son gain : ' + c.gains.join(', '));
  await lire(B, 'Demandait 20 €');
  const vues = await B.evaluate(() => [...document.querySelectorAll('#joueurs .info')].map(x => parseInt(x.textContent, 10)));
  verifier(vues.join() === e.fortunes.join(), 'fortunes affichées : ' + vues.join(', '));
  const attendues = c.offres.reduce((s, o) => s + (o.vendu > 0) + (o.vendu < o.mw), 0);
  const barres = await B.evaluate(() => document.querySelectorAll('.appel-bl .barre').length);
  verifier(barres === attendues, 'graphique : ' + barres + ' barres pour ' + attendues + ' attendues');
  await capture(A, '4-bilan');

  // 6. Un retardataire.
  await suivant();
  await phase('marche', 2);
  const E = await nouvelle();
  await rejoindre(E, code, 'Emma');
  e = await attendreQue(async () => { const x = (await etat(code)).bl; return x.fortunes.length === 5 && x; }, 20000, 'Emma dans la partie');
  pages.push(E); noms.push('Emma');
  verifier(e.fortunes[4] === Math.min(...e.fortunes), 'Emma reprend une copie de l’entreprise du dernier : ' + e.fortunes[4] + ' M€');
  await mettre(E, 14);
  await ordre(4, 14, null);
  await valider();
  await phase('bilan', 2);

  // 7. Jusqu'au bout : chacun construit ce qu'il peut.
  for (let s = 3; s <= 12; s++) {
    await suivant();
    e = await phase('marche', s);
    if (s === 5) { verifier(!!e.loi, 'deuxième année : une loi'); await lire(A, e.loi.titre); }
    for (const [i, p] of pages.entries()) {
      await attendreQue(() => p.evaluate(() => document.querySelectorAll('.chantiers-bl button').length === 4), 10000, noms[i] + ' voit les chantiers');
      const k = await p.evaluate((n) => { const b = [...document.querySelectorAll('.chantiers-bl button')], l = [n % 4, 0, 1, 3].find(x => !b[x].disabled); if (l !== undefined) b[l].click(); return l; }, s + i);
      if (k !== undefined) await attendreQue(async () => (await etat(code)).bl.ordres[i]?.construire === k, 10000, noms[i] + ' construit');
      await mettre(p, 9 + (s + i) % 5);
    }
    if (s === 8) await capture(A, '5-marche-fournie');
    await attendre(400);
    await valider();
    if (CAPTURES && s === 8) { await phase('cloture', s); await capture(A, '6-appel-fourni', 5200); }
    e = await phase('bilan', s);
    if (s === 8) await capture(A, '7-bilan-fourni');
    if (e.cloture.panne) await capture(A, '8-panne-' + s);
  }
  await suivant();
  e = await attendreQue(async () => { const x = await etat(code); return x.phase === 'fin' && x.bl; }, 15000, 'fin');
  await fermerResultat(A);
  await lire(A, 'Nombre d’années');
  const lignes = await A.evaluate(() => [...document.querySelectorAll('#panneau .ligne-bl b')].map(x => parseInt(x.textContent, 10)));
  verifier(lignes.length === 5 && lignes.join() === [...e.fortunes].sort((x, y) => y - x).join(), 'classement dans l’ordre des fortunes : ' + lignes.join(', '));
  await capture(A, '9-fin', 3000);
  await appuyer(A, '^Rejouer$');
  e = await phase('marche', 1);
  verifier(e.argent.join() === '60,60,60,60,60' && e.nb_saisons === 12, 'Rejouer relance une partie à cinq');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([x, q]) => console.log(x.padEnd(6), q));
  const echecs = resultats.filter(x => x[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
