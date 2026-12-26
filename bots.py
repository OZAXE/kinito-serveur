"""
Cerveaux des bots (mode test du pseudo Admin01).

Un bot est un joueur de la table que le serveur fait jouer tout seul (voir
« BOTS » dans serveur.py : place a table, boucle de reflexion, verrou). Ici,
seulement les decisions : un cerveau par jeu, PUR et sans reseau.

    cerveau(etat, i, mem) -> message a envoyer au serveur, ou None

  - etat : l etat du jeu (salon["etat"]). Le cerveau n y lit que ce que le
    joueur i voit a l ecran : l etat public, et ses propres secrets (sa main,
    ses des). Exception assumee : au Juste Pinte, le bot « connait » la bonne
    reponse a un bruit pres, pour simuler un joueur plus ou moins cultive.
  - i : l index du bot.
  - mem : un dict propre au bot, qui dure toute sa vie a la table. mem["vus"]
    contient les messages recus depuis la derniere reflexion (ses messages
    prives : un regard au Buckshot...), ranges par observer() s il existe.
  - le message peut porter "_delai" (secondes de « reflexion » avant d agir),
    retire avant l envoi, et "_pendant" : une fonction(part du delai ecoulee)
    qui rend un message a envoyer entre-temps, ou None (mini-jeux en direct).

Le cerveau est appele deux fois : pour savoir s il y a quelque chose a faire,
puis de nouveau sous le verrou du salon juste avant d agir (l etat a pu
changer pendant la reflexion). Il doit donc rendre None quand ce n est pas a
lui, et ne pas compter sur un seul appel.
"""
import math
import random
import time

import blackout
import patrons
import comptoirs
import comptoirs_robot
import faussaire
from coupdefeu_carte import BOUTONS

VITESSE = 1.0       # multiplie les temps de reflexion (les essais accelerent)
CERVEAUX = {}       # jeu -> cerveau(etat, i, mem)
OBSERVATEURS = {}   # jeu -> observer(mem, message) : appele a chaque message recu

# Prenoms des bots (« Bot Léa »...) : courts, faciles a distinguer.
PRENOMS = ["Léa", "Hugo", "Inès", "Tom", "Jade", "Noé", "Lina", "Max", "Zoé", "Sacha",
           "Emma", "Lou", "Nina", "Paul", "Rose", "Ugo", "Alix", "Théo", "Mia", "Léo"]


def jeu(nom, observer=None):
    def enregistrer(f):
        CERVEAUX[nom] = f
        if observer is not None:
            OBSERVATEURS[nom] = observer
        return f
    return enregistrer


def lent(message, mini=1.0, maxi=2.5):
    """Le message, avec un temps de reflexion tire au hasard."""
    message["_delai"] = random.uniform(mini, maxi) * VITESSE
    return message


def _presents(etat, sauf=None):
    partis = etat.get("partis") or [False] * etat["nb_joueurs"]
    return [j for j in range(etat["nb_joueurs"]) if not partis[j] and j != sauf]


# =============================================================
# KINITO (bluff aux des)
# =============================================================
KI_ECHELLE = [31, 32, 41, 42, 43, 52, 53, 54, 61, 62, 63, 64, 65, 11, 22, 33, 44, 55, 66, 21]
KI_ANNONCABLES = [s for s in KI_ECHELLE if s != 31]


def _ki_rang(s):
    return KI_ECHELLE.index(s) if s in KI_ECHELLE else -1


def _ki_proba_au_moins():
    """P(un lancer normal fait au moins tel score), 31 et 51 exclus (ils se jouent seuls)."""
    tirages = []
    for a in range(1, 7):
        for b in range(1, 7):
            s = max(a, b) * 10 + min(a, b)
            if s not in (31, 51):
                tirages.append(_ki_rang(s))
    return {s: sum(1 for r in tirages if r >= _ki_rang(s)) / len(tirages) for s in KI_ANNONCABLES}


KI_PROBA = _ki_proba_au_moins()


def _ki_suivant(etat, index):
    nb = etat["nb_joueurs"]
    partis = etat.get("partis") or [False] * nb
    for k in range(1, nb + 1):
        j = (index + etat["sens"] * k) % nb
        if not partis[j]:
            return j
    return (index + etat["sens"]) % nb


def _ki_reacteur(etat):
    r = etat.get("reacteur")
    return _ki_suivant(etat, etat["joueur_courant"]) if r is None else r


@jeu("kinito")
def cerveau_kinito(etat, i, mem):
    phase = etat.get("phase")
    prec = etat.get("annonce_precedente") or 0
    premiere = etat.get("premiere_annonce", True)
    if phase == "lancer" and etat["joueur_courant"] == i:
        # Score a battre tres haut : parfois on assume tout de suite.
        if not premiere and KI_PROBA.get(prec, 1) < 0.12 and random.random() < 0.5:
            return lent({"type": "abandonner"})
        return lent({"type": "lancer"}, 0.8, 1.8)
    if phase == "annonce" and etat["joueur_courant"] == i:
        reel = etat.get("score_reel")
        if reel not in KI_ANNONCABLES:
            return None
        if premiere or _ki_rang(reel) > _ki_rang(prec):
            # On dit vrai, sauf un petit bluff de temps en temps.
            if random.random() < 0.15:
                plus = [s for s in KI_ANNONCABLES if _ki_rang(s) > _ki_rang(reel)][:3]
                if plus:
                    return lent({"type": "annoncer", "score": random.choice(plus)}, 1.5, 3.5)
            return lent({"type": "annoncer", "score": reel}, 1.2, 3.0)
        # Trop faible : on bluffe juste au-dessus, ou on assume.
        plus = [s for s in KI_ANNONCABLES if _ki_rang(s) > _ki_rang(prec)]
        if not plus or random.random() < 0.2:
            return lent({"type": "abandonner"}, 1.5, 3.0)
        return lent({"type": "annoncer", "score": random.choice(plus[:2])}, 1.5, 3.5)
    if (phase == "reaction" and i not in (etat["joueur_courant"], _ki_reacteur(etat))
            and i < etat["nb_joueurs"] and i not in etat["paris"]):
        doute = 1 - KI_PROBA.get(etat.get("score_annonce"), 1)
        return lent({"type": "pari", "choix": "ment" if random.random() < doute else "vrai"}, 1.0, 3.0)
    if phase == "reaction" and _ki_reacteur(etat) == i:
        annonce = etat.get("score_annonce")
        if not premiere and _ki_rang(annonce) < _ki_rang(prec):
            return lent({"type": "reaction", "choix": "moins", "score_cite": prec}, 1.5, 3.0)
        # Plus l annonce est rare, plus on doute.
        doute = (1 - KI_PROBA.get(annonce, 1)) * (0.55 if premiere else 0.8)
        choix = "menteur" if random.random() < doute else "prends"
        return lent({"type": "reaction", "choix": choix}, 1.5, 3.5)
    return None


# =============================================================
# CAL 12 (menteur aux cartes + roulette)
# =============================================================
def _pari(etat, i, vivants, type_message):
    """Un bot elimine mise au hasard sur le prochain a sortir (paris.py), une fois par sortie."""
    if str(i) in etat["paris"]:
        return None
    return lent({"type": type_message, "cible": random.choice([j for j, v in enumerate(vivants) if v])}, 3.0, 8.0)


@jeu("menteur")
def cerveau_menteur(etat, i, mem):
    if i >= etat["nb_joueurs"]:
        return None
    if not etat["vivants"][i]:
        return _pari(etat, i, etat["vivants"], "mt_parier") if etat["phase"] in ("jeu", "cible") else None
    phase = etat["phase"]
    if phase == "cible":
        choix = (etat.get("cibles") or {}).get("choix", {})
        if str(i) in choix and choix[str(i)] is None:
            autres = [j for j in range(etat["nb_joueurs"]) if etat["vivants"][j] and j != i]
            if autres:
                # On vise celui qui a le plus de chances de tomber (barillet avance).
                autres.sort(key=lambda j: -etat["tirs"][j] + random.random() * 2)
                return lent({"type": "mt_cible", "cible": autres[0]}, 1.5, 4.0)
        return None
    if phase != "jeu" or etat["courant"] != i:
        return None
    main = etat["mains"][i]
    table = etat["carte_table"]
    pose = etat.get("pose")
    if pose is not None and pose["joueur"] != i:
        nb = len(pose["cartes"])
        if not main:
            return lent({"type": "mt_menteur"}, 1.5, 3.0)
        # Je connais mes cartes : moins il en reste dehors, plus je doute.
        vraies_chez_moi = sum(1 for c in main if c in (table, "J"))
        doute = 0.18 + 0.12 * (nb - 1) + 0.08 * vraies_chez_moi
        if random.random() < min(0.75, doute):
            return lent({"type": "mt_menteur"}, 1.5, 3.5)
    if not main:
        return None
    vraies = [k for k, c in enumerate(main) if c in (table, "J")]
    speciales = [k for k, c in enumerate(main) if c in ("X", "C", "M")]
    if speciales and random.random() < 0.35:
        cartes = [speciales[0]]
    elif vraies:
        nb = min(len(vraies), random.choice([1, 1, 2, 2, 3]))
        cartes = vraies[:nb]
        # Parfois on glisse une fausse avec les vraies.
        fausses = [k for k, c in enumerate(main) if k not in vraies and c != "X"]
        if fausses and len(cartes) < 3 and random.random() < 0.25:
            cartes.append(random.choice(fausses))
    else:
        fausses = [k for k, c in enumerate(main) if c != "X"] or [0]
        cartes = random.sample(fausses, min(len(fausses), random.choice([1, 1, 2])))
    return lent({"type": "mt_poser", "cartes": cartes}, 1.5, 4.0)


# =============================================================
# BUCKSHOT (roulette aux cartouches)
# =============================================================
def _bt_observer(mem, msg):
    t = msg.get("type")
    if t == "bt_regard":
        mem.setdefault("bt_connues", {})
        reste = mem.get("bt_reste", 0)
        # Position absolue depuis le bas de la pile : stable quand le dessus part.
        mem["bt_connues"][reste - 1 - msg["position"]] = msg["nature"]
    elif t == "bt_tir":
        mem["bt_reels_tires"] = mem.get("bt_reels_tires", 0) + (1 if msg.get("nature") == "reel" else 0)
    elif t == "bt_etat":
        if msg.get("phase") == "composition":
            mem["bt_connues"] = {}
            mem["bt_reels_tires"] = 0
        mem["bt_reste"] = msg.get("pile_reste", 0)


@jeu("buckshot", observer=_bt_observer)
def cerveau_buckshot(etat, i, mem):
    n = etat["nb_joueurs"]
    if i >= n:
        return None
    if etat["phase"] == "composition" and etat["chargeur"] == i:
        mini = max(4, n)
        maxi = max(8, 2 * n)
        total = random.randint(mini, maxi)
        reel = max(1, round(total * random.uniform(0.3, 0.6)))
        return lent({"type": "bt_composer", "total": total, "reel": reel}, 1.5, 3.0)
    if etat["phase"] != "objets" or etat["courant"] != i:
        return None
    pile = len(etat["pile"])
    if pile == 0:
        return None
    haut = pile - 1
    connue = mem.get("bt_connues", {}).get(haut)
    reels = max(0, etat.get("annonce_reel", 0) - mem.get("bt_reels_tires", 0))
    p_reel = 1.0 if connue == "reel" else 0.0 if connue == "blanc" else min(1.0, reels / pile)
    autres = [j for j in _presents(etat, sauf=i)]
    o = etat["objets"][i]
    if o and not o["utilise"]:
        oid = o["id"]
        if oid in ("loupe", "telephone") and connue is None:
            return lent({"type": "bt_jouer_objet"})
        if oid == "inverseur" and connue == "reel":
            mem["bt_connues"][haut] = "blanc"
            return lent({"type": "bt_jouer_objet"})
        if oid == "biere" and p_reel > 0.6 and pile > 1:
            mem.get("bt_connues", {}).pop(haut, None)
            return lent({"type": "bt_jouer_objet"})
        if oid == "scie" and p_reel >= 0.5 and not etat["scie_active"]:
            return lent({"type": "bt_jouer_objet"})
        if oid == "menottes" and autres:
            suivant = next((j for j in [(i + k) % n for k in range(1, n)] if j in autres), autres[0])
            return lent({"type": "bt_jouer_objet", "cible": suivant})
    if connue == "blanc" or (connue is None and p_reel < 0.45 and random.random() < 0.8):
        cible = i                  # se servir un blanc : on rejoue
    else:
        cible = random.choice(autres) if autres else i
    return lent({"type": "bt_tirer", "cible": cible}, 1.5, 3.0)


