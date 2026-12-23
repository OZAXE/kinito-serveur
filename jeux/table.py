"""
Ce que tous les jeux partagent : les salons en memoire et l envoi des messages.
N importe rien de serveur.py, pour que les jeux puissent s en servir sans boucle.
"""
import asyncio
import json


# =============================================================
# STOCKAGE DES SALONS EN MEMOIRE
# Un dictionnaire qui associe un code de salon a son etat.
# Exemple : salons["ABCD"] = { "joueurs": [...], "etat": {...} }
# =============================================================
salons = {}

# Un envoi vers une connexion bloquee ne doit pas figer tout le salon.
DELAI_ENVOI = 5


def verrou(salon):
    """
    Un verrou par salon : les messages des joueurs, les arrivees et les
    departs sont traites un par un. Sans lui, deux evenements simultanes
    (un retour pendant une action, deux clics...) s entremelaient aux
    "await" et laissaient l etat a moitie modifie.
    """
    v = salon.get("verrou")
    if v is None:
        v = salon["verrou"] = asyncio.Lock()
    return v


def personne_a_table(salon):
    """Plus aucun humain present : les bots (mode test) ne retiennent pas le salon."""
    return all(j.get("parti") or j.get("bot") for j in salon["joueurs"])


def meme_prenom(a, b):
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def asseoir_spectateurs(salon, places, ajouter):
    """
    Assoit ceux qui attendent debout, dans l ordre d arrivee, tant qu il reste
    une place. Les spectateurs repartis entre-temps sont retires et les suivants
    renumerotes : sinon un seul spectateur (meme parti) decalait les index, et
    plus aucun arrivant ne pouvait s asseoir de la soiree.
    Renvoie True si quelqu un s est assis.
    """
    etat = salon["etat"]
    nb = etat["nb_joueurs"]
    debout = [j for j in salon["joueurs"][nb:] if not j.get("parti")]
    salon["joueurs"][nb:] = debout
    for k, j in enumerate(debout):
        j["index"] = nb + k
    libres = places - sum(1 for j in salon["joueurs"][:nb] if not j.get("parti"))
    assis = debout[:max(0, libres)]
    for j in assis:
        ajouter(etat, j["nom"])
    return bool(assis)


async def envoyer(joueur, message):
    """
    Envoie un message a un seul joueur, sans jamais lever d exception.
    Un envoi rate (connexion morte) ne doit pas interrompre l action du
    joueur qui l a declenche : avant, l exception remontait et coupait la
    connexion de CET autre joueur, au milieu de son tour.
    """
    ws = joueur.get("ws")
    if ws is None or joueur.get("parti"):
        return False
    try:
        await asyncio.wait_for(ws.send_text(json.dumps(message)), DELAI_ENVOI)
        return True
    except Exception:
        return False


async def diffuser(code_salon, message):
    """
    Envoie un message JSON a TOUS les joueurs d un salon.
    C est la fonction cle du multijoueur : quand quelque chose
    se passe, tout le monde est informe instantanement.
    """
    salon = salons.get(code_salon)
    if not salon:
        return
    # Un envoi rate ne marque plus la place comme vide : c etait fait sans
    # prevenir le jeu, et le depart n etait ensuite plus jamais traite
    # (le joueur restait attendu pour toujours). Le depart est detecte par
    # la fin de sa connexion, ou par le silence de ses battements de coeur.
    for joueur in list(salon["joueurs"]):
        if not joueur.get("parti"):
            await envoyer(joueur, message)


async def envoyer_indices(code_salon):
    """
    Renumerote les joueurs selon l ordre de la liste et envoie a chacun
    son propre index. Sans ca un client doit se reconnaitre a son prenom,
    ce qui casse des que deux joueurs portent le meme.
    """
    salon = salons.get(code_salon)
    if not salon:
        return
    en_partie = salon.get("etat") is not None
    for i, j in enumerate(salon["joueurs"]):
        # En pleine partie on ne renumerote pas : ca deplacerait le tour.
        if not en_partie:
            j["index"] = i
        if j.get("parti"):
            continue
        await envoyer(j, {
            "type": "ton_index",
            "index": j["index"],
            "nom": j["nom"],
            # Jeton de session : permet de retrouver sa place apres une
            # coupure, depuis n importe quel chemin (bouton, lien, code).
            "jeton": j.get("jeton"),
            # Le jeu qui tourne a la table : une page qui revient le sait
            # avant meme d avoir recu la partie (lente a arriver si le
            # reseau rame) et n affiche pas une salle d attente trompeuse.
            "jeu": salon.get("jeu"),
        })


async def bt_envoyer_prive(salon, index, message):
    """Envoie un message a un seul joueur (par son index)."""
    for joueur in salon["joueurs"]:
        if joueur["index"] == index:
            await envoyer(joueur, message)
            break


# Les resultats des parties vont aux couches (Enquete, Bingo), qui vivent dans
# serveur.py : il branche ici sa fonction au demarrage. Les jeux n ont ainsi
# pas besoin d importer serveur.py.
_signaler_aux_couches = None


def brancher_signal(fonction):
    global _signaler_aux_couches
    _signaler_aux_couches = fonction


async def signaler(code_salon, jeu, type_evt, gagnants=(), perdants=(), details=None):
    """Point d entree unique des jeux pour annoncer un resultat (voir serveur.signaler)."""
    if _signaler_aux_couches is not None:
        await _signaler_aux_couches(code_salon, jeu, type_evt, gagnants, perdants, details)
