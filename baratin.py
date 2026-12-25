"""
Moteur de regles du Baratin (fausses reponses, prefixe ba_).

Meme principe que justepinte.py : moteur PUR, sans reseau ni horloge implicite.
Chaque action prend l etat (un dict JSON) et renvoie les messages a envoyer,
{"a": index ou None pour tous, "msg": {...}}. Chiffres : baratin_config.json,
questions : baratin_questions.py.

Regles :
  - Une manche = une phrase vraie et absurde, avec un trou. Phase « ecriture » :
    chacun invente en secret de quoi le remplir.
  - Il ecrit la VRAIE reponse sans le savoir ? On le lui dit, a lui seul : il
    marque 3 points, ne votera pas, et doit encore inventer un mensonge. Le
    nombre d envois est limite, sinon il suffirait d essayer pour la trouver.
  - Deux mensonges pareils n en font qu un, avec deux auteurs.
  - Peu de reponses : la maison ajoute ses propres mensonges.
  - Phase « vote » : la vraie reponse est melangee aux fausses, chacun cherche
    la vraie (jamais la sienne). Vraie trouvee : 2 points. Chaque joueur piege
    donne 1 point a l auteur, et boit (doses : `gorgees` tous les `coups` pieges).
  - Phase « revelation » : qui a ecrit quoi, qui s est fait avoir. Celui qui a
    piege le plus de monde (2 au moins) distribue des gorgees.
  - Fin : le dernier au classement boit.

Secret jusqu a la revelation : la vraie reponse, les auteurs, les votes. Pendant
le vote, l etat public ne donne que les textes, dans un ordre tire au hasard.
"""
import json
import os
import random

import suivi
from baratin_questions import BA_CATEGORIES, BA_REPONSE_MAX, cle, est_vraie, pareil, questions
from distribution import dire_distribution, lire_distribution
from doses import gorgees_dues, lire_doses
from scrutin import rallonge

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "baratin_config.json"), encoding="utf-8") as _f:
    BA_CONFIG = json.load(_f)

BA_JOUEURS_MIN = BA_CONFIG["joueurs"]["min"]
BA_JOUEURS_MAX = BA_CONFIG["joueurs"]["max"]
_D = BA_CONFIG["delais"]
_P = BA_CONFIG["points"]


# =============================================================
# OUTILS
# =============================================================
def _tous(msg):
    return {"a": None, "msg": msg}


def _prive(i, msg):
    return {"a": i, "msg": msg}


def _erreur(i, texte):
    return [_prive(i, {"type": "erreur", "message": texte})]


def _presents(etat):
    return [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]


def _question(etat):
    return etat["tirage"][etat["manche"]]


def presenter(texte):
    """Toutes les reponses s ecrivent de la meme facon : la ponctuation ou la majuscule trahirait la vraie."""
    if not isinstance(texte, str):
        return ""
    t = " ".join("".join(c if c.isprintable() else " " for c in texte).split())
    t = t.strip(" .…\"")[:BA_REPONSE_MAX].strip()
    return t[:1].upper() + t[1:]


# =============================================================
# CREATION
# =============================================================
def ba_initialiser(noms, maintenant, manches=None, categories=None, deja=None, doses=None):
    n = len(noms)
    if isinstance(manches, bool) or manches not in BA_CONFIG["manches"]["choix"]:
        manches = BA_CONFIG["manches"]["defaut"]
    cats = [c for c in (categories or []) if isinstance(c, str) and c in BA_CATEGORIES] or list(BA_CATEGORIES)
    # Des questions pas encore posees ce soir. Sinon on repart du paquet entier.
    deja = [d for d in (deja or []) if isinstance(d, str)]
    banque = questions(cats)
    neuves = [q for q in banque if cle(q) not in deja]
    if len(neuves) < manches:
        deja = [d for d in deja if d not in {cle(q) for q in banque}]
        neuves = banque
    tirage = random.sample(neuves, manches)
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "categories": cats,
        "nb_manches": manches,
        "tirage": [list(q) for q in tirage],      # SECRET
        "deja": deja + [cle(q) for q in tirage],
        "manche": 0,
        "phase": "ecriture",
        "suivants": [False] * n,
        "points": [0] * n,
        "gorgees": [0] * n,
        "pieges": [0] * n,           # joueurs pieges depuis le debut
        "eus": [0] * n,              # fois ou il est tombe dans un piege
        "record": [0] * n,           # joueurs pieges en une seule manche
        "doses": lire_doses(BA_CONFIG["gorgees"], {"doses": doses}),
        "final": None,
        "echeance": None,
        "message": "Première question : invente un mensonge crédible !",
    }
    _ouvrir_ecriture(etat, maintenant)
    return etat


