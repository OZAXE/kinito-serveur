// Un retardataire arrive en pleine partie, dans chaque jeu : la page de Zoé (la retardataire) et
// celle d'Alice (assise depuis le début) doivent toutes les deux montrer la bonne chose.
// Les autres joueurs sont de simples connexions, jouées par le cerveau de bot du serveur d'essai.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/retardataires_navigateur.js [jeu ...]   (tous par défaut)
//         CAPTURES=<dossier> garde une photo des deux pages.
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.env.CAPTURES || '';

// avec : joueurs au lancement. arrivee : phase où Zoé arrive. entre : elle finit assise.
// regarde : texte de son écran tant qu'elle attend (null : elle joue tout de suite).
const JEUX = {
  justepinte: { avec: 3 },
  quidenous: { avec: 3 },
  tournee: { avec: 3, arrivee: 'des' },
  menteur: { avec: 3, regarde: /prochaine distribution|à la suivante/ },
  undercover: { avec: 4, arrivee: 'lecture' },
  'undercover-indices': { jeu: 'undercover', avec: 5, arrivee: 'indices', regarde: /prochain tour|à la suivante/ },
  loupgarou: { avec: 5, arrivee: 'role' },
  'loupgarou-nuit': { jeu: 'loupgarou', avec: 5, arrivee: 'nuit', regarde: /avec les fantômes|sans voir les rôles/, entre: false },
  beerbattle: { avec: 3, arrivee: 'placement' },
  conquete: { avec: 4 },
  pichenette: { avec: 3, regarde: null },      // Dora attendait déjà : elles entrent à deux
  telephone: { avec: 3, arrivee: 'etape' },
};
const CHOIX = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(JEUX);
const ENSEMBLE = 3;
const PREFIXES = { justepinte: 'jp', quidenous: 'qn', tournee: 'tr', menteur: 'mt', undercover: 'uc', loupgarou: 'lg', beerbattle: 'bb', conquete: 'sw', pichenette: 'pf', telephone: 'td' };

const attendre = ms => new Promise(r => setTimeout(r, ms));
const etat = async code => (await fetch(`${API}/test/etat/${code}`)).json();
async function attendreQue(test, delai, quoi) {
  const fin = Date.now() + delai;
  while (Date.now() < fin) {
    if (await test()) return;
    await attendre(300);
  }
  throw new Error('délai dépassé : ' + quoi);
}