# =============================================================
# LE JUSTE PINTE (estimation)
# =============================================================
@jeu("justepinte")
def cerveau_justepinte(etat, i, mem):
    if i >= etat["nb_joueurs"]:
        return None
    phase = etat["phase"]
    if phase == "question" and str(i) not in etat["reponses"]:
        _, _, reponse, unite, _, _ = etat["tirage"][etat["manche"]]
        if unite == "année":
            valeur = round(reponse + random.gauss(0, 15))
        else:
            # Erreur multiplicative : un joueur plus ou moins cultive.
            valeur = reponse * math.exp(random.gauss(0, 0.35))
            if float(reponse).is_integer():
                valeur = round(valeur)
            else:
                valeur = round(valeur, 1)
        return lent({"type": "jp_repondre", "valeur": valeur}, 4.0, 12.0)
    d = (etat["resultat"] or {}).get("distribution") if phase == "revelation" else None
    if d and d["joueur"] == i and d["pour"] is None:
        autres = _presents(etat, sauf=i)
        if autres:
            return lent({"type": "jp_distribuer", "pour": [random.choice(autres) for _ in range(d["nb"])]}, 5.0, 8.0)
    if phase == "revelation" and not etat["suivants"][i]:
        return lent({"type": "jp_suivant"}, 4.0, 8.0)
    return None


# =============================================================
# QUI DE NOUS ? (vote social)
# =============================================================
@jeu("quidenous")
def cerveau_quidenous(etat, i, mem):
    if i >= etat["nb_joueurs"]:
        return None
    phase = etat["phase"]
    if phase == "vote" and str(i) not in etat["votes"]:
        autres = _presents(etat, sauf=i)
        if not autres:
            return None
        cible = random.choice(autres)
        # Pari : souvent sur le plus designe jusqu ici, sinon sur sa propre cible.
        desig = etat.get("designations") or [0] * etat["nb_joueurs"]
        tous = _presents(etat)
        favori = max(tous, key=lambda j: (desig[j] if j < len(desig) else 0, random.random()))
        pari = favori if random.random() < 0.5 else cible
        return lent({"type": "qn_voter", "cible": cible, "pari": pari}, 3.0, 9.0)
    aveu = next((a for a in etat["resultat"]["aveux"] if a["joueur"] == i and a["avoue"] is None), None) \
        if phase == "revelation" else None
    if aveu:
        autres = _presents(etat, sauf=i)
        avoue = not autres or random.random() < 0.5
        message = {"type": "qn_avouer", "avoue": avoue}
        if not avoue:
            message["pour"] = [random.choice(autres) for _ in range(aveu["distribue"])]
        return lent(message, 5.0, 8.0)
    if phase == "revelation" and not etat["suivants"][i]:
        return lent({"type": "qn_suivant"}, 4.0, 8.0)
    return None


# =============================================================
# LE MIME DU COMPTOIR (deux equipes)
# Le bot ne lit que le numero du mot affiche, jamais le mot. Il laisse aux
# humains le temps de choisir leur equipe avant de lancer.
# =============================================================
@jeu("mime")
def cerveau_mime(etat, i, mem):
    if i >= etat["nb_joueurs"]:
        return None
    phase = etat["phase"]
    if phase == "equipes" and min(etat["equipes"].count(0), etat["equipes"].count(1)) >= 2:
        return lent({"type": "mm_lancer"}, 25.0, 40.0)
    if phase == "pret" and etat["joueur"] == i:
        return lent({"type": "mm_commencer"}, 2.0, 4.0)
    if phase == "tour" and etat["joueur"] == i:
        r = random.random()
        quoi = "mm_trouve" if r < 0.8 else "mm_passer" if r < 0.96 else "mm_faute"
        return lent({"type": quoi, "numero": etat["numero"]}, 3.0, 8.0)
    if phase == "manche" and not etat["suivants"][i]:
        return lent({"type": "mm_suivant"}, 4.0, 8.0)
    return None


# =============================================================
# LOUP-GAROU (roles caches)
# Le bot ne lit que sa vue secrete (lg_vue, la meme que sa page) et l etat
# public. Villageois : il vote contre les loups qu il connait (visions de la
# Voyante), sinon au hasard ; loup : il devore et vote contre le village.
# =============================================================
LG_ROLES_LOUPS = ("loup", "infect", "loup_blanc")


def _lg_suspects(etat, i, vue):
    """Les autres vivants, sans ses allies connus (meute, amoureux, famille)."""
    amis = set(vue.get("loups") or []) if i in (vue.get("loups") or []) else set()
    amis |= set(vue.get("amoureux") or [])
    amis |= set(vue.get("famille") or [])
    amis |= set(vue.get("vampires") or []) if etat["vampires"][i] else set()
    autres = [j for j in range(etat["nb_joueurs"]) if etat["vivants"][j] and j != i]
    return [j for j in autres if j not in amis] or autres


def _lg_loups_vus(vue):
    return [v["cible"] for v in (vue.get("visions") or []) if v.get("role") in LG_ROLES_LOUPS]


@jeu("loupgarou")
def cerveau_loupgarou(etat, i, mem):
    from loupgarou import lg_vue
    if i >= etat["nb_joueurs"]:
        return None
    phase = etat["phase"]
    vue = lg_vue(etat, i)
    vivant = etat["vivants"][i]
    n = etat["nb_joueurs"]
    vivants = [j for j in range(n) if etat["vivants"][j]]
    if phase == "role":
        if vivant and not etat["prets"][i]:
            m = {"type": "lg_pret"}
            if vue["role"] == "chien_loup":
                m["camp"] = random.choice(["loups", "village"])
            return lent(m, 3.0, 7.0)
        return None
    if phase in ("aube", "verdict"):
        if not etat["suivants"][i]:
            return lent({"type": "lg_suivant"}, 4.0, 9.0)
        return None
    # Un fantome parie sur l elimine du jour.
    if not vivant and phase == "debat":
        if str(i) in etat["paris"] or not vivants:
            return None
        return lent({"type": "lg_parier", "cible": random.choice(vivants)}, 2.0, 5.0)
    # Le Chasseur tire et le Capitaine nomme son successeur une fois MORTS.
    if not vivant and phase not in ("tir", "succession"):
        return None
    suspects = _lg_suspects(etat, i, vue)
    if phase == "nuit":
        genre = vue["type_nuit"]
        if genre == "meute":
            loups = set(vue.get("loups") or [])
            proies = [j for j in vivants if j not in loups]
            if not proies:
                # Plus que des loups : seul le Loup Blanc joue, il devore l un d eux.
                autres = [j for j in vivants if j != i]
                if vue.get("solo_possible") and vue.get("solo") is None and autres:
                    return lent({"type": "lg_nuit", "solo": random.choice(autres)}, 3.0, 8.0)
                return None
            # La meute s accorde : on suit le choix deja le plus repandu.
            choix = [c for k, c in (vue.get("meute") or {}).items() if int(k) != i and c in proies]
            mien = (vue.get("meute") or {}).get(str(i))
            if choix:
                cible = max(set(choix), key=choix.count)
            elif mien in proies:
                return None
            else:
                cible = random.choice(proies)
            if mien == cible:
                return None
            return lent({"type": "lg_nuit", "cible": cible}, 3.0, 8.0)
        if etat["agi"][i]:
            return None
        autres = [j for j in vivants if j != i]
        if not autres:
            return None
        m = {"type": "lg_nuit"}
        if genre == "vision":
            vus = {v["cible"] for v in (vue.get("visions") or [])}
            m["cible"] = random.choice([j for j in autres if j not in vus] or autres)
        elif genre == "protection":
            m["cible"] = random.choice([j for j in vivants if j != vue.get("dernier_protege")] or vivants)
        elif genre == "cupidon":
            if len(vivants) < 2:
                return None
            a, b = random.sample(vivants, 2)
            m["cible"], m["cible2"] = a, b
        elif genre == "vampire":
            vamp = set(vue.get("vampires") or [])
            cibles = [j for j in autres if j not in vamp]
            if not cibles:
                return None
            m["cible"] = random.choice(cibles)
        elif genre == "pyromane":
            arroses = vue.get("arroses") or []
            neufs = [j for j in autres if j not in arroses]
            if arroses and (not neufs or (len(arroses) >= 2 and random.random() < 0.4)):
                m["allumer"] = True
            else:
                m["cible"] = random.choice(neufs)
        else:
            # suspect, renard, corbeau, modele, assassin : un autre joueur.
            m["cible"] = random.choice(suspects if genre in ("corbeau", "assassin", "suspect") else autres)
        return lent(m, 3.0, 8.0)
    if phase == "potion":
        # potion_faite n est rempli que pour la Sorciere qui doit choisir.
        if vue.get("potion_faite") is not False:
            return None
        potions = vue.get("potions") or {}
        m = {"type": "lg_potion"}
        victime = vue.get("victime")
        if potions.get("soin") and victime is not None and (victime == i or random.random() < 0.6):
            m["soin"] = True
        elif potions.get("poison") and random.random() < 0.15:
            cibles = [j for j in suspects if j != i]
            if cibles:
                m["poison"] = random.choice(cibles)
        return lent(m, 3.0, 7.0)
    if phase in ("tir", "succession"):
        if etat.get("tireur") != i:
            return None
        cibles = [j for j in vivants if j != i]
        if not cibles:
            return None
        if phase == "tir":
            connus = [j for j in _lg_loups_vus(vue) if j in cibles]
            cible = random.choice(connus or [j for j in suspects if j in cibles] or cibles)
        else:
            amis = [j for j in cibles if j not in suspects]
            cible = random.choice(amis or cibles)
        return lent({"type": "lg_tir", "cible": cible}, 3.0, 7.0)
    if phase in ("debat", "election"):
        if str(i) in etat["votes"] or (phase == "debat" and etat.get("idiot_revele") == i):
            return None
        if phase == "election":
            return lent({"type": "lg_voter", "cible": random.choice(vivants)}, 4.0, 10.0)
        connus = [j for j in _lg_loups_vus(vue) if etat["vivants"][j]]
        cibles = [j for j in vivants if j != i]
        if not cibles:
            return None
        if connus:
            cible = random.choice(connus)
        else:
            # Un peu de mouvement de foule : souvent comme le dernier vote public.
            cible = random.choice([j for j in suspects if j in cibles] or cibles)
        return lent({"type": "lg_voter", "cible": cible}, 5.0, 12.0)
    return None