def _ouvrir_ecriture(etat, maintenant):
    etat.update(
        phase="ecriture",
        mensonges={},                # str(joueur) -> texte : SECRET
        envois={},                   # str(joueur) -> nombre d envois
        instants={},                 # str(joueur) -> heure du mensonge (departage les baratineurs)
        trouveurs=[],                # ont ecrit la vraie reponse : SECRET
        dispenses=[],                # arrives en route : rien a boire pour ce qu ils n ont pas pu faire
        reponses=[],                 # au vote : [{texte, vraie, auteurs}], dans l ordre affiche : SECRET
        votes={},                    # str(joueur) -> numero de reponse : SECRET
        barrees={},                  # str(joueur) -> reponses barrees par l objet « Le tuyau »
        resultat=None,
        suivants=[False] * etat["nb_joueurs"],
    )
    _armer(etat, maintenant)


# =============================================================
# ETAT PUBLIC ET PARTIE PRIVEE
# =============================================================
def _fait(etat, i):
    """Ce que la phase attend de i est-il fait ?"""
    if etat["phase"] == "ecriture":
        return str(i) in etat["mensonges"]
    if etat["phase"] == "vote":
        return str(i) in etat["votes"] or i in etat["trouveurs"]
    return etat["suivants"][i]


def ba_etat_public(etat, maintenant):
    phase = etat["phase"]
    question = None
    if phase != "fin":
        q = _question(etat)
        question = {"categorie": q[0], "nom_categorie": BA_CATEGORIES.get(q[0], q[0]), "texte": q[1]}
        if phase == "revelation":
            question.update(reponse=q[2], info=q[5])      # telle quelle : elle complete la phrase
    return {
        "type": "ba_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": phase,
        "manche": min(etat["manche"] + 1, etat["nb_manches"]),
        "nb_manches": etat["nb_manches"],
        "categories": etat["categories"],
        "question": question,
        "reponses": [r["texte"] for r in etat["reponses"]] if phase == "vote" else [],
        "fait": [_fait(etat, i) for i in range(etat["nb_joueurs"])],
        "points": etat["points"],
        "gorgees": etat["gorgees"],
        "pieges": etat["pieges"] if phase in ("revelation", "fin") else None,
        "eus": etat["eus"],
        "doses": etat["doses"],
        "resultat": etat["resultat"] if phase == "revelation" else None,
        "final": etat["final"],
        "delai": None if etat["echeance"] is None else max(0, round(etat["echeance"] - maintenant)),
        "message": etat["message"],
    }


def ba_moi(etat, i):
    """Ce que i seul sait de la manche : son mensonge, son vote, et s il a ecrit la vraie reponse."""
    if etat["phase"] not in ("ecriture", "vote") or not 0 <= i < etat["nb_joueurs"]:
        return None
    return {
        "type": "ba_moi", "index": i, "manche": etat["manche"] + 1, "phase": etat["phase"],
        "mensonge": etat["mensonges"].get(str(i)),
        "envois": BA_CONFIG["envois"] - etat["envois"].get(str(i), 0),
        "trouve": presenter(_question(etat)[2]) if i in etat["trouveurs"] else None,
        "mienne": next((k for k, r in enumerate(etat["reponses"]) if i in r["auteurs"]), None),
        "vote": etat["votes"].get(str(i)),
        "barrees": etat["barrees"].get(str(i), []),
    }


