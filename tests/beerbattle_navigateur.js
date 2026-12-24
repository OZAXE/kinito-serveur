// BeerBattle : la dernière tournée et les grandes annonces, vues du téléphone d'un joueur.
// Une vraie partie à trois sur le serveur d'essai : Enzo dans un vrai navigateur, Léa et Tom simulés.
// Personne n'attaque : après quatre tours chacun, seule la dernière tournée fait boire, jusqu'au vainqueur.
// Les coups d'Enzo passent par SA connexion (routeWebSocket). Un gros coup est glissé dans ce que reçoit
// la page : avec les cartes tirées au hasard, on ne peut pas en provoquer un à coup sûr.
// Prérequis : tests/serveur_essai.py et le site sur le port 8765.
// Usage : node tests/beerbattle_navigateur.js [dossier_captures]
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2];
const attendre = ms => new Promise(r => setTimeout(r, ms));
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }
async function attendreQue(test, delai) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* on réessaie */ } await attendre(100); }
  return null;
}

(async () => {
  const nav = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: CAPTURES ? 2 : 1 });
  await equiper(ctx, { dessiner: !!CAPTURES });
  const p = await ctx.newPage();
  const erreurs = [];
  p.on('pageerror', e => erreurs.push(e.message));
  const enzo = { nom: 'Enzo', index: null, etat: null, envoyer: null, page: null };
  const recevoir = (j, m) => {
    if (m.type === 'ton_index') j.assis = true;
    if (m.type === 'bb_ta_main') j.index = m.mon_index;
    if (m.type === 'bb_etat') j.etat = m;
    if (m.type === 'bb_victoire') j.gagnant = m.gagnant;
  };
  await p.routeWebSocket(/\/ws\//, (ws) => {
    const serveur = ws.connectToServer();
    enzo.envoyer = (m) => serveur.send(JSON.stringify(m));
    enzo.page = (m) => ws.send(JSON.stringify(m));
    serveur.onMessage((m) => { try { recevoir(enzo, JSON.parse(m)); } catch (e) { /* pas du JSON */ } ws.send(m); });
    ws.onMessage((m) => serveur.send(m));
  });
  await ctx.addInitScript(() => {
    window.__annonces = [];
    new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => {
      if (n.classList && n.classList.contains('annonce-bb')) window.__annonces.push(n.innerText.replace(/\n+/g, ' · '));
    }))).observe(document, { childList: true, subtree: true });
  });
  const annonce = (motif, delai = 30000) => attendreQue(() => p.evaluate(m => window.__annonces.find(t => new RegExp(m, 'i').test(t)), motif), delai);
  const photo = async (nom) => { if (CAPTURES) { await attendre(500); await p.screenshot({ path: `${CAPTURES}/${nom}.png` }); } };

  console.log('== beerbattle : dernière tournée et annonces');
  await p.goto(SITE + 'beerbattle-3d-jeu.html', { timeout: 120000 });
  await p.fill('#pseudo', 'Enzo');
  await p.locator('button', { hasText: /Cr.er un salon/ }).first().click();
  const code = await attendreQue(() => p.evaluate(() => { try { return JSON.parse(localStorage.getItem('shield.soiree')).table; } catch (e) { return null; } }), 30000);
  // Enzo s'assoit d'abord : c'est lui qui joue, et donc tombe, le premier.
  await attendreQue(() => enzo.assis, 15000);
  const autres = [];
  for (const nom of ['Léa', 'Tom']) {
    const j = { nom, index: null, etat: null };
    j.ws = new WebSocket(API.replace('http', 'ws') + '/ws/' + code + '/' + encodeURIComponent(nom) + '?bat=1&page=beerbattle');
    j.envoyer = (m) => j.ws.send(JSON.stringify(m));
    j.ws.onmessage = (e) => recevoir(j, JSON.parse(e.data));
    autres.push(j);
    await attendreQue(() => p.evaluate(n => document.body.innerText.includes(n), nom), 15000);
  }
  const pings = setInterval(() => autres.forEach(j => { try { j.envoyer({ type: 'ping' }); } catch (e) { /* fermé */ } }), 3000);
  await p.locator('button', { hasText: /D.marrer la partie/ }).first().click();
  const table = [enzo, ...autres];
  verifier(!!await attendreQue(() => table.every(j => j.etat && j.index !== null), 30000), 'partie lancée à trois');

  // Chacun se place, puis passe son tour. Une étape = un message, on attend que l'état ait changé.
  const cle = e => [e.phase, e.joueur_en_placement, e.joueur_courant, e.action_faite, e.tour, e.verres].join('|');
  async function etape() {
    const e = enzo.etat;
    const qui = table.find(j => j.index === (e.phase === 'placement' ? e.joueur_en_placement : e.joueur_courant));
    const avant = cle(e);
    qui.envoyer(e.phase === 'placement' ? { type: 'bb_placer', ligne: 1 + qui.index, colonne: 1 + 2 * qui.index }
      : e.action_faite ? { type: 'bb_ramasser', decision: 'rien' } : { type: 'bb_ne_rien_faire' });
    return attendreQue(() => enzo.gagnant || cle(enzo.etat) !== avant, 10000);
  }
  for (let k = 0; k < 40 && enzo.etat.phase === 'placement'; k++) await etape();
  const rappel = await attendreQue(() => p.evaluate(() => /tour 1 sur 4/.test(document.getElementById('rappel').textContent)), 20000);
  verifier(!!rappel, 'le bandeau dit où en est la partie (tour 1 sur 4)');

  enzo.page({ type: 'bb_coup', auteur: autres[0].index, cible: enzo.index, gorgees: 9, nature: 'cc_gorgee', gros: true, ko: false });
  const gros = await annonce('9 gorgées');
  verifier(!!gros && /Léa te fait boire/.test(gros), 'un gros coup s’affiche en grand, avec la victime : « ' + gros + ' »');
  await photo('1-gros-coup');
  enzo.page({ type: 'bb_coup', auteur: autres[0].index, cible: autres[1].index, gorgees: 6, nature: 'cc_gorgee', gros: false, ko: false });
  await attendre(800);
  verifier(!await annonce('6 gorgées', 300), '  un coup ordinaire ne prend pas l’écran');

  for (let k = 0; k < 60 && !enzo.etat.derniere_tournee; k++) await etape();
  verifier(enzo.etat.derniere_tournee && enzo.etat.verres.every(v => v === 0), 'quatre tours chacun : la dernière tournée est lancée, personne n’a encore bu');
  const tournee = await annonce('dernière tournée');
  verifier(!!tournee && /2 gorgées/.test(tournee), '  annoncée en grand : « ' + tournee + ' »');
  await photo('2-derniere-tournee');
  while (enzo.etat.joueur_courant !== enzo.index) await etape();
  await etape();
  verifier(!!await attendreQue(() => p.evaluate(() => /tu bois 2 gorgées en finissant/.test(document.getElementById('panneau').textContent)), 20000),
    '  mon panneau prévient avant de finir le tour');
  await photo('3-fin-de-tour');

  // Même ordre à chaque tour : le premier à jouer, Enzo, tombe le premier. Il mise sur Léa, qui le suit.
  for (let k = 0; k < 120 && !enzo.gagnant && !enzo.etat.elimine[enzo.index]; k++) await etape();
  verifier(enzo.etat.elimine[enzo.index] && !enzo.gagnant, 'Enzo tombe le premier');
  await p.locator('#panneau button', { hasText: 'Léa' }).first().click({ timeout: 30000 });
  verifier(!!await attendreQue(() => p.evaluate(() => /Ton pari : Léa/.test(document.getElementById('panneau').textContent)), 20000),
    '  éliminé, il parie sur le prochain à sortir');
  await photo('4-pari');
  for (let k = 0; k < 120 && !enzo.gagnant; k++) await etape();
  const pari = await annonce('pari gagné', 30000);
  verifier(!!pari && /donne une gorgée/i.test(pari), '  pari gagné, annoncé en grand : « ' + pari + ' »');
  verifier(!!enzo.gagnant, 'la dernière tournée mène à un vainqueur : ' + enzo.gagnant);
  const ko = await annonce('K\\.O\\.');
  verifier(!!ko && /dernière tournée/i.test(ko), '  l’élimination s’affiche en grand : « ' + ko + ' »');
  verifier(!!await attendreQue(() => p.evaluate(() => /Fin de la partie/.test(document.getElementById('panneau').textContent)), 60000), '  puis l’écran de fin');
  await photo('5-fin');
  verifier(erreurs.length === 0, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.join(' | ') : ''));
  clearInterval(pings);
  autres.forEach(j => j.ws.close());
  await nav.close();
  console.log(echecs ? echecs + ' ECHEC(S)' : 'OK');
  process.exit(echecs ? 1 : 0);
})();
