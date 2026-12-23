// Kinito : après « Menteur ! », les dés et le verdict montrés à tous ; pendant la réaction, l'écran
// ne souffle pas le score à battre. Buckshot : partie de cinq manches, dernière doublée, perdant, Rejouer.
// Enzo dans un vrai navigateur, Max simulé par une connexion directe (voir menteur_annonces_navigateur.js).
// Prérequis : tests/serveur_essai.py et le site sur le port 8765.
// Usage : node tests/kinito_buckshot_navigateur.js [dossier_captures [kinito|pari|buckshot]]
const { chromium } = require('playwright');
const { equiper, dessinerPourDeVrai } = require('./outils_navigateur');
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

// Une table à deux : Enzo (page) et Max (connexion directe). recus : tout ce que reçoit chacun.
async function table(nav, jeu, noms = ['Max']) {
  const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: CAPTURES ? 2 : 1 });
  await equiper(ctx);
  // Captures : la 3D n'est dessinée qu'au moment de la photo (trop lente sans carte graphique),
  // et les longues pauses sont étirées pour que la scène attende la photo.
  if (CAPTURES) await ctx.addInitScript(() => {
    const vrai = window.setTimeout;
    window.setTimeout = (f, d, ...a) => vrai(f, d >= 1500 ? d * 8 : d, ...a);
  });
  await ctx.addInitScript(() => {
    window.__annonces = [];
    new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => {
      if (n.classList && n.classList.contains('res-annonce')) window.__annonces.push(n.innerText.replace(/\n/g, ' · '));
    }))).observe(document, { childList: true, subtree: true });
  });
  const p = await ctx.newPage();
  const erreurs = [];
  p.on('pageerror', e => erreurs.push(e.message));
  const enzo = { recus: [] };
  await p.routeWebSocket(/\/ws\//, (ws) => {
    const serveur = ws.connectToServer();
    enzo.envoyer = (m) => serveur.send(JSON.stringify(m));
    serveur.onMessage((m) => { try { enzo.recus.push(JSON.parse(m)); } catch (e) { /* pas du JSON */ } ws.send(m); });
    ws.onMessage((m) => serveur.send(m));
  });
  await p.goto(SITE + jeu + '-3d-jeu.html', { timeout: 120000 });
  await p.fill('#pseudo', 'Enzo');
  await p.locator('button', { hasText: /Cr.er un salon/ }).first().click();
  const code = await attendreQue(() => p.evaluate(() => { try { return JSON.parse(localStorage.getItem('shield.soiree')).table; } catch (e) { return null; } }), 30000);
  // Enzo s'assoit d'abord : sa place est la 0, les autres suivent dans l'ordre.
  await attendreQue(() => enzo.recus.some((m) => m.type === 'ton_index'), 15000);
  const autres = [];
  for (const nom of noms) {
    const ws = new WebSocket(API.replace('http', 'ws') + '/ws/' + code + '/' + nom + '?bat=1&page=' + jeu);
    const j = { recus: [], ws, envoyer: (m) => ws.send(JSON.stringify(m)) };
    ws.onmessage = (e) => j.recus.push(JSON.parse(e.data));
    autres.push(j);
    await attendreQue(() => p.evaluate((nom) => document.body.innerText.includes(nom), nom), 15000);
  }
  const ping = setInterval(() => autres.forEach((j) => { try { j.envoyer({ type: 'ping' }); } catch (e) { /* fermé */ } }), 3000);
  await p.locator('button', { hasText: /D.marrer la partie/ }).first().click();
  return { ctx, p, enzo, erreurs, joueurs: [enzo, ...autres], fermer: async () => { clearInterval(ping); autres.forEach((j) => j.ws.close()); await ctx.close(); } };
}
async function photo(p, nom) {
  if (!CAPTURES) return;
  await attendre(1200);                 // la caméra arrive
  await dessinerPourDeVrai(p);
  await p.screenshot({ path: CAPTURES + '/' + nom + '.png' });
}
const dernier = (j, type) => j.recus.filter(m => m.type === type).pop();
const texte = (p, id) => p.evaluate((id) => document.getElementById(id).innerText, id);

