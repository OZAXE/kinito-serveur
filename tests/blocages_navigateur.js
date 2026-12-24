// Blocages de soirée : quelqu'un s'en va au pire moment, la table ne doit pas l'attendre.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/blocages_navigateur.js
//
//   1. La Tournée : un duelliste ferme sa page en plein duel, puis celui qui distribue se retrouve seul ;
//   2. Royaumes : le créateur du salon part, un autre peut relancer à la fin de la partie.
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/', API = 'http://127.0.0.1:8000';
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ÉCHEC ') + quoi); if (!ok) echecs++; }
const lire = async chemin => (await fetch(API + chemin)).json();
async function attendreQue(test, delai) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* on réessaie */ } await new Promise(r => setTimeout(r, 200)); }
  return null;
}
const cliquer = (p, texte) => attendreQue(() => p.evaluate(t => {
  const b = [...document.querySelectorAll('#panneau button')].find(x => x.textContent.includes(t) && !x.disabled);
  if (b) b.click();
  return !!b;
}, texte), 30000);
const panneau = p => p.evaluate(() => document.getElementById('panneau').innerText);

(async () => {
  const nav = await chromium.launch();
  const erreurs = [];
  // Le premier crée la soirée ; les autres arrivent par le lien et tapent leur prénom.
  async function table(jeu, noms) {
    const pages = [];
    let code = '';
    for (const nom of noms) {
      const ctx = await nav.newContext({ viewport: { width: 390, height: 780 } });
      await equiper(ctx);
      const p = await ctx.newPage();
      p.on('pageerror', e => erreurs.push(nom + ' : ' + e.message));
      await p.goto(SITE + jeu + '-3d-jeu.html' + (code ? '?salon=' + code : ''));
      await p.fill('#pseudo', nom);
      await cliquer(p, code ? 'Rejoindre' : 'Créer un salon');
      if (!code) code = await attendreQue(() => p.evaluate(() => (JSON.parse(localStorage.getItem('shield.soiree')) || {}).table), 20000);
      pages.push(p);
      await attendreQue(async () => (await lire('/test/etat/' + code)).joueurs.length === pages.length, 20000);
    }
    await cliquer(pages[0], 'Démarrer');
    await attendreQue(async () => (await lire('/test/etat/' + code)).en_partie, 20000);
    return { code, pages, etat: () => lire('/test/etat/' + code) };
  }

  console.log('== La Tournée');
  let t = await table('tournee', ['Ana', 'Bob', 'Cid']);
  await attendreQue(() => t.pages[2].evaluate(() => /Lancer 1/.test(document.getElementById('panneau').innerText)), 30000);
  verifier((await lire('/test/tr_duel/' + t.code + '/tape_tonneau')).ok, 'le duel entre Ana et Bob commence');
  await attendreQue(() => t.pages[0].evaluate(() => document.getElementById('calque-minijeu').classList.contains('ouvert')), 15000);
  await t.pages[0].context().close();
  verifier(await attendreQue(async () => (await t.etat()).phase === 'duel_fin', 60000), 'Ana disparaît : le duel se termine quand même');
  verifier(await attendreQue(() => t.pages[2].evaluate(() => /Qui boit/.test(document.getElementById('panneau').innerText)), 30000), 'Cid choisit ensuite qui boit');
  const noms = await panneau(t.pages[2]);
  verifier(/Bob/.test(noms) && !/Ana/.test(noms), 'Ana, partie, n’est pas proposée');
  const depart = Date.now();
  await t.pages[1].context().close();
  verifier(await attendreQue(async () => (await t.etat()).phase === 'minijeu', 10000), `Bob part aussi : on n’attend pas Cid pour rien (${Math.round((Date.now() - depart) / 1000)} s)`);
  await t.pages[2].context().close();

  console.log('== Royaumes');
  if ((await (await fetch(SITE + 'commun/salon.js')).text()).includes('peutRelancer')) {
    t = await table('conquete', ['Ana', 'Bob', 'Cid']);
    await t.pages[0].context().close();
    const fini = await attendreQue(async () => {
      for (const n of ['Bob', 'Cid']) await lire('/test/jouer/' + t.code + '/' + n);
      return (await t.etat()).phase === 'fin';
    }, 240000);
    verifier(fini, 'Ana, qui a créé le salon, part : la partie va au bout');
    const relancer = /Rejouer/;
    verifier(await attendreQue(async () => relancer.test(await panneau(t.pages[1])), 20000), 'Bob peut relancer');
    verifier(!relancer.test(await panneau(t.pages[2])), 'Cid attend que Bob relance');
    await t.pages[1].evaluate(() => document.querySelectorAll('.res-voile').forEach(v => v.click()));
    await cliquer(t.pages[1], 'Rejouer');
    verifier(await attendreQue(async () => (await t.etat()).phase === 'jeu', 20000), 'la nouvelle partie commence');
  } else console.log('   (site d’avant cette correction : passé)');

  verifier(!erreurs.length, 'aucune erreur dans les pages' + (erreurs.length ? ' : ' + erreurs[0] : ''));
  await nav.close();
  console.log(echecs ? `\n${echecs} échec(s)` : '\nTout est bon.');
  process.exit(echecs ? 1 : 0);
})();
