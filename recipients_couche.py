"""
Le tirage des recipients comme couche de la soiree (voir couches.py et
recipients.py) : il vit sur le code de soiree, sauvegarde, et survit aux
salons liberes et aux redemarrages pendant les jours qui separent le tirage
de la soiree.

Ce n est pas un jeu « en cours » : il n ajoute pas d onglet dans les jeux.
"""
import time

import recipients as moteur
from couches import Couche, enregistrer


@enregistrer
class Recipients(Couche):
    prefixe = "rcp"

    def __init__(self, code, etat):
        super().__init__(code)
        self.etat = etat

    @classmethod
    async def creer(cls, code, nom, message):
        if message.get("type") != "rcp_creer":
            return None
        etat = moteur.nouvelle(code, nom, time.time())
        moteur.action(etat, nom, dict(message, type="rcp_rejoindre"), time.time())
        return cls(code, etat)

    def terminee(self):
        return self.etat["phase"] == "fermee" or moteur.expiree(self.etat, time.time())

    def exporter(self):
        return self.etat

    @classmethod
    def importer(cls, code, donnees):
        return cls(code, donnees)

    def en_cours(self):
        return False

    def badges(self):
        return moteur.badges(self.etat)

    async def _publier(self, ctx):
        await ctx.diffuser(moteur.vue_publique(self.etat))
        for n in ctx.abonnes():
            await ctx.envoyer_nom(n, moteur.vue_privee(self.etat, n))
        ctx.sauvegarder()

    async def _envoyer_tout(self, ctx, nom):
        await ctx.envoyer_nom(nom, moteur.vue_publique(self.etat))
        await ctx.envoyer_nom(nom, moteur.vue_privee(self.etat, nom))

    async def action(self, ctx, nom, message):
        if message.get("type") in ("rcp_creer", "rcp_etat"):
            # Deja cree (deux organisateurs en meme temps), ou simple demande d etat.
            if message.get("type") == "rcp_creer":
                # Ceux qui avaient deja la page ouverte voient le tirage apparaitre.
                await self._publier(ctx)
            else:
                await self._envoyer_tout(ctx, nom)
            return
        version = self.etat["version"]
        evenements = moteur.action(self.etat, nom, message, ctx.maintenant())
        for e in evenements:
            if e["a"] is None:
                await ctx.diffuser(e["msg"])
            else:
                await ctx.envoyer_nom(e["a"], e["msg"])
        if self.etat["version"] != version:
            await self._publier(ctx)

    async def arrivee(self, ctx, nom):
        await self._envoyer_tout(ctx, nom)
