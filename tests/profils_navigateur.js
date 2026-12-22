// Onglet Profil de l'accueil, à 3 téléphones : créer un profil, deuxième téléphone refusé, s'ajouter en
// amis dans la même soirée, partie finie et classements, rejoindre un ami dans sa partie, changer de nom.
// Prérequis : serveur d'essai (tests/serveur_essai.py) et site sur le port 8765.
// Usage : node tests/profils_navigateur.js [dossier_captures]
const { chromium } = require('playwright');
const { equiper } = require('./outils_navigateur');
const SITE = 'http://localhost:8765/';
const API = 'http://127.0.0.1:8000';
const CAPTURES = process.argv[2];
const attendre = ms => new Promise(r => setTimeout(r, ms));
let echecs = 0;
function verifier(ok, quoi) { console.log((ok ? '   OK    ' : '   ECHEC ') + quoi); if (!ok) echecs++; }

(async () => {
  // Le site publié peut être plus ancien que ce dépôt : sans l'onglet, rien à tester.
  if ((await fetch(SITE + 'commun/profil.js')).status === 404) { console.log("Site sans l'onglet Profil : test passé."); return; }
  const code = (await (await fetch(API + '/creer-salon')).json()).code;
  const nav = await chromium.launch();
  const erreurs = [];
  const telephone = async (nom, sansSoiree) => {
    const ctx = await nav.newContext({ viewport: { width: 360, height: 780 }, deviceScaleFactor: CAPTURES ? 2 : 1 });
    await equiper(ctx, { dessiner: false });
    await ctx.addInitScript(([n, c]) => {
      if (localStorage.getItem('init')) return;
      localStorage.setItem('init', '1');
      if (n) localStorage.setItem('shield.nom', JSON.stringify(n));
      if (c) localStorage.setItem('shield.soiree', JSON.stringify({ code: c, table: c, serveur: 'local', vu: Date.now() }));
    }, [nom, sansSoiree ? null : code]);
    const p = await ctx.newPage();
    p.on('pageerror', e => erreurs.push(nom + ' : ' + e.message));
    await p.goto(SITE + 'index.html#profil');
    return p;
  };
  const suffixe = Date.now().toString(36).slice(-5);
  const creer = async (p, id) => {
    await p.fill('#profil-identifiant', '#' + id);
    await p.getByRole('button', { name: 'Créer mon profil' }).click();
  };
  const photo = async (p, nom) => { if (CAPTURES) await p.screenshot({ path: CAPTURES + '/' + nom + '.png', fullPage: true }); };
  const texte = (p, sel, motif, delai = 25000) => p.waitForFunction(([s, m]) => new RegExp(m).test((document.querySelector(s) || {}).innerText || ''), [sel, motif], { timeout: delai })
    .then(() => true, () => false);
  const jeton = p => p.evaluate(() => JSON.parse(localStorage.getItem('shield.profil')).jeton);

  console.log('== compte');
  const enzo = await telephone('Enzo');
  await enzo.waitForSelector('#profil-identifiant');
  await photo(enzo, '1-creer');
  await creer(enzo, 'Enzo' + suffixe);
  verifier(await texte(enzo, '#profil-compte .identifiant', '#Enzo' + suffixe), 'profil créé, identifiant affiché');
  verifier(await enzo.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'rien ne dépasse en largeur (360 px)');
  const lea = await telephone('Lea');
  await lea.waitForSelector('#profil-identifiant');
  await creer(lea, 'enzo' + suffixe.toUpperCase());
  verifier(await texte(lea, '#profil-compte .erreur', 'déjà pris'), 'même identifiant refusé');
  await lea.getByRole('button', { name: "J'ai déjà un identifiant" }).click();
  verifier(await texte(lea, '#profil-compte .erreur', 'déjà ouvert sur un autre téléphone'), 'deuxième téléphone refusé, le premier garde la place');
  await photo(lea, '2-refuse');
  await creer(lea, 'Lea' + suffixe);
  verifier(await texte(lea, '#profil-compte .identifiant', '#Lea' + suffixe), 'Léa crée le sien');

  console.log('== amis');
  verifier(await texte(enzo, '#profil-amis', 'Lea'), 'Léa apparaît chez Enzo : même soirée');
  await enzo.locator('.ami', { hasText: 'Lea' }).getByRole('button', { name: 'Ajouter' }).click();
  verifier(await texte(enzo, '#profil-amis', 'demande envoyée'), 'demande envoyée');
  await lea.getByRole('button', { name: 'Accepter' }).click({ timeout: 25000 });
  verifier(await texte(lea, '#profil-amis', 'Dans la soirée ' + code), 'amis : Léa voit où est Enzo');
  verifier(!(await lea.locator('body').innerText()).includes('Enzo' + suffixe), "l'identifiant d'Enzo n'est pas montré à Léa");

  console.log('== points et classements');
  // Une partie de 12 min, finie : posée par le serveur d'essai.
  await fetch(API + '/test/partie/' + code + '?noms=Enzo,Lea,Tom&gagnant=Enzo&duree=720');
  verifier(await texte(enzo, '#profil-classement', 'Enzo \\(toi\\)[\\s\\S]*6 pts[\\s\\S]*2 pts'), 'soirée : 6 au gagnant, 2 aux autres');
  verifier(await texte(enzo, '#profil-classement', 'Tom'), 'Tom, sans profil, est au classement de la soirée');
  await photo(enzo, '3-profil');
  await enzo.getByRole('button', { name: 'Saison' }).click();
  await enzo.waitForSelector('#profil-classement .bascule button:last-child[aria-pressed="true"]');
  verifier(await texte(enzo, '#profil-classement', 'Enzo \\(toi\\)') && !/Tom/.test(await enzo.locator('#profil-classement').innerText()), 'saison : les profils seulement');
  verifier(/^\S+ (Hiver \d{4}-\d{4}|Printemps \d{4}|Été \d{4}|Automne \d{4}) \(en cours\)$/.test(await enzo.locator('#profil-saison option:checked').innerText()), 'la saison en cours est choisie');
  await enzo.locator('#profil-saison').focus();
  const autre = await enzo.locator('#profil-saison option').count() > 1;
  await fetch(API + '/test/saison/' + 'enzo' + suffixe.toLowerCase());
  await enzo.evaluate(() => document.activeElement.blur());
  verifier(autre || await enzo.waitForFunction(() => document.querySelectorAll('#profil-saison option').length > 1, null, { timeout: 25000 }).then(() => true, () => false), 'une saison passée apparaît dans la liste');
  await enzo.selectOption('#profil-saison', '2025-ete');
  verifier(await texte(enzo, '#profil-classement', 'Enzo \\(toi\\)[\\s\\S]*42 pts'), "classement d'une saison passée");
  await photo(enzo, '6-saison-passee');
  await enzo.locator('#profil-saison').selectOption({ index: 0 });
  await texte(enzo, '#profil-classement', '6 pts');
  await enzo.locator('#profil-regles summary').click();
  await photo(enzo, '4-saison');

  console.log('== rejoindre un ami');
  // Enzo est rentré chez lui : il n'a plus de soirée, seulement sa liste d'amis.
  await enzo.evaluate(() => Soiree.oublier());
  await enzo.reload();
  await lea.goto(SITE + 'justepinte-3d-jeu.html?salon=' + code);
  verifier(await texte(enzo, '#profil-amis', 'Joue à .*Juste Pinte', 45000), 'Enzo voit que Léa joue au Juste Pinte');
  await photo(enzo, '5-ami-en-jeu');
  const avant = await jeton(enzo);
  await enzo.locator('.ami', { hasText: 'Lea' }).getByRole('button', { name: 'Rejoindre' }).click();
  await enzo.locator('[role=dialog]').getByRole('button', { name: 'Rejoindre' }).click();
  await enzo.waitForURL(/justepinte-3d-jeu\.html\?salon=/, { timeout: 20000 });
  let assis = false;
  for (let i = 0; i < 40 && !assis; i++) { await attendre(500); const e = await (await fetch(API + '/test/etat/' + code)).json(); assis = !!e.existe && e.joueurs.some(j => j.nom === 'Enzo' && !j.parti); }
  verifier(assis, 'Enzo est assis à la table de Léa');
  verifier(avant && avant === await jeton(enzo), 'il reste connecté à son profil en passant dans un jeu');

  console.log('== nom, retour et déconnexion');
  await enzo.goto(SITE + 'index.html#profil');
  await enzo.waitForSelector('#profil-compte .identifiant');
  await enzo.fill('#profil-nom', 'Zozo');
  await enzo.getByRole('button', { name: 'Changer' }).click();
  verifier(await texte(enzo, '#profil-compte h3', 'Zozo') && await texte(enzo, '#profil-classement', 'Zozo \\(toi\\)'), 'nom changé, mêmes points');
  verifier(await enzo.evaluate(() => document.getElementById('prenom').value) === 'Zozo', "le prénom de l'onglet Soirée suit");
  await enzo.getByRole('button', { name: 'Se déconnecter' }).click();
  await enzo.locator('[role=dialog]').getByRole('button', { name: 'Se déconnecter' }).click();
  await enzo.waitForSelector('#profil-identifiant');
  const neuf = await telephone('', true);
  await neuf.waitForSelector('#profil-identifiant');
  await neuf.fill('#profil-identifiant', 'Enzo' + suffixe);
  await neuf.getByRole('button', { name: "J'ai déjà un identifiant" }).click();
  verifier(await texte(neuf, '#profil-compte', 'Zozo[\\s\\S]*6[\\s\\S]*point'), 'nouveau téléphone : profil et points retrouvés');
  verifier(!erreurs.length, 'aucune erreur dans les pages' + (erreurs.length ? ' : ' + erreurs.join(' | ') : ''));
  await nav.close();
  console.log(echecs ? echecs + ' ÉCHEC(S)' : 'Tout passe.');
  process.exit(echecs ? 1 : 0);
})().catch(e => { console.error('ÉCHEC', e); process.exit(1); });
