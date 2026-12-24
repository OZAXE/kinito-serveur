"""
Essais du tirage des recipients (Nouvel An) : moteur pur, puis couche
branchee sur le serveur.

- tirage : une seule boucle, personne ne se tire lui-meme, pas d echange
  A <-> B, tous les tirages possibles sortent (pas de biais grossier) ;
- inscriptions : badge (metier, libelle, photo bornee), quitter, exclure,
  fermees apres le tirage, rouvertes par « annuler » ;
- droits : seul l organisateur tire, annule, revele, ferme ; passage de main ;
- NON-FUITE : vue privee de meme forme pour tous, la vue publique ne dit
  rien du tirage avant la revelation ;
- revelation paire par paire en suivant la chaine ;
- couche : sauvegarde, redemarrage, reconnexion (meme prenom ecrit
  autrement), badges dans /soiree, code de soiree reserve.

Usage : python tests/recipients_essai.py
"""
import asyncio
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import recipients as r
import serveur
from stockage import StockageMemoire

ECHECS = []
NOMS = ["Enzo", "Lea", "Max", "Zoe", "Tom", "Ana", "Bob", "Cyd"]


def verifier(cond, quoi):
    print(("  ok  " if cond else "  ECHEC ") + quoi)
    if not cond:
        ECHECS.append(quoi)


def inscrits(n, metiers=True):
    e = r.nouvelle("ABCD", NOMS[0], 1000.0)
    for i, nom in enumerate(NOMS[:n]):
        r.action(e, nom, {"type": "rcp_rejoindre", "metier": ["pompier", "medecin", "chef"][i % 3] if metiers else "dj"}, 1000.0)
    return e


def paires(e):
    return {nom: r.vue_privee(e, nom)["donne_a"] for nom in NOMS if r.cle_nom(nom) in e["p"]}


def essai_tirage():
    print("Tirage")
    vus = {}
    for graine in range(400):
        n = 3 + graine % 6
        e = inscrits(n)
        r.action(e, "Enzo", {"type": "rcp_tirer"}, 1001.0, random.Random(graine))
        p = paires(e)
        noms = NOMS[:n]
        if set(p) != set(noms) or sorted(p.values()) != sorted(noms):
            verifier(False, f"chacun donne une fois et reçoit une fois (graine {graine})")
            return
        if any(a == b for a, b in p.items()):
            verifier(False, "personne ne se tire lui-même")
            return
        if n > 2 and any(p[p[a]] == a for a in p):
            verifier(False, "pas d'échange A <-> B")
            return
        # une seule boucle
        x, tour = noms[0], 0
        while True:
            x, tour = p[x], tour + 1
            if x == noms[0]:
                break
        if tour != n:
            verifier(False, "une seule boucle")
            return
        if n == 4:
            vus[json.dumps(p, sort_keys=True)] = 1
    verifier(True, "400 tirages : chacun donne et reçoit une fois, jamais à soi, pas d'échange, une seule boucle")
    verifier(len(vus) == 6, f"à 4, les 6 boucles possibles sortent ({len(vus)})")
    e = inscrits(2)
    ev = r.action(e, "Enzo", {"type": "rcp_tirer"}, 1001.0)
    verifier(e["phase"] == "inscription" and ev[0]["msg"]["type"] == "rcp_erreur", "il faut au moins 3 participants")


