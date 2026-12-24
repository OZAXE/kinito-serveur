"""
Le direct entre telephones : voir les autres jouer pendant qu on joue.

Chaque telephone envoie de temps en temps ou il en est ; le serveur garde le
DERNIER etat de chacun et le distribue aux autres, regroupe. Rien ne passe par
l etat du jeu : ni version, ni minuteur, ni nouvel envoi de la partie.

Un wifi qui rame ne gene personne : un telephone qui n a pas fini de recevoir
le paquet precedent saute les suivants, puis recoit d un coup le plus recent.

Message (dans les deux sens, le type est celui du jeu, ex. « tr_direct ») :
  telephone -> serveur : {"cle": manche, "b": {...}, "o": {...}}
  serveur -> telephone : {"cle": manche, "j": {"0": {"b": {...}, "o": {...}}, ...}}
  - cle : la manche en cours ; un message en retard d une manche est ignore ;
  - b : ce qu affiche la bande des joueurs (score, avancee) ;
  - o : l objet libre du mini-jeu (la corde, le Patron...).
"""
import asyncio
import math

from jeux.table import envoyer, salons

PAUSE = 0.15          # secondes entre deux distributions
CLES_MAX = 12
TEXTE_MAX = 24
LISTE_MAX = 12


def _simple(v):
    if isinstance(v, bool):
        return True
    if isinstance(v, (int, float)):
        return abs(v) <= 1e9 if isinstance(v, int) else math.isfinite(v)
    return isinstance(v, str) and len(v) <= TEXTE_MAX


def nettoyer(objet):
    """Un petit objet plat ; None s il n en est pas un. Les valeurs refusees sont retirees."""
    if not isinstance(objet, dict):
        return None
    propre = {}
    for k, v in objet.items():
        if len(propre) >= CLES_MAX:
            break
        if len(k) <= TEXTE_MAX and (_simple(v) or (isinstance(v, list) and len(v) <= LISTE_MAX and all(map(_simple, v)))):
            propre[k] = v
    return propre


def _direct(salon, cle):
    """Le direct de cette manche (celui de la manche d avant est oublie)."""
    d = salon.get("direct")
    if d is None or d["cle"] != cle:
        d = salon["direct"] = {"cle": cle, "joueurs": {}, "a_dire": {}, "occupes": set(), "tache": None}
    return d


def lire(salon, cle):
    """Le dernier objet libre de chaque joueur dans cette manche : {index: objet}."""
    d = salon.get("direct")
    if d is None or d["cle"] != cle:
        return {}
    return {i: e["o"] for i, e in d["joueurs"].items() if "o" in e}


def publier(code_salon, type_msg, cle, index, bande=None, objet=None):
    """Range l etat d un joueur et previent les autres (sans attendre les envois)."""
    salon = salons.get(code_salon)
    if not salon:
        return
    d = _direct(salon, cle)
    e = d["joueurs"].setdefault(index, {})
    if bande is not None:
        e["b"] = bande
    if objet is not None:
        e["o"] = objet
    for j in salon["joueurs"]:
        if j["index"] != index and not j.get("bot") and not j.get("parti"):
            d["a_dire"].setdefault(j["index"], set()).add(index)
    if d["tache"] is None or d["tache"].done():
        d["tache"] = asyncio.create_task(_distribuer(code_salon, salon, d, type_msg))


def recevoir(code_salon, joueur, message, cle):
    """Un telephone dit ou il en est. Un message d une autre manche ne compte pas."""
    if message.get("cle") != cle:
        return
    bande, objet = nettoyer(message.get("b")), nettoyer(message.get("o"))
    if bande is not None or objet is not None:
        publier(code_salon, message["type"], cle, joueur["index"], bande, objet)


async def rattraper(salon, joueur, type_msg, cle):
    """Tout ce qu on sait de la manche, pour un telephone qui revient (le sien compris)."""
    d = salon.get("direct")
    if d is not None and d["cle"] == cle and d["joueurs"]:
        await envoyer(joueur, {"type": type_msg, "cle": cle, "j": {str(i): e for i, e in d["joueurs"].items()}})


async def _distribuer(code_salon, salon, d, type_msg):
    async def dire(joueur, index, message):
        try:
            await envoyer(joueur, message)
        finally:
            d["occupes"].discard(index)

    envois = set()     # gardes en vie jusqu a leur fin
    while d["a_dire"] and salons.get(code_salon) is salon and salon.get("direct") is d:
        for joueur in list(salon["joueurs"]):
            i = joueur["index"]
            if i in d["occupes"] or i not in d["a_dire"]:
                continue
            qui = d["a_dire"].pop(i)
            if joueur.get("parti"):
                continue
            d["occupes"].add(i)
            t = asyncio.create_task(dire(joueur, i, {
                "type": type_msg, "cle": d["cle"], "j": {str(k): d["joueurs"][k] for k in sorted(qui)}}))
            envois.add(t)
            t.add_done_callback(envois.discard)
        # Un joueur retire de la table ne doit pas faire tourner cette boucle pour rien.
        presents = {j["index"] for j in salon["joueurs"]}
        for i in [i for i in d["a_dire"] if i not in presents]:
            del d["a_dire"][i]
        await asyncio.sleep(PAUSE)
