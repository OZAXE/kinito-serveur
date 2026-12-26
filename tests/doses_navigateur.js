// Gorgées réglées au lancement (Grande Soirée) : les pages des huit jeux disent ce qu'on boit vraiment.
// Pour chaque jeu, Admin01 et des bots jouent avec les doses d'un niveau de grande_soiree_config.json :
// les règles les annoncent, rien ne casse, et aucun texte ne garde une ancienne valeur.
// Puis chaque jeu se lance depuis sa salle d'attente avec un niveau touché du doigt : la table reçoit
// les gorgées de ce niveau, et le suivant s'ouvre avec le même niveau déjà coché.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/doses_navigateur.js [jeu ...]      (NIVEAU=tranquille, SECONDES=25)
const { chromium } = require('playwright');
const { equiper, pagePubliee } = require('./outils_navigateur');
const CONFIG = require('../grande_soiree_config.json');
const PROPRES = require('../niveaux_config.json');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const NIVEAU = process.env.NIVEAU || 'moyenne';
const SECONDES = +(process.env.SECONDES || 25);
const TOUS = ['kinito', 'buckshot', 'beerbattle', 'menteur', 'justepinte', 'quidenous', 'undercover', 'mime',
  'baratin',
  'bombe', 'petitbac',
  'faussaire'];
const JEUX = process.argv.slice(2).length ? process.argv.slice(2) : TOUS;
// Une phrase attendue en tête des règles, calculée sur les doses du niveau.
const g = (n) => (n > 0 ? n + ' gorgée' + (n > 1 ? 's' : '') : 'rien');
const ATTENDU = {
  kinito: (d) => 'Sanction du 21 : ' + (d.cul_sec ? g(d.cul_sec) : 'cul sec'),
  buckshot: (d) => 'Tu bois ' + g(d.gorgees),
  beerbattle: (d) => 'tu bois seulement ' + g(d.gorgees),
  menteur: (d) => 'BANG : ' + (d.balle ? g(d.balle) : 'cul sec'),
  justepinte: (d) => 'Le plus loin : ' + g(d.dernier),
  quidenous: (d) => 'Le plus désigné : ' + g(d.designe),
  undercover: (d) => 'Infiltré démasqué : ' + g(d.demasque),
  mime: (d) => d.manche_max + ' au plus',
  baratin: (d) => 'Piégé ' + (d.coups > 1 ? d.coups + ' fois' : 'par un mensonge') + ' : ' + g(d.gorgees),
  bombe: (d) => 'Dernier de la partie : ' + g(d.fin_dernier),
  petitbac: (d) => 'Réponse refusée par la table : ' + g(d.refusee),
  faussaire: (d) => 'Faussaire pris : ' + g(d.pris),
};
const attendre = ms => new Promise(r => setTimeout(r, ms));
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }
async function attendreQue(test, delai) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* on réessaie */ } await attendre(300); }
  return null;
}
const etat = async code => (await fetch(`${API}/test/etat/${code}`)).json();
const cliquerTexte = (p, re) => p.evaluate((src) => {
  const b = [...document.querySelectorAll('button')].find(x => new RegExp(src).test(x.textContent) && !x.disabled && x.offsetParent !== null);
  if (b) b.click();
  return !!b;
}, re.source);

