// Partie complète du Mime du comptoir dans de vrais navigateurs (4 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/mime_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre de mots choisi part avec le lancement, on change d'équipe, on lance à 2 contre 2 au moins ;
//   2. le mot n'apparaît que chez celui qui joue ; un double appui ne compte qu'une fois ;
//   3. passer, faute (1 gorgée), chrono qui sonne, mot retiré après coup ;
//   4. fin de manche : l'écart et les gorgées ; les mêmes mots reviennent ; page rechargée en plein tour ;
//   5. un retardataire entre dans l'équipe la moins nombreuse ;
//   6. les trois manches jusqu'au résultat, puis « Rejouer » ;
//   7. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const PAGE = SITE + 'mime-3d-jeu.html';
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
  const mm = async () => (await etat(code)).mm;
  const phase = (ph, quoi) => attendreQue(async () => { const e = await etat(code); return e.phase === ph && e.mm; }, 20000, quoi || ph);

  // 1. Réglage et équipes.
  await appuyer(A, '^20$');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('equipes');
  verifier(e.mots.length === 20, '20 mots demandés, ' + e.mots.length + ' reçus');
  await Promise.all(pages.map(p => p.waitForFunction(() => /Les équipes/.test(document.getElementById('panneau').textContent))));
  const camp = e.equipes[0];
  await appuyer(A, 'Passer chez les');
  await attendreQue(async () => (await mm()).equipes[0] === 1 - camp, 10000, 'Alice change d’équipe');
  await A.waitForFunction(() => /2 joueurs dans chaque/.test(document.getElementById('panneau').textContent));
  verifier(await A.evaluate(() => [...document.querySelectorAll('#panneau button')].find(b => /C’est parti/.test(b.textContent)).disabled), 'à 3 contre 1, on ne peut pas lancer');
  await capture(A, '1-equipes');
  await appuyer(A, 'Passer chez les');
  await appuyer(pages[2], 'C’est parti');
  e = await phase('pret');

  // Le joueur attendu lance son tour ; rend sa page.
  const lancer = async () => {
    const x = await phase('pret');
    const p = tous[x.joueur];
    await appuyer(p, 'Je suis prêt');
    await phase('tour');
    await p.waitForFunction(() => { const m = document.getElementById('mot-mm'); return m && m.textContent.length > 1; });
    return p;
  };
  const tous = [...pages];
  const trouver = async (p, n = 1, fois = 1) => {
    for (let k = 0; k < n; k++) {
      const reste = (await mm()).pile.length;
      await appuyer(p, 'Trouvé', fois);
      await attendreQue(async () => (await mm()).pile.length < reste, 10000, 'mot trouvé');
    }
  };

  // 2. Le mot est secret, un double appui compte une fois.
  let p = await lancer();
  e = await mm();
  const joueur = e.joueur;
  verifier(await p.locator('#mot-mm').innerText() === e.pile[0], 'le mot s’affiche chez celui qui joue');
  const fuite = [];
  for (const q of pages) if (q !== p) { const t = await q.evaluate(() => document.body.innerText); fuite.push(...e.pile.filter(m => t.includes(m))); }
  verifier(!fuite.length, 'aucun mot chez les autres' + (fuite.length ? ' : ' + fuite : ''));
  await capture(p, '2-tour'); await capture(pages.find(q => q !== p), '2-tour-autre');
  await trouver(p, 1, 3);
  await attendre(400);
  e = await mm();
  verifier(e.scores[0][e.equipe] === 1 && e.pile.length === 19, 'triple appui sur « Trouvé » : 1 seul mot compté');

  // 3. Passer, faute, chrono, mot retiré.
  const passe = e.pile[0];
  await appuyer(p, '^Passer$');
  await attendreQue(async () => (await mm()).pile.at(-1) === passe, 10000, 'mot passé');
  await appuyer(p, 'J’ai dit le mot');
  await attendreQue(async () => (await mm()).gorgees[joueur] === 1, 10000, 'faute');
  verifier((await mm()).pile.length === 19, 'passer et faute : le mot retourne dans la pile, la faute coûte 1 gorgée');
  // Page rechargée en plein tour : on retrouve son mot.
  await p.goto(PAGE + '?salon=' + code);
  await p.waitForFunction(() => { const m = document.getElementById('mot-mm'); return m && m.textContent.length > 1; });
  verifier(await p.locator('#mot-mm').innerText() === (await mm()).pile[0], 'page rechargée en plein tour : le même mot revient');
  await fetch(`${API}/test/mm_sonner/${code}`);
  e = await phase('pret');
  verifier(e.equipe !== e.tour.equipe && e.joueur !== joueur, 'le chrono sonne : à l’autre équipe');
  await capture(p, '3-correction');
  await appuyer(p, '✕');
  await attendreQue(async () => (await mm()).pile.length === 20, 10000, 'mot retiré');
  verifier((await mm()).scores[0].join() === '0,0', 'mot compté par erreur : retiré après le tour');

  // 4. Fin de manche : 14 mots contre 6, 3 gorgées au plus.
  p = await lancer();
  const gagnante = (await mm()).equipe;
  await trouver(p, 14);
  await fetch(`${API}/test/mm_sonner/${code}`);
  p = await lancer();
  await trouver(p, 6);
  e = await phase('manche');
  verifier(e.equipes.every((q, i) => e.gorgees[i] === (q === gagnante ? 0 : 3) + (i === joueur ? 1 : 0)), 'écart de 8 mots : 3 gorgées pour chacun en face, ' + JSON.stringify(e.gorgees));
  const perdant = e.equipes.indexOf(1 - gagnante);
  await pages[perdant].waitForFunction(() => /Tu bois 3 gorgées/.test(document.getElementById('panneau').textContent));
  verifier(true, 'chaque perdant lit ce qu’il boit');
  await capture(pages[perdant], '4-manche');

  // 5. Un retardataire entre pendant le bilan.
  const E = await nouvelle();
  await rejoindre(E, code, 'Emma');
  await attendreQue(async () => (await mm()).equipes.length === 5, 20000, 'Emma dans une équipe');
  tous.push(E);
  await E.waitForFunction(() => /Fin de la manche 1/.test(document.getElementById('panneau').textContent));
  verifier(true, 'un retardataire entre en cours de partie');

  // 6. Manches 2 et 3.
  for (let m = 1; m < 3; m++) {
    await Promise.all(tous.map(q => appuyer(q, 'Manche suivante')));
    e = await phase('pret');
    verifier(e.manche === m && [...e.pile].sort().join() === [...e.mots].sort().join(), 'manche ' + (m + 1) + ' : les mêmes mots reviennent');
    p = await lancer();
    if (m === 2) await capture(tous[(e.joueur + 1) % 5], '5-mime');
    await trouver(p, 9 + m);
    await fetch(`${API}/test/mm_sonner/${code}`);
    p = await lancer();
    await trouver(p, 11 - m);
    await phase('manche');
  }
  await Promise.all(tous.map(q => appuyer(q, 'Voir le résultat')));
  await attendreQue(async () => (await etat(code)).phase === 'fin', 15000, 'fin');
  await fermerResultat(A);
  const total = (await mm()).scores.reduce((t, s) => [t[0] + s[0], t[1] + s[1]], [0, 0]);
  const attendu = total[0] === total[1] ? 'Égalité parfaite' : 'Les ' + (total[0] > total[1] ? 'Blondes' : 'Brunes') + ' gagnent';
  verifier((await texte(A)).includes(attendu) && total[0] + total[1] === 60, 'fin : ' + attendu + ', ' + total.join(' à '));
  await capture(A, '6-fin');
  // Page rechargée juste avant de relancer : le nombre de mots de la partie est gardé.
  await A.goto(PAGE + '?salon=' + code);
  await attendreQue(async () => (await texte(A)).includes(attendu), 20000, 'fin après rechargement');
  await fermerResultat(A);
  await appuyer(A, '^Rejouer$');
  e = await phase('equipes', 'nouvelle partie');
  verifier(e.equipes.length === 5 && e.mots.length === 20, 'Rejouer relance une partie à cinq');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
