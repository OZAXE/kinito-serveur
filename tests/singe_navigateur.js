// « Singe » : des pages de jeu où quelqu'un appuie n'importe où, n'importe quand.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/singe_navigateur.js [jeu ...]   (DUREE=<secondes d'appuis par jeu>)
//
// Pour chaque jeu : des téléphones appuient au hasard sur les
// boutons visibles (parfois deux fois), rechargent la page, perdent le réseau. On vérifie :
//   - aucune erreur dans les pages ;
//   - (un appui qui fait quitter la page ramène à la table : on teste ce jeu-ci) ;
//   - la partie n'arrête jamais d'avancer (sinon : écran figé, plus aucun bouton utile) ;
//   - si le serveur oublie la partie (redémarrage), la page revient en salle d'attente.
const { chromium } = require('playwright');
const { equiper, pagePubliee } = require('./outils_navigateur');
const SITE = process.env.SITE || 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const GEL = +(process.env.GEL || 25) * 1000;     // 55 s pour les jeux à chrono long (nuit du Loup-Garou : 50 s)
// Ces cinq-là jouent 25 s au lieu de 40, pour que l'ensemble tienne dans le temps de la CI.
const LONGS = { loupgarou: 55, undercover: 55, mime: 45, quidenous: 35, justepinte: 35, bombe: 60,
  petitbac: 70, pacte: 60,
  casse: 105,
  bourse: 105, blackout: 110,
  patrons: 120,
  eclair: 70,            // un mini-jeu seul dure jusqu à 63 s, consigne et marge comprises
  comptoirs: 125,
  faussaire: 80,       // le vote dure 75 s
  curseur: 95,
  coupdefeu: 60 };
const JOUEURS = { kinito: 3, buckshot: 3, beerbattle: 3, menteur: 3, conquete: 2, pichenette: 2,
  loupgarou: 4, undercover: 3, mime: 4, quidenous: 3, justepinte: 2, casino: 3, telephone: 3,
  baratin: 3,
  bombe: 3,
  encheres: 3,
  petitbac: 3,
  pacte: 3,
  eclair: 3,
  bourse: 3,
  poste: 4,
  casse: 3 ,
  blackout: 3,
  patrons: 3,
  comptoirs: 2,
  faussaire: 4,
  curseur: 4,
  coupdefeu: 3 };
const PAGES = { telephone: 'telephone-jeu.html' };      // les autres : <jeu>-3d-jeu.html
const JEUX = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(JOUEURS);
const attendre = ms => new Promise(r => setTimeout(r, ms));
const ENSEMBLE = 2;      // jeux essayés en même temps : un par un, la liste dépasse les 15 min de la CI
let echecs = 0;
async function attendreQue(test, delai) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* on réessaie */ } await attendre(250); }
  return null;
}
const lire = async chemin => (await fetch(API + chemin)).json();

// Appuie sur un bouton au hasard du panneau (deux fois de suite, parfois).
const appuyer = page => page.evaluate(() => {
  // Les champs reçoivent n'importe quoi : un nombre, du vide, un pavé, des symboles.
  const champs = [...document.querySelectorAll('#panneau input')].filter(c => c.getClientRects().length);
  for (const c of champs) if (Math.random() < 0.4) {
    c.value = ['12', '-3', '1e9', '', '   ', '1 000,5', 'abc 😀 <b>x</b>', 'a déjà raté un train', 'é'.repeat(200)][Math.floor(Math.random() * 9)];
    c.dispatchEvent(new Event('input', { bubbles: true }));
  }
  const visibles = [...document.querySelectorAll('#panneau button, #panneau .carte, #panneau .carte-jeu, #panneau [role=button], .res-voile, #vue button, #vue .votable, #vue summary, #panneau .tuile, #panneau .don-tuile, #panneau .mini-role, #panneau .carte-role, #panneau .mot-secret')]
    .filter(b => !b.disabled && b.getClientRects().length && !/quitter|tous les jeux|accueil|déconn/i.test(b.textContent));
  const b = visibles[Math.floor(Math.random() * visibles.length)];
  if (!b) return null;
  const texte = b.textContent.trim().slice(0, 40);
  b.click();
  if (Math.random() < 0.2 && b.isConnected) b.click();
  return texte;
});

