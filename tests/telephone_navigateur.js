// Partie complète du Gribouillophone dans de vrais navigateurs (3 joueurs, téléphone en portrait).
//
// Prérequis :
//   - serveur d essai :  python tests/serveur_essai.py   (127.0.0.1:8000)
//   - pages du site servies sur http://localhost:8765 (dossier table-de-jeu)
// Usage : node tests/telephone_navigateur.js [dossier_captures]
//
// On vérifie :
//   1. réglages et lancement, l'hôte est celui qui lance ;
//   2. phrase, dessin AU DOIGT (événements tactiles du pointeur), description ;
//   3. chacun ne voit que la contribution précédente de son album ;
//   4. chacun fait défiler son album, les réactions désignent le meilleur moment, vote final ;
//   5. fin de partie avec le bilan des gorgées, un album revu en entier et enregistré en image ; aucune erreur JavaScript ;
//   6. une autre partie avec des coupures : le retour d'un joueur ne ferme pas le clavier des autres,
//      un dessin survit à une coupure, un envoi perdu dans la coupure rend la main.
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');   // gorgées d'origine : le niveau ne part pas
const fs = require('fs');
const path = require('path');

const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2] || '';
const attendre = ms => new Promise(r => setTimeout(r, ms));

async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) {
    const v = await test();
    if (v) return v;
    await attendre(200);
  }
  throw new Error('délai dépassé : ' + quoi);
}

// Une partie où la connexion lâche aux pires moments.
async function partieAvecCoupures(navigateur, erreurs) {
  const code = (await (await fetch(API + '/creer-salon')).json()).code;
  const pages = [];
  for (const nom of ['Lea', 'Max', 'Zoe']) {
    const ctx = await navigateur.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, hasTouch: true, isMobile: true });
    await equiper(ctx);
    await ctx.addInitScript(n => {
      localStorage.setItem('shield.nom', JSON.stringify(n));
      // window.perdreEnvois : les contributions partent dans le vide, comme sur un réseau qui lâche.
      const envoyer = WebSocket.prototype.send;
      WebSocket.prototype.send = function (x) {
        if (window.perdreEnvois && /td_contribuer/.test(x)) return;
        return envoyer.call(this, x);
      };
    }, nom);
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(nom + ' (coupures) : ' + e.message));
    await p.goto(SITE + 'telephone-jeu.html?salon=' + code);
    pages.push(p);
  }
  const [lea, max] = pages;
  const couperLea = () => fetch(`${API}/test/couper/${code}/Lea`);
  await lea.getByText('Zoe').first().waitFor({ timeout: 20000 });
  await lea.getByRole('button', { name: 'Flash' }).click();
  await lea.getByRole('button', { name: 'Lancer la partie' }).click();

  // Max recharge sa page pendant que Léa tape : elle continue sur sa lancée.
  const champ = lea.locator('#champ-texte');
  await champ.click();
  await lea.keyboard.type('un debut de phr');
  await max.reload();
  await max.locator('#champ-texte').waitFor();
  await attendre(500);
  await lea.keyboard.type('ase');
  if (await champ.inputValue() !== 'un debut de phrase') throw new Error('le retour de Max a fermé le clavier de Léa : « ' + await champ.inputValue() + ' »');
  for (const p of pages) {
    await p.locator('#champ-texte').fill('une phrase');
    await p.getByRole('button', { name: 'Valider' }).click();
  }

  // Un trait avant la coupure, un trait pendant : les deux restent après la reconnexion.
  const toile = lea.locator('canvas.toile');
  await toile.waitFor();
  await attendre(300);
  const trait = async x => {
    const boite = await toile.boundingBox();
    await lea.mouse.move(boite.x + x, boite.y + 40);
    await lea.mouse.down();
    await lea.mouse.move(boite.x + x + 40, boite.y + 90, { steps: 6 });
    await lea.mouse.up();
  };
  const encre = () => lea.evaluate(() => {
    const c = document.querySelector('canvas.toile');
    if (!c) return -1;
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let i = 0; i < d.length; i += 4) if (d[i] < 120) n++;
    return n;
  });
  await trait(40);
  const avant = await encre();
  await couperLea();
  await trait(200);
  await attendre(3500);
  const apres = await encre();
  if (avant <= 0 || apres <= avant) throw new Error(`dessin perdu dans la coupure (encre ${avant} puis ${apres})`);

  // La validation se perd : après la reconnexion, le dessin est toujours là et se revalide.
  const valider = lea.getByRole('button', { name: 'Valider mon dessin' });
  await lea.evaluate(() => { window.perdreEnvois = true; });
  await valider.click();
  await couperLea();
  await valider.waitFor({ timeout: 15000 });
  if (await encre() <= avant) throw new Error('dessin effacé après un envoi perdu');
  await lea.evaluate(() => { window.perdreEnvois = false; });
  await valider.click();
  await lea.getByText('En attente des autres').waitFor({ timeout: 10000 });
  console.log('OK : clavier, dessin et envoi survivent aux coupures');
}

