// Partie complète de La Guerre des comptoirs dans de vrais navigateurs (3 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/comptoirs_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le paquet de douze cartes, composé au doigt, arrive au serveur, et le bouton reste éteint à onze ;
//   2. à trois, un duel et un parieur : son pari part, il suit le duel en direct ;
//   3. une carte se pose en touchant un bar, se reprend, survit à une page rechargée, et part à la révélation ;
//   4. ni main, ni pioche, ni pose, ni paquet des autres n'arrive sur un téléphone ;
//   5. doubler : l'autre voit le panneau, suit, la mise double ; plus tard il abandonne et boit la mise d'avant ;
//   6. les totaux affichés sont ceux du serveur, et le duel va au bout des six tours ;
//   7. un retardataire entre et joue le duel suivant : deux duels en même temps ;
//   8. le classement suit les points, « Rejouer » relance ;
//   9. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const PAGE = 'http://localhost:8765/comptoirs-3d-jeu.html';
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
    p.setDefaultTimeout(40000);
    p.on('pageerror', e => erreurs.push(e.message));
    p.recus = [];
    p.on('websocket', ws => ws.on('framereceived', f => { try { p.recus.push(JSON.parse(f.payload)); } catch (e) { /* pas du JSON */ } }));
    return p;
  };
  const capture = async (p, nom, delai = 1200) => {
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

  const noms = ['Alice', 'Bruno', 'Chloe'];
  const pages = [];
  for (let k = 0; k < 3; k++) pages.push(await nouvelle(!!CAPTURES && k === 0));
  const A = pages[0];
  await A.goto(PAGE);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 3; k++) {
    await rejoindre(pages[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const gc = async () => (await etat(code)).gc;
  const phase = (ph, manche) => attendreQue(async () => {
    const e = await etat(code);
    return e.phase === ph && e.gc && (manche === undefined || e.gc.manche === manche - 1) && e.gc;
  }, 60000, ph + ' ' + (manche || ''));
  // La page est prête à poser au tour t : plus de révélation à l'écran.
  const tour = async (p, t) => {
    await p.waitForFunction(() => { const b = [...document.querySelectorAll('#panneau button')].find(x => /Passer/.test(x.textContent)); if (b) b.click();
      return true; });
    await p.waitForFunction(n => { const b = [...document.querySelectorAll('#panneau button')].find(x => /Passer/.test(x.textContent)); if (b) b.click();
      return document.getElementById('message').textContent === 'Tour ' + n + '/6' && !!document.querySelector('.main-gc'); }, t);
  };
  // Pose la première carte jouable dans le premier bar éclairé ; faux s'il n'y a rien à jouer.
  const poser = (p) => p.evaluate(() => {
    for (const c of [...document.querySelectorAll('.main-gc .carte-gc:not(.posee):not(.chere)')].map((_, k) => k)) {
      const lot = () => [...document.querySelectorAll('.main-gc .carte-gc:not(.posee):not(.chere)')];
      lot()[c].click();
      const b = document.querySelector('.bar-gc.permis');
      if (b) { b.click(); return true; }
      document.querySelector('.main-gc .choisie').click();
    }
    return false;
  });
  const poses = (e, k, c) => e.duels[k].cotes[c].poses;
  const placees = (d, c) => d.cotes[c].places.flat().length;

  // 1. Le paquet.
  await appuyer(A, '^3 duels$');
  // Le niveau, si le site publié le propose déjà ; sinon le serveur prend « moyenne ».
  const niveaux = await A.evaluate(() => { const b = [...document.querySelectorAll('#panneau button')].find(x => x.textContent === 'Hardcore'); if (b) b.click(); return !!b; });
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('compo', 1);
  const annonce = await attendreQue(() => A.recus.find(m => m.type === 'gc_etat'), 10000, 'état reçu');
  verifier(annonce.niveau === (niveaux ? 'hardcore' : 'moyenne'), 'niveau ' + annonce.niveau);
  const doses = annonce.doses;
  verifier(e.nb_manches === 3, '3 duels demandés, ' + e.nb_manches + ' reçus');
  await appuyer(A, 'Foule');
  await A.evaluate(() => document.querySelector('.cartes-gc .choisie').click());
  await lire(A, '11 / 12 cartes');
  verifier(await A.evaluate(() => [...document.querySelectorAll('#panneau button')].find(b => /11 \/ 12/.test(b.textContent)).disabled), 'à onze cartes, le bouton reste éteint');
  await A.evaluate(() => document.querySelector('.cartes-gc [data-id="legende"]').click());
  e = await attendreQue(async () => { const x = await gc(); return x.paquets[0].includes('legende') && x.paquets[0].length === 12 && x; }, 10000, 'paquet d’Alice');
  const ecran = await A.evaluate(() => [...document.querySelectorAll('.cartes-gc .choisie')].map(b => b.dataset.id).sort().join());
  verifier(ecran === [...e.paquets[0]].sort().join(), 'le paquet composé au doigt est celui du serveur');
  await capture(A, '1-paquet');
  await Promise.all(pages.map(p => appuyer(p, 'Prêt pour le duel')));

  // 2. Un duel et un parieur.
  e = await phase('duels', 1);
  const [a, b] = e.duels[0].joueurs, libre = [0, 1, 2].find(i => i !== a && i !== b);
  const P = pages[a], Q = pages[b], R = pages[libre];
  await lire(R, 'Parie sur un gagnant');
  await appuyer(R, '^' + noms[b] + '$');
  e = await attendreQue(async () => { const x = await gc(); return x.paris[libre] && x; }, 10000, 'pari');
  verifier(e.paris[libre].cote === 1, noms[libre] + ' mise sur ' + noms[b]);
  await lire(R, 'Tu as misé sur ' + noms[b]);

  // 3. Poser, reprendre, recharger. Au tour 2 au plus tard, il y a une carte à une ou deux pièces ou rien à jouer.
  let t = 1;
  await tour(P, 1);
  while (!await poser(P)) {
    await appuyer(P, 'Fin du tour'); await tour(Q, t); await appuyer(Q, 'Fin du tour');
    t++;
    await tour(P, t);
  }
  e = await attendreQue(async () => { const x = await gc(); return poses(x, 0, 0).length === 1 && x; }, 10000, 'pose');
  const u = poses(e, 0, 0)[0].u;
  await P.evaluate(() => document.querySelector('.main-gc .posee').click());
  await attendreQue(async () => !poses(await gc(), 0, 0).length, 10000, 'reprise');
  await poser(P);
  await attendreQue(async () => poses(await gc(), 0, 0).length === 1, 10000, 'nouvelle pose');
  await P.goto(PAGE + '?salon=' + code);
  await P.waitForSelector('.main-gc .posee');
  verifier(true, 'carte posée, reprise, reposée, et toujours là après une page rechargée');
  await capture(A, '2-pose');
  verifier(!Q.recus.concat(R.recus).some(m => JSON.stringify(m).includes(String(u))), 'la carte posée en secret n’arrive chez personne d’autre');

  // 5. Doubler, suivre.
  await tour(Q, t);
  await appuyer(P, 'Doubler');
  await lire(Q, noms[a] + ' veut doubler');
  await capture(Q, '3-double');
  await appuyer(Q, 'Je suis');
  e = await attendreQue(async () => { const x = await gc(); return x.duels[0].multiple === 1 && x; }, 10000, 'double suivi');
  verifier(!e.duels[0].peut_doubler[0] && e.duels[0].peut_doubler[1], 'la mise a doublé, c’est à ' + noms[b] + ' de pouvoir relancer');
  await P.waitForFunction(() => /Mise 4/.test(document.getElementById('compteur').textContent));

  // 6. Jusqu'au sixième tour.
  const bus = [0, 0];
  (await gc()).gorgees.forEach((n, i) => { if (i === a) bus[0] = n; if (i === b) bus[1] = n; });
  for (; t <= 6; t++) {
    await Promise.all([P, Q].map(p => tour(p, t)));
    const vus = await P.evaluate(() => [...document.querySelectorAll('.bar-gc')].map(z => [...z.querySelectorAll('.total-gc')].map(x => +x.textContent)));
    const dernier = [...P.recus].reverse().find(m => m.type === 'gc_etat').duels[0].totaux;
    if (!await P.evaluate(() => !!document.querySelector('.main-gc .posee'))) verifier(JSON.stringify(vus.map(([lui, moi]) => [moi, lui])) === JSON.stringify(dernier), 'tour ' + t + ' : totaux affichés ' + JSON.stringify(dernier));
    for (const [p, c] of [[P, 0], [Q, 1]]) {
      let n = poses(await gc(), 0, c).length;
      while (await poser(p)) { n++; await attendreQue(async () => poses(await gc(), 0, c).length === n, 10000, 'pose ' + n); }
    }
    if (t === 6) await capture(A, '4-tour-6');
    await appuyer(P, 'Fin du tour');
    await appuyer(Q, 'Fin du tour');
    if (t === 5) await capture(A, '5-revelation', 2500);
    // Un bar pris : la page annonce ce qu'on boit, une fois les cartes retournées.
    if (niveaux && t < 6) {
      const r = await attendreQue(async () => { const d = (await gc()).duels[0]; return d.prise && d.prise.tour === t && d.prise; }, 15000, 'bars du tour ' + t);
      r.boit.forEach((n, c) => { bus[c] += n; });
      if (r.boit[0]) await P.waitForFunction(n => [...document.querySelectorAll('.annonce-gc')].some(x => x.textContent.includes('BOIS ' + n)), r.boit[0]);
    }
    await attendreQue(async () => { const d = (await gc()).duels[0]; return d.fini || d.tour === t + 1; }, 15000, 'fin du tour ' + t);
  }
  e = await gc();
  const f = e.duels[0].fini;
  verifier(f && f.comment === 'bars' && placees(e.duels[0], 0) > 0, 'six tours joués, gagnant : ' + (f.gagnant === null ? 'personne' : noms[e.duels[0].joueurs[f.gagnant]]));
  if (f.gagnant !== null) verifier((!niveaux || e.gorgees[[a, b][1 - f.gagnant]] === bus[1 - f.gagnant] + 2 * doses.mise) && e.duels[0].boit[1 - f.gagnant] === 2 * doses.mise && e.points[[a, b][f.gagnant]] === 4, 'mise doublée : deux fois la dose pour le perdant, 4 points pour l’autre');
  // Égalité : le pari est annulé, ni points ni gorgées.
  if (f.gagnant === null) verifier(e.paris[libre].bon === null && e.points[libre] === 0, 'égalité : pari de ' + noms[libre] + ' annulé');
  else verifier(f.gagnant === 1 ? e.points[libre] === 3 : e.gorgees[libre] >= doses.pari_rate, 'pari de ' + noms[libre] + ' payé');

  // 7. Le retardataire.
  const D = await nouvelle();
  await rejoindre(D, code, 'David');
  pages.push(D); noms.push('David');
  await phase('bilan', 1);
  await attendreQue(async () => (await gc()).points.length === 4, 20000, 'David dans la partie');
  await capture(A, '6-bilan', 2500);
  const suite = async (n) => {
    await Promise.all(pages.map(p => appuyer(p, 'Duel suivant|Voir le résultat')));
    if (n > 3) return null;
    await phase('compo', n);
    await Promise.all(pages.map(p => appuyer(p, 'Prêt pour le duel')));
    return phase('duels', n);
  };
  e = await suite(2);
  verifier(e.duels.length === 2 && e.duels.some(d => d.joueurs.includes(3)), 'David joue : deux duels en même temps');

  // 5 (suite). Doubler et voir l'autre abandonner ; abandonner tout court.
  for (let n = 2; n <= 3; n++) {
    if (n === 3) { await phase('bilan', 2); e = await suite(3); }
    const avant = [...e.gorgees];
    const [[c1, c2], [d1, d2]] = e.duels.map(d => d.joueurs);
    await tour(pages[c1], 1); await tour(pages[c2], 1); await tour(pages[d1], 1);
    await appuyer(pages[c1], 'Doubler');
    await appuyer(pages[c2], 'J’abandonne : ' + doses.mise + ' gorgée');
    await pages[d1].evaluate(() => document.querySelector('[aria-label="Abandonner le duel"]').click());
    await lire(pages[d1], 'Abandonner ce duel');
    await appuyer(pages[d1], '^Abandonner$');
    e = await attendreQue(async () => { const x = await gc(); return x.duels.every(d => d.fini) && x; }, 10000, 'abandons du duel ' + n);
    verifier(e.gorgees[c2] === avant[c2] + doses.mise && e.gorgees[d1] === avant[d1] + doses.mise && e.duels.every(d => d.fini.comment === 'abandon'), 'duel ' + n + ' : deux abandons, chacun boit la mise de départ');
  }

  // 4. Rien de secret chez les autres, sur toute la partie.
  const interdits = ['main', 'pioche', 'poses', 'vues', 'cachees', 'paquets', 'jeu'];
  const fouille = (x) => x && typeof x === 'object' && (interdits.some(k => k in x) || (x.cachee && x.id) || Object.values(x).some(fouille));
  const fuites = pages.flatMap((p, i) => p.recus.filter(m => (m.type === 'gc_prive' ? m.index !== i : /^gc_(etat|film|double|reponse|fin)$/.test(m.type) && fouille(m))));
  verifier(!fuites.length, 'ni main, ni pioche, ni pose, ni paquet des autres' + (fuites.length ? ' : ' + JSON.stringify(fuites[0]).slice(0, 200) : ''));

  // 8. La fin.
  await phase('bilan', 3);
  await suite(4);
  e = await attendreQue(async () => { const x = await etat(code); return x.phase === 'fin' && x.gc; }, 15000, 'fin');
  await fermerResultat(A);
  await lire(A, 'Duels par joueur');
  const lignes = await A.evaluate(() => [...document.querySelectorAll('#panneau .ligne-gc > b')].map(x => parseInt(x.textContent, 10)));
  verifier(lignes.length === 4 && lignes.join() === e.final.classement.map(i => e.points[i]).join() && lignes.join() === [...lignes].sort((x, y) => y - x).join(), 'classement dans l’ordre des points : ' + lignes.join(', '));
  await capture(A, '7-fin', 2500);
  await appuyer(A, '^Rejouer$');
  e = await phase('compo', 1);
  verifier(e.points.join() === '0,0,0,0', 'Rejouer relance une partie à quatre');
  verifier(e.paquets[0].includes('legende') || await attendreQue(async () => (await gc()).paquets[0].includes('legende'), 8000, 'paquet gardé'), 'Alice retrouve son paquet');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([x, q]) => console.log(x.padEnd(6), q));
  const echecs = resultats.filter(x => x[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
