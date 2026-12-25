"""
Objets de la Grande Soiree qui se jouent PENDANT un jeu (les exploits, eux, sont dans X_rangs de chaque jeu).

Chaque jeu declare ici ses objets, avec la fonction qui les applique. La poche
des joueurs est tenue par la couche Grande Soiree : elle appelle jouer(), et
retire l objet s il a servi. Rien ici ne s active hors Grande Soiree.
"""
from jeux.table import envoyer, salons

# id -> {"jeu", "titre", "texte", "cible" (vise un joueur), "soi" (lui-meme compris), "secret" (la table n en sait rien)}
CATALOGUE = {}
_EFFETS = {}


def declarer(ident, jeu, titre, texte, effet, cible=False, soi=False, secret=False):
    """
    effet : async f(code_salon, joueur, cible), sous le verrou de la table. Rend None
    si l objet a servi, sinon la phrase du refus : l objet reste alors en poche.
    C est a elle de publier l etat du jeu s il change. cible : index du joueur vise, ou None.
    """
    CATALOGUE[ident] = {"jeu": jeu, "titre": titre, "texte": texte, "cible": cible, "soi": soi,
                        "secret": secret}
    _EFFETS[ident] = effet


async def jouer(code_salon, index, ident, cible=None):
    """
    Joue l objet du joueur index. cible : prenom ou index du joueur vise. Rend
    None s il a servi, sinon la phrase a lui montrer. Que le joueur possede
    l objet est verifie par l appelant.
    """
    salon = salons.get(code_salon)
    objet = CATALOGUE.get(ident) if isinstance(ident, str) else None
    if objet is None or not salon or not salon.get("etat") or salon.get("jeu") != objet["jeu"]:
        return "Cet objet ne sert pas dans ce jeu."
    joueur = next((j for j in salon["joueurs"] if j["index"] == index), None)
    if joueur is None or index >= salon["etat"]["nb_joueurs"]:
        return "Tu ne joues pas cette partie."
    if objet["cible"]:
        cible = _index_vise(salon, cible)
        if cible is None or (cible == index and not objet["soi"]):
            return "Choisis un autre joueur."
    else:
        cible = None
    return await _EFFETS[ident](code_salon, joueur, cible)


def _index_vise(salon, cible):
    for j in salon["joueurs"][:salon["etat"]["nb_joueurs"]]:
        if j.get("parti"):
            continue
        if cible == j["nom"] or (type(cible) is int and cible == j["index"]):
            return j["index"]
    return None


async def dire(joueur, texte):
    """Ce que l objet apprend a son joueur, et a lui seul."""
    await envoyer(joueur, {"type": "gs_objet_effet", "texte": texte})


async def appliquer(code_salon, evenements, publier):
    """Pour les jeux a moteur pur : la phrase du refus, ou None apres avoir publie les evenements."""
    if evenements and evenements[0]["msg"]["type"] == "erreur":
        return evenements[0]["msg"]["message"]
    await publier(code_salon, evenements)
    return None