def essai_desistement():
    print("Quelqu'un ne vient plus après le tirage")
    for n, graine in [(n, g) for n in (4, 5, 8) for g in range(40)]:
        e = inscrits(n)
        r.action(e, "Enzo", {"type": "rcp_tirer"}, 1001.0, rng=random.Random(graine))
        e.pop("desistes")                       # tirage fait avant cette fonction (celui du 31)
        for k in e["p"]:
            e["p"][k].pop("receveur_change")
            e["p"][k]["vu"] = True
        depart = list(e["chaine"])

        def tour(ch):
            return {a: ch[(i + 1) % len(ch)] for i, a in enumerate(ch)}
        k = random.Random(graine).choice([x for x in depart if x != "enzo"])
        i = depart.index(k)
        donneur, suivant = depart[i - 1], depart[(i + 1) % n]
        ev = r.action(e, "Enzo", {"type": "rcp_desister", "nom": e["p"][k]["nom"]}, 1002.0)
        attendu = {a: b for a, b in tour(depart).items() if a != k}
        attendu[donneur] = suivant
        if tour(e["chaine"]) != attendu or [x for x in e["p"] if not e["p"][x]["vu"]] != [donneur]:
            verifier(False, f"seul celui qui donnait à l'absent change ({n}, {graine})")
            return
        texte = ev[0]["msg"]["message"].lower()
        if len(ev) != 1 or ev[0]["msg"]["type"] != "rcp_info" or donneur in texte.split():
            verifier(False, "l'organisateur n'apprend pas qui change")
            return
        r.action(e, "Enzo", {"type": "rcp_revenir", "nom": k}, 1003.0)
        if tour(e["chaine"]) != tour(depart) or e["desistes"] or set(e["p"]) != set(depart):
            verifier(False, f"remis dans le tirage, tout redevient comme avant ({n}, {graine})")
            return
    verifier(True, "120 tirages : seul celui qui donnait à l'absent change de receveur")
    verifier(True, "  remis dans le tirage : exactement les paires du départ")
    e = inscrits(5)
    r.action(e, "Enzo", {"type": "rcp_tirer"}, 1001.0, rng=random.Random(3))
    ev = r.action(e, "Lea", {"type": "rcp_desister", "nom": "Max"}, 1002.0)
    verifier("max" in e["p"] and ev[0]["msg"]["type"] == "rcp_erreur", "seul l'organisateur retire un absent")
    ev = r.action(e, "Enzo", {"type": "rcp_desister", "nom": "Enzo"}, 1002.0)
    verifier("enzo" in e["p"] and ev[0]["msg"]["type"] == "rcp_erreur", "  l'organisateur doit d'abord passer la main")
    ordre = [x for x in e["chaine"] if x != "enzo"]
    r.action(e, "Enzo", {"type": "rcp_desister", "nom": ordre[0]}, 1002.0)
    r.action(e, "Enzo", {"type": "rcp_desister", "nom": ordre[1]}, 1002.0)
    ev = r.action(e, "Enzo", {"type": "rcp_desister", "nom": ordre[2]}, 1002.0)
    verifier(len(e["chaine"]) == 3 and ev[0]["msg"]["type"] == "rcp_erreur", "  jamais moins de 3")
    r.action(e, "Enzo", {"type": "rcp_revenir", "nom": ordre[0]}, 1003.0)
    r.action(e, "Enzo", {"type": "rcp_revenir", "nom": ordre[1]}, 1003.0)
    verifier(sorted(e["chaine"]) == sorted(e["p"]) and len(e["chaine"]) == 5, "  deux absents remis dans n'importe quel ordre")
    r.action(e, "Enzo", {"type": "rcp_reveler"}, 1004.0)
    ev = r.action(e, "Enzo", {"type": "rcp_desister", "nom": ordre[0]}, 1005.0)
    verifier(ordre[0] in e["p"] and ev[0]["msg"]["type"] == "rcp_erreur", "  plus possible une fois la révélation commencée")
    vues = [r.vue_privee(e, x) for x in ("Enzo", "Lea", "Personne")]
    verifier(len({tuple(sorted(v)) for v in vues}) == 1 and vues[1]["absents"] is None,
             "  vue privée : mêmes clés pour tous, absents pour l'organisateur seul")


