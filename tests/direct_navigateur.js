// La Tournée : voir les autres en direct pendant les mini-jeux, à 8.
//
// Prérequis : serveur d'essai (127.0.0.1:8000) et site (localhost:8765), voir ci_navigateur.sh.
// Usage : node tests/direct_navigateur.js [dossier_captures]
//
// Deux vraies pages et six téléphones simulés (de simples connexions) :
//   1. la bande montre les sept autres, sans couvrir le mini-jeu ni dépasser de l'écran ;
//   2. le score d'une page arrive sur l'autre pendant le jeu ; un raté fait grimacer, le premier porte la couronne ;
//   3. connexion coupée en plein jeu : le mini-jeu continue, puis la bande se remet à jour ;
//   4. qui a fini suit les autres depuis la table ; en équipes, les camps sont séparés ;
//   5. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/', API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const AMIS = ['Chloé', 'Maxime', 'Inès', 'Théo', 'Jean-Baptiste', 'Zoé'];
const pause = ms => new Promise(r => setTimeout(r, ms));
const lire = async chemin => (await fetch(API + chemin)).json();
const etat = code => lire('/test/etat/' + code);
async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { const r = await test(); if (r) return r; await pause(100); }
  throw new Error('délai dépassé : ' + quoi);
}

(async () => {
  if (!await pagePubliee(SITE + 'commun/minijeux/direct.js')) { console.log("OK : site d'avant le direct, rien à essayer."); return; }
  const erreurs = [], resultats = [], pages = [], navigateurs = [];
  const verifier = (cond, quoi) => { resultats.push([cond ? 'OK' : 'ÉCHEC', quoi]); };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  for (const viewport of [{ width: 390, height: 844 }, { width: 360, height: 600 }]) {
    const n = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
    navigateurs.push(n);
    const ctx = await n.newContext({ viewport, deviceScaleFactor: CAPTURES ? 2 : 1, hasTouch: true, isMobile: true });
    await equiper(ctx);
    const p = await ctx.newPage();
    p.setDefaultNavigationTimeout(120000);
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    pages.push(p);
  }
  const [A, B] = pages;
  let code;
  for (const [k, nom] of ['Alice', 'Bruno'].entries()) {
    const p = pages[k];
    await p.goto(SITE + 'tournee-3d-jeu.html' + (k ? '?salon=' + code : ''));
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: k ? /^Rejoindre$/ : /Cr.er un salon/ }).first().click();
    if (!k) {
      await p.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
      code = await p.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
    }
  }
  await attendreQue(async () => (await etat(code)).joueurs?.length === 2, 20000, 'les deux pages');
  const amis = [];
  for (const nom of AMIS) {
    const ws = new WebSocket(API.replace('http', 'ws') + '/ws/' + code + '/' + encodeURIComponent(nom));
    const ami = { ws, recus: [], dire: m => ws.send(JSON.stringify(m)) };
    ws.onmessage = e => { const m = JSON.parse(e.data); if (m.type === 'tr_direct') ami.recus.push(m); };
    await new Promise((ok, ko) => { ws.onopen = ok; ws.onerror = ko; });
    amis.push(ami);
  }
  await attendreQue(async () => (await etat(code)).joueurs.length === 8, 20000, 'huit joueurs');
  await pause(500);
  await A.locator('button', { hasText: /^5$/ }).click();
  await A.locator('button', { hasText: /D.marrer la partie/ }).first().click();
  await attendreQue(async () => (await etat(code)).phase === 'des', 30000, 'les dés');
  await pause(1500);

  const lancer = async (jeu, equipes = 0) => {
    const r = await lire('/test/tr_minijeu/' + code + '/' + jeu + '?equipes=' + equipes);
    await Promise.all(pages.map(p => p.waitForSelector('#calque-minijeu.ouvert .bande-direct')));
    return r;
  };
  const score = (p, i) => p.locator('#calque-minijeu .pote[data-joueur="' + i + '"] b').textContent({ timeout: 5000 });
  const classes = (p, i) => p.locator('#calque-minijeu .pote[data-joueur="' + i + '"]').getAttribute('class', { timeout: 5000 });
  const parler = (graine, k, b) => amis[k].dire({ type: 'tr_direct', cle: graine, b });
  const finir = async () => {
    amis.forEach(a => a.dire({ type: 'tr_score', score: 5 }));
    await attendreQue(async () => (await etat(code)).phase === 'resultats', 90000, 'résultats');
    await pause(800);
  };

  // --- Tape-Tonneau : deux pages qui tapent, six amis qui avancent.
  let { graine } = await lancer('tape_tonneau');
  verifier(await A.locator('#calque-minijeu .pote').count() === 7, 'les sept autres sont dans la bande dès les consignes');
  await Promise.all(pages.map(p => p.waitForSelector('#calque-minijeu canvas')));
  for (const [k, p] of pages.entries()) {
    const m = await p.evaluate(() => {
      const r = s => document.querySelector(s).getBoundingClientRect();
      const b = r('#calque-minijeu .bande-direct'), c = r('#calque-minijeu canvas');
      return { dessous: c.top >= b.bottom - 0.5, plein: Math.abs(c.bottom - innerHeight) < 1,
        dedans: [...document.querySelectorAll('#calque-minijeu .pote')].every(j => {
          const x = j.getBoundingClientRect(), s = j.querySelector('svg').getBoundingClientRect(), t = j.querySelector('b').getBoundingClientRect();
          return x.left >= 0 && x.right <= innerWidth && s.left >= x.left - 1 && t.right <= x.right + 1
            && j.querySelector('span').getBoundingClientRect().bottom <= b.bottom;
        }) };
    });
    verifier(m.dessous && m.plein && m.dedans, 'la bande ne couvre pas le jeu et tient dans l\'écran (page ' + (k + 1) + ')');
  }
  await pause(3200);
  const bouger = (async () => {
    for (let t = 1; t <= 10; t++) { amis.forEach((a, k) => parler(graine, k, { v: t * (3 + k) })); await pause(250); }
  })();
  for (let k = 0; k < 9; k++) { await A.mouse.click(195, 400); await pause(120); }
  await attendreQue(async () => await score(B, 0) === '9', 4000, 'le score d\'Alice chez Bruno');
  verifier(true, 'le score d\'une page arrive sur l\'autre pendant le jeu');
  await bouger;
  await attendreQue(async () => await score(A, 7) === '80', 3000, 'le dernier score de Zoé');
  verifier(/mene/.test(await classes(A, 7)), 'le premier porte la couronne');
  verifier(amis[0].recus.length > 3 && amis[0].recus.every(m => !('2' in m.j)), 'chacun ne reçoit que les autres');
  parler(graine, 1, { v: 40, e: 1 });
  await attendreQue(async () => /aie/.test(await classes(A, 3)), 2000, 'la grimace');
  verifier(true, 'un raté fait grimacer');
  await capture(A, '1-tape-tonneau'); await capture(B, '1-tape-tonneau-petit');
  await finir();

  // --- Coupure en plein jeu : le mini-jeu ne s'arrête pas.
  ({ graine } = await lancer('sol_glissant'));
  await A.waitForSelector('#calque-minijeu canvas');
  await A.evaluate(() => { window.__toile = document.querySelector('#calque-minijeu canvas'); });
  parler(graine, 0, { v: 30 }); parler(graine, 2, { v: 55 });
  await attendreQue(async () => await score(A, 4) === '55', 5000, 'avant la coupure');
  await lire('/test/couper/' + code + '/Alice');
  parler(graine, 0, { v: 77 }); parler(graine, 4, { v: 91 });
  await attendreQue(async () => await score(A, 2) === '77', 15000, 'la bande après la coupure');
  verifier(await score(A, 6) === '91', 'après une coupure, la bande se remet à jour');
  verifier(await A.evaluate(() => window.__toile.isConnected), 'le mini-jeu n\'a pas été relancé par la coupure');
  await capture(A, '2-sol-glissant'); await capture(B, '2-sol-glissant-petit');
  amis[5].dire({ type: 'tr_score', score: 123 });
  await attendreQue(async () => await score(A, 7) === '123' && /fini/.test(await classes(A, 7)), 4000, 'le score final');
  verifier(true, 'un score final est marqué comme fini');
  // Alice et Bruno finissent (le plateau tombe ou le temps passe) : ils suivent la fin depuis la table.
  await A.waitForFunction(() => !document.querySelector('#calque-minijeu.ouvert'), null, { timeout: 60000 });
  await A.waitForSelector('#panneau .bande-direct .pote');
  verifier(await A.locator('#panneau .bande-direct .pote').count() === 8, 'qui a fini suit tout le monde depuis la table');
  const envoye = (await A.locator('#panneau').innerText()).match(/envoyé : (\d+)/)[1];
  verifier(await A.locator('#panneau .pote[data-joueur="0"] b').textContent() === envoye, 'mon propre score final y est juste');
  await pause(700);
  await capture(A, '3-a-la-table');
  await finir();

  // --- En équipes.
  const r = await lancer('tape_tonneau', 1);
  const ordre = await A.locator('#calque-minijeu .pote').evaluateAll(l => l.map(j => +j.dataset.joueur));
  const mienne = r.equipes.find(e => e.includes(0)).filter(i => i !== 0);
  await A.waitForSelector('#calque-minijeu canvas');
  amis.forEach((a, k) => parler(r.graine, k, { v: [12, 31, 8, 27, 19, 22][k] }));
  await pause(900);
  verifier(JSON.stringify(ordre.slice(0, mienne.length).sort()) === JSON.stringify([...mienne].sort()), 'en équipes, la mienne est à gauche');
  await capture(A, '4-equipes');
  verifier(erreurs.length === 0, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));

  amis.forEach(a => a.ws.close());
  for (const n of navigateurs) await n.close();
  resultats.forEach(([x, q]) => console.log(x.padEnd(6), q));
  const echecs = resultats.filter(x => x[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