(async () => {
  const navigateur = await chromium.launch();
  const erreurs = [];
  const NOMS = ['Lea', 'Max', 'Zoe'];
  const code = (await (await fetch(API + '/creer-salon')).json()).code;
  const pages = [];
  for (const nom of NOMS) {
    const ctx = await navigateur.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1, hasTouch: true, isMobile: true });
    await equiper(ctx);
    await ctx.addInitScript(n => { localStorage.setItem('shield.nom', JSON.stringify(n)); }, nom);
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(nom + ' : ' + e.message));
    p.on('console', m => { if (m.type() === 'error' && !/fonts|Failed to load resource/.test(m.text())) erreurs.push(nom + ' console : ' + m.text()); });
    await p.goto(SITE + 'telephone-jeu.html?salon=' + code);
    pages.push(p);
  }
  const capture = async (p, nom) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    await p.screenshot({ path: path.join(CAPTURES, nom + '.png'), fullPage: true });
  };
  const texte = p => p.locator('#vue').innerText();

  // 1. Salle d'attente : 3 joueurs, Léa lance en Flash.
  await attendreQue(async () => (await texte(pages[0])).includes('Zoe'), 20000, 'les trois joueurs dans la salle');
  await pages[0].getByRole('button', { name: 'Flash' }).click();
  await capture(pages[0], '1-salle');
  await pages[0].getByRole('button', { name: 'Lancer la partie' }).click();

  // 2. Phrase de départ.
  for (const [i, p] of pages.entries()) {
    await p.locator('#champ-texte').waitFor();
    await p.locator('#champ-texte').fill('phrase secrete de ' + NOMS[i]);
    if (i === 0) await capture(p, '2-phrase');
    await p.getByRole('button', { name: 'Valider' }).click();
  }

  // 3. Dessin : chacun dessine la phrase reçue (celle du joueur suivant).
  for (const [i, p] of pages.entries()) {
    await p.locator('canvas.toile').waitFor();
    const consigne = await p.locator('.consigne .phrase').innerText();
    const attendu = 'phrase secrete de ' + NOMS[(i + 1) % 3];
    if (consigne !== attendu) throw new Error(`${NOMS[i]} devait dessiner « ${attendu} », il a « ${consigne} »`);
    // Rien d'autre ne fuit : ni sa propre phrase, ni celle du troisième.
    const tout = await texte(p);
    for (const n of NOMS) if (n !== NOMS[(i + 1) % 3] && tout.includes('phrase secrete de ' + n)) throw new Error('fuite de la phrase de ' + n);
    const b = await p.locator('canvas.toile').boundingBox();
    // Tracé au doigt (pointeur tactile) puis à la souris, avec une autre couleur.
    const cdp = await p.context().newCDPSession(p);
    const pts = [[0.2, 0.3], [0.35, 0.5], [0.5, 0.35], [0.7, 0.6], [0.8, 0.4]].map(([x, y]) => ({ x: b.x + x * b.width, y: b.y + y * b.height }));
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [pts[0]] });
    for (const q of pts.slice(1)) await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [q] });
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await p.locator('.pastille').nth(1 + i).click();
    await p.mouse.move(b.x + b.width * 0.2, b.y + b.height * 0.8);
    await p.mouse.down();
    for (let k = 1; k <= 10; k++) await p.mouse.move(b.x + b.width * (0.2 + k * 0.06), b.y + b.height * (0.8 - (k % 2) * 0.1));
    await p.mouse.up();
    if (i === 0) await capture(p, '3-dessin');
    await p.getByRole('button', { name: 'Valider mon dessin' }).click();
  }
  await attendreQue(async () => (await texte(pages[2])).includes('Décris ce dessin'), 15000, 'étape d’écriture');
  const st = await (await fetch(`${API}/test/etat/${code}`)).json();
  const etatServeur = st.td;
  const traits = etatServeur.albums.map(a => a[1] && a[1].contenu.length);
  if (!traits.every(n => n >= 2)) throw new Error('les dessins n’ont pas été reçus en entier : ' + JSON.stringify(traits));

  // 4. Écriture : chacun décrit le dessin reçu.
  for (const [i, p] of pages.entries()) {
    await p.locator('#champ-texte').waitFor();
    const tout = await texte(p);
    if (tout.includes('phrase secrete')) throw new Error('à l’écriture, ' + NOMS[i] + ' voit une phrase d’origine');
    if (i === 0) await capture(p, '4-ecriture');
    await p.locator('#champ-texte').fill('description de ' + NOMS[i]);
    await p.getByRole('button', { name: 'Valider' }).click();
  }

  // 5. Révélation : seul l'hôte (Léa) la lance, puis chacun fait défiler son album.
  const nouveau = await pages[0].evaluate(() => /garderAlbum/.test(document.documentElement.innerHTML));   // site d'avant : l'hôte fait tout
  await attendreQue(async () => (await texte(pages[0])).includes('Lancer la révélation'), 15000, 'albums prêts');
  if ((await texte(pages[1])).includes('Lancer la révélation')) throw new Error('Max a les commandes de l’hôte');
  await pages[0].getByRole('button', { name: 'Lancer la révélation' }).click();
  for (let album = 0; album < 3; album++) {
    for (let k = 0; k < 3; k++) {
      const lecteur = nouveau ? pages[album] : pages[0];
      await attendreQue(async () => (await lecteur.locator('.contribution').count()) === k + 1, 10000, `album ${album} contribution ${k}`);
      if (nouveau && album === 1 && (await pages[2].getByRole('button', { name: /^(Suivant|Fin de l’album)$/ }).count())) throw new Error('Zoe peut faire défiler l’album de Max');
      if (album === 0 && k === 1) {
        await pages[1].getByRole('button', { name: 'Réagir 😂' }).click();
        await attendre(1600);
        await capture(pages[1], '5-revelation');
      }
      await lecteur.getByRole('button', { name: /^(Suivant|Passer au vote|Fin de l’album)$/ }).click();
    }
    await attendreQue(async () => /Album suivant|Vote final/.test(await texte(pages[0])), 10000, 'résultat de l’album');
    if (album === 0) {
      // Seule réaction : celle de Max, au dessin de Zoé (contribution 1).
      const r = await pages[0].evaluate(() => window.gribouilleEssai.etat().resultat);
      if (JSON.stringify(r.gagnants) !== '[1]' || r.votes['1'] !== 1) throw new Error('la réaction de Max ne compte pas : ' + JSON.stringify(r));
    }
    if (album === 0) await capture(pages[0], '6-resultat');
    await pages[0].getByRole('button', { name: /Album suivant|Vote final/ }).click();
  }

  // 6. Vote final puis fin.
  for (const p of pages) {
    await attendreQue(async () => (await p.locator('.galerie .contribution.votable').count()) > 0, 10000, 'vote final');
    await p.locator('.galerie .contribution.votable').first().click();
  }
  await attendreQue(async () => (await texte(pages[1])).includes('Fin de la partie'), 10000, 'fin de partie');
  await attendre(400);
  await capture(pages[1], '7-fin');
  const fin = await texte(pages[1]);
  if (!fin.includes('Gorgées de la partie') || !fin.includes('Meilleur moment')) throw new Error('bilan incomplet');

  if (nouveau) {
    // Un album se revoit en entier et s'enregistre en image.
    const album = pages[1].locator('details.souvenir').first();
    await album.locator('summary').click();
    await attendreQue(async () => (await album.locator('.contribution').count()) === 3, 10000, 'album revu en entier');
    await pages[1].evaluate(() => { Object.defineProperty(navigator, 'canShare', { value: undefined }); });
    const [fichier] = await Promise.all([pages[1].waitForEvent('download', { timeout: 15000 }), album.getByRole('button', { name: /Enregistrer en image/ }).click()]);
    const chemin = await fichier.path();
    if (fs.statSync(chemin).size < 20000) throw new Error('image de l’album vide');
    if (CAPTURES) fs.copyFileSync(chemin, path.join(CAPTURES, '8-album.jpg'));
    await capture(pages[1], '9-album-ouvert');
  }

  await partieAvecCoupures(navigateur, erreurs);
  if (erreurs.length) throw new Error('erreurs JavaScript :\n' + erreurs.join('\n'));
  console.log('OK : partie complète à 3 joueurs');
  await navigateur.close();
})().catch(async e => { console.error('ÉCHEC :', e.message); process.exit(1); });