def essai_inscriptions():
    print("Inscriptions et badges")
    e = inscrits(4)
    r.action(e, "  lea ", {"type": "rcp_rejoindre"}, 1002.0)
    verifier(len(e["ordre"]) == 4, "le même prénom écrit autrement ne crée pas de doublon")
    r.action(e, "Lea", {"type": "rcp_badge", "metier": "<script>", "libre": "  Cheffe   de chantier  "}, 1003.0)
    verifier(e["p"]["lea"]["metier"] == "autre" and e["p"]["lea"]["libre"] == "Cheffe de chantier", "métier nettoyé, libellé libre gardé")
    ev = r.action(e, "Lea", {"type": "rcp_badge", "photo": "data:image/jpeg;base64," + "A" * 20000}, 1003.0)
    verifier(ev and ev[0]["msg"]["type"] == "rcp_erreur" and e["p"]["lea"]["photo"] is None, "photo trop lourde refusée")
    r.action(e, "Lea", {"type": "rcp_badge", "photo": "data:image/jpeg;base64,AAAA"}, 1003.0)
    verifier(e["p"]["lea"]["photo"] == "data:image/jpeg;base64,AAAA", "petite photo acceptée")
    r.action(e, "Lea", {"type": "rcp_badge", "photo": "javascript:alert(1)"}, 1003.0)
    verifier(e["p"]["lea"]["photo"] == "data:image/jpeg;base64,AAAA", "  une adresse qui n'est pas une image est refusée")
    r.action(e, "Tom", {"type": "rcp_rejoindre"}, 1003.0)
    verifier("tom" in e["p"] and not r.vue_publique(e)["participants"][-1]["metier_ok"],
             "inscription possible sans métier (facultatif), signalée par metier_ok")
    r.action(e, "Tom", {"type": "rcp_badge", "metier": "autre", "libre": "Sommelier"}, 1003.0)
    verifier(r.vue_publique(e)["participants"][-1]["metier_ok"], "  « autre » avec son intitulé compte comme indiqué")
    r.action(e, "Tom", {"type": "rcp_quitter"}, 1003.0)
    r.action(e, "Zoe", {"type": "rcp_quitter"}, 1004.0)
    verifier("zoe" not in e["p"] and len(e["ordre"]) == 3, "on peut se retirer avant le tirage")
    ev = r.action(e, "Max", {"type": "rcp_exclure", "nom": "Lea"}, 1004.0)
    verifier("lea" in e["p"] and ev[0]["msg"]["type"] == "rcp_erreur", "seul l'organisateur retire quelqu'un")
    r.action(e, "Enzo", {"type": "rcp_exclure", "nom": "lea"}, 1004.0)
    verifier("lea" not in e["p"], "  l'organisateur peut retirer quelqu'un")
    r.action(e, "Lea", {"type": "rcp_rejoindre", "metier": "dj"}, 1005.0)
    r.action(e, "Zoe", {"type": "rcp_rejoindre", "metier": "dj"}, 1005.0)
    r.action(e, "Enzo", {"type": "rcp_tirer"}, 1006.0)
    ev = r.action(e, "Tom", {"type": "rcp_rejoindre"}, 1007.0)
    verifier("tom" not in e["p"] and ev[0]["msg"]["type"] == "rcp_erreur", "inscriptions fermées après le tirage")
    ev = r.action(e, "Max", {"type": "rcp_quitter"}, 1007.0)
    verifier("max" in e["p"], "  impossible de partir après le tirage")
    r.action(e, "Lea", {"type": "rcp_badge", "metier": "astronaute"}, 1008.0)
    verifier(e["p"]["lea"]["metier"] == "astronaute" and e["phase"] == "tire", "le badge reste modifiable après le tirage")
    ev = r.action(e, "Max", {"type": "rcp_annuler"}, 1009.0)
    verifier(e["phase"] == "tire", "seul l'organisateur annule le tirage")
    r.action(e, "Enzo", {"type": "rcp_annuler"}, 1009.0)
    verifier(e["phase"] == "inscription" and not e["chaine"], "  annuler rouvre les inscriptions")
    r.action(e, "Tom", {"type": "rcp_rejoindre", "metier": "pilote"}, 1010.0)
    r.action(e, "Enzo", {"type": "rcp_tirer"}, 1011.0)
    verifier(len(e["chaine"]) == 5 and "tom" in e["chaine"], "  nouveau tirage avec le retardataire")
    r.action(e, "Enzo", {"type": "rcp_hote", "nom": "Max"}, 1012.0)
    ev = r.action(e, "Enzo", {"type": "rcp_reveler"}, 1013.0)
    verifier(e["hote"] == "max" and e["revele"] == 0, "l'organisation passe à Max : Enzo ne révèle plus")


