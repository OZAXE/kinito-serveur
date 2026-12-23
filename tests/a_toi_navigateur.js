// Signal « À toi ! » (son, vibration, grande annonce) à Picopoly et à Royaumes, durée d'une
// partie de Picopoly et pièces de départ de Royaumes : deux téléphones à la même table.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/a_toi_navigateur.js [dossier_captures]
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2];
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }

async function table(nav, page, code) {
  const pages = [];
  for (const nom of ['Ana', 'Bob']) {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: CAPTURES ? 2 : 1, isMobile: true, hasTouch: true });
    await equiper(ctx, { dessiner: !!CAPTURES });
    await ctx.addInitScript((n) => { localStorage.setItem('shield.nom', JSON.stringify(n)); }, nom);
    const p = await ctx.newPage();
    p.nom = nom;
    p.erreurs = [];
    p.on('pageerror', e => p.erreurs.push(e.message));
    await p.goto(SITE + page + '?salon=' + code, { waitUntil: 'domcontentloaded' });
    await p.waitForFunction(() => window.Soiree);
    // Chaque signal est noté : le son est-il vraiment parti, et l'annonce est-elle apparue ?
    await p.evaluate(() => {
      window.__sons = []; window.__annonces = [];
      const vrai = Soiree.sonnerTour;
      if (vrai) Soiree.sonnerTour = () => { const joue = vrai(); window.__sons.push(joue); return joue; };
      new MutationObserver(l => l.forEach(m => m.addedNodes.forEach(n => {
        if (n.classList && (n.classList.contains('res-annonce') || n.classList.contains('annonce-sw'))) window.__annonces.push(n.textContent);
      }))).observe(document.body, { childList: true });
    });
    pages.push(p);
  }
  await pages[0].waitForSelector('text=Démarrer la partie', { timeout: 20000 });
  for (const p of pages) await p.touchscreen.tap(5, 400);     // le son demande un premier toucher
  return pages;
}
const signaux = p => p.evaluate(() => ({ sons: window.__sons, aToi: window.__annonces.filter(t => t.startsWith('À TOI')).length }));

async function verifierSignal(actif, autre, quoi) {
  const vu = await actif.waitForFunction(() => window.__annonces.some(t => t.startsWith('À TOI')), null, { timeout: 30000 }).catch(() => null);
  const s = await signaux(actif), a = await signaux(autre);
  verifier(!!vu, quoi + ' : ' + actif.nom + ' voit « À TOI ! »');
  verifier(s.sons.length === 1 && s.sons[0] === true, quoi + ' : le son part une fois (' + JSON.stringify(s.sons) + ')');
  return a;
}

