"""
Profils des joueurs : identifiant unique (#Enzo26), points, classements, amis.

Pur : ni reseau ni asyncio, testable hors ligne (tests/profils_essai.py). Les
routes sont dans profils_routes.py, et serveur.py signale les resultats.

- L identifiant est choisi une fois et ne change plus ; le nom affiche, si.
  Pas de code secret (choix d Enzo) : connaitre l identifiant suffit pour ouvrir
  le compte, d ou deux protections. Un seul telephone a la fois, et le premier
  garde la place ; le telephone d origine peut toujours reprendre son compte.
  L identifiant des autres n est donc jamais envoye : un joueur est designe
  par son numero public (« pub »).
- Dans une soiree, tout le monde se connait par son prenom (salons, couches).
  Un profil ouvert annonce son prenom et sa soiree (« signe ») : c est ce lien
  qui dit a quel compte vont les points. Les jeux ne connaissent pas les profils.
- Le classement general repart de zero a chaque saison ; les saisons passees
  restent consultables, et le total du profil n est jamais remis a zero.
- Un joueur sans profil figure au classement de la soiree ; s il cree son profil
  pendant la soiree, ses points le suivent.
"""
import hashlib
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

journal = logging.getLogger("profils")

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "profils_config.json"), encoding="utf-8") as f:
    CONFIG = json.load(f)

IDENTIFIANT = re.compile(r"[A-Za-z0-9_]{3,16}")


class Refus(Exception):
    """Demande refusee : `raison` pour la page, `texte` pour le joueur."""

    def __init__(self, raison, texte, statut=409, **plus):
        super().__init__(texte)
        self.raison, self.texte, self.statut, self.plus = raison, texte, statut, plus


def cle_nom(nom):
    return " ".join((nom or "").split()).casefold()


def lire_identifiant(texte):
    """« #Enzo26 » -> « Enzo26 », ou None s il n a pas la bonne forme."""
    texte = texte.strip().removeprefix("#") if isinstance(texte, str) else ""
    return texte if IDENTIFIANT.fullmatch(texte) else None


def _empreinte(jeton):
    # La base ne garde pas les jetons eux-memes.
    return hashlib.sha256(jeton.encode()).hexdigest() if isinstance(jeton, str) and jeton else None


