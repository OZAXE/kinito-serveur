// Les écrans qui restaient bloqués (chasse du 24/12) :
//   - Cal 12, « Rejouer » : la deuxième partie se jouait sans montrer un seul « MENTEUR ! » ;
//   - Cal 12, partie finie : celui qui arrive ensuite n'avait aucun bouton pour relancer ;
//   - Kinito : son tour passe pendant qu'il regarde ses dés, la caméra restait dans le gobelet.
// Enzo et Zoé dans un vrai navigateur, Max simulé par une connexion directe.
// Prérequis : tests/serveur_essai.py et le site sur le port 8765.
// Usage : node tests/blocages_tables_navigateur.js
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const attendre = ms => new Promise(r => setTimeout(r, ms));
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }
async function attendreQue(test, delai) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* on réessaie */ } await attendre(150); }
  return null;
}
const erreurs = [];

async function ouvrir(nav, jeu, nom, code) {
  const ctx = await nav.newContext({ viewport: { width: 390, height: 844 } });
  await equiper(ctx);
  // Prénom déjà connu : la page rejoint directement la table du lien.
  await ctx.addInitScript((n) => {
    localStorage.setItem('shield.nom', JSON.stringify(n));
    window.__annonces = [];
    new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => {
      if (n.classList && n.classList.contains('annonce-mt')) window.__annonces.push(n.innerText.replace(/\n/g, ' · '));
    }))).observe(document, { childList: true, subtree: true });
  }, nom);
  const p = await ctx.newPage();
  p.on('pageerror', e => erreurs.push(nom + ' : ' + e.message));
  const moi = { p, ctx, recus: [] };
  await p.routeWebSocket(/\/ws\//, (ws) => {
    const serveur = ws.connectToServer();
    moi.envoyer = (m) => serveur.send(JSON.stringify(m));
    serveur.onMessage((m) => { try { moi.recus.push(JSON.parse(m)); } catch (e) { /* pas du JSON */ } ws.send(m); });
    ws.onMessage((m) => serveur.send(m));
  });
  // La vue dans le gobelet n'est pas visible de l'extérieur : c'est la seule où la page ne donne
  // pas de cadrage à da/cadrage.js. (Modifier la page elle-même lui couperait le serveur local.)
  if (jeu === 'kinito') await p.route(/da\/cadrage\.js/, async (r) => {
    const rep = await r.fetch();
    await r.fulfill({ response: rep, body: (await rep.text()).replace(/appliquer\((\w+), (\w+)([^)]*)\) \{/, '$& window.__dedans = () => !$2;') });
  });
  await p.goto(SITE + jeu + '-3d-jeu.html?salon=' + code, { timeout: 120000 });
  const assis = await attendreQue(() => moi.recus.some((m) => m.type === 'ton_index'), 30000);
  if (!assis) throw new Error(nom + ' n’est pas entré à la table');
  return moi;
}

async function table(nav, jeu) {
  const { code } = await (await fetch(API + '/creer-salon')).json();
  const enzo = await ouvrir(nav, jeu, 'Enzo', code);
  const ws = new WebSocket(API.replace('http', 'ws') + '/ws/' + code + '/Max?bat=1&page=' + jeu);
  const max = { recus: [], ws, envoyer: (m) => ws.send(JSON.stringify(m)) };
  ws.onmessage = (e) => max.recus.push(JSON.parse(e.data));
  const ping = setInterval(() => { try { max.envoyer({ type: 'ping' }); } catch (e) { /* fermé */ } }, 3000);
  await attendreQue(() => enzo.p.evaluate(() => /Max/.test(document.body.innerText)), 15000);
  // Enzo est arrivé par un code : c'est Max qui lance, comme un autre téléphone.
  return { code, enzo, max, fermer: () => { clearInterval(ping); ws.close(); } };
}
const panneau = (j) => j.p.evaluate(() => document.getElementById('panneau').innerText);

