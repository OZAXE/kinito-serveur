"""
Vote pour le jeu suivant, a une table : trois jeux tires au sort parmi ceux qui
vont au nombre de presents, chacun vote sur son telephone, le gagnant s ouvre
chez tout le monde (en salle d attente : quelqu un le lance ensuite).

Pendant une partie pas finie, « on continue » est un choix de plus, et il faut
que plus de la moitie de la table ait vote : une partie ne se coupe pas a deux.
"""
import asyncio
import random
import time

from jeux.table import diffuser, envoyer, salons, verrou

DUREE = 25          # secondes pour voter
PAUSE = 20          # secondes entre deux votes a la meme table
CHOIX = 3
CONTINUER = "continuer"


def _votants(salon):
    return [j for j in salon["joueurs"] if not j.get("parti") and not j.get("bot")]


def noter_joue(salon, jeu):
    """Le jeu vient d etre lance : le prochain vote propose plutot autre chose."""
    salon["joues"] = ([jeu] + [j for j in salon.get("joues", []) if j != jeu])[:4]


def tirer_jeux(jeux, presents, en_cours, joues, rng=random):
    """Trois jeux au hasard qui vont au nombre de presents, les derniers joues seulement s il en manque."""
    possibles = [n for n, j in jeux.items() if j.min_joueurs <= presents <= j.max_joueurs and n != en_cours]
    neufs = [n for n in possibles if n not in joues]
    rng.shuffle(neufs)
    anciens = sorted((n for n in possibles if n in joues), key=joues.index, reverse=True)
    return (neufs + anciens)[:CHOIX]


def depouiller(voix, votants, choix, en_cours, rng=random):
    """voix : {prenom: choix}. Renvoie (jeu gagnant ou None, raison)."""
    if not voix:
        return None, "personne"
    if en_cours and 2 * len(voix) <= votants:
        return None, "participation"
    compte = {c: sum(1 for v in voix.values() if v == c) for c in choix + [CONTINUER]}
    haut = max(compte.values())
    if en_cours and compte[CONTINUER] == haut:
        return None, CONTINUER
    return rng.choice([c for c in choix if compte[c] == haut]), "gagne"


class Votes:
    """jeux : le registre du serveur. terminer : terminer_jeu (async)."""

    def __init__(self, jeux, terminer):
        self.jeux, self.terminer = jeux, terminer

    def _public(self, vote, salon):
        return {"type": "vote_ouvert", "id": vote["id"], "par": vote["par"],
                "choix": [{"jeu": n, "titre": self.jeux[n].titre} for n in vote["choix"]],
                "continuer": vote["en_cours"], "titre": vote["titre"],
                "secondes": max(0, round(vote["fin"] - time.time())),
                "voix": len(vote["voix"]), "votants": len(_votants(salon))}

    async def traiter(self, code, joueur, message):
        salon = salons[code]
        vote = salon.get("vote")
        if message["type"] == "vote_proposer":
            if vote is None:
                await self._proposer(code, salon, joueur)
            else:
                await self.montrer(salon, joueur)
        elif message["type"] == "vote_voter" and vote is not None and message.get("id") == vote["id"]:
            choix = message.get("choix")
            if not isinstance(choix, str) or not (choix in vote["choix"] or (choix == CONTINUER and vote["en_cours"])):
                return
            vote["voix"][joueur["nom"]] = choix
            await self.verifier(code)

    async def _proposer(self, code, salon, joueur):
        if time.time() < salon.get("vote_pause", 0):
            await envoyer(joueur, {"type": "vote_refus", "message": "Un vote vient de finir : attends quelques secondes."})
            return
        nom, etat = salon.get("jeu"), salon.get("etat")
        en_cours = etat is not None and nom in self.jeux and not self.jeux[nom].peut_relancer(etat)
        presents = sum(1 for j in salon["joueurs"] if not j.get("parti"))
        choix = tirer_jeux(self.jeux, presents, nom or salon.get("choix"), salon.get("joues", []))
        if len(choix) < 2:
            await envoyer(joueur, {"type": "vote_refus", "message": "Pas assez de jeux pour ce nombre de joueurs."})
            return
        vote = salon["vote"] = {"id": random.randrange(1, 10 ** 9), "par": joueur["nom"], "choix": choix, "voix": {},
                                "en_cours": en_cours, "titre": self.jeux[nom].titre if en_cours else None,
                                "fin": time.time() + DUREE}

        async def attendre():
            await asyncio.sleep(DUREE)
            async with verrou(salon):
                if salons.get(code) is salon and salon.get("vote") is vote:
                    await self._clore(code)
        vote["minuteur"] = asyncio.ensure_future(attendre())
        await diffuser(code, self._public(vote, salon))

    async def montrer(self, salon, joueur):
        """Quelqu un arrive ou revient pendant un vote."""
        if salon.get("vote") is not None:
            await envoyer(joueur, self._public(salon["vote"], salon))

    async def verifier(self, code):
        """Apres une voix ou un depart : tout le monde a vote, on n attend pas la fin du temps."""
        salon = salons[code]
        vote = salon.get("vote")
        if vote is None:
            return
        votants = _votants(salon)
        if votants and all(j["nom"] in vote["voix"] for j in votants):
            await self._clore(code)
        else:
            await diffuser(code, {"type": "vote_etat", "id": vote["id"], "voix": len(vote["voix"]), "votants": len(votants)})

    async def annuler(self, code):
        """Un jeu vient d etre lance : la question ne se pose plus."""
        salon = salons[code]
        vote = salon.pop("vote", None)
        if vote is not None:
            vote["minuteur"].cancel()
            await diffuser(code, {"type": "vote_fin", "id": vote["id"], "gagnant": None, "raison": "annule", "voix": {}})

    async def _clore(self, code):
        salon = salons[code]
        vote = salon.pop("vote")
        if vote["minuteur"] is not asyncio.current_task():
            vote["minuteur"].cancel()
        salon["vote_pause"] = time.time() + PAUSE
        votants = _votants(salon)
        presents = {j["nom"] for j in votants}
        voix = {n: c for n, c in vote["voix"].items() if n in presents}
        gagnant, raison = depouiller(voix, len(votants), vote["choix"], vote["en_cours"])
        compte = {}
        for c in voix.values():
            compte[c] = compte.get(c, 0) + 1
        # Avant de fermer la partie : la page sait ainsi pourquoi elle s arrete.
        await diffuser(code, {"type": "vote_fin", "id": vote["id"], "gagnant": gagnant, "raison": raison, "voix": compte,
                              "titre": self.jeux[gagnant].titre if gagnant else None})
        if gagnant:
            await self.terminer(code, "vote")
            salon["choix"] = gagnant