async function tester(nav, jeu, dire) {
  const verifier = (ok, quoi) => { dire((ok ? '   OK    ' : '   ÉCHEC ') + quoi); if (!ok) echecs++; };
  const gel = Math.max(GEL, (LONGS[jeu] || 0) * 1000);
  const duree = +(process.env.DUREE || (LONGS[jeu] ? 25 : 40)) * 1000;
  const { code } = await lire('/creer-salon');
  const erreurs = [], pages = [];
  const adresse = (PAGES[jeu] || jeu + '-3d-jeu.html') + '?salon=' + code;
  for (let i = 0; i < JOUEURS[jeu]; i++) {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 780 } });
    await equiper(ctx);
    await ctx.addInitScript(([n, c]) => {
      localStorage.setItem('shield.nom', JSON.stringify(n));
      localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
    }, [['Léa', 'Tom', 'Zoé', 'Max'][i], code]);
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(String(e.stack || e).slice(0, 400)));
    p.on('console', m => { if (m.type() === 'error' && !/ERR_|WebSocket|Failed to load|net::/.test(m.text())) erreurs.push(m.text().slice(0, 400)); });
    await p.goto(SITE + adresse);
    pages.push(p);
  }
  const etat = () => lire('/test/etat/' + code);
  await attendreQue(async () => (await etat()).joueurs.length === pages.length, 30000);
  const lance = await attendreQue(async () => {
    await pages[0].evaluate(() => {
      const b = [...document.querySelectorAll('#panneau button, #vue button')].find(x => /Démarrer|Coup d’envoi|Ouvrir le casino|Lancer la partie|Allumer la mèche/.test(x.textContent) && !x.disabled);
      if (b) b.click();
    });
    return (await etat()).en_partie;
  }, 20000);
  verifier(lance, 'la partie démarre');
  if (!lance) return;

  const fin = Date.now() + duree;
  let empreinte = '', change = Date.now(), pire = 0, coups = 0, sorties = 0;
  const appuis = {};
  while (Date.now() < fin && !(Date.now() - change > gel)) {
    for (const p of pages) {
      // Un appui l'a emmené sur une autre page (accueil, autre jeu) : il revient à la table.
      if (!p.url().includes(adresse)) { sorties++; await p.goto(SITE + adresse).catch(() => {}); }
      const texte = await appuyer(p).catch(() => null);
      if (texte) { appuis[texte] = (appuis[texte] || 0) + 1; }
      // Et n'importe où sur la table (cases, capsules, joueurs).
      await p.mouse.click(20 + Math.random() * 350, 60 + Math.random() * 420).catch(() => {});
      const x = Math.random();
      if (x < 0.006) await p.reload().catch(() => {});
      else if (x < 0.012) await lire('/test/couper/' + code + '/' + encodeURIComponent(['Léa', 'Tom', 'Zoé', 'Max'][pages.indexOf(p)]));
    }
    await attendre(150);
    const e = await lire('/test/empreinte/' + code);
    if (e.empreinte !== empreinte) { empreinte = e.empreinte; change = Date.now(); coups++; }
    pire = Math.max(pire, Date.now() - change);
  }
  verifier(Date.now() - change < gel, `la partie avance sans arrêt (${coups} coups, plus longue attente ${Math.round(pire / 1000)} s)`);
  if (Date.now() - change >= gel) {
    dire(JSON.stringify(await lire('/test/empreinte/' + code)).slice(0, 1500));
    for (const p of pages) dire('      écran : ' + (await p.evaluate(() => (document.querySelector('#message, #rappel') || {}).textContent + ' | ' + document.querySelector('#panneau, #vue').innerText)).replace(/\s+/g, ' ').slice(0, 300));
  }
  if (process.env.DETAIL) dire(JSON.stringify(appuis) + ' sorties de page : ' + sorties);

  // Le serveur oublie la partie, comme après une nouvelle version.
  // (Un site publié avant ce retour automatique ne sait pas le faire : on ne le lui demande pas.)
  const sait = (await (await fetch(SITE + 'commun/soiree.js')).text()).includes('suivrePartie');
  for (const p of pages) if (!p.url().includes(adresse)) await p.goto(SITE + adresse).catch(() => {});
  if (sait) await lire('/test/oublier/' + code); else dire('   (site sans retour automatique : passé)');
  for (const p of sait ? pages : []) {
    const attente = await attendreQue(() => p.evaluate(() => /salle d’attente/i.test(document.querySelector('#panneau, #vue').innerText)), 25000);
    verifier(attente, 'serveur redémarré : retour en salle d’attente');
    if (!attente) dire('      écran : ' + (await p.evaluate(() => document.body.innerText)).replace(/\s+/g, ' ').slice(0, 500));
  }
  verifier(!erreurs.length, 'aucune erreur dans les pages' + (erreurs.length ? ' : ' + [...new Set(erreurs)].slice(0, 5).join('\n') : ''));
  for (const p of pages) await p.context().close();
}

(async () => {
  const file = [...JEUX];
  await Promise.all(Array.from({ length: ENSEMBLE }, async () => {
    for (let jeu = file.shift(); jeu; jeu = file.shift()) {
      const lignes = ['== ' + jeu];      // affichées d'un bloc, pour ne pas mélanger deux jeux
      // Un navigateur neuf par jeu : le même pour tous, un quart d'heure durant, a fini par fermer une page en CI.
      const nav = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
      try {
        if (await pagePubliee(SITE + (PAGES[jeu] || jeu + '-3d-jeu.html'))) await tester(nav, jeu, t => lignes.push(t));
        else lignes.push('   page pas encore publiée : passé');
      } finally { console.log(lignes.join('\n')); await nav.close(); }
    }
  }));
  console.log(echecs ? `\n${echecs} échec(s)` : '\nTout est bon.');
  process.exit(echecs ? 1 : 0);
})();