def essai_non_fuite():
    print("Secret du tirage")
    e = inscrits(6)
    r.action(e, "Enzo", {"type": "rcp_tirer"}, 1001.0)
    pub = json.dumps(r.vue_publique(e))
    vraies = paires(e)
    verifier(e["chaine"] and all(f'"donne_a"' not in pub for _ in [0]) and not r.vue_publique(e)["revelees"],
             "vue publique : aucune paire avant la révélation")
    formes = {tuple(sorted(r.vue_privee(e, n).keys())) for n in NOMS[:6] + ["Inconnu"]}
    verifier(len(formes) == 1, "vues privées de même forme pour tous (et pour un inconnu)")
    verifier(r.vue_privee(e, "Inconnu")["donne_a"] is None, "  un inconnu ne voit rien")
    verifier(all(r.vue_privee(e, n)["donne_a"] == vraies[n] for n in NOMS[:6]), "  chacun voit seulement son receveur")
    pub = r.vue_publique(e)
    verifier(all(p["metier"] is None and p["photo"] is None and not p["libre"] for p in pub["participants"]),
             "métiers et photos des autres cachés avant la révélation")
    verifier(r.badges(e) == {}, "  et absents de /soiree")
    m = r.vue_privee(e, "Lea")
    verifier(m["badge"]["metier"] == "medecin", "  chacun reçoit son propre badge en privé")
    rec = r.cle_nom(m["donne_a"])
    verifier(m["donne_a_metier"] == e["p"][rec]["metier"], "  et le métier de son receveur")
    verifier(m["metiers"] is None and len(r.vue_privee(e, "Enzo")["metiers"]) == 6, "  l'organisateur seul reçoit la liste des métiers")
    r.action(e, "Max", {"type": "rcp_vu"}, 1002.0)
    pub = r.vue_publique(e)
    verifier([p["vu"] for p in pub["participants"]].count(True) == 1, "on sait qui a découvert son tirage, pas ce qu'il a tiré")


