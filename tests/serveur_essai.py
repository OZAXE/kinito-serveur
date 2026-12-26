"""
Serveur d essai pour les tests navigateur (tests/navigateur.js).

Le vrai serveur, sur 127.0.0.1:8000 (l adresse que visent les pages servies en
local), avec un delai de silence raccourci et quelques routes reservees aux
tests : lire l etat d un salon, couper la connexion d un joueur.
Ne pas deployer : ce fichier n est utilise que pour les essais.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import uvicorn

import grande_soiree
import serveur

serveur.DELAI_SILENCE = float(os.environ.get("DELAI_SILENCE", "12"))
RESYNC = {"n": 0}
_instantane = serveur.envoyer_instantane


async def _instantane_compte(code_salon, joueur, complet=True, nouveau=False):
    if not complet:
        RESYNC["n"] += 1
    return await _instantane(code_salon, joueur, complet, nouveau)


serveur.envoyer_instantane = _instantane_compte

if os.environ.get("JOURNAL"):
    import time as _t
    _depart, _arrivee = serveur.depart, serveur.arrivee

    async def _depart_j(code, joueur, ws):
        if joueur.get("ws") is ws and not joueur.get("parti"):
            print(f"{_t.strftime('%X')} DEPART {code} {joueur['nom']} silence={_t.time() - joueur.get('vu', 0):.1f}s", flush=True)
        return await _depart(code, joueur, ws)

    async def _arrivee_j(code, salon, ws, nom):
        print(f"{_t.strftime('%X')} ARRIVEE {code} {nom} {dict(ws.query_params)}", flush=True)
        return await _arrivee(code, salon, ws, nom)

    serveur.depart, serveur.arrivee = _depart_j, _arrivee_j


@serveur.app.get("/test/jouer/{code}/{nom}")
async def jouer_comme_bot(code: str, nom: str):
    """Fait jouer UNE action au joueur nom avec le cerveau de bot du jeu (mode test)."""
    import bots
    salon = serveur.salons.get(code)
    if salon is None or salon.get("etat") is None or salon.get("jeu") not in bots.CERVEAUX:
        return {"joue": None}
    joueur = next((j for j in salon["joueurs"] if serveur.meme_prenom(j["nom"], nom)), None)
    if joueur is None:
        return {"joue": None}
    async with serveur.verrou(salon):
        action = bots.CERVEAUX[salon["jeu"]](salon["etat"], joueur["index"], {"vus": []})
        if action:
            action = {k: v for k, v in action.items() if not k.startswith("_")}
            await serveur.traiter_message(code, joueur, action)
    return {"joue": action and action.get("type")}


@serveur.app.get("/test/partie/{code}")
async def partie_finie(code: str, noms: str, gagnant: str, duree: float):
    """Compte une partie finie sans la jouer (tests/profils_navigateur.js)."""
    import time
    liste = noms.split(",")
    salon = {"joueurs": [{"nom": n, "index": i} for i, n in enumerate(liste)],
             "etat": {"nb_joueurs": len(liste)}, "debut_jeu": time.time() - duree}
    return serveur.profils.resultat(code, salon, "tournee", "victoire", [gagnant], [], {})


@serveur.app.get("/test/saison/{cle}")
async def saison_passee(cle: str):
    """Donne a ce profil des points d une saison passee (tests/profils_navigateur.js)."""
    serveur.profils.comptes[cle]["saisons"]["2025-ete"] = {"points": 42, "parties": 9, "victoires": 5, "jeux": {}}
    return {"ok": True}


@serveur.app.get("/test/album/{code}")
async def remplir_album(code: str, noms: str):
    """Joue avec des bots les jeux qui remplissent l album de la soiree, sous ces prenoms (tests/album_navigateur.js)."""
    import casse
    import faussaire
    import pacte
    import telephone
    from album_essai import jouer
    liste = noms.split(",")
    parties = {
        "telephone": (telephone.td_initialiser(liste, 1000.0, source="banque"), telephone.td_action, telephone.td_expirer),
        "pacte": (pacte.pa_initialiser(liste, 1000.0), pacte.pa_action, pacte.pa_expirer),
        "casse": (casse.ca_initialiser(liste, 1000.0), casse.ca_action, casse.ca_expirer),
        "faussaire": (faussaire.fa_initialiser(liste, 1000.0), faussaire.fa_action, faussaire.fa_expirer),
    }
    import time
    for k, (jeu, (etat, action, expirer)) in enumerate(parties.items()):
        etat = jouer(jeu, etat, action, expirer)
        if jeu == "telephone":      # les bots ne reagissent pas aux dessins
            etat["resultats"] = [{"album": 0, "votes": {"1": 3}, "gagnants": [1]}, {"album": 1, "votes": {"1": 2}, "gagnants": [2]}]
        salon = {"joueurs": [{"nom": n, "index": i} for i, n in enumerate(liste)], "etat": etat,
                 "debut_jeu": time.time() - 3600 + 900 * k}
        serveur.albums.evenement(code, salon, jeu, "victoire", [liste[k % len(liste)]])
    return {"id": serveur.albums.lien(code)}


@serveur.app.get("/test/etat/{code}")
async def etat(code: str):
    salon = serveur.salons.get(code)
    if salon is None:
        return {"existe": False}
    e = salon.get("etat") or {}
    return {
        "existe": True,
        "jeu": salon.get("jeu"),
        "en_partie": salon.get("etat") is not None,
        "joueurs": [{"nom": j["nom"], "index": j["index"], "parti": bool(j.get("parti")),
                     "battement": bool(j.get("battement")),
                     "bot": bool(j.get("bot")), "actions": j.get("actions", 0)} for j in salon["joueurs"]],
        "phase": e.get("phase"),
        "resync": RESYNC["n"],
        # Undercover : roles et mots, pour verifier ce que montrent les pages.
        "uc": {"roles": e.get("roles"), "mots": e.get("mots"), "vivants": e.get("vivants")}
              if salon.get("jeu") == "undercover" else None,
        # Gribouillophone : les albums, pour verifier ce que les pages ont envoye.
        "td": {"albums": e.get("albums")} if salon.get("jeu") == "telephone" else None,
        # Le Juste Pinte : la question en cours et sa reponse, pour jouer « dans le mille ».
        "jp": {"manche": e.get("manche"), "nb_manches": e.get("nb_manches"), "points": e.get("points"),
               "gorgees": e.get("gorgees"), "reponse": (e.get("tirage") or [[None] * 6])[min(e.get("manche", 0), len(e.get("tirage") or [0]) - 1)][2]
               if e.get("tirage") else None}
              if salon.get("jeu") == "justepinte" else None,
        # Qui de nous ? : la manche, les votes deja recus, les points et gorgees.
        "qn": {"manche": e.get("manche"), "nb_manches": e.get("nb_manches"), "votes": e.get("votes"),
               "points": e.get("points"), "gorgees": e.get("gorgees")}
              if salon.get("jeu") == "quidenous" else None,
        # Le Mime du comptoir : equipes, pile et scores, pour jouer depuis les pages.
        "mm": {k: e.get(k) for k in ("equipes", "manche", "pile", "mots", "equipe", "joueur", "scores", "gorgees", "tour")}
              if salon.get("jeu") == "mime" else None,
        # Le Baratin : la question et sa reponse, les mensonges et l ordre des propositions.
        "ba": {**{k: e.get(k) for k in ("manche", "nb_manches", "mensonges", "trouveurs", "reponses", "votes", "points", "gorgees", "resultat")},
               "vraie": e["tirage"][min(e["manche"], len(e["tirage"]) - 1)][2]}
              if salon.get("jeu") == "baratin" and e else None,
        # La Bombe : qui la tient et ce qu il doit ecrire.
        "bo": {k: e.get(k) for k in ("joueur", "syllabe", "passe", "bombe", "nb_bombes", "points", "explosions", "gorgees", "dits")}
              if salon.get("jeu") == "bombe" else None,
        # Les Encheres : tout est public, l'etat entier sauf les themes a venir.
        "en": {k: e.get(k) for k in ("lot", "nb_lots", "ouvreur", "enchere", "challenger", "objectif", "greffier", "compte",
                                     "votes", "points", "gorgees", "resultat", "partis", "joueurs")}
              if salon.get("jeu") == "encheres" else None,
        # Le Petit Bac : la feuille de chacun et le tirage, pour remplir de bonnes reponses depuis les pages.
        "pb": {k: e.get(k) for k in ("manche", "tirage", "reponses", "groupes", "rejets", "votes", "points", "gorgees",
                                     "uniques", "secours", "resultat", "final", "echeance", "bac", "nb_manches")}
              if salon.get("jeu") == "petitbac" else None,
        # Le Pacte : paires, signatures et comptes, pour jouer depuis les pages.
        "pa": {k: e.get(k) for k in ("manche", "nb_manches", "paires", "devoiles", "choix", "indic", "pari", "points",
                                     "confiance", "gorgees", "clause", "suivants")}
              if salon.get("jeu") == "pacte" else None,
        # Le Poste-frontiere : roles, passeports et lettres, pour jouer chaque role depuis les pages.
        "po": {**{k: e.get(k) for k in ("service", "ordre", "points", "gorgees", "resultat", "partis", "echeance")}, **(e.get("s") or {})}
              if salon.get("jeu") == "poste" else None,
        # Le Casse : objectifs, forces demandees, choix et poches, pour jouer depuis les pages et verifier que rien ne fuit.
        "ca": {k: e.get(k) for k in ("coup", "nb_coups", "salle", "tour", "obstacles", "objectifs", "indices", "postes", "choix", "poches",
                                     "larcins", "boulots", "montres", "table", "sacs", "jauge", "jauge_max", "verdict", "mains", "bilan",
                                     "points", "gorgees", "roles", "final")}
              if salon.get("jeu") == "casse" else None,
        # Epreuves eclair : l epreuve, les points et les scores en cours.
        "ec": {k: e.get(k) for k in ("epreuve", "nb_epreuves", "points", "gorgees", "minijeu", "scores", "doubles", "resultat", "final")}
              if salon.get("jeu") == "eclair" else None,
        # La Bourse du comptoir : les tuyaux, les cours a venir et les ordres, pour verifier que rien ne fuit.
        "br": {k: e.get(k) for k in ("seance", "nb_seances", "prix", "mouvements", "krach", "tuyaux", "ordres", "argent", "cave",
                                     "fortunes", "rumeurs", "chaleur", "valides", "suivants", "gorgees", "cloture", "actu", "final")}
              if salon.get("jeu") == "bourse" else None,
        # Black-out : la vraie meteo, les prix et les chantiers secrets, pour verifier que rien ne fuit.
        "bl": {k: e.get(k) for k in ("saison", "nb_saisons", "annonce", "meteo", "gaz", "loi", "ordres", "prix", "argent", "parcs",
                                     "chantiers", "fortunes", "valides", "suivants", "gorgees", "cloture", "final")}
              if salon.get("jeu") == "blackout" else None,
        # Les Patrons de bar : les ordres, les caisses, la surprise et les saboteurs, pour verifier que rien ne fuit.
        "lp": {k: e.get(k) for k in ("soir", "nb_soirs", "surprise", "foule", "nouvelle", "ordres", "prix", "argent", "caves", "equipes",
                                     "travaux", "etoiles", "rangs", "fortunes", "valides", "suivants", "gorgees", "auteurs", "cloture", "final")}
              if salon.get("jeu") == "patrons" else None,
        # La Guerre des comptoirs : mains, pioches et poses, pour jouer depuis les pages et verifier que rien ne fuit.
        "gc": {k: e.get(k) for k in ("manche", "nb_manches", "paquets", "prets", "duels", "paris", "points", "victoires", "gorgees",
                                     "suivants", "final")}
              if salon.get("jeu") == "comptoirs" else None,
        # Le Faussaire : le mot, le role et l ordre, pour jouer depuis les pages et verifier que rien ne fuit.
        "fa": {**{k: e.get(k) for k in ("manche", "nb_manches", "faussaire", "ordre", "passage", "nb_tours", "traits", "votes",
                                        "propositions", "points", "gorgees", "resultat", "final")},
               "mot": e["tirage"][min(e["manche"], len(e["tirage"]) - 1)][1]}
              if salon.get("jeu") == "faussaire" and e else None,
        # Le Curseur : la zone, pour jouer depuis les pages et verifier que rien ne fuit.
        "cu": {k: e.get(k) for k in ("tour", "nb_manches", "equipes", "equipe", "joueur", "cartes", "paire", "cible", "aiguille",
                                     "coup", "accords", "paris", "scores", "apports", "gorgees", "resultat", "final")}
              if salon.get("jeu") == "curseur" else None,
        # Le Coup de feu : postes et commandes, pour jouer depuis les pages et verifier que rien ne fuit.
        "cf": {k: e.get(k) for k in ("service", "vies", "caisse", "recette", "imprevus", "offres", "achats", "votes", "roles", "postes",
                                     "commandes", "faches", "limite", "rates", "fut", "noir", "endormis", "casses", "points", "donnes",
                                     "servies", "gorgees", "bilan", "historique", "final")}
              if salon.get("jeu") == "coupdefeu" else None,
        # La Tournee : le tour, le plateau, les scores du mini-jeu en cours.
        "tr": {"tour": e.get("tour"), "nb_tours": e.get("nb_tours"), "positions": e.get("positions"),
               "pieces": e.get("pieces"), "capsules": e.get("capsules"), "gorgees": e.get("gorgees"),
               "scores": e.get("scores"), "minijeu": e.get("minijeu"), "des": e.get("des"),
               "plateau": e.get("plateau"), "choix": e.get("choix"), "phase": e.get("phase"),
               "objets": e.get("objets"), "boutiques": e.get("boutiques"), "capsule_case": e.get("capsule_case"),
               "duel": e.get("duel"), "scores_duel": e.get("scores_duel"), "distributions": e.get("distributions"),
               "resultat_minijeu": e.get("resultat_minijeu")}
              if salon.get("jeu") == "tournee" else None,
        # Loup-Garou : les roles et la nuit en cours, pour jouer chaque role depuis les pages.
        "lg": {"roles": e.get("roles"), "vivants": e.get("vivants"), "nuit": e.get("nuit"), "jour": e.get("jour"),
               "meute": e.get("meute"), "victime": e.get("victime"), "potions": e.get("potions"),
               "tireur": e.get("tireur"), "gorgees": e.get("gorgees"), "convertis": e.get("convertis"),
               "amoureux": e.get("amoureux"), "capitaine": e.get("capitaine")}
              if salon.get("jeu") == "loupgarou" else None,
        # Casino : la table en cours, pour savoir qui doit jouer.
        "cs": {"table": e.get("jeu"), "manche": e.get("manche"), "intensite": e.get("intensite"),
               "tournoi": e.get("tournoi"), "votes_hall": e.get("votes_hall"), "jetons": e.get("jetons"),
               "courantes": (e.get("t") or {}).get("courantes"), "blinds": (e.get("t") or {}).get("blinds"),
               "mises": (e.get("t") or {}).get("mises")}
              if salon.get("jeu") == "casino" else None,
        # Pichenette FC : equipes, score, positions et visees, pour jouer depuis les pages.
        "pf": {"equipes": e.get("equipes"), "spectateurs": e.get("spectateurs"), "score": e.get("score"),
               "palets": e.get("palets"), "balle": e.get("balle"), "visees": e.get("visees"),
               "prets": e.get("prets"), "tour": e.get("tour"), "gorgees": e.get("gorgees"),
               "formations": e.get("formations"), "buts_victoire": e.get("buts_victoire"),
               "mode": e.get("mode"), "reserves": e.get("reserves"), "effets": e.get("effets"),
               "pastille": e.get("pastille"), "activations": e.get("activations")}
              if salon.get("jeu") == "pichenette" else None,
    }


@serveur.app.get("/test/pf_preparer/{code}")
async def pf_preparer(code: str):
    """Pichenette FC : bouchon devant la cage des Brunes, une capsule des Blondes juste derriere,
    les autres capsules sur les cotes, pour marquer a coup sur depuis une page."""
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "pichenette" or e.get("phase") != "visee":
        return {"ok": False}
    async with serveur.verrou(salon):
        e["palets"] = ([[-0.4, -0.6 + 0.15 * k] for k in range(4)] + [[0.0, 0.42]]
                       + [[0.4, 0.6 - 0.15 * k] for k in range(5)])
        e["balle"] = [0.0, 0.6]
        e["version"] += 1
        await serveur.pf_publier(code, [])
    return {"ok": True, "palet": 5}


@serveur.app.get("/test/pf_objets/{code}")
async def pf_objets(code: str, blondes: str = "", brunes: str = "", pastille: int = 0):
    """Pichenette FC, mode objets : remplit les reserves (identifiants separes par des virgules).
    pastille=1 : la tireuse juste devant la capsule 0 des Blondes, le reste sur les cotes."""
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "pichenette" or e.get("phase") != "visee" or e.get("mode") != "objets":
        return {"ok": False}
    async with serveur.verrou(salon):
        e["reserves"] = [[x for x in blondes.split(",") if x], [x for x in brunes.split(",") if x]]
        if pastille:
            e["palets"] = ([[0.0, -0.45]] + [[-0.4, -0.6 + 0.15 * k] for k in range(1, 5)]
                           + [[0.4, 0.6 - 0.15 * k] for k in range(5)])
            e["balle"] = [0.3, 0.55]
            e["pastille"] = [0.0, -0.25]
        e["version"] += 1
        await serveur.pf_publier(code, [])
    return {"ok": True}


@serveur.app.get("/test/mm_sonner/{code}")
async def mm_sonner(code: str):
    """Le Mime du comptoir : le chrono en cours arrive au bout."""
    import time
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "mime" or e.get("echeance") is None:
        return {"ok": False}
    async with serveur.verrou(salon):
        e["echeance"] = time.time()
        serveur.mm_programmer(code)
    return {"ok": True}


@serveur.app.get("/test/pb_sonner/{code}")
async def pb_sonner(code: str):
    """Le Petit Bac : le chrono en cours arrive au bout."""
    import time
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "petitbac" or e.get("echeance") is None:
        return {"ok": False}
    async with serveur.verrou(salon):
        e["echeance"] = time.time()
        serveur.pb_programmer(code)
    return {"ok": True}


@serveur.app.get("/test/en_echeance/{code}/{secondes}")
async def en_echeance(code: str, secondes: float):
    """Les Encheres : le chrono en cours sonne dans `secondes` (0 : maintenant)."""
    import time
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "encheres" or e.get("echeance") is None:
        return {"ok": False}
    async with serveur.verrou(salon):
        e["echeance"] = time.time() + secondes
        serveur.encheres.en_programmer(code)
    return {"ok": True}


@serveur.app.get("/test/po_echeance/{code}/{secondes}")
async def po_echeance(code: str, secondes: float):
    """Le Poste-frontiere : le chrono en cours sonne dans `secondes` (0 : maintenant)."""
    import time
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "poste" or e.get("echeance") is None:
        return {"ok": False}
    async with serveur.verrou(salon):
        e["echeance"] = time.time() + secondes
        serveur.poste.po_programmer(code)
    return {"ok": True}


@serveur.app.get("/test/cu_echeance/{code}/{secondes}")
async def cu_echeance(code: str, secondes: float):
    """Le Curseur : le chrono en cours sonne dans `secondes` (0 : maintenant)."""
    import time
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "curseur" or e.get("echeance") is None:
        return {"ok": False}
    async with serveur.verrou(salon):
        e["echeance"] = e["limite"] = time.time() + secondes
        serveur.curseur.cu_programmer(code)
    return {"ok": True}


@serveur.app.get("/test/cf_regler/{code}/{quoi}/{valeur}")
async def cf_regler(code: str, quoi: str, valeur: str):
    """
    Le Coup de feu : « fin » (la phase s arrete dans tant de secondes), « imprevu » (celui-ci, dans une
    demi-seconde), « imprevus » (la liste du service a venir), « caisse » (des euros), « service » (0 : le premier)
    ou « patience » (des secondes en plus par commande).
    """
    import time
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "coupdefeu":
        return {"ok": False}
    async with serveur.verrou(salon):
        if quoi == "fin":
            e["fin_phase"] = e["echeance"] = time.time() + float(valeur)
        elif quoi == "imprevu":
            e["agenda"].append([time.time() + 0.5, valeur])
            e["echeance"] = min(e["echeance"], time.time() + 0.5)
        elif quoi == "imprevus":
            e["imprevus"] = valeur.split(",")
        elif quoi in ("caisse", "service"):
            e[quoi] = int(valeur)
        elif quoi == "patience":
            for c in filter(None, e["commandes"]):
                c["fin"] += float(valeur)
        e["version"] += 1
        await serveur.coupdefeu.cf_publier(code, [])
    return {"ok": True}


@serveur.app.get("/test/ca_echeance/{code}/{secondes}")
async def ca_echeance(code: str, secondes: float):
    """Le Casse : le chrono en cours sonne dans `secondes` (0 : maintenant)."""
    import time
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "casse" or e.get("echeance") is None:
        return {"ok": False}
    async with serveur.verrou(salon):
        e["echeance"] = time.time() + secondes
        serveur.casse.ca_programmer(code)
    return {"ok": True}


@serveur.app.get("/test/ca_partage/{code}/{lots}")
async def ca_partage(code: str, lots: int):
    """Le Casse : tout le monde dans la salle, au partage, avec tant de lots sur la table."""
    import time
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "casse":
        return {"ok": False}
    async with serveur.verrou(salon):
        genres = [x["id"] for x in serveur.casse.CA_CONFIG["lots"]]
        maintenant = time.time()
        e.update(phase="partage", obstacles=[], jauge=0, mains=None, echeance=maintenant + 600, fin_phase=maintenant + 600,
                 dedans=[True] * e["nb_joueurs"], montres=[None] * e["nb_joueurs"], version=e["version"] + 1,
                 table=[{"id": i, "genre": genres[i % len(genres)], "valeur": 3 + i % 5} for i in range(lots)])
        await serveur.casse.ca_publier(code, [])
    return {"ok": True}


@serveur.app.get("/test/bo_meche/{code}/{secondes}")
async def bo_meche(code: str, secondes: float):
    """La Bombe : explose dans tant de secondes (ou passe a la suite, entre deux bombes)."""
    import time
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "bombe" or e["phase"] == "fin":
        return {"ok": False}
    async with serveur.verrou(salon):
        if e["phase"] == "meche":
            e["explose_a"] = time.time() + secondes
            e["limite"] = e["explose_a"] + 8
        else:
            e["echeance"] = time.time() + secondes
        serveur.bo_programmer(code)
    return {"ok": True}


@serveur.app.get("/test/bo_mot/{code}")
async def bo_mot(code: str):
    """La Bombe : un mot qui irait."""
    from bombe_mots import un_mot
    e = serveur.salons[code]["etat"]
    return {"mot": un_mot(e["syllabe"], e["dits"]) if e["syllabe"] else None}


@serveur.app.get("/test/cs_avancer/{code}/{secondes}")
async def cs_avancer(code: str, secondes: float):
    """Casino : avance le chrono du tournoi, sans attendre les 20 minutes."""
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "casino" or not e.get("tournoi") or e["tournoi"]["fin"] is None:
        return {"ok": False}
    async with serveur.verrou(salon):
        e["tournoi"]["debut"] -= secondes
        e["tournoi"]["fin"] -= secondes
        if e["phase"] == "hall":
            e["echeance"] = e["tournoi"]["fin"]
        e["version"] += 1
        await serveur.cs_publier(code, [])
    return {"ok": True}


@serveur.app.get("/test/tr_preparer/{code}")
async def tr_preparer(code: str):
    """La Tournee : des objets dans les poches et le deuxieme joueur juste avant une boutique,
    pour essayer les objets et la boutique depuis les pages."""
    import tournee
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "tournee" or e.get("phase") != "des":
        return {"ok": False}
    cases = tournee.TR_PLATEAUX[e["plateau"]]["cases"]
    boutique = [c["id"] for c in cases if c["type"] == "boutique"][0]
    avant = [c["id"] for c in cases if c["suivants"] == [boutique]][0]
    n = e["nb_joueurs"]
    e["objets"] = [["double", "bouclier"]] + [[] for _ in range(n - 1)]
    if n > 2:
        e["objets"][2] = ["pickpocket"]
    e["pieces"] = [40] * n
    e["positions"][1] = avant
    import time as _t
    e["echeance"] = _t.time() + tournee._D["des"]   # le temps d essayer les objets depuis des pages lentes
    e["version"] += 1
    await serveur.tr_publier(code, [])
    return {"ok": True, "boutique": boutique}


@serveur.app.get("/test/tr_duel/{code}/{jeu}")
async def tr_duel(code: str, jeu: str):
    """La Tournee : tout de suite un duel entre les deux premiers joueurs, au jeu demande, puis le
    troisieme distribue des gorgees."""
    import time as _t
    import tournee
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "tournee" or e.get("phase") != "des" or e["nb_joueurs"] < 3:
        return {"ok": False}
    async with serveur.verrou(salon):
        tous = tournee._DUEL["jeux"]
        tournee._DUEL["jeux"] = [d for d in tous if d["id"] == jeu]
        e["duels"], e["a_distribuer"], e["pieces"] = [[0, 1]], {"2": 2}, [10] * e["nb_joueurs"]
        ev = []
        try:
            tournee._apres_deplacement(e, ev, _t.time())
        finally:
            tournee._DUEL["jeux"] = tous
        e["version"] += 1
        await serveur.tr_publier(code, ev)
    return {"ok": True}


@serveur.app.get("/test/tr_minijeu/{code}/{jeu}")
async def tr_minijeu(code: str, jeu: str, equipes: int = 0, duree: int = 0):
    """La Tournee : tout de suite ce mini-jeu, chacun pour soi ou (equipes=1) en deux equipes.
    duree : en secondes, plus court que le vrai."""
    import time as _t
    import tournee
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "tournee" or e.get("phase") not in ("des", "resultats"):
        return {"ok": False}
    async with serveur.verrou(salon):
        tous, proba = tournee.TR_MINIJEUX, tournee._M["proba_equipes"]
        tournee.TR_MINIJEUX, tournee._M["proba_equipes"] = [dict(m, duree=duree or m["duree"]) for m in tous if m["id"] == jeu], equipes
        ev = []
        try:
            tournee._lancer_minijeu(e, ev, _t.time())
        finally:
            tournee.TR_MINIJEUX, tournee._M["proba_equipes"] = tous, proba
        e["version"] += 1
        await serveur.tr_publier(code, ev)
    return {"ok": True, "graine": e["minijeu"]["graine"], "equipes": e["minijeu"]["equipes"]}


@serveur.app.get("/test/ec_minijeu/{code}/{jeu}")
async def ec_minijeu(code: str, jeu: str, duree: int = 0):
    """Epreuves eclair : l epreuve suivante, tout de suite, avec ce mini-jeu. duree : en secondes, plus court que le vrai.
    Ensuite, les resultats attendent les appuis : sur une machine lente, l epreuve suivante partirait toute seule."""
    import time as _t
    import eclair
    from jeux import eclair as eclair_en_ligne
    salon = serveur.salons.get(code)
    e = (salon or {}).get("etat")
    if not e or salon.get("jeu") != "eclair" or e.get("phase") not in ("presentation", "resultats") \
            or e["epreuve"] >= e["nb_epreuves"]:
        return {"ok": False}
    async with serveur.verrou(salon):
        eclair._D.update(resultats=120, manche=120)
        tirer = eclair._tirer
        eclair._tirer = lambda etat, rng: dict(m := eclair._minijeu(jeu), duree=duree or m["duree"])
        try:
            eclair._lancer_epreuve(e, _t.time())
        finally:
            eclair._tirer = tirer
        e["version"] += 1
        await eclair_en_ligne.ec_publier(code, [])
    return {"ok": True, "graine": e["minijeu"]["graine"], "equipes": e["minijeu"]["equipes"]}


@serveur.app.get("/test/couper/{code}/{nom}")
async def couper(code: str, nom: str):
    """Ferme la connexion d un joueur, comme une coupure reseau."""
    salon = serveur.salons.get(code)
    for j in (salon or {}).get("joueurs", []):
        if j["nom"] == nom and j.get("ws") is not None:
            await serveur.fermer(j["ws"], 1001)
            return {"coupe": True}
    return {"coupe": False}


@serveur.app.get("/test/mt_balle/{code}")
async def mt_balle(code: str):
    """Cal 12 : le prochain tir de chacun sera la balle, pour finir vite une partie."""
    e = serveur.salons[code]["etat"]
    e["balles"] = list(e["tirs"])
    return {"ok": True}


@serveur.app.get("/test/empreinte/{code}")
async def empreinte(code: str):
    """L etat complet de la partie, en texte : il change a chaque coup joue."""
    import json as _j
    e = (serveur.salons.get(code) or {}).get("etat")
    return {"empreinte": _j.dumps({k: v for k, v in (e or {}).items() if k not in ("version", "message", "echeance", "partis")},
                                  default=str, sort_keys=True)}


@serveur.app.get("/test/oublier/{code}")
async def oublier(code: str):
    """Comme un redemarrage du serveur : le salon disparait et les connexions tombent."""
    salon = serveur.salons.pop(code, None)
    if salon is None:
        return {"ok": False}
    serveur.arreter_minuteurs(salon)
    for j in list(salon["joueurs"]):
        if j.get("ws") is not None:
            await serveur.fermer(j["ws"], 1012)
    return {"ok": True}


@serveur.app.get("/test/lg_role/{code}/{index}/{role}")
async def lg_role(code: str, index: int, role: str):
    """Reserve aux tests : donne une autre carte a un joueur du Loup-Garou (pour voir chaque panneau)."""
    salon = serveur.salons.get(code)
    etat = (salon or {}).get("etat")
    if not etat or salon.get("jeu") != "loupgarou" or role not in __import__("loupgarou").LG_ROLES:
        return {"ok": False}
    async with serveur.verrou(salon):
        etat["roles"][index] = role
        etat["convertis"][index] = False
        etat["vampires"][index] = role == "vampire"
        if role == "infect":
            etat["infection"] = True
        if role == "renard":
            etat["renard_actif"] = True          # le vrai Renard a pu perdre son flair
        if etat["phase"] == "nuit":
            __import__("loupgarou")._accord_meute(etat)   # la meute a pu perdre ou gagner un membre
        await serveur.lg_publier(code, [])
    return {"ok": True}


# La Tournee : une boutique longue, pour que les pages lentes (trois navigateurs 3D) l affichent.
import tournee  # noqa: E402
tournee._D["boutique"] = float(os.environ.get("TR_BOUTIQUE", "60"))
tournee._D["des"] = float(os.environ.get("TR_DES", "60"))


# Pichenette FC : sur une machine d essai lente (4 scenes 3D sans carte graphique), le chrono
# de visee passerait avant que les pages aient fini de viser.
import mime  # noqa: E402
mime._D["tour"] = float(os.environ.get("MM_TOUR", "300"))
import pichenette  # noqa: E402
pichenette._D["visee"] = float(os.environ.get("PF_VISEE", "300"))
pichenette._D["formation"] = float(os.environ.get("PF_FORMATION", "300"))
pichenette._D["formation_reprise"] = pichenette._D["formation"]
pichenette._M["duree"] = float(os.environ.get("PF_MATCH", "3600"))


if os.environ.get("LG_NUIT"):
    # Loup-Garou : une nuit longue, pour passer chaque panneau de role en revue.
    import loupgarou  # noqa: E402
    loupgarou._D["nuit"] = float(os.environ["LG_NUIT"])


# --- Enquete : crediter des PE sans jouer, et chrono d archive raccourci ---
import enquete  # noqa: E402

# Mode demo : un PE a chaque tour de bots. Au rythme normal (un tirage a 1 chance sur 6 toutes les
# 15 s), le test solo echouait par malchance une fois sur vingt.
enquete.CONFIG["vitesses"]["demo"]["pe_auto_heure"] = 240

# Grande Soiree : GS_JEU, GS_PAUSE, GS_PODIUM, GS_ARRET_MAX, GS_FIN_JEU (secondes) raccourcissent une soiree a regarder ou a tester.
# GS_SANS_CHOIX : le programme se joue tel quel, pour les tests qui attendent un jeu precis.
if os.environ.get("GS_SANS_CHOIX"):
    grande_soiree.CONFIG["choix"]["jeux"] = 1
for _nom in ("jeu", "vols", "choix", "pause", "podium", "arret_max", "fin_jeu", "rejouer_min"):
    if os.environ.get("GS_" + _nom.upper()):
        grande_soiree.CONFIG["durees"][_nom] = float(os.environ["GS_" + _nom.upper()])
        if _nom == "jeu":
            for _jeu in grande_soiree.CONFIG["jeux"].values():
                _jeu.pop("duree", None)

if os.environ.get("ENQ_RAPIDE"):
    for v in enquete.CONFIG["vitesses"].values():
        v["timer_consultation"] = 6
        v["delai_sabotage"] = 3
    enquete.CONFIG["sabotage"]["delai_annonce"] = [1, 2]
    enquete.CONFIG["sabotage"]["delai_publication"] = [1, 2]


@serveur.app.get("/test/gs_finir/{code}")
async def gs_finir(code: str):
    """Grande Soiree : le jeu en cours s arrete et se classe tout de suite."""
    from jeux import classement
    async with serveur.verrou(serveur.salons[code]):
        await classement.forcer(code)
    return {"ok": True}


@serveur.app.get("/test/pe/{code}/{nom}/{n}")
async def crediter(code: str, nom: str, n: int):
    soiree = serveur.soiree_de(code)
    couche = serveur.couches.get(soiree, {}).get("enq")
    if couche is None:
        return {"ok": False}
    async with serveur.verrou_soiree(soiree):
        ev = enquete.crediter_pe(couche.etat, nom, n, "menteur", "victoire")
        await couche._publier(serveur._contexte(soiree, couche), ev)
    return {"ok": True}


@serveur.app.get("/test/temoin/{code}")
async def temoin(code: str):
    """Reserve aux tests : declenche tout de suite un Temoin anonyme. Renvoie le joueur servi."""
    soiree = serveur.soiree_de(code)
    couche = serveur.couches.get(soiree, {}).get("enq")
    if couche is None:
        return {"nom": None}
    async with serveur.verrou_soiree(soiree):
        import time as _t
        ev = enquete.temoin_anonyme(couche.etat, _t.time())
        await couche._publier(serveur._contexte(soiree, couche), ev)
    return {"nom": ev[0]["a"] if ev else None}


@serveur.app.get("/test/evenement/{code}/{type_}")
async def evenement(code: str, type_: str):
    """Reserve aux tests : demarre tout de suite un evenement d ambiance."""
    soiree = serveur.soiree_de(code)
    couche = serveur.couches.get(soiree, {}).get("enq")
    if couche is None:
        return {"ok": False}
    async with serveur.verrou_soiree(soiree):
        import time as _t
        couche.etat["evenement"] = None
        ev = enquete.demarrer_evenement(couche.etat, type_, _t.time())
        await couche._publier(serveur._contexte(soiree, couche), ev)
    serveur._apres_couche(soiree, couche)
    return {"ok": True, "evenement": couche.etat["evenement"]}


@serveur.app.get("/test/bots/{code}/{tours}")
async def bots(code: str, tours: int):
    """Reserve aux tests : fait jouer les joueurs fictifs (avec des PE en poche) plusieurs tours."""
    soiree = serveur.soiree_de(code)
    couche = serveur.couches.get(soiree, {}).get("enq")
    if couche is None:
        return {"ok": False}
    import time as _t
    import random as _r
    async with serveur.verrou_soiree(soiree):
        ev = []
        for _ in range(tours):
            for j in couche.etat["joueurs"]:
                if j.get("bot"):
                    enquete._perso(couche.etat, j["nom"])["pe"] += 3
                    ev += enquete.jouer_bot(couche.etat, j["nom"], _t.time(), _r.Random())
        await couche._publier(serveur._contexte(soiree, couche), ev)
    return {"ok": True, "plis": sum(len(enquete._perso(couche.etat, j["nom"])["archive"]) for j in couche.etat["joueurs"] if j.get("bot"))}


@serveur.app.get("/test/gs_poche/{code}/{nom}")
async def gs_poche(code: str, nom: str, objets: str = "", pieces: int = -1, etoiles: int = -1, evenement: str = ""):
    """Grande Soiree : la poche d un joueur (objets separes par des virgules), ses pieces, ses etoiles, l evenement."""
    import grande_soiree
    soiree = serveur.soiree_de(code)
    couche = serveur.couches.get(soiree, {}).get("gs")
    if couche is None:
        return {"ok": False}
    async with serveur.verrou_soiree(soiree):
        p = couche.etat["j"][grande_soiree.cle(nom)]
        p["objets"], p["objet"] = [x for x in objets.split(",") if x], None
        if pieces >= 0:
            p["pieces"] = pieces
        if etoiles >= 0:
            p["etoiles"] = etoiles
        couche.etat["evenement"] = evenement or couche.etat["evenement"]
        couche.etat["version"] += 1
        await couche._montrer(serveur._contexte(soiree, couche))
    return {"ok": True}


@serveur.app.get("/test/solution/{code}")
async def solution(code: str):
    """Reserve aux tests : la solution secrete de l enquete."""
    couche = serveur.couches.get(serveur.soiree_de(code), {}).get("enq")
    return couche.etat["solution"] if couche else {}


if __name__ == "__main__":
    uvicorn.run(serveur.app, host="127.0.0.1", port=8000, log_level="warning")
