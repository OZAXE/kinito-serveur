"""
La Grande Soiree comme couche (voir couches.py et grande_soiree.py) : le lien
entre les regles, le reseau et les jeux qu elle lance.

Contrairement aux autres couches, elle tient UNE table. Ses messages partent
donc aux places de cette table (par-dessus le jeu) et aussi aux connexions
« soiree ». Chacun recoit un etat complet, avec sa partie privee.

Verrous : la table d abord, la soiree ensuite, jamais l inverse. La couche
tourne sous le verrou de la soiree : elle ne touche donc jamais a la table
elle-meme, la Regie le fait juste apres, dans une tache a part.
"""
import asyncio
import logging
import time

import grande_soiree as moteur
from couches import Couche, enregistrer
from jeux.table import envoyer, meme_prenom, salons, verrou

try:
    from jeux import classement
except ImportError:
    classement = None
try:
    from jeux import objets
    moteur.OBJETS_JEUX = objets.CATALOGUE
except ImportError:
    objets = None

journal = logging.getLogger("grande_soiree")


def soiree_qui_tient(couches, table):
    """Vrai si une Grande Soiree lancee occupe cette table."""
    couche = couches.get("gs")
    return couche is not None and couche.etat["table"] == table and couche.etat["phase"] not in ("attente", "final", "fermee")


class Regie:
    """Ce que la soiree fait faire a sa table : lancer un jeu, l arreter, le fermer."""

    def __init__(self, jeux, lancer, terminer, dire):
        self.jeux, self.lancer_jeu, self.terminer_jeu, self.dire = jeux, lancer, terminer, dire
        self._taches = set()        # gardees en vie jusqu a leur fin
        moteur.CATALOGUE.update({n: {"titre": j.titre, "min": j.min_joueurs, "max": j.max_joueurs} for n, j in jeux.items()})
        if classement is not None:
            classement.brancher_fin(self.jeu_fini)

    def presents(self, table):
        salon = salons.get(table)
        return [(j["nom"], bool(j.get("bot"))) for j in salon["joueurs"] if not j.get("parti")] if salon else []

    def partie_en_cours(self, table):
        salon = salons.get(table) or {}
        jeu = self.jeux.get(salon.get("jeu"))
        return jeu is not None and salon.get("etat") is not None and not jeu.peut_relancer(salon["etat"])

    async def montrer(self, table, message_de, nom=None):
        """message_de(prenom) -> message : a toute la table, ou a un seul."""
        salon = salons.get(table)
        places = [j for j in salon["joueurs"] if not j.get("parti") and not j.get("bot")
                  and (nom is None or meme_prenom(j["nom"], nom))] if salon else []
        await asyncio.gather(*(envoyer(j, message_de(j["nom"])) for j in places))

    def faire(self, soiree, etat, ordre):
        tache = asyncio.ensure_future(self._faire(soiree, etat, ordre))
        self._taches.add(tache)
        tache.add_done_callback(self._taches.discard)

    async def _faire(self, soiree, etat, ordre):
        table = etat["table"]
        salon = salons.get(table)
        if salon is None:
            await self.dire(soiree, "table_perdue")
            return
        async with verrou(salon):
            try:
                if ordre == "lancer":
                    await self._lancer(soiree, etat, table, salon)
                elif ordre == "fermer_jeu":
                    salon.pop("gs", None)
                    await self.terminer_jeu(table, "grande_soiree")
                elif salon.get("etat") is None:
                    await self.dire(soiree, "table_perdue")
                elif classement is not None:
                    await (classement.arreter if ordre == "arreter" else classement.forcer)(table)
            except Exception:
                journal.exception("Grande Soiree : %s dans %s", ordre, table)
                if ordre == "lancer":
                    await self.dire(soiree, "lancement_rate")

    async def _lancer(self, soiree, etat, table, salon):
        if etat["phase"] not in ("lancement", "fin_jeu"):
            return                  # l hote a arrete la soiree entre-temps
        nom = etat["programme"][etat["numero"]]
        await self.terminer_jeu(table, "grande_soiree")
        salon["gs"] = moteur.reglages_table(etat, time.time())
        hote = next((j for j in salon["joueurs"] if meme_prenom(j["nom"], etat["hote"])), None)
        await self.lancer_jeu(table, nom, {**moteur.options_lancement(etat), "type": self.jeux[nom].demarrage}, hote,
                              grande_soiree=True)
        if salon.get("etat") is None or salon.get("jeu") != nom:
            salon.pop("gs", None)
            await self.dire(soiree, "lancement_rate")
            return
        if classement is not None:
            classement.ouvrir(table)
        await self.dire(soiree, "jeu_lance")
        if etat["phase"] != "jeu":
            salon.pop("gs", None)
            await self.terminer_jeu(table, "grande_soiree")

    async def jouer_objet(self, soiree, etat, table, joueur, message):
        """Un objet propre au jeu en cours. A appeler sous le verrou de la table : c est le jeu qui l applique."""
        ident, vise = message.get("objet"), message.get("cible")
        refus = moteur.objet_jouable(etat, joueur["nom"], ident)
        if refus is None:
            cible = next((j["index"] for j in salons[table]["joueurs"] if isinstance(vise, str) and j is not joueur
                          and not j.get("parti") and meme_prenom(j["nom"], vise)), None)
            if moteur.OBJETS_JEUX[ident].get("cible") and cible is None:
                refus = "Choisis un joueur présent."
            else:
                refus = await objets.jouer(table, joueur["index"], ident, cible)
        if refus is not None:
            await envoyer(joueur, {"type": "gs_refus", "message": refus})
            return
        await self.dire(soiree, "objet_servi", joueur["nom"], ident)

    async def jeu_fini(self, table, resultat):
        """Appele par le jeu, sous le verrou de la table."""
        await self.dire(table.split("-", 1)[0], "jeu_fini", table, resultat)


