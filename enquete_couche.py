"""
L Enquete comme couche parallele de la soiree (voir couches.py) : fait le
lien entre le moteur pur (enquete.py) et le reseau.

Les messages arrivent par la connexion « soiree » de chaque joueur
(/ws-soiree), distincte de sa place a une table de jeu : la page de
l Enquete peut ainsi s ouvrir par-dessus n importe quel jeu sans lui voler
sa connexion.

Apres chaque changement : l etat public a tous les abonnes, puis a CHACUN
sa vue privee (memes cles pour tous, voir enquete.vue_privee).
"""
import enquete as moteur
from couches import Couche, alerte, enregistrer, quantite


@enregistrer
class Enquete(Couche):
    prefixe = "enq"

    def __init__(self, code, etat):
        super().__init__(code)
        self.etat = etat

    @classmethod
    async def creer(cls, code, nom, message):
        if message.get("type") != "enq_creer":
            return None
        import time
        return cls(code, moteur.nouvelle_partie(code, nom, time.time()))

    def terminee(self):
        return self.etat["phase"] == "annulee"

    def exporter(self):
        return self.etat

    @classmethod
    def importer(cls, code, donnees):
        return cls(code, donnees)

    def prochaine_echeance(self):
        return moteur.prochaine_echeance(self.etat)

    def en_cours(self):
        return self.etat["phase"] in ("ouverture", "enquete")

    def gorgees_heure(self, nom, maintenant):
        p = self.etat.get("perso", {}).get(moteur.cle_nom(nom))
        return moteur.gorgees_heure(p, maintenant) if p and "gorgees" in p else 0

    def _partager(self, ctx):
        """Plafond commun : le moteur compte aussi les gorgees du Bingo."""
        return moteur.GORGEES_AILLEURS.set(ctx.gorgees_ailleurs if getattr(ctx, "gorgees_ailleurs", None) else None)

    def _inscrits(self):
        return [j["nom"] for j in self.etat["joueurs"] if not j.get("bot")]

    def resume_fin(self):
        if self.etat.get("vainqueur") == "enqueteurs":
            return "Enquête résolue : " + str(self.etat.get("detective")) + " a trouvé la solution !"
        return "L'enquête est terminée : personne n'a trouvé, le coupable s'en sort."

    async def _alerter(self, ctx, e):
        """Ceux qui jouent a une table n ont pas la page de l Enquete sous les yeux."""
        m = e["msg"]
        if m["type"] == "enq_nouvel_indice":
            await ctx.alerter([e["a"]], alerte("enq", "Enquête : un pli t'attend."))
        elif m["type"] == "enq_gorgee" and m["nombre"]:
            await ctx.alerter([e["a"]], alerte("enq", "Enquête : bois " + quantite(m["nombre"], m["unite"]) + ".", "Voir"))
        elif m["type"] == "enq_evenement":
            vises = {moteur.cle_nom(n) for n in m.get("interroges", [])}
            await ctx.alerter([n for n in self._inscrits() if moteur.cle_nom(n) in vises], alerte(
                "enq", "On t'interroge : livre un indice à voix haute, vrai ou faux, sinon tu bois.", "Répondre",
                urgent=True, duree=max(1, round(m["fin"] - ctx.maintenant()))))
            await ctx.alerter([n for n in self._inscrits() if moteur.cle_nom(n) not in vises],
                              alerte("enq", m["nom"] + " : " + m["texte"], "Voir"))

    async def _publier(self, ctx, evenements):
        for e in evenements:
            if e["a"] is None:
                await ctx.diffuser(e["msg"])
            else:
                await ctx.envoyer_nom(e["a"], e["msg"])
            if ctx.alerter:
                await self._alerter(ctx, e)
        if self.etat["phase"] == "ouverture" and not self.etat.get("ouverture_annoncee"):
            self.etat["ouverture_annoncee"] = True
            if ctx.alerter:
                await ctx.alerter(self._inscrits(), alerte(
                    "enq", "L'enquête commence. Regarde ton rôle, puis parlez-vous : seul, personne ne trouve.", urgent=True, duree=25))
        if self.etat["phase"] == "fin":
            await self.signaler_fin(ctx, self._inscrits())
        await ctx.diffuser(moteur.vue_publique(self.etat, ctx.maintenant()))
        for nom in ctx.abonnes():
            await ctx.envoyer_nom(nom, moteur.vue_privee(self.etat, nom, ctx.maintenant()))
        ctx.sauvegarder()

    async def _envoyer_tout(self, ctx, nom):
        await ctx.envoyer_nom(nom, moteur.pack_public(moteur.PACKS[self.etat["univers"]]))
        await ctx.envoyer_nom(nom, moteur.vue_publique(self.etat, ctx.maintenant()))
        await ctx.envoyer_nom(nom, moteur.vue_privee(self.etat, nom, ctx.maintenant()))

    async def action(self, ctx, nom, message):
        if message.get("type") in ("enq_creer", "enq_etat"):
            # Deja creee (deux hotes en meme temps), ou simple demande d etat.
            if message.get("type") == "enq_creer" and moteur.cle_nom(nom) == moteur.cle_nom(self.etat["hote"]):
                await self._publier(ctx, [_tous_pack(self.etat)])
            else:
                await self._envoyer_tout(ctx, nom)
            return
        if message.get("type") == "enq_main":
            if await self.reprendre_main(ctx, nom, moteur._joueur(self.etat, nom) is not None, "enq_erreur"):
                await self._publier(ctx, [])
            return
        version = self.etat["version"]
        jeton = self._partager(ctx)
        try:
            evenements = moteur.action(self.etat, nom, message, ctx.maintenant())
        finally:
            moteur.GORGEES_AILLEURS.reset(jeton)
        if self.etat["version"] != version:
            await self._publier(ctx, evenements)
        else:
            for e in evenements:
                await ctx.envoyer_nom(e["a"] or nom, e["msg"])

    async def echeance(self, ctx):
        version = self.etat["version"]
        jeton = self._partager(ctx)
        try:
            evenements = moteur.expirer(self.etat, ctx.maintenant())   # fin d ouverture, heure butoir, Temoin anonyme
        finally:
            moteur.GORGEES_AILLEURS.reset(jeton)
        evenements += moteur.tic_paliers(self.etat, ctx.tables(), ctx.maintenant())
        evenements += moteur.tic_bots(self.etat, ctx.maintenant())    # joueurs fictifs (mode test)
        if self.etat["version"] != version:
            await self._publier(ctx, evenements)
        else:
            ctx.sauvegarder()       # le compteur de temps des paliers a avance

    async def arrivee(self, ctx, nom):
        await self._envoyer_tout(ctx, nom)

    async def evenement_jeu(self, ctx, evenement):
        """Une victoire, une fin de manche... a une table : points d enquete."""
        version = self.etat["version"]
        jeton = self._partager(ctx)
        try:
            evenements = moteur.evenement_jeu(self.etat, evenement, ctx.maintenant())
        finally:
            moteur.GORGEES_AILLEURS.reset(jeton)
        if self.etat["version"] != version:
            await self._publier(ctx, evenements)


def _tous_pack(etat):
    return {"a": None, "msg": moteur.pack_public(moteur.PACKS[etat["univers"]])}
