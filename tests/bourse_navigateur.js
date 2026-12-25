// Partie complète de La Bourse du comptoir dans de vrais navigateurs (4 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/bourse_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre de séances choisi part avec le lancement, chacun lit SON tuyau ;
//   2. ni tuyau, ni ordre, ni argent des autres n'arrive sur un téléphone avant la cloche ;
//   3. acheter, vendre, « max », les limites de la cave et de l'argent, page rechargée sans rien perdre ;
//   4. une rumeur s'affiche chez les autres, celui qui la suit est nommé, la commission est payée ;
//   5. à la cloche, chacun lit son gain, et la fortune affichée est celle du serveur ;
//   6. un retardataire entre et joue tout de suite ;
//   7. la partie va au bout, le classement suit les fortunes, « Rejouer » relance ;
//   8. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const PAGE = 'http://localhost:8765/bourse-3d-jeu.html';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const attendre = ms => new Promise(r => setTimeout(r, ms));
async function etat(code) { return (await fetch(`${API}/test/etat/${code}`)).json(); }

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
  const verifier = (ok, quoi) => resultats.push([ok ? 'OK' : 'ÉCHEC', quoi]);
  // En captures, un seul téléphone dessine la 3D : la machine n'a pas de carte graphique.
  const nouvelle = async (dessiner = false) => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    await equiper(ctx, { dessiner });
    const p = await ctx.newPage();
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    p.recus = [];
    p.on('websocket', ws => ws.on('framereceived', f => { try { p.recus.push(JSON.parse(f.payload)); } catch (e) { /* pas du JSON */ } }));
    return p;
  };
  const capture = async (p, nom, delai = 1500) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await attendre(delai);
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  const lire = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').textContent), motif);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif) => {
    await p.waitForFunction(m => [...document.querySelectorAll('#panneau button')].some(b => new RegExp(m).test(b.textContent) && !b.disabled), motif);
    await p.evaluate(m => [...document.querySelectorAll('#panneau button')].find(b => new RegExp(m).test(b.textContent) && !b.disabled).click(), motif);
  };
  // Bouton d'une boisson : 0 = −, 1 = +, 2 = max ou zéro.
  const doigt = async (p, boisson, bouton, fois = 1) => {
    await p.waitForFunction(() => document.querySelectorAll('.boisson-br').length === 6);
    return p.evaluate(([k, b, n]) => { for (let i = 0; i < n; i++) document.querySelectorAll('.boisson-br')[k].querySelectorAll('button')[b].click(); }, [boisson, bouton, fois]);
  };
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };

  const noms = ['Alice', 'Bruno', 'Chloe', 'David'];
  const pages = [];
  for (let k = 0; k < 4; k++) pages.push(await nouvelle(!!CAPTURES && k === 0));
  const [A, B, C, D] = pages;
  await A.goto(PAGE);
  await capture(A, '0-accueil', 4000);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 4; k++) {
    await rejoindre(pages[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const phase = (ph, seance) => attendreQue(async () => {
    const e = await etat(code);
    return e.phase === ph && e.br && (!seance || e.br.seance === seance - 1) && e.br;
  }, 100000, ph + ' ' + (seance || ''));
  const ordre = (i, cave) => attendreQue(async () => JSON.stringify((await etat(code)).br.ordres[i]) === JSON.stringify(cave), 10000, noms[i] + ' : ' + cave);
  const valider = (qui = pages) => Promise.all(qui.map(p => appuyer(p, '^Valider$')));
  const suivant = (qui = pages) => Promise.all(qui.map(p => appuyer(p, 'Séance suivante|Voir le résultat')));

  // 1. Réglage et tuyaux.
  await appuyer(A, '^8$');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('marche', 1);
  verifier(e.nb_seances === 8, '8 séances demandées, ' + e.nb_seances + ' reçues');
  const TITRES = ['La bière', 'Le vin', 'Le rhum', 'La tequila', 'Le whisky', 'Le champagne'];
  await Promise.all(pages.map((p, i) => { const t = e.tuyaux[i][0]; return lire(p, TITRES[t.boisson] + ' va ' + (t.sens === 'monte' ? '(monter|s’envoler)' : '(baisser|s’effondrer)')); }));
  verifier(true, 'chacun lit son tuyau');

  // 3. Les ordres. Au départ : 100 €, bière à 8, champagne à 14.
  await doigt(A, 0, 1, 3);
  await ordre(0, [3, 0, 0, 0, 0, 0]);
  await lire(A, 'En poche 76 €');
  await doigt(A, 0, 0);
  await doigt(A, 5, 2);
  await ordre(0, [2, 0, 0, 0, 0, 6]);
  verifier(true, 'plus, moins et max : 2 bières et 6 champagnes, il reste 0 €');
  verifier(await A.evaluate(() => [...document.querySelectorAll('.boisson-br')].every(l => l.querySelectorAll('button')[1].disabled)), 'plus d’argent : tous les + sont éteints');
  await doigt(B, 0, 2);
  await ordre(1, [10, 0, 0, 0, 0, 0]);
  await lire(B, 'Bouteilles 10 / 10');
  verifier(true, 'dix bouteilles au plus');
  await A.goto(PAGE + '?salon=' + code);
  await lire(A, 'En poche 0 €');
  verifier(true, 'page rechargée : les ordres sont toujours là');

  // 4. Une rumeur : David annonce que la bière monte, Alice et Bruno en achètent.
  await appuyer(D, 'Lancer une rumeur');
  await appuyer(D, 'Ça monte');
  await appuyer(D, 'Bière');
  await Promise.all([lire(A, '▲ David'), lire(B, '▲ David')]);
  verifier(true, 'la rumeur se lit à côté de la boisson');
  await capture(A, '1-marche');
  // 2. Rien de secret chez les autres avant la cloche.
  const cles = ['tuyaux', 'ordres', 'mouvements', 'argent', 'cave'];
  const fuites = pages.flatMap((p, i) => p.recus.filter(m => m.type === 'br_prive' ? m.index !== i : cles.some(c => c in m) || m.krach !== undefined));
  verifier(!fuites.length, 'ni tuyau, ni ordre, ni argent des autres' + (fuites.length ? ' : ' + JSON.stringify(fuites[0]).slice(0, 200) : ''));
  await valider();
  if (CAPTURES) { await phase('cloture', 1); await capture(A, '2-cloture', 2600); }
  e = await phase('bilan', 1);
  const r = e.cloture.rumeurs[0];
  verifier(r.suiveurs.join() === '0,1' && r.commission === 2 * (r.vraie ? 2 : 10), 'Alice et Bruno l’ont suivie : ' + r.commission + ' € pour David (' + (r.vraie ? 'vraie' : 'fausse') + ')');
  verifier(e.gorgees[0] === (r.vraie ? 0 : 1) && e.gorgees[3] === 0, 'gorgées des suiveurs selon la rumeur');
  await Promise.all([lire(A, 'David : la bière monte'), lire(D, 'Suivi par Alice, Bruno')]);

  // 5. Le gain et les fortunes.
  const g = e.cloture.gains[1];
  await lire(B, g ? (g > 0 ? '\\+' : '−') + Math.abs(g) + ' €' : 'Rien de gagné');
  const vues = await B.evaluate(() => [...document.querySelectorAll('#joueurs .info')].map(x => parseInt(x.textContent, 10)));
  verifier(vues.join() === e.fortunes.join(), 'fortunes affichées : ' + vues.join(', '));
  await capture(A, '3-bilan');

  // 6. Un retardataire.
  await suivant();
  await phase('marche', 2);
  const E = await nouvelle();
  await rejoindre(E, code, 'Emma');
  e = await attendreQue(async () => { const x = (await etat(code)).br; return x.fortunes.length === 5 && x; }, 20000, 'Emma dans la partie');
  pages.push(E); noms.push('Emma');
  verifier(e.fortunes[4] === Math.min(...e.fortunes), 'Emma part avec la fortune du dernier : ' + e.fortunes[4] + ' €');
  await lire(E, 'Ton tuyau');
  await doigt(E, 0, 1);
  await ordre(4, [1, 0, 0, 0, 0, 0]);
  await valider();
  await phase('bilan', 2);

  // 7. Jusqu'au bout.
  for (let s = 3; s <= 8; s++) {
    await suivant();
    e = await phase('marche', s);
    if (s === 3) {
      verifier(!!e.actu, 'séance 3 : une actu');
      await lire(A, e.actu.titre);
      await appuyer(B, 'Lancer une rumeur'); await appuyer(B, 'Krach');
      await lire(A, 'Bruno.* annonce un krach');
      await appuyer(C, 'Lancer une rumeur'); await appuyer(C, 'Ça baisse'); await appuyer(C, 'Whisky');
      await capture(A, '4-actu');
      if (CAPTURES) { await appuyer(A, 'Lancer une rumeur'); await capture(A, '5-rumeur', 400); await appuyer(A, 'Annuler'); }
    }
    for (const p of pages) if (s % 2) await doigt(p, s % 6, 2);
    await attendre(400);
    await valider();
    e = await phase('bilan', s);
  }
  await suivant();
  e = await attendreQue(async () => { const x = await etat(code); return x.phase === 'fin' && x.br; }, 15000, 'fin');
  await fermerResultat(A);
  await lire(A, 'Nombre de séances');
  const lignes = await A.evaluate(() => [...document.querySelectorAll('#panneau .ligne-br b')].map(x => parseInt(x.textContent, 10)));
  verifier(lignes.length === 5 && lignes.join() === [...e.fortunes].sort((x, y) => y - x).join(), 'classement dans l’ordre des fortunes : ' + lignes.join(', '));
  await capture(A, '6-fin', 3000);
  await appuyer(A, '^Rejouer$');
  e = await phase('marche', 1);
  verifier(e.fortunes.join() === '100,100,100,100,100' && e.nb_seances === 8, 'Rejouer relance une partie à cinq');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([x, q]) => console.log(x.padEnd(6), q));
  const echecs = resultats.filter(x => x[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
