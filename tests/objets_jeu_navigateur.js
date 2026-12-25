// Grande Soirée : les objets joués pendant Kinito, Buckshot, BeerBattle et Cal 12, dans une vraie page.
// Enzo a l'objet du jeu en poche : l'onglet s'allume au bon moment, la fiche le joue, l'effet arrive
// chez lui seul, et l'onglet disparaît. Tom et Zoé sont des connexions directes.
// Prérequis : tests/serveur_essai.py et le site sur le port 8765.
// Usage : node tests/objets_jeu_navigateur.js [dossier_captures]   (JEU=kinito pour un seul jeu)
const { chromium } = require('playwright');
const { equiper, dessinerPourDeVrai, pagePubliee } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2];
const attendre = ms => new Promise(r => setTimeout(r, ms));
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }
async function attendreQue(test, delai = 20000) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) { try { const r = await test(); if (r) return r; } catch (e) { /* on réessaie */ } await attendre(100); }
  return null;
}
const dernier = (j, type) => j.recus.filter(m => m.type === type).pop();

// Une soirée à trois, arrêtée au début du jeu demandé, l'objet dans la poche d'Enzo.
async function soiree(nav, jeu, objet) {
  const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: CAPTURES ? 2 : 1 });
  await equiper(ctx);
  const p = await ctx.newPage();
  const erreurs = [];
  p.on('pageerror', e => erreurs.push(e.message));
  const enzo = { recus: [] };
  await p.routeWebSocket(/\/ws\//, (ws) => {
    const serveur = ws.connectToServer();
    enzo.envoyer = (m) => serveur.send(JSON.stringify(m));
    serveur.onMessage((m) => { try { enzo.recus.push(JSON.parse(m)); } catch (e) { /* pas du JSON */ } ws.send(m); });
    ws.onMessage((m) => serveur.send(m));
  });
  await p.goto(SITE + jeu + '-3d-jeu.html', { timeout: 120000 });
  await p.fill('#pseudo', 'Enzo');
  await p.locator('button', { hasText: /Cr.er un salon/ }).first().click();
  const code = await attendreQue(() => p.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table), 30000);
  await attendreQue(() => enzo.recus.some((m) => m.type === 'ton_index'));
  const autres = [];
  for (const nom of ['Tom', 'Zoe']) {
    const ws = new WebSocket(API.replace('http', 'ws') + '/ws/' + code + '/' + nom + '?bat=1&page=' + jeu);
    const j = { recus: [], ws, envoyer: (m) => ws.send(JSON.stringify(m)) };
    ws.onmessage = (e) => j.recus.push(JSON.parse(e.data));
    autres.push(j);
    await attendreQue(() => j.recus.some((m) => m.type === 'ton_index'));
  }
  const ping = setInterval(() => autres.forEach((j) => { try { j.envoyer({ type: 'ping' }); } catch (e) { /* fermé */ } }), 3000);
  enzo.envoyer({ type: 'gs_creer' });
  await attendreQue(() => dernier(enzo, 'gs_etat'));
  const suite = ['justepinte', 'quidenous', jeu === 'kinito' ? 'buckshot' : 'kinito'];
  enzo.envoyer({ type: 'gs_regler', nb_jeux: 4, programme: [jeu, ...suite] });
  enzo.envoyer({ type: 'gs_lancer' });
  await attendreQue(() => dernier(enzo, 'gs_etat').phase === 'pause');
  enzo.envoyer({ type: 'gs_lancer' });
  verifier(await attendreQue(() => dernier(enzo, 'gs_etat').phase === 'jeu'), jeu + ' : la soirée lance le jeu');
  const attente = await attendreQue(() => p.evaluate(() => !!window.ObjetsJeu && !document.getElementById('objets-jeu')));
  verifier(attente, 'poche vide : pas d’onglet');
  await fetch(`${API}/test/gs_poche/${code}/Enzo?objets=${objet}`);
  return { p, code, enzo, autres, erreurs, fermer: async () => { clearInterval(ping); autres.forEach((j) => j.ws.close()); await ctx.close(); } };
}
// Playwright traverse le shadow root de l'onglet.
const onglet = (p) => p.locator('#objets-jeu .onglet');
const fiche = (p) => p.locator('#objets-jeu .fiche');
const allume = (p) => attendreQue(() => onglet(p).evaluate((e) => e.classList.contains('pret')));
async function photo(p, nom) {
  if (!CAPTURES) return;
  await attendre(1200);
  await dessinerPourDeVrai(p);
  await p.screenshot({ path: CAPTURES + '/' + nom + '.png' });
}