async function tester(nav, jeu, doses) {
  console.log('== ' + jeu + (doses ? ' (' + NIVEAU + ')' : ' (sans réglage)'));
  const code = (await (await fetch(API + '/creer-salon')).json()).code;
  const ctx = await nav.newContext({ viewport: { width: 390, height: 844 } });
  await equiper(ctx);
  await ctx.addInitScript((c) => {
    localStorage.setItem('shield.nom', JSON.stringify('Admin01'));
    localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
  }, code);
  const p = await ctx.newPage(), erreurs = [];
  let recues = null;
  p.on('pageerror', e => erreurs.push(e.message));
  // Comme le moteur de la Grande Soirée : les doses voyagent dans le message de lancement.
  await p.routeWebSocket(/\/ws\//, (ws) => {
    const serveur = ws.connectToServer();
    ws.onMessage((m) => {
      let x = null;
      try { x = JSON.parse(m); } catch (e) { /* pas du JSON */ }
      serveur.send(doses && x && /^(.._)?demarrer$/.test(x.type || '') ? JSON.stringify({ ...x, doses }) : m);
    });
    serveur.onMessage((m) => {
      try { const x = JSON.parse(m); recues = (x.etat && x.etat.doses) || x.doses || recues; } catch (e) { /* pas du JSON */ }
      ws.send(m);
    });
  });
  await p.goto(SITE + jeu + '-3d-jeu.html?salon=' + code, { timeout: 120000 });
  await attendreQue(async () => (await etat(code)).joueurs.length === 1, 30000);
  for (let i = 0; i < 3; i++) await fetch(`${API}/salon/${code}/bots/ajouter?par=Admin01`);
  const lance = await attendreQue(async () => {
    if ((await etat(code)).en_partie) return true;
    await cliquerTexte(p, /D.marrer la partie|D.marrer le quiz|Lancer la partie|Allumer la m.che/);
    await attendre(1200);
    return false;
  }, 60000);
  verifier(lance, 'la partie se lance');
  const regles = () => p.evaluate(() => { const b = document.getElementById('doses-regles'); return b && b.textContent; });
  if (!doses) {
    await attendreQue(() => recues, 10000);
    verifier(await regles() === null, 'les règles habituelles, sans bloc de gorgées');
  } else {
    verifier(await attendreQue(() => recues && Object.keys(doses).every(k => recues[k] === doses[k]), 15000), 'le serveur publie les doses');
    // Buckshot « moyenne » garde les gorgées du jeu : pas de bloc, les règles habituelles sont justes.
    const habituelles = jeu === 'buckshot' && doses.coups === 1 && doses.gorgees === 1;
    if (habituelles) verifier(await regles() === null, 'gorgées du jeu inchangées : règles habituelles');
    const phrase = ATTENDU[jeu]({ ...recues }), texte = habituelles ? null : await attendreQue(regles, 10000);
    if (!habituelles) verifier(!!texte && texte.includes(phrase), 'les règles disent « ' + phrase + ' »');
    // On joue un moment (Admin01 par le cerveau de bot) en relevant tout ce qui s'affiche.
    const vus = new Set(), fin = Date.now() + SECONDES * 1000;
    while (Date.now() < fin) {
      await fetch(`${API}/test/jouer/${code}/Admin01`).catch(() => {});
      (await p.evaluate(() => {
        const copie = document.body.cloneNode(true);
        copie.querySelectorAll('script, style, #modale-regles').forEach(x => x.remove());
        return [...copie.querySelectorAll('*')].filter(x => !x.children.length).map(x => x.textContent.trim()).filter(t => /gorgée|cul sec|cran|coup/i.test(t));
      })).forEach(t => vus.add(t));
      await attendre(250);
    }
    [...vus].slice(0, 12).forEach(t => console.log('     · ' + t));
    const faux = [...vus].filter(t => /undefined|NaN|\b1 gorgées/.test(t) || (jeu === 'beerbattle' && !t.startsWith('🍺') && /\d gorgées/.test(t)));
    verifier(!faux.length, 'aucun texte faux' + (faux.length ? ' : ' + faux.join(' | ') : ''));
  }
  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await ctx.close();
}

const A_NIVEAUX = ['buckshot', 'beerbattle', 'menteur', 'justepinte', 'quidenous', 'undercover', 'mime', 'baratin', 'bombe',
  'encheres', 'petitbac', 'pacte', 'eclair', 'bourse', 'poste', 'casse', 'blackout', 'patrons', 'faussaire', 'curseur', 'coupdefeu',
  'loupgarou', 'pichenette', 'telephone', 'tournee', 'conquete'];
