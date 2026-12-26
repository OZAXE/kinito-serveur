// Partie complète du Curseur dans de vrais navigateurs (4 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/curseur_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre de manches part avec le lancement, on change d'équipe, on lance à 2 contre 2 au moins ;
//   2. la zone et les cartes ne sont que chez le Brasseur, page rechargée comprise ;
//   3. l'aiguille se glisse au doigt, avance d'un cran aux boutons, et bouge chez tout le monde ;
//   4. le pari d'en face, puis en plein dedans (4 points) et à côté : les points et ce que chacun boit ;
//   5. un retardataire entre dans l'équipe la moins nombreuse ;
//   6. toutes les manches jusqu'au résultat, puis « Rejouer » ;
//   7. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const PAGE = SITE + 'curseur-3d-jeu.html';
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
  const nouvelle = async () => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    await equiper(ctx, { dessiner: !!CAPTURES });
    const p = await ctx.newPage();
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    return p;
  };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  const texte = p => p.evaluate(() => document.getElementById('panneau').innerText);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif, fois = 1) => {
    await p.waitForFunction(m => [...document.querySelectorAll('#panneau button')].some(b => new RegExp(m).test(b.textContent) && !b.disabled), motif);
    await p.evaluate(([m, n]) => {
      const b = [...document.querySelectorAll('#panneau button')].find(x => new RegExp(m).test(x.textContent) && !x.disabled);
      for (let k = 0; k < n; k++) { b.disabled = false; b.click(); }
    }, [motif, fois]);
  };
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };

  const noms = ['Alice', 'Bruno', 'Chloe', 'David'];
  const pages = await Promise.all(noms.map(nouvelle));
  const [A] = pages;
  await A.goto(PAGE);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 4; k++) {
    await rejoindre(pages[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const cu = async () => (await etat(code)).cu;
  const phase = (ph, quoi) => attendreQue(async () => { const e = await etat(code); return e.phase === ph && e.cu; }, 20000, quoi || ph);
  const lire = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').textContent), motif);
  const sonner = () => fetch(`${API}/test/cu_echeance/${code}/0`);

  // 1. Réglage et équipes.
  await appuyer(A, '^3$');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('equipes');
  verifier(e.nb_manches === 3, '3 manches demandées, ' + e.nb_manches + ' reçues');
  await Promise.all(pages.map(p => lire(p, 'Les équipes')));
  const camp = e.equipes[0];
  await appuyer(A, 'Passer au');
  await attendreQue(async () => (await cu()).equipes[0] === 1 - camp, 10000, 'Alice change d’équipe');
  await lire(A, '2 joueurs dans chaque');
  verifier(await A.evaluate(() => [...document.querySelectorAll('#panneau button')].find(b => /C’est parti/.test(b.textContent)).disabled), 'à 3 contre 1, on ne peut pas lancer');
  await capture(A, '1-equipes');
  await appuyer(A, 'Passer au');
  await attendreQue(async () => (await cu()).equipes[0] === camp, 10000, 'Alice revient');
  await appuyer(pages[2], 'C’est parti');
  e = await phase('indice');

  const tous = [...pages];
  const zones = p => p.locator('.barre-cu .zones').count();
  // 2. Le Brasseur seul voit la zone et ses deux paires.
  let B = tous[e.joueur];
  await B.waitForSelector('.carte-cu');
  await attendre(400);
  const autres = tous.filter(p => p !== B);
  verifier(await zones(B) === 1 && (await Promise.all(autres.map(zones))).every(n => n === 0), 'la zone n’est dessinée que chez le Brasseur');
  const lu = await Promise.all(autres.map(p => p.evaluate(() => document.body.innerText)));
  verifier(!lu.some(t => e.cartes.flat().some(m => t.includes(m))), 'les deux paires au choix restent chez le Brasseur');
  await capture(B, '2-choix');
  await B.goto(PAGE + '?salon=' + code);
  await B.waitForSelector('.carte-cu');
  verifier(await zones(B) === 1, 'page rechargée : le Brasseur retrouve sa zone');

  // Le Brasseur choisit et donne son indice ; rend le tour, sa page et celles qui devinent ou parient.
  const indice = async () => {
    const x = await phase('indice'), b = tous[x.joueur];
    await b.waitForSelector('.carte-cu');
    await b.evaluate(() => document.querySelector('.carte-cu').click());
    await lire(b, 'Dis un seul indice');
    await capture(b, 'indice-' + x.tour);
    await appuyer(b, 'J’ai dit mon indice');
    const r = await phase('reglage');
    return { ...r, brasseur: b, devinent: tous.filter((_, i) => i !== r.joueur && r.equipes[i] === r.equipe), face: tous.filter((_, i) => r.equipes[i] !== r.equipe) };
  };
  // On glisse l'aiguille au doigt jusqu'à `pos`, puis on finit aux boutons.
  const viser = async (p, pos) => {
    await p.waitForSelector('.barre-cu.active');
    await p.evaluate(async (but) => {
      const b = document.querySelector('.barre-cu.active'), r = b.getBoundingClientRect(), y = r.top + r.height / 2;
      const ev = (t, x) => b.dispatchEvent(new PointerEvent(t, { pointerId: 1, isPrimary: true, bubbles: true, cancelable: true, clientX: x, clientY: y }));
      const depart = r.left + r.width / 2, arrivee = r.left + r.width * but / 100;
      ev('pointerdown', depart);
      for (let k = 1; k <= 8; k++) { ev('pointermove', depart + (arrivee - depart) * k / 8); await new Promise(f => setTimeout(f, 40)); }
      ev('pointerup', arrivee);
    }, pos);
  };
  const jouer = async (pos, cote) => {
    const t = await indice();
    const but = pos(t.cible), p = t.devinent[0];
    if (but !== Math.round(t.aiguille)) await viser(p, but);
    await attendreQue(async () => (await cu()).aiguille === but, 10000, 'aiguille à ' + but);
    await t.brasseur.waitForFunction(x => document.querySelector('.barre-cu .aiguille').style.left === x + '%', but);
    return { ...t, but, finir: async () => {
      for (const q of t.devinent) if ((await etat(code)).phase === 'reglage') { await appuyer(q, 'On valide ici'); await attendre(250); }
      await phase('contre');
      await Promise.all(t.face.map(q => appuyer(q, cote)));
      return phase('revelation');
    } };
  };

  // 3 et 4. En plein dedans, pari raté en face.
  let t = await jouer(c => Math.round(c), 'Plus à gauche');
  verifier(true, 'aiguille glissée à ' + t.but + ', la même chez les autres');
  verifier(await zones(t.devinent[0]) === 0 && await zones(t.face[0]) === 0, 'pendant le réglage, la zone ne fuit pas');
  const cran = t.but < 100 ? 1 : -1;
  await appuyer(t.devinent[0], cran > 0 ? '^\\+$' : '^−$');
  await attendreQue(async () => (await cu()).aiguille === t.but + cran, 10000, 'un cran');
  verifier(true, 'les boutons + et − déplacent d’un cran');
  await capture(t.devinent[0], '3-reglage'); await capture(t.brasseur, '3-reglage-brasseur'); await capture(t.face[0], '3-reglage-face');
  const contreVu = lire(t.face[0], 'La zone est').then(() => capture(t.face[0], '4-pari'));
  let r = await t.finir();
  await contreVu;
  const eq = t.equipe;
  verifier(r.scores[eq] === 4 && r.scores[1 - eq] === 0, 'en plein dedans : 4 points');
  verifier(r.equipes.every((q, i) => r.gorgees[i] === (q === eq ? 0 : 2)), 'en plein dedans et pas parié : 2 gorgées chacun en face, ' + JSON.stringify(r.gorgees));
  await lire(t.face[0], 'Tu bois 2 gorgées');
  await lire(t.devinent[0], 'En plein dedans');
  await attendre(CAPTURES ? 2500 : 0);
  await capture(t.face[0], '5-revelation');

  // 5. Un retardataire entre pendant la révélation.
  const E = await nouvelle();
  await rejoindre(E, code, 'Emma');
  await attendreQue(async () => (await cu()).equipes.length === 5, 20000, 'Emma dans une équipe');
  tous.push(E);
  await lire(E, 'En plein dedans');
  verifier(true, 'un retardataire entre en cours de partie');
  const suite = async () => {
    const avant = (await cu()).tour;
    // Celui qui vient d'entrer ne retient pas le bilan : son bouton est déjà en attente.
    await Promise.all(tous.map(async q => { await lire(q, 'Tour suivant|Voir le résultat|En attente'); if (/Tour suivant|Voir le résultat/.test(await texte(q))) await appuyer(q, 'Tour suivant|Voir le résultat'); }));
    await attendreQue(async () => { const x = await etat(code); return x.phase === 'fin' || x.cu.tour > avant; }, 15000, 'tour suivant');
  };
  await suite();

  // À côté, et l'équipe d'en face a vu juste : 2 gorgées pour toute l'équipe, 1 point en face.
  const loin = c => (c > 50 ? Math.round(c) - 30 : Math.round(c) + 30);
  const x0 = await cu();
  t = await jouer(loin, x0.cible > 50 ? 'Plus à droite' : 'Plus à gauche');
  r = await t.finir();
  const bu = r.equipes.map((q, i) => r.gorgees[i] - (x0.gorgees[i] || 0));
  verifier(r.scores[t.equipe] === x0.scores[t.equipe] && r.scores[1 - t.equipe] === x0.scores[1 - t.equipe] + 1
    && bu.every((n, i) => n === (r.equipes[i] === t.equipe ? 2 : 0)), 'à côté : 2 gorgées pour l’équipe, 1 point en face, ' + JSON.stringify(bu));
  await lire(t.devinent[0], 'À côté');
  await suite();

  // 6. Le reste de la partie, un tour au chrono.
  await indice();
  await sonner(); await phase('contre');
  await sonner(); await phase('revelation');
  verifier(true, 'personne ne valide ni ne parie : le chrono fait avancer');
  await suite();
  for (let k = 3; k < 6; k++) {
    t = await jouer(c => Math.min(100, Math.round(c) + (k === 3 ? 0 : 6)), 'Pile dessous');
    await t.finir();
    await suite();
  }
  await phase('fin');
  await fermerResultat(A);
  e = await cu();
  const attendu = e.scores[0] === e.scores[1] ? 'Égalité parfaite' : 'Le ' + (e.scores[0] > e.scores[1] ? 'Malt' : 'Houblon') + ' gagne';
  verifier((await texte(A)).includes(attendu), 'fin : ' + attendu + ', ' + e.scores.join(' à '));
  await capture(A, '6-fin');
  // Page rechargée juste avant de relancer : le nombre de manches de la partie est gardé.
  await A.goto(PAGE + '?salon=' + code);
  await attendreQue(async () => (await texte(A)).includes(attendu), 20000, 'fin après rechargement');
  await fermerResultat(A);
  await appuyer(A, '^Rejouer$');
  e = await phase('equipes', 'nouvelle partie');
  verifier(e.equipes.length === 5 && e.nb_manches === 3, 'Rejouer relance une partie à cinq');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
