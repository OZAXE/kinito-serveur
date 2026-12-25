// Par-dessus les jeux : alertes du Bingo (jury, résultat), bouton « Changer de jeu », et dans la
// salle d'attente, qui est là sans être à table. Puis le tirage : « Ne vient plus » et « Remettre ».
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/alertes_navigateur.js [dossier_captures [jeu ...]]   (jeux où regarder le bouton, tous par défaut)
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2], CHOIX = process.argv.slice(3);
const attendre = ms => new Promise(r => setTimeout(r, ms));
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }
async function attendreQue(test, delai) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* on réessaie */ } await attendre(250); }
  return null;
}
const json = async (chemin) => (await fetch(API + chemin)).json();

// Un joueur sans page : seulement sa connexion.
class Joueur {
  constructor(chemin) {
    this.recus = [];
    this.ws = new WebSocket(API.replace('http', 'ws') + chemin);
    this.ws.onmessage = (e) => this.recus.push(JSON.parse(e.data));
    this.ouvert = new Promise((ok) => { this.ws.onopen = () => ok(this); });
  }
  envoyer(m) { this.ws.send(JSON.stringify(m)); }
  dernier(type) { return this.recus.filter((m) => m.type === type).pop(); }
}
const asseoir = (code, nom, page) => new Joueur(`/ws/${code}/${nom}?page=${page}`).ouvert;
const soiree = (code, nom, page) => new Joueur(`/ws-soiree/${code}/${nom}?page=${page}`).ouvert;