async function cal12(nav) {
  console.log('== Cal 12 : rejouer, et arriver après la fin');
  const { code, enzo, max, fermer } = await table(nav, 'menteur');
  const etat = () => max.recus.filter((m) => m.type === 'mt_etat').pop();
  const manche = async () => {
    const e = await attendreQue(() => etat() && etat().phase === 'jeu' && etat().courant !== null && etat(), 15000);
    await fetch(API + '/test/mt_balle/' + code);
    const par = (i) => (i === 0 ? enzo : max);
    par(e.courant).envoyer({ type: 'mt_poser', cartes: [0] });
    await attendreQue(() => etat().pose, 8000);
    par(1 - e.courant).envoyer({ type: 'mt_menteur' });
    await attendreQue(() => etat().phase === 'fin', 8000);
  };
  const cri = () => attendreQue(() => enzo.p.evaluate(() => window.__annonces.find((t) => /MENTEUR/.test(t))), 15000);
  max.envoyer({ type: 'mt_demarrer', mode: 'classique' });
  await manche();
  verifier(await cri(), 'première partie : « MENTEUR ! » en grand');
  const rejouer = await attendreQue(async () => /Rejouer/.test(await panneau(enzo)), 25000);
  verifier(rejouer, '  partie finie, Rejouer proposé');

  const zoe = await ouvrir(nav, 'menteur', 'Zoe', code);
  verifier(await attendreQue(async () => /Rejouer/.test(await panneau(zoe)), 15000), 'Zoé arrive après la fin : elle peut relancer');
  await zoe.ctx.close();
  await attendreQue(() => max.recus.some((m) => m.type === 'joueur_parti'), 10000);

  await enzo.p.evaluate(() => { window.__annonces = []; });
  const avant = max.recus.length;
  await enzo.p.locator('#panneau button', { hasText: /^Rejouer$/ }).evaluate((b) => b.click());
  await attendreQue(() => max.recus.slice(avant).some((m) => m.type === 'mt_demarree'), 8000);
  await attendreQue(() => max.recus.slice(avant).some((m) => m.type === 'mt_etat' && m.phase === 'jeu'), 8000);
  await manche();
  verifier(await cri(), 'deuxième partie : « MENTEUR ! » en grand aussi');
  fermer();
  await enzo.ctx.close();
}

async function kinito(nav) {
  console.log('== Kinito : la vue sur ses dés');
  const { enzo, max, fermer } = await table(nav, 'kinito');
  max.envoyer({ type: 'demarrer', difficulte: 'normal' });
  // Enzo lance (31 et 51 passent la main à Max, qui relance).
  const regarder = enzo.p.locator('#panneau button', { hasText: /Regarder les dés/ });
  const pret = await attendreQue(async () => {
    if (await regarder.count()) return true;
    await enzo.p.evaluate(() => { const b = [...document.querySelectorAll('#panneau button')].find((x) => /Secouer|Je prends/.test(x.textContent)); if (b) b.click(); });
    const e = max.recus.filter((m) => m.type === 'etat' || m.type === 'effet_special').map((m) => m.etat || m).pop();
    if (max.recus.some((m) => m.type === 'ton_score')) { max.recus = max.recus.filter((m) => m.type !== 'ton_score'); max.envoyer({ type: 'annoncer', score: 21 }); }
    else if (e && e.phase === 'lancer' && e.joueur_courant === 1) max.envoyer({ type: 'lancer' });
    return false;
  }, 60000);
  verifier(pret, 'Enzo a lancé');
  if (!pret) { console.log('      écran : ' + await panneau(enzo)); fermer(); return; }
  await regarder.evaluate((b) => b.click());
  verifier(await attendreQue(() => enzo.p.evaluate(() => window.__dedans()), 5000), '  il regarde dans le gobelet');
  fermer();       // Max s'en va : la partie attend, l'annonce d'Enzo n'a plus cours
  verifier(await attendreQue(() => enzo.p.evaluate(() => !window.__dedans() && document.getElementById('panneau').className === 'cache'), 30000),
    '  la manche s’arrête : la caméra revient à la table');
  await enzo.ctx.close();
}

(async () => {
  // Le serveur se fusionne avant le site : la page publiée peut dater d'avant ces corrections.
  const page = await (await fetch(SITE + 'menteur-3d-jeu.html')).text();
  if (!/derniereRevelation = 0;[^\n]*\n\s*cacherPanneau/.test(page)) { console.log('Site d’avant ces corrections : rien à vérifier.'); process.exit(0); }
  const nav = await chromium.launch();
  await Promise.all([cal12(nav), kinito(nav)]);
  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.join(' | ') : ''));
  await nav.close();
  console.log(echecs ? echecs + ' ECHEC(S)' : 'OK');
  process.exit(echecs ? 1 : 0);
})();