# =============================================================
# PICOPOLY (Monopoly a boire)
# =============================================================
@jeu("picolopoly")
def cerveau_picolopoly(etat, i, mem):
    from picolopoly import PP_CASES, PP_GROUPES, PP_AMENDE_PRISON, pp_cout_levee
    if i >= etat["nb_joueurs"] or etat["faillite"][i] or etat["phase"] == "fin":
        return None
    argent = etat["argent"][i]
    props = etat["proprietes"]
    for o in etat["offres"]:
        if o["cible"] == i:
            gagne = sum(PP_CASES[c]["prix"] for c in o["donne"]) + o["argent_donne"]
            perd = sum(PP_CASES[c]["prix"] for c in o["recoit"]) + o["argent_recu"]
            return lent({"type": "pp_repondre_echange", "id": o["id"], "valeur": gagne >= perd * 1.2}, 1.5, 3.5)
    a = etat["attente"]
    if a is not None:
        if a["joueur"] != i:
            return None
        t = a["type"]
        if t == "achat":
            v = argent - a["prix"] >= 150 or (argent >= a["prix"] and random.random() < 0.3)
        elif t in ("prison_carte", "parc"):
            v = True
        elif t == "cible":
            v = random.choice(a["cibles"])
        elif t == "deplacement":
            # Une case achetable libre si possible, sinon au hasard.
            libres = [c for c in a["options"] if props[c] is not None and props[c]["proprietaire"] is None]
            v = random.choice(libres or a["options"])
        elif t == "sommelier":
            v = {}
            for _ in range(a["total"]):
                k = random.choice(a["cibles"])
                v[str(k)] = v.get(str(k), 0) + 1
        else:
            return None
        return lent({"type": "pp_choix", "valeur": v}, 1.5, 3.5)
    mes = [c for c, p in enumerate(props) if p is not None and p["proprietaire"] == i]

    def maisons(g):
        return [props[k]["maisons"] for k in PP_GROUPES[g]]

    d = etat["dette"]
    if d is not None:
        if d["joueur"] != i:
            return None
        ventes = [c for c in mes if props[c]["maisons"] > 0
                  and props[c]["maisons"] == max(maisons(PP_CASES[c]["groupe"]))]
        if ventes:
            return lent({"type": "pp_vendre", "case": ventes[0]}, 1.0, 2.0)
        hypos = [c for c in mes if not props[c]["hypotheque"]
                 and not (PP_CASES[c]["type"] == "propriete" and any(maisons(PP_CASES[c]["groupe"])))]
        if hypos:
            hypos.sort(key=lambda c: PP_CASES[c]["prix"])
            return lent({"type": "pp_hypothequer", "case": hypos[0]}, 1.0, 2.0)
        return lent({"type": "pp_faillite"}, 2.0, 3.0)
    if etat["courant"] != i or etat["phase"] not in ("tour", "fin_tour"):
        return None
    # Gestion : lever une hypotheque, construire (en gardant une reserve).
    for c in mes:
        if props[c]["hypotheque"] and argent - pp_cout_levee(c) > 600:
            return lent({"type": "pp_lever", "case": c}, 1.0, 2.0)
    for c in mes:
        case = PP_CASES[c]
        if case["type"] != "propriete":
            continue
        g = case["groupe"]
        groupe = PP_GROUPES[g]
        if not all(props[k]["proprietaire"] == i and not props[k]["hypotheque"] for k in groupe):
            continue
        p = props[c]
        if p["maisons"] < 5 and p["maisons"] == min(maisons(g)) and argent - case["maison"] > 350:
            return lent({"type": "pp_construire", "case": c}, 1.0, 2.0)
    if etat["phase"] == "tour":
        # (apres un double, a_lance reste vrai : on relance quand meme)
        if etat["en_prison"][i] and not etat["a_lance"]:
            if etat["cartes_sortie"][i]:
                return lent({"type": "pp_prison_carte"}, 1.0, 2.0)
            if argent > 500 + PP_AMENDE_PRISON:
                return lent({"type": "pp_prison_payer"}, 1.0, 2.0)
        return lent({"type": "pp_lancer"}, 1.0, 2.5)
    if etat["phase"] == "fin_tour":
        return lent({"type": "pp_terminer"}, 1.5, 3.0)
    return None


# =============================================================
# CASINO (roulette, blackjack, poker)
# Le bot ne choisit pas la table (c est Admin01 qui mene le casino).
# =============================================================
CS_PARIS_BOT = ["rouge", "noir", "pair", "impair", "manque", "passe", "d1", "d2", "d3"]


def _cs_force_poker(cartes, tableau):
    from casino import RANGS, cs_meilleure_main
    if len(cartes) < 2:
        return 0.0
    if not tableau:
        a, b = sorted(RANGS.index(c[0]) for c in cartes)
        if a == b:
            return 0.55 + a / 30
        f = (a + b) / 24 * 0.55 + (0.05 if cartes[0][1] == cartes[1][1] else 0) + (0.04 if b - a == 1 else 0)
        return f
    valeur = cs_meilleure_main(cartes + tableau)[0]
    return [0.2, 0.45, 0.62, 0.72, 0.8, 0.85, 0.9, 0.96, 0.99][valeur[0]] + (valeur[1] / 13 * 0.08 if len(valeur) > 1 else 0)


@jeu("casino")
def cerveau_casino(etat, i, mem):
    from casino import cs_valeur_bj, CS_MISE_MIN
    if i >= etat["nb_joueurs"]:
        return None
    jeu_cs, phase, t = etat["jeu"], etat["phase"], etat.get("t")
    jetons = etat["jetons"][i]
    if t is None:
        return None
    # Quelqu un veut rentrer au hall : le bot suit, sinon un joueur seul avec
    # des bots n aurait jamais la majorite.
    if etat["votes_hall"][i] is None and any(v is not None for v in etat["votes_hall"]):
        return lent({"type": "cs_hall"}, 1.0, 3.0)
    if jeu_cs in ("roulette", "blackjack") and phase == "mises":
        a_mise = bool(t["mises"][i])
        if not a_mise and jetons >= CS_MISE_MIN:
            montant = max(CS_MISE_MIN, min(jetons, random.choice([10, 20, 20, 50, 50, 100])))
            if jeu_cs == "roulette":
                pari = random.choice(CS_PARIS_BOT) if random.random() < 0.8 else "n" + str(random.randint(0, 36))
                from casino import cs_pari_valide
                if not cs_pari_valide(pari):
                    pari = random.choice(CS_PARIS_BOT)
                return lent({"type": "cs_rl_miser", "pari": pari, "montant": montant}, 2.0, 6.0)
            return lent({"type": "cs_bj_miser", "montant": montant}, 2.0, 6.0)
        if not t["prets"][i]:
            return lent({"type": "cs_pret"}, 1.0, 3.0)
        return None
    if jeu_cs == "blackjack" and phase == "jeu" and t["courantes"][i] is not None:
        main = t["mains"][i][t["courantes"][i]]
        total, souple = cs_valeur_bj(main["cartes"])
        visible = t["croupier"][0] if t["croupier"] else "T"
        v_crp = 10 if visible[0] in "TJQK" else (11 if visible[0] == "A" else int(visible[0]))
        if len(main["cartes"]) == 2 and total in (10, 11) and jetons >= main["mise"] and v_crp < total:
            return lent({"type": "cs_bj_doubler"}, 1.5, 3.0)
        if souple:
            tirer = total < 18
        elif total <= 11:
            tirer = True
        elif total <= 16:
            tirer = v_crp >= 7 or (total == 12 and v_crp <= 3)
        else:
            tirer = False
        return lent({"type": "cs_bj_tirer" if tirer else "cs_bj_rester"}, 1.5, 3.0)
    if jeu_cs == "poker" and phase == "jeu" and t.get("courant") == i:
        force = _cs_force_poker(t["cartes"][i], t["tableau"])
        du = t["mise_max"] - t["mise_tour"][i]
        pot = sum(t["engage"])
        cote = du / (du + pot) if du > 0 else 0
        if force > 0.7 and random.random() < 0.6 and jetons > du:
            total = t["mise_max"] + t["relance_min"] * random.choice([1, 1, 2, 3])
            m = {"type": "cs_pk_relancer", "montant": total}
            if total >= t["mise_tour"][i] + jetons:
                m = {"type": "cs_pk_relancer", "tapis": True}
            return lent(m, 2.0, 5.0)
        if du <= 0:
            return lent({"type": "cs_pk_suivre"}, 1.5, 4.0)
        if force >= cote + 0.15 or du <= 20 or random.random() < 0.08:
            return lent({"type": "cs_pk_suivre"}, 2.0, 5.0)
        return lent({"type": "cs_pk_coucher"}, 2.0, 4.0)
    return None


# =============================================================
# PICHENETTE FC (foot a pichenettes)
# Le bot « imagine » quelques tirs avec la vraie physique (simuler, sans
# connaitre les visees adverses, secretes) et garde le meilleur, puis le joue
# avec un peu de maladresse.
# =============================================================
@jeu("pichenette")
def cerveau_pichenette(etat, i, mem):
    from pichenette import (FORMATIONS, NB_PALETS, OBJETS, PF_CONFIG, simuler, tirs_par_joueur,
                            _visees_equipe, _geles)
    if i >= etat["nb_joueurs"]:
        return None
    e = etat["equipe_de"][i]
    if e is None:
        return None
    phase = etat["phase"]
    if phase == "formation":
        f = etat["formations"][e]
        if f["valide"]:
            return None
        # Seul dans son equipe : il choisit. Avec des coequipiers, il valide
        # le choix en cours (sans l ecraser) apres un moment.
        if len(etat["equipes"][e]) == 1:
            return lent({"type": "pf_formation", "attaque": random.choice(list(FORMATIONS)),
                         "defense": random.choice(list(FORMATIONS)), "valider": True}, 3.0, 8.0)
        return lent({"type": "pf_formation", "valider": True}, 8.0, 15.0)
    if phase != "visee" or etat["prets"][i]:
        return None
    # Mode objets : une fois par tour, il tente parfois un objet de la reserve.
    if etat.get("mode") == "objets" and etat["reserves"][e] and str(e) not in etat["activations"] \
            and mem.get("pf_objet_tour") != etat["tour"]:
        mem["pf_objet_tour"] = etat["tour"]
        if random.random() < 0.6:
            oid = random.choice(etat["reserves"][e])
            c = OBJETS[oid]["cible"]
            cible = None
            if c == "palet_adverse":
                cible = random.randrange((1 - e) * NB_PALETS, (2 - e) * NB_PALETS)
            elif c == "palets_miens":
                cible = random.sample(range(e * NB_PALETS, (e + 1) * NB_PALETS), 2)
            elif c == "point":
                bx, by = etat["balle"]
                cible = [round(bx, 3), round(by + (0.15 if e == 1 else -0.15), 3)]
            elif c == "joueur_adverse":
                cible = random.choice(etat["equipes"][1 - e])
            return lent({"type": "pf_objet", "objet": oid, "cible": cible}, 1.0, 4.0)
    palets, balle = etat["palets"], etat["balle"]
    pris = {v["palet"] for j, vs in _visees_equipe(etat, e).items() if j != i for v in vs}
    pris |= _geles(etat)
    miens = [k for k in range(e * NB_PALETS, (e + 1) * NB_PALETS) if k not in pris]
    if not miens:
        return lent({"type": "pf_viser", "tirs": [], "pret": True})
    sens = 1 if e == 0 else -1            # l equipe 0 attaque vers les y positifs
    ly = PF_CONFIG["terrain"]["longueur"] / 2
    but = (0.0, sens * ly)
    r = PF_CONFIG["palet"]["rayon"] + PF_CONFIG["balle"]["rayon"]

    def note(res):
        if res["but"] == e:
            return 100
        if res["but"] is not None:
            return -100
        bx, by = res["balle"]
        return sens * by * 10 - abs(bx) * 2

    def visee_vers(k, cx, cy, force):
        dx, dy = cx - palets[k][0], cy - palets[k][1]
        lg = math.hypot(dx, dy) or 1
        return (k, dx / lg, dy / lg, force)

    gx, gy = but[0] - balle[0], but[1] - balle[1]
    lg = math.hypot(gx, gy) or 1
    contact = (balle[0] - gx / lg * r * 0.9, balle[1] - gy / lg * r * 0.9)
    candidats = []
    for k in miens:
        for decal in (-0.02, 0.0, 0.02):
            for force in (0.45, 0.7, 0.95):
                candidats.append([visee_vers(k, contact[0] + decal, contact[1], force)])
    meilleur, score = None, -1e9
    for tirs in random.sample(candidats, min(len(candidats), 18)):
        s = note(simuler(palets, balle, tirs)) + random.random()
        if s > score:
            meilleur, score = tirs, s
    tirs = list(meilleur)
    if tirs_par_joueur(etat, i) > 1:
        # Deuxieme capsule : la plus reculee vient defendre devant son but.
        restants = [k for k in miens if k != tirs[0][0]]
        if restants:
            k = min(restants, key=lambda k: sens * palets[k][1])
            tirs.append(visee_vers(k, balle[0] * 0.5, -sens * ly * 0.6, 0.35))
    sortie = []
    for k, dx, dy, force in tirs:
        a = math.atan2(dy, dx) + random.gauss(0, 0.05)
        sortie.append({"palet": k, "dx": round(math.cos(a), 4), "dy": round(math.sin(a), 4),
                       "force": round(min(1.0, max(0.1, force + random.gauss(0, 0.06))), 3)})
    return lent({"type": "pf_viser", "tirs": sortie, "pret": True}, 3.0, 9.0)


