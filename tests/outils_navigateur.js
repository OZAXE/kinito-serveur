// Outils communs aux tests navigateur.
//
// equiper(ctx) prépare un contexte Playwright pour une machine sans carte graphique :
//   - la 3D n'est pas dessinée. Le rendu logiciel de plusieurs scènes prenait tout le processeur :
//     les pages répondaient en 10 à 20 s et les tests échouaient au chrono, sans vrai bug. La page
//     fait tout le reste comme d'habitude (scène, animations, panneaux, clics sur la table) ;
//   - les animations tournent à 20 images/s, assez pour garder leur vraie durée ;
//   - CDN_LOCAL=<dossier> sert three et qrious depuis des paquets npm décompressés
//     (machine sans accès aux CDN).
//   - les parties se lancent sans le niveau de gorgées de la page (commun/niveaux.js) : les tests
//     vérifient les gorgées d'origine de chaque jeu. { niveaux: true } le laisse partir (doses_navigateur.js).
// equiper(ctx, { dessiner: true }) garde le vrai dessin : pour les captures d'écran.
// dessinerPourDeVrai(page) rallume le dessin et compte les couleurs de la scène
// (mode_test_navigateur.js le fait pour chaque jeu 3D).
// fermerResultat(page) ferme l'écran de résultat (« Touche pour fermer ») avant de cliquer dessous.
const path = require('path');

async function equiper(ctx, { dessiner = false, niveaux = false } = {}) {
  await ctx.addInitScript((dessiner) => {
    window.__dessiner = dessiner;
    window.requestAnimationFrame = cb => setTimeout(() => {
      cb(performance.now());
      if (window.__apresImage) window.__apresImage();
    }, 50);
    window.cancelAnimationFrame = id => clearTimeout(id);
    // Pas de bandeau « Ça rame un peu ? » par-dessus la page pendant le test.
    try { localStorage.setItem('shield.leger.propose', '1'); } catch (e) { /* page sans stockage */ }
    for (const G of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
      if (!G) continue;
      for (const f of ['drawArrays', 'drawElements', 'drawArraysInstanced', 'drawElementsInstanced', 'drawRangeElements', 'clear']) {
        const vrai = G.prototype[f];
        if (vrai) G.prototype[f] = function (...a) { if (window.__dessiner) return vrai.apply(this, a); };
      }
    }
    // Les toiles 3D de la page, pour dessinerPourDeVrai.
    window.__toiles = [];
    const obtenir = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type, ...a) {
      const c = obtenir.call(this, type, ...a);
      if (c && /webgl/.test(type) && !window.__toiles.includes(this)) window.__toiles.push(this);
      return c;
    };
  }, dessiner);
  if (!niveaux) await ctx.addInitScript(() => {
    const envoyer = WebSocket.prototype.send;
    WebSocket.prototype.send = function (m) {
      // La Guerre des comptoirs (gc_) a son propre niveau : on n'y touche pas.
      if (typeof m === 'string' && /"type":"((?!gc_).._)?demarrer"/.test(m)) { const x = JSON.parse(m); delete x.niveau; m = JSON.stringify(x); }
      return envoyer.call(this, m);
    };
  });
  const local = process.env.CDN_LOCAL;
  if (local) {
    await ctx.route(/cdn\.jsdelivr\.net\/npm\/three@[^/]+\/(.*)$/, (r) => r.fulfill({
      path: path.join(local, 'three/package', r.request().url().match(/three@[^/]+\/([^?]*)/)[1]), contentType: 'application/javascript' }));
    await ctx.route(/qrious\.min\.js$/, (r) => r.fulfill({ path: path.join(local, 'qrious/package/dist/qrious.min.js'), contentType: 'application/javascript' }));
    await ctx.route(/fonts\.(googleapis|gstatic)\.com/, (r) => r.fulfill({ body: '', contentType: 'text/css' }));
  }
}

// Renvoie le nombre de couleurs différentes de la plus grande toile 3D (0 ou 1 : rien n'est dessiné).
// Le délai dépasse deux épreuves de suite de La Tournée ou des Épreuves éclair (63 s chacune au plus, 12 s entre les deux) : elles couvrent la salle.
async function dessinerPourDeVrai(page, delai = 150000) {
  return page.evaluate(delai => new Promise((fini) => {
    const petite = document.createElement('canvas');
    petite.width = petite.height = 48;
    const c = petite.getContext('2d', { willReadFrequently: true });
    let images = 0, couleurs = 0;
    const arret = () => { window.__apresImage = null; window.__dessiner = false; fini(couleurs); };
    const minuteur = setTimeout(arret, delai);
    window.__apresImage = () => {      // juste après l'image : le tampon de la toile est encore lisible
      const toile = window.__toiles.filter(t => t.isConnected).sort((a, b) => b.width * b.height - a.width * a.height)[0];
      if (!toile) return;
      c.clearRect(0, 0, 48, 48);
      c.drawImage(toile, 0, 0, 48, 48);
      const vues = new Set(new Uint32Array(c.getImageData(0, 0, 48, 48).data.buffer)).size;
      couleurs = Math.max(couleurs, vues);
      // Image vide : une épreuve couvre la salle, dont le dessin est coupé exprès. On attend la suivante.
      if (vues < 2) return;
      if (++images >= 3) { clearTimeout(minuteur); arret(); }
    };
    window.__dessiner = true;
  }), delai);
}

async function fermerResultat(page, delai = 4000) {
  await page.waitForSelector('.res-voile', { timeout: delai }).catch(() => {});
  await page.evaluate(() => document.querySelectorAll('.res-voile').forEach(v => v.click()));
  await page.waitForFunction(() => !document.querySelector('.res-voile'), null, { timeout: 10000 });
}

// Le serveur se fusionne avant le site : la page d'un nouveau jeu peut ne pas y être encore.
async function pagePubliee(url) { return (await fetch(url, { method: 'HEAD' })).status !== 404; }

module.exports = { equiper, dessinerPourDeVrai, fermerResultat, pagePubliee };