(async () => {
  // Le site publié d'avant n'a pas encore ces écrans : le serveur se met en ligne en premier.
  const script = await fetch(SITE + 'commun/changer.js');
  if (!script.ok) { console.log('Site sans commun/changer.js : rien à vérifier.'); process.exit(0); }
  const avecVote = (await script.text()).includes('vote_ouvert');
  const nav = await chromium.launch();
  const telephone = async (nom, code, taille) => {
    const ctx = await nav.newContext({ viewport: taille || { width: 390, height: 844 }, hasTouch: true, deviceScaleFactor: CAPTURES ? 2 : 1 });
    await equiper(ctx, { dessiner: !!CAPTURES });
    await ctx.addInitScript(([n, c]) => {
      localStorage.setItem('shield.nom', JSON.stringify(n));
      localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
      localStorage.setItem('shield.tirage', JSON.stringify({ code: c, serveur: 'local', vu: Date.now() }));
    }, [nom, code]);
    return ctx.newPage();
  };
  const capture = async (p, nom) => { if (CAPTURES) await p.screenshot({ path: CAPTURES + '/' + nom + '.png' }); };
  const texte = (p, sel) => p.evaluate((s) => { const e = document.querySelector(s); return e && e.offsetParent !== undefined && getComputedStyle(e).display !== 'none' ? e.innerText : ''; }, sel);

  console.log("== salle d'attente");
  const { code } = await json('/creer-salon');
  const max = await asseoir(code, 'Max', 'kinito'), zoe = await asseoir(code, 'Zoe', 'kinito');
  await json(`/soiree/${code}?nom=Sam`);
  const lea = await telephone('Lea', code);
  await lea.goto(`${SITE}kinito-3d-jeu.html?salon=${code}`);
  verifier(!!await attendreQue(async () => /^Sam est dans la soirée, mais pas encore à table/.test(await texte(lea, '.absents-soiree')), 20000),
    'Sam est resté sur l’accueil : la salle d’attente de Léa le dit');
  await capture(lea, 'attente');

  console.log('== alertes du Bingo pendant un Kinito');
  const bMax = await soiree(code, 'Max', 'bingo'), bLea = await soiree(code, 'Lea', 'bingo');
  bMax.envoyer({ type: 'bng_creer' }); await attendre(300);
  bMax.envoyer({ type: 'bng_config', vitesse: 'demo' }); await attendre(200);
  bLea.envoyer({ type: 'bng_rejoindre' }); await attendre(200);
  max.envoyer({ type: 'demarrer' }); await attendre(300);
  bMax.envoyer({ type: 'bng_lancer' });
  verifier(!!await attendreQue(async () => /bingo commence/.test(await texte(lea, '#alerte-soiree')), 5000), 'le bingo commence : bandeau chez Léa');
  verifier(await lea.evaluate(() => !!document.querySelector('#onglet-bingo .pastille-alerte')), '  et une pastille sur l’onglet 🎯, sans attendre');
  bLea.ws.close();
  for (const index of [0, 1, 2]) { bMax.envoyer({ type: 'bng_cocher', index }); await attendre(2300); }
  bMax.envoyer({ type: 'bng_bingo' });
  verifier(!!await attendreQue(async () => /BINGO de Max : tu es dans le jury/.test(await texte(lea, '#alerte-soiree')), 5000), 'Léa est jurée : son jeu le lui dit');
  await capture(lea, 'jury');
  await lea.evaluate(() => [...document.querySelectorAll('#alerte-soiree button')].find((b) => b.textContent === 'Voter').click());
  verifier(await lea.evaluate(() => !!document.querySelector('iframe[src^="bingo.html"]') && !document.querySelector('.pastille-alerte')
    && document.getElementById('alerte-soiree').style.display === 'none'), '« Voter » ouvre le bingo, bandeau et pastille s’effacent');
  await lea.evaluate(() => [...document.querySelectorAll('button')].find((b) => b.textContent === '✕ Retour au jeu').click());
  bMax.envoyer({ type: 'bng_terminer' });
  verifier(!!await attendreQue(async () => /bingo/i.test(await texte(lea, '#alerte-soiree')), 15000), 'fin du bingo : « ' + (await texte(lea, '#alerte-soiree')).split('\n')[0] + ' »');
  await capture(lea, 'fin-bingo');
  await lea.reload();
  verifier(!!await attendreQue(() => lea.evaluate(() => !!document.getElementById('onglet-bingo')), 15000), 'l’onglet du bingo reste, pour relire le résultat');
  await attendre(1500);
  verifier(!await texte(lea, '#alerte-soiree'), '  sans répéter l’annonce après un rechargement');

  console.log('== changer de jeu');
  const jeux = await lea.evaluate(() => Object.entries(Soiree.JEUX).map(([id, j]) => [id, j.page]));
  for (const [id, page] of jeux.filter(([id]) => !CHOIX.length || CHOIX.includes(id))) {
    const { code: c } = await json('/creer-salon');
    const p = await telephone('Lea', c);
    await p.goto(`${SITE}${page}?salon=${c}`);
    const pose = await attendreQue(() => p.evaluate(() => {
      const b = document.getElementById('btn-changer');
      if (!b || !b.getBoundingClientRect().width) return null;
      const r = b.getBoundingClientRect();
      const gene = ['btn-regles', 'boutons-haut', 'message', 'rappel', 'joueurs'].filter((i) => {
        const e = document.getElementById(i), q = e && e.getBoundingClientRect();
        if (!q || !q.width || !q.height || e.contains(b)) return false;
        return q.left < r.right - 1 && q.right > r.left + 1 && q.top < r.bottom - 1 && q.bottom > r.top + 1;
      });
      return { dedans: r.left >= 0 && r.right <= innerWidth && r.top >= 0, gene };
    }), 20000);
    verifier(!!pose && pose.dedans && !pose.gene.length, id + ' : bouton à l’écran' + (pose && pose.gene.length ? ', mais par-dessus ' + pose.gene : ', sans rien recouvrir'));
    await capture(p, 'changer-' + id);
    await p.context().close();
  }
  const cliquer = (p, sel) => attendreQue(() => p.evaluate((s) => { const b = document.querySelector(s); if (b) b.click(); return !!b; }, sel), 10000);
  if (avecVote) {
    console.log('== vote pour le jeu suivant');
    await cliquer(lea, '#btn-changer');
    verifier(!!await cliquer(lea, '.changer-feuille .voter'), 'Léa fait voter la table');
    const propose = await attendreQue(() => lea.evaluate(() => { const l = [...document.querySelectorAll('.grille.vote button')].map((b) => b.dataset.vote); return l.length ? l : null; }), 8000) || [];
    verifier(propose.length === 4 && propose[3] === 'continuer' && !propose.includes('kinito'), 'trois jeux et « On continue » : ' + propose.join(', '));
    await capture(lea, 'vote');
    // Le vote peut s'afficher chez Léa un instant avant d'arriver chez Max.
    const { id } = await attendreQue(() => max.dernier('vote_ouvert'), 5000);
    await cliquer(lea, '.grille.vote [data-vote=continuer]');
    max.envoyer({ type: 'vote_voter', id, choix: 'continuer' }); zoe.envoyer({ type: 'vote_voter', id, choix: propose[0] });
    verifier(!!await attendreQue(() => lea.evaluate(() => /On continue/.test(document.body.innerText) && !document.querySelector('.grille.vote')), 6000), 'deux voix pour continuer : la partie de Kinito continue');
    verifier((await json('/salon/' + code)).jeu === 'kinito', '  elle est toujours là');
    await attendre(2500);
  }
  await json(`/soiree/${code}?nom=Sam`);      // toujours sur l’accueil (oublié après 30 s sans nouvelles)
  await lea.evaluate(() => document.getElementById('btn-changer').click());
  const liste = await attendreQue(() => lea.evaluate(() => { const l = [...document.querySelectorAll('.changer-feuille [data-jeu]')].map((b) => b.dataset.jeu); return l.length ? l : null; }), 10000) || [];
  verifier(liste.includes('tournee') && liste.includes('loupgarou') && !liste.includes('kinito'), 'à 4 (Sam compris) : ' + liste.length + ' jeux proposés, sans le Kinito en cours');
  await capture(lea, 'feuille');
  await lea.evaluate(() => document.querySelector('.changer-feuille [data-jeu=tournee]').click());
  verifier(!!await attendreQue(async () => /tournee-3d-jeu/.test(lea.url()) && /Salle d.attente/i.test(await texte(lea, '#panneau')), 20000), 'La Tournée choisie : sa salle d’attente s’ouvre');
  await attendre(1000);
  verifier(!/Ta table joue à/.test(await lea.evaluate(() => document.body.innerText)), '  sans la question « Ta table joue à Kinito »');
  verifier((await json('/salon/' + code)).jeu === 'kinito', '  et le Kinito des autres continue');
  [max, zoe, bMax].forEach((j) => j.ws.close());

  if (avecVote) {
    console.log('== vote gagné');
    const { code: cv } = await json('/creer-salon');
    const vMax = await asseoir(cv, 'Max', 'kinito'), vLea = await telephone('Lea', cv);
    await vLea.goto(`${SITE}kinito-3d-jeu.html?salon=${cv}`);
    await attendreQue(async () => (await json('/salon/' + cv)).joueurs.length === 2, 30000);
    vMax.envoyer({ type: 'demarrer' }); await attendre(500);
    vMax.envoyer({ type: 'vote_proposer' });
    await attendreQue(() => vMax.dernier('vote_ouvert'), 5000);
    const v = vMax.dernier('vote_ouvert'), gagnant = v.choix[0].jeu;
    await cliquer(vLea, '.grille.vote [data-vote=' + gagnant + ']');
    vMax.envoyer({ type: 'vote_voter', id: v.id, choix: gagnant });
    const pageGagnante = jeux.find(([i]) => i === gagnant)[1];
    verifier(!!await attendreQue(() => vLea.url().includes(pageGagnante) && vLea.evaluate(() => /Salle d.attente/i.test(document.body.innerText)), 15000), gagnant + ' gagne : le téléphone de Léa ouvre sa salle d’attente');
    verifier(!(await json('/salon/' + cv)).jeu, '  et le Kinito est arrêté');
    vMax.ws.close(); await vLea.context().close();
  }

  console.log('== tirage : quelqu’un ne vient plus');
  const { code: ct } = await json('/creer-salon');
  const hote = await soiree(ct, 'Lea', 'tirage');
  hote.envoyer({ type: 'rcp_creer', metier: 'autre', libre: 'Testeuse' }); await attendre(300);
  const autres = [];
  for (const nom of ['Max', 'Zoe', 'Tom']) { const j = await soiree(ct, nom, 'tirage'); j.envoyer({ type: 'rcp_rejoindre', metier: 'autre', libre: 'Test' }); autres.push(j); await attendre(150); }
  hote.envoyer({ type: 'rcp_tirer' }); await attendre(500);
  const receveurs = () => autres.map((j) => j.dernier('rcp_moi').donne_a);
  const avant = receveurs();
  hote.ws.close();
  const org = await telephone('Lea', ct);
  await org.goto(SITE + 'tirage.html');
  const appuyer = (libelle, dans) => attendreQue(() => org.evaluate(([l, d]) => { const b = [...document.querySelectorAll(d + ' button')].find((x) => x.textContent === l); if (b) b.click(); return !!b; }, [libelle, dans || 'body']), 8000);
  verifier(!!await appuyer('Ne vient plus', '.participants'), 'l’organisatrice a un bouton « Ne vient plus »');
  await capture(org, 'tirage-confirmer');
  await attendreQue(() => org.evaluate(() => { const b = [...document.querySelectorAll('[role=dialog] button')].find((x) => /ne vient plus$/.test(x.textContent)); if (b) b.click(); return !!b; }), 5000);
  verifier(!!await attendreQue(() => org.evaluate(() => /ne vient plus/.test(document.querySelector('.participants + .participants, .participants ~ .participants').innerText)), 8000), '  confirmé : l’absent est listé, avec « Remettre »');
  await capture(org, 'tirage-absent');
  const change = receveurs().filter((r, i) => autres[i].dernier('rcp_moi').inscrit && r !== avant[i]).length;
  verifier(change <= 1, '  ' + change + ' receveur changé parmi les autres (l’autre cas possible : celui de Léa)');
  await appuyer('Remettre', '.participants');
  await appuyer('Remettre', '[role=dialog]');
  verifier(!!await attendreQue(() => receveurs().every((r, i) => r === avant[i]), 8000), '« Remettre » : chacun retrouve son receveur du début');

  await nav.close();
  console.log(echecs ? echecs + ' échec(s)' : 'Tout est bon.');
  process.exit(echecs ? 1 : 0);
})().catch((e) => { console.error('ÉCHEC', e); process.exit(1); });