# =============================================================
# LA TOURNEE (plateau + mini-jeux)
# Les mini-jeux se jouent sur les telephones : le bot envoie un score
# credible (au hasard dans une fourchette de joueur moyen) au bout du temps
# du mini-jeu.
# =============================================================
def _tr_score(m):
    if m.get("bot"):
        return round(random.uniform(*m["bot"]))
    if m.get("sens") == "petit":
        # Temps (ms), erreurs... : plus petit = mieux.
        return round(m["max"] * random.uniform(0.04, 0.35))
    return round(m["max"] * random.uniform(0.25, 0.8))


def _tr_direct(mj, score, consignes):
    """Ou en est le bot a chaque instant, pour que les autres le voient jouer (« tr_direct »)."""
    def pendant(part):
        joue = max(0.0, (part - consignes) / (1 - consignes))
        if joue <= 0:
            return None
        b = {"v": round(score * joue)} if mj["sens"] == "grand" else {"n": 1 + int(joue * 3), "m": 3}
        return {"type": "tr_direct", "cle": mj["graine"], "b": b}
    return pendant


def _tr_jouer(type_msg, mj, maxi, mem, debut, fin):
    """Un score de joueur moyen, au bout d un temps de jeu credible."""
    if mem.get("tr_jeu", (None,))[0] != mj["graine"]:
        mem["tr_jeu"] = (mj["graine"], _tr_score({"sens": mj["sens"], "max": maxi}))
    score = mem["tr_jeu"][1]
    m = lent({"type": type_msg, "score": score}, mj["consignes"] + mj["duree"] * debut, mj["consignes"] + mj["duree"] * fin)
    m["_pendant"] = _tr_direct(mj, score, min(0.9, mj["consignes"] / (mj["consignes"] + mj["duree"] * debut)))
    return m


@jeu("tournee")
def cerveau_tournee(etat, i, mem):
    from tournee import _OBJETS, _minijeu
    if i >= etat["nb_joueurs"] or etat["partis"][i]:
        return None
    phase = etat["phase"]
    if phase == "des":
        cle = str(i)
        if cle not in etat["des"]:
            poche = etat["objets"][i]
            deja = cle in etat.get("objet_tour", {})
            if poche and not deja and random.random() < 0.5:
                autres = [j for j in range(etat["nb_joueurs"]) if j != i and not etat["partis"][j]]
                for o in poche:
                    d = _OBJETS.get(o, {})
                    if d.get("passif") or d.get("piege") or d.get("taxi"):
                        continue
                    m = {"type": "tr_objet", "objet": o}
                    if d.get("cible"):
                        cibles = [j for j in autres if not d.get("vol_objet") or etat["objets"][j]]
                        if not cibles:
                            continue
                        # On vise le plus riche.
                        m["cible"] = max(cibles, key=lambda j: (etat["pieces"][j], random.random()))
                    if d.get("choix_de"):
                        m["valeur"] = random.randint(5, 10)
                    return lent(m, 2.0, 4.0)
            return lent({"type": "tr_lancer", "des": 2 if random.random() < 0.3 else 1}, 2.0, 5.0)
        options = etat["options"].get(cle)
        if options and cle not in etat["choix"]:
            # Pas de peage si on peut l eviter, sinon au hasard.
            sans = [k for k, o in enumerate(options) if not o.get("peage")]
            return lent({"type": "tr_chemin", "choix": random.choice(sans or list(range(len(options))))}, 1.5, 4.0)
        return None
    if phase == "duel":
        jeu = etat["duel"]["jeu"]
        if i in etat["duel"]["joueurs"] and str(i) not in etat["scores_duel"]:
            return _tr_jouer("tr_duel", jeu, jeu["max"], mem, 0.5, 0.9)
        return None
    if phase in ("boutique", "distribution") and str(i) in etat["a_distribuer"] and str(i) not in etat["distributions"]:
        autres = [j for j in range(etat["nb_joueurs"]) if j != i and not etat["partis"][j]]
        if autres:
            return lent({"type": "tr_distribuer", "cibles": [random.choice(autres) for _ in range(etat["a_distribuer"][str(i)])]},
                        2.0, 5.0)
    if phase == "boutique":
        cle = str(i)
        if cle in etat["boutiques"] and cle not in etat["achats"]:
            stock = [s for s in etat["boutiques"][cle]["stock"] if s["prix"] <= etat["pieces"][i] - 3]
            objet = random.choice(stock)["id"] if stock and random.random() < 0.7 else None
            return lent({"type": "tr_acheter", "objet": objet}, 2.0, 6.0)
        return None
    if phase == "minijeu":
        if str(i) in etat["scores"]:
            return None
        mj = etat["minijeu"]
        m = _minijeu(mj["id"])
        return _tr_jouer("tr_score", mj, m["max"], mem, 0.6, 0.95)
    if phase == "resultats":
        if not etat["suivants"][i]:
            return lent({"type": "tr_suivant"}, 4.0, 9.0)
    return None


# =============================================================
# ROYAUMES (conquete)
# =============================================================
@jeu("conquete")
def cerveau_conquete(etat, i, mem):
    from conquete import sw_possibles, _menaces, _region
    if etat["phase"] != "jeu" or etat["joueur"] != i:
        return None
    etape = etat["etape"]
    j = etat["j"][i]
    if etape == "choix":
        file = etat["file"]
        rangs = [r for r in range(min(len(file), j["pieces"] + 1, 4))]
        rang = max(rangs, key=lambda r: file[r]["pions"] + file[r]["pieces"] - 1.5 * r + random.random())
        return lent({"type": "sw_choisir", "rang": rang}, 2.0, 5.0)
    p = etat["peuples"].get(str(j["actif"])) if j["actif"] is not None else None
    if p is None:
        return None
    miennes = [r for r, reg in enumerate(etat["regions"]) if reg["p"] == p["id"]]
    pions_sur = sum(etat["regions"][r]["pions"] for r in miennes)
    if etape in ("action", "conquete"):
        dispo = p["main"] + (0 if etat["tour"]["rassemble"] else sum(etat["regions"][r]["pions"] - 1 for r in miennes))
        if etape == "action" and not etat["tour"]["choisi"] and p["tours"] >= 2 \
                and dispo < 3 and random.random() < 0.7:
            return lent({"type": "sw_declin"}, 2.0, 4.0)
        possibles = sw_possibles(etat)
        if possibles:
            def interet(r):
                reg = etat["regions"][int(r)]
                return (reg["j"] is not None and reg["j"] != i) * 1.5 - possibles[r]["cout"] * 0.5 + random.random()
            abordables = [r for r in possibles if possibles[r]["cout"] <= dispo]
            if abordables:
                r = max(abordables, key=interet)
                return lent({"type": "sw_conquerir", "region": int(r)}, 1.5, 3.5)
            if dispo >= 1 and not etat["tour"]["de_utilise"]:
                proches = [r for r in possibles if possibles[r]["cout"] <= dispo + 2]
                if proches:
                    r = min(proches, key=lambda r: possibles[r]["cout"])
                    return lent({"type": "sw_tenter", "region": int(r)}, 2.0, 4.0)
        return lent({"type": "sw_fin_conquete"}, 1.5, 3.0)
    if etape == "redeploiement":
        total = pions_sur + p["main"]
        if not miennes:
            return lent({"type": "sw_redeployer", "pions": {}}, 1.5, 3.0)
        rep = {r: 1 for r in miennes}
        reste = total - len(miennes)
        if reste < 0:
            return None             # cas tordu : le minuteur redeploiera d office
        ordre = sorted(miennes, key=lambda r: (-_menaces(etat, i, r), random.random()))
        k = 0
        while reste > 0:
            rep[ordre[k % len(ordre)]] += 1
            reste -= 1
            k += 1
        return lent({"type": "sw_redeployer", "pions": {str(r): v for r, v in rep.items()}}, 2.0, 4.0)
    return None


# =============================================================
# BEERBATTLE (plateau de cartes)
# Meme logique que les joueurs fictifs de la page : boire le moins, viser
# le verre le plus plein.
# =============================================================
def _bb_observer(mem, msg):
    if msg.get("type") == "bb_carte_case":
        mem["bb_carte"] = msg.get("carte")


def _bb_pas_vers(depuis, vers, portee):
    l, c, reste = depuis["ligne"], depuis["colonne"], portee
    while reste > 0 and (l != vers["ligne"] or c != vers["colonne"]):
        if l != vers["ligne"]:
            l += 1 if vers["ligne"] > l else -1
        else:
            c += 1 if vers["colonne"] > c else -1
        reste -= 1
    if (l, c) == (depuis["ligne"], depuis["colonne"]):
        return None
    return l, c