@enregistrer
class GrandeSoiree(Couche):
    prefixe = "gs"

    def __init__(self, code, etat):
        super().__init__(code)
        self.etat = etat

    @classmethod
    async def creer(cls, code, nom, message):
        table = message.get("_table")
        if message.get("type") != "gs_creer" or table is None:
            return None             # il faut etre assis : c est cette table qui jouera
        return cls(code, moteur.nouvelle(code, table, nom, time.time()))

    def terminee(self):
        return self.etat["phase"] == "fermee"

    def exporter(self):
        return self.etat

    @classmethod
    def importer(cls, code, donnees):
        moteur.reprise(donnees, time.time())
        return cls(code, donnees)

    def prochaine_echeance(self):
        return moteur.prochaine_echeance(self.etat)

    def en_cours(self):
        return self.etat["phase"] not in ("attente", "final", "fermee")

    def resume(self):
        return moteur.resume(self.etat)

    # --- envois ----------------------------------------------------------
    async def _montrer(self, ctx, nom=None):
        maintenant = ctx.maintenant()
        publique = moteur.vue_publique(self.etat, maintenant)

        def message_de(n):
            return moteur.vue(self.etat, n, maintenant, publique)
        await ctx.regie.montrer(self.etat["table"], message_de, nom)
        for n in ctx.abonnes() if nom is None else [nom]:
            await ctx.envoyer_nom(n, message_de(n))

    async def _suite(self, ctx, evenements, version):
        """L etat d abord (il doit arriver avant la fermeture d un jeu), puis les annonces, puis les ordres."""
        if self.etat["version"] != version:
            await self._montrer(ctx)
        for e in evenements:
            if "faire" in e:
                ctx.regie.faire(self.code, self.etat, e["faire"])
            elif e["a"] is None:
                await ctx.regie.montrer(self.etat["table"], lambda n, m=e["msg"]: m)
                await ctx.diffuser(e["msg"])
            else:
                await self._dire(ctx, e["a"], e["msg"])

    async def _dire(self, ctx, nom, message):
        await ctx.regie.montrer(self.etat["table"], lambda n: message, nom)
        await ctx.envoyer_nom(nom, message)

    # --- evenements --------------------------------------------------------
    async def action(self, ctx, nom, message):
        genre, version = message.get("type"), self.etat["version"]
        if genre == "gs_creer" and self.etat["phase"] == "final" and message.get("_table"):
            self.etat = moteur.nouvelle(self.code, message["_table"], nom, ctx.maintenant())
            self.etat["version"] = version + 1      # les telephones voient bien un etat plus recent
        if genre == "gs_creer" and message.get("_table") not in (None, self.etat["table"]):
            await ctx.regie.montrer(message["_table"], lambda n: {
                "type": "gs_refus", "message": f"Une Grande Soirée tourne déjà à la table {self.etat['table']}."}, nom)
            return
        if genre in ("gs_creer", "gs_etat"):
            evenements = moteur.recevoir_presents(self.etat, ctx.regie.presents(self.etat["table"]), ctx.maintenant())
            await self._suite(ctx, evenements, version)
            await self._montrer(ctx, nom)
            return
        if genre == "gs_main":
            if await self.reprendre_main(ctx, nom, moteur.cle(nom) in self.etat["j"], "gs_refus"):
                await self._montrer(ctx)
            return
        demarre = genre == "gs_lancer" and self.etat["phase"] == "attente"
        if demarre and ctx.regie.partie_en_cours(self.etat["table"]):
            await self._dire(ctx, nom, {"type": "gs_refus", "message": "Finissez d'abord la partie en cours à cette table."})
            return
        evenements = moteur.action(self.etat, nom, message, ctx.maintenant())
        if demarre and self.en_cours():
            evenements = [{"faire": "fermer_jeu"}] + evenements     # l ecran de fin d un jeu d avant la soiree
        await self._suite(ctx, evenements, version)

    async def echeance(self, ctx):
        version = self.etat["version"]
        await self._suite(ctx, moteur.expirer(self.etat, ctx.maintenant()), version)

    async def arrivee(self, ctx, nom):
        await self._montrer(ctx, nom)

    async def table_change(self, ctx, table, joueur=None):
        if table != self.etat["table"]:
            return
        version = self.etat["version"]
        evenements = moteur.recevoir_presents(self.etat, ctx.regie.presents(table), ctx.maintenant())
        await self._suite(ctx, evenements, version)
        if joueur is not None and self.etat["version"] == version:
            await self._montrer(ctx, joueur["nom"])

    async def jeu_lance(self, ctx):
        version = self.etat["version"]
        await self._suite(ctx, moteur.jeu_lance(self.etat, ctx.maintenant()), version)

    async def objet_servi(self, ctx, nom, ident):
        version = self.etat["version"]
        await self._suite(ctx, moteur.objet_servi(self.etat, nom, ident, ctx.maintenant()), version)

    async def lancement_rate(self, ctx):
        version = self.etat["version"]
        await self._suite(ctx, moteur.lancement_rate(self.etat, ctx.maintenant()), version)

    async def table_perdue(self, ctx):
        version = self.etat["version"]
        await self._suite(ctx, moteur.jeu_perdu(self.etat, ctx.maintenant()), version)

    async def jeu_fini(self, ctx, table, resultat):
        if table != self.etat["table"]:
            return
        version = self.etat["version"]
        cumuler = classement.cumuler if classement is not None else None
        await self._suite(ctx, moteur.jeu_fini(self.etat, resultat, ctx.maintenant(), cumuler), version)
