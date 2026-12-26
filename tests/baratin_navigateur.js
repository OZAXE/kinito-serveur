// Partie complète du Baratin dans de vrais navigateurs (3 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/baratin_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. les réglages partent avec le lancement ; ce qu'on tape survit aux réponses des autres ;
//   2. celui qui écrit la vraie réponse est prévenu, lui seul, et doit encore mentir ;
//   3. pendant le vote, rien ne dit la vraie réponse ni les auteurs ; son mensonge n'est pas proposé ;
//   4. la révélation dit qui a menti et qui s'est fait avoir ; un texte avec des balises reste du texte ;
//   5. un retardataire joue tout de suite ; une page rechargée retrouve son mensonge ;
//   6. le meilleur menteur distribue ses gorgées ; résultat, puis « Rejouer » ;
//   7. l'objet de Grande Soirée « Le tuyau » barre deux mensonges ;
//   8. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const PAGE = SITE + 'baratin-3d-jeu.html';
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
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: CAPTURES ? 2 : 1 });
    await equiper(ctx);
    // Les connexions de la page, pour simuler un wifi qui saute.
    await ctx.addInitScript(() => {
      const Vrai = window.WebSocket;
      window.__liens = [];
      window.WebSocket = class extends Vrai { constructor(...a) { super(...a); window.__liens.push(this); } };
    });
    const p = await ctx.newPage();
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    return p;
  };
  // Le dessin n'est rallumé que le temps de la photo : quatre scènes à la fois étouffent la machine.
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.evaluate(() => { window.__dessiner = true; });
    await attendre(2500);
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
    await p.evaluate(() => { window.__dessiner = false; });
  };
  // Le wifi saute : la page se reconnecte toute seule.
  const couper = async (p) => {
    const n = await p.evaluate(() => { const l = window.__liens; l.forEach(w => w.close()); return l.length; });
    await p.waitForFunction(k => window.__liens.length > k && window.__liens[window.__liens.length - 1].readyState === 1, n);
    await attendre(1000);
  };
  // Le temps que les deux dépôts soient en ligne : l'ancien site perd la frappe.
  const reprend = /ce que je tape reste/.test(await (await fetch(PAGE)).text());
  const texte = p => p.evaluate(() => document.getElementById('panneau').innerText);
  const lire = (p, motif, quoi) => attendreQue(async () => new RegExp(motif).test(await texte(p)), 30000, quoi || motif);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif) => {
    const trouver = (m) => [...document.querySelectorAll('#panneau button')].find(b => new RegExp(m).test(b.textContent) && !b.disabled);
    await p.waitForFunction(`(${trouver})(${JSON.stringify(motif)})`);
    await p.evaluate(`(${trouver})(${JSON.stringify(motif)}).click()`);
  };
  const ecrire = async (p, mensonge) => {
    await p.waitForSelector('#mensonge');
    await p.fill('#mensonge', mensonge);
    await p.press('#mensonge', 'Enter');
  };
  // Touche la réponse qui a ce texte.
  const voter = async (p, reponse) => {
    await p.waitForFunction(() => document.querySelector('.rep-ba'));
    await p.evaluate(r => [...document.querySelectorAll('.rep-ba')].find(b => b.querySelector('.texte').textContent === r).click(), reponse);
  };
  // Fin d'une révélation : on montre tout, on donne ses gorgées si on en a, on passe à la suite.
  const passer = async (p, suite) => {
    await lire(p, 'Tout montrer|' + suite, 'révélation');
    await p.evaluate(() => { const b = [...document.querySelectorAll('#panneau button')].find(x => x.textContent === 'Tout montrer'); if (b) b.click(); });
    if (await p.evaluate(() => { const t = document.querySelector('.don-tuile'); if (t) { t.click(); t.click(); } return !!t; })) await appuyer(p, '^Donner$');
    await appuyer(p, suite);
  };
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };

  const noms = ['Alice', 'Bruno', 'Chloe'];
  const pages = await Promise.all(noms.map(nouvelle));
  const [A, B, C] = pages;
  await A.goto(PAGE);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 3; k++) {
    await rejoindre(pages[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const ba = async () => (await etat(code)).ba;
  const phase = (ph, manche, quoi) => attendreQue(async () => { const e = await etat(code); return e.phase === ph && e.ba.manche === manche && e.ba; }, 30000, quoi || ph + ' ' + manche);

  // 1. Réglages, et le texte en cours de frappe.
  await appuyer(A, '^5$');
  await appuyer(A, 'Drôles de bêtes');
  await capture(A, '0-salon');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('ecriture', 0);
  verifier(e.nb_manches === 5 && await B.waitForFunction(() => /Drôles de bêtes/.test(document.getElementById('panneau').textContent)), '5 questions, dans le thème choisi');
  await C.waitForSelector('#mensonge');
  await C.focus('#mensonge');
  await C.fill('#mensonge', 'une tortue en');

  // 2. Alice écrit la vraie réponse.
  await ecrire(A, e.vraie.toUpperCase());
  await lire(A, 'c’est la vraie réponse', 'Alice est prévenue');
  await capture(A, '1-vraie-reponse');
  verifier(!/vraie réponse/.test(await texte(B)) && !/vraie réponse/.test(await texte(C)), 'elle seule le sait');
  await ecrire(A, 'une chaussette rouge');
  await ecrire(B, '<b>gras</b>');
  await lire(C, '2 / 3', 'le compte avance chez Chloe');
  verifier(await C.inputValue('#mensonge') === 'une tortue en' && await C.evaluate(() => document.activeElement.id === 'mensonge'), 'ce que Chloe tape reste, clavier ouvert');
  if (reprend) {
    await couper(C);
    verifier(await C.inputValue('#mensonge') === 'une tortue en' && await C.evaluate(() => document.activeElement.id === 'mensonge'), 'et même si son wifi saute');
  }
  await capture(C, '2-ecriture');

  // Page rechargée : on retrouve son mensonge.
  await B.goto(PAGE + '?salon=' + code);
  await lire(B, '<b>gras</b>', 'le mensonge de Bruno après rechargement');
  verifier(true, 'page rechargée : son mensonge revient, sans balise interprétée');
  await ecrire(C, 'une tortue en slip');

  // 3. Le vote.
  e = await phase('vote', 0);
  await Promise.all(pages.map(p => p.waitForSelector('.rep-ba')));
  const vraie = e.reponses.find(r => r.vraie).texte;
  const indice = await C.evaluate(() => document.getElementById('panneau').innerHTML);
  verifier(!/la vraie<|signé|Alice|Bruno/.test(indice) && e.reponses.length === 5, 'Chloe ne voit que cinq textes, sans auteur ni indice');
  verifier(await C.evaluate(() => [...document.querySelectorAll('.rep-ba')].filter(b => b.disabled).map(b => b.querySelector('.texte').textContent).join()) === 'Une tortue en slip', 'elle ne peut pas voter pour le sien');
  verifier(await A.evaluate(() => [...document.querySelectorAll('.rep-ba')].every(b => b.disabled)), 'Alice, qui sait, ne vote pas');
  await capture(C, '3-vote');
  await voter(B, vraie);
  await voter(C, 'Une chaussette rouge');

  // 4. La révélation.
  e = await phase('revelation', 0);
  await attendre(1800);
  await capture(C, '4-revelation');
  await Promise.all(pages.map(p => lire(p, 'Question suivante', 'révélation finie')));
  const vu = await texte(C);
  verifier(/Mensonge signé Alice, a piégé toi/.test(vu) && /Tu bois 1 gorgée/.test(vu) && vu.includes(vraie), 'Chloe lit qui l’a piégée et ce qu’elle boit');
  verifier(await C.evaluate(() => !document.querySelector('#panneau .ligne-ba .corps b b') && /<b>gras<\/b>/i.test(document.getElementById('panneau').textContent)), 'les balises restent du texte');
  verifier(e.points.join() === '4,2,0' && e.gorgees.join() === '0,0,1', 'points ' + e.points + ', gorgées ' + e.gorgees);
  await capture(C, '5-reponse');

  // 5. Emma arrive ; question 2 : tout le monde croit Alice.
  await Promise.all(pages.map(p => appuyer(p, 'Question suivante')));
  await phase('ecriture', 1);
  const E = await nouvelle(), tous = [...pages, E];
  await rejoindre(E, code, 'Emma');
  await E.waitForSelector('#mensonge');
  await ecrire(A, 'gros bobard');
  await ecrire(B, 'faux de Bruno'); await ecrire(C, 'faux de Chloe'); await ecrire(E, 'faux d’Emma');
  await phase('vote', 1);
  verifier((await ba()).points.length === 4, 'un retardataire joue dès la question en cours');
  for (const p of [B, C, E]) await voter(p, 'Gros bobard');
  await voter(A, 'Faux d’Emma');

  // 6. Alice distribue, puis on file à la fin.
  e = await phase('revelation', 1);
  await appuyer(A, 'Tout montrer');
  await A.waitForSelector('.don-tuile');
  verifier(!/Question suivante/.test(await texte(A)), 'Alice donne ses gorgées avant de passer à la suite');
  await capture(A, '6-distribuer');
  await A.evaluate(() => { const t = [...document.querySelectorAll('.don-tuile')].find(x => /Bruno/.test(x.textContent)); t.click(); t.click(); });
  await appuyer(A, '^Donner$');
  await attendreQue(async () => (await ba()).gorgees[1] === 3, 10000, 'Bruno reçoit les gorgées d’Alice');
  verifier(true, 'le meilleur menteur donne ses 2 gorgées');
  for (let m = 2; m < 5; m++) {
    await Promise.all(tous.map(p => passer(p, 'Question suivante')));
    await phase('ecriture', m);
    await Promise.all(tous.map((p, i) => ecrire(p, 'mensonge ' + m + ' de ' + 'abcd'[i].repeat(5))));
    e = await phase('vote', m);
    await Promise.all(tous.map((p, i) => voter(p, i ? 'Mensonge ' + m + ' de aaaaa' : e.reponses.find(r => r.vraie).texte)));
    await phase('revelation', m);
  }
  await Promise.all(tous.map(p => passer(p, 'Voir le résultat')));
  await attendreQue(async () => (await etat(code)).phase === 'fin', 20000, 'fin');
  await fermerResultat(A);
  const fin = await texte(A);
  verifier(/Tu gagnes !/.test(fin) && /Meilleur menteur : toi/.test(fin), 'résultat : Alice gagne et reste la meilleure menteuse');
  await capture(A, '7-fin');
  await appuyer(A, '^Rejouer$');
  e = await phase('ecriture', 0, 'nouvelle partie');
  verifier(e.points.join() === '0,0,0,0' && e.nb_manches === 5, 'Rejouer relance une partie à quatre, avec les mêmes réglages');
  await Promise.all(tous.map(p => p.waitForSelector('#mensonge')));
  verifier(await A.inputValue('#mensonge') === '', 'le champ repart vide');
  for (const p of tous) await p.context().close();

  // 7. Grande Soirée : Admin01 et trois bots, son objet au moment du vote.
  const salle = (await (await fetch(API + '/creer-salon')).json()).code, S = await nouvelle();
  await S.context().addInitScript((c) => {
    localStorage.setItem('shield.nom', JSON.stringify('Admin01'));
    localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
  }, salle);
  await S.goto(PAGE + '?salon=' + salle);
  await attendreQue(async () => (await etat(salle)).joueurs?.length === 1, 20000, 'Admin01 dans le salon');
  for (let k = 0; k < 3; k++) await fetch(`${API}/salon/${salle}/bots/ajouter?par=Admin01`);
  const dire = msg => S.evaluate(m => Soiree.envoyerTable(m), msg).catch(() => {});
  await dire({ type: 'gs_creer', jeux: ['baratin'] });
  await attendre(500);
  await dire({ type: 'gs_regler', nb_jeux: 4, programme: ['baratin', 'baratin', 'baratin', 'baratin'] });
  await attendreQue(async () => { if ((await etat(salle)).jeu === 'baratin') return true; await dire({ type: 'gs_lancer' }); return false; }, 60000, 'la soirée lance Le Baratin');
  await fetch(`${API}/test/gs_poche/${salle}/Admin01?objets=baratin_tuyau`);
  await S.waitForFunction(() => document.getElementById('mensonge'));
  const pret = S.locator('#objets-jeu .onglet.pret');
  verifier(!await pret.count(), 'pas d’objet à jouer pendant qu’on écrit');
  await ecrire(S, 'un mensonge de plus');
  await S.waitForSelector('.rep-ba');
  await pret.waitFor();
  await pret.evaluate(b => b.click());
  await S.locator('#objets-jeu .fiche').waitFor();
  await attendre(450);
  await S.locator('#objets-jeu .liste button', { hasText: /^Utiliser$/ }).evaluate(b => b.click());
  await S.waitForSelector('.rep-ba.barree');
  const barrees = await S.evaluate(() => [...document.querySelectorAll('.rep-ba.barree')].map(b => b.disabled && b.querySelector('.texte').textContent));
  const vrai = (await etat(salle)).ba.reponses.find(r => r.vraie).texte;
  verifier(barrees.length === 2 && !barrees.includes(vrai) && !barrees.includes(false), 'Le tuyau barre deux mensonges : ' + barrees.join(', '));
  await capture(S, '8-tuyau');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