@jeu("beerbattle", observer=_bb_observer)
def cerveau_beerbattle(etat, i, mem):
    n = etat["nb_joueurs"]
    if i >= n:
        return None
    if etat["elimine"][i]:
        return _pari(etat, i, [not x for x in etat["elimine"]], "bb_parier") if etat["phase"] == "jeu" else None
    taille = len(etat["plateau"])
    pos = etat["positions"]
    if etat["phase"] == "placement":
        if etat["joueur_en_placement"] != i:
            return None
        libres = []
        for l in range(taille):
            for c in range(taille):
                if any(p and p["ligne"] == l and p["colonne"] == c and not etat["elimine"][k]
                       for k, p in enumerate(pos)):
                    continue
                proche = min([abs(p["ligne"] - l) + abs(p["colonne"] - c) for k, p in enumerate(pos) if p and k != i] or [99])
                libres.append((proche + random.random(), l, c))
        if not libres:
            return None
        libres.sort(reverse=True)
        _, l, c = random.choice(libres[:4])
        return lent({"type": "bb_placer", "ligne": l, "colonne": c})
    if etat["phase"] != "jeu" or etat["joueur_courant"] != i:
        return None
    main = etat["mains"][i]
    moi = pos[i]
    if moi is None:
        return None
    if etat["action_faite"]:
        carte = etat["plateau"][moi["ligne"]][moi["colonne"]]
        if carte is None:
            return lent({"type": "bb_ramasser", "decision": "rien"}, 1.0, 2.0)
        if len(main) < etat["max_cartes"]:
            return lent({"type": "bb_ramasser", "decision": "prendre"}, 1.0, 2.0)
        # Main pleine : on echange la plus faible carte de deplacement contre mieux.
        faibles = [k for k, c in enumerate(main) if c["type"] == "deplacement"]
        if faibles and carte["type"] != "deplacement":
            return lent({"type": "bb_ramasser", "decision": "echanger", "index_echange": faibles[0]}, 1.0, 2.0)
        return lent({"type": "bb_ramasser", "decision": "rien"}, 1.0, 2.0)
    vivants = [{"index": k, "pos": p, "dist": abs(p["ligne"] - moi["ligne"]) + abs(p["colonne"] - moi["colonne"])}
               for k, p in enumerate(pos) if k != i and p and not etat["elimine"][k]]
    if not vivants:
        return lent({"type": "bb_ne_rien_faire"})

    def idx(t):
        return next((k for k, c in enumerate(main) if c["type"] == t), -1)

    def trier(liste):
        return sorted(liste, key=lambda v: (-etat["verres"][v["index"]], random.random()))

    gorgees = [k for k, c in enumerate(main) if c["type"] == "gorgee"]
    meilleure = max(gorgees, key=lambda k: main[k]["valeur"]) if gorgees else -1
    armes = etat["armes"][i]

    def a_portee(d):
        return any(d <= (6 if a["type"] == "roi" else 2) for a in armes)

    if idx("dame") >= 0 and etat["verres"][i] >= 11:
        return lent({"type": "bb_dame", "cible": i, "index_carte": idx("dame")})
    portees = [v for v in vivants if v["dist"] >= 1 and a_portee(v["dist"])]
    if portees:
        cible = trier(portees)[0]
        if idx("joker") >= 0:
            return lent({"type": "bb_attaquer", "cible": cible["index"], "index_carte": idx("joker"), "type_attaque": "joker"})
        if meilleure >= 0:
            return lent({"type": "bb_attaquer", "cible": cible["index"], "index_carte": meilleure, "type_attaque": "arme"})
    ici = [v for v in vivants if v["dist"] == 0]
    if ici:
        cible = trier(ici)[0]
        if idx("as") >= 0:
            return lent({"type": "bb_attaquer", "cible": cible["index"], "index_carte": idx("as"), "type_attaque": "as"})
        if meilleure >= 0:
            return lent({"type": "bb_attaquer", "cible": cible["index"], "index_carte": meilleure, "type_attaque": "cc_gorgee"})
        return lent({"type": "bb_attaquer", "cible": cible["index"], "type_attaque": "cc_mains_nues"})
    voisins = [v for v in vivants if v["dist"] == 1]
    if idx("as") >= 0 and voisins:
        cible = trier(voisins)[0]
        return lent({"type": "bb_as_deplacer", "ligne": cible["pos"]["ligne"], "colonne": cible["pos"]["colonne"],
                     "cible": cible["index"], "index_carte": idx("as")})
    if not armes:
        for t in ("roi", "valet"):
            if idx(t) >= 0:
                return lent({"type": "bb_poser_arme", "index_carte": idx(t)})
    cible = trier(vivants)[0]
    k_depl = idx("deplacement")
    portee = main[k_depl]["valeur"] if k_depl >= 0 else 1
    dest = _bb_pas_vers(moi, cible["pos"], portee)
    if dest:
        return lent({"type": "bb_deplacer", "ligne": dest[0], "colonne": dest[1],
                     "via_carte": k_depl >= 0, "index_carte": k_depl if k_depl >= 0 else None})
    return lent({"type": "bb_ne_rien_faire"})


# =============================================================
# UNDERCOVER (indices a l oral)
# Un bot ne parle pas : a son tour il touche « J ai parle » apres un temps
# de parole, puis vote au hasard (il n a entendu personne). Mr White elimine
# tente un mot de la meme famille.
# =============================================================
@jeu("undercover")
def cerveau_undercover(etat, i, mem):
    from undercover import _orateur
    from undercover_mots import paires
    if i >= etat["nb_joueurs"]:
        return None
    phase = etat["phase"]
    if phase == "lecture":
        if etat["vivants"][i] and not etat["prets"][i]:
            return lent({"type": "uc_pret"}, 2.0, 5.0)
        return None
    if phase in ("indices", "vote") and not etat["vivants"][i]:
        if str(i) in etat["paris"]:
            return None
        vivants = [k for k in range(etat["nb_joueurs"]) if etat["vivants"][k]]
        return lent({"type": "uc_parier", "cible": random.choice(vivants)}, 2.0, 5.0)
    if phase == "indices":
        if _orateur(etat) == i:
            return lent({"type": "uc_fini"}, 4.0, 7.0)
        return None
    if phase == "vote":
        if not etat["vivants"][i] or str(i) in etat["votes"]:
            return None
        candidats = [j for j in (etat["departage"] or
                                 [k for k in range(etat["nb_joueurs"]) if etat["vivants"][k]]) if j != i]
        if not candidats:
            return None
        return lent({"type": "uc_voter", "cible": random.choice(candidats)}, 6.0, 15.0)
    if phase == "mrwhite":
        elim = etat.get("elimination") or {}
        if elim.get("joueur") == i and etat.get("devinette") is None:
            mots = [m for _, a, b in paires(etat["famille"]) for m in (a, b)]
            return lent({"type": "uc_deviner", "mot": random.choice(mots) if mots else "bière"}, 5.0, 10.0)
    return None