async function kinito(nav) {
  console.log('== kinito : la révélation');
  const t = await table(nav, 'kinito');
  const { p, enzo, joueurs } = t;
  // L'état le plus récent, y compris celui que porte un 31 ou un 51.
  const etat = () => { const m = enzo.recus.filter(x => x.type === 'etat' || x.type === 'effet_special').pop(); return m && (m.etat || m); };
  await attendreQue(etat, 20000);
  // On joue jusqu'à ce que Max annonce avec un score à battre : à Enzo de répondre.
  let vrai = null;
  for (let k = 0; k < 40 && vrai === null; k++) {
    const e = etat(), i = e.joueur_courant, j = joueurs[i], avant = j.recus.length, vus = enzo.recus.length;
    j.envoyer({ type: 'lancer' });
    const r = await attendreQue(() => j.recus.slice(avant).find(m => m.type === 'ton_score' || m.type === 'effet_special'), 5000);
    if (!r || r.type === 'effet_special') continue;
    const cible = i === 1 && !e.premiere_annonce;
    // Max ment à coup sûr, d'une valeur différente de ses dés.
    j.envoyer({ type: 'annoncer', score: cible ? (r.score === 66 ? 55 : 66) : 41 });
    await attendreQue(() => enzo.recus.slice(vus).find(m => m.type === 'annonce'), 5000);
    if (cible) { vrai = r.score; break; }
    joueurs[1 - i].envoyer({ type: 'reaction', choix: 'prends' });
    await attendreQue(() => enzo.recus.slice(vus).find(m => m.type === 'joueur_prend'), 5000);
    await attendre(100);
  }
  verifier(vrai !== null, 'Max bluffe, à Enzo de répondre');
  const bouton = p.locator('#panneau button', { hasText: /^Moins$/ });
  await bouton.waitFor({ timeout: 90000 });
  const bandeau = await texte(p, 'rappel');
  verifier(!/battre|41/.test(bandeau), 'l’écran ne souffle pas le score à battre : « ' + bandeau + ' »');
  await p.locator('#panneau button', { hasText: 'Menteur' }).click();
  const cri = await attendreQue(() => p.evaluate(() => window.__annonces.find(a => /MENTEUR/.test(a))), 15000);
  verifier(!!cri, 'tout le monde voit : « ' + cri + ' »');
  const verdict = await attendreQue(() => p.evaluate(() => window.__annonces.find(a => /MENSONGE|VRAI/.test(a))), 15000);
  verifier(!!verdict && /MENSONGE/.test(verdict) && verdict.includes(String(vrai)), '  puis le verdict et le vrai score (' + vrai + ') : « ' + verdict + ' »');
  verifier(await p.evaluate(() => !document.querySelector('.res-voile')), '  l’écran de résultat ne le couvre pas');
  await photo(p, 'kinito-revelation');
  const resultat = await attendreQue(() => p.evaluate(() => { const v = document.querySelector('.res-voile'); return v && v.innerText; }), CAPTURES ? 60000 : 15000);
  verifier(!!resultat, '  puis l’écran de résultat');
  await p.evaluate(() => document.querySelectorAll('.res-voile').forEach(v => v.click()));
  verifier(!!await attendreQue(async () => /Nouvelle manche/.test(await texte(p, 'panneau')), 10000), '  et « Nouvelle manche »');
  verifier(!t.erreurs.length, 'aucune erreur JavaScript ' + t.erreurs.join(' | '));
  await t.fermer();
}

