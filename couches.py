"""
Couches paralleles d une soiree.

Une soiree (un code) a une ou plusieurs tables (chacune un salon avec son
jeu en cours) et 0, 1 ou plusieurs couches qui tournent A COTE des jeux,
sur toutes les tables, pendant toute la soiree :
la premiere est l Enquete. Une couche est optionnelle : une soiree sans
couche est une soiree normale.

Regles du contrat :
- une couche a un PREFIXE (ex. "enq") : les messages "enq_..." lui sont
  routes, quel que soit le jeu en cours ;
- elle connait les joueurs par leur NOM, jamais par leur index : l index
  change d un jeu a l autre, le nom reste ;
- les jeux ne la connaissent pas : ils signalent leurs evenements (fin de
  manche, victoire, fin de jeu) au serveur, qui les relaie a chaque couche ;
- elle survit au salon : un salon vide est libere apres un moment, la couche
  reste attachee au code jusqu a sa propre fin, et elle est sauvegardee
  (exporter / importer) pour survivre a un redemarrage du serveur ;
- elle ne fait jamais planter un jeu : le serveur attrape ses erreurs.

Evenement signale par un jeu (dict) :
  {"jeu": "kinito", "type": "manche" | "victoire" | "meilleur" | "fin_jeu", "table": "ABCD-2",
   "joueurs": [noms presents a cette table], "gagnants": [noms], "perdants": [noms],
   "details": {...propre au jeu}}
"""


class Contexte:
    """Ce que le serveur met a disposition d une couche (reseau, horloge, sauvegarde)."""

    def __init__(self, code, diffuser, envoyer_nom, noms_presents, abonnes, tables,
                 sauvegarder, maintenant, couche=None, gorgees_ailleurs=None, presents=None, alerter=None, regie=None, raconter=None):
        self.code = code                    # code de la SOIREE (toutes tables)
        # Les couches parlent aux joueurs par leur connexion « soiree »
        # (/ws-soiree), pas par leur place a une table.
        self.diffuser = diffuser            # async (message) -> a toutes les connexions soiree
        self.envoyer_nom = envoyer_nom      # async (nom, message) -> a la connexion soiree de ce joueur
        self.abonnes = abonnes              # () -> [noms ayant une connexion soiree ouverte]
        self.noms_presents = noms_presents  # () -> [noms assis a une table, toutes tables]
        self.tables = tables                # () -> [{"code", "numero", "jeu", "fini", "bots", "joueurs"}]
        self.sauvegarder = sauvegarder      # () -> marque la couche a sauvegarder
        self.maintenant = maintenant        # () -> horodatage (secondes)
        self.presents = presents            # () -> [noms de tous ceux qui sont la : table, page de soiree ou accueil]
        self.alerter = alerter              # async (noms, alerte) -> a leur place a table, par-dessus le jeu (voir alerte())
        self.regie = regie                  # la table de la Grande Soiree (voir grande_soiree_couche.py)
        self.raconter = raconter            # (etat, evenements) de la Grande Soiree -> l album de la soiree (album.py)
        # Ce que les couches partagent entre elles (Enquete, Bingo...) :
        self.couche = couche                # (prefixe) -> autre couche de la soiree, ou None
        self.gorgees_ailleurs = gorgees_ailleurs  # (nom, maintenant) -> gorgees bues dans l heure dans les AUTRES couches


DUREE_FIN_VISIBLE = 900     # secondes pendant lesquelles les jeux montrent encore le resultat d une couche finie


def alerte(prefixe, texte, bouton="Ouvrir", urgent=False, duree=None):
    """
    Ce qu un joueur assis a un jeu voit sans avoir ouvert la page de la couche :
    un bandeau par-dessus son jeu et une pastille sur l onglet (commun/soiree.js).
    urgent : on l attend, le bandeau passe devant et reste « duree » secondes.
    """
    return {"type": "soiree_alerte", "couche": prefixe, "texte": texte, "bouton": bouton,
            "urgent": urgent, "duree": duree}