def essai_renommer():
    print("Changer de prénom")
    e = inscrits(5)
    r.action(e, "Enzo", {"type": "rcp_tirer"}, 1001.0)
    avant = paires(e)
    recoit_lea = [d for d, a in avant.items() if a == "Lea"][0]
    ev = r.action(e, "Lea", {"type": "rcp_renommer", "nom": "Léa la boss"}, 1002.0)
    verifier(ev[0]["a"] == "Lea" and ev[0]["msg"]["type"] == "rcp_renomme" and ev[0]["msg"]["nom"] == "Léa la boss", "Léa change de prénom")
    verifier(r.vue_privee(e, "Léa la boss")["donne_a"] == avant["Lea"] and r.vue_privee(e, "Lea")["donne_a"] is None,
             "  elle garde son receveur sous le nouveau prénom")
    verifier(r.vue_privee(e, recoit_lea)["donne_a"] == "Léa la boss", "  son donneur la voit sous le nouveau prénom")
    verifier(e["p"]["léa la boss"]["metier"] == "medecin" and len(e["ordre"]) == 5, "  badge gardé, pas de doublon")
    ev = r.action(e, "Max", {"type": "rcp_renommer", "nom": "léa LA boss"}, 1003.0)
    verifier(ev[0]["msg"]["type"] == "rcp_erreur" and "max" in e["p"], "un prénom déjà pris est refusé")
    r.action(e, "Enzo", {"type": "rcp_renommer", "nom": "Enzo C"}, 1004.0)
    verifier(e["hote"] == "enzo c", "l'organisateur qui change de prénom reste organisateur")
    r.action(e, "Max", {"type": "rcp_renommer", "nom": "MAX"}, 1005.0)
    verifier(e["p"]["max"]["nom"] == "MAX", "changer seulement la casse marche aussi")
    ev = r.action(e, "Zoe", {"type": "rcp_renommer", "qui": "Tom", "nom": "Thomas"}, 1006.0)
    verifier(ev[0]["msg"]["type"] == "rcp_erreur" and "tom" in e["p"], "un participant ne renomme pas les autres")
    dest_tom = r.vue_privee(e, "Tom")["donne_a"]
    ev = r.action(e, "Enzo C", {"type": "rcp_renommer", "qui": "tom", "nom": "Thomas"}, 1007.0)
    verifier("thomas" in e["p"] and "tom" not in e["p"] and r.vue_privee(e, "Thomas")["donne_a"] == dest_tom,
             "l'organisateur renomme Tom en Thomas : même place, même receveur")
    verifier(ev[0]["a"] == "Tom" and ev[0]["msg"]["nom"] == "Thomas", "  le téléphone de Tom est prévenu")
    verifier(r.vue_privee(e, "Tom")["renomme_en"] == "Thomas" and r.vue_privee(e, "Thomas")["renomme_en"] is None,
             "  un téléphone qui revient avec « Tom » apprend qu'il s'appelle Thomas")
    r.action(e, "Thomas", {"type": "rcp_renommer", "nom": "Tomtom"}, 1008.0)
    verifier(r.vue_privee(e, "Tom")["renomme_en"] == "Tomtom", "  même après deux changements")
    formes = {tuple(sorted(r.vue_privee(e, x).keys())) for x in ["Tom", "Tomtom", "Inconnu", "Enzo C"]}
    verifier(len(formes) == 1, "  vues privées toujours de même forme")
    r.action(e, "Tomtom", {"type": "rcp_renommer", "nom": "Tom/Tim"}, 1009.0)
    verifier("tom-tim" in e["p"] and r.vue_privee(e, "Tom-Tim")["donne_a"] == dest_tom, "« / » devient « - » : le prénom reste joignable")
    ev = r.action(e, "Tom-Tim", {"type": "rcp_renommer", "nom": ".."}, 1010.0)
    verifier(ev[0]["msg"]["type"] == "rcp_erreur" and "tom-tim" in e["p"], "un prénom fait de points est refusé")
    for i in range(5):
        r.action(e, "Enzo C", {"type": "rcp_reveler"}, 1010.0 + i)
    verifier(e["phase"] == "revele" and "Léa la boss" in json.dumps(r.vue_publique(e)["revelees"], ensure_ascii=False), "la révélation suit avec les nouveaux prénoms")
    # L'organisateur peut s'être désinscrit : corriger le prénom d'un autre plantait.
    e = inscrits(5)
    r.action(e, "Enzo", {"type": "rcp_quitter"}, 1001.0)
    ev = r.action(e, "Enzo", {"type": "rcp_renommer", "qui": "tom", "nom": "Thomas"}, 1002.0)
    verifier("enzo" not in e["p"] and "thomas" in e["p"] and ev[0]["msg"]["par"] == "Enzo",
             "l'organisateur désinscrit corrige encore le prénom d'un autre")


def essai_revelation():
    print("Révélation")
    e = inscrits(5)
    r.action(e, "Enzo", {"type": "rcp_tirer"}, 1001.0)
    vraies = paires(e)
    ev = r.action(e, "Lea", {"type": "rcp_reveler"}, 1002.0)
    verifier(e["revele"] == 0, "seul l'organisateur révèle")
    suite = []
    for i in range(5):
        ev = r.action(e, "Enzo", {"type": "rcp_reveler"}, 1003.0 + i)
        suite.append((ev[0]["msg"]["de"], ev[0]["msg"]["a"]))
    verifier(all(vraies[d] == a for d, a in suite), "chaque paire révélée est la vraie")
    verifier(all(suite[i][1] == suite[i + 1][0] for i in range(4)) and suite[-1][1] == suite[0][0],
             "  la révélation suit la chaîne et revient au début")
    verifier(e["phase"] == "revele" and len(r.vue_publique(e)["revelees"]) == 5, "tout est révélé")
    verifier(all(p["metier"] for p in r.vue_publique(e)["participants"]) and len(r.badges(e)) == 5, "  révélés : métiers visibles de tous")
    r.action(e, "Enzo", {"type": "rcp_cacher"}, 1010.0)
    verifier(e["revele"] == 0 and e["phase"] == "tire" and paires(e) == vraies, "cacher remet la révélation à zéro sans changer le tirage")
    r.action(e, "Enzo", {"type": "rcp_tout_reveler"}, 1011.0)
    verifier(e["revele"] == 5, "tout révéler d'un coup")
    r.action(e, "Enzo", {"type": "rcp_fermer"}, 1012.0)
    ev = r.action(e, "Lea", {"type": "rcp_badge", "metier": "chef"}, 1013.0)
    verifier(e["phase"] == "fermee" and ev[0]["msg"]["type"] == "rcp_erreur", "fermé : plus rien ne bouge")
    e = inscrits(3)
    verifier(not r.expiree(e, 1000.0 + 40 * 86400) and r.expiree(e, 1000.0 + 46 * 86400), "le tirage expire au bout de 45 jours")


