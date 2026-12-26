// « Ça bugue » et « Trop long » : le drapeau dans un jeu, dans l'Enquête et le Bingo, l'envoi
// gardé quand le réseau est coupé, et la liste du lendemain (signalements.html).
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/signaler_navigateur.js [dossier de captures]
const { chromium } = require('playwright');
const { equiper, pagePubliee } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/', API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2];
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }
async function attendreQue(test, delai = 20000) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* on réessaie */ } await new Promise(r => setTimeout(r, 200)); }
  return null;
}

(async () => {
  if (!await pagePubliee(SITE + 'commun/signaler.js')) { console.log('Drapeau pas encore publié : passé.'); return; }
  const nav = await chromium.launch();
  const code = (await (await fetch(API + '/creer-salon')).json()).code;
  const recus = async () => ((await (await fetch(API + '/signalements?soirees=' + code)).json()).soirees[0] || { signalements: [] }).signalements;
  const ctx = await nav.newContext({ viewport: { width: 360, height: 640 }, hasTouch: true, isMobile: true });
  await equiper(ctx);
  await ctx.addInitScript((c) => {
    localStorage.setItem('shield.nom', JSON.stringify('Admin01'));
    if (!localStorage.getItem('shield.soiree')) localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
  }, code);
  const erreurs = [];
  const ouvrir = async (page) => { const p = await ctx.newPage(); p.on('pageerror', e => erreurs.push(e.message)); await p.goto(SITE + page, { timeout: 120000 }); return p; };
  const signaler = async (p, genre) => { await p.tap('#onglet-signaler'); await p.tap('.sig-feuille .' + genre); };

  console.log('== Pendant une partie');
  const p = await ouvrir('undercover-3d-jeu.html?salon=' + code);
  await p.waitForSelector('#onglet-test', { timeout: 60000 });
  for (let i = 0; i < 3; i++) await fetch(`${API}/salon/${code}/bots/ajouter?par=Admin01`);
  const partie = await attendreQue(async () => {
    if ((await (await fetch(API + '/test/etat/' + code)).json()).en_partie) return true;
    await p.evaluate(() => { const b = [...document.querySelectorAll('button')].find(x => /D.marrer la partie/.test(x.textContent) && !x.disabled); if (b) b.click(); });
    return false;
  }, 40000);
  verifier(partie, 'la partie est lancée');
  await p.waitForSelector('#onglet-signaler');
  await p.tap('#onglet-signaler');
  if (CAPTURES) await p.screenshot({ path: CAPTURES + '/feuille.png' });
  await p.tap('.sig-feuille .rien');
  verifier((await recus()).length === 0 && await p.evaluate(() => !document.querySelector('.sig-voile')), 'ouvrir puis « Non, rien » n’envoie rien');
  await p.evaluate(() => setTimeout(() => { throw new Error('panne d’essai'); }, 0));
  await attendreQue(() => p.evaluate(() => Soiree.erreurs.length > 0));
  await signaler(p, 'bug');
  const un = await attendreQue(async () => { const r = await recus(); return r.length === 1 && r[0]; });
  verifier(un && un.genre === 'bug' && un.jeu === 'undercover' && un.nom === 'Admin01' && un.joueurs === 4 && un.depuis >= 0, '« Ça bugue » arrive avec le jeu, la durée et les joueurs');
  verifier(un && un.en_cours && !un.ecran, 'et ne révèle rien pendant la partie');

  console.log('== Sans réseau');
  await ctx.route('**/signaler', r => r.abort());
  await signaler(p, 'long');
  await new Promise(r => setTimeout(r, 1000));
  verifier((await recus()).length === 1 && await p.evaluate(() => JSON.parse(localStorage.getItem('shield.signalements')).length) === 1, 'le signalement reste sur le téléphone');
  await ctx.unroute('**/signaler');
  await p.close();
  const accueil = await ouvrir('index.html');
  verifier(await attendreQue(async () => (await recus()).length === 2), 'il repart tout seul, même depuis l’accueil');
  verifier(await attendreQue(() => accueil.evaluate(() => JSON.parse(localStorage.getItem('shield.signalements')).length === 0)), 'et n’est plus gardé une fois reçu');

  console.log('== Enquête et Bingo');
  for (const [page, jeu] of [['enquete.html', 'enquete'], ['bingo.html', 'bingo']]) {
    const q = await ouvrir(page);
    await q.waitForSelector('#onglet-signaler', { timeout: 60000 });
    await signaler(q, 'long');
    verifier(await attendreQue(async () => (await recus()).some(s => s.jeu === jeu)), jeu + ' : signalé');
    await q.close();
  }

  console.log('== Mini-jeu');
  const t = await ouvrir('tournee-3d-jeu.html?salon=' + code + '-2');
  await t.waitForSelector('#onglet-signaler', { timeout: 60000 });
  const visible = () => t.evaluate(() => getComputedStyle(document.getElementById('onglet-signaler')).visibility);
  await t.evaluate(() => { const c = document.getElementById('calque-minijeu') || document.body.appendChild(Object.assign(document.createElement('div'), { id: 'calque-minijeu' })); c.classList.add('ouvert'); });
  verifier(await visible() === 'hidden', 'le drapeau s’efface pendant un mini-jeu');
  await t.evaluate(() => document.getElementById('onglet-signaler').getAnimations()[0].currentTime = 61000);
  verifier(await visible() === 'visible', 'et revient s’il dure plus d’une minute');
  await t.close();

  console.log('== La liste, le lendemain');
  await accueil.evaluate(() => localStorage.removeItem('shield.soiree'));      // oubliée au bout de 18 h
  await accueil.evaluate((c) => localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, vu: 0 })), code);
  await accueil.tap('footer a[href="signalements.html"]');
  await accueil.waitForSelector('.signal', { timeout: 30000 });
  const lu = await accueil.innerText('main');
  verifier(/Undercover/i.test(lu) && /L'Enquête/i.test(lu) && /Le Bingo/i.test(lu), 'elle montre chaque jeu signalé');
  verifier(await accueil.locator('.signal').count() === 4, 'avec les quatre signalements');
  verifier(!lu.includes(code), 'sans afficher le code de la soirée');
  verifier(await accueil.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'et tient dans la largeur du téléphone');
  if (CAPTURES) await accueil.screenshot({ path: CAPTURES + '/liste.png', fullPage: true });

  const autres = erreurs.filter(e => !/panne d’essai/.test(e));
  verifier(!autres.length, 'aucune erreur JavaScript' + (autres.length ? ' : ' + autres.slice(0, 3).join(' | ') : ''));
  await nav.close();
  console.log(echecs ? echecs + ' ÉCHEC(S)' : 'Tout passe.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