def quantite(n, unite):
    return f"{n} {unite}{'s' if n > 1 else ''}"


class Couche:
    prefixe = ""

    def __init__(self, code):
        self.code = code

    # --- cycle de vie -------------------------------------------------
    @classmethod
    async def creer(cls, code, nom, message):
        """
        Un message "<prefixe>_..." arrive alors que la soiree n a pas encore
        cette couche : renvoie la nouvelle couche, ou None si ce message ne
        doit pas en creer (seul un message de lancement le fait).
        """
        return None

    def terminee(self):
        """Vrai quand la couche peut etre oubliee (et effacee de la base)."""
        return False

    def exporter(self):
        """Etat complet en JSON (dict) pour la sauvegarde."""
        raise NotImplementedError

    @classmethod
    def importer(cls, code, donnees):
        raise NotImplementedError

    def prochaine_echeance(self):
        """Horodatage du prochain reveil voulu (minuteur), ou None."""
        return None

    def en_cours(self):
        """
        Vrai quand la partie est lancee et pas finie. Une couche peut exister
        sans etre en cours (salle d attente, resultats affiches) : les jeux
        n affichent son onglet que pendant qu elle est en cours.
        """
        return True

    def resume_fin(self):
        """Le resultat en une phrase, une fois la partie finie (affiche dans les jeux)."""
        return ""

    async def signaler_fin(self, ctx, noms):
        """A appeler quand la partie est finie : date la fin et l annonce, une seule fois."""
        if self.etat.get("finie_a") is None:
            self.etat["finie_a"] = ctx.maintenant()
            if ctx.alerter:
                await ctx.alerter(noms, dict(alerte(self.prefixe, self.resume_fin(), "Voir", urgent=True, duree=20), fin=self.etat["finie_a"]))

    def fin_recente(self, maintenant):
        """{"id", "texte"} pendant quelques minutes apres la fin, sinon None."""
        finie = (getattr(self, "etat", None) or {}).get("finie_a")
        if finie is None or self.en_cours() or maintenant - finie > DUREE_FIN_VISIBLE:
            return None
        return {"id": finie, "texte": self.resume_fin()}

    def gorgees_heure(self, nom, maintenant):
        """Gorgees bues par ce joueur dans l heure a cause de cette couche (plafond commun)."""
        return 0

    # --- hote ----------------------------------------------------------
    async def reprendre_main(self, ctx, nom, inscrit, prefixe_erreur):
        """
        L hote n est plus la (telephone eteint, parti) : un inscrit prend sa
        place, sinon plus personne ne pourrait lancer, annuler ou fermer.
        Rend vrai si la main a change.
        """
        def cle(n):
            return " ".join(str(n).split()).casefold()
        refus = None
        if not inscrit:
            refus = "Inscris-toi d'abord pour reprendre la main."
        elif cle(nom) == cle(self.etat["hote"]):
            return False
        elif cle(self.etat["hote"]) in {cle(n) for n in (ctx.presents() if ctx.presents else [])}:
            refus = self.etat["hote"] + " est encore dans la soirée : demande-lui."
        if refus:
            await ctx.envoyer_nom(nom, {"type": prefixe_erreur, "message": refus})
            return False
        self.etat["hote"] = nom
        self.etat["version"] += 1
        return True

    # --- evenements ----------------------------------------------------
    async def echeance(self, ctx):
        """Appele a l heure donnee par prochaine_echeance."""

    async def action(self, ctx, nom, message):
        """Un message "<prefixe>_..." d un joueur."""

    async def arrivee(self, ctx, nom):
        """Un joueur (re)arrive dans le salon : lui renvoyer ce qu il doit voir."""

    async def evenement_jeu(self, ctx, evenement):
        """Un jeu du salon signale une fin de manche, une victoire, une fin de jeu."""


# Types de couches connus : prefixe -> classe. Rempli par les modules des
# couches (l Enquete s y ajoutera).
TYPES_COUCHES = {}


def enregistrer(classe):
    TYPES_COUCHES[classe.prefixe] = classe
    return classe