class FauxWS:
    def __init__(self):
        self.recus = []
        self.ferme = None

    async def send_text(self, texte):
        self.recus.append(json.loads(texte))

    async def close(self, code=1000):
        self.ferme = code

    def de_type(self, t):
        return [x for x in self.recus if x.get("type") == t]


async def essai_couche():
    print("Couche branchée sur le serveur")
    memoire = StockageMemoire()
    await serveur.demarrage(memoire)
    code = (await serveur.creer_salon())["code"]
    ws = {}
    for nom in NOMS[:4]:
        ws[nom] = FauxWS()
        await serveur.abonner(code, nom, ws[nom], "tirage")
    await serveur.couche_action(code, "Enzo", {"type": "rcp_creer", "metier": "pompier"})
    verifier("rcp" in serveur.couches.get(code, {}), "Enzo crée le tirage de la soirée")
    for nom in NOMS[1:4]:
        await serveur.couche_action(code, nom, {"type": "rcp_rejoindre", "metier": "chef"})
    info = await serveur.info_soiree(code)
    verifier(info["couches"] == ["rcp"] and info["couches_en_cours"] == [], "le tirage n'ajoute pas d'onglet dans les jeux")
    verifier(info["badges"] == {}, "métiers cachés dans /soiree avant la révélation")
    await serveur.couche_action(code, "Enzo", {"type": "rcp_tirer"})
    moi = {n: w.de_type("rcp_moi")[-1] for n, w in ws.items()}
    verifier(all(m["donne_a"] for m in moi.values()) and len({m["donne_a"] for m in moi.values()}) == 4,
             "chacun reçoit son receveur en privé")
    verifier(all(not any(p.get("donne_a") for p in w.de_type("rcp_etat")[-1]["participants"]) for w in ws.values()),
             "  rien dans l'état public")
    await serveur.sauvegarde.vider()
    sauvee = await memoire.lire(f"couche:{code}:rcp")
    verifier(sauvee and len(sauvee["donnees"]["chaine"]) == 4, "le tirage est sauvegardé")
    # Redemarrage : salons et couches perdus en memoire, rechargés depuis la base
    serveur.couches.clear()
    serveur.salons.clear()
    await serveur.demarrage(memoire)
    verifier(serveur.soiree_existe(code), "après redémarrage, le code reste pris par le tirage")
    w = FauxWS()
    await serveur.abonner(code, "  max ", w, "tirage")
    verifier(w.de_type("rcp_moi") and w.de_type("rcp_moi")[-1]["donne_a"] == moi["Max"]["donne_a"],
             "après redémarrage, Max (prénom tapé autrement) retrouve son tirage")
    rep = await serveur.rouvrir_soiree(code)
    verifier(rep["existe"] and not rep["rouverte"], "le soir même, le code du tirage sert de code de soirée")
    await serveur.couche_action(code, "Enzo", {"type": "rcp_fermer"})
    verifier("rcp" not in serveur.couches.get(code, {}), "fermé : la couche est oubliée")
    await serveur.sauvegarde.vider()
    verifier(await memoire.lire(f"couche:{code}:rcp") is None, "  et effacée de la base")
    await serveur.arret()


essai_tirage()
essai_desistement()
essai_inscriptions()
essai_non_fuite()
essai_renommer()
essai_revelation()
asyncio.run(essai_couche())
print()
if ECHECS:
    print(f"{len(ECHECS)} ECHEC(S)")
    sys.exit(1)
print("Tout est bon.")