async function tester(nav, cas) {
  const { avec, arrivee, regarde = null, entre = true, jeu = cas } = JEUX[cas];
  const page = SITE + jeu + (jeu === 'telephone' ? '-jeu.html' : '-3d-jeu.html');
  const lignes = [], erreurs = [], contextes = [], liens = [];
  const verifier = (ok, quoi) => lignes.push([!!ok, quoi]);
  const ouvrir = async (nom, code) => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    contextes.push(ctx);
    await equiper(ctx, { dessiner: !!CAPTURES });
    const p = await ctx.newPage();
    p.setDefaultTimeout(45000);
    p.on('pageerror', e => erreurs.push(nom + ' : ' + e.message));
    await p.goto(page + '?salon=' + code);
    await p.fill('#pseudo, #prenom', nom);
    await p.locator('button', { hasText: /^Rejoindre$/ }).first().evaluate(b => b.click());
    return p;
  };
  // Ce que le serveur dit à la retardataire, par une connexion témoin de la table.
  let vue = null;
  const connecter = (code, nom) => new Promise((ok) => {
    const ws = new WebSocket(`${API.replace('http', 'ws')}/ws/${code}/${nom}?page=${jeu}`);
    liens.push(ws);
    ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.type === PREFIXES[jeu] + '_etat') vue = m; };
    ws.onopen = () => ok(ws);
  });
  const texte = p => p.evaluate(() => document.body.innerText);
  const photo = async (p, nom) => { if (CAPTURES) { await attendre(2500); await p.screenshot({ path: `${CAPTURES}/${cas}-${nom}.png` }); } };
  let bots = null;
  try {
    const { code } = await (await fetch(API + '/creer-salon')).json();
    const noms = ['Bruno', 'Chloe', 'David', 'Emma', 'Farid'].slice(0, avec - 1);
    const hote = await connecter(code, noms[0]);
    for (const n of noms.slice(1)) await connecter(code, n);
    const A = await ouvrir('Alice', code);
    await attendreQue(async () => (await etat(code)).joueurs.length === avec, 30000, 'table prête');
    hote.send(JSON.stringify({ type: PREFIXES[jeu] + '_demarrer' }));
    await attendreQue(() => vue, 10000, 'partie lancée');
    const jouer = async () => { for (const n of [...noms, 'Alice']) await fetch(`${API}/test/jouer/${code}/${n}`); };
    if (arrivee) await attendreQue(async () => { if (vue.phase !== arrivee) await jouer(); return vue.phase === arrivee; }, 30000, 'phase ' + arrivee);

    const Z = await ouvrir('Zoe', code);
    if (jeu === 'telephone') await Z.waitForSelector('#champ-texte');      // elle écrit sa phrase
    else if (!regarde) await attendreQue(async () => /Zoe/.test(await texte(Z)), 30000, 'Zoé à table');
    if (regarde) {
      await Z.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').textContent), regarde.source);
      verifier(true, 'en attendant, son écran lui dit quand elle entre');
      await photo(Z, 'attente');
    }
    if (entre) {
      const assise = () => (vue.verres || vue.joueurs).length > avec && vue.joueurs.includes('Zoe');
      if (regarde) bots = setInterval(() => jouer().catch(() => {}), 1500);
      await attendreQue(assise, 90000, 'Zoé assise');
      if (jeu === 'pichenette') {
        bots = setInterval(() => jouer().catch(() => {}), 1500);
        await attendreQue(() => vue.equipe_de[avec] !== null, 60000, 'Zoé dans une équipe');
        verifier(vue.equipes[0].length === vue.equipes[1].length, 'les équipes restent égales');
      }
      if (jeu !== 'telephone') {
        await A.waitForFunction(() => /Zoe/.test(document.getElementById('joueurs').textContent));
        await Z.waitForFunction(() => /Zoe/.test(document.getElementById('joueurs').textContent));
      }
      verifier(true, 'Alice la voit arriver');
      await attendre(1500);
      const t = await texte(Z);
      verifier(!/Spectateur|Tu regardes|la table est complète/i.test(t), 'elle joue, elle ne regarde plus');
    } else {
      await jouer();
      verifier(!vue.joueurs.includes('Zoe'), 'elle ne reçoit pas de rôle en pleine partie');
    }
    await photo(Z, 'zoe');
    await photo(A, 'alice');
  } catch (e) {
    verifier(false, 'arrêté après « ' + (lignes.length ? lignes.at(-1)[1] : 'ouverture') + ' » : ' + e.message.split('\n')[0]);
  }
  clearInterval(bots);
  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + [...new Set(erreurs)].join(' | ') : ''));
  for (const l of liens) l.close();
  for (const c of contextes) await c.close().catch(() => {});
  console.log('== ' + cas + '\n' + lignes.map(([ok, quoi]) => (ok ? '   OK    ' : '   ÉCHEC ') + quoi).join('\n'));
  return lignes.filter(([ok]) => !ok).length;
}

(async () => {
  const inconnu = CHOIX.find(j => !JEUX[j]);
  if (inconnu) { console.log('ÉCHEC jeu inconnu : ' + inconnu); process.exit(1); }
  const nav = await chromium.launch();
  const file = [...CHOIX];
  let echecs = 0;
  await Promise.all(Array.from({ length: ENSEMBLE }, async () => {
    while (file.length) echecs += await tester(nav, file.shift());
  }));
  await nav.close();
  console.log(echecs ? echecs + ' échec(s)' : 'Tout passe.');
  process.exit(echecs ? 1 : 0);
})();
