// La Tournée : les trois mini-jeux à jouer ensemble, sur quatre téléphones.
//
// Prérequis : serveur d'essai (127.0.0.1:8000) et site (localhost:8765), voir ci_navigateur.sh.
// Usage : node tests/tournee_ensemble_navigateur.js [dossier_captures]
//
//   1. Le Barman bavard : deux duos ; le premier sert ses bouteilles, l'autre ne fait rien et boit ;
//   2. Tir à la corde : deux contre deux ; ceux qui tapent battent ceux qui dorment ;
//   3. Le Patron : les voleurs gardent le doigt appuyé, le Patron se retourne et les attrape ;
//   4. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/', API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const pause = ms => new Promise(r => setTimeout(r, ms));
const etat = async code => (await fetch(`${API}/test/etat/${code}`)).json();
async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { const r = await test(); if (r) return r; await pause(150); }
  throw new Error('délai dépassé : ' + quoi);
}

(async () => {
  // Le site publié peut ne pas encore connaître ces jeux (le serveur est fusionné avant lui).
  if (!(await fetch(SITE + 'commun/minijeux/barman_bavard.js')).ok) {
    console.log("OK : site d'avant les mini-jeux à jouer ensemble, rien à essayer.");
    return;
  }
  const navigateurs = [], erreurs = [], resultats = [], pages = [];
  const verifier = (cond, quoi) => { resultats.push([cond ? 'OK' : 'ÉCHEC', quoi]); };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  for (let k = 0; k < 4; k++) {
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
  const [A] = pages;
  let code;
  for (const [k, nom] of ['Alice', 'Bruno', 'Chloe', 'David'].entries()) {
    const p = pages[k];
    await p.goto(SITE + 'tournee-3d-jeu.html' + (k ? '?salon=' + code : ''));
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: k ? /^Rejoindre$/ : /Cr.er un salon/ }).first().click();
    if (!k) {
      await p.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
      code = await p.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
    }
  }
  await attendreQue(async () => (await etat(code)).joueurs?.length === 4, 20000, 'joueurs dans le salon');
  await pause(800);
  await A.locator('button', { hasText: /^5$/ }).click();
  await A.locator('button', { hasText: /D.marrer la partie/ }).first().click();

  const texteConsignes = p => p.evaluate(() => (document.querySelector('#calque-minijeu .consignes') || {}).innerText || '');
  const lancer = async (jeu, tour, duree) => {
    await attendreQue(async () => { const e = await etat(code); return e.phase === 'des' && e.tr.tour === tour; }, 60000, 'dés du tour ' + tour);
    await pause(400);
    verifier((await (await fetch(`${API}/test/tr_minijeu/${code}/${jeu}?duree=${duree}`)).json()).ok, jeu + ' : lancé');
    await Promise.all(pages.map(p => p.waitForSelector('#calque-minijeu.ouvert')));
    await pause(300);
    await capture(A, jeu + '-1-consignes');
    const consignes = await texteConsignes(A);
    await Promise.all(pages.map(p => p.waitForSelector('#calque-minijeu canvas', { timeout: 20000 })));
    return { mj: (await etat(code)).tr.minijeu, consignes };
  };
  const captureTous = async nom => { if (CAPTURES) for (const [k, p] of pages.entries()) await capture(p, nom + '-' + 'ABCD'[k]); };
  const resultat = async (jeu, delai) => {
    const e = await attendreQue(async () => { const x = await etat(code); return x.phase === 'resultats' && x.tr; }, delai, jeu + ' : résultats');
    await pause(700); await capture(A, jeu + '-4-resultats');
    return e.resultat_minijeu;
  };
  const suivant = () => Promise.all(pages.map(p => p.waitForFunction(() => {
    const b = [...document.querySelectorAll('#panneau button')].find(x => /Tour suivant/.test(x.textContent));
    if (b) b.click();
    return !!b;
  }, null, { timeout: 9000 }).catch(() => {})));
  const boite = p => p.evaluate(() => { const r = document.querySelector('#calque-minijeu canvas').getBoundingClientRect(); return { x: r.left, y: r.top, l: r.width, h: r.height }; });

  // 1. Le Barman bavard.
  {
    const { mj, consignes } = await lancer('barman_bavard', 1, 24);
    verifier(mj.equipes.length === 2 && mj.equipes.every(e => e.length === 2) && /Duo 1/.test(consignes) && /Duo 2/.test(consignes), 'Barman : deux duos, annoncés dans les consignes');
    const duo = mj.equipes[0];
    await Promise.all(duo.map(async i => {
      const p = pages[i], b = await boite(p);
      const recette = await p.evaluate(async ([g, i]) => (await import('./commun/minijeux/barman_bavard.js')).service(g, i).recette, [mj.graine, i]);
      const fh = Math.round((b.h - 60) * 0.4), y0 = 60 + fh + 10, eh = b.h - 60 - fh - 18, te = Math.min(76, eh * 0.2);
      for (const [n, k] of recette.entries()) {
        await p.mouse.click(b.x + 12 + (k % 3 + 0.5) * (b.l - 24) / 3, b.y + y0 + te + (Math.floor(k / 3) + 0.5) * (eh - te) / 3);
        await pause(150);
        if (n === 4) { await pause(700); if (i === duo[0]) await captureTous('barman_bavard-2-jeu'); }
      }
    }));
    const r = await resultat('barman_bavard', 80000);
    const l = Object.fromEntries(r.lignes.map(x => [x.joueur, x]));
    verifier(duo.every(i => l[i].score > 150 && l[i].pieces === 8 && !l[i].boit) && mj.equipes[1].every(i => l[i].score === 0 && l[i].boit > 0), 'Barman : le duo qui sert gagne, l’autre boit');
    await suivant();
  }
  // 2. Tir à la corde.
  {
    const { mj } = await lancer('tir_corde', 2, 18);
    const [a] = mj.equipes;
    const suite = await pages[0].evaluate(async g => (await import('./commun/minijeux/tir_corde.js')).phases(g, 17), mj.graine);
    verifier(suite.length > 3, 'Corde : on tire puis on tient (' + suite.length + ' phases)');
    let vu = false;
    await Promise.all(a.map(async i => {
      const p = pages[i], b = await boite(p), x = b.x + b.l / 2, y = b.y + b.h * 0.82;
      const fin = Date.now() + 9000;
      while (Date.now() < fin) { await p.mouse.click(x, y); await pause(60); if (!vu && Date.now() > fin - 3000) { vu = true; await captureTous('tir_corde-2-jeu'); } }
      await p.mouse.move(x, y); await p.mouse.down();   // puis on tient jusqu'au bout
    }));
    const r = await resultat('tir_corde', 60000);
    for (const i of a) await pages[i].mouse.up();
    verifier(r.bilan_equipes.gagnante === 0 && r.bilan_equipes.moyennes[1] === 0, 'Corde : ceux qui tirent gagnent (' + r.bilan_equipes.moyennes.join(' contre ') + ')');
    await suivant();
  }
  // 3. Le Patron.
  {
    const { mj, consignes } = await lancer('patron', 3, 14);
    const [[chef], voleurs] = mj.equipes;
    verifier(voleurs.length === 3 && /Le Patron/.test(consignes) && /Les voleurs/.test(consignes), 'Patron : un contre trois');
    const pos = await Promise.all(pages.map(boite));
    await pause(3000);
    for (const i of voleurs) { await pages[i].mouse.move(pos[i].x + 190, pos[i].y + pos[i].h * 0.7); await pages[i].mouse.down(); }
    await pause(1500);
    await captureTous('patron-2-siphon');
    // Il se retourne : tous ceux qui tiennent encore sont pris.
    await pages[chef].mouse.click(pos[chef].x + 100, pos[chef].y + pos[chef].h - 60);
    await pause(1000);
    await captureTous('patron-3-pris');
    const r = await resultat('patron', 60000);
    for (const i of voleurs) await pages[i].mouse.up();
    const l = Object.fromEntries(r.lignes.map(x => [x.joueur, x]));
    verifier(r.objectif > 0 && !l[chef].boit && l[chef].pieces === 16 && voleurs.every(i => l[i].score < r.objectif && l[i].boit > 0), 'Patron : il attrape les trois voleurs et gagne (butins ' + voleurs.map(i => l[i].score).join(', ') + ')');
    verifier(l[chef].score >= 30, 'Patron : son téléphone voit les voleurs pris (' + l[chef].score / 10 + ')');
  }
  verifier(erreurs.length === 0, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  for (const n of navigateurs) await n.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
