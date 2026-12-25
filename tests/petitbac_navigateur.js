// Partie complète du Petit Bac du comptoir dans de vrais navigateurs (3 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/petitbac_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. le nombre de lettres part avec le lancement ; la lettre reste secrète tant qu'elle n'est pas tombée ;
//   2. chaque case dit si la lettre est bonne ; les autres ne voient que le nombre de cases remplies ;
//   3. la frappe survit à un message, à une page rechargée, et la dernière part avant le ramassage ;
//   4. clavier de téléphone ouvert : la feuille se pose au-dessus et la case reste visible ;
//   5. « Bac ! », feuilles dévoilées (du texte, jamais du HTML), contestation, vote, gorgées à distribuer ;
//   6. un retardataire entre ; la partie va au bout ; « Rejouer » relance avec le même réglage ;
//   7. en Grande Soirée : la lettre de secours et l'arrêt du jeu par la soirée ;
//   8. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const PAGE = SITE + 'petitbac-3d-jeu.html';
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
  const nouvelle = async (clavier) => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    await equiper(ctx, { dessiner: !!CAPTURES });
    // Un clavier de téléphone couvre la page sans la réduire : seul visualViewport le dit.
    if (clavier) {
      await ctx.addInitScript(() => {
        const v = Object.assign(new EventTarget(), { height: innerHeight, width: innerWidth, offsetTop: 0, offsetLeft: 0, scale: 1 });
        Object.defineProperty(window, 'visualViewport', { value: v });
        window.__clavier = (h) => { v.height = 844 - h; v.dispatchEvent(new Event('resize')); };
      });
    }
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
  const lire = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').innerText), motif);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const toucher = async (p, motif, ou = '#panneau button') => {
    const chercher = ([m, s]) => [...document.querySelectorAll(s)].find(b => new RegExp(m).test(b.textContent) && !b.disabled);
    await p.waitForFunction(chercher, [motif, ou]);
    await p.evaluate(([m, s]) => [...document.querySelectorAll(s)].find(b => new RegExp(m).test(b.textContent) && !b.disabled).click(), [motif, ou]);
  };
  const rejoindre = async (p, code, nom) => {
    await p.goto(PAGE + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().click();
  };
  const remplir = async (p, mots) => {
    await p.waitForSelector('#feuille-pb');
    for (let k = 0; k < mots.length; k++) if (mots[k] !== null) await p.locator('.case-pb input').nth(k).fill(mots[k]);
  };
  const classes = p => p.evaluate(() => [...document.querySelectorAll('.case-pb')].map(c => (c.classList.contains('bonne') ? 'bonne' : c.classList.contains('fausse') ? 'fausse' : '')));

  const noms = ['Alice', 'Bruno', 'Chloe'];
  const pages = await Promise.all([nouvelle(), nouvelle(), nouvelle(true)]);
  const [A, B, C] = pages;
  await A.goto(PAGE);
  await A.fill('#pseudo', noms[0]);
  await A.locator('button', { hasText: 'Créer un salon' }).first().click();
  await A.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
  const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
  for (let k = 1; k < 3; k++) {
    await rejoindre(pages[k], code, noms[k]);
    await attendreQue(async () => (await etat(code)).joueurs?.length === k + 1, 20000, noms[k] + ' dans le salon');
  }
  const pb = async () => (await etat(code)).pb;
  const phase = (ph) => attendreQue(async () => { const e = await etat(code); return e.phase === ph && e.pb; }, 20000, ph);
  const sonner = () => fetch(`${API}/test/pb_sonner/${code}`);

  // 1. Le réglage, puis la lettre secrète.
  await toucher(A, '^4$');
  await toucher(A, 'Démarrer la partie');
  let e = await phase('lettre');
  verifier(e.nb_manches === 4, '4 lettres demandées');
  await lire(B, 'la lettre arrive');
  verifier(!await B.evaluate(() => document.getElementById('lettre-pb')), 'les catégories d’abord, sans la lettre');
  await capture(B, '1-lettre');
  await sonner();
  e = await phase('ecriture');
  const L = e.tirage[0].lettre, autre = L === 'Z' ? 'A' : 'Z';

  // 2. Les cases disent si la lettre est bonne ; les autres ne voient qu'un compte.
  await remplir(A, ['un ' + L.toLowerCase() + 'abax', L + 'ibou', autre + 'ourit', '', '']);
  verifier((await classes(A)).join() === 'bonne,bonne,fausse,,', 'bonne lettre malgré l’article, mauvaise lettre signalée : ' + (await classes(A)).join());
  await B.waitForFunction(() => /Alice.*3\/5/.test(document.getElementById('joueurs').textContent));
  verifier(!(await B.content()).includes('ourit'), 'personne ne lit la feuille des autres');

  // 3. La frappe survit à un message puis à une page rechargée.
  await remplir(B, [L + 'abax', L + 'ortue']);
  await B.locator('.case-pb input').nth(2).focus();
  await B.keyboard.type(L + 'en');
  await remplir(A, [null, null, null, L + 'ol']);
  await B.waitForFunction(() => /Alice.*4\/5/.test(document.getElementById('joueurs').textContent));
  await B.keyboard.type('du');
  verifier(await B.evaluate(() => document.activeElement.value) === L + 'endu', 'un message de la table ne coupe pas la frappe');
  await attendreQue(async () => ((await pb()).reponses['1'] || [])[2] === L + 'endu', 10000, 'la feuille de Bruno au serveur');
  await B.reload();
  await B.waitForFunction(m => { const c = document.querySelectorAll('.case-pb input')[2]; return c && c.value === m; }, L + 'endu');
  verifier(true, 'page rechargée : la feuille revient');

  // 4. Le clavier ouvert.
  await remplir(C, [null, null, null, null, L + '<b>gras</b>']);
  await C.locator('.case-pb input').nth(4).focus();
  await C.evaluate(() => window.__clavier(336));
  await C.waitForFunction(() => document.getElementById('panneau').classList.contains('clavier'));
  await attendre(400);
  const place = await C.evaluate(() => { const r = document.getElementById('panneau').getBoundingClientRect(), i = document.activeElement.getBoundingClientRect(); return [r.top, r.bottom, i.top, i.bottom].map(Math.round); });
  verifier(place[0] >= 0 && place[1] <= 509 && place[2] >= place[0] && place[3] <= 509, 'clavier ouvert : feuille au-dessus, case visible (' + place.join(', ') + ')');
  await capture(C, '2-clavier');
  await C.evaluate(() => { document.activeElement.blur(); window.__clavier(0); });

  // 5. Bac !
  await remplir(A, [null, null, L + 'ourit', null, L + 'azimut']);
  await toucher(A, 'Bac !');
  await attendreQue(async () => (await pb()).bac === 0, 10000, 'Bac d’Alice');
  await A.waitForFunction(() => /Feuille rendue/.test(document.getElementById('panneau').textContent) && document.querySelector('.case-pb input').disabled);
  await B.waitForFunction(() => /^(\d|10|11|12)$/.test(document.getElementById('chrono-pb').textContent));
  verifier(true, '« Bac ! » : feuille rendue, dix secondes aux autres');
  // La dernière frappe, juste avant la sonnerie.
  await B.waitForFunction(() => +document.getElementById('chrono-pb').textContent <= 1);
  await B.locator('.case-pb input').nth(3).fill(L + 'ernier');
  e = await phase('controle');
  verifier(e.groupes.some(g => g.texte === L + 'ernier'), 'la dernière frappe est ramassée');
  const commun = e.groupes.find(g => g.categorie === 0);
  verifier(commun.joueurs.length === 2, 'un article ne rend pas la réponse différente');
  await lire(A, 'douteuse');
  verifier(await A.evaluate(() => !document.querySelector('#panneau .rep-pb b b')) && (await texte(A)).includes('<b>gras</b>'), 'une réponse s’affiche en texte, jamais en HTML');
  await capture(B, '3-controle');
  // Bruno conteste une réponse d'Alice, Alice une de Bruno ; les deux seront jugées.
  await toucher(B, L + 'ibou', '#panneau [data-groupe]');
  await toucher(A, L + 'ortue', '#panneau [data-groupe]');
  await attendreQue(async () => (await pb()).groupes.filter(g => g.conteste_par.length).length === 2, 10000, 'deux contestations');
  for (const p of pages) await toucher(p, 'C’est tout|Rien à redire');
  await phase('vote');
  await lire(A, 'Défends-la');
  await lire(C, 'La table juge');
  await capture(C, '4-vote');
  // Chloé garde la réponse d'Alice et refuse celle de Bruno.
  const [gA, gB] = [L + 'ibou', L + 'ortue'].map(t => e.groupes.find(g => g.texte === t).id);
  const voter = (p, g, t) => p.evaluate(([g, t]) => [...document.querySelectorAll(`#panneau button[data-groupe="${g}"]`)].find(b => b.textContent === t).click(), [g, t]);
  await voter(C, gA, 'Ça passe');
  await C.waitForFunction(g => document.querySelector(`#panneau button[data-groupe="${g}"].choisi`), gA);
  await voter(C, gB, 'Refusée');
  e = await phase('resultat');
  verifier(e.groupes[gA].valable && !e.groupes[gB].valable, 'à égalité on garde, à la majorité on refuse');
  await lire(B, 'refusée : 1 gorgée');
  await lire(B, 'gardée par la table : 1 gorgée');
  verifier(true, 'Bruno boit pour sa réponse refusée et pour sa fausse alerte');
  await capture(B, '5-resultat');
  // Alice a crié « Bac ! » avec cinq réponses valables : deux gorgées à donner.
  const avant = e.gorgees[2];
  await toucher(A, 'Chloe', '#panneau .don-tuile');
  await toucher(A, 'Chloe', '#panneau .don-tuile');
  await toucher(A, '^Donner$');
  await attendreQue(async () => (await pb()).gorgees[2] === avant + 2, 10000, 'gorgées données');
  await lire(C, 'Alice a distribué');
  verifier(true, 'deux gorgées distribuées, Chloé les voit');

  // 6. Un retardataire, la fin, et Rejouer.
  const D = await nouvelle();
  await rejoindre(D, code, 'David');
  await attendreQue(async () => (await pb()).points.length === 4, 20000, 'David à la table');
  const tous = [...pages, D];
  for (const p of pages) await toucher(p, 'Lettre suivante');     // on n'attend pas celui qui vient d'arriver
  await phase('lettre');
  await sonner();
  e = await phase('ecriture');
  const L2 = e.tirage[1].lettre;
  await remplir(D, [L2 + 'avid']);
  await attendreQue(async () => ((await pb()).reponses['3'] || [])[0] === L2 + 'avid', 10000, 'la feuille de David');
  verifier(L2 !== L, 'une autre lettre, et le retardataire écrit');
  await attendreQue(async () => { if ((await etat(code)).phase === 'fin') return true; await sonner(); return false; }, 60000, 'la fin');
  await Promise.all(tous.map(p => p.waitForFunction(() => /Rejouer/.test(document.getElementById('panneau').textContent))));
  await fermerResultat(A);
  await capture(A, '6-fin');
  verifier(/gagne|Égalité/.test(await texte(A)), 'le classement final');
  await toucher(A, '^Rejouer$');
  e = await phase('lettre');
  verifier((await etat(code)).pb.points.every(x => x === 0), 'Rejouer repart de zéro');
  await attendreQue(async () => /Lettre 1 sur 4/.test(await texte(C)), 10000, 'Rejouer garde les 4 lettres');

  // 7. En Grande Soirée : la lettre de secours, connue de son joueur seul, et le classement quand la soirée arrête le jeu.
  if ((await fetch(SITE + 'commun/objets-jeu.js', { method: 'HEAD' })).status !== 404) {
    for (const p of tous) await p.goto('about:blank');
    const dire = (p, msg) => p.evaluate(m => Soiree.envoyerTable(m), msg);
    const S = await Promise.all([nouvelle(), nouvelle(), nouvelle()]), [X, Y, Z] = S;
    await X.goto(PAGE);
    await X.fill('#pseudo', noms[0]);
    await X.locator('button', { hasText: 'Créer un salon' }).first().click();
    await X.waitForFunction(() => { try { return /^[A-Z]{4}$/.test(JSON.parse(localStorage.getItem('shield.soiree')).table); } catch (e) { return false; } });
    const salle = await X.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
    for (let k = 1; k < 3; k++) await rejoindre(S[k], salle, noms[k]);
    await attendreQue(async () => (await etat(salle)).joueurs?.length === 3, 20000, 'trois joueurs pour la soirée');
    await dire(X, { type: 'gs_creer', jeux: ['petitbac', 'justepinte', 'quidenous', 'buckshot'] });
    await attendre(500);
    await dire(X, { type: 'gs_regler', nb_jeux: 4, programme: ['petitbac', 'justepinte', 'quidenous', 'buckshot'] });
    await attendreQue(async () => {
      if ((await etat(salle)).jeu === 'petitbac') return true;
      await dire(X, { type: 'gs_lancer' }).catch(() => {});
      for (const p of S) await dire(p, { type: 'gs_pret', oui: true }).catch(() => {});
      return false;
    }, 60000, 'la soirée lance le Petit Bac');
    await fetch(`${API}/test/gs_poche/${salle}/Bruno?objets=petitbac_secours`);
    await attendreQue(async () => {
      if ((await etat(salle)).phase === 'ecriture') return true;
      await fetch(`${API}/test/pb_sonner/${salle}`);
      return false;
    }, 20000, 'la lettre de la soirée');
    const bouton = Y.locator('#objets-jeu .onglet.pret');
    await bouton.waitFor();
    await bouton.evaluate(b => b.click());
    await attendre(450);
    await capture(Y, '7-objet');
    await Y.locator('#objets-jeu .liste button', { hasText: /^Utiliser$/ }).evaluate(b => b.click());
    await Y.waitForFunction(() => / \/ /.test((document.getElementById('lettre-pb') || {}).textContent || ''));
    const secours = (await etat(salle)).pb.secours['1'];
    await remplir(Y, [secours + 'abricot']);
    verifier((await classes(Y))[0] === 'bonne', 'lettre de secours : une deuxième lettre compte');
    verifier(!/ \/ /.test(await Z.evaluate(() => document.getElementById('lettre-pb').textContent)), 'les autres ne voient pas la lettre de secours');
    await fetch(`${API}/test/gs_finir/${salle}`);
    await attendreQue(async () => {
      await fetch(`${API}/test/pb_sonner/${salle}`);
      return S[0].evaluate(() => document.documentElement.classList.contains('gs-ouverte'));
    }, 40000, 'le podium du Petit Bac');
    verifier(true, 'la soirée arrête le jeu et montre le podium');
  }

  verifier(erreurs.length === 0, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(r => console.log(...r));
  process.exit(resultats.some(r => r[0] === 'ÉCHEC') ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e.message); process.exit(1); });