# =============================================================
# DEROULEMENT
# =============================================================
def _ouvrir_vote(etat, ev, maintenant):
    q = _question(etat)
    fausses = []
    for j, texte in sorted(etat["mensonges"].items(), key=lambda x: etat["instants"][x[0]]):
        meme = next((r for r in fausses if pareil(r["texte"], texte)), None)
        if meme:
            meme["auteurs"].append(int(j))
        else:
            fausses.append({"texte": texte, "vraie": False, "auteurs": [int(j)]})
    for texte in random.sample(q[4], len(q[4])):
        if len(fausses) + 1 >= BA_CONFIG["reponses_min"]:
            break
        if not any(pareil(r["texte"], texte) for r in fausses):
            fausses.append({"texte": presenter(texte), "vraie": False, "auteurs": []})
    etat["reponses"] = fausses + [{"texte": presenter(q[2]), "vraie": True, "auteurs": []}]
    random.shuffle(etat["reponses"])
    etat["phase"] = "vote"
    etat["message"] = "Où est la vraie réponse ?"
    ev.extend(_prive(i, ba_moi(etat, i)) for i in _presents(etat))
    _armer(etat, maintenant)


def _reveler(etat, ev, maintenant):
    n, doses = etat["nb_joueurs"], etat["doses"]
    reponses = [{**r, "votes": [int(j) for j, k in etat["votes"].items() if k == num]}
                for num, r in enumerate(etat["reponses"])]
    points, pieges, boit = [0] * n, [0] * n, [0] * n
    for r in reponses:
        for j in r["votes"]:
            if r["vraie"]:
                points[j] += _P["trouvee"]
            else:
                boit[j] += gorgees_dues(doses, etat["eus"][j], etat["eus"][j] + 1)
                etat["eus"][j] += 1
        for a in r["auteurs"]:
            pieges[a] = len(r["votes"])
            points[a] += _P["piege"] * len(r["votes"])
    for j in etat["trouveurs"]:
        points[j] += _P["ecrite"]
    # Celui qui a tout trouve n a rien rate, meme sans mensonge.
    sans = [j for j in _presents(etat) if j not in etat["dispenses"] and j not in etat["trouveurs"]
            and (str(j) not in etat["votes"] or str(j) not in etat["mensonges"])]
    for j in sans:
        boit[j] += doses["sans_reponse"]
    for j in range(n):
        etat["points"][j] += points[j]
        etat["gorgees"][j] += boit[j]
        etat["pieges"][j] += pieges[j]
        etat["record"][j] = max(etat["record"][j], pieges[j])
    # Le roi de la manche : le plus de victimes, puis le premier a avoir ecrit.
    rois = [j for j in _presents(etat) if pieges[j] >= BA_CONFIG["baratineur"] and pieges[j] == max(pieges)]
    roi = min(rois, key=lambda j: etat["instants"][str(j)]) if rois else None
    don = doses["distribue"]
    trouve = sorted([j for r in reponses if r["vraie"] for j in r["votes"]] + etat["trouveurs"])
    etat["resultat"] = {
        "manche": etat["manche"] + 1,
        "reponses": reponses,
        "ecrite_par": sorted(etat["trouveurs"]),
        "trouvee_par": trouve,
        "sans_reponse": sans,
        "points": points,
        "boit": boit,
        "roi": roi,
        "distribution": {"joueur": roi, "nb": don, "pour": None} if roi is not None and don else None,
    }
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    etat["phase"] = "revelation"
    etat["suivants"] = [False] * n
    noms = etat["noms"]
    if roi is not None:
        etat["message"] = f"{noms[roi]} a piégé {pieges[roi]} joueurs !"
    elif not trouve:
        etat["message"] = "Personne n'a trouvé la vraie réponse !"
    else:
        etat["message"] = "Trouvée par " + ", ".join(noms[j] for j in trouve) + "."
    ev.append(_tous({"type": "ba_revelation", "resultat": etat["resultat"]}))
    _armer(etat, maintenant)


def _manche_suivante(etat, ev, maintenant):
    etat["manche"] += 1
    if etat["manche"] >= etat["nb_manches"]:
        _terminer(etat, ev)
        return
    _ouvrir_ecriture(etat, maintenant)
    etat["message"] = "Dernière question !" if etat["manche"] == etat["nb_manches"] - 1 else f"Question {etat['manche'] + 1}."
    ev.extend(_prive(i, ba_moi(etat, i)) for i in _presents(etat))


