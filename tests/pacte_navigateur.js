// Partie complète du Pacte dans de vrais navigateurs (4 joueurs, puis un retardataire qui devient l'indic).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/pacte_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre de manches choisi part avec le lancement, chacun lit le nom de son partenaire ;
//   2. un choix signé ne part chez personne d'autre avant la révélation, et disparaît de l'écran du signataire ;
//   3. on peut changer d'avis, et recharger sa page sans perdre sa signature ;
//   4. trahison, parole tenue, double trahison : points, cœurs et gorgées ;
//   5. un retardataire entre, devient l'indic, parie et gagne ;
//   6. la partie va au bout, le classement suit les points, « Rejouer » relance ;
//   7. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const PAGE = 'http://localhost:8765/pacte-3d-jeu.html';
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
  const nouvelle = async () => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    await equiper(ctx, { dessiner: !!CAPTURES });
    const p = await ctx.newPage();
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    p.recus = [];
    p.on('websocket', ws => ws.on('framereceived', f => { try { p.recus.push(JSON.parse(f.payload)); } catch (e) { /* pas du JSON */ } }));
    return p;
  };
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await attendre(1500);
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
  };
  const texte = p => p.evaluate(() => document.getElementById('panneau').innerText);
  const lire = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').textContent), motif);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif) => {
    await p.waitForFunction(m => [...document.querySelectorAll('#panneau button')].some(b => new RegExp(m).test(b.textContent) && !b.disabled), motif);
    await p.evaluate(m => [...document.querySelectorAll('#panneau button')].find(b => new RegExp(m).test(b.textContent) && !b.disabled).click(), motif);
  };
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };

  const noms = ['Alice', 'Bruno', 'Chloe', 'David'];
  const pages = await Promise.all(noms.map(nouvelle));
  const [A] = pages;
  await A.goto(PAGE);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 4; k++) {
    await rejoindre(pages[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  // Une manche se révèle en 3 s, puis 5,5 s par pacte.
  const phase = (ph, manche) => attendreQue(async () => {
    const e = await etat(code);
    return e.phase === ph && e.pa && (!manche || e.pa.manche === manche - 1) && e.pa;
  }, 45000, ph + ' ' + (manche || ''));
  const signer = async (i, choix) => {
    await appuyer(pages[i], choix === 'trahir' ? 'Trahir' : 'Partager');
    await attendreQue(async () => (await etat(code)).pa.choix[i] === choix, 10000, noms[i] + ' signe ' + choix);
  };
  const suivant = (qui = pages) => Promise.all(qui.map(p => appuyer(p, 'Pacte suivant|Voir le résultat')));

  // 1. Réglage et paires.
  await appuyer(A, '^6$');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('nego', 1);
  verifier(e.nb_manches === 6 && e.paires.length === 2 && e.indic === null, '6 manches demandées, ' + e.nb_manches + ' reçues ; deux paires, pas d’indic à quatre');
  const duos = e.paires.map(p => p.joueurs);
  await Promise.all(duos.flatMap(([i, j]) => [lire(pages[i], 'Ton pacte avec ' + noms[j]), lire(pages[j], 'Ton pacte avec ' + noms[i])]));
  verifier(true, 'chacun lit le nom de son partenaire');
  await capture(A, '1-nego');

  // 2 et 3. Secret, changement d'avis, page rechargée.
  const [[a, b], [c, d]] = duos;
  await signer(a, 'partager');
  await appuyer(pages[a], 'Revoir mon choix');
  await signer(a, 'trahir');
  await lire(pages[a], 'C’est signé');
  verifier(!/Trahir|Partager/.test(await texte(pages[a])), 'une fois signé, le choix n’est plus affiché');
  await lire(pages[b], 'points à vous deux');
  await attendreQue(() => pages[b].recus.some(m => m.type === 'pa_etat' && m.a_signe[a]), 10000, 'la signature se voit');
  const fuite = pages.filter((_, i) => i !== a).flatMap(p => p.recus).filter(m => m.type !== 'pa_etat' ? /trahir/.test(JSON.stringify(m)) : m.manche === 1 && m.paires.some(q => q.issue || q.choix));
  verifier(!fuite.length, 'rien ne part chez les autres avant la révélation' + (fuite.length ? ' : ' + JSON.stringify(fuite[0]) : ''));
  await capture(pages[a], '2-signe');
  await pages[a].goto(PAGE + '?salon=' + code);
  await lire(pages[a], 'C’est signé');
  verifier((await phase('nego', 1)).choix[a] === 'trahir', 'page rechargée : la signature est toujours là');

  // 4. Une trahison et une parole tenue. La cagnotte de départ vaut 6.
  await signer(b, 'partager'); await signer(c, 'partager'); await signer(d, 'partager');
  e = await phase('bilan', 1);
  verifier(e.points[a] === 6 && e.points[b] === 0 && e.gorgees[b] === 2 && e.confiance[a] === 0 && e.confiance[b] === 2, 'trahison : 6 points au traître, 2 gorgées à l’autre, plus un cœur au traître');
  verifier(e.points[c] === 3 && e.points[d] === 3 && !e.gorgees[c] && !e.gorgees[d], 'parole tenue : 3 points chacun, personne ne boit');
  await Promise.all([lire(pages[a], '\\+6 points'), lire(pages[b], 'Rien pour toi, tu bois 2 gorgées'), lire(pages[c], '\\+3 points')]);
  verifier(true, 'chacun lit son résultat');
  await capture(pages[b], '3-bilan');

  // 5. Un retardataire arrive au bilan : impair, il y a un indic à la manche 2.
  const E = await nouvelle();
  await rejoindre(E, code, 'Emma');
  await attendreQue(async () => (await etat(code)).pa.points.length === 5, 20000, 'Emma dans la partie');
  pages.push(E); noms.push('Emma');
  await suivant(pages.slice(0, 4));      // elle vient d'arriver : comptée prête, on ne l'attend pas
  e = await phase('nego', 2);
  verifier(e.paires.length === 2 && e.indic !== null, 'à cinq : deux paires et un indic');
  const indic = e.indic, [[f, g], [h, i]] = e.paires.map(p => p.joueurs), avant = e;
  await lire(pages[indic], 'Tu es l’indic');
  await appuyer(pages[indic], noms[f] + ' et ' + noms[g]);
  await capture(pages[indic], '4-indic');
  await appuyer(pages[indic], 'Les deux trahissent');
  await attendreQue(async () => (await etat(code)).pa.pari, 10000, 'pari posé');
  await lire(pages[indic], 'Pari posé');
  await signer(f, 'trahir'); await signer(g, 'trahir'); await signer(h, 'partager'); await signer(i, 'partager');
  if (CAPTURES) {
    await attendreQue(async () => (await etat(code)).pa.devoiles === 1, 20000, 'premier pacte');
    await attendre(1500);
    await capture(pages[f], '5-revelation');
  }
  e = await phase('bilan', 2);
  verifier([f, g].every(x => e.points[x] === avant.points[x] && e.gorgees[x] === avant.gorgees[x] + 3), 'double trahison : rien à gagner, 3 gorgées chacun');
  verifier(e.points[indic] === avant.points[indic] + 10, 'l’indic avait vu juste : 10 points');

  // 6. Jusqu'au bout.
  for (let m = 3; m <= 6; m++) {
    await suivant();
    e = await phase('nego', m);
    if (m === 3) {
      verifier(!!e.clause, 'manche 3 : cagnottes doublées');
      await lire(pages[e.paires[0].joueurs[0]], 'Cagnottes doublées');
      await capture(pages[e.paires[0].joueurs[0]], '6-clause');
    }
    for (const x of e.paires.flatMap(p => p.joueurs)) await signer(x, x === a ? 'trahir' : 'partager');
    await appuyer(pages[e.indic], noms[e.paires[1].joueurs[0]] + ' et ');
    await appuyer(pages[e.indic], 'Ils partagent');
    await phase('bilan', m);
  }
  await suivant();
  e = await attendreQue(async () => { const x = await etat(code); return x.phase === 'fin' && x.pa; }, 15000, 'fin');
  await fermerResultat(A);
  await lire(A, 'Nombre de manches');
  const lignes = await A.evaluate(() => [...document.querySelectorAll('#panneau .ligne-pa b')].map(x => +x.textContent));
  verifier(lignes.length === 5 && lignes.join() === [...e.points].sort((x, y) => y - x).join(), 'classement dans l’ordre des points : ' + lignes.join(', '));
  await capture(A, '7-fin');
  await appuyer(A, '^Rejouer$');
  e = await phase('nego', 1);
  verifier(e.points.length === 5 && e.nb_manches === 6, 'Rejouer relance une partie à cinq');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
