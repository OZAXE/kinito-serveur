// Partie complète des Patrons de bar dans de vrais navigateurs (4 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/patrons_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre de semaines choisi part avec le lancement, chacun lit la foule annoncée, les onglets s'ouvrent jour par jour ;
//   2. ni ordres, ni caisse, ni vraie foule n'arrive sur un téléphone avant l'ouverture, ni l'auteur d'un coup bas ensuite ;
//   3. prix, fûts, embauche, concert, coup bas et travaux arrivent au serveur ; page rechargée, tout est encore là ;
//   4. au bilan, chacun lit ses comptes, le premier offre sa tournée, la victime accuse ;
//   5. un retardataire entre et joue tout de suite ;
//   6. la partie va au bout, le classement suit les valeurs, « Rejouer » relance ;
//   7. aucune erreur JavaScript, rien ne déborde en largeur.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const PAGE = 'http://localhost:8765/patrons-3d-jeu.html';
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
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    p.recus = [];
    p.on('websocket', ws => ws.on('framereceived', f => { try { p.recus.push(JSON.parse(f.payload)); } catch (e) { /* pas du JSON */ } }));
    return p;
  };
  const debordements = [];
  const capture = async (p, nom, delai = 1500) => {
    const trop = await p.evaluate(() => { const e = document.getElementById('panneau'); return e.scrollWidth - e.clientWidth; });
    if (trop > 1) debordements.push(nom + ' (' + trop + ' px)');
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await attendre(delai);
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  const lire = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').textContent), motif);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif, zone = '#panneau') => {
    await p.waitForFunction(([m, z]) => [...document.querySelectorAll(z + ' button')].some(b => new RegExp(m).test(b.textContent) && !b.disabled), [motif, zone]);
    await p.evaluate(([m, z]) => [...document.querySelectorAll(z + ' button')].find(b => new RegExp(m).test(b.textContent) && !b.disabled).click(), [motif, zone]);
  };
  const onglet = (p, nom) => appuyer(p, nom, '.onglets-lp');
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };

  const noms = ['Alice', 'Bruno', 'Chloe', 'David'];
  const pages = [];
  for (let k = 0; k < 4; k++) pages.push(await nouvelle(!!CAPTURES && k === 0));
  const [A, B, C, D] = pages;
  await A.goto(PAGE);
  await capture(A, '0-accueil', 4000);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 4; k++) {
    await rejoindre(pages[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const phase = (ph, soir) => attendreQue(async () => {
    const e = await etat(code);
    return e.phase === ph && e.lp && (!soir || e.lp.soir === soir - 1) && e.lp;
  }, 110000, ph + ' ' + (soir || ''));
  // Les ordres du joueur i, une fois arrivés au serveur.
  const ordres = (i, attendus) => attendreQue(async () => {
    const o = (await etat(code)).lp.ordres[i];
    return Object.entries(attendus).every(([k, v]) => JSON.stringify(o[k]) === JSON.stringify(v));
  }, 10000, noms[i] + ' : ' + JSON.stringify(attendus));
  const valider = (qui = pages) => Promise.all(qui.map(p => appuyer(p, '^Valider$')));
  const suivant = (qui = pages) => Promise.all(qui.map(p => appuyer(p, 'Soir suivant|Voir le résultat')));
  const jouer = async (soir, avant = async () => {}) => {
    await phase('journee', soir);
    await Promise.all(pages.map(p => p.waitForSelector('.onglets-lp')));
    await avant();
    await valider();
    return phase('bilan', soir);
  };

  // 1. Réglage, foule annoncée, onglets fermés.
  await appuyer(A, '^1$');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('journee', 1);
  verifier(e.nb_soirs === 7, 'une semaine demandée, ' + e.nb_soirs + ' soirs reçus');
  await Promise.all(pages.map(p => lire(p, 'Étudiants.*Habitués.*Mélomanes')));
  const ouverts = () => A.evaluate(() => [...document.querySelectorAll('.onglets-lp button')].filter(b => !b.disabled).length);
  verifier(await ouverts() === 1, 'lundi : seul « Mon bar » est ouvert');

  // 3. Prix et fûts, puis page rechargée.
  await appuyer(A, '^4 €$', '.prix-lp');
  await appuyer(A, '^\\+$', '.cave-lp');
  await ordres(0, { prix: 4 });
  const futs = (await etat(code)).lp.ordres[0].futs;
  await A.goto(PAGE + '?salon=' + code);
  await lire(A, futs + ' fût');
  verifier(await A.evaluate(() => document.querySelector('.prix-lp .choisi').textContent) === '4 €', 'page rechargée : le prix et les ' + futs + ' fût(s) sont toujours là');
  for (const [i, prix] of [[1, 5], [2, 6], [3, 9]]) { await appuyer(pages[i], '^' + prix + ' €$', '.prix-lp'); await ordres(i, { prix }); }
  await capture(A, '1-lundi');
  // 2. Rien de secret avant l'ouverture.
  const cles = ['ordres', 'argent', 'caves', 'surprise', 'foule', 'auteurs'];
  const fuites = pages.flatMap((p, i) => p.recus.filter(m => m.type === 'lp_prive' ? m.index !== i || m.tuyau : cles.some(c => c in m)));
  verifier(!fuites.length, 'ni ordres, ni caisse des autres, ni vraie foule' + (fuites.length ? ' : ' + JSON.stringify(fuites[0]).slice(0, 200) : ''));
  await valider();
  if (CAPTURES) { await phase('soiree', 1); await capture(A, '2-ouverture', 900); await capture(A, '3-soiree', 5000); }
  e = await phase('bilan', 1);

  // 4. Les comptes et la tournée.
  await Promise.all(pages.map((p, i) => lire(p, 'Recette' + (e.cloture.recettes[i] ? '\\+' + e.cloture.recettes[i] : '0') + ' €')));
  verifier(true, 'chacun lit sa recette : ' + e.cloture.recettes.join(', '));
  const roi = e.cloture.roi, victime = (roi + 1) % 4;
  await capture(A, '4-bilan');
  await appuyer(pages[roi], '^' + noms[victime] + '$', '.cibles-lp');
  e = await attendreQue(async () => { const x = (await etat(code)).lp; return x.cloture.tournee === victime && x; }, 10000, 'la tournée');
  verifier(e.cloture.boit[victime] >= 2, noms[roi] + ' offre sa tournée à ' + noms[victime]);

  // 5. Un retardataire.
  await suivant();
  await phase('journee', 2);
  const E = await nouvelle();
  await rejoindre(E, code, 'Emma');
  e = await attendreQue(async () => { const x = (await etat(code)).lp; return x.argent.length === 5 && x; }, 20000, 'Emma dans la partie');
  pages.push(E); noms.push('Emma');
  verifier(e.argent.slice(0, 4).includes(e.argent[4]), 'Emma ouvre une copie du bar du dernier : ' + e.argent[4] + ' €');
  await jouer(2, async () => {
    verifier(await ouverts() === 2, 'mardi : l’équipe s’ouvre');
    await onglet(A, 'Équipe');
    await A.evaluate(() => [...document.querySelectorAll('.carte-lp')].find(c => /Barman/.test(c.textContent)).querySelector('.pm:last-child').click());
    await ordres(0, { embauche: 'barman' });
    await capture(A, '5-equipe');
  });
  verifier((await etat(code)).lp.equipes[0].barman >= 1, 'le barman d’Alice est embauché');
  await suivant();
  await jouer(3, async () => {
    await onglet(A, 'Concert');
    await appuyer(A, 'Groupe|groupe', '.cartes-lp');
    await ordres(0, { concert: 1 });
    await capture(A, '6-concert');
  });
  await suivant();

  // Le coup bas de Bruno chez Alice, anonyme.
  e = await jouer(4, async () => {
    await onglet(B, 'Coup bas');
    await appuyer(B, 'Faux avis', '.cartes-lp');
    await appuyer(B, '^Alice', '.cibles-lp');
    await ordres(1, { coup: { id: 'avis', cible: 0 } });
    await onglet(A, 'Coup bas');
    await appuyer(A, 'Boules', '.cartes-lp');
    await capture(A, '7-coup-bas');
    await appuyer(A, 'Boules', '.cartes-lp');
  });
  const auCoup = (await etat(code)).lp.cloture.coups.find(c => c.cible === 0);
  verifier(auCoup && auCoup.id === 'avis' && !auCoup.pris && auCoup.auteur === null, 'Alice est sabotée, sans nom');
  await lire(A, 'Qui t’a fait');
  const recu = A.recus.filter(m => m.type === 'lp_etat' && m.phase === 'bilan' && m.soir === 4);
  verifier(recu.length && recu.every(m => !('auteurs' in m) && m.cloture.coups.every(c => c.pris || c.id === 'debauche' || c.auteur === null)), 'l’auteur ne part pas à la table');
  await capture(A, '8-sabotee');
  await A.evaluate(() => [...document.querySelectorAll('.action-lp')].find(x => /Qui t’a fait/.test(x.textContent)).querySelectorAll('button')[0].click());
  e = await attendreQue(async () => { const x = (await etat(code)).lp; return x.cloture.accusations.length && x; }, 10000, 'l’accusation');
  verifier(e.cloture.accusations[0].juste === true && e.cloture.accusations[0].contre === 1, 'Alice démasque Bruno');
  await lire(C, 'Alice accuse Bruno : bien vu');

  await suivant();
  e = await jouer(5, async () => {
    verifier(await ouverts() === 5, 'vendredi : tout est ouvert');
    await onglet(A, 'Travaux');
    await capture(A, '9-travaux');
    const pris = await A.evaluate(() => { const b = [...document.querySelectorAll('.cartes-lp button')].find(x => !x.disabled); if (b) b.click(); return !!b; });
    if (pris) await attendreQue(async () => (await etat(code)).lp.ordres[0].travaux, 10000, 'le chantier d’Alice');
    e = pris;
  });
  if (e) verifier(true, 'vendredi joué, travaux : ' + JSON.stringify(e.travaux[0]));

  // 6. Jusqu'au bout.
  await suivant();
  await jouer(6);
  await suivant();
  e = await jouer(7);
  await lire(D, 'Dimanche : la rue découvre');
  await capture(A, '10-dimanche');
  await suivant();
  e = await attendreQue(async () => { const x = await etat(code); return x.phase === 'fin' && x.lp; }, 15000, 'fin');
  await fermerResultat(A);
  await lire(A, 'Nombre de semaines');
  const lignes = await A.evaluate(() => [...document.querySelectorAll('#panneau .ligne-lp b')].map(x => parseInt(x.textContent, 10)));
  verifier(lignes.length === 5 && lignes.join() === [...e.fortunes].sort((x, y) => y - x).join(), 'classement dans l’ordre des valeurs : ' + lignes.join(', '));
  await capture(A, '11-fin', 3000);
  await appuyer(A, '^Rejouer$');
  e = await phase('journee', 1);
  verifier(e.argent.length === 5 && new Set(e.argent).size === 1 && e.nb_soirs === 7, 'Rejouer relance une partie à cinq');

  verifier(!debordements.length, 'rien ne déborde en largeur' + (debordements.length ? ' : ' + debordements.join(', ') : ''));
  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([x, q]) => console.log(x.padEnd(6), q));
  const echecs = resultats.filter(x => x[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
