// Le salon commun aux jeux 3D (commun/salon.js du site) : entrée dans le jeu, salle d'attente,
// coupure, abandon, reprise de la place, QR des règles et lancement. Mêmes contrôles pour chaque jeu :
// une page mal branchée sur le salon se voit ici.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/salon_navigateur.js [jeu ...]   (tous par défaut)
const { chromium } = require('playwright');
const { equiper, pagePubliee } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';

// Joueurs nécessaires pour lancer, et libellé du bouton de lancement s'il est particulier.
const JEUX = {
  kinito: { min: 2 }, beerbattle: { min: 3 }, buckshot: { min: 2 }, picolopoly: { min: 2 }, menteur: { min: 2 },
  casino: { min: 1, lancer: 'Ouvrir le casino' }, undercover: { min: 3 }, conquete: { min: 2 },
  justepinte: { min: 2, lancer: 'Démarrer le quiz' }, quidenous: { min: 3 }, tournee: { min: 2 },
  mime: { min: 4 }, loupgarou: { min: 4 }, pichenette: { min: 2, lancer: 'Coup d’envoi' },
  baratin: { min: 3 },
  bombe: { min: 3, lancer: 'Allumer la mèche' },
  encheres: { min: 3 },
  petitbac: { min: 3 },
  pacte: { min: 3 },
  eclair: { min: 2 },
  bourse: { min: 3 },
  poste: { min: 4 },
  casse: { min: 3 },
  blackout: { min: 3 },
  patrons: { min: 3 },
  comptoirs: { min: 2 },
  faussaire: { min: 4 },
  curseur: { min: 4 },
  coupdefeu: { min: 2 },
};
const CHOIX = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(JEUX);
const ENSEMBLE = 2;      // jeux testés en même temps
const DELAI = 45000;

