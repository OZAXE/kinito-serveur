// L'album de la soirée (album.html) : il apparaît sur l'accueil dès qu'une partie est finie, s'ouvre par
// son lien chez quelqu'un qui n'était pas là, se retrouve le lendemain, et attend un serveur endormi.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/album_navigateur.js [dossier_captures]
const { chromium } = require('playwright');
const { equiper, pagePubliee } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2];
const NOMS = ['Enzo', 'Maximilien-Jean', 'Léa', 'Zoé', 'Tom'];
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }

(async () => {
  if (!await pagePubliee(SITE + 'album.html')) { console.log("Site sans l'album : test passé."); return; }
  const { code } = await (await fetch(API + '/creer-salon')).json();
  const nav = await chromium.launch();
  const erreurs = [];
  const telephone = async (largeur, soiree) => {
    const ctx = await nav.newContext({ viewport: { width: largeur, height: 740 }, deviceScaleFactor: CAPTURES ? 2 : 1, permissions: ['clipboard-read', 'clipboard-write'] });
    await equiper(ctx);
    if (soiree) {
      await ctx.addInitScript((c) => {
        if (localStorage.getItem('init')) return;
        localStorage.setItem('init', '1');
        localStorage.setItem('shield.nom', '"Enzo"');
        localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
      }, soiree);
    }
    const p = await ctx.newPage();
    p.on('pageerror', (e) => erreurs.push(e.message));
    return p;
  };
  const photo = async (p, nom) => { if (CAPTURES) await p.screenshot({ path: CAPTURES + '/' + nom + '.png', fullPage: true }); };
  const visible = (p, sel, delai = 20000) => p.waitForSelector(sel, { timeout: delai }).then(() => true, () => false);
  const lire = (p, motif, delai = 20000) => p.waitForFunction((m) => new RegExp(m).test(document.body.innerText), motif, { timeout: delai }).then(() => true, () => false);

  console.log("== l'accueil");
  const enzo = await telephone(360, code);
  await enzo.goto(SITE + 'index.html');
  await enzo.waitForTimeout(1500);
  verifier(await enzo.isHidden('#album-accueil'), "pas encore de partie finie : pas d'album");
  const { id } = await (await fetch(API + '/test/album/' + code + '?noms=' + encodeURIComponent(NOMS.join(',')))).json();
  verifier(await visible(enzo, '#album-accueil', 40000), "une partie finie : l'album arrive tout seul");
  await photo(enzo, '1-accueil');
  await enzo.click('#album-lien');
  verifier(await visible(enzo, '#podium') && enzo.url().endsWith('album.html?a=' + id), "l'album s'ouvre depuis l'accueil");

  console.log('== le lien, chez un pote qui n\'était pas là');
  const pote = await telephone(320);
  await pote.goto(SITE + 'album.html?a=' + id);
  for (const [sel, quoi] of [['#podium', 'le podium'], ['#buveurs', 'le plus gros buveur'], ['#trahisons', 'la pire trahison'], ['#dessins', 'les dessins'], ['#parties', 'les parties']]) {
    verifier(await visible(pote, sel), quoi);
  }
  const donnees = await (await fetch(API + '/album/' + id)).json();
  verifier((await pote.innerText('#buveurs')).includes(donnees.buveurs[0].nom), 'le bon buveur : ' + donnees.buveurs[0].nom);
  const encres = await pote.$$eval('#dessins canvas', (l) => l.map((c) => {
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let i = 0; i < d.length; i += 4) if (d[i] < 235 || d[i + 1] < 235 || d[i + 2] < 230) n++;
    return n;
  }));
  verifier(encres.length === donnees.dessins.length && encres.every((n) => n > 300), 'chaque dessin est tracé (' + encres.join(', ') + ' points)');
  verifier(!(await pote.content()).includes(code), "le code de la soirée n'est pas dans la page");
  const deborde = (p) => p.evaluate(() => [...document.querySelectorAll('.page *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > innerWidth + 0.5; }).map((e) => e.className || e.tagName));
  verifier(!(await deborde(pote)).length, 'rien ne dépasse à 320 px ' + (await deborde(pote)).join(' '));
  await photo(pote, '2-album');
  await pote.evaluate(() => { Object.defineProperty(navigator, 'share', { value: undefined, configurable: true }); });
  await pote.getByRole('button', { name: 'Envoyer l’album' }).click();
  verifier(await lire(pote, 'Lien copié', 5000) && (await pote.evaluate(() => navigator.clipboard.readText())).endsWith('album.html?a=' + id), "le bouton d'envoi donne le lien");

  console.log('== le lendemain');
  await enzo.evaluate(() => {
    localStorage.removeItem('shield.soiree');
    const l = JSON.parse(localStorage.getItem('shield.albums'));
    l[0].vu -= 20 * 3600 * 1000;
    l.push({ id: 'a'.repeat(24), vu: Date.now() - 9 * 24 * 3600 * 1000 });
    localStorage.setItem('shield.albums', JSON.stringify(l));
  });
  await enzo.goto(SITE + 'index.html');
  verifier(await visible(enzo, '#album-accueil') && /La soirée du/.test(await enzo.innerText('#album-texte')) && await enzo.isVisible('#album-anciens a'), "sans soirée en cours, l'accueil propose l'album d'hier et le précédent");
  await photo(enzo, '3-lendemain');

  let lectures = 0;
  await pote.route('**/album/' + id, (r) => (++lectures === 1 ? r.fulfill({ json: { existe: false, attente: true }, headers: { 'access-control-allow-origin': '*' } }) : r.continue()));
  await pote.reload();
  verifier(await visible(pote, '#podium') && lectures === 2, 'base endormie : la page réessaie toute seule');
  await pote.goto(SITE + 'album.html?a=' + 'b'.repeat(24));
  verifier(await lire(pote, 'n’existe pas'), 'album inconnu : la page le dit');
  await pote.goto(SITE + 'album.html');
  verifier(await lire(pote, 'ne mène à aucun album'), 'lien coupé : la page le dit');
  verifier(!erreurs.length, 'aucune erreur dans les pages' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  console.log(echecs ? echecs + ' échec(s).' : 'Tout est bon.');
  process.exit(echecs ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
