// Partie complète du Faussaire dans de vrais navigateurs (4 joueurs, puis un retardataire).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/faussaire_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. les réglages partent avec le lancement ; la carte du rôle a la même allure pour tous, et se cache seule ;
//   2. le téléphone du Faussaire ne reçoit jamais le mot avant la révélation ;
//   3. un trait se dessine au doigt, se voit en direct chez les autres, se recommence, se valide ; un appui n'est pas un trait ;
//   4. au vote, toucher un prénom fait ressortir ses traits ; pris, il se trompe de mot, et il boit ;
//   5. pas trouvé, il distribue ; pris et bon mot : tableau volé ;
//   6. un retardataire regarde puis joue ; une page rechargée au milieu de son trait le retrouve ;
//   7. résultat, puis « Rejouer » avec les mêmes réglages ;
//   8. l'objet de Grande Soirée « La loupe » ;
//   9. aucune erreur JavaScript.
const { chromium } = require('playwright');
const { equiper, fermerResultat, pagePubliee } = require('./outils_navigateur');
const fs = require('fs');
const path = require('path');

const PAGE = 'http://localhost:8765/faussaire-3d-jeu.html';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const attendre = ms => new Promise(r => setTimeout(r, ms));
async function etat(code) { return (await fetch(`${API}/test/etat/${code}`)).json(); }

async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) {
    const r = await test();
    if (r) return r;
    await attendre(100);
  }
  throw new Error('délai dépassé : ' + quoi);
}

