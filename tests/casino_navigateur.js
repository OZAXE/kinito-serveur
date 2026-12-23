// Tournoi au Casino dans de vrais navigateurs (3 joueurs).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/casino_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. les réglages (tournoi, corsé) partent avec le lancement ;
//   2. au blackjack, tout le monde a ses boutons en même temps, et le dernier
//      siège peut jouer le premier ;
//   3. un joueur seul ne ramène pas la table au hall, deux sur trois si ;
//   4. au poker, les blinds montées sont affichées ;
//   5. à la fin du temps, le tournoi montre son classement et « Rejouer » relance ;
//   6. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const attendre = ms => new Promise(r => setTimeout(r, ms));
const lire = async (chemin) => (await fetch(API + chemin)).json();
const etat = (code) => lire('/test/etat/' + code);

async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) {
    const r = await test();
    if (r) return r;
    await attendre(200);
  }
  throw new Error('délai dépassé : ' + quoi);
}

(async () => {
  const navigateurs = [];
  const erreurs = [];
  const resultats = [];
  const verifier = (cond, quoi) => { resultats.push(!!cond); console.log((cond ? 'OK    ' : 'ÉCHEC ') + quoi); };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  const noms = ['Alice', 'Bruno', 'Chloe'];
  const pages = [];
  for (const nom of noms) {
    const navigateur = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
    navigateurs.push(navigateur);
    const ctx = await navigateur.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, hasTouch: true, isMobile: true });
    await equiper(ctx, { dessiner: !!CAPTURES });
    const p = await ctx.newPage();
    p.setDefaultTimeout(30000);
    p.on('pageerror', e => erreurs.push(nom + ' : ' + e.message));
    pages.push(p);
  }
  const [A, B, C] = pages;
  // Appuie dans la page, sans que le panneau reconstruit au même moment fasse rater le clic.
  const appuyer = (p, re) => p.evaluate((src) => {
    document.querySelectorAll('.res-voile').forEach(v => v.click());
    const b = [...document.querySelectorAll('#panneau button')].find(x => new RegExp(src).test(x.textContent) && !x.disabled);
    if (b) b.click();
    return !!b;
  }, re.source);
  const appuyerQuandPret = (p, re) => attendreQue(() => appuyer(p, re), 20000, 'bouton ' + re.source);
  const voit = (p, re) => p.evaluate(src => new RegExp(src).test(document.getElementById('panneau').innerText), re.source);

  await A.goto(SITE + 'casino-3d-jeu.html');
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: /Cr.er un salon/ }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (const [k, p] of [[1, B], [2, C]]) {
    await p.goto(SITE + 'casino-3d-jeu.html?salon=' + code);
    await p.fill('#pseudo', noms[k]);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }

  // 1. Réglages.
  await A.locator('.mode:not(.inactif)', { hasText: 'Tournoi' }).click();
  await A.locator('.mode', { hasText: 'Corsé' }).click();
  await capture(A, '1-reglages');
  await appuyerQuandPret(A, /Ouvrir le casino/);
  const debut = await attendreQue(async () => (await etat(code)).cs, 15000, 'casino ouvert');
  verifier(debut.intensite === 'corse' && debut.tournoi && debut.tournoi.fin === null, 'le tournoi corsé est lancé, son chrono attend la première table');

  // 2. Blackjack, tous ensemble. Un blackjack servi (1 fois sur 21) finit une main sans jouer : on refait un coup.
  await A.locator('.table-jeu', { hasText: 'Blackjack' }).click();
  let ensemble = false, premier = false;
  for (let essai = 0; essai < 6 && !ensemble; essai++) {
    await attendreQue(async () => (await etat(code)).phase === 'mises', 30000, 'mises ouvertes');
    for (const p of pages) await appuyerQuandPret(p, /^Miser/);
    await attendreQue(async () => (await etat(code)).cs.mises.every(m => m > 0), 10000, 'les trois mises');
    for (const p of pages) await appuyerQuandPret(p, /^Prêt/);
    const e = await attendreQue(async () => { const x = await etat(code); return x.phase !== 'mises' && x; }, 10000, 'donne');
    if (e.phase === 'jeu' && e.cs.courantes.every(h => h !== null)) {
      ensemble = await attendreQue(async () => (await Promise.all(pages.map(p => voit(p, /Rester/)))).every(Boolean), 15000, 'Rester sur les trois écrans');
      await capture(A, '2-blackjack-ensemble');
      await appuyerQuandPret(C, /^Rester/);
      premier = await attendreQue(async () => { const x = await etat(code); return x.phase === 'jeu' && x.cs.courantes[2] === null && x.cs.courantes[0] !== null; }, 8000, 'Chloe a joué avant Alice');
      await attendreQue(() => voit(C, /On attend/), 8000, 'Chloe attend les autres');
      await capture(C, '3-blackjack-attente');
    }
    await attendreQue(async () => {
      for (const p of pages) await appuyer(p, /^Rester/);
      return (await etat(code)).phase !== 'jeu';
    }, 20000, 'fin du coup');
  }
  verifier(ensemble, 'au blackjack, les trois joueurs ont leurs boutons en même temps');
  verifier(premier, '  et le dernier siège joue sans attendre son tour');

  // 3. Le vote pour le hall.
  await attendreQue(async () => (await etat(code)).phase === 'mises', 30000, 'nouveau coup');
  await appuyerQuandPret(A, /Hall/);
  await attendreQue(() => voit(B, /Hall 1\/2/), 10000, 'la voix d Alice se voit');
  verifier((await etat(code)).phase === 'mises', 'une seule voix ne ramène pas la table au hall');
  await capture(B, '4-vote-hall');
  await appuyerQuandPret(B, /Hall/);
  verifier(await attendreQue(async () => (await etat(code)).phase === 'hall', 10000, 'retour au hall'), 'deux voix sur trois, si');

  // 4. Poker, neuf minutes plus tard.
  verifier((await lire(`/test/cs_avancer/${code}/540`)).ok, 'le chrono du tournoi court');
  await attendreQue(() => voit(C, /hall/i), 10000, 'Chloe au hall');
  await C.locator('.table-jeu', { hasText: 'Poker' }).click();
  await attendreQue(async () => (await etat(code)).cs.table === 'poker', 10000, 'poker');
  verifier(JSON.stringify((await etat(code)).cs.blinds) === '[30,60]', 'les blinds sont montées à 30/60');
  verifier(await attendreQue(() => voit(A, /Blinds 30\/60, puis 50\/100/), 15000, 'blinds affichées'), '  et la page l’annonce');
  await capture(A, '5-poker-blinds');

  // 5. Fin du temps : le coup en cours se finit, puis le classement.
  await lire(`/test/cs_avancer/${code}/700`);
  await attendreQue(async () => {
    for (const p of pages) await appuyer(p, /^Se coucher/);
    return (await etat(code)).phase === 'fin';
  }, 40000, 'fin du tournoi');
  for (const p of pages) await attendreQue(() => voit(p, /tournoi/i), 15000, 'écran de fin');
  await fermerResultat(A);
  await capture(A, '6-fin');
  const fin = (await etat(code)).cs.tournoi;
  verifier(fin.gagnants.length > 0 && await voit(A, /👑/), 'le tournoi a un vainqueur, couronné au classement');
  await appuyerQuandPret(A, /^Rejouer/);
  await attendreQue(async () => (await etat(code)).phase === 'hall', 15000, 'relance');
  const neuf = (await etat(code)).cs;
  verifier(neuf.tournoi && neuf.jetons.every(j => j === 1000) && neuf.intensite === 'corse', '« Rejouer » relance un tournoi avec les mêmes réglages');
  await attendreQue(async () => (await Promise.all(pages.map(p => voit(p, /Roulette/)))).every(Boolean), 15000, 'le hall sur les trois écrans');

  // 6. Erreurs.
  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + [...new Set(erreurs)].join(' | ') : ''));
  for (const n of navigateurs) await n.close();
  process.exit(resultats.every(Boolean) ? 0 : 1);
})().catch(e => { console.error('ÉCHEC ' + e.message); process.exit(1); });
