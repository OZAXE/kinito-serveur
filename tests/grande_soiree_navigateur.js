// Une Grande Soirée entière sur trois téléphones, depuis l'accueil : préparer, miser, jouer quatre jeux que
// l'hôte écourte, podiums, défi, étoile, téléphone rechargé en route, couronnement.
// Prérequis : serveur d'essai (GS_ARRET_MAX=3 GS_FIN_JEU=2 GS_PODIUM=60 GS_VOLS=60 python tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/grande_soiree_navigateur.js [dossier de captures]
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const DOSSIER = process.argv[2];
const attendre = ms => new Promise(r => setTimeout(r, ms));
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }
async function attendreQue(test, delai = 30000) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* page en train de changer */ } await attendre(150); }
  return null;
}
// Tout se lit et se touche dans le calque (shadow root), jamais dans la page du jeu.
const texte = p => p.evaluate(() => { const h = document.getElementById('grande-soiree'); return h ? h.shadowRoot.querySelector('.fond').innerText : ''; });
const voit = (p, motif, delai) => attendreQue(async () => new RegExp(motif, 'i').test(await texte(p)), delai);
const toucher = (p, motif, delai) => attendreQue(() => p.evaluate(m => {
  const h = document.getElementById('grande-soiree');
  if (!h) return false;
  // La feuille ouverte passe devant le reste ; elle ignore les appuis de son premier tiers de seconde.
  const zone = h.shadowRoot.querySelector('.choix') || h.shadowRoot;
  const b = [...zone.querySelectorAll('button')].find(x => !x.disabled && new RegExp(m, 'i').test((x.getAttribute('aria-label') || '') + ' ' + x.innerText));
  if (b) b.click();
  return !!b;
}, motif), delai);