const page = (j) => SITE + (j === 'telephone' ? 'telephone-jeu' : j + '-3d-jeu') + '.html';
// Les doses attendues (doses_du_niveau, doses.py) : niveaux_config.json d'abord, sinon la Grande Soirée.
function dosesDuNiveau(jeu, niveau, n) {
  const t = ((PROPRES.jeux[jeu] || {})[niveau]) || CONFIG.niveaux[niveau].jeux[jeu].doses;
  const tailles = Object.keys(t).map(Number).sort((x, y) => x - y);
  return t[tailles.filter(x => x <= n).pop() || tailles[0]];
}
async function niveaux(nav) {
  const ctx = await nav.newContext({ viewport: { width: 360, height: 640 } });
  await equiper(ctx, { niveaux: true });
  let garde = 'moyenne', k = 0;
  for (const jeu of process.argv.slice(2).length ? A_NIVEAUX.filter(j => JEUX.includes(j)) : A_NIVEAUX) {
    const voulu = ['hardcore', 'tranquille', 'facile', 'moyenne'][k++ % 4];
    console.log('== ' + jeu + ' : niveau ' + voulu + ' au lancement');
    const code = (await (await fetch(API + '/creer-salon')).json()).code;
    const p = await ctx.newPage(), erreurs = [], recus = [];
    p.on('pageerror', e => erreurs.push(e.message));
    p.on('websocket', ws => ws.on('framereceived', f => { try { recus.push(JSON.parse(f.payload)); } catch (e) { /* pas du JSON */ } }));
    await p.addInitScript((c) => {
      localStorage.setItem('shield.nom', JSON.stringify('Admin01'));
      localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
    }, code);
    try {
      await p.goto(page(jeu) + '?salon=' + code, { timeout: 120000 });
      await attendreQue(async () => (await etat(code)).joueurs.length === 1, 30000);
      for (let i = 0; i < 4; i++) await fetch(`${API}/salon/${code}/bots/ajouter?par=Admin01`);
      const coche = () => p.evaluate(() => { const b = document.querySelector('.bloc-niveau .choisi'); return b && b.dataset.niveau; });
      verifier(await attendreQue(async () => await coche() === garde, 15000), 'niveau « ' + garde + ' » déjà coché');
      const large = await p.evaluate(() => [...document.querySelectorAll('.bloc-niveau button')].filter(b => b.scrollWidth > b.clientWidth + 1 || b.getBoundingClientRect().right > innerWidth).map(b => b.textContent));
      verifier(!large.length, 'les quatre niveaux tiennent sur 360 px' + (large.length ? ' : ' + large : ''));
      if (process.env.CAPTURES) await p.screenshot({ path: process.env.CAPTURES + '/' + jeu + '.png' });
      const lance = await attendreQue(async () => {
        if ((await etat(code)).en_partie) return true;
        await p.evaluate(v => { const b = document.querySelector(`.bloc-niveau [data-niveau="${v}"]`); if (b) b.click(); }, voulu);
        await cliquerTexte(p, /D.marrer la partie|D.marrer le quiz|Lancer la partie|Allumer la m.che|Coup d.envoi/);
        await attendre(1200);
        return false;
      }, 40000);
      verifier(lance, 'la partie se lance');
      const attendues = dosesDuNiveau(jeu, voulu, 5);
      const recues = () => recus.map(m => m.doses || (m.etat && m.etat.doses)).filter(Boolean).pop();
      verifier(await attendreQue(() => recues() && Object.keys(attendues).every(c => recues()[c] === attendues[c]), 10000), 'la table boit comme en ' + voulu + ' : ' + JSON.stringify(attendues));
      verifier(recus.some(m => m.type === 'salon_jeu' && m.niveau === voulu), 'le niveau est annoncé à la table');
      garde = voulu;
    } catch (e) { verifier(false, jeu + ' : ' + e.message); }
    verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
    await p.close();
  }
  await ctx.close();
}

(async () => {
  if (!(await fetch(SITE + 'commun/doses.js', { method: 'HEAD' })).ok) { console.log('Site pas encore à jour : passé.'); process.exit(0); }
  const nav = await chromium.launch();
  for (const jeu of JEUX.filter(j => ATTENDU[j])) {
    if (!await pagePubliee(SITE + jeu + '-3d-jeu.html')) { console.log('== ' + jeu + ' : page pas encore publiée, passé'); continue; }
    try { await tester(nav, jeu, CONFIG.niveaux[NIVEAU].jeux[jeu].doses['4'] || Object.entries(CONFIG.niveaux[NIVEAU].jeux[jeu].doses).filter(([n]) => +n <= 4).pop()[1]); } catch (e) { verifier(false, jeu + ' : ' + e.message); }
  }
  // Le Kinito garde ses propres réglages : règles habituelles, sans bloc de gorgées.
  if (JEUX.includes('kinito')) try { await tester(nav, 'kinito', null); } catch (e) { verifier(false, 'sans réglage : ' + e.message); }
  if ((await fetch(SITE + 'commun/niveaux.js', { method: 'HEAD' })).ok) await niveaux(nav);
  else console.log('== niveaux au lancement : site pas encore à jour, passé');
  await nav.close();
  console.log(echecs ? echecs + ' ÉCHEC(S)' : 'Tout passe.');
  process.exit(echecs ? 1 : 0);
})();
