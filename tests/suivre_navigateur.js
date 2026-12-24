// Un téléphone coupé pendant que la table change de jeu : à son retour, il suit le groupe au lieu de rester
// devant l'ancienne partie. Et le bouton retour du navigateur montre où est passée la table.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/suivre_navigateur.js
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const attendre = ms => new Promise(r => setTimeout(r, ms));
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }
async function attendreQue(test, delai = 30000) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* page en train de changer */ } await attendre(300); }
  return null;
}
const lire = async chemin => (await fetch(API + chemin)).json();
const cliquer = (p, motif) => p.evaluate(m => {
  const b = [...document.querySelectorAll('button')].find(x => x.offsetParent && !x.disabled && new RegExp(m, 'i').test(x.innerText.trim()));
  if (b) b.click();
  return !!b;
}, motif);

(async () => {
  // Le temps que les deux dépôts soient en ligne : l'ancien site ne sait pas encore suivre.
  if (!/suivreGroupe/.test(await (await fetch(SITE + 'commun/soiree.js')).text())) {
    console.log('Site sans « suivreGroupe » : rien à vérifier.');
    return;
  }
  const { code } = await lire('/creer-salon');
  const nav = await chromium.launch();
  const erreurs = [];
  const page = async nom => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 } });
    await equiper(ctx);
    await ctx.addInitScript(([n, c]) => {
      if (sessionStorage.getItem('init')) return;
      sessionStorage.setItem('init', '1');
      localStorage.setItem('shield.nom', JSON.stringify(n));
      localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
    }, [nom, code]);
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(nom + ' : ' + e.message));
    await p.goto(SITE + 'kinito-3d-jeu.html?salon=' + code + '&changer=1');
    return p;
  };
  const [al, bo, ce] = await Promise.all(['Al', 'Bo', 'Ce'].map(page));
  const table = () => lire('/test/etat/' + code);
  await attendreQue(async () => (await table()).joueurs.length === 3);
  await attendreQue(() => cliquer(al, '^Démarrer'));
  verifier(!!await attendreQue(async () => (await table()).en_partie), 'Kinito démarre à trois');

  await ce.context().setOffline(true);
  await lire('/test/couper/' + code + '/Ce');
  await bo.goto(SITE + 'casino-3d-jeu.html?salon=' + code + '&changer=1');
  await attendreQue(() => cliquer(bo, 'ouvrir|démarrer|lancer'));
  await attendreQue(() => cliquer(bo, '^Remplacer'));
  verifier(!!await attendreQue(async () => (await table()).jeu === 'casino'), 'Bo passe la table au Casino pendant que Cé est coupé');
  verifier(!!await attendreQue(() => /casino-3d/.test(al.url())), '  Al suit tout de suite');
  await ce.context().setOffline(false);
  verifier(!!await attendreQue(() => /casino-3d/.test(ce.url()), 45000), '  Cé retrouve le réseau : son téléphone suit aussi');

  await al.goBack().catch(() => {});
  verifier(!!await attendreQue(() => al.evaluate(() => !/casino-3d/.test(location.href) && /ta table joue à\s+casino/i.test(document.body.innerText))),
    'Al fait « retour » : le bandeau lui dit que sa table est au Casino');
  // Parti choisir un autre jeu que personne ne lance : la partie continue, on le lui rappelle.
  if (/rappelerPartie/.test(await (await fetch(SITE + 'commun/soiree.js')).text())) {
    const rappel = () => bo.evaluate(() => /continue à ta table/.test(document.body.innerText));
    await bo.goto(SITE + 'kinito-3d-jeu.html?salon=' + code + '&changer=1');
    await attendre(6000);
    verifier(!await rappel(), 'Bo va voir la salle d’attente du Kinito : rien ne le dérange tout de suite');
    verifier(!!await attendreQue(rappel), '  puis on lui rappelle que le Casino continue');
    await cliquer(bo, '^Y retourner');
    verifier(!!await attendreQue(() => /casino-3d/.test(bo.url())), '  et il y retourne en un appui');
  }

  verifier(!erreurs.length, 'aucune erreur dans les pages' + (erreurs.length ? ' : ' + erreurs.join(' | ') : ''));
  await nav.close();
  console.log(echecs ? `${echecs} ECHEC(S)` : 'Tout est bon.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
