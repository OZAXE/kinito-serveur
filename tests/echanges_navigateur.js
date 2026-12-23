// Picopoly : proposer un échange à tout moment, sans arrêter la partie. Deux téléphones.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/echanges_navigateur.js [dossier_captures]
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2];
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }

(async () => {
  const nav = await chromium.launch();
  const code = (await (await fetch(API + '/creer-salon')).json()).code;
  const erreurs = [], pages = [];
  for (const nom of ['Ana', 'Bob']) {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    await equiper(ctx, { dessiner: !!CAPTURES });
    await ctx.addInitScript((n) => { localStorage.setItem('shield.nom', JSON.stringify(n)); }, nom);
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(nom + ' : ' + e.message));
    await p.goto(SITE + 'picolopoly-3d-jeu.html?salon=' + code, { waitUntil: 'domcontentloaded' });
    pages.push(p);
  }
  const [A, B] = pages;
  if (!await A.$('#btn-echange')) {
    // La CI du serveur joue les pages déjà publiées : le serveur est fusionné avant le site.
    console.log('Le site n’a pas encore les échanges à tout moment : test sans objet.');
    await nav.close();
    return;
  }
  const photo = async (p, nom) => { if (CAPTURES) { await p.waitForTimeout(700); await p.screenshot({ path: CAPTURES + '/' + nom + '.png' }); } };
  const bouton = (p, texte) => p.locator('#panneau button:not([disabled])', { hasText: texte });
  const argent = async (p, i) => parseInt(await p.locator('#joueurs .joueur').nth(i).locator('.argent').textContent(), 10);
  const devient = async (test, quoi) => {
    for (let k = 0; k < 60; k++) { if (await test()) return verifier(true, quoi); await A.waitForTimeout(250); }
    verifier(false, quoi);
  };

  await A.click('text=Démarrer la partie', { timeout: 20000 });
  await bouton(A, 'Lancer les dés').waitFor({ timeout: 20000 });
  verifier(!await A.isVisible('#btn-echange'), 'Ana joue : son bouton d’échange est dans son panneau');

  // Bob propose pendant le tour d'Ana : 50 € contre 200 €.
  await B.click('#btn-echange');
  await photo(B, 'echange-preparation');
  await bouton(B, '+50').nth(0).click();
  for (let k = 0; k < 4; k++) await bouton(B, '+50').nth(1).click();
  await bouton(B, 'Proposer à Ana').click();
  await B.waitForSelector('#btn-echange:not(.cache):has-text("En attente de Ana")');
  await photo(B, 'echange-attente');
  await bouton(A, 'Offre de Bob').waitFor({ timeout: 10000 });
  verifier(await bouton(A, 'Lancer les dés').isVisible(), 'Ana voit l’offre et peut toujours lancer les dés');
  await photo(A, 'echange-mon-tour');
  await bouton(A, 'Offre de Bob').click();
  const texte = await A.textContent('#panneau');
  verifier(/Tu reçois : 50 €/.test(texte) && /Tu donnes : 200 €/.test(texte) && /pour répondre/.test(texte), 'l’offre dit ce que chacun donne');
  await bouton(A, 'Accepter').click();
  await devient(async () => await argent(A, 0) === 1350 && await argent(B, 1) === 1650, 'accepté : l’argent change de main chez les deux');
  await bouton(A, 'Lancer les dés').waitFor({ timeout: 10000 });
  verifier(true, 'Ana reprend son tour là où il en était');

  // Ana propose à son tour : l'offre s'ouvre toute seule chez Bob, qui ne joue pas.
  await bouton(A, 'Proposer un échange').click();
  await bouton(A, '+50').nth(0).click();
  await bouton(A, 'Proposer à Bob').click();
  await bouton(B, 'Refuser').waitFor({ timeout: 10000 });
  await photo(B, 'echange-offre');
  await bouton(B, 'Refuser').click();
  await A.waitForFunction(() => /Bob refuse/.test(document.getElementById('toast').textContent), null, { timeout: 10000 });
  verifier(true, 'refusé : Ana l’apprend');

  // Bob propose puis se ravise.
  await B.click('#btn-echange');
  await bouton(B, '+50').nth(1).click();
  await bouton(B, 'Proposer à Ana').click();
  await B.click('#btn-echange:has-text("En attente de Ana")');
  await bouton(B, 'Retirer').click();
  await devient(async () => !await bouton(A, 'Offre de Bob').isVisible(), 'retirée : l’offre disparaît chez Ana');

  // Un brouillon reste ouvert pendant que les autres jouent.
  await B.click('#btn-echange');
  await bouton(B, '+50').nth(0).click();
  await bouton(A, 'Lancer les dés').click();
  await A.waitForTimeout(4000);
  verifier(await bouton(B, 'Proposer à Ana').isVisible(), 'le brouillon de Bob survit au lancer d’Ana');

  verifier(!erreurs.length, 'aucune erreur JavaScript ' + erreurs.join(' | '));
  await nav.close();
  console.log(echecs ? echecs + ' ÉCHEC(S)' : 'Tout passe.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