const JEUX = {
  kinito: {
    objet: 'kinito_relance',
    async preparer({ p, enzo }) {
      await onglet(p).waitFor({ timeout: 20000 });
      verifier(!(await onglet(p).evaluate((e) => e.classList.contains('pret'))), 'avant le lancer : onglet éteint');
      // Un 31 ou un 51 passe la main : on recommence jusqu'à avoir un score à annoncer.
      const etat = () => { const m = enzo.recus.filter((x) => x.type === 'etat' || x.type === 'effet_special').pop(); return m.etat || m; };
      await attendreQue(etat);
      return etat().joueur_courant === 0;
    },
    async bonMoment(t) {
      const { enzo, autres } = t;
      const etat = () => { const m = enzo.recus.filter((x) => x.type === 'etat' || x.type === 'effet_special').pop(); return m.etat || m; };
      for (let k = 0; k < 40 && !dernier(enzo, 'ton_score'); k++) {
        const i = etat().joueur_courant, tous = [enzo, ...autres];
        tous[i].envoyer({ type: 'lancer' });
        await attendre(400);
        if (i > 0 && dernier(tous[i], 'ton_score')) {
          tous[i].envoyer({ type: 'annoncer', score: 32 });
          await attendre(200);
          tous[(i + etat().sens + 3) % 3].envoyer({ type: 'reaction', choix: 'prends' });
          await attendre(200);
          tous[i].recus = tous[i].recus.filter((m) => m.type !== 'ton_score');
        }
      }
    },
    async effet({ p, enzo }) {
      const lus = () => enzo.recus.filter((m) => m.type === 'ton_score');
      await attendreQue(() => lus().length === 2, 5000);
      const scores = lus();
      verifier(scores.length === 2 && scores[0].score !== scores[1].score, `nouveau score : ${scores.map((m) => m.score).join(' puis ')}`);
      const chiffre = { 21: /21|kinito/i }[scores[1].score] || new RegExp(String(scores[1].score));
      verifier(await attendreQue(() => p.evaluate(() => (document.getElementById('mon-score') || {}).innerText).then((x) => x && chiffre.test(x))), 'la page montre le nouveau score');
      const n = enzo.recus.length;
      await p.locator('.score-btn').first().click();
      verifier(await attendreQue(() => enzo.recus.slice(n).some((m) => m.type === 'annonce')), 'et l’annonce part normalement');
    },
  },
  buckshot: {
    objet: 'buckshot_oeil',
    async bonMoment({ enzo, autres }) {
      const e = await attendreQue(() => dernier(enzo, 'bt_etat'));
      [enzo, ...autres][e.chargeur].envoyer({ type: 'bt_composer', total: 6, reel: 3 });
      await attendreQue(() => dernier(enzo, 'bt_etat').phase === 'objets');
      for (let k = 0; k < 6 && dernier(enzo, 'bt_etat').courant !== 0; k++) {
        const i = dernier(enzo, 'bt_etat').courant;
        [enzo, ...autres][i].envoyer({ type: 'bt_tirer', cible: i === 1 ? 2 : 1 });
        await attendre(500);
      }
    },
    async effet({ enzo }) {
      const r = await attendreQue(() => dernier(enzo, 'bt_regard'), 5000);
      verifier(r && r.position === 0, 'il voit la prochaine cartouche');
    },
  },
  beerbattle: {
    objet: 'beerbattle_main',
    async bonMoment({ enzo, autres }) {
      for (const [i, j] of [enzo, ...autres].entries()) {
        await attendreQue(() => dernier(enzo, 'bb_etat').joueur_en_placement === i);
        j.envoyer({ type: 'bb_placer', ligne: i, colonne: 0 });
      }
      await attendreQue(() => dernier(enzo, 'bb_etat').phase === 'jeu');
      enzo.avant = JSON.stringify(dernier(enzo, 'bb_ta_main').main);
    },
    async effet({ p, enzo, autres }) {
      verifier(await attendreQue(() => JSON.stringify(dernier(enzo, 'bb_ta_main').main) !== enzo.avant, 5000), 'ses cartes changent');
      verifier(/change toutes ses cartes/.test(dernier(autres[0], 'bb_etat').message), 'la table le sait');
      verifier(await attendreQue(() => p.evaluate(() => /change toutes ses cartes/.test(document.body.innerText)), 8000), 'et la page l’écrit');
    },
    public: true,
  },
  menteur: {
    objet: 'menteur_oreille',
    async bonMoment() { /* toute la manche */ },
    async effet({ p, enzo }) {
      const m = await attendreQue(() => dernier(enzo, 'gs_objet_effet'), 5000);
      verifier(m && await attendreQue(() => fiche(p).innerText().then((x) => x.includes(m.texte)), 5000), 'la fiche dit ce qu’il entend : ' + (m && m.texte));
      await photo(p, 'menteur-effet');
      await attendre(500);      // la fiche ignore un appui juste après son ouverture (double appui)
      await fiche(p).getByText('Compris').click();
    },
  },
};

