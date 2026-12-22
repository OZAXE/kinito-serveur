"""
Le tour d un joueur present qui ne fait rien (Kinito, Buckshot, BeerBattle).

Ces trois jeux n ont pas de chrono : un telephone pose allume sur la table
bloquait tout le monde sans limite. Le joueur attendu a DELAI_INACTIF secondes,
comptees depuis son dernier geste ; il est prevenu PREAVIS_INACTIF secondes
avant, puis son tour passe. Un joueur parti est saute par ailleurs, tout de suite.
"""
import asyncio
import os

from jeux.beerbattle import bb_attendu, bb_passer_inactif
from jeux.buckshot import bt_attendu, bt_passer_inactif
from jeux.kinito import kinito_attendu, kinito_passer_inactif
from jeux.table import bt_envoyer_prive, diffuser, personne_a_table, salons, verrou

DELAI_INACTIF = float(os.environ.get("DELAI_INACTIF", 90))
PREAVIS_INACTIF = min(20.0, DELAI_INACTIF / 2)

# jeu -> (index du joueur attendu ou None, passer son tour)
JEUX_SUIVIS = {
    "kinito": (kinito_attendu, kinito_passer_inactif),
    "buckshot": (bt_attendu, bt_passer_inactif),
    "beerbattle": (bb_attendu, bb_passer_inactif),
}


def _attente(salon):
    """Ce que la table attend : (joueur, phase), ou None si elle n attend personne en particulier."""
    etat = salon.get("etat")
    if etat is None or salon.get("jeu") not in JEUX_SUIVIS:
        return None
    index = JEUX_SUIVIS[salon["jeu"]][0](salon)
    return None if index is None else (index, etat["phase"])


def suivre_inactif(code_salon, joueur=None):
    """
    A appeler apres tout ce qui peut changer le joueur attendu. Le delai ne
    repart que si la table attend quelqu un d autre (ou une autre etape), ou si
    le joueur attendu vient d agir (joueur) : les gestes des autres ne lui
    donnent pas de temps en plus.
    """
    salon = salons.get(code_salon)
    if not salon:
        return
    attente = _attente(salon)
    tache = salon.get("inactif")
    en_cours = tache is not None and not tache.done()
    a_agi = joueur is not None and attente is not None and joueur["index"] == attente[0]
    if (en_cours and not a_agi and salon.get("inactif_attente") == attente
            and salon.get("inactif_etat") is salon.get("etat")):
        return
    if en_cours and tache is not asyncio.current_task():
        tache.cancel()
    salon["inactif_attente"] = attente
    salon["inactif_etat"] = salon.get("etat")
    salon["inactif"] = None if attente is None else asyncio.create_task(
        _minuteur_inactif(code_salon, salon, attente))


async def _minuteur_inactif(code_salon, salon, attente):
    index = attente[0]
    moi = asyncio.current_task()

    def perime():
        return salons.get(code_salon) is not salon or salon.get("inactif") is not moi or _attente(salon) != attente

    await asyncio.sleep(DELAI_INACTIF - PREAVIS_INACTIF)
    if perime():
        return
    await bt_envoyer_prive(salon, index, {"type": "tour_bientot_passe", "secondes": round(PREAVIS_INACTIF)})
    await asyncio.sleep(PREAVIS_INACTIF)
    if salons.get(code_salon) is not salon:
        return
    async with verrou(salon):
        if perime():
            return
        salon["inactif"] = None
        # Plus personne a table : le premier retour relance le delai.
        if personne_a_table(salon):
            return
        nom = next((j["nom"] for j in salon["joueurs"] if j["index"] == index), "?")
        await diffuser(code_salon, {"type": "tour_passe", "nom": nom, "index": index})
        await JEUX_SUIVIS[salon["jeu"]][1](code_salon, index)
        suivre_inactif(code_salon)