(async () => {
  // Le temps que les deux dépôts soient en ligne : l'ancien site n'a pas ces écrans.
  if (!/recevoirGrandeSoiree/.test(await (await fetch(SITE + 'commun/soiree.js')).text())) {
    console.log('Site sans « Grande Soirée » : rien à vérifier.');
    return;
  }
  const nav = await chromium.launch();
  const erreurs = [];
  const page = async nom => {
    const ctx = await nav.newContext({ viewport: { width: 360, height: 640 }, isMobile: true, hasTouch: true });
    await equiper(ctx);
    await ctx.addInitScript(n => localStorage.setItem('shield.nom', JSON.stringify(n)), nom);
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(nom + ' : ' + e.message));
    return p;
  };
  const photo = async (p, nom) => { if (DOSSIER) await p.screenshot({ path: DOSSIER + '/' + nom + '.png' }); };
  const [enzo, lea, tom] = await Promise.all(['Enzo', 'Léa', 'Tom'].map(page));
  const tous = [enzo, lea, tom];

  console.log('--- Depuis l\'accueil ---');
  await enzo.goto(SITE + 'index.html');
  await enzo.click('#soiree-contenu button');
  await enzo.click('#gs-bouton', { timeout: 30000 });
  verifier(!!await voit(enzo, 'Combien de jeux'), 'l\'hôte arrive sur les réglages');
  const code = await enzo.evaluate(() => Soiree.actuelle().code);
  for (const p of [lea, tom]) {
    await p.goto(SITE + 'index.html?soiree=' + code);
    await p.click('#gs-bouton', { timeout: 30000 });
  }
  verifier(!!await voit(enzo, '3 joueurs'), 'les deux autres sont à la table');
  verifier(!!await voit(lea, 'Enzo règle la soirée'), 'un invité voit qui règle la soirée');
  await toucher(enzo, '^ *4 jeux');
  verifier(!!await attendreQue(() => lea.evaluate(() => document.getElementById('grande-soiree').shadowRoot.querySelectorAll('.programme li').length === 4)), 'quatre jeux : le programme suit, chez l\'invité aussi');
  await photo(enzo, '1-reglages');
  await toucher(enzo, 'parti');

  const poche = (c, nom, champs) => fetch('http://127.0.0.1:8000/test/gs_poche/' + c + '/' + encodeURIComponent(nom) + '?' + new URLSearchParams(champs));
  // L'annonce passe quelques secondes en bandeau, hors de l'écran lu par voit().
  const annonce = motif => attendreQue(() => lea.evaluate(m => new RegExp(m, 'i').test([...document.getElementById('grande-soiree').shadowRoot.children]
    .filter(x => x.tagName !== 'STYLE').map(x => x.innerText).join(' ')), motif), 8000);

  let choixVu = false;
  for (let jeu = 1; jeu <= 4; jeu++) {
    console.log('--- Jeu ' + jeu + ' ---');
    // Selon les places du jeu, l'un des trois peut avoir de quoi voler : il passe, sinon on attendrait la fin des vols.
    // À certaines pauses, le prochain jeu se choisit ensuite entre trois : ceux qui peuvent choisir prennent le deuxième.
    await Promise.all(tous.map(p => attendreQue(async () => {
      const t = await texte(p);
      if (/Je ne vole pas/.test(t)) await toucher(p, 'Je ne vole pas', 500);
      if (/changer d.avis jusqu.à la fin|Ton choix est définitif|choisit le prochain jeu/.test(t)) {
        const choix = await p.evaluate(() => {
          const b = [...document.getElementById('grande-soiree').shadowRoot.querySelectorAll('.coups button')];
          if (b[1] && !b[1].disabled && b[1].getAttribute('aria-pressed') !== 'true') b[1].click();
          return b.length;
        });
        if (choix === 3 && p === lea) await photo(lea, '7-choix-' + jeu);
        if (choix === 3) choixVu = true;
      }
      return new RegExp('Jeu ' + jeu + ' sur 4').test(t);
    }, 60000)));
    verifier((await Promise.all(tous.map(p => voit(p, 'Jeu ' + jeu + ' sur 4', 40000)))).every(Boolean), 'la pause s\'ouvre chez les trois');
    const obligatoire = await enzo.evaluate(() => document.getElementById('grande-soiree').shadowRoot.querySelectorAll('.paris button').length);
    if (obligatoire) {
      await enzo.evaluate(() => document.getElementById('grande-soiree').shadowRoot.querySelector('.paris button').click());
      await toucher(enzo, '^ *Miser \\d');
      verifier(!!await voit(enzo, 'Ta mise reste secrète'), 'la mise est posée');
      verifier(!/pièces? sur «/.test(await texte(lea)), '  et personne d\'autre ne la voit');
    }
    if (jeu === 1) {
      await toucher(lea, 'Défi');
      await attendre(400);
      await toucher(lea, 'Enzo');
      verifier(!!await voit(enzo, 'Léa te défie'), 'Léa défie Enzo');
      await photo(enzo, '2-pause');
    }
    if (jeu === 2) {
      await tom.reload();
      verifier(!!await voit(tom, 'Jeu 2 sur 4'), 'un téléphone rechargé retrouve la pause');
    }
    if (jeu === 3) {
      await toucher(enzo, '^ *Étoile');
      await attendre(450);
      verifier(!/Voler celle/.test(await texte(enzo)), 'une fois les mises ouvertes, plus aucun vol');
      await toucher(enzo, 'Acheter une étoile');
      verifier(!!await annonce('Enzo achète une étoile'), 'une étoile achetée, la table le sait');
    }
    for (const p of tous) await toucher(p, 'prêt|sans miser');
    const pages = await attendreQue(async () => {
      const { jeu: enCours } = await (await fetch('http://127.0.0.1:8000/test/etat/' + code)).json();
      const u = tous.map(p => p.url().split('/').pop().split('?')[0]);
      if (!enCours || u[0] !== await enzo.evaluate(j => Soiree.JEUX[j].page, enCours)) return null;
      const la = await Promise.all(tous.map(p => p.evaluate(() => !!document.getElementById('onglet-gs'))));
      return u.every(x => x === u[0]) && la.every(Boolean) && u[0];
    }, 40000);
    verifier(!!pages, 'le jeu part, tout le monde est sur la même page (' + pages + ')');
    if (jeu === 1) {
      verifier(!await enzo.isVisible('#btn-changer'), '  « Changer de jeu » est caché');
      await photo(enzo, '3-jeu');
    }
    await enzo.evaluate(() => document.getElementById('onglet-gs').click());
    verifier(!!await voit(enzo, 'Classement de la soirée'), 'l\'onglet étoile montre le classement');
    await toucher(enzo, 'Réglages');
    await attendre(400);
    await toucher(enzo, 'Finir ce jeu');
    verifier((await Promise.all(tous.map(p => voit(p, 'Ce jeu te', 40000)))).every(Boolean), 'le podium s\'affiche chez les trois');
    if (jeu === 1) {
      verifier(/Défi (gagné|perdu)|défis annulés/.test(await texte(enzo)), '  avec le sort du défi');
      await photo(enzo, '4-podium');
    }
    if (jeu === 2) await poche(code, 'Léa', { pieces: 60, etoiles: 1 });
    if (jeu === 2) await poche(code, 'Enzo', { pieces: 600, etoiles: 0, objets: 'vol_pieces' });
    for (const p of tous) await toucher(p, 'Continuer', 5000);
    if (jeu === 2) {
      verifier(!!await voit(enzo, 'Le moment des vols') && !!await voit(lea, 'Gare à tes pièces'), 'les vols passent avant les mises');
      verifier(!/Tu finis où|Ton camp va gagner/.test(await texte(lea)), '  et personne ne peut encore miser');
      await poche(code, 'Enzo', { pieces: 600, objets: 'vol_pieces', evenement: 'pickpockets' });
      await photo(enzo, '5-voleur');
      await toucher(enzo, 'Voler une étoile');
      await attendre(450);
      await toucher(enzo, 'Léa');
      verifier(!!await annonce('Enzo vole une étoile à Léa'), 'une étoile volée pendant l\'événement');
      await attendre(450);
      await toucher(enzo, 'Main dans la poche');
      await attendre(450);
      await toucher(enzo, 'Léa');
      verifier(!!await annonce('Enzo vole \\d+ pièces? à Léa'), 'des pièces volées avec un objet');
      await photo(lea, '6-volee');
    }
  }

  // Le dernier jeu se choisit toujours ; un ancien site n'a pas cet écran.
  const connu = /gs_choisir/.test(await (await fetch(SITE + 'commun/grande-soiree.js')).text());
  if (connu) verifier(choixVu, 'trois jeux au choix avant le dernier jeu');

  console.log('--- Couronnement ---');
  // Les bonus d'abord, un par un ; une soirée où personne ne se départage peut n'en donner aucun.
  const suspense = await voit(enzo, 'étoiles? bonus|Et le vainqueur est', 40000);
  verifier(!!suspense && !/gagne(s|nt)? la Grande Soirée/.test(await texte(enzo)), 'le suspense passe avant le vainqueur');
  if (/bonus/i.test(await texte(enzo))) {
    verifier(!!await voit(enzo, 'gagne(nt)? une étoile|Une étoile pour toi', 12000), 'une étoile bonus est révélée avec son gagnant');
    await photo(enzo, '5-bonus');
  }
  verifier((await Promise.all(tous.map(p => voit(p, 'gagne(s|nt)? la Grande Soirée', 40000)))).every(Boolean), 'le vainqueur s\'affiche chez les trois');
  if (/chercherAlbum/.test(await (await fetch(SITE + 'commun/grande-soiree.js')).text())) {
    verifier(!!await voit(enzo, 'Voir l.album de la soirée', 10000), 'le lien vers l\'album est sur l\'écran final');
  }
  await photo(enzo, '5-final');
  await toucher(lea, 'Retour à l.accueil');
  verifier(!!await attendreQue(() => /index\.html/.test(lea.url())), 'retour à l\'accueil');
  await toucher(enzo, 'Retour à l.accueil');
  verifier(!!await attendreQue(async () => (await enzo.textContent('#gs-bouton')) === 'Préparer la Grande Soirée'), 'l\'hôte ferme la soirée, une autre peut s\'ouvrir');
  verifier(!erreurs.length, 'aucune erreur dans les pages' + (erreurs.length ? ' : ' + erreurs.slice(0, 3).join(' | ') : ''));
  await nav.close();
  console.log(echecs ? echecs + ' échec(s).' : 'Tout est bon.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