def ba_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : la question en cours est la derniere."""
    ev = []
    if forcer and etat["phase"] != "fin":
        _terminer(etat, ev)
    elif etat["phase"] != "fin":
        etat["nb_manches"] = etat["manche"] + 1
        if etat["phase"] == "ecriture":
            etat["message"] = "Temps écoulé : dernière question !"
    etat["version"] += 1
    return ev


def _terminer(etat, ev):
    n, pts = etat["nb_joueurs"], etat["points"]
    meilleur, pire = max(pts), min(pts)
    gagnants = [j for j in range(n) if pts[j] == meilleur]
    derniers = [j for j in range(n) if pts[j] == pire and pire != meilleur]
    dose = etat["doses"]["fin_dernier"]
    for j in derniers:
        etat["gorgees"][j] += dose
    etat["final"] = {
        "classement": sorted(range(n), key=lambda j: (-pts[j], -etat["pieges"][j], j)),
        "gagnants": gagnants,
        "derniers": [{"joueur": j, "boit": dose} for j in derniers],
        "baratineurs": [j for j in range(n) if etat["pieges"][j] == max(etat["pieges"]) > 0],
    }
    etat["phase"] = "fin"
    etat["echeance"] = None
    etat["message"] = "Victoire de " + ", ".join(etat["noms"][j] for j in gagnants) + " !"
    ev.append(_tous({"type": "ba_fin", "final": etat["final"]}))


# =============================================================
# ACTIONS
# =============================================================
def _ecrire(etat, ev, i, message, maintenant):
    if etat["phase"] != "ecriture" or message.get("manche", etat["manche"] + 1) != etat["manche"] + 1:
        return _erreur(i, "Trop tard, les réponses sont déjà mélangées.")
    texte = presenter(message.get("texte"))
    if not texte:
        return _erreur(i, "Écris un mensonge, même un petit.")
    c = str(i)
    if etat["mensonges"].get(c) == texte:
        return []
    trouve = est_vraie(_question(etat), texte)
    if trouve and i in etat["trouveurs"]:
        return _erreur(i, "Ça, c'est encore la vraie réponse : invente autre chose.")
    # Un trouveur connait deja la verite : ses envois ne lui apprennent plus rien.
    if i not in etat["trouveurs"]:
        if etat["envois"].get(c, 0) >= BA_CONFIG["envois"]:
            return _erreur(i, "Tu as déjà changé d'avis assez de fois.")
        etat["envois"][c] = etat["envois"].get(c, 0) + 1
    if trouve:
        etat["trouveurs"].append(i)          # un mensonge deja envoye reste en jeu
    else:
        etat["mensonges"][c] = texte
        etat["instants"][c] = maintenant
    ev.append(_prive(i, ba_moi(etat, i)))
    if all(_fait(etat, j) for j in _presents(etat)):
        _ouvrir_vote(etat, ev, maintenant)
        if all(_fait(etat, j) for j in _presents(etat)):
            _reveler(etat, ev, maintenant)
    return ev


def _voter(etat, ev, i, message, maintenant):
    if etat["phase"] != "vote" or message.get("manche", etat["manche"] + 1) != etat["manche"] + 1:
        return _erreur(i, "Trop tard pour voter.")
    k = message.get("choix")
    if isinstance(k, bool) or not isinstance(k, int) or not 0 <= k < len(etat["reponses"]):
        return _erreur(i, "Choisis une des réponses.")
    if i in etat["trouveurs"]:
        return _erreur(i, "Tu connais déjà la vraie réponse : tu ne votes pas.")
    if i in etat["reponses"][k]["auteurs"]:
        return _erreur(i, "C'est ton propre mensonge !")
    if etat["votes"].get(str(i)) == k:
        return []
    etat["votes"][str(i)] = k
    ev.append(_prive(i, ba_moi(etat, i)))
    if all(_fait(etat, j) for j in _presents(etat)):
        _reveler(etat, ev, maintenant)
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "revelation" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if all(etat["suivants"][j] for j in _presents(etat)):
        _manche_suivante(etat, ev, maintenant)
    return ev


def _distribuer(etat, ev, i, message, maintenant):
    """Le roi de la manche donne ses gorgees a qui il veut."""
    if etat["phase"] != "revelation":
        return _erreur(i, "Trop tard pour distribuer.")
    d = etat["resultat"]["distribution"]
    if d is None or d["joueur"] != i or d["pour"] is not None:
        return []
    pour = lire_distribution(message.get("pour"), i, d["nb"], etat["partis"])
    if pour is None:
        return _erreur(i, f"Choisis à qui tu donnes {'ta gorgée' if d['nb'] == 1 else 'tes ' + str(d['nb']) + ' gorgées'}.")
    d["pour"] = pour
    for j in pour:
        etat["gorgees"][j] += 1
    etat["message"] = f"{etat['noms'][i]} distribue : {dire_distribution(pour, etat['noms'])}."
    ev.append(_tous({"type": "ba_distribution", "joueur": i, "pour": pour}))
    etat["echeance"] = max(etat["echeance"] or 0, maintenant + _D["apres_distribution"])
    return ev


BA_ACTIONS = {"ba_ecrire": _ecrire, "ba_voter": _voter, "ba_suivant": _suivant, "ba_distribuer": _distribuer}


def ba_action(etat, i, message, maintenant):
    fn = BA_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"]:
        return []
    ev = []
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] += 1
    return res


def ba_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « Le tuyau » : deux fausses reponses barrees, pour lui
    seul. Hors de BA_ACTIONS : seul jeux/objets.py l appelle, pour qui a l objet.
    """
    if etat["phase"] != "vote" or not 0 <= i < etat["nb_joueurs"]:
        return _erreur(i, "Garde-le pour quand il faut trouver la vraie réponse.")
    if i in etat["trouveurs"] or str(i) in etat["votes"]:
        return _erreur(i, "Tu as déjà ta réponse : garde-le pour une autre question.")
    fausses = [k for k, r in enumerate(etat["reponses"]) if not r["vraie"] and i not in r["auteurs"]]
    # Il en reste toujours une fausse a cote de la vraie.
    etat["barrees"][str(i)] = sorted(random.sample(fausses, min(BA_CONFIG["tuyau"], len(fausses) - 1)))
    etat["version"] += 1
    return [_prive(i, ba_moi(etat, i))]


