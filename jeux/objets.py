"""
Les objets de la Grande Soiree propres a un jeu (« jeu » dans grande_soiree_config.json).

Le joueur active son objet pendant la pause d avant le jeu ; il le retrouve dans
la partie, dans salon["gs"]["objets"] : {prenom sans casse: {"id", "cible", "utilise"}}.
Deux sortes :
- a bouton : le joueur choisit quand s en servir (message « objet_jeu »). Le jeu
  met sa fonction dans ACTIONS[id] : async (code_salon, joueur, message) ->
  True si l objet a servi, sinon le texte du refus ;
- sans bouton (« bouton » : false) : le jeu le lit avec objet() et appelle
  utiliser() quand il s applique.
Hors Grande Soiree, objet() rend toujours None : le jeu ne change pas.
"""
from jeux.table import envoyer, salons

ACTIONS = {}


def _cle(nom):
    return " ".join(str(nom).split()).casefold()


def _joueur(salon, index):
    return next((j for j in salon["joueurs"] if j["index"] == index), None)


def _entree(salon, index):
    j = _joueur(salon, index)
    return ((salon.get("gs") or {}).get("objets") or {}).get(_cle(j["nom"])) if j is not None else None


def objet(salon, index):
    """L objet pas encore utilise de ce joueur pour cette partie, ou None."""
    e = _entree(salon, index)
    return e["id"] if e and not e["utilise"] else None


def cible(salon, index):
    """L index du joueur vise par l objet de ce joueur, ou None."""
    e = _entree(salon, index)
    if not e or not e.get("cible"):
        return None
    return next((j["index"] for j in salon["joueurs"] if _cle(j["nom"]) == e["cible"]), None)


async def montrer(salon, joueur):
    """Dit au joueur ou en est son objet (au lancement, a son retour, apres usage)."""
    e = _entree(salon, joueur["index"])
    if e:
        await envoyer(joueur, {"type": "objet_jeu", "objet": e["id"], "titre": e["titre"], "texte": e["texte"],
                               "bouton": e["bouton"], "utilise": e["utilise"]})


async def utiliser(code_salon, index):
    """L objet de ce joueur vient de servir."""
    salon = salons.get(code_salon)
    e = _entree(salon, index) if salon else None
    if e and not e["utilise"]:
        e["utilise"] = True
        await montrer(salon, _joueur(salon, index))


async def traiter(code_salon, joueur, message):
    """Le bouton de l objet."""
    salon = salons[code_salon]
    ident = objet(salon, joueur["index"])
    if salon.get("etat") is None or ident not in ACTIONS:
        return
    resultat = await ACTIONS[ident](code_salon, joueur, message)
    if resultat is True:
        await utiliser(code_salon, joueur["index"])
    elif isinstance(resultat, str):
        await envoyer(joueur, {"type": "gs_refus", "message": resultat})
