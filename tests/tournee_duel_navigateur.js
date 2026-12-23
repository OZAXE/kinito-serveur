// La Tournée : un vrai duel sur deux téléphones, puis « Distribue » (3 joueurs).
//
// Prérequis : serveur d'essai (127.0.0.1:8000) et site (localhost:8765), voir ci_navigateur.sh.
// Usage : node tests/tournee_duel_navigateur.js [dossier_captures]
//
// Pour chaque jeu de duel :
//   1. le duel s'ouvre en plein écran chez les deux duellistes, pas chez le troisième ;
//   2. il se joue au doigt, les deux scores arrivent, le résultat s'affiche chez les trois ;
//   3. le troisième choisit qui boit ses deux gorgées, et elles sont comptées ;
//   4. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/', API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const JEUX = ['degaine', 'tape_tonneau', 'chrono_mousse', 'flechettes', 'remplis_pinte'];
const pause = ms => new Promise(r => setTimeout(r, ms));
const etat = async code => (await fetch(`${API}/test/etat/${code}`)).json();
async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { const r = await test(); if (r) return r; await pause(150); }
  throw new Error('délai dépassé : ' + quoi);
}

(async () => {
  // Le site publié peut ne pas encore connaître les duels (le serveur est fusionné avant lui).
  if (!/tr_duel/.test(await (await fetch(SITE + 'tournee-3d-jeu.html')).text())) {
    console.log("OK : site d'avant les vrais duels, rien à essayer.");
    return;
  }
  const navigateurs = [], erreurs = [], resultats = [], pages = [];
  const verifier = (cond, quoi) => { resultats.push([cond ? 'OK' : 'ÉCHEC', quoi]); };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  for (let k = 0; k < 3; k++) {
    const n = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
    navigateurs.push(n);
    const ctx = await n.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: CAPTURES ? 2 : 1, hasTouch: true, isMobile: true });
    await equiper(ctx, { dessiner: !!CAPTURES });
    // Les grandes annonces ne restent que 2 s : on garde leur texte.
    await ctx.addInitScript(() => {
      window.__annonces = [];
      new MutationObserver(l => l.forEach(m => m.addedNodes.forEach(n => {
        if (n.classList && n.classList.contains('annonce-tr')) window.__annonces.push(n.textContent);
      }))).observe(document, { childList: true, subtree: true });
    });
    const p = await ctx.newPage();
    p.setDefaultNavigationTimeout(120000);
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    pages.push(p);
  }
  const [A, B, C] = pages;
  let code;
  for (const [k, nom] of ['Alice', 'Bruno', 'Chloe'].entries()) {
    const p = pages[k];
    await p.goto(SITE + 'tournee-3d-jeu.html' + (k ? '?salon=' + code : ''));
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: k ? /^Rejoindre$/ : /Cr.er un salon/ }).first().click();
    if (!k) {
      await p.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
      code = await p.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
    }
  }
  await attendreQue(async () => (await etat(code)).joueurs?.length === 3, 20000, 'joueurs dans le salon');
  await pause(800);
  await A.locator('button', { hasText: /^5$/ }).click();
  await A.locator('button', { hasText: /D.marrer la partie/ }).first().click();

  const jouer = async (p, jeu, appui) => {
    await p.waitForSelector('#calque-minijeu canvas', { timeout: 15000 });
    const x = 195, y = 400;
    if (jeu === 'degaine') { await pause(4300); await p.mouse.click(x, y); }
    else if (jeu === 'tape_tonneau') { await pause(3300); for (let k = 0; k < appui; k++) await p.mouse.click(x, y); }
    else if (jeu === 'flechettes') { for (let k = 0; k < 3; k++) { await pause(900); await p.mouse.click(x, y); } }
    else { await pause(500); await p.mouse.move(x, y); await p.mouse.down(); await pause(appui * 200); await p.mouse.up(); }
  };

  for (const [tour, jeu] of JEUX.entries()) {
    await attendreQue(async () => { const e = await etat(code); return e.phase === 'des' && e.tr.tour === tour + 1; }, 90000, 'dés du tour ' + (tour + 1));
    await pause(500);
    verifier((await (await fetch(`${API}/test/tr_duel/${code}/${jeu}`)).json()).ok, jeu + ' : duel lancé');
    await Promise.all([A, B].map(p => p.waitForSelector('#calque-minijeu.ouvert')));
    verifier(!(await C.locator('#calque-minijeu.ouvert').count()), jeu + ' : plein écran chez les deux duellistes seulement');
    if (!tour) { await pause(400); await capture(A, '1-duel-consignes'); await capture(C, '2-duel-spectateur'); }
    await Promise.all([jouer(A, jeu, 5), jouer(B, jeu, 9)]);
    const fin = await attendreQue(async () => { const e = await etat(code); return e.phase !== 'duel' && e.tr; }, 30000, 'fin du duel');
    const r = fin.duel.resultat;
    verifier(r.scores.every(s => s !== null), jeu + ' : les deux scores arrivent (' + r.scores.join(' contre ') + ')');
    if (r.gagnant !== null) verifier(fin.pieces[r.gagnant] === 15 && fin.pieces[r.perdant] === 5, jeu + ' : 5 pièces changent de main');
    if (!tour) {
      await C.waitForFunction(() => /boit|Match nul/.test(document.getElementById('panneau').innerText));
      await capture(C, '3-duel-resultat');
      await capture(A, '4-duel-annonce');
    }
    // Chloe distribue : une gorgée chacun, sauf au deuxième tour (les deux pour Bruno).
    await C.waitForSelector('#panneau [data-cible="1"]');
    if (!tour) await capture(C, '5-distribue');
    const cibles = tour === 1 ? [1, 1] : [0, 1];
    const g = (await etat(code)).tr.gorgees;
    for (const k of cibles) {
      await C.evaluate(k => document.querySelector('#panneau [data-cible="' + k + '"]').click(), k);
      await pause(150);
      if (!tour && k === 0) await capture(C, '6-distribue-une');
    }
    const servi = await attendreQue(async () => { const e = await etat(code); return e.tr.distributions['2'] && e.tr; }, 10000, 'distribution');
    verifier(JSON.stringify(servi.distributions['2']) === JSON.stringify(cibles)
      && [0, 1, 2].every(k => servi.gorgees[k] - g[k] === cibles.filter(c => c === k).length), jeu + ' : les gorgées choisies sont comptées');
    if (!tour) { await pause(600); await capture(B, '7-distribue-recu'); }
    // Le mini-jeu du tour se passe tout seul (personne ne joue), puis tour suivant.
    if (tour === JEUX.length - 1) break;
    await attendreQue(async () => (await etat(code)).phase === 'minijeu', 20000, 'mini-jeu');
    await attendreQue(async () => (await etat(code)).phase !== 'minijeu', 90000, 'résultats');
    await Promise.all(pages.map(p => p.waitForFunction(() => {
      const b = [...document.querySelectorAll('#panneau button')].find(x => /Tour suivant/.test(x.textContent));
      if (b) b.click();
      return !!b;
    }, null, { timeout: 9000 }).catch(() => {})));
  }
  const annonces = await Promise.all(pages.map(p => p.evaluate(() => window.__annonces.join(' | '))));
  verifier(/Duel perdu/.test(annonces[0]) && /Duel gagné/.test(annonces[1]) && /Bruno gagne/.test(annonces[2]), 'le duel est annoncé à chacun');
  verifier(/Chloe distribue.*[Tt]u bois 2/.test(annonces[1]) && /Tu distribues/.test(annonces[2]), 'celui qui boit est prévenu');
  verifier(erreurs.length === 0, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  for (const n of navigateurs) await n.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