# =============================================================
# MINUTEUR
# =============================================================
def _armer(etat, maintenant):
    phase = etat["phase"]
    duree = _D[phase] + _D.get(phase + "_par_reponse", 0) * len(etat["reponses"])
    attendus = any(not _fait(etat, j) for j in _presents(etat))
    etat["echeance"] = maintenant + (duree if attendus else _D["absent"])


def ba_prochaine_echeance(etat):
    return etat["echeance"]


def ba_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev = []
    {"ecriture": _ouvrir_vote, "vote": _reveler, "revelation": _manche_suivante}[etat["phase"]](etat, ev, maintenant)
    etat["version"] += 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def ba_ajouter_joueur(etat, nom, maintenant):
    """Un retardataire joue des la phase en cours, avec les points du dernier des presents."""
    points = [etat["points"][j] for j in _presents(etat)] or etat["points"]
    i = etat["nb_joueurs"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["suivants"].append(etat["phase"] == "revelation")
    etat["points"].append(min(points, default=0))
    for tableau in ("gorgees", "pieges", "eus", "record"):
        etat[tableau].append(0)
    if etat["resultat"]:
        etat["resultat"]["points"].append(0)
        etat["resultat"]["boit"].append(0)
    etat["dispenses"].append(i)
    etat["version"] += 1
    etat["message"] = nom + " rejoint la partie."
    if etat["phase"] in ("ecriture", "vote"):
        etat["echeance"] = max(etat["echeance"] or 0, maintenant + _D["arrivee"])


def ba_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    # Plus personne a attendre : on avance vite.
    if etat["phase"] != "fin" and all(_fait(etat, j) for j in _presents(etat)):
        etat["echeance"] = min(etat["echeance"] or maintenant, maintenant + _D["absent"])


def ba_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    phase = etat["phase"]
    if phase == "vote" and str(index) not in etat["mensonges"] and index not in etat["dispenses"]:
        etat["dispenses"].append(index)      # il n etait pas la pour ecrire
    if phase in ("ecriture", "vote") and not _fait(etat, index) and rallonge(etat, index, [phase, etat["manche"]]):
        etat["echeance"] = max(etat["echeance"] or 0, maintenant + _D["retour"])
