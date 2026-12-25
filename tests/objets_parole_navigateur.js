// Objets de Grande Soirée des jeux de parole, joués depuis de vraies pages (4 joueurs).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/objets_parole_navigateur.js [dossier_captures]
//
// Une soirée de quatre jeux : Juste Pinte, Qui de nous, Undercover, Mime. Dans chacun, Bruno
// a l'objet du jeu en poche. On vérifie :
//   1. l'onglet s'éclaire au bon moment, et l'objet part depuis la fiche ;
//   2. la page montre l'effet, à lui seul ou à toute la table selon l'objet ;
//   3. l'objet quitte la poche ; aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const attendre = ms => new Promise(r => setTimeout(r, ms));
async function etat(code) { return (await fetch(`${API}/test/etat/${code}`)).json(); }

async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) {
    const r = await test();
    if (r) return r;
    await attendre(250);
  }
  throw new Error('délai dépassé : ' + quoi);
}

(async () => {
  if (!await pagePubliee(SITE + 'commun/objets-jeu.js')) { console.log('Les objets ne sont pas encore sur ce site : rien à tester.'); return; }
  const erreurs = [], resultats = [], navigateurs = [];
  const verifier = (cond, quoi) => { resultats.push([cond ? 'OK' : 'ÉCHEC', quoi]); console.log((cond ? 'OK    ' : 'ÉCHEC ') + quoi); };
  const nouvelle = async () => {
    const navigateur = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
    navigateurs.push(navigateur);
    const ctx = await navigateur.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, hasTouch: true, isMobile: true });
    await equiper(ctx, { dessiner: !!CAPTURES });
    const p = await ctx.newPage();
    p.setDefaultNavigationTimeout(120000);
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    return p;
  };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  const dire = (p, msg) => p.evaluate(m => Soiree.envoyerTable(m), msg);
  // L'onglet et la fiche vivent dans leur propre arbre (shadow root) : Playwright y entre tout seul.
  const onglet = p => p.locator('#objets-jeu .onglet.pret');

  const noms = ['Alice', 'Bruno', 'Chloe', 'David'];
  const pages = await Promise.all(noms.map(nouvelle));
  const [A, B, C] = pages;
  await A.goto(SITE + 'justepinte-3d-jeu.html');
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: /Cr.er un salon/ }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < pages.length; k++) {
    await pages[k].goto(SITE + 'justepinte-3d-jeu.html?salon=' + code);
    await pages[k].fill('#pseudo', noms[k]);
    await pages[k].locator('button', { hasText: /^Rejoindre$/ }).first().click();
  }
  await attendreQue(async () => (await etat(code)).joueurs?.filter(j => !j.parti).length === 4, 20000, 'joueurs dans le salon');

  const JEUX = ['justepinte', 'quidenous', 'undercover', 'mime'];
  await dire(A, { type: 'gs_creer' });
  await attendre(500);
  await dire(A, { type: 'gs_regler', nb_jeux: 4, programme: JEUX });
  await dire(A, { type: 'gs_lancer' });

  // Le jeu suivant démarre, les quatre pages y sont, et Bruno reçoit son objet.
  const lancer = async (jeu, objet) => {
    await attendreQue(async () => {
      if ((await etat(code)).jeu === jeu) return true;
      await dire(A, { type: 'gs_lancer' }).catch(() => {});      // depuis la pause ; sans effet ailleurs
      for (const p of pages) await dire(p, { type: 'gs_pret', oui: true }).catch(() => {});
      return false;
    }, 60000, jeu + ' lancé');
    for (const p of pages) {
      await p.waitForURL(u => u.pathname.includes(jeu), { timeout: 60000 });
      await p.waitForFunction(() => window.Soiree && Soiree.envoyerTable && window.ObjetsJeu);
    }
    await attendreQue(async () => (await etat(code)).joueurs.filter(j => !j.parti).length === 4, 60000, 'les quatre dans ' + jeu);
    const r = await (await fetch(`${API}/test/gs_poche/${code}/Bruno?objets=${objet}`)).json();
    verifier(r.ok, jeu + ' : la soirée lance le jeu, Bruno a son objet');
  };
  const utiliser = async (nom, cible) => {
    await onglet(B).waitFor();
    await onglet(B).evaluate(b => b.click());
    await B.locator('#objets-jeu .fiche').waitFor();
    await attendre(450);
    await capture(B, nom + '-fiche');
    await B.locator('#objets-jeu .liste button', { hasText: cible || /^Utiliser$/ }).evaluate(b => b.click());
    await B.waitForFunction(() => !document.getElementById('objets-jeu'));
    verifier(true, nom + ' : l’objet part et quitte la poche');
  };
  const finir = async () => { await fetch(`${API}/test/gs_finir/${code}`); };
  const texte = p => p.evaluate(() => document.body.innerText);

  // --- Le Juste Pinte ---
  await lancer('justepinte', 'justepinte_fourchette');
  await B.locator('#reponse').waitFor();
  await utiliser('justepinte');
  await B.locator('.ma-reponse', { hasText: /Entre .+ et .+/ }).waitFor();
  verifier(true, 'Bruno voit deux bornes : ' + (await B.locator('.ma-reponse').innerText()));
  verifier(!/Entre .+ et /.test(await C.locator('#panneau').innerText()), 'Chloe ne voit rien');
  await capture(B, 'justepinte-effet');
  await finir();

  // --- Qui de nous ? ---
  await lancer('quidenous', 'quidenous_secours');
  await B.locator('.tuile.cible').first().waitFor();
  await utiliser('quidenous', 'Moi');
  await B.locator('.mon-vote', { hasText: 'Second pari' }).waitFor();
  verifier(/Second pari : toi/.test(await B.locator('.mon-vote').innerText()), 'Bruno voit son second pari, sur lui-même');
  verifier(!/Second pari/.test(await texte(C)), 'Chloe ne le voit pas');
  await capture(B, 'quidenous-effet');
  // Tous désignent Bruno, qui a parié sur Alice : son second pari le sauve.
  for (let k = 0; k < 4; k++) await dire(pages[k], { type: 'qn_voter', cible: k === 1 ? 0 : 1, pari: k === 1 ? 0 : 2 });
  await B.locator('table.bilan').waitFor();
  verifier(/✓ Alice ou Bruno/.test(await B.locator('table.bilan').innerText()), 'le bilan montre ses deux paris, gagnants');
  verifier((await etat(code)).qn.points[1] === 1, 'un point');
  await capture(B, 'quidenous-bilan');
  await finir();

  // --- Undercover ---
  await lancer('undercover', 'undercover_encore');
  for (const p of pages) await dire(p, { type: 'uc_pret' });
  await B.locator('.ordre').waitFor();
  verifier(await B.locator('.ordre span').count() === 4, 'quatre indices prévus');
  await utiliser('undercover', 'Chloe');
  await C.waitForFunction(() => document.querySelectorAll('.ordre span').length === 5);
  verifier(/5\. toi/.test(await C.locator('.ordre').innerText()), 'Chloe voit qu’elle reparle en dernier');
  await capture(C, 'undercover-effet');
  await finir();

  // --- Le Mime du comptoir ---
  await lancer('mime', 'mime_rallonge');
  await dire(A, { type: 'mm_lancer' });
  // On fait jouer l'équipe de Bruno : si l'autre commence, son tour passe.
  const jouer = async () => {
    await attendreQue(async () => (await etat(code)).phase === 'pret', 20000, 'un tour prêt');
    const e = (await etat(code)).mm;
    await dire(pages[e.joueur], { type: 'mm_commencer' });
    await attendreQue(async () => (await etat(code)).phase === 'tour', 10000, 'le tour');
    return e;
  };
  let e = await jouer();
  if (e.equipes[1] !== e.equipe) {
    await attendre(800);
    verifier(await onglet(B).count() === 0, 'pendant le tour des autres, l’onglet reste éteint');
    await fetch(`${API}/test/mm_sonner/${code}`);
    e = await jouer();
  }
  await onglet(B).waitFor();
  await utiliser('mime');
  await A.locator('#rappel', { hasText: /Bruno donne 10 secondes de plus/ }).waitFor();
  verifier(true, 'toute la table voit la rallonge');
  await capture(pages[e.joueur], 'mime-effet');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.join(' | ') : ''));
  for (const n of navigateurs) await n.close();
  const rates = resultats.filter(r => r[0] !== 'OK').length;
  console.log(rates ? rates + ' ÉCHEC(S)' : 'TOUT EST BON');
  process.exit(rates ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