# =============================================================
# GRIBOUILLOPHONE (ecrire, dessiner, deviner)
# Le bot ecrit des phrases de la banque, gribouille des traits au hasard,
# « devine » un dessin par une phrase au hasard, et vote au hasard. C est
# Admin01 (l hote) qui mene la revelation.
# =============================================================
_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def _td_points(points):
    out = []
    for x, y in points:
        for v in (x, y):
            out.append(_B64[v // 64] + _B64[v % 64])
    return "".join(out)


def td_gribouillis():
    """Quelques traits au hasard dans le cadre 400 x 300 (format de la page)."""
    traits = []
    for _ in range(random.randint(2, 6)):
        x, y = random.randint(60, 340), random.randint(50, 250)
        pts = []
        for _ in range(random.randint(8, 30)):
            x = min(400, max(0, x + random.randint(-25, 25)))
            y = min(300, max(0, y + random.randint(-25, 25)))
            pts.append((x, y))
        traits.append({"c": random.randint(0, 7), "e": random.randint(0, 2), "p": _td_points(pts)})
    return traits


@jeu("telephone")
def cerveau_telephone(etat, i, mem):
    from telephone import _nature, _candidats_final, TD_CONFIG
    from telephone_phrases import PHRASES
    if i >= etat["nb_joueurs"]:
        return None
    phase = etat["phase"]
    if phase == "etape":
        if etat["envoyes"][i]:
            return None
        nature = _nature(etat)
        if nature == "dessin":
            return lent({"type": "td_contribuer", "contenu": td_gribouillis()}, 8.0, 20.0)
        texte = etat["suggestions"][i] if nature == "phrase" and etat["suggestions"][i] else random.choice(PHRASES)
        return lent({"type": "td_contribuer", "contenu": texte}, 6.0, 15.0)
    if phase == "revelation":
        # Une reaction de temps en temps : c est elle qui designe le meilleur moment.
        r = etat["revelation"]
        vu = [r["album"], r["montre"]]
        if mem.get("td_vu") != vu:
            mem["td_vu"] = vu
            if random.random() < 0.5:
                return lent({"type": "td_reaction", "emoji": random.choice(TD_CONFIG["reactions"]),
                             "album": r["album"], "cible": r["montre"] - 1}, 1.0, 3.0)
        return None
    if phase == "vote_final":
        if str(i) in etat["votes_final"]:
            return None
        cands = [c for c in _candidats_final(etat) if etat["albums"][c[0]][c[1]]["auteur"] != i]
        if cands:
            a, k = random.choice(cands)
            return lent({"type": "td_voter", "album": a, "cible": k}, 3.0, 8.0)
    return None


# =============================================================
# LE BARATIN (fausses reponses)
# =============================================================
# Quand les mensonges de la maison sont tous pris.
BA_MENSONGES = ("une chaussette", "du camembert", "un trombone", "leur voisin", "un accordéon", "la belle-mère", "du ketchup",
                "un poney", "trois petits pois", "un tournevis", "la sieste", "une brouette")


@jeu("baratin")
def cerveau_baratin(etat, i, mem):
    if i >= etat["nb_joueurs"]:
        return None
    phase, c = etat["phase"], str(i)
    if phase == "ecriture" and c not in etat["mensonges"]:
        q = etat["tirage"][etat["manche"]]
        if i not in etat["trouveurs"] and random.random() < 0.05:
            texte = q[2]                 # il savait
        else:
            pris = {m.lower() for m in etat["mensonges"].values()}
            texte = random.choice([m for m in q[4] if m.lower() not in pris] or BA_MENSONGES)
        return lent({"type": "ba_ecrire", "manche": etat["manche"] + 1, "texte": texte}, 5.0, 14.0)
    if phase == "vote" and c not in etat["votes"] and i not in etat["trouveurs"]:
        choix = [k for k, r in enumerate(etat["reponses"]) if i not in r["auteurs"]]
        return lent({"type": "ba_voter", "manche": etat["manche"] + 1, "choix": random.choice(choix)}, 4.0, 10.0)
    if phase == "revelation":
        d = etat["resultat"]["distribution"]
        autres = _presents(etat, sauf=i)
        if d and d["joueur"] == i and d["pour"] is None and autres:
            return lent({"type": "ba_distribuer", "pour": [random.choice(autres) for _ in range(d["nb"])]}, 5.0, 8.0)
        if not etat["suivants"][i]:
            return lent({"type": "ba_suivant"}, 6.0, 10.0)
    return None


# =============================================================
# LA BOMBE (mots contre la montre)
# Le bot pioche un mot du dictionnaire ; il hesite plus longtemps sur une syllabe
# corsee, et se trompe parfois.
# =============================================================
@jeu("bombe")
def cerveau_bombe(etat, i, mem):
    if etat["phase"] != "meche" or etat["joueur"] != i:
        return None
    from bombe_mots import EXEMPLES, SYLLABES, reduire, un_mot
    syllabe = etat["syllabe"]
    corse = syllabe in SYLLABES["corse"]
    if random.random() < 0.12:
        return lent({"type": "bo_proposer", "mot": "bla" + syllabe.lower() + "zut", "passe": etat["passe"]}, 1.5, 4.0)
    mots = [m for m in EXEMPLES[syllabe] if reduire(m) not in etat["dits"]]
    mot = random.choice(mots) if mots and random.random() < 0.8 else un_mot(syllabe, etat["dits"])
    return lent({"type": "bo_proposer", "mot": mot or "?", "passe": etat["passe"]}, 3.0, 13.0 if corse else 8.0)


# =============================================================
# LES ENCHERES (annoncer, monter, defier)
# Chaque bot se croit capable d un certain nombre, tire une fois par lot.
# Greffier, il coche des reponses au rythme d un joueur qui parle.
# =============================================================
@jeu("encheres")
def cerveau_encheres(etat, i, mem):
    if i >= etat["nb_joueurs"]:
        return None
    phase, e = etat["phase"], etat["enchere"]
    mise = etat["tirage"][min(etat["lot"], len(etat["tirage"]) - 1)][0]
    if phase == "enchere":
        cle = (etat["lot"], etat["theme_change"])
        if mem.get("en_lot") != cle:
            mem["en_lot"], mem["en_cap"] = cle, mise + random.randint(1, 8)
        if e is None:
            return lent({"type": "en_encherir", "n": mise + random.randint(0, 2)}, 3.0, 8.0) if i == etat["ouvreur"] else None
        if e["joueur"] == i:
            return None
        if e["n"] < mem["en_cap"]:
            return lent({"type": "en_encherir", "n": e["n"] + random.choice([1, 1, 2])}, 3.0, 9.0)
        if e["n"] > mem["en_cap"] + 1:
            return lent({"type": "en_defier", "n": e["n"]}, 3.0, 9.0)
        return None
    if phase == "chrono" and i == etat["greffier"]:
        return lent({"type": "en_compter", "compte": etat["compte"] + 1}, 1.5, 5.0)
    if phase == "jugement" and str(i) not in etat["votes"] and i not in (e["joueur"], etat["challenger"]):
        return lent({"type": "en_voter", "reussi": etat["compte"] >= etat["objectif"]}, 1.5, 4.0)
    if phase == "resultat" and not etat["suivants"][i]:
        return lent({"type": "en_suivant"}, 4.0, 8.0)
    return None


# =============================================================
# LE PETIT BAC DU COMPTOIR
# Le bot ne lit que la lettre affichee, sa feuille et, une fois devoilees, les
# reponses a contester ou a juger. Il ecrit des mots passe-partout.
# =============================================================
@jeu("petitbac")
def cerveau_petitbac(etat, i, mem):
    from petitbac import PB_CONFIG, _a_juger
    from petitbac_categories import PB_MOTS_BOTS
    if i >= etat["nb_joueurs"]:
        return None
    phase, manche = etat["phase"], etat["manche"] + 1
    if phase == "ecriture" and not etat["finis"][i]:
        feuille = list(etat["reponses"].get(str(i)) or [""] * PB_CONFIG["categories_par_manche"])
        vides = [k for k, t in enumerate(feuille) if not t]
        if not vides:
            return lent({"type": "pb_bac", "manche": manche, "reponses": feuille}, 2.0, 6.0)
        # Il cale parfois sur la derniere case : tout le monde ne finit pas sa feuille.
        if len(vides) == 1 and mem.get("pb_cale", (0, None))[0] != manche:
            mem["pb_cale"] = (manche, random.random() < 0.5)
        if len(vides) == 1 and mem["pb_cale"][1]:
            return None
        feuille[vides[0]] = random.choice(PB_MOTS_BOTS[etat["tirage"][etat["manche"]]["lettre"]])
        return lent({"type": "pb_ecrire", "manche": manche, "reponses": feuille}, 5.0, 14.0)
    if phase == "controle" and not etat["suivants"][i]:
        cibles = [g["id"] for g in etat["groupes"] if i not in g["joueurs"] and not g["conteste_par"]]
        if cibles and mem.get("pb_conteste") != manche:
            mem["pb_conteste"] = manche
            mem["pb_cible"] = random.choice(cibles) if random.random() < 0.25 else None
        if mem.get("pb_cible") in cibles:
            return lent({"type": "pb_contester", "groupe": mem["pb_cible"]}, 3.0, 7.0)
        return lent({"type": "pb_suivant", "phase": phase}, 6.0, 14.0)
    if phase == "vote":
        a_juger = _a_juger(etat, i)
        if a_juger:
            return lent({"type": "pb_voter", "groupe": a_juger[0], "valable": random.random() < 0.55}, 2.0, 5.0)
        return None
    if phase == "resultat":
        d = etat["resultat"]["distribution"]
        autres = _presents(etat, sauf=i)
        if d and d["joueur"] == i and d["pour"] is None and autres:
            return lent({"type": "pb_distribuer", "pour": [random.choice(autres) for _ in range(d["nb"])]}, 4.0, 8.0)
        if not etat["suivants"][i]:
            return lent({"type": "pb_suivant", "phase": phase}, 4.0, 9.0)
    return None


# =============================================================
# LE PACTE (partager ou trahir)
# Le bot ne lit que l etat public : la confiance, la cagnotte, et ce que
# l autre lui a fait la derniere fois. Jamais la signature d en face.
# =============================================================
@jeu("pacte")
def cerveau_pacte(etat, i, mem):
    if i >= etat["nb_joueurs"]:
        return None
    if etat["phase"] == "bilan" and not etat["suivants"][i]:
        return lent({"type": "pa_suivant"}, 4.0, 8.0)
    if etat["phase"] != "nego":
        return None
    if etat["indic"] == i:
        if etat["pari"] is not None:
            return None
        return lent({"type": "pa_parier", "paire": random.randrange(len(etat["paires"])),
                     "issue": random.choices(["partage", "trahison", "double"], [5, 4, 1])[0]}, 5.0, 14.0)
    paire = next((p for p in etat["paires"] if i in p["joueurs"]), None)
    if paire is None or str(i) in etat["choix"]:
        return None
    autre = next(j for j in paire["joueurs"] if j != i)
    trahir = 0.25 + (0.3 if etat["confiance"][autre] == 0 else 0) + (0.02 * paire["cagnotte"] if paire["cagnotte"] > 12 else 0)
    if etat["souvenirs"].get(f"{autre}>{i}") == "trahir":
        trahir += 0.25
    if etat["manche"] + 1 == etat["nb_manches"]:
        trahir += 0.2
    return lent({"type": "pa_signer", "choix": "trahir" if random.random() < trahir else "partager"}, 6.0, 16.0)


# =============================================================
# LES EPREUVES ECLAIR (mini-jeux de La Tournee)
# =============================================================
@jeu("eclair")
def cerveau_eclair(etat, i, mem):
    from tournee import _minijeu
    if i >= etat["nb_joueurs"] or etat["partis"][i]:
        return None
    if etat["phase"] == "epreuve" and str(i) not in etat["scores"]:
        mj = etat["minijeu"]
        m = _tr_jouer("ec_score", mj, _minijeu(mj["id"])["max"], mem, 0.6, 0.95)
        pendant = m["_pendant"]

        def en_direct(part):
            d = pendant(part)
            return d and dict(d, type="ec_direct")
        m["_pendant"] = en_direct
        return m
    if etat["phase"] in ("presentation", "resultats") and not etat["suivants"][i]:
        return lent({"type": "ec_suivant"}, 3.0, 7.0)
    return None


# =============================================================
# LA BOURSE DU COMPTOIR (acheter, vendre, mentir)
# Le bot lit ce qu il verrait a l ecran : les cours, la surchauffe, SON tuyau, les
# rumeurs et la reputation de leurs auteurs. Jamais le mouvement a venir.
# =============================================================
@jeu("bourse")
def cerveau_bourse(etat, i, mem):
    if i >= etat["nb_joueurs"] or etat["partis"][i]:
        return None
    if etat["phase"] == "bilan" and not etat["suivants"][i]:
        return lent({"type": "br_suivant"}, 4.0, 8.0)
    if etat["phase"] != "marche" or etat["valides"][i]:
        return None
    if mem.get("br_seance") != etat["seance"]:
        mem.update(br_seance=etat["seance"], br_parle=random.random() < 0.6)
    tuyaux = etat["tuyaux"].get(str(i), [])
    if mem["br_parle"] and tuyaux and not any(r["joueur"] == i for r in etat["rumeurs"]):
        t = tuyaux[0]
        sens, boisson = t["sens"], t["boisson"]
        if random.random() < 0.4:            # il ment
            sens = {"monte": "baisse", "baisse": "monte", "krach": "monte"}[sens]
            boisson = random.randrange(len(etat["prix"])) if boisson is None else boisson
        return lent({"type": "br_rumeur", "sens": sens, "boisson": boisson}, 4.0, 12.0)
    if str(i) not in etat["ordres"]:
        return lent({"type": "br_ordres", "cave": _br_cave(etat, i, tuyaux)}, 5.0, 14.0)
    return lent({"type": "br_valider"}, 2.0, 5.0)


def _br_cave(etat, i, tuyaux):
    prix, risque = etat["prix"], etat["chaleur"] / 100
    if any(t["sens"] == "krach" for t in tuyaux):
        return [0] * len(prix)
    note = [(12 - p) * 0.15 - risque * p / 2 + random.uniform(-0.8, 0.8) for p in prix]
    for t in tuyaux:
        note[t["boisson"]] += 4 if t["sens"] == "monte" else -5
    for r in etat["rumeurs"]:
        j = r["joueur"]
        if j != i and r["boisson"] is not None:
            confiance = (etat["vraies"][j] + 1) / (etat["vraies"][j] + etat["fausses"][j] + 2)
            note[r["boisson"]] += (4 * confiance - 1.4) * (1 if r["sens"] == "monte" else -1)
    cave = [0] * len(prix)
    argent = etat["argent"][i] + sum(q * p for q, p in zip(etat["cave"][i], prix))
    for b in sorted(range(len(prix)), key=lambda b: -note[b]):
        while note[b] > 0.3 and sum(cave) < 10 and argent >= prix[b]:
            cave[b] += 1
            argent -= prix[b]
    return cave


# LE POSTE-FRONTIERE (un Douanier contre toute la file)
# Un bot ne parle pas : Douanier, il laisse a chacun le temps de repondre et
# suit surtout les lettres. Dans la file, il ne lit que son propre secret.
# =============================================================
@jeu("poste")
def cerveau_poste(etat, i, mem):
    from poste import CHAMPS, _attendus, _compter_lettres, po_prive
    s, phase = etat["s"], etat["phase"]
    if i >= etat["nb_joueurs"] or s is None:
        return None
    service = etat["service"] + 1

    def dire(quoi, mini, maxi, **m):
        return lent({"type": "po_" + quoi, "service": service, **m}, mini, maxi)
    if phase == "papiers" and i in _attendus(etat):
        return dire("pret", 4.0, 9.0)
    if phase == "bilan" and not etat["suivants"][i]:
        return dire("suivant", 6.0, 10.0)
    if i == s["douanier"]:
        if phase == "guichet":
            j = s["au_guichet"]
            if s["verifications"] and random.random() < 0.25 and not any(v["joueur"] == j for v in s["verifiees"]):
                return dire("verifier", 6.0, 10.0, joueur=j, champ=random.choice(list(CHAMPS)))
            return dire("au_suivant", 14.0, 19.0, joueur=j)
        if phase == "verdict":
            lettres = _compter_lettres(s)
            suspects = sorted(s["file"], key=lambda j: -lettres.get(str(j), 0) - random.random() * 2)
            return dire("juger", 8.0, 16.0, cibles=suspects[:s["arrestations"]])
        return None
    if i not in s["file"]:
        return None
    autres = [j for j in s["file"] if j != i]
    if phase in ("guichet", "courrier") and str(i) not in s["lettres"]:
        if phase == "guichet" and i not in s["vus"]:
            return None
        prive = po_prive(etat, i)
        if prive["role"] == "indic":
            return dire("denoncer", 1.0, 5.0, cible=prive["sait"][0])
        return dire("denoncer", 1.0, 5.0, cible=random.choice(autres) if random.random() < 0.6 else None)
    if phase == "vengeance" and i in _attendus(etat):
        return dire("accuser", 3.0, 8.0, cible=random.choice([j for j in autres if j not in s["arretes"]]))
    return None


# =============================================================
# LE CASSE (braquer ensemble, puis se partager le butin)
# Le bot lit ce qu il verrait a l ecran : les postes, les roles, SES reperages, SON
# objectif. Il se sert parfois, et vise un lot qu il a une chance d avoir.
# =============================================================
@jeu("casse")
def cerveau_casse(etat, i, mem):
    from casse import _attendus, ca_etat_public, ca_prive
    phase = etat["phase"]
    if i >= etat["nb_joueurs"]:
        return None
    if phase == "bilan" and not etat["suivants"][i]:
        return lent({"type": "ca_suivant"}, 4.0, 9.0)
    if i not in _attendus(etat):
        return None
    prive, public = ca_prive(etat, i), ca_etat_public(etat, 0)
    objectif = prive["objectif"] or {"id": None, "joueur": None, "genre": None}
    if phase == "salle":
        if etat["postes"][i] is None:
            return lent({"type": "ca_placer", "obstacle": _ca_poste(public, prive, i)}, 4.0, 12.0)
        p = {"klepto": 0.8, "martyr": 0, "taupe": 0.5}.get(objectif["id"], 0.25)
        return lent({"type": "ca_choisir", "choix": "servir" if random.random() < p else "bosser"}, 3.0, 8.0)
    if phase == "fouille":
        doutes = {j: random.uniform(0, 0.3) for j in range(etat["nb_joueurs"]) if j != i and etat["dedans"][j]}
        for o in (o for t in etat["traces"] for o in t["obstacles"]):
            for j in o["qui"]:
                if j in doutes:
                    doutes[j] += o["voleurs"] / len(o["qui"])
        return lent({"type": "ca_montrer", "cible": max(doutes, key=doutes.get, default=-1)}, 6.0, 14.0)
    if objectif["id"] == "calme" and etat["sacs"][i]:
        return lent({"type": "ca_montrer", "cible": -1}, 3.0, 9.0)
    voulus = {x["id"]: x["valeur"] * random.uniform(0.5, 1.5) + 4 * (x["genre"] == objectif["genre"]) for x in etat["table"]}
    return lent({"type": "ca_montrer", "cible": max(voulus, key=voulus.get, default=-1)}, 4.0, 11.0)


def _ca_poste(public, prive, i):
    """L obstacle ou il manque le plus de monde, sa specialite d abord."""
    notes = []
    besoins = {x["obstacle"]: x["besoin"] for x in prive["indices"]}
    for k, o in enumerate(public["obstacles"]):
        la = sum(2 if public["roles"][j]["type"] == o["type"] else 1 for j, p in enumerate(public["postes"]) if p == k)
        voulu = besoins.get(k, len(public["joueurs"]) / len(public["obstacles"]))
        notes.append((voulu - la + 1.5 * (public["roles"][i]["type"] == o["type"]) + random.uniform(0, 0.8), k))
    return max(notes)[1]


# =============================================================
# BLACK-OUT (construire des centrales, fixer son prix)
# Le bot lit ce qu il verrait a l ecran : la meteo annoncee, les parcs, la saison d apres,
# et les prix demandes la saison passee. Jamais la vraie meteo ni les ordres des autres.
# =============================================================
@jeu("blackout")
def cerveau_blackout(etat, i, mem):
    if i >= etat["nb_joueurs"] or etat["partis"][i]:
        return None
    if etat["phase"] == "bilan":
        mem["bl_vus"] = {o["joueur"]: o["prix"] for o in etat["cloture"]["offres"] if blackout._E[o["energie"]]["id"] == "gaz"}
        return None if etat["suivants"][i] else lent({"type": "bl_suivant"}, 4.0, 8.0)
    if etat["phase"] != "marche" or etat["valides"][i]:
        return None
    if str(i) not in etat["ordres"]:
        return lent({"type": "bl_ordres", "prix": bl_prix(etat, i, mem.get("bl_vus", {})), "construire": bl_construire(etat, i)}, 6.0, 16.0)
    return lent({"type": "bl_valider"}, 2.0, 5.0)


def bl_prix(etat, i, vus):
    """Le prix qui rapporterait le plus si les autres refaisaient la saison passee, a 1 € pres."""
    prod = blackout._productions(etat["saison"], etat["annonce"])
    demande, couts = blackout._demande(etat, etat["saison"], etat["annonce"]), blackout._couts(etat)
    essai = dict(etat, prix=[max(0, vus.get(j, 0) + random.choice([-1, 0, 0, 1])) for j in range(etat["nb_joueurs"])])
    mieux = (-1, 0)
    for p in range(couts[-1], blackout.BL_CONFIG["prix_max"] + 1):
        essai["prix"][i] = p
        offres, dernier = blackout._appeler(essai, prod, demande)
        gain = sum(o["vendu"] * (dernier * (o["prix"] == 0) + o["prix"] - couts[o["energie"]]) for o in offres if o["joueur"] == i)
        mieux = max(mieux, (gain, p), key=lambda x: x[0])
    return mieux[1]


def bl_construire(etat, i):
    """L energie qui se rembourse le mieux sur deux ans, par temps de saison ; du gaz si la panne menace."""
    achats, reste = blackout._achats(etat), etat["nb_saisons"] - etat["saison"]
    possibles = [k for k, a in enumerate(achats) if a <= etat["argent"][i]]
    gaz = len(achats) - 1
    if gaz in possibles and reste > 1 and random.random() * 100 < 2 * blackout._risque(etat) / etat["nb_joueurs"]:
        return gaz
    couts = blackout._couts(etat)
    futurs = [[q + sum(c["energie"] == k for c in ch) for k, q in enumerate(parc)] for parc, ch in zip(etat["parcs"], etat["chantiers"])]
    mieux = (0, None)
    for k in possibles:
        parcs = [list(p) for p in futurs]
        parcs[i][k] += 1
        debut, gain = etat["saison"] + blackout._E[k]["delai"], 0
        fin = min(etat["nb_saisons"], debut + 8)
        for s in range(debut, fin):
            prod, demande = blackout._productions(s, "saison"), blackout._demande(etat, s, "saison")
            total, prix = 0, 14
            for e in sorted(range(len(couts)), key=lambda e: couts[e]):
                total += sum(p[e] for p in parcs) * prod[e]
                if total >= demande:
                    prix = couts[e]
                    break
            gain += max(0, prix - couts[k]) * prod[k]
        gain *= max(1, (etat["nb_saisons"] - debut) / 8)
        net = gain - achats[k] * (1 - blackout.BL_CONFIG["revente"])
        if net > 0:
            mieux = max(mieux, (net / achats[k] + random.uniform(0, 0.3), k), key=lambda x: x[0])
    return mieux[1]


# =============================================================
# LES PATRONS DE BAR (prix, futs, equipe, concerts, coups bas)
# Le bot lit ce qu il verrait a l ecran : le monde annonce, les bars d en face et leurs
# prix d hier. Jamais la surprise du soir, ni les caisses, ni les ordres des autres.
# =============================================================
@jeu("patrons")
def cerveau_patrons(etat, i, mem):
    if i >= etat["nb_joueurs"] or etat["partis"][i]:
        return None
    if etat["phase"] == "bilan":
        c, autres = etat["cloture"], [j for j in range(etat["nb_joueurs"]) if j != i and not etat["partis"][j]]
        mem["lp_concerts"] = c["concerts"]
        if etat["suivants"][i] or not autres:
            return None
        if c["roi"] == i and c["tournee"] is None:
            return lent({"type": "lp_tournee", "cible": random.choice(autres)}, 3.0, 7.0)
        if any(x["cible"] == i and not x["pris"] and x["auteur"] is None for x in c["coups"]) \
                and not any(a["par"] == i for a in c["accusations"]):
            if mem.get("lp_enquete", (None,))[0] != etat["soir"]:
                mem["lp_enquete"] = (etat["soir"], random.choice(autres) if random.random() < 0.6 else None)
            if mem["lp_enquete"][1] is not None:
                return lent({"type": "lp_accuser", "cible": mem["lp_enquete"][1]}, 3.0, 8.0)
        return lent({"type": "lp_suivant"}, 5.0, 9.0)
    if etat["phase"] != "journee" or etat["valides"][i]:
        return None
    # Un message prevu peut etre annule : on le renvoie tant qu il n est pas passe, sans insister s il est refuse.
    if mem.get("lp_soir") != etat["soir"]:
        mem.update(lp_soir=etat["soir"], lp_ordres=lp_decider(etat, i, mem.get("lp_concerts"), ecart=0.6, flou=0.2), lp_essais=0)
    if etat["ordres"][i] != mem["lp_ordres"] and mem["lp_essais"] < 6:
        mem["lp_essais"] += 1
        return lent({"type": "lp_ordres", **mem["lp_ordres"]}, 6.0, 16.0)
    return lent({"type": "lp_valider"}, 2.0, 5.0)


def lp_decider(etat, i, concerts=None, coups=0.45, ecart=0.25, prix_force=None, flou=0.0):
    """
    Les ordres d un patron qui compte : pour chaque projet (embauche, renvoi, travaux), le
    benefice de ce soir et des soirs a venir, si les autres refont hier. flou : part d erreur dans
    ses calculs, sinon tous les bots, devant la meme rue, font exactement la meme chose.
    """
    conf, n, s = patrons.LP_CONFIG, etat["nb_joueurs"], etat["soir"]
    ouverts, reste, argent = patrons._ouverts(etat), etat["nb_soirs"] - s, patrons._budget(etat, i)
    concerts = (concerts or []) + [0] * n
    poids = [0.0] * len(patrons._P)
    for j in range(n):
        if j != i:
            for k, a in enumerate(patrons._attraits(etat["etoiles"][j], etat["travaux"][j], concerts[j])):
                poids[k] += a * patrons._P[k]["prix"] ** (etat["prix"][j] - conf["prix"]["min"])
    prix_concerts = patrons._prix_concerts(etat) if "concert" in ouverts else [0]

    flair = [[random.uniform(1 - flou, 1 + flou) for _ in range(conf["prix"]["max"] + 1)] for _ in prix_concerts]

    def soiree(foule, equipe, travaux, etoiles, fut):
        places = conf["places"] + conf["barman"] * equipe["barman"] + conf["terrasse"]["places"] * ("terrasse" in travaux)
        salaires = sum(q * patrons._EMPLOYES[e]["salaire"] for e, q in equipe.items())
        mieux = (-1e9, conf["prix"]["defaut"], 0, 0)
        for c, cout in enumerate(prix_concerts):
            attraits = patrons._attraits(etoiles, travaux, c)
            for prix in [prix_force] if prix_force else range(conf["prix"]["min"], conf["prix"]["max"] + 1):
                venus = 0
                for k, p in enumerate(patrons._P):
                    w = attraits[k] * p["prix"] ** (prix - conf["prix"]["min"])
                    venus += foule[k] * w / (w + poids[k] + p["maison"] * n)
                servis = min(places, venus)
                net = servis * (prix + conf["cuistot"] * equipe["cuistot"] - fut / 10) - cout - salaires - 0.6 * max(0, venus - places)
                net *= flair[c][prix]
                if net > mieux[0]:
                    mieux = (net, prix, c, venus)
        return mieux

    projets = [(None, None)]
    if "equipe" in ouverts:
        projets += [("embauche", e) for e, d in patrons._EMPLOYES.items() if etat["equipes"][i][e] < d["max"] and argent >= conf["embauche"]]
        projets += [("renvoi", e) for e, q in etat["equipes"][i].items() if q]
    if "travaux" in ouverts and len(etat["travaux"][i]) < conf["travaux_max"]:
        projets += [("travaux", t) for t, d in patrons._TRAVAUX.items() if t not in etat["travaux"][i] and d["prix"] <= argent]
    apres = [patrons._public(etat, x) for x in range(s + 1, min(etat["nb_soirs"], s + 8))]
    choix = None
    for quoi, x in projets:
        equipe, travaux, cout = dict(etat["equipes"][i]), list(etat["travaux"][i]), 0
        if quoi == "embauche":
            equipe[x] += 1
            cout = conf["embauche"]
        elif quoi == "renvoi":
            equipe[x] -= 1
        elif quoi == "travaux":
            travaux.append(x)
            cout = patrons._TRAVAUX[x]["prix"] * (1 - conf["revente"])
        fut = patrons._prix_fut(etat, i, "brasserie" in travaux)
        etoiles = min(etat["etoiles"][i] + 1, 10) if equipe["serveur"] else min(etat["etoiles"][i], 6)
        soir = soiree(patrons._public(etat, s), equipe, travaux, etat["etoiles"][i], patrons._prix_fut(etat, i))
        futur = sum(soiree(f, equipe, travaux, min(10, etoiles + 2 * equipe["serveur"]), fut)[0] for f in apres)
        total = soir[0] + futur * max(1, (reste - 1) / 7) - cout + random.uniform(0, 60) * ecart
        if equipe["videur"]:            # il ne rapporte rien, il evite les ennuis : surtout quand on est devant
            total += (22 if etat["rangs"][i] < n / 2 else 8) * reste * (reste > 3)
        if choix is None or total > choix[0]:
            choix = (total, quoi, x, soir)
    _, quoi, x, (_net, prix, concert, venus) = choix
    o = {"prix": prix, "futs": 0, "embauche": None, "renvoi": None, "concert": concert, "travaux": None, "coup": None}
    if quoi:
        o[quoi] = x
    places = patrons._places(etat, i) + conf["barman"] * ((o["embauche"] == "barman") - (o["renvoi"] == "barman"))
    voulu = min(places + conf["terrasse"]["places"] * (o["travaux"] == "terrasse"), venus * 1.15)
    o["futs"] = max(0, min(conf["fut"]["max"], math.ceil((voulu - etat["caves"][i]) / conf["fut"]["pintes"])))
    if "coup" in ouverts and random.random() < coups:
        autres = [j for j in range(n) if j != i and not etat["partis"][j]]
        if autres:
            cible = min(autres, key=lambda j: etat["rangs"][j] + random.uniform(0, n * 0.7))
            o["coup"] = {"id": random.choice(["puantes", "puantes", "vol", "vol", "vol", "avis"] + ["debauche"] * (sum(etat["equipes"][cible].values()) > 1)), "cible": cible}
    # On coupe dans le superflu tant que la caisse ne suit pas.
    for cle, rien in (("coup", None), ("travaux", None), ("concert", 0), ("embauche", None)):
        if patrons._cout(etat, i, o) > argent:
            o[cle] = rien
    while patrons._cout(etat, i, o) > argent:
        o["futs"] -= 1
    return o


# =============================================================
# LA GUERRE DES COMPTOIRS (duels de cartes)
# Le bot reflechit dans comptoirs_robot.py : son propre jeu, le plateau public, et des
# cartes imaginees pour l autre. Une seule reflexion par tour, gardee dans mem.
# =============================================================
@jeu("comptoirs")
def cerveau_comptoirs(etat, i, mem):
    if i >= etat["nb_joueurs"] or etat["partis"][i]:
        return None
    phase = etat["phase"]
    if phase == "compo" and not etat["prets"][i]:
        return lent({"type": "gc_paquet", "cartes": comptoirs_robot.modele() if etat["manche"] == 0 else None, "pret": True}, 5.0, 12.0)
    if phase == "bilan" and not etat["suivants"][i]:
        return lent({"type": "gc_suivant"}, 4.0, 9.0)
    if phase != "duels":
        return None
    k, c = comptoirs._ma_place(etat, i)
    if k is None:
        libres = [n for n, d in enumerate(etat["duels"]) if not d["fini"] and d["tour"] <= comptoirs.GC_CONFIG["pari_jusqu_au_tour"]]
        if str(i) in etat["paris"] or not libres:
            return None
        return lent({"type": "gc_parier", "duel": random.choice(libres), "cote": random.randrange(2)}, 6.0, 14.0)
    d = etat["duels"][k]
    if d["fini"]:
        return None
    if d["double"] == 1 - c or (d["double"] is None and not d["cotes"][c]["pret"]):
        cle = (etat["manche"], d["tour"], d["multiple"])
        if mem.get("gc_cle") != cle:
            mem.update(gc_cle=cle, gc_coup=comptoirs_robot.jouer(d, c, essais=2, plafond=30))
        poses, chance = mem["gc_coup"]
        if d["double"] == 1 - c:
            return lent({"type": "gc_repondre", "suivre": comptoirs_robot.suit(chance, d)}, 2.0, 6.0)
        if (comptoirs_robot.double(chance, d) and comptoirs.duel.refus_double(d, c) is None and d["tour"] > 1
                and not etat["partis"][d["joueurs"][1 - c]]):
            return lent({"type": "gc_doubler", "tour": d["tour"]}, 3.0, 8.0)
        return lent({"type": "gc_jouer", "tour": d["tour"], "poses": poses, "pret": True}, d["film"] + 4.0, d["film"] + 14.0)
    return None


# =============================================================
# LE FAUSSAIRE (un tableau a plusieurs)
# Le bot ne sait pas dessiner : il fait une courbe quelconque, artiste ou Faussaire.
# Au vote, il soupconne un peu plus souvent le vrai Faussaire que les autres, et pris,
# il trouve le mot un peu moins d une fois sur deux : ce qu on attend d une vraie table.
# =============================================================
def _fa_courbe():
    """Un rond, un arc, une vague ou un trait, quelque part sur le tableau."""
    x, y, r, tour = random.uniform(110, 290), random.uniform(90, 210), random.uniform(25, 70), random.uniform(0, 2 * math.pi)
    genre, n = random.choice(["rond", "arc", "vague", "trait"]), 24
    points = []
    for k in range(n + 1):
        t = k / n
        if genre in ("rond", "arc"):
            a = tour + t * math.pi * (2 if genre == "rond" else 0.9)
            px, py = x + r * math.cos(a), y + r * 0.8 * math.sin(a)
        else:
            d, h = (t - 0.5) * 2 * r * 1.3, 12 * math.sin(t * 4 * math.pi) if genre == "vague" else 0
            px, py = x + d * math.cos(tour) - h * math.sin(tour), y + d * math.sin(tour) + h * math.cos(tour)
        points.append((round(min(398, max(2, px))), round(min(298, max(2, py)))))
    return points


@jeu("faussaire")
def cerveau_faussaire(etat, i, mem):
    if i >= etat["nb_joueurs"] or etat["partis"][i]:
        return None
    phase, f = etat["phase"], etat["faussaire"]
    if phase == "revelation":
        d = etat["resultat"]["distribution"]
        autres = _presents(etat, sauf=i)
        if d and d["joueur"] == i and d["pour"] is None and autres:
            return lent({"type": "fa_distribuer", "pour": [random.choice(autres) for _ in range(d["nb"])]}, 5.0, 8.0)
        return None if etat["suivants"][i] else lent({"type": "fa_suivant", "phase": phase}, 7.0, 11.0)
    if i not in etat["ordre"]:
        return None
    if phase == "annonce" and not etat["suivants"][i]:
        return lent({"type": "fa_suivant", "phase": phase}, 3.0, 7.0)
    if phase == "dessin" and faussaire._main(etat) == i:
        cle = faussaire.cle_du_trait(etat)
        if mem.get("fa_trait", [None])[0] != cle:
            mem["fa_trait"] = [cle, _fa_courbe()]
        points = mem["fa_trait"][1]
        message = lent({"type": "fa_trait", "cle": cle, "p": faussaire.encoder(points)}, 4.0, 9.0)
        # La seconde moitie du temps, il trace : les autres voient le trait avancer.
        message["_pendant"] = lambda part: None if part < 0.5 else {
            "type": "fa_direct", "cle": cle, "p": faussaire.encoder(points[:max(1, round((part - 0.5) * 2 * len(points)))])}
        return message
    if phase == "vote" and str(i) not in etat["votes"]:
        autres = [j for j in etat["ordre"] if j != i]
        if autres:
            poids = [2.5 if j == f and i != f else 1.0 for j in autres]
            return lent({"type": "fa_voter", "manche": etat["manche"] + 1, "cible": random.choices(autres, poids)[0]}, 8.0, 18.0)
    if phase == "devine" and i == f:
        mot = faussaire._mot(etat)[1]
        choix = mot if random.random() < 0.4 else random.choice([m for m in etat["propositions"] if m != mot])
        return lent({"type": "fa_deviner", "choix": etat["propositions"].index(choix)}, 6.0, 14.0)
# LE CURSEUR (deux equipes, un indice a voix haute)
# Un bot n entend pas l indice. Exception assumee, comme au Juste Pinte : pour
# regler l aiguille, il connait la zone a un bruit pres, comme s il avait plus ou
# moins bien compris. En face, il parie du cote ou il y a le plus de place.
# =============================================================
CU_BRUIT = 14       # ecart-type : environ deux tours sur trois finissent dans la zone


@jeu("curseur")
def cerveau_curseur(etat, i, mem):
    if i >= etat["nb_joueurs"] or etat["partis"][i]:
        return None
    phase = etat["phase"]
    if phase == "equipes" and min(etat["equipes"].count(0), etat["equipes"].count(1)) >= 2:
        return lent({"type": "cu_lancer"}, 25.0, 40.0)
    if phase == "indice" and i == etat["joueur"]:
        if etat["paire"] is None:
            return lent({"type": "cu_choisir", "carte": random.randrange(len(etat["cartes"]))}, 3.0, 6.0)
        return lent({"type": "cu_donner"}, 6.0, 14.0)
    if phase == "reglage" and i != etat["joueur"] and etat["equipes"][i] == etat["equipe"]:
        # Une seule idee par equipe et par tour : le premier bot regle, les autres suivent.
        if etat["aiguille"] == 50 and not etat["accords"]:
            pos = min(100, max(0, round(etat["cible"] + random.gauss(0, CU_BRUIT))))
            if pos != 50:
                return lent({"type": "cu_bouger", "tour": etat["tour"], "pos": pos}, 5.0, 12.0)
        if i not in etat["accords"]:
            return lent({"type": "cu_valider", "coup": etat["coup"]}, 4.0, 9.0)
    if phase == "contre" and etat["equipes"][i] != etat["equipe"]:
        favori = "gauche" if etat["aiguille"] > 50 else "droite"
        if str(i) not in etat["paris"]:
            cote = favori if random.random() < 0.7 else random.choice(("gauche", "centre", "droite"))
            return lent({"type": "cu_parier", "cote": cote}, 3.0, 8.0)
        # Egalite des voix : il finit par se ranger.
        voix = list(etat["paris"].values())
        if voix.count(favori) * 2 <= len(voix) and etat["paris"][str(i)] != favori:
            return lent({"type": "cu_parier", "cote": favori}, 4.0, 9.0)
    if phase == "revelation" and not etat["suivants"][i]:
        return lent({"type": "cu_suivant"}, 6.0, 11.0)
    return None


# =============================================================
# LE COUP DE FEU (tenir le bar ensemble)
# Un bot n entend pas : il lit, dans les commandes des autres, ce qu on lui aurait crie, et
# met le temps d une oreille humaine. Ce qu il devrait crier s ecrit sur les telephones
# (« cris », voir jeux/coupdefeu.py). Il se trompe de temps en temps, comme tout le monde.
# =============================================================
@jeu("coupdefeu")
def cerveau_coupdefeu(etat, i, mem):
    if i >= etat["nb_joueurs"] or etat["partis"][i]:
        return None
    phase = etat["phase"]
    if phase == "briefing" and not etat["prets"][i]:
        payables = [o["id"] for o in etat["offres"] if o["prix"] <= etat["caisse"]]
        if payables and etat["votes"][i] is None:
            return lent({"type": "cf_voter", "choix": random.choice(payables)}, 4.0, 10.0)
        return lent({"type": "cf_pret"}, 14.0, 24.0)
    if phase == "tournee" and etat["votes"][i] is None:
        return lent({"type": "cf_voter", "choix": random.choice(_presents(etat))}, 3.0, 9.0)
    if phase == "bilan" and not etat["prets"][i]:
        return lent({"type": "cf_pret"}, 5.0, 10.0)
    if phase != "service":
        return None
    if etat["endormis"][i]:
        return lent({"type": "cf_present"}, 2.0, 5.0)
    if etat["fut"] and i not in etat["fut"]["faits"]:
        return lent({"type": "cf_pousser"}, 1.0, 4.0)
    voulus = sorted((c["fin"], e["id"], e["val"] or "") for c in etat["commandes"] if c for e in c["etapes"]
                    if not e["fait"] and e["id"] in etat["postes"][i])
    if voulus:
        _, ident, val = voulus[0]
        if random.random() < 0.02:
            ident = random.choice(etat["postes"][i])
            val = random.choice(BOUTONS[ident]["valeurs"] or [None])
        return lent({"type": "cf_appuyer", "bouton": ident, "valeur": val or None}, 1.8, 4.5)
    role, pressees = etat["roles"][i], [c for c in etat["commandes"] if c]
    utile = {"videur": pressees, "extra": pressees, "patron": etat["faches"], "ambianceur": len(pressees) > 1}.get(role)
    if utile and etat["pouvoirs"][i] is not None and etat["pouvoirs"][i] <= time.time():
        return lent({"type": "cf_pouvoir"}, 1.5, 4.0)
    return None
