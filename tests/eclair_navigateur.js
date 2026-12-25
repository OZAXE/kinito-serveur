// Une partie des Épreuves éclair dans de vrais navigateurs (4 téléphones, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/eclair_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre d'épreuves choisi part avec le lancement ;
//   2. le même mini-jeu s'ouvre chez tous, on voit les autres avancer en direct, les scores donnent les points ;
//   3. page rechargée en plein mini-jeu : il se rouvre et le score compte ; wifi coupé : la partie avance ;
//   4. une épreuve en deux équipes : consigne, mêmes points pour les deux membres ;
//   5. un retardataire entre entre deux épreuves, avec les points du dernier ;
//   6. la finale compte double, le classement final, puis « Rejouer » ;
//   7. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const PAGE = SITE + 'eclair-3d-jeu.html';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const attendre = ms => new Promise(r => setTimeout(r, ms));
const lire = async chemin => (await fetch(API + chemin)).json();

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
  const erreurs = [], resultats = [];
  const verifier = (ok, quoi) => { resultats.push([ok ? 'OK' : 'ÉCHEC', quoi]); console.log((ok ? 'OK' : 'ÉCHEC').padEnd(6), quoi); };
  const nouvelle = async () => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: CAPTURES ? 2 : 1 });
    await equiper(ctx, { dessiner: !!CAPTURES });
    const p = await ctx.newPage();
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    return p;
  };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  const texte = p => p.evaluate(() => document.getElementById('panneau').innerText);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif) => {
    await p.waitForFunction(m => [...document.querySelectorAll('#panneau button')].some(b => new RegExp(m).test(b.textContent) && !b.disabled), motif);
    await p.evaluate(m => [...document.querySelectorAll('#panneau button')].find(x => new RegExp(m).test(x.textContent) && !x.disabled).click(), motif);
  };
  const rejoindre = async (p, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };
  const etat = () => lire('/test/etat/' + code);
  const attendrePhase = (ph, delai = 40000) => attendreQue(async () => { const e = await etat(); return e.phase === ph && e.ec; }, delai, 'phase ' + ph);
  const forcer = async (jeu, duree) => {
    const r = await lire(`/test/ec_minijeu/${code}/${jeu}?duree=${duree}`);
    if (!r.ok) throw new Error('mini-jeu refusé : ' + jeu);
    await attendrePhase('epreuve');
    return r;
  };
  const jeuOuvert = p => p.waitForFunction(() => document.querySelector('#calque-minijeu.ouvert .jeu canvas'));
  // Tape-Tonneau : `coups` tapes sur la toile, dans les 8 secondes où elles comptent.
  const taper = async (p, coups) => {
    await jeuOuvert(p);
    await attendre(3400);
    for (let k = 0; k < coups; k++) {
      await p.evaluate(() => { const c = document.querySelector('#calque-minijeu .jeu canvas'); if (c) c.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, clientX: 200, clientY: 500 })); });
      await attendre(150);
    }
  };

  const { code } = await lire('/creer-salon');
  const noms = ['Alice', 'Bruno', 'Chloe', 'David'];
  const pages = await Promise.all(noms.map(nouvelle));
  const [A, B, C, D] = pages;
  for (let k = 0; k < 4; k++) {
    await rejoindre(pages[k], noms[k]);
    await attendreQue(async () => (await etat()).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }

  // 1. Le réglage.
  await appuyer(A, '^5$');
  await appuyer(A, 'Démarrer la partie');
  let e = await attendrePhase('presentation');
  verifier(e.nb_epreuves === 5, '5 épreuves demandées, ' + e.nb_epreuves + ' au serveur');
  await Promise.all(pages.map(p => p.waitForFunction(() => /un seul gagnant/i.test(document.getElementById('panneau').textContent))));
  await capture(A, '1-presentation');

  // 2. Le même mini-jeu chez tous, avec les autres en direct.
  await forcer('tape_tonneau', 13);
  await Promise.all(pages.map(p => p.waitForFunction(() => /Tape-Tonneau/.test(document.querySelector('#calque-minijeu.ouvert .consignes')?.textContent || ''))));
  verifier(true, 'les consignes du même mini-jeu s’ouvrent chez les quatre');
  await capture(A, '2-consignes');
  const direct = A.waitForFunction(() => [...document.querySelectorAll('#calque-minijeu .bande-direct .pote b')].filter(b => /\d/.test(b.textContent)).length >= 2);
  await Promise.all([taper(A, 24), taper(B, 14), taper(C, 6), taper(D, 2), direct.then(() => capture(A, '3-en-direct'))]);
  verifier(true, 'pendant qu’elle joue, Alice voit avancer les scores des autres');
  e = await attendrePhase('resultats');
  verifier(e.points.join() === '10,8,6,5', 'places et points : ' + e.points.join(', '));
  verifier(e.gorgees.join() === '0,0,0,1', 'seul le dernier boit : ' + e.gorgees.join(', '));
  await D.waitForFunction(() => /Tu bois 1 gorgée/.test(document.getElementById('panneau').textContent));
  await A.waitForFunction(() => !document.querySelector('#calque-minijeu.ouvert') && /Tu gagnes/.test(document.getElementById('panneau').textContent));
  if (CAPTURES) await attendre(3500);
  await capture(A, '4-resultat');

  // 3. Une page rechargée en plein mini-jeu, un téléphone qui décroche.
  await forcer('tape_tonneau', 14);
  await Promise.all(pages.map(jeuOuvert));
  await B.reload();
  await lire(`/test/couper/${code}/Chloe`);
  await jeuOuvert(B);
  verifier(true, 'page rechargée en plein mini-jeu : il se rouvre');
  e = await attendrePhase('resultats');
  verifier(e.scores[1] !== undefined, 'et son score compte (' + e.scores[1] + ')');
  verifier(e.scores[2] !== undefined, 'le score de celle dont le wifi a sauté arrive quand même (' + e.scores[2] + ')');

  // 4. En deux équipes.
  const eq = (await forcer('tir_corde', 6)).equipes;
  verifier(eq.length === 2 && eq.every(x => x.length === 2), 'deux équipes de deux');
  await A.waitForFunction(() => /la tienne/.test(document.querySelector('#calque-minijeu .consignes')?.textContent || ''));
  await capture(A, '5-equipes');
  e = await attendrePhase('resultats');
  const pts = Object.fromEntries(e.resultat.lignes.map(l => [l.joueur, l.points]));
  verifier(eq.every(([x, y]) => pts[x] === pts[y]), 'les deux membres d’une équipe ont les mêmes points');

  // 5. Le retardataire.
  const F = await nouvelle();
  pages.push(F);
  await rejoindre(F, 'Farid');
  e = await attendreQue(async () => { const x = await etat(); return x.ec && x.ec.points.length === 5 && x.ec; }, 60000, 'Farid à table');
  verifier(e.points[4] === Math.min(...e.points.slice(0, 4)), 'le retardataire part des points du dernier (' + e.points[4] + ')');

  // 6. La quatrième épreuve est passée au plus court, puis la finale.
  if ((await etat()).phase === 'epreuve') await attendrePhase('resultats', 90000);
  while ((await etat()).ec.epreuve < 4) { await forcer('glisse_pinte', 3); await attendrePhase('resultats', 60000); }
  const avant = (await etat()).ec.points;
  await forcer('tape_tonneau', 13);
  await A.waitForFunction(() => /compte double/.test(document.querySelector('#calque-minijeu .consignes')?.textContent || ''));
  await Promise.all([taper(A, 4), taper(B, 8), taper(C, 12), taper(D, 24), taper(F, 18)]);
  e = await attendrePhase('resultats');
  const gains = e.points.map((x, i) => x - avant[i]);
  verifier(gains[3] === 20 && Math.max(...gains) === 20, 'la finale compte double (gains ' + gains.join(', ') + ')');
  await A.waitForFunction(() => !document.querySelector('#calque-minijeu.ouvert') && /Manche 1/.test(document.getElementById('panneau').textContent));
  if (CAPTURES) await attendre(3500);
  await capture(A, '6-finale');
  await Promise.all(pages.map(p => appuyer(p, 'Voir le classement')));
  e = await attendrePhase('fin');
  verifier(e.final.classement.length === 5 && e.points[e.final.classement[0]] === Math.max(...e.points), 'classement final');
  await Promise.all(pages.map(p => fermerResultat(p)));
  verifier(/gagne/.test(await texte(A)) && /Gagnées/.test(await texte(A)), 'le tableau final s’affiche');
  await capture(A, '7-fin');
  await appuyer(A, '^Rejouer$');
  e = await attendrePhase('presentation');
  verifier(e.nb_epreuves === 5 && e.points.every(x => x === 0), '« Rejouer » repart à zéro, avec le même réglage');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + [...new Set(erreurs)].join(' | ') : ''));
  await nav.close();
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'Tout passe.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