def points_partie(duree, nb_joueurs, nb_gagnants, config=CONFIG):
    """(points d un participant, points d un gagnant) pour une partie de `duree` secondes."""
    if duree < config["duree_min"]:
        return 0, 0
    palier = next(p for p in config["bareme"] if p["jusqu_a"] is None or duree < p["jusqu_a"])
    participer, gagner = palier["participer"], palier["gagner"]
    if nb_gagnants * 2 > nb_joueurs:
        gagner = max(participer + 1, -(-gagner // config["majorite"]))
    return participer, gagner


def heure_paris(t):
    """
    Heure de Paris, sans base de fuseaux (absente de Windows) : heure d ete du
    dernier dimanche de mars au dernier dimanche d octobre, a 1 h UTC.
    """
    utc = datetime.fromtimestamp(t, timezone.utc).replace(tzinfo=None)
    dimanches = [datetime(utc.year, m, 31, 1) for m in (3, 10)]
    debut, fin = (d - timedelta(days=(d.weekday() + 1) % 7) for d in dimanches)
    return utc + timedelta(hours=2 if debut <= utc < fin else 1)


def saison_de(t, config=CONFIG):
    """« 2026-hiver » : l annee est celle ou la saison commence (l hiver 2026 finit en mars 2027)."""
    d = heure_paris(t)
    debuts = sorted((mois, jour, nom) for nom, mois, jour in config["saisons"])
    passes = [x for x in debuts if (x[0], x[1]) <= (d.month, d.day)]
    return f"{d.year}-{passes[-1][2]}" if passes else f"{d.year - 1}-{debuts[-1][2]}"


def _bilan():
    return {"points": 0, "parties": 0, "victoires": 0, "jeux": {}}


def _ajouter(bilan, jeu, points, parties, victoires):
    bilan["points"] += points
    bilan["parties"] += parties
    bilan["victoires"] += victoires
    j = bilan["jeux"].setdefault(jeu, [0, 0, 0])        # parties, victoires, points
    j[0] += parties
    j[1] += victoires
    j[2] += points


class Profils:
    def __init__(self, horloge=time.time, config=CONFIG):
        self.horloge = horloge
        self.config = config
        self.sauvegarde = None
        self.disponible = False
        self.vider()

    def vider(self):
        self.comptes = {}       # identifiant en minuscules -> compte (sauvegarde)
        self.par_pub = {}       # numero public -> identifiant en minuscules
        self.scores = {}        # code de soiree -> classement de la soiree (sauvegarde)
        self.vus = {}           # identifiant -> {"vu", "nom", "soiree"} (en memoire)
        self.liens = {}         # (soiree, prenom) -> identifiant
        self.sans_fin = {}      # table -> comptes en cours d un jeu sans fin

    # --- Sauvegarde ----------------------------------------------------
    async def charger(self, stock, sauvegarde):
        """
        Relit tout. Si la base est injoignable, les profils restent fermes :
        partir de zero ferait recreer, puis ecraser, des comptes existants.
        Rend faux dans ce cas : le serveur reessaie (serveur._retrouver_base).
        """
        self.disponible = False
        self.vider()
        self.sauvegarde = sauvegarde
        if os.environ.get("DATABASE_URL", "").strip() and not stock.durable:
            return False
        try:
            comptes = await stock.lister("compte:")
            scores = await stock.lister("scores:")
        except Exception:
            journal.exception("Lecture des profils impossible")
            return False
        self.comptes = {c.split(":", 1)[1]: v for c, v in comptes}
        self.par_pub = {v["pub"]: k for k, v in self.comptes.items()}
        self.scores = {c.split(":", 1)[1]: v for c, v in scores}
        # Personne n est bloque dehors par un redemarrage, mais les telephones
        # deja connectes ont le temps de se signaler avant les autres.
        for k in self.comptes:
            self.vus[k] = {"vu": self.horloge(), "nom": None, "soiree": None, "muet": True}
        self.disponible = True
        return True

    def _sauver(self, cle):
        if self.sauvegarde is not None:
            self.sauvegarde.marquer("compte:" + cle, lambda: self.comptes.get(cle))

    def _sauver_scores(self, soiree):
        if self.sauvegarde is not None:
            self.sauvegarde.marquer("scores:" + soiree, lambda: self.scores.get(soiree))

    def _exiger(self):
        if not self.disponible:
            raise Refus("indisponible", "Les profils sont indisponibles pour le moment, réessaie plus tard.", 503)

    # --- Compte et connexion --------------------------------------------
    def creer(self, identifiant, nom):
        """Nouveau compte. Rend (identifiant en minuscules, jeton du telephone)."""
        self._exiger()
        ident = lire_identifiant(identifiant)
        if ident is None:
            raise Refus("forme", "De 3 à 16 lettres sans accent ou chiffres, sans espace.", 400)
        if not nom:
            raise Refus("nom", "Entre d'abord ton prénom.", 400)
        cle = ident.lower()
        if cle in self.comptes:
            raise Refus("pris", f"#{ident} est déjà pris.")
        if len(self.comptes) >= self.config["comptes_max"]:
            raise Refus("plein", "Trop de profils sur ce serveur.", 503)
        jeton = secrets.token_hex(16)
        maintenant = self.horloge()
        pub = secrets.token_hex(6)
        self.comptes[cle] = {
            "identifiant": ident, "pub": pub, "nom": nom, "cree": maintenant,
            "session": _empreinte(jeton), "origine": _empreinte(jeton), "origine_vue": maintenant,
            "bilan": _bilan(), "saisons": {}, "soirees": [], "amis": [], "demandes": [],
        }
        self.par_pub[pub] = cle
        self.vus[cle] = {"vu": maintenant, "nom": None, "soiree": None}
        self._sauver(cle)
        return cle, jeton

    def _attente(self, cle):
        """Secondes avant que la place soit libre (0 : elle l est)."""
        compte, vu = self.comptes[cle], self.vus.get(cle)
        if compte["session"] is None or vu is None:
            return 0
        return max(0, round(vu["vu"] + self.config["session"] - self.horloge()))

    def entrer(self, identifiant, jeton=None):
        """
        Ouvre le compte sur ce telephone, ou confirme qu il l est deja. Rend
        (identifiant en minuscules, jeton). Le premier connecte garde la place.
        """
        self._exiger()
        ident = lire_identifiant(identifiant)
        cle = ident.lower() if ident else None
        compte = self.comptes.get(cle)
        if compte is None:
            raise Refus("inconnu", "Cet identifiant n'existe pas.", 404)
        maintenant = self.horloge()
        moi = _empreinte(jeton)
        origine = moi is not None and moi == compte["origine"]
        if moi is None or moi != compte["session"]:
            attente = self._attente(cle)
            if attente and not origine:
                raise Refus("occupe", "Ce compte est déjà ouvert sur un autre téléphone.", attente=attente)
            if not origine:
                jeton = secrets.token_hex(16)
                if compte["origine"] is None or maintenant - compte["origine_vue"] > self.config["origine"]:
                    compte["origine"], compte["origine_vue"] = _empreinte(jeton), maintenant
            compte["session"] = _empreinte(jeton)
            self._sauver(cle)
        if origine and maintenant - compte["origine_vue"] > 86400:
            compte["origine_vue"] = maintenant
            self._sauver(cle)
        vu = self.vus.setdefault(cle, {"nom": None, "soiree": None})
        vu["vu"] = maintenant
        vu.pop("muet", None)
        return cle, jeton

    def reconnu(self, identifiant, jeton):
        """Vrai si ce telephone tient deja ce compte (il n est pas en train de deviner)."""
        ident = lire_identifiant(identifiant)
        compte = self.comptes.get(ident.lower()) if ident else None
        return bool(compte and jeton) and _empreinte(jeton) in (compte["session"], compte["origine"])

    def quitter(self, identifiant, jeton):
        """Se deconnecter : la place est libre tout de suite."""
        cle, _ = self.entrer(identifiant, jeton)
        compte = self.comptes[cle]
        if compte["origine"] == compte["session"]:
            compte["origine"] = None        # le prochain telephone devient celui d origine
        compte["session"] = None
        self.vus.pop(cle, None)
        self._sauver(cle)

    def signe(self, cle, nom, soiree):
        """Le telephone donne son prenom et sa soiree. Vrai si ce prenom y est deja a un autre profil."""
        compte, vu = self.comptes[cle], self.vus[cle]
        if nom and nom != compte["nom"]:
            compte["nom"] = nom
            self._sauver(cle)
        vu["nom"], vu["soiree"] = compte["nom"], soiree
        if not soiree:
            return False
        lien = (soiree, cle_nom(compte["nom"]))
        autre = self.liens.get(lien)
        if autre not in (None, cle):
            v = self.vus.get(autre)
            if v and v["soiree"] == soiree and cle_nom(v["nom"]) == lien[1] and self.horloge() - v["vu"] < 1800:
                return True
        self.liens[lien] = cle
        self._reprendre_invite(cle, soiree, lien[1])
        return False

    def _reprendre_invite(self, cle, soiree, prenom):
        """Points gagnes ce soir sous ce prenom avant d avoir un profil : ils le suivent."""
        s = self.scores.get(soiree)
        invite = s["lignes"].pop("n:" + prenom, None) if s and self._en_cours(s) else None
        if invite is None:
            return
        for jeu, (parties, victoires, points) in invite["jeux"].items():
            self._crediter(soiree, s, cle, None, jeu, points, parties, victoires)
        self._sauver_scores(soiree)

    # --- Points ----------------------------------------------------------
    def _en_cours(self, s):
        return self.horloge() - s["maj"] < self.config["soiree"]

    def _crediter(self, soiree, s, cle, nom, jeu, points, parties, victoires):
        """Une ligne du classement de la soiree, et le compte s il y en a un."""
        compte = self.comptes.get(cle)
        ligne = s["lignes"].setdefault("c:" + cle if compte else "n:" + cle_nom(nom), {"nom": nom, **_bilan()})
        _ajouter(ligne, jeu, points, parties, victoires)
        if compte is None:
            return
        _ajouter(compte["bilan"], jeu, points, parties, victoires)
        saison = compte["saisons"].setdefault(saison_de(self.horloge(), self.config), _bilan())
        _ajouter(saison, jeu, points, parties, victoires)
        soir = next((x for x in compte["soirees"] if x["id"] == s["id"]), None)
        if soir is None:
            soir = {"id": s["id"], "code": soiree, "debut": s["debut"], "points": 0, "parties": 0, "victoires": 0}
            compte["soirees"] = (compte["soirees"] + [soir])[-self.config["soirees_gardees"]:]
        soir["points"] += points
        soir["parties"] += parties
        soir["victoires"] += victoires
        self._sauver(cle)

    def _finir(self, table, jeu, duree, noms, gagnants):
        """Une partie est finie : les points de chacun. Rend {prenom: points}."""
        gagnants = {cle_nom(n) for n in gagnants}
        nb_gagnants = sum(1 for n in noms if cle_nom(n) in gagnants)
        participer, gagner = points_partie(duree, len(noms), nb_gagnants, self.config)
        if len(noms) < 2 or not participer:
            return {}
        soiree, maintenant = table.split("-", 1)[0], self.horloge()
        s = self.scores.get(soiree)
        if s is None or not self._en_cours(s):
            s = self.scores[soiree] = {"id": f"{soiree}@{int(maintenant)}", "debut": maintenant, "maj": maintenant, "lignes": {}}
        s["maj"] = maintenant
        gains = {}
        for nom in noms:
            gagne = cle_nom(nom) in gagnants
            gains[nom] = gagner if gagne else participer
            self._crediter(soiree, s, self.liens.get((soiree, cle_nom(nom))), nom, jeu, gains[nom], 1, int(gagne))
        self._sauver_scores(soiree)
        return gains

    def resultat(self, table, salon, jeu, type_evt, gagnants, perdants, details):
        """
        Un jeu signale un resultat (serveur.signaler). Avec un bot a la table
        (mode test), rien ne compte. Rend {prenom: points} si une partie est comptee.
        """
        if not self.disponible or salon is None:
            return {}
        if any(j.get("bot") for j in salon["joueurs"]):
            self.sans_fin.pop(table, None)
            return {}
        if type_evt == "fin_jeu":
            return self._solder(table)
        etat = salon.get("etat") or {}
        assis = etat.get("nb_joueurs", len(salon["joueurs"]))
        spectateurs = etat.get("spectateurs") or ()
        noms = [j["nom"] for j in salon["joueurs"]
                if not j.get("parti") and j["index"] < assis and j["index"] not in spectateurs]
        debut = salon.get("debut_jeu") or self.horloge()
        # Un tournoi au Casino a une fin et un vainqueur : une partie comme une autre.
        if jeu in self.config["sans_fin"] and not details.get("tournoi"):
            return self._manche(table, jeu, debut, noms, perdants, details)
        if type_evt in ("victoire", "meilleur"):
            return self._finir(table, jeu, self.horloge() - debut, noms, gagnants)
        return {}

    # Jeux sans fin (Kinito, Buckshot, Casino) : on additionne les manches, et
    # on fait les comptes tous les quarts d heure ou quand la table s arrete.
    def _manche(self, table, jeu, debut, noms, perdants, details):
        maintenant = self.horloge()
        s = self.sans_fin.get(table)
        if s is None or s["jeu"] != jeu or s["partie"] != debut:
            self._solder(table)
            s = self.sans_fin[table] = {"jeu": jeu, "partie": debut, "debut": debut, "manches": 0, "joueurs": {}}
        s["manches"] += 1
        s["dernier"] = maintenant
        mesure = self.config["sans_fin"][jeu]
        perdu = {cle_nom(n) for n in perdants}
        doses = (details.get("gorgees") if mesure == "gorgees" else details.get("jetons")) or {}
        if mesure == "jetons":
            noms = [n for n in noms if n in doses]      # ne pas miser ne fait pas gagner
        for nom in noms:
            j = s["joueurs"].setdefault(cle_nom(nom), {"nom": nom, "manches": 0, "total": 0})
            j["manches"] += 1
            if mesure == "defaites":
                j["total"] += cle_nom(nom) in perdu
            else:
                j["total"] += doses.get(nom) or 0
        if maintenant - s["debut"] >= self.config["bloc"]:
            gains = self._solder(table)
            self.sans_fin[table] = {**s, "debut": maintenant, "manches": 0, "joueurs": {}}
            return gains
        return {}

    def _solder(self, table):
        s = self.sans_fin.pop(table, None)
        if s is None or not s["manches"]:
            return {}
        # Ceux qui ont joue au moins la moitie des manches (pas un passage eclair).
        joueurs = [j for j in s["joueurs"].values() if j["manches"] * 2 >= s["manches"]]
        if not joueurs:
            return {}
        if self.config["sans_fin"][s["jeu"]] == "jetons":
            note = lambda j: -j["total"]
        else:
            note = lambda j: j["total"] / j["manches"]
        mieux = min(note(j) for j in joueurs)
        duree = min(s["dernier"] - s["debut"], self.config["bloc"])
        return self._finir(table, s["jeu"], duree, [j["nom"] for j in joueurs],
                           [j["nom"] for j in joueurs if note(j) == mieux])

    def verifier_tables(self, active):
        """Passage regulier. active(table, jeu) : quelqu un joue encore a ce jeu a cette table."""
        for table, s in list(self.sans_fin.items()):
            if not active(table, s["jeu"]):
                self._solder(table)
        limite = self.horloge() - 86400
        for lien, cle in list(self.liens.items()):
            if self.vus.get(cle, {}).get("vu", 0) < limite:
                del self.liens[lien]

    def tout_solder(self):
        for table in list(self.sans_fin):
            self._solder(table)

    # --- Amis --------------------------------------------------------------
    def demander_ami(self, cle, pub):
        """
        On s ajoute quand on est dans la meme soiree (`proches` de la vue) : pas
        par identifiant, qui ouvrirait le compte de l autre. Si l autre l avait
        deja demande, vous etes amis : rend vrai.
        """
        autre = self.par_pub.get(pub)
        if autre is None:
            raise Refus("absent", "Ce joueur n'a plus de profil.", 404)
        moi, lui = self.comptes[cle], self.comptes[autre]
        if autre == cle:
            raise Refus("soi", "C'est toi !", 400)
        if lui["pub"] in moi["amis"]:
            raise Refus("deja", f"{lui['nom']} est déjà dans tes amis.")
        if lui["pub"] in moi["demandes"]:
            self.repondre_ami(cle, lui["pub"], True)
            return True
        if max(len(moi["amis"]), len(lui["amis"]), len(lui["demandes"])) >= self.config["amis_max"]:
            raise Refus("plein", "Liste d'amis pleine.")
        if moi["pub"] not in lui["demandes"]:
            lui["demandes"].append(moi["pub"])
            self._sauver(autre)
        return False

    def repondre_ami(self, cle, pub, accepter):
        moi = self.comptes[cle]
        if pub not in moi["demandes"]:
            raise Refus("absente", "Cette demande n'existe plus.", 404)
        moi["demandes"].remove(pub)
        self._sauver(cle)
        autre = self.par_pub.get(pub)
        if accepter and autre:
            lui = self.comptes[autre]
            if moi["pub"] in lui["demandes"]:
                lui["demandes"].remove(moi["pub"])
            for a, b in ((moi, pub), (lui, moi["pub"])):
                if b not in a["amis"]:
                    a["amis"].append(b)
            self._sauver(autre)

    def retirer_ami(self, cle, pub):
        """Des deux cotes : on n est pas ami tout seul."""
        moi = self.comptes[cle]
        if pub in moi["amis"]:
            moi["amis"].remove(pub)
            self._sauver(cle)
        autre = self.par_pub.get(pub)
        if autre and moi["pub"] in self.comptes[autre]["amis"]:
            self.comptes[autre]["amis"].remove(moi["pub"])
            self._sauver(autre)

    def _en_ligne(self, cle):
        v = self.vus.get(cle)
        return bool(v and not v.get("muet") and self.horloge() - v["vu"] <= self.config["en_ligne"])

    # --- Ce que voit la page -------------------------------------------------
    def vue(self, cle, ou):
        """Le profil du joueur. ou(soiree, nom) : sa table et son jeu, ou None si la soiree n existe plus."""
        c = self.comptes[cle]
        amis = []
        for pub in c["amis"]:
            k = self.par_pub.get(pub)
            if k is None:
                continue
            v = self.vus.get(k) or {}
            ligne = {"pub": pub, "nom": self.comptes[k]["nom"], "points": self.comptes[k]["bilan"]["points"],
                     "en_ligne": self._en_ligne(k), "soiree": None}
            lieu = ou(v["soiree"], v["nom"]) if ligne["en_ligne"] and v.get("soiree") else None
            if lieu is not None:
                ligne.update(lieu, soiree=v["soiree"])
            amis.append(ligne)
        amis.sort(key=lambda a: (not a["soiree"], not a["en_ligne"], a["nom"].casefold()))
        ma_soiree = (self.vus.get(cle) or {}).get("soiree")
        proches = [{"pub": self.comptes[k]["pub"], "nom": self.comptes[k]["nom"],
                    "demande": c["pub"] in self.comptes[k]["demandes"]}
                   for k, v in self.vus.items()
                   if ma_soiree and k != cle and v["soiree"] == ma_soiree and self._en_ligne(k)
                   and self.comptes[k]["pub"] not in c["amis"] and self.comptes[k]["pub"] not in c["demandes"]]
        return {
            "identifiant": c["identifiant"], "pub": c["pub"], "nom": c["nom"], "cree": c["cree"], **c["bilan"],
            "soirees": [{k: s[k] for k in ("code", "debut", "points", "parties", "victoires")}
                        for s in reversed(c["soirees"])],
            "amis": amis, "proches": sorted(proches, key=lambda p: p["nom"].casefold()),
            "demandes": [{"pub": p, "nom": self.comptes[self.par_pub[p]]["nom"]}
                         for p in c["demandes"] if p in self.par_pub],
        }

    @staticmethod
    def _classer(lignes, maximum=100):
        """Rangs avec ex aequo : 1, 2, 2, 4."""
        lignes.sort(key=lambda x: (-x["points"], -x["victoires"], x["nom"].casefold()))
        for i, x in enumerate(lignes):
            avant = lignes[i - 1] if i else None
            pareil = avant and (avant["points"], avant["victoires"]) == (x["points"], x["victoires"])
            x["rang"] = avant["rang"] if pareil else i + 1
        return [x for i, x in enumerate(lignes) if i < maximum or x["moi"]]

    def _ligne(self, nom, bilan, moi):
        return {"nom": nom, "points": bilan["points"], "parties": bilan["parties"],
                "victoires": bilan["victoires"], "moi": moi}

    def classement_soiree(self, soiree, cle=None):
        s = self.scores.get(soiree)
        if s is None or not self._en_cours(s):
            return []
        lignes = []
        for k, ligne in s["lignes"].items():
            compte = self.comptes.get(k[2:]) if k.startswith("c:") else None
            lignes.append(self._ligne(compte["nom"] if compte else ligne["nom"] or "?", ligne, k == f"c:{cle}"))
        return self._classer(lignes)

    def saison(self):
        return saison_de(self.horloge(), self.config)

    def saisons(self):
        """Celles ou une partie a compte, et la saison en cours, de la plus recente a la plus ancienne."""
        mois = {nom: m for nom, m, _ in self.config["saisons"]}
        toutes = {s for c in self.comptes.values() for s in c["saisons"]} | {self.saison()}
        return sorted(toutes, key=lambda s: (int(s.split("-")[0]), mois[s.split("-")[1]]), reverse=True)

    def classement_general(self, cle=None, saison=None):
        saison = saison or self.saison()
        return self._classer([self._ligne(c["nom"], c["saisons"][saison], k == cle)
                              for k, c in self.comptes.items() if saison in c["saisons"]])