(async () => {
  if (!(await pagePubliee(SITE + 'commun/objets-jeu.js'))) { console.log('Site pas encore à jour : rien à essayer.'); return; }
  const nav = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  try {
    for (const [jeu, j] of Object.entries(JEUX)) {
      if (process.env.JEU && process.env.JEU !== jeu) continue;
      console.log('== ' + jeu);
      const t = await soiree(nav, jeu, j.objet);
      if (j.preparer) await j.preparer(t);
      await j.bonMoment(t);
      verifier(await allume(t.p), 'le bon moment : l’onglet s’allume');
      await attendre(CAPTURES ? 3000 : 0);
      await photo(t.p, jeu + '-onglet');
      const vus = t.autres.map((x) => x.recus.length);
      await onglet(t.p).click();
      await attendre(500);
      await photo(t.p, jeu + '-fiche');
      await fiche(t.p).getByText('Utiliser', { exact: true }).click();
      await j.effet(t);
      verifier(await attendreQue(() => t.p.evaluate(() => !document.getElementById('objets-jeu')), 8000), 'l’objet a servi : plus d’onglet');
      if (!j.public) {
        const appris = t.autres.flatMap((x, k) => x.recus.slice(vus[k])).filter((m) => JSON.stringify(m).includes(j.objet) || m.type === 'gs_annonce' || m.type === 'gs_objet_effet');
        const poche = dernier(t.autres[0], 'gs_etat').joueurs.find((x) => x.nom === 'Enzo').objets;
        verifier(!appris.length && poche === 1, 'la table ne voit rien, sa poche a l’air pleine');
      }
      await photo(t.p, jeu + '-apres');
      verifier(!t.erreurs.length, 'aucune erreur dans la page' + (t.erreurs.length ? ' : ' + t.erreurs[0] : ''));
      await t.fermer();
    }
  } finally { await nav.close(); }
  console.log(echecs ? echecs + ' ÉCHEC(S)' : 'Tout est bon.');
  process.exit(echecs ? 1 : 0);
})().catch((e) => { console.error('ÉCHEC', e); process.exit(1); });
