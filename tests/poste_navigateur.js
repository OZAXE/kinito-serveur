// Partie du Poste-frontière dans de vrais navigateurs (7 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/poste_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. chaque téléphone montre son rôle et son passeport, et rien des autres ;
//   2. le guichet : la personne appelée voit ses papiers, le Douanier vérifie au registre, la table lit la réponse ;
//   3. les lettres : on change d'avis, personne d'autre ne le voit, seul le nombre sort au verdict ;
//   4. une page rechargée retrouve son passeport et sa lettre ;
//   5. le verdict, la vengeance contre l'indic, puis tous les rôles au bilan ;
//   6. un retardataire regarde, puis fait la queue ; « Rejouer » garde le réglage ; aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, dessinerPourDeVrai, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const PAGE = SITE + 'poste-3d-jeu.html';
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
    await equiper(ctx);
    const p = await ctx.newPage();
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    return p;
  };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    // La 3D n'est dessinée que le temps de l'image : sept scènes à la fois ralentiraient toute la partie.
    await attendre(1200);
    await dessinerPourDeVrai(p, 8000);
    await p.evaluate(() => { window.__dessiner = true; });
    await attendre(400);
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
    await p.evaluate(() => { window.__dessiner = false; });
  };
  const texte = p => p.evaluate(() => document.getElementById('panneau').innerText);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif) => {
    await p.waitForFunction(m => [...document.querySelectorAll('#panneau button')].some(b => new RegExp(m).test(b.textContent) && !b.disabled), motif);
    await p.evaluate(m => [...document.querySelectorAll('#panneau button')].find(x => new RegExp(m).test(x.textContent) && !x.disabled).click(), motif);
  };
  const lire = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').innerText), motif);
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };

  const noms = ['Alice', 'Bruno', 'Chloe', 'David', 'Emma', 'Farid', 'Gaelle'];
  const tous = await Promise.all(noms.map(nouvelle));
  const [A] = tous;
  await A.goto(PAGE);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < noms.length; k++) {
    await rejoindre(tous[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const po = async () => (await etat(code)).po;
  const phase = (ph) => attendreQue(async () => { const e = await etat(code); return e.phase === ph && e.po ? e.po : null; }, 25000, ph);
  // Le chrono de la phase : le temps du test ne doit pas décider à la place des joueurs.
  const chrono = (s) => fetch(`${API}/test/po_echeance/${code}/${s}`);

  // 1. Réglage, puis les papiers.
  await appuyer(A, '4 Douaniers');
  await capture(A, '0-salon');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('papiers');
  await chrono(300);
  verifier(e.ordre.length === 4, '4 services demandés, ' + e.ordre.length + ' reçus');
  const D = e.douanier, de = (r) => e.file.filter(i => e.roles[i] === r);
  const [c1, c2] = [e.indique, de('contrebandier').find(i => i !== e.indique)], [k] = de('complice'), [ind] = de('indic'), [v1, v2] = de('voyageur');
  await lire(tous[D], 'Tu es le Douanier');
  await Promise.all([lire(tous[c1], 'Contrebandier'), lire(tous[k], 'Complice'), lire(tous[ind], 'Indic'), lire(tous[v1], 'Voyageur')]);
  // Tout ce que chaque page a reçu et montre : aucun passeport ni rôle d'un autre.
  let fuite = '';
  for (const i of e.file) {
    const t = await texte(tous[i]), p = e.passeports[i], trous = e.trous[i] || [];
    // Ligne entière : « un an » se lit aussi dans « chez un ancien collègue ».
    for (const [cle, valeur] of Object.entries(p.champs)) if (t.split('\n').includes(valeur) === trous.includes(cle)) fuite += ` ${noms[i]} ${cle}`;
    for (const j of e.file) if (j !== i) for (const valeur of Object.values(e.passeports[j].champs)) if (t.split('\n').includes(valeur)) fuite += ` ${noms[i]} lit ${noms[j]}`;
    if ((t.match(/illisible/g) || []).length < trous.length || (!trous.length && t.includes('\nillisible'))) fuite += ' trous de ' + noms[i];
  }
  verifier(!fuite, 'chacun lit son passeport, avec ses seuls trous' + fuite);
  const tk = await texte(tous[k]), ti = await texte(tous[ind]);
  verifier(tk.includes(noms[c1]) && tk.includes(noms[c2]) && ti.includes(noms[c1]) && !ti.includes(noms[c2]), 'le complice connaît les contrebandiers, l’indic un seul');
  const tv = await texte(tous[v1]);
  verifier(![c1, c2, k, ind].some(i => tv.includes(noms[i])), 'le voyageur ne connaît personne');
  await capture(tous[D], '1-douanier'); await capture(tous[c1], '1-contrebandier'); await capture(tous[k], '1-complice');
  await Promise.all(tous.map(p => appuyer(p, '^Prêt$')));

  // 2. Le guichet.
  e = await phase('guichet');
  await chrono(300);
  const premier = e.au_guichet, temoin = e.file.find(i => i !== premier);
  await lire(tous[premier], 'À toi, réponds');
  await lire(tous[D], 'patron');
  await capture(tous[premier], '2-au-guichet');
  await tous[D].evaluate(() => [...document.querySelectorAll('.questions-po li')].find(l => /patron/.test(l.textContent)).querySelector('button').click());
  const patron = e.passeports[premier].champs.patron;
  await Promise.all([lire(tous[D], 'Patron : ' + patron), lire(tous[temoin], 'patron : ' + patron), lire(tous[premier], 'registre dit')]);
  verifier(true, 'une vérification au registre s’affiche chez tout le monde');
  await capture(tous[D], '2-douanier');

  // 3. Les lettres.
  const auteur = e.file.find(i => i !== premier && i !== temoin), cible = premier;
  const avant = await texte(tous[temoin]);
  await appuyer(tous[auteur], '^Personne$');
  await lire(tous[auteur], 'Tu ne dénonces personne');
  await appuyer(tous[auteur], '^' + noms[cible] + '$');
  await lire(tous[auteur], 'Ta lettre dénonce ' + noms[cible]);
  await attendre(400);
  verifier(await texte(tous[temoin]) === avant && !/lettres? *anonymes? reçue/.test(await texte(tous[D])), 'une lettre écrite ne se voit nulle part ailleurs');
  await capture(tous[auteur], '3-lettre');
  // 4. Page rechargée.
  await tous[auteur].goto(PAGE + '?salon=' + code);
  await lire(tous[auteur], 'Ta lettre dénonce ' + noms[cible]);
  await appuyer(tous[auteur], 'Revoir mon passeport');
  await lire(tous[auteur], 'Raison du voyage');
  verifier(true, 'page rechargée : la lettre et le passeport sont retrouvés');

  // La file avance, au rythme du Douanier.
  await attendre(3000);
  for (let n = 1; n < 6; n++) {
    await appuyer(tous[D], 'Au suivant');
    await attendreQue(async () => (await po()).vus.length === n + 1, 15000, 'personne ' + (n + 1));
    await chrono(300);
    await attendre(3100);
  }
  await appuyer(tous[D], 'Fermer le guichet');
  await phase('courrier');
  await chrono(300);
  for (const i of e.file.filter(j => j !== auteur)) {
    const contre = i === ind || i === v1 ? c1 : null;
    await appuyer(tous[i], contre === null ? '^Personne$' : '^' + noms[contre] + '$');
  }

  // 5. Le verdict : c1 et un voyageur arrêtés, c2 passe.
  await phase('verdict');
  await chrono(300);
  const lettres = 2 + (cible === c1 ? 1 : 0) - (auteur === ind || auteur === v1 ? 1 : 0);
  await lire(tous[D], noms[c1] + '\\s*✉️ ' + lettres + ' lettre');
  verifier(!(await texte(tous[v1])).includes('Arrêter') && !new RegExp('contrebandier|complice', 'i').test((await texte(tous[v1])).replace(/Voyageur[^]*/, '')), 'au verdict, seul le nombre de lettres sort');
  await appuyer(tous[D], '^' + noms[c1]);
  await appuyer(tous[D], '^' + noms[v2]);
  await lire(tous[D], 'Arrêter .* et ');
  await capture(tous[D], '4-verdict');
  await appuyer(tous[D], '^Arrêter');
  await phase('vengeance');
  await chrono(300);
  await lire(tous[c1], 'Trouve celui qui t’a vendu');
  verifier(!/Trouve celui/.test(await texte(tous[c2])), 'un contrebandier en fuite ne se montre pas');
  await capture(tous[c1], '5-vengeance');
  await appuyer(tous[c1], '^' + noms[ind] + '$');
  e = await phase('bilan');
  await chrono(300);
  // La lettre du début est écrite par une personne au hasard : si c2 a dénoncé c1, il gagne un point de plus.
  verifier(e.resultat.points[c2] === 3 + (auteur === c2 && cible === c1 ? 1 : 0) && e.resultat.points[v2] >= 2 && e.resultat.points[D] === 2 && e.resultat.repere && e.resultat.boit[D] === 2 && e.resultat.boit[c1] >= 2,
    'points et gorgées du service : ' + JSON.stringify([e.resultat.points, e.resultat.boit]));
  await lire(tous[v1], noms[c2] + ', contrebandier');
  await lire(tous[v1], 'démasquer');
  await capture(tous[v1], '6-bilan');

  // 6. Un retardataire, puis la fin et « Rejouer ».
  const H = await nouvelle();
  await rejoindre(H, code, 'Hugo');
  await attendreQue(async () => (await po()).points.length === 8, 20000, 'Hugo à table');
  await chrono(0);
  e = await phase('papiers');
  await chrono(300);
  await lire(H, 'Voyageur|Contrebandier|Complice|Indic');
  verifier(e.file.includes(7), 'le retardataire fait la queue au service suivant');
  tous.push(H);
  for (let service = 1; service < 4; service++) {
    await attendreQue(async () => {
      const x = await etat(code);
      if (x.phase === 'fin' || x.po.service > service) return true;
      await chrono(0);
      return false;
    }, 60000, 'service ' + (service + 1));
  }
  await attendreQue(async () => (await etat(code)).phase === 'fin', 15000, 'fin');
  await fermerResultat(A);
  await lire(A, '🏆');
  await capture(A, '7-fin');
  await A.goto(PAGE + '?salon=' + code);
  await lire(A, '🏆');
  await fermerResultat(A);
  await appuyer(A, '^Rejouer$');
  e = await phase('papiers');
  verifier(e.points.length === 8 && e.ordre.length === 4 && e.points.every(p => p === 0), 'Rejouer relance une partie à huit, avec le même réglage');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
