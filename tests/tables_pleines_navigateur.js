// Tables pleines sur un petit téléphone : douze joueurs (un vrai, onze bots) en 360 x 620.
//
// Prérequis : serveur d essai (tests/serveur_essai.py) et site sur http://localhost:8765.
// Usage : node tests/tables_pleines_navigateur.js [dossier_captures]
//
// On vérifie, pour les jeux à longue liste de joueurs :
//   1. la liste des joueurs ne passe pas par-dessus le panneau ;
//   2. au partage du Casse, douze lots tiennent dans la largeur et celui qu'on montre se distingue des autres ;
//   3. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const JEUX = ['bourse', 'blackout', 'patrons', 'casse'];
const attendre = ms => new Promise(r => setTimeout(r, ms));
const lire = async chemin => (await fetch(API + chemin)).json();
let echecs = 0;
const verifier = (ok, quoi) => { console.log((ok ? '   OK    ' : '   ÉCHEC ') + quoi); if (!ok) echecs++; };

async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { const r = await test(); if (r) return r; await attendre(150); }
  throw new Error('délai dépassé : ' + quoi);
}

// De combien la liste mord sur le panneau, une fois la mise en page posée (négatif : elle s'arrête avant).
const mesurer = p => p.evaluate(() =>
  Math.round(document.getElementById('joueurs').getBoundingClientRect().bottom - document.getElementById('panneau').getBoundingClientRect().top));

async function tester(nav, jeu) {
  // Le temps que les deux dépôts soient en ligne : l'ancien site n'a pas ces corrections.
  if (!/--haut-libre/.test(await (await fetch(SITE + jeu + '-3d-jeu.html')).text())) { console.log('   ' + jeu + ' : site pas encore à jour, passé'); return; }
  const { code } = await lire('/creer-salon');
  const ctx = await nav.newContext({ viewport: { width: 360, height: 620 }, hasTouch: true, isMobile: true });
  await equiper(ctx, { dessiner: !!CAPTURES });
  await ctx.addInitScript(c => {
    localStorage.setItem('shield.nom', JSON.stringify('Admin01'));
    localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
  }, code);
  const p = await ctx.newPage(), erreurs = [];
  p.on('pageerror', e => erreurs.push(e.message));
  const capture = async nom => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  await p.goto(SITE + jeu + '-3d-jeu.html?salon=' + code);
  await attendreQue(async () => (await lire('/test/etat/' + code)).joueurs.length === 1, 60000, jeu + ' : à table');
  for (let i = 1; i < 12; i++) await lire(`/salon/${code}/bots/ajouter?par=Admin01`);
  await attendreQue(async () => {
    await p.evaluate(() => { const b = [...document.querySelectorAll('#panneau button')].find(x => /Démarrer/.test(x.textContent) && !x.disabled); if (b) b.click(); });
    return (await lire('/test/etat/' + code)).en_partie;
  }, 60000, jeu + ' : la partie démarre');
  await p.waitForFunction(() => document.getElementById('joueurs').children.length === 12, null, { timeout: 60000 });
  let mord = 0;
  await attendreQue(async () => (mord = await mesurer(p)) <= 0, 8000, '').catch(() => {});
  verifier(mord <= 0, `${jeu} : à douze, la liste laisse le panneau libre (${-mord} px)`);
  await capture(jeu);

  if (jeu === 'casse') {
    await lire(`/test/ca_partage/${code}/12`);
    await p.waitForFunction(() => document.querySelectorAll('#panneau .grille-ca button').length >= 12, null, { timeout: 30000 });
    await p.evaluate(() => document.querySelectorAll('#panneau .grille-ca button')[1].click());
    await p.waitForFunction(() => document.querySelector('#panneau .grille-ca button.choisi'), null, { timeout: 30000 });
    await attendre(600);
    const vu = await p.evaluate(() => {
      const boutons = [...document.querySelectorAll('#panneau .grille-ca button')], choisi = boutons.find(b => b.classList.contains('choisi'));
      const fond = b => getComputedStyle(b).backgroundColor;
      return {
        distinct: boutons.every(b => b === choisi || fond(b) !== fond(choisi)),
        dedans: boutons.every(b => { const r = b.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && b.scrollWidth <= b.clientWidth + 1; }),
      };
    });
    verifier(vu.distinct, 'casse : le lot montré se distingue des autres');
    verifier(vu.dedans, 'casse : douze lots tiennent dans la largeur');
    await capture('casse-partage');
  }
  verifier(!erreurs.length, `${jeu} : aucune erreur dans la page${erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''}`);
  await ctx.close();
}

(async () => {
  const nav = await chromium.launch(CAPTURES ? { args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] } : {});
  for (const jeu of JEUX) await tester(nav, jeu);
  await nav.close();
  console.log(echecs ? `\n${echecs} échec(s)` : '\nTout est bon.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
