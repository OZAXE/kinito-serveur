// Le Coup de feu dans de vrais navigateurs (4 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/coupdefeu_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. la difficulté choisie part avec le lancement, chacun lit SON poste, un rôle pris n'est plus libre ;
//   2. ma commande s'affiche chez moi seul, le poste des autres n'arrive jamais chez moi (sauf Chef de salle) ;
//   3. un ingrédient donné se raye chez celui qui l'a crié ; appuyer pour rien bloque le poste ;
//   4. service parfait : la table vote, le désigné boit ; l'amélioration votée est achetée ;
//   5. les imprévus : noms effacés, fût à pousser ensemble, postes échangés ;
//   6. page rechargée en plein service sans rien perdre, retardataire au travail tout de suite ;
//   7. service raté : une vie en moins ; à la troisième le bar ferme, « Rejouer » relance ;
//   8. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const PAGE = 'http://localhost:8765/coupdefeu-3d-jeu.html';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const attendre = ms => new Promise(r => setTimeout(r, ms));
const lireEtat = async code => (await fetch(`${API}/test/etat/${code}`)).json();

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
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: dessiner ? 2 : 1 });
    await equiper(ctx, { dessiner });
    const p = await ctx.newPage();
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    p.recus = [];
    p.on('websocket', ws => ws.on('framereceived', f => { try { p.recus.push(JSON.parse(f.payload)); } catch (e) { /* pas du JSON */ } }));
    return p;
  };
  const capture = async (p, nom, delai = 1500) => {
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
    await attendreQue(async () => (await lireEtat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const etat = async () => { const e = await lireEtat(code); return { ...e.cf, phase: e.phase }; };
  const phase = (ph, test = () => true) => attendreQue(async () => { const e = await etat(); return e.phase === ph && test(e) && e; }, 60000, ph);
  const regler = (quoi, valeur) => fetch(`${API}/test/cf_regler/${code}/${quoi}/${encodeURIComponent(valeur)}`);
  const prets = () => Promise.all(pages.map(p => appuyer(p, 'On ouvre')));
  // Appuie sur un bouton du poste : simple, dose, ou à tenir une seconde.
  const donner = async (p, id, val) => {
    const s = `.poste-cf button[data-bouton="${id}"]` + (val === null ? '' : `[data-valeur="${val}"]`);
    await p.waitForFunction(x => document.querySelector(x) && !document.querySelector('.poste-cf.bloque'), s);
    if (await p.evaluate(x => document.querySelector(x).classList.contains('tenir'), s)) {
      await p.evaluate(x => document.querySelector(x).dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })), s);
      await attendre(1100);
    } else await p.evaluate(x => document.querySelector(x).click(), s);
  };
  // Sert un ingrédient d'une commande en cours : { pour, id }.
  const servirUn = async (pour) => {
    const e = await etat(), c = e.commandes[pour], x = c.etapes.find(y => !y.fait), chez = e.postes.findIndex(l => l.includes(x.id));
    await donner(pages[chez], x.id, x.val);
    await attendreQue(async () => (await etat()).donnes[chez] > e.donnes[chez], 15000, 'ingrédient donné');
    return chez;
  };

  // 1. La difficulté, le poste, les rôles.
  await appuyer(A, '^Tranquille$');
  await capture(A, '1-salon', 1500);
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('briefing');
  verifier(e.service === 0 && e.postes.every(l => l.length === 3), 'premier briefing, trois boutons chacun');
  await regler('fin', 90);
  await Promise.all(pages.map(p => p.waitForFunction(() => document.querySelectorAll('.puces-cf span').length === 3)));
  await appuyer(A, 'Patron');
  await B.waitForFunction(() => [...document.querySelectorAll('#panneau button')].some(b => /Patron.*Alice/.test(b.textContent) && b.disabled));
  await appuyer(B, 'Chef de salle');
  await lire(B, 'Alice : .*Chloe : .*David : ');
  verifier(true, 'un rôle pris ne l’est plus par un autre, le Chef de salle lit tous les postes');
  await capture(A, '2-briefing', 2500);
  await prets();

  // 2. et 3. Le service.
  await phase('service');
  e = await phase('service', x => x.commandes.some(Boolean));
  // La machine de la CI est lente : les clients attendent, jusqu'au service qu'on rate exprès.
  await regler('patience', 200);
  const calme = setInterval(() => regler('patience', 6).catch(() => {}), 4000);
  const qui = e.commandes.findIndex(Boolean);
  await lire(pages[qui], 'crie-la');
  const textes = await pages[qui].evaluate(() => [...document.querySelectorAll('.commande-cf li')].map(x => x.textContent));
  verifier(textes.length === e.commandes[qui].etapes.length, 'la commande s’affiche chez ' + noms[qui] + ' : ' + textes.join(', '));
  const nb = () => pages[qui].evaluate(() => document.querySelectorAll('.commande-cf li.fait').length);
  const chez = await servirUn(qui);
  await attendreQue(async () => await nb() === 1 || !(await etat()).commandes[qui], 10000, 'ingrédient rayé');
  verifier(chez !== qui, 'l’ingrédient était chez un autre, il se raye chez ' + noms[qui]);
  await servirUn(qui);
  e = await etat();
  verifier(e.servies[qui] === 1, 'commande servie');
  const fuites = pages.flatMap((p, i) => p.recus.filter(m => (m.type === 'cf_prive' && (m.index !== i || (m.carte && i !== 1)))
    || (m.type === 'cf_etat' && ('postes' in m || m.cris.length || m.commandes.some(c => c && 'etapes' in c)))));
  verifier(!fuites.length, 'ni le poste ni la commande des autres' + (fuites.length ? ' : ' + JSON.stringify(fuites[0]).slice(0, 200) : ''));
  await phase('service', x => x.commandes.some(Boolean));
  // Un bouton que personne ne demande.
  e = await etat();
  const voulus = e.commandes.filter(Boolean).flatMap(c => c.etapes.filter(x => !x.fait).map(x => x.id));
  const [fautif, inutile] = e.postes.flatMap((l, i) => l.map(id => [i, id])).find(([, id]) => !voulus.includes(id));
  const val = await pages[fautif].evaluate(id => document.querySelector(`.poste-cf button[data-bouton="${id}"]`).dataset.valeur || null, inutile);
  await donner(pages[fautif], inutile, val);
  await pages[fautif].waitForFunction(() => document.querySelector('.poste-cf.bloque'));
  verifier((await etat()).casses[fautif] === 1, 'appuyer pour rien : cassé, poste bloqué');
  await capture(A, '3-service', 3500);

  // 4. Service parfait (quatre clients servis au moins), vote, amélioration.
  await attendreQue(async () => {
    const x = await etat();
    if (x.servies.reduce((a, b) => a + b) >= 4) return true;
    const k = x.commandes.findIndex(Boolean);
    if (k >= 0) await servirUn(k);
    return false;
  }, 60000, 'quatre clients servis');
  await regler('fin', 0);
  await phase('tournee');
  await capture(A, '4-parfait', 2600);
  await Promise.all(pages.map(p => appuyer(p, '^David')));
  e = await phase('bilan');
  verifier(e.bilan.parfait && e.bilan.boit.join() === '0,0,0,3', 'service parfait : David, désigné, boit 3 gorgées');
  await lire(D, 'Toi 3 gorgées');
  await Promise.all(pages.map(p => appuyer(p, 'La suite')));
  e = await phase('briefing', x => x.service === 1);
  await regler('imprevus', 'panne,fut');
  await regler('caisse', 500);
  await regler('fin', 90);
  const prix = e.offres[0].prix;
  await Promise.all(pages.map(p => p.waitForFunction(() => [...document.querySelectorAll('#panneau button')].some(b => /On garde/.test(b.textContent)))));
  await capture(A, '5-briefing-imprevu', 1500);
  await Promise.all(pages.map(p => appuyer(p, '\\(' + prix + '.€\\)')));
  await attendreQue(async () => (await etat()).votes.every(Boolean), 10000, 'quatre votes');
  await prets();
  e = await phase('service', x => x.service === 1);
  verifier(e.achats.length === 1 && e.caisse === 500 - prix, 'amélioration achetée ensemble : ' + e.achats.join());

  // 5. et 6. Les imprévus, la page rechargée, le retardataire.
  await phase('service', x => x.commandes.some(Boolean));
  await regler('imprevu', 'panne');
  await C.waitForFunction(() => /\?\?\?/.test(document.querySelector('.poste-cf').textContent));
  verifier(true, 'panne : les noms s’effacent');
  await capture(A, '6-panne', 1600);
  await C.waitForFunction(() => !/\?\?\?/.test(document.querySelector('.poste-cf').textContent));
  await regler('imprevu', 'fut');
  await lire(A, 'Pousser le fût');
  await capture(A, '7-fut', 300);
  await Promise.all(pages.map(p => appuyer(p, 'Pousser le fût')));
  await attendreQue(async () => !(await etat()).fut, 15000, 'fût changé');
  verifier(!(await etat()).rates, 'tout le monde pousse : fût changé, aucun client perdu');
  const avant = JSON.stringify((await etat()).postes);
  await regler('imprevu', 'echange');
  e = await attendreQue(async () => { const x = await etat(); return JSON.stringify(x.postes) !== avant && x; }, 15000, 'postes échangés');
  await Promise.all(pages.map((p, i) => p.waitForFunction(l => l.every(id => document.querySelector(`.poste-cf button[data-bouton="${id}"]`)), e.postes[i])));
  verifier(true, 'postes échangés, chacun voit ses nouveaux boutons');
  await C.goto(PAGE + '?salon=' + code);
  await C.waitForFunction(l => l.every(id => document.querySelector(`.poste-cf button[data-bouton="${id}"]`)), e.postes[2]);
  verifier(true, 'page rechargée en plein service : le poste est là');
  const E = await nouvelle();
  await rejoindre(E, code, 'Emma');
  await attendreQue(async () => (await etat()).postes.length === 5, 20000, 'Emma dans la partie');
  pages.push(E); noms.push('Emma');
  await E.waitForFunction(() => document.querySelectorAll('.poste-cf [data-bouton]').length >= 3);
  verifier(true, 'Emma arrive en plein service et a son poste');

  // 7. Service raté, puis jusqu'au bout.
  clearInterval(calme);
  await attendreQue(async () => {
    await regler('patience', -500);
    return (await etat()).phase !== 'service';
  }, 90000, 'service raté');
  e = await phase('bilan');
  verifier(e.vies === 2 && e.bilan.rate && e.bilan.boit.every(n => n === 2), 'service raté : une vie en moins, tout le monde boit 2');
  await lire(A, 'Service raté.*Manquait');
  await capture(A, '8-rate', 2600);
  await attendreQue(async () => {
    const x = await etat();
    if (x.phase === 'fin') return true;
    if (x.phase !== 'attente') await regler('fin', 0);
    await attendre(300);
    return false;
  }, 60000, 'fin de partie');
  e = await phase('fin');
  await Promise.all(pages.map(fermerResultat));
  await lire(A, 'Le bar a fermé');
  const lignes = await A.evaluate(() => [...document.querySelectorAll('#panneau .ligne-cf > b')].map(x => parseInt(x.textContent, 10)));
  verifier(lignes.length === 5 && lignes.join() === [...e.points].sort((x, y) => y - x).join(), 'classement dans l’ordre des points : ' + lignes.join(', '));
  await capture(A, '9-fin', 3000);
  await appuyer(A, '^Rejouer$');
  e = await phase('briefing');
  verifier(e.points.join() === '0,0,0,0,0' && e.vies === 3, 'Rejouer relance une partie à cinq');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([x, q]) => console.log(x.padEnd(6), q));
  const echecs = resultats.filter(x => x[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
