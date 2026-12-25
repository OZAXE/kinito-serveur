// Partie complète des Enchères dans de vrais navigateurs (4 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/encheres_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre de lots choisi part avec le lancement ; seul l'ouvreur a les nombres, il peut changer de thème ;
//   2. monter, défier ; un appui juste après une annonce ne part pas ;
//   3. le compte : un appui, une réponse ; triple appui ; correction ; page rechargée en plein comptage ;
//   4. le compte atteint ouvre le vote ; points et gorgées d'un défi perdu, puis d'une enchère ratée ;
//   5. personne ne monte : adjugé sans défi, les autres boivent ; ouvreur muet : départ d'office ;
//   6. un retardataire entre, la partie va au bout, « Rejouer » garde le réglage ;
//   7. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const PAGE = SITE + 'encheres-3d-jeu.html';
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
  const boutons = p => p.evaluate(() => [...document.querySelectorAll('#panneau button')].map(b => b.textContent));
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif, fois = 1) => {
    await p.waitForFunction(m => [...document.querySelectorAll('#panneau button')].some(b => new RegExp(m).test(b.textContent) && !b.disabled), motif);
    await p.evaluate(([m, n]) => {
      const b = [...document.querySelectorAll('#panneau button')].find(x => new RegExp(m).test(x.textContent) && !x.disabled);
      for (let k = 0; k < n; k++) b.click();
    }, [motif, fois]);
  };
  const lire = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').innerText), motif);
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };

  const noms = ['Alice', 'Bruno', 'Chloe', 'David'];
  const tous = await Promise.all(noms.map(nouvelle));
  const [A] = tous;
  await A.goto(PAGE);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 4; k++) {
    await rejoindre(tous[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const phase = (ph) => attendreQue(async () => { const e = await etat(code); return e.phase === ph && e.en ? e.en : null; }, 25000, ph);
  const en = async () => (await etat(code)).en;
  // Le chrono de la phase : le temps du test ne doit pas décider à la place des joueurs.
  const chrono = (s) => fetch(`${API}/test/en_echeance/${code}/${s}`);
  const autres = (...i) => tous.map((_, k) => k).filter(k => !i.includes(k));
  // Dès que le lot change, on gèle l'ouverture : sur une machine lente, les pages traînent et le chrono passerait.
  const suivant = async () => {
    const lot = (await en()).lot;
    await Promise.all([...tous.map(p => appuyer(p, 'Lot suivant|Voir le résultat')),
      attendreQue(async () => { const q = await etat(code); return q.phase === 'fin' || q.en.lot > lot; }, 60000, 'la suite').then(() => chrono(120))]);
  };

  // 1. Réglage, ouverture, thème.
  await appuyer(A, '^6$');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('enchere');
  await chrono(120);
  verifier(e.nb_lots === 6, '6 lots demandés, ' + e.nb_lots + ' reçus');
  let o = e.ouvreur;
  await lire(tous[o], 'À toi d’ouvrir');
  const [x, y, z] = autres(o);
  await lire(tous[x], 'ouvre les enchères');
  verifier((await boutons(tous[x])).length === 0, 'les autres attendent l’ouverture');
  const theme = await tous[o].locator('.theme-en b').innerText();
  await appuyer(tous[o], 'Autre thème');
  await tous[o].waitForFunction(t => document.querySelector('.theme-en b').innerText !== t, theme);
  await tous[o].waitForFunction(() => ![...document.querySelectorAll('#panneau button')].some(b => /Autre thème/.test(b.textContent)));
  verifier(true, 'l’ouvreur change de thème, une seule fois');
  await chrono(120);
  await capture(tous[o], '1-ouverture');

  // 2. Annoncer, monter, défier.
  const mini = Number((await boutons(tous[o]))[0]);
  await appuyer(tous[o], '^' + mini + '$');
  await lire(tous[x], 'Prouve-le');
  await chrono(120);
  await attendre(600);
  await capture(tous[x], '2-monter');
  await appuyer(tous[x], '^' + (mini + 1) + '$');
  // Au moment même où les nombres changent, l'appui de `z` est ignoré.
  await tous[z].evaluate((n) => new Promise((fini) => {
    const voir = () => {
      const b = [...document.querySelectorAll('#panneau .prix-en button')][0];
      if (b && b.textContent === String(n)) { b.click(); fini(); } else requestAnimationFrame(voir);
    };
    voir();
  }), mini + 2);
  await attendre(500);
  e = await en();
  verifier(e.enchere.joueur === x && e.enchere.n === mini + 1, 'un appui au moment où les nombres changent ne part pas');
  await chrono(120);
  await lire(tous[x], 'Tu tiens l’enchère');
  await appuyer(tous[y], 'Prouve-le');
  e = await phase('pret');
  verifier(e.challenger === y && e.objectif === mini + 1, 'défi : il doit en citer ' + (mini + 1));
  await capture(tous[x], '3-pret');

  // 3. Le comptage.
  e = await phase('chrono');
  await chrono(120);
  const g = e.greffier;
  verifier(g !== x && g !== y, 'un joueur neutre compte');
  await lire(tous[x], 'à voix haute');
  await appuyer(tous[g], '^\\+1$', 3);
  await attendreQue(async () => (await en()).compte === Math.min(3, e.objectif), 10000, 'trois appuis');
  await appuyer(tous[g], 'refusée');
  await attendreQue(async () => (await en()).compte === Math.min(3, e.objectif) - 1, 10000, 'correction');
  verifier(true, 'trois appuis rapides comptent trois, « refusée » en retire une');
  await capture(tous[g], '4-greffier'); await capture(tous[x], '4-crieur');
  await tous[g].goto(PAGE + '?salon=' + code);
  // Pendant qu'il recharge, un autre joueur neutre peut prendre le relais : le compte continue où il en était.
  await lire(tous[g], 'doit en citer|toi qui comptes');
  await attendre(800);
  const c = (await en()).greffier, garde = (await en()).compte;
  await lire(tous[c], 'toi qui comptes');
  verifier(c !== x && c !== y && garde === Math.min(3, e.objectif) - 1
    && Number((await tous[c].locator('#compte-en').innerText()).split('/')[0]) === garde, 'page rechargée en plein comptage : le compte est gardé');

  // 4. Objectif atteint : la table vote, défi perdu.
  for (let k = garde; k < e.objectif; k++) await appuyer(tous[c], '^\\+1$');
  await phase('jugement');
  await chrono(60);
  await lire(tous[g], 'a réussi');
  verifier(!(await boutons(tous[x])).length && !(await boutons(tous[y])).length, 'ni celui qui cite ni celui qui défie ne votent');
  await capture(tous[g], '5-jugement');
  await Promise.all(autres(x, y).map(k => appuyer(tous[k], '^Réussi$')));
  e = await phase('resultat');
  await chrono(60);
  verifier(e.points[x] === 3 && e.points[y] === -1 && e.gorgees[y] === 2 && e.gorgees[x] === 0, 'défi perdu : +3 et -1, 2 gorgées, ' + JSON.stringify([e.points, e.gorgees]));
  await lire(tous[y], 'Tu bois 2 gorgées');
  await capture(tous[y], '6-resultat');
  await suivant();

  // 5. Personne ne monte : adjugé, puis abandon. L'enchère est ratée.
  await attendreQue(async () => (await en()).lot === 1, 15000, 'lot 2');
  e = await phase('enchere');
  o = e.ouvreur;
  await chrono(120);
  await lire(tous[o], 'À toi d’ouvrir');
  await appuyer(tous[o], '^\\d+$');
  await attendreQue(async () => (await en()).enchere, 10000, 'ouverture');
  await chrono(0);
  e = await phase('chrono');
  await chrono(60);
  verifier(e.challenger === null && e.enchere.joueur === o, 'personne ne monte : adjugé sans défi');
  const bu = e.gorgees[o], pts = e.points[o];
  await appuyer(tous[o], 'abandonne');
  e = await phase('resultat');
  verifier(e.gorgees[o] === bu + 2 && e.points[o] === pts - 1, 'abandon : raté sans vote, 2 gorgées et -1');
  await chrono(60);
  await suivant();

  // Un retardataire entre, l'ouvreur se tait : départ d'office.
  const E = await nouvelle();
  await rejoindre(E, code, 'Emma');
  await attendreQue(async () => (await en()).points.length === 5, 20000, 'Emma à table');
  tous.push(E);
  for (let lot = 2; lot < 6; lot++) {
    await attendreQue(async () => (await en()).lot === lot, 15000, 'lot ' + (lot + 1));
    e = await phase('enchere');
    o = e.ouvreur;
    if (lot === 2) {
      await chrono(0);
      e = await attendreQue(async () => { const q = await en(); return q.enchere && q; }, 10000, 'départ d’office');
      verifier(e.enchere.office && e.enchere.joueur === o, 'ouvreur muet : départ d’office');
      await chrono(120);
      const p = o === 4 ? tous[0] : E;
      await lire(p, 'Prouve-le');
      await attendre(600);
      await appuyer(p, '^' + (e.enchere.n + 1) + '$');
      await attendreQue(async () => (await en()).enchere.n === e.enchere.n + 1, 10000, 'la surenchère');
      verifier(true, 'un retardataire enchérit dès le lot en cours');
      o = p === E ? 4 : 0;
    } else {
      await chrono(120);
      await appuyer(tous[o], '^\\d+$');
      await attendreQue(async () => (await en()).enchere, 10000, 'ouverture');
    }
    await chrono(0);
    await phase('chrono');
    await chrono(0);
    await phase('jugement');
    await chrono(60);
    await Promise.all(autres(o).map(k => appuyer(tous[k], '^Réussi$')));
    e = await phase('resultat');
    await chrono(60);
    if (lot === 3) verifier(autres(o).every(k => e.resultat.boit[k] === 1) && e.resultat.points[o] === 3, 'tenue sans défi : 1 gorgée pour chacun des autres');
    await suivant();
  }

  // 6. Fin et « Rejouer ».
  await attendreQue(async () => (await etat(code)).phase === 'fin', 15000, 'fin');
  await fermerResultat(A);
  await lire(A, 'Plus belle enchère');
  await capture(A, '7-fin');
  await A.goto(PAGE + '?salon=' + code);
  await lire(A, 'Plus belle enchère');
  await fermerResultat(A);
  await appuyer(A, '^Rejouer$');
  e = await phase('enchere');
  verifier(e.points.length === 5 && e.nb_lots === 6 && e.points.every(p => p === 0), 'Rejouer relance une partie à cinq, avec le même réglage');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
