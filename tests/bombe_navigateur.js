// Partie complète de La Bombe dans de vrais navigateurs (3 téléphones, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/bombe_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre de bombes choisi part avec le lancement ;
//   2. la syllabe s'affiche chez tous, le mot se tape en direct, un refus est vu de tous, un bon mot passe la bombe ;
//   3. le champ de saisie n'est jamais recréé ni vidé de son curseur (sinon le clavier de l'iPhone se ferme) ;
//   4. le clavier ouvert : le panneau remonte au-dessus ;
//   5. aucun message ne dit combien de temps il reste à la mèche ;
//   6. l'explosion : qui boit, des mots possibles ; page rechargée ; un retardataire entre ;
//   7. la fin, puis « Rejouer » avec le même réglage ;
//   8. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const PAGE = SITE + 'bombe-3d-jeu.html';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const attendre = ms => new Promise(r => setTimeout(r, ms));
const lire = async chemin => (await fetch(API + chemin)).json();
const etat = code => lire('/test/etat/' + code);

async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) {
    const r = await test();
    if (r) return r;
    await attendre(120);
  }
  throw new Error('délai dépassé : ' + quoi);
}

(async () => {
  if (!await pagePubliee(PAGE)) { console.log('Page pas encore publiée : passé.'); return; }
  const nav = await chromium.launch(CAPTURES ? { args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] } : {});
  const erreurs = [], resultats = [], recus = [];
  const verifier = (ok, quoi) => resultats.push([ok ? 'OK' : 'ÉCHEC', quoi]);
  const nouvelle = async () => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    await equiper(ctx, { dessiner: !!CAPTURES });
    const p = await ctx.newPage();
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    p.on('websocket', ws => ws.on('framereceived', f => { try { recus.push(JSON.parse(f.payload)); } catch (e) { /* pas du JSON */ } }));
    return p;
  };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  const texte = p => p.evaluate(() => document.getElementById('panneau').innerText);
  const lit = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').innerText), motif);
  const appuyer = async (p, motif) => {
    await p.waitForFunction(m => [...document.querySelectorAll('#panneau button')].some(b => new RegExp(m).test(b.textContent) && !b.disabled), motif);
    await p.evaluate((m) => { [...document.querySelectorAll('#panneau button')].find(x => new RegExp(m).test(x.textContent) && !x.disabled).click(); }, motif);
  };
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };

  const noms = ['Alice', 'Bruno', 'Chloe'];
  const pages = await Promise.all(noms.map(nouvelle));
  const [A] = pages;
  await A.goto(PAGE);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 3; k++) {
    await rejoindre(pages[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const bo = async () => (await etat(code)).bo;
  const phase = (ph) => attendreQue(async () => { const e = await etat(code); return e.phase === ph && e.bo; }, 20000, ph);
  const meche = s => lire(`/test/bo_meche/${code}/${s}`);
  const unMot = async () => (await lire('/test/bo_mot/' + code)).mot;

  // 1. Réglage et lancement.
  await appuyer(A, '^10$');
  await appuyer(A, 'Allumer la mèche');
  let e = await phase('depart');
  verifier(e.nb_bombes === 10, '10 bombes demandées, ' + e.nb_bombes + ' reçues');
  await meche(0);
  e = await phase('meche');
  await meche(300);          // le test n'est pas pressé

  // 2. Le mot tapé en direct, refusé, puis accepté.
  await Promise.all(pages.map(p => lit(p, e.syllabe)));
  verifier(true, 'la syllabe ' + e.syllabe + ' s’affiche chez tous');
  const tenant = pages[e.joueur], autres = pages.filter(p => p !== tenant);
  await Promise.all(pages.map(p => p.evaluate(() => { window.champ = document.getElementById('mot-bo'); window.champ.focus(); })));
  await tenant.locator('#mot-bo').pressSequentially('zzzz<i>');
  await Promise.all(autres.map(p => p.waitForFunction(() => /^zzzz/.test(document.querySelector('.frappe-bo')?.textContent || '') && !document.querySelector('.frappe-bo i'))));
  verifier(true, 'les autres voient le mot se taper, comme du simple texte');
  await capture(tenant, '1-a-moi'); await capture(autres[0], '1-en-direct');
  await tenant.keyboard.press('Enter');
  await Promise.all(pages.map(p => p.waitForFunction(() => /✗/.test(document.querySelector('.rate-bo').textContent))));
  verifier((await bo()).passe === e.passe && await tenant.inputValue('#mot-bo') === '', 'mot refusé : vu de tous, champ vidé, la bombe reste');
  // Celui qui n'a pas la bombe ne peut rien envoyer.
  await autres[0].fill('#mot-bo', 'bonjour');
  await autres[0].keyboard.press('Enter');
  await attendre(400);
  verifier((await bo()).dits.length === 0, 'sans la bombe, on ne joue pas');
  const mot = await unMot();
  await tenant.fill('#mot-bo', mot.toUpperCase());
  await tenant.locator('.saisie-bo button').tap();
  const f = await attendreQue(async () => { const x = await bo(); return x.passe > e.passe && x; }, 10000, 'mot accepté');
  verifier(f.joueur === (e.joueur + 1) % 3 && f.points[e.joueur] > 0 && f.syllabe !== e.syllabe, '« ' + mot + ' » accepté : point marqué, bombe au suivant, autre syllabe');

  // 3. Un tour de table complet : le champ et son curseur n'ont pas bougé.
  for (let k = 0; k < 3; k++) {
    const x = await bo(), p = pages[x.joueur];
    await lit(p, 'La bombe est chez toi');
    await p.fill('#mot-bo', await unMot());
    await p.keyboard.press('Enter');
    await attendreQue(async () => (await bo()).passe > x.passe, 10000, 'mot suivant');
  }
  const stables = await Promise.all(pages.map(p => p.evaluate(() => window.champ.isConnected && document.activeElement === window.champ)));
  verifier(stables.every(Boolean), 'le champ de saisie reste en place et garde le clavier, ' + stables);

  // 4. Clavier ouvert (imité : il recouvre 320 points en bas de la page).
  const clavier = h => A.evaluate((h) => {
    Object.defineProperty(visualViewport, 'height', { configurable: true, get: () => innerHeight - h });
    visualViewport.dispatchEvent(new Event('resize'));
  }, h);
  await clavier(320);
  await A.waitForFunction(() => document.getElementById('panneau').getBoundingClientRect().bottom <= innerHeight - 319);
  await attendre(400);
  await capture(A, '2-clavier');
  const vu = await A.evaluate(() => { const r = document.getElementById('mot-bo').getBoundingClientRect(); return r.top > 0 && r.bottom <= innerHeight - 320; });
  verifier(vu, 'clavier ouvert : le champ reste visible juste au-dessus');
  await clavier(0);
  await A.waitForFunction(() => Math.abs(document.getElementById('panneau').getBoundingClientRect().bottom - innerHeight) < 40);

  // 5. La mèche est un secret.
  const bavards = recus.filter(m => /^bo_/.test(m.type) && (/explose_a|"meche":|limite/.test(JSON.stringify(m)) || (m.phase === 'meche' && m.delai !== null)));
  verifier(recus.some(m => m.phase === 'meche') && !bavards.length, 'aucun message ne dit quand la bombe explose' + (bavards.length ? ' : ' + JSON.stringify(bavards[0]).slice(0, 200) : ''));

  // 6. L'explosion, la page rechargée, le retardataire.
  const avant = await bo();
  await meche(0);
  e = await phase('explosion');
  verifier(e.explosions[e.joueur] === 1 && e.gorgees[e.joueur] === 3 && e.points.every((v, i) => v === avant.points[i] + (i === e.joueur ? 0 : 3)), 'explosion : 3 gorgées pour lui, 3 points pour les autres');
  await Promise.all(pages.map((p, i) => lit(p, i === e.joueur ? 'Tu bois 3 gorgées' : noms[e.joueur] + ' boit 3 gorgées')));
  verifier(await A.locator('.exemples-bo span').count() >= 3, 'des mots possibles sont montrés');
  await attendre(CAPTURES ? 1500 : 0);
  await capture(pages[e.joueur], '3-explosion');
  await pages[1].goto(PAGE + '?salon=' + code);
  await lit(pages[1], 'gorgées');
  verifier(true, 'page rechargée : la partie revient');
  const D = await nouvelle();
  await rejoindre(D, code, 'David');
  await attendreQue(async () => (await bo()).points.length === 4, 20000, 'David dans la partie');
  e = await bo();
  verifier(e.points[3] === Math.min(...e.points.slice(0, 3)), 'un retardataire entre avec les points du dernier');
  pages.push(D);
  noms.push('David');

  // 7. Jusqu'au bout.
  await attendreQue(async () => { const x = await etat(code); if (x.phase !== 'fin') await meche(0); return x.phase === 'fin'; }, 60000, 'fin de partie');
  await fermerResultat(A);
  await lit(A, 'gagne');
  e = await bo();
  verifier(e.explosions.reduce((s, x) => s + x, 0) === 10, 'dix bombes, dix explosions');
  verifier(/Mots/.test(await texte(A)) && await A.locator('.bilan tr').count() === 5, 'le bilan classe les quatre joueurs');
  await capture(A, '4-fin');
  await A.goto(PAGE + '?salon=' + code);
  await lit(A, 'gagne');
  await fermerResultat(A);
  await appuyer(A, '^Rejouer$');
  e = await phase('depart');
  verifier(e.nb_bombes === 10 && e.points.join() === '0,0,0,0', 'Rejouer relance à quatre, avec 10 bombes');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