async function pari(nav) {
  console.log('== kinito : le pari de ceux qui attendent');
  const t = await table(nav, 'kinito', ['Max', 'Zoe']);
  const { p, enzo, joueurs } = t;
  const etat = () => { const m = enzo.recus.filter(x => x.type === 'etat' || x.type === 'effet_special').pop(); return m && (m.etat || m); };
  await attendreQue(etat, 20000);
  // On joue jusqu'à une annonce où Enzo n'est ni l'annonceur ni celui qui répond.
  let vrai = null, qui = null;
  for (let k = 0; k < 40 && vrai === null; k++) {
    const e = etat(), i = e.joueur_courant, suivant = (i + e.sens + 3) % 3, avant = joueurs[i].recus.length, vus = enzo.recus.length;
    joueurs[i].envoyer({ type: 'lancer' });
    const r = await attendreQue(() => joueurs[i].recus.slice(avant).find(m => m.type === 'ton_score' || m.type === 'effet_special'), 5000);
    if (!r || r.type === 'effet_special') continue;
    const cible = i !== 0 && suivant !== 0;
    joueurs[i].envoyer({ type: 'annoncer', score: r.score === 66 ? 55 : 66 });
    await attendreQue(() => enzo.recus.slice(vus).find(m => m.type === 'annonce'), 5000);
    if (cible) { vrai = r.score; qui = suivant; break; }
    joueurs[suivant].envoyer({ type: 'reaction', choix: 'prends' });
    await attendreQue(() => enzo.recus.slice(vus).find(m => m.type === 'joueur_prend'), 5000);
    await attendre(100);
  }
  const bouton = p.locator('#panneau button', { hasText: 'Il dit vrai' });
  await bouton.waitFor({ timeout: 90000 });
  verifier(true, 'Enzo attend son tour : on lui propose de parier');
  await photo(p, 'kinito-pari');
  await bouton.click();
  verifier(!!await attendreQue(async () => /Tu paries/.test(await texte(p, 'panneau')), 10000), '  son pari est pris');
  joueurs[qui].envoyer({ type: 'reaction', choix: 'menteur' });
  const fin = await attendreQue(async () => { const x = await texte(p, 'panneau'); return /Pari perdu/.test(x) && x; }, CAPTURES ? 60000 : 20000);
  verifier(!!fin && /tu bois une gorg/.test(fin), '  il se trompait : une gorgée pour lui');
  verifier(/Enzo \(toi\)\s*🍺 1/.test(await texte(p, 'joueurs')), '  ajoutée à son compteur');
  const resultat = await attendreQue(() => p.evaluate(() => { const v = document.querySelector('.res-voile'); return v && v.innerText; }), CAPTURES ? 60000 : 15000);
  verifier(/Tu bois : 1 gorg/.test(resultat || ''), '  et l’écran de résultat le dit');
  verifier(!t.erreurs.length, 'aucune erreur JavaScript ' + t.erreurs.join(' | '));
  await t.fermer();
}

async function buckshot(nav) {
  console.log('== buckshot : une partie entière');
  const t = await table(nav, 'buckshot');
  const { p, enzo, joueurs } = t;
  const etat = () => dernier(enzo, 'bt_etat');
  await attendreQue(etat, 20000);
  verifier(!!await attendreQue(async () => /une sur trois/.test(await texte(p, 'panneau')), 20000), 'le chargeur voit le minimum de réelles');
  const moins = p.locator('#panneau .stepper').nth(1).locator('button').first();
  for (let k = 0; k < 6; k++) await moins.click();
  const reelles = await p.locator('#panneau .valeur.reel').innerText();
  verifier(reelles === '2', '  et ne peut pas descendre plus bas (' + reelles + ' sur 6)');
  for (let k = 0; k < 60 && etat().phase !== 'fin'; k++) {
    const e = etat(), vus = enzo.recus.length;
    if (e.phase === 'composition') joueurs[e.chargeur].envoyer({ type: 'bt_composer', total: 4, reel: 4 });
    else joueurs[e.courant].envoyer({ type: 'bt_tirer', cible: 1 });
    await attendreQue(() => enzo.recus.slice(vus).find(m => m.type === 'bt_etat'), 5000);
    if (e.double && e.phase === 'composition') {
      verifier(!!await attendreQue(async () => /5\/5[\s\S]*×2/.test(await texte(p, 'compteur')), 90000), 'dernière manche annoncée : « ' + (await texte(p, 'compteur')) + ' »');
      await photo(p, 'buckshot-derniere');
    }
  }
  verifier(etat().phase === 'fin' && etat().gorgees[1] === 24, 'cinq manches, la dernière double (' + etat().gorgees[1] + ' gorgées pour Max)');
  const fin = await attendreQue(async () => { const x = await texte(p, 'panneau'); return /perd la partie/.test(x) && x; }, 60000);
  verifier(!!fin && /Max perd/.test(fin), 'le perdant est désigné : « ' + (fin || '').split('\n')[0] + ' »');
  await attendreQue(() => p.evaluate(() => { document.querySelectorAll('.res-voile').forEach(v => v.click()); return !document.querySelector('.res-voile'); }), 10000);
  await photo(p, 'buckshot-fin');
  await p.locator('#panneau button', { hasText: 'Rejouer' }).click();
  verifier(!!await attendreQue(() => etat().phase === 'composition' && etat().manche === 1 && !etat().gorgees[1], 15000), 'Rejouer : partie neuve');
  verifier(!t.erreurs.length, 'aucune erreur JavaScript ' + t.erreurs.join(' | '));
  await t.fermer();
}

(async () => {
  const nav = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const choix = process.argv[3];          // un seul, pour refaire ses captures
  const jeux = { kinito, pari, buckshot };
  await Promise.all(Object.keys(jeux).filter((j) => !choix || j === choix).map((j) => jeux[j](nav)));
  await nav.close();
  console.log(echecs ? '\nECHEC (' + echecs + ')' : '\nTout est bon.');
  process.exit(echecs ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