async function tester(nav, jeu) {
  const { min, lancer = 'Démarrer la partie' } = JEUX[jeu];
  const page = SITE + jeu + '-3d-jeu.html';
  const lignes = [];
  const verifier = (ok, quoi) => lignes.push([!!ok, quoi]);
  const erreurs = [];
  const contextes = [];

  const nouvelle = async () => {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    contextes.push(ctx);
    await equiper(ctx);
    await ctx.addInitScript(() => {
      // __coupe : le réseau est tombé, toute nouvelle connexion échoue aussitôt.
      // __vite : les attentes entre deux essais passent 25 fois plus vite.
      window.__liens = [];
      const Vrai = window.WebSocket;
      window.WebSocket = class extends Vrai {
        constructor(url) {
          if (window.__coupe) {
            const faux = { readyState: Vrai.CLOSED, send() {}, close() {} };
            setTimeout(() => faux.onclose && faux.onclose(), 20);
            return faux;
          }
          super(url);
          window.__liens.push(this);
        }
      };
      const minuteur = window.setTimeout;
      window.setTimeout = (f, d, ...a) => minuteur(f, window.__vite && d >= 1000 ? d / 25 : d, ...a);
    });
    const p = await ctx.newPage();
    p.setDefaultTimeout(DELAI);
    p.on('pageerror', e => erreurs.push(e.message));
    return p;
  };
  const texte = (p, id = 'panneau') => p.evaluate(i => document.getElementById(i).textContent, id);
  const panneau = (p, motif) => p.waitForFunction(m => new RegExp(m).test(document.getElementById('panneau').textContent), motif);
  const salle = p => panneau(p, 'Salle d’attente');
  const cliquer = (p, libelle) => p.locator('#panneau button', { hasText: libelle }).first().evaluate(b => b.click());
  const boutonLancer = p => p.evaluate(l => {
    const b = [...document.querySelectorAll('#panneau button')].find(x => x.textContent === l);
    return b ? (b.disabled ? 'grisé' : 'prêt') : 'absent';
  }, lancer);
  const couper = p => p.evaluate(() => window.__liens.at(-1).close());
  const rejoindre = async (p, code, nom) => {
    await p.goto(page + '?salon=' + code);
    await p.fill('#pseudo', nom);
    await cliquer(p, /^Rejoindre$/);
  };

  try {
    // Entrée
    const A = await nouvelle();
    await A.goto(page);
    await A.waitForSelector('#pseudo');
    await cliquer(A, 'Créer un salon');
    verifier(/prénom/.test(await texte(A, 'rappel')), 'sans prénom, le jeu le demande');
    await A.fill('#pseudo', 'Alice');
    await A.fill('#code-salon', 'AB');
    await cliquer(A, /^Rejoindre$/);
    verifier(/4 lettres/.test(await texte(A, 'rappel')), 'code trop court refusé');
    await A.fill('#code-salon', 'ZZZZ-2');
    await cliquer(A, /^Rejoindre$/);
    await A.waitForFunction(() => /introuvable/.test(document.getElementById('rappel').textContent));
    verifier(true, 'code d’une deuxième table accepté à la saisie, salon inconnu signalé');

    // Salle d'attente
    await cliquer(A, 'Créer un salon');
    await salle(A);
    const code = await A.evaluate(() => JSON.parse(localStorage.getItem('shield.soiree')).table);
    await A.waitForFunction(() => /Alice \(toi\)/.test(document.getElementById('panneau').textContent));
    verifier(await boutonLancer(A) === (min > 1 ? 'grisé' : 'prêt'), 'seul dans le salon, bouton de lancement ' + (min > 1 ? 'grisé' : 'prêt'));
    const B = await nouvelle();
    await rejoindre(B, code, 'Bruno');
    await panneau(B, 'Bruno \\(toi\\)');
    verifier(await boutonLancer(B) === 'absent', 'l’invité attend le créateur');
    for (let k = 2; k < min; k++) await rejoindre(await nouvelle(), code, 'Joueur' + k);
    await A.waitForFunction(([l]) => [...document.querySelectorAll('#panneau button')].some(b => b.textContent === l && !b.disabled), [lancer]);
    verifier(/Bruno/.test(await texte(A)), 'le créateur voit les arrivées et peut lancer');
    await A.evaluate(() => document.getElementById('btn-regles').click());
    verifier(await A.evaluate(c => document.getElementById('qr-code-salon').textContent === c
      && document.getElementById('bloc-qr-regles').className === '', code), 'QR du salon sous les règles');
    await A.evaluate(() => document.getElementById('fermer-regles').click());

    // Coupure courte, puis réseau perdu pour de bon
    await couper(A);
    await A.waitForFunction(() => /reconnexion/.test(document.getElementById('rappel').textContent));
    await A.waitForFunction(() => /Reconnecté/.test(document.getElementById('rappel').textContent));
    verifier(true, 'coupure → reconnecté tout seul');
    await B.evaluate(() => { window.__coupe = window.__vite = true; });
    await couper(B);
    await panneau(B, 'Déconnecté');
    await B.evaluate(() => { window.__coupe = window.__vite = false; });
    await cliquer(B, 'Reconnecter');
    await salle(B);
    await panneau(B, 'Bruno \\(toi\\)');
    verifier(true, 'réseau perdu → « Déconnecté », puis la place est rendue');

    // Même prénom sur un autre écran, puis retour sur le premier
    const B2 = await nouvelle();
    await rejoindre(B2, code, 'Bruno');
    await panneau(B, 'autre écran');
    await cliquer(B, 'Reprendre ici');
    await salle(B);
    await panneau(B2, 'autre écran');
    verifier(true, 'place reprise sur un autre écran, puis récupérée');
    await B2.context().close();

    // Page fermée puis rouverte : le créateur reste créateur
    await A.goto(page);
    await cliquer(A, 'Reprendre la partie ' + code);
    await salle(A);
    await A.waitForFunction(([l]) => [...document.querySelectorAll('#panneau button')].some(b => b.textContent === l && !b.disabled), [lancer]);
    verifier(true, '« Reprendre la partie » : le créateur garde son bouton de lancement');

    // Lancement, puis coupure en pleine partie
    await cliquer(A, lancer);
    const enJeu = p => p.waitForFunction(() => !/Salle d’attente/.test(document.getElementById('panneau').textContent));
    await Promise.all([enJeu(A), enJeu(B)]);
    verifier(true, 'la partie démarre chez tout le monde');
    await couper(A);
    await A.waitForFunction(() => window.__liens.length > 1 && window.__liens.at(-1).readyState === 1);
    await A.waitForTimeout(1000);
    verifier(!/Salle d’attente|Déconnecté/.test(await texte(A)), 'coupure en jeu → on retrouve la partie');
    if (await A.$('#quitter-table')) {
      await Promise.all([A.waitForNavigation(), A.evaluate(() => document.getElementById('quitter-table').click())]);
      await A.waitForSelector('#pseudo');
      verifier(!/Reprendre la partie/.test(await texte(A)), '« Quitter la table » ramène à l’accueil du jeu');
    }
  } catch (e) {
    verifier(false, 'arrêté après « ' + (lignes.length ? lignes.at(-1)[1] : 'ouverture') + ' » : ' + e.message.split('\n')[0]);
  }
  verifier(!erreurs.length, 'aucune erreur JavaScript' + (erreurs.length ? ' : ' + [...new Set(erreurs)].join(' | ') : ''));
  for (const c of contextes) await c.close().catch(() => {});
  console.log('== ' + jeu + '\n' + lignes.map(([ok, quoi]) => (ok ? '   OK    ' : '   ÉCHEC ') + quoi).join('\n'));
  return lignes.filter(([ok]) => !ok).length;
}

(async () => {
  const inconnu = CHOIX.find(j => !JEUX[j]);
  if (inconnu) { console.log('ÉCHEC jeu inconnu : ' + inconnu); process.exit(1); }
  const nav = await chromium.launch();
  const file = [...CHOIX];
  let echecs = 0;
  await Promise.all(Array.from({ length: ENSEMBLE }, async () => {
    while (file.length) {
      const jeu = file.shift();
      if (await pagePubliee(SITE + jeu + '-3d-jeu.html')) echecs += await tester(nav, jeu);
      else console.log('== ' + jeu + '\n   page pas encore publiée : passé');
    }
  }));
  await nav.close();
  console.log(echecs ? echecs + ' échec(s)' : 'Tout passe.');
  process.exit(echecs ? 1 : 0);
})();