(async () => {
  if (!await pagePubliee(PAGE)) { console.log('Page pas encore publiée : passé.'); return; }
  const nav = await chromium.launch(CAPTURES ? { args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] } : {});
  const erreurs = [], resultats = [];
  const verifier = (ok, quoi) => resultats.push([ok ? 'OK' : 'ÉCHEC', quoi]);
  const nouvelle = async () => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: CAPTURES ? 2 : 1 });
    await equiper(ctx);
    // Les connexions de la page, pour simuler un wifi qui saute.
    await ctx.addInitScript(() => {
      const Vrai = window.WebSocket;
      window.__liens = [];
      window.WebSocket = class extends Vrai { constructor(...a) { super(...a); window.__liens.push(this); } };
    });
    const p = await ctx.newPage();
    p.recus = [];              // tout ce que le serveur envoie à ce téléphone
    p.on('websocket', ws => ws.on('framereceived', f => p.recus.push(String(f.payload))));
    p.setDefaultTimeout(60000);
    p.on('pageerror', e => erreurs.push(e.message));
    return p;
  };
  // Le dessin n'est rallumé que le temps de la photo : cinq scènes à la fois étouffent la machine.
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.evaluate(() => { window.__dessiner = true; });
    await attendre(2500);
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png') });
    await p.evaluate(() => { window.__dessiner = false; });
  };
  // Le wifi saute : la page se reconnecte toute seule.
  const couper = async (p) => {
    const n = await p.evaluate(() => { const l = window.__liens; l.forEach(w => w.close()); return l.length; });
    await p.waitForFunction(k => window.__liens.length > k && window.__liens[window.__liens.length - 1].readyState === 1, n);
    await attendre(1000);
  };
  // Le temps que les deux dépôts soient en ligne : l'ancien site perd le trait.
  const reprend = /let repris/.test(await (await fetch(PAGE)).text());
  const texte = p => p.evaluate(() => document.getElementById('panneau').innerText);
  const lire = (p, motif, quoi) => attendreQue(async () => new RegExp(motif).test(await texte(p)), 30000, quoi || motif);
  // Les clics passent par la page : un clic Playwright attend que la scène soit immobile.
  const appuyer = async (p, motif) => {
    const trouver = (m) => [...document.querySelectorAll('#panneau button')].find(b => new RegExp(m).test(b.textContent) && !b.disabled);
    await p.waitForFunction(`(${trouver})(${JSON.stringify(motif)})`);
    await p.evaluate(`(${trouver})(${JSON.stringify(motif)}).click()`);
  };
  // Un trait à la souris sur la toile, en parts du cadre (0 à 1). lever : false garde le doigt posé.
  const tirer = async (p, points, lever = true) => {
    await p.waitForSelector('.toile-fa.active canvas');
    await p.evaluate(() => document.querySelector('.toile-fa.active').scrollIntoView({ block: 'nearest' }));
    const b = await p.locator('.toile-fa.active canvas').boundingBox();
    const ici = ([x, y]) => [b.x + b.width * x, b.y + b.height * y];
    await p.mouse.move(...ici(points[0]));
    await p.mouse.down();
    for (const q of points.slice(1)) await p.mouse.move(...ici(q), { steps: 8 });
    if (lever) await p.mouse.up();
  };
  // Combien de points colorés (pas le papier) sur la première toile du panneau.
  const encre = p => p.evaluate(() => {
    const c = document.querySelector('.toile-fa canvas');
    if (!c) return 0;
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let k = 0; k < d.length; k += 4) if (Math.min(d[k], d[k + 1], d[k + 2]) < 190) n++;
    return n;
  });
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
  const fa = async () => (await etat(code)).fa;
  const phase = (ph, manche) => attendreQue(async () => { const e = await etat(code); return e.phase === ph && e.fa.manche + 1 === manche && e.fa; }, 30000, ph + ' ' + manche);
  const voirRole = async (p) => { await appuyer(p, 'Touche pour voir ton rôle'); return p.evaluate(() => document.querySelector('.role-fa').innerText); };

  // Tous les traits d'un tableau, à partir du passage en cours.
  const FORMES = [[[0.35, 0.3], [0.38, 0.8], [0.62, 0.8], [0.65, 0.3]], [[0.65, 0.42], [0.78, 0.42], [0.76, 0.66], [0.63, 0.68]], [[0.34, 0.28], [0.4, 0.18], [0.5, 0.24], [0.6, 0.18], [0.66, 0.3]], [[0.15, 0.85], [0.5, 0.9], [0.85, 0.85]], [[0.45, 0.4], [0.46, 0.7]], [[0.55, 0.4], [0.54, 0.7]]];
  const toutDessiner = async (tous, manche) => {
    for (;;) {
      const e = await etat(code);
      if (e.phase !== 'dessin' || e.fa.manche + 1 !== manche) return;
      const k = e.fa.passage, p = tous[e.fa.ordre[k % e.fa.ordre.length]], d = Math.floor(k / FORMES.length) * 0.05;
      await tirer(p, FORMES[k % FORMES.length].map(([x, y]) => [x + d, y - d]));
      await appuyer(p, '^Valider$');
      await attendreQue(async () => { const f = await etat(code); return f.phase !== 'dessin' || f.fa.passage > k; }, 20000, 'trait ' + k);
    }
  };
  const voter = async (p, nom) => { await appuyer(p, '^' + nom); await appuyer(p, 'Voter pour ' + nom); };
  // Chacun accuse : cible(i) donne l'index visé.
  const tousVoter = (tous, qui, cible) => Promise.all(tous.map((p, i) => voter(p, qui[cible(i)])));
  const suite = (tous, motif) => Promise.all(tous.map(p => appuyer(p, motif)));

  // 1. Réglages et rôles.
  await appuyer(A, '^3$');
  await appuyer(A, '^Au bar$');
  await capture(A, '0-salon');
  await appuyer(A, 'Démarrer la partie');
  let e = await phase('annonce', 1);
  await Promise.all(pages.map(p => p.waitForSelector('.role-fa')));
  verifier(e.nb_manches === 3 && /Au bar/i.test(await texte(A)), '3 tableaux, dans le thème choisi');
  const f1 = e.faussaire, artistes = [0, 1, 2, 3].filter(i => i !== f1), mot = e.mot;
  const repos = await Promise.all(pages.map(p => p.evaluate(() => document.getElementById('panneau').innerHTML)));
  verifier(repos.every(r => r === repos[0]), 'au repos, le même écran pour les quatre : rien à lire par-dessus l’épaule');
  verifier(await A.evaluate(() => [...document.querySelectorAll('#panneau button')].find(b => /prêt/.test(b.textContent)).disabled), 'pas « prêt » avant d’avoir vu son rôle');
  await capture(A, '1-role-cache');
  const roles = await Promise.all(pages.map(voirRole));
  verifier(/Tu es le Faussaire/.test(roles[f1]) && artistes.every(i => roles[i].includes(mot)), 'trois lisent « ' + mot + ' », un lit qu’il est le Faussaire');
  await capture(pages[artistes[0]], '2-role-artiste'); await capture(pages[f1], '2-role-faussaire');
  await attendreQue(async () => /Touche pour voir/.test(await texte(pages[f1])), 12000, 'la carte se referme');
  verifier(true, 'la carte se referme toute seule');
  await suite(pages, 'je suis prêt');

  // 3. Le premier trait, avec tout ce qui peut arriver.
  e = await phase('dessin', 1);
  const un = pages[e.ordre[0]], autre = pages[e.ordre[1]];
  await tirer(un, [[0.5, 0.5]]);
  await attendre(300);
  verifier((await fa()).passage === 0 && !/Valider/.test(await texte(un)), 'un simple appui n’est pas un trait');
  await tirer(un, [[0.2, 0.2], [0.8, 0.3]], false);
  await attendreQue(async () => await encre(autre) > 150, 8000, 'le trait en direct');
  verifier((await fa()).passage === 0, 'les autres voient le trait pendant qu’il se fait');
  await un.mouse.up();
  await appuyer(un, 'Recommencer');
  await attendreQue(async () => await encre(autre) === 0, 8000, 'le trait effacé');
  verifier(await encre(un) === 0, 'Recommencer efface partout');
  await tirer(un, [[0.35, 0.3], [0.38, 0.8], [0.62, 0.8], [0.65, 0.3]]);
  await lire(un, 'Valider');
  if (reprend) {
    const avant = await encre(un);
    await couper(un);
    verifier(Math.abs(await encre(un) - avant) < avant * 0.1 && /Valider/.test(await texte(un)), 'son wifi saute : le trait pas encore validé revient');
  }
  await capture(un, '3-mon-trait');
  await appuyer(un, '^Valider$');
  await attendreQue(async () => (await fa()).passage === 1, 10000, 'le trait posé');
  // Le serveur a déjà posé le trait ; la page, elle, peut mettre un instant à l'apprendre.
  await attendreQue(() => un.evaluate(() => !document.querySelector('.toile-fa.active')), 8000, 'la main passe à l’écran');
  verifier((await fa()).traits.length === 1, 'un seul trait, puis la main passe');
  await toutDessiner(pages, 1);

  // 4. Le vote : le Faussaire est pris, et se trompe.
  e = await phase('vote', 1);
  verifier(e.traits.length === 12, 'à quatre, trois traits chacun');
  const V = pages[artistes[0]], plein = await encre(V);
  await appuyer(V, '^' + noms[f1]);
  verifier(await encre(V) < plein * 0.6, 'toucher un prénom fait ressortir ses traits seuls');
  await capture(V, '4-vote');
  const fuite = pages[f1].recus.some(t => t.toLowerCase().includes('"' + mot.toLowerCase() + '"'));
  verifier(!fuite, 'le téléphone du Faussaire n’a jamais reçu le mot');
  await appuyer(V, '^' + noms[f1]);                       // on le lâche, puis on vote comme les autres
  await tousVoter(pages, noms, i => (i === f1 ? artistes[0] : f1));
  e = await phase('devine', 1);
  await lire(pages[f1], 'Quel était le mot');
  await capture(pages[f1], '5-dernier-mot');
  const faux = e.propositions.find(m => m !== mot);
  verifier(e.propositions.length === 8 && await V.evaluate(() => !document.querySelector('.mots-fa button')), 'huit mots, que lui seul peut toucher');
  await appuyer(pages[f1], '^' + faux + '$');
  e = await phase('revelation', 1);
  await Promise.all(pages.map(p => lire(p, 'Tableau suivant')));
  verifier(e.points[f1] === 0 && artistes.every(i => e.points[i] === 2) && e.gorgees[f1] === 3, 'pris : 2 points par artiste, 3 gorgées pour lui');
  verifier((await texte(V)).includes(mot) && /Tu bois 3 gorgées/.test(await texte(pages[f1])), 'la révélation dit le mot et ce que chacun boit');
  await attendre(2500);
  await capture(V, '6-revelation');
  await suite(pages, 'Tableau suivant');

  // 5 et 6. Emma arrive pendant le deuxième tableau ; la table se trompe.
  e = await phase('annonce', 2);
  const E = await nouvelle(), tous = [...pages, E], cinq = [...noms, 'Emma'];
  await rejoindre(E, code, 'Emma');
  await lire(E, 'Tu joues dès le prochain tableau');
  verifier(!E.recus.some(t => t.includes('"' + e.mot + '"')), 'le retardataire regarde, sans connaître le mot');
  await Promise.all(pages.map(async p => { await voirRole(p); await appuyer(p, 'je suis prêt'); }));
  await phase('dessin', 2);
  await toutDessiner(pages, 2);
  e = await phase('vote', 2);
  const f2 = e.faussaire, innocent = [0, 1, 2, 3].find(i => i !== f2), autre2 = [0, 1, 2, 3].find(i => i !== f2 && i !== innocent);
  await tousVoter(pages, noms, i => (i === innocent ? autre2 : innocent));
  e = await phase('revelation', 2);
  await pages[f2].waitForSelector('.don-tuile');
  verifier(!/Tableau suivant/.test(await texte(pages[f2])), 'pas trouvé : il donne ses gorgées avant de passer à la suite');
  await capture(pages[f2], '7-distribuer');
  const avant = e.gorgees[innocent];
  await pages[f2].evaluate(n => { const t = [...document.querySelectorAll('.don-tuile')].find(x => x.textContent.includes(n)); t.click(); t.click(); }, noms[innocent]);
  await appuyer(pages[f2], '^Donner$');
  await attendreQue(async () => (await fa()).gorgees[innocent] === avant + 2, 10000, 'les gorgées données');
  verifier((await fa()).resultat.issue === 'echappe', 'il s’échappe, et distribue 2 gorgées');
  await suite(tous, 'Tableau suivant');

  // Troisième tableau, à cinq : page rechargée au milieu d'un trait, puis tableau volé.
  e = await phase('annonce', 3);
  verifier(e.ordre.length === 5, 'Emma joue le tableau suivant');
  await Promise.all(tous.map(async p => { await voirRole(p); await appuyer(p, 'je suis prêt'); }));
  e = await phase('dessin', 3);
  const R = tous[e.ordre[0]];
  await tirer(R, [[0.3, 0.3], [0.7, 0.7]]);
  await lire(R, 'Valider');
  await attendre(600);
  await R.goto(PAGE + '?salon=' + code);
  await lire(R, 'Valider', 'le trait après rechargement');
  verifier(await encre(R) > 150, 'page rechargée : son trait est toujours là');
  await toutDessiner(tous, 3);
  e = await phase('vote', 3);
  const f3 = e.faussaire;
  await tousVoter(tous, cinq, i => (i === f3 ? (f3 + 1) % 5 : f3));
  e = await phase('devine', 3);
  await appuyer(tous[f3], '^' + e.mot + '$');
  e = await phase('revelation', 3);
  verifier(e.resultat.issue === 'vole', 'pris mais bon mot : tableau volé');
  await suite(tous, 'Voir le résultat');

  // 7. Fin et Rejouer.
  await attendreQue(async () => (await etat(code)).phase === 'fin', 20000, 'fin');
  await fermerResultat(A);
  await lire(A, 'Bons votes', 'le classement');
  await capture(A, '8-fin');
  await appuyer(A, '^Rejouer$');
  e = await phase('annonce', 1);
  verifier(e.nb_manches === 3 && e.points.join() === '0,0,0,0,0', 'Rejouer relance une partie à cinq, avec les mêmes réglages');
  await Promise.all(tous.map(p => lire(p, 'Touche pour voir ton rôle')));
  for (const p of tous) await p.context().close();

  // 8. Grande Soirée : Admin01 et trois bots, « La loupe » pendant le dessin.
  const salle = (await (await fetch(API + '/creer-salon')).json()).code, S = await nouvelle();
  await S.context().addInitScript((c) => {
    localStorage.setItem('shield.nom', JSON.stringify('Admin01'));
    localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
  }, salle);
  await S.goto(PAGE + '?salon=' + salle);
  await attendreQue(async () => (await etat(salle)).joueurs?.length === 1, 20000, 'Admin01 dans le salon');
  for (let k = 0; k < 3; k++) await fetch(`${API}/salon/${salle}/bots/ajouter?par=Admin01`);
  const dire = msg => S.evaluate(m => Soiree.envoyerTable(m), msg).catch(() => {});
  await dire({ type: 'gs_creer', jeux: ['faussaire'] });
  await attendre(500);
  await dire({ type: 'gs_regler', nb_jeux: 4, programme: ['faussaire', 'faussaire', 'faussaire', 'faussaire'] });
  await attendreQue(async () => { if ((await etat(salle)).jeu === 'faussaire') return true; await dire({ type: 'gs_lancer' }); return false; }, 60000, 'la soirée lance Le Faussaire');
  await fetch(`${API}/test/gs_poche/${salle}/Admin01?objets=faussaire_loupe`);
  await S.waitForSelector('.role-fa');
  const pret = S.locator('#objets-jeu .onglet.pret');
  verifier(!await pret.count(), 'pas d’objet à jouer pendant qu’on lit son rôle');
  const role = await voirRole(S);
  await appuyer(S, 'je suis prêt');
  await attendreQue(async () => (await etat(salle)).phase === 'dessin', 40000, 'le dessin en Grande Soirée');
  await pret.waitFor();
  await pret.evaluate(b => b.click());
  await S.locator('#objets-jeu .fiche').waitFor();
  await attendre(450);
  await S.locator('#objets-jeu .liste button', { hasText: /^Utiliser$/ }).evaluate(b => b.click());
  await S.waitForSelector('.indice-fa');
  const dit = await S.evaluate(() => document.querySelector('.indice-fa').textContent), g = (await etat(salle)), menteur = g.joueurs[g.fa.faussaire];
  verifier(/Tu es le Faussaire/.test(role) ? dit.includes('« ' + g.fa.mot[0].toUpperCase()) : /n’est pas le Faussaire/.test(dit) && !dit.includes(menteur.nom || menteur), 'La loupe : ' + dit);
  await capture(S, '9-loupe');

  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  resultats.forEach(([r, q]) => console.log(r.padEnd(6), q));
  const echecs = resultats.filter(r => r[0] !== 'OK').length;
  console.log(echecs ? echecs + ' échec(s)' : 'OK');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