(async () => {
  const nav = await chromium.launch();
  const nouveau = async () => (await (await fetch(API + '/creer-salon')).json()).code;

  console.log('== Picopoly');
  let code = await nouveau();
  let [A, B] = await table(nav, 'picolopoly-3d-jeu.html', code);
  if (!await A.evaluate(() => !!Soiree.sonnerTour)) {
    // La CI du serveur joue les pages déjà publiées : le serveur est fusionné avant le site.
    console.log('Le site n’a pas encore le signal « À toi ! » : test sans objet.');
    await nav.close();
    return;
  }
  await A.click('button:has-text("30 min")');
  if (CAPTURES) await A.screenshot({ path: CAPTURES + '/picopoly-attente.png' });
  await A.click('text=Démarrer la partie');
  let autre = await verifierSignal(A, B, 'début');
  if (CAPTURES) await A.screenshot({ path: CAPTURES + '/picopoly-a-toi.png' });
  verifier(autre.sons.length === 0 && autre.aToi === 0, 'début : rien chez Bob, ce n’est pas son tour');
  await A.waitForFunction(() => /\d:\d/.test(document.getElementById('chrono').textContent), null, { timeout: 10000 }).catch(() => {});
  const chrono = await A.evaluate(() => document.getElementById('chrono').textContent);
  verifier(/^⏱ (30:00|29:)/.test(chrono), 'chrono à 30 minutes (' + chrono + ')');
  // Ana joue son tour jusqu'au bout : le signal arrive chez Bob.
  for (let k = 0; k < 120 && !(await signaux(B)).aToi; k++) {
    await A.evaluate(() => {
      const b = [...document.querySelectorAll('#panneau button')].filter(x => !x.disabled);
      const c = b.find(x => /Lancer les dés|Terminer le tour|Tenter le double|Laisser|Ne pas acheter|Passer/.test(x.textContent));
      if (c) c.click();
    });
    if (k % 4 === 3) await fetch(`${API}/test/jouer/${code}/Ana`);     // les choix rares : le cerveau de bot répond
    await A.waitForTimeout(500);
  }
  await verifierSignal(B, A, 'tour suivant');
  verifier(!A.erreurs.length && !B.erreurs.length, 'aucune erreur JavaScript ' + A.erreurs.concat(B.erreurs).join(' | '));
  await A.context().close(); await B.context().close();

  console.log('== Royaumes');
  code = await nouveau();
  const pages = await table(nav, 'conquete-3d-jeu.html', code);
  await pages[0].click('label:has-text("Partie découverte")');
  if (CAPTURES) await pages[0].screenshot({ path: CAPTURES + '/royaumes-attente.png' });
  await pages[0].click('text=Démarrer la partie');
  await pages[0].waitForFunction(() => window.royaumesEssai.etat() && window.royaumesEssai.etat().phase === 'jeu', null, { timeout: 20000 });
  const depart = await pages[0].evaluate(() => window.royaumesEssai.etat());
  const premier = pages[depart.joueur], second = pages[1 - depart.joueur];
  verifier(depart.scores[depart.joueur].pieces === 7 && depart.scores[1 - depart.joueur].pieces === 5, 'pièces de départ : 7 au premier, 5 au second');
  autre = await verifierSignal(premier, second, 'début');
  if (CAPTURES) await premier.screenshot({ path: CAPTURES + '/royaumes-a-toi.png' });
  verifier(autre.sons.length === 0 && autre.aToi === 0, 'début : rien chez l’autre');
  const choix = await premier.$$('.combi button:not([disabled])');
  verifier(choix.length === 6, 'les 6 combinaisons sont abordables dès le premier choix (' + choix.length + ')');
  // Partie découverte et conseils : une combinaison conseillée, un conseil à chaque étape, masquable.
  const pouvoirs = await premier.evaluate(() => Object.keys(window.royaumesEssai.catalogue().pouvoirs).length);
  verifier(pouvoirs === 9, 'partie découverte : 9 pouvoirs simples (' + pouvoirs + ')');
  verifier(await premier.locator('.combi .conseille').count() === 1, 'une combinaison est conseillée');
  await premier.click('.combi button >> nth=0');
  await premier.waitForSelector('.conseil:has-text("pions en main")');
  if (CAPTURES) await premier.screenshot({ path: CAPTURES + '/royaumes-conquete.png' });
  await premier.click('.conseil button');
  verifier(await premier.locator('.conseil').count() === 0, 'les conseils se masquent');
  await premier.click('#panneau button:has-text("Ne rien conquérir"), #panneau button:has-text("Terminer mes conquêtes")');
  for (let k = 0; k < 20 && !(await signaux(second)).aToi; k++) {
    await premier.evaluate(() => { const b = [...document.querySelectorAll('#panneau button')].find(x => /alider/.test(x.textContent) && !x.disabled); if (b) b.click(); });
    await premier.waitForTimeout(500);
  }
  await verifierSignal(second, premier, 'tour suivant');
  verifier(!premier.erreurs.length && !second.erreurs.length, 'aucune erreur JavaScript ' + premier.erreurs.concat(second.erreurs).join(' | '));
  await nav.close();
  console.log(echecs ? echecs + ' ÉCHEC(S)' : 'Tout passe.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
