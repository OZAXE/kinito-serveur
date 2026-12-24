"""
Tirage des recipients (soiree du Nouvel An) : moteur pur, sans reseau.

Chacun arrive a la soiree avec un recipient (verre, bol, botte...) a donner a
quelqu un, qui boira dedans. Le tirage se fait A L AVANCE, plusieurs jours
avant : la liste vit donc sur la soiree (couche « rcp », sauvegardee) et
survit aux reconnexions, aux changements de telephone et aux redemarrages.

- Inscription : chacun rejoint avec son prenom (la cle est le prenom, comme
  partout sur le site) et son badge d employe (metier, photo facultative).
  Le metier est purement visuel.
- Tirage (l hote) : une seule boucle A -> B -> C -> ... -> A, au hasard
  (secrets) : personne ne se tire lui-meme, pas d echange A <-> B, et la
  revelation du soir peut suivre la chaine d un bout a l autre.
- Secret : chacun ne recoit que SON receveur (vue privee). La vue publique
  ne dit que qui a deja decouvert son tirage, jusqu a la revelation.
- Revelation (l hote, le soir) : paire par paire en suivant la chaine.

Evenements renvoyes par action() : [{"a": nom ou None (tous), "msg": {...}}].
"""
import json
import os
import secrets

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "recipients_config.json"), encoding="utf-8") as f:
    CONFIG = json.load(f)

PHASES = ("inscription", "tire", "revele", "fermee")


def cle_nom(nom):
    return " ".join(str(nom).split()).casefold()


def _a(nom, msg):
    return {"a": nom, "msg": msg}


def _erreur(nom, texte):
    return [_a(nom, {"type": "rcp_erreur", "message": texte})]


def nouvelle(code, hote, maintenant):
    return {
        "code": code,
        "version": 0,
        "phase": "inscription",
        "hote": cle_nom(hote),
        "cree": maintenant,
        "expire": maintenant + CONFIG["duree_jours"] * 86400,
        "p": {},            # cle -> {"nom", "metier", "libre", "photo", "arrive", "vu"}
        "ordre": [],        # cles dans l ordre d inscription
        "chaine": [],       # apres le tirage : la boucle, chaine[i] donne a chaine[i+1]
        "tire_a": None,
        "revele": 0,        # nombre de paires deja revelees (dans l ordre de la chaine)
    }


def _texte(v, maxi):
    if not isinstance(v, str):
        return ""
    return " ".join(v.split())[:maxi]


def _badge(p, message):
    """Met a jour metier / libelle libre / photo depuis un message (champs absents : inchanges)."""
    if "metier" in message:
        m = _texte(message.get("metier"), 24).lower()
        p["metier"] = m if m and all(c.isalnum() or c in "-_" for c in m) else "autre"
    if "libre" in message:
        p["libre"] = _texte(message.get("libre"), CONFIG["libre_max"])
    if "photo" in message:
        photo = message.get("photo")
        if photo is None or photo == "":
            p["photo"] = None
        elif (isinstance(photo, str) and len(photo) <= CONFIG["photo_max"]
              and photo.startswith(("data:image/jpeg;base64,", "data:image/webp;base64,"))):
            p["photo"] = photo
        else:
            return False
    return True


def metier_renseigne(p):
    """Metier indique (facultatif, mais demande) : un metier du catalogue, ou « autre » avec son intitule."""
    return p.get("metier") not in (None, "", "autre") or bool(p.get("libre"))


def _receveur(etat, cle):
    ch = etat["chaine"]
    if cle not in ch:
        return None
    return ch[(ch.index(cle) + 1) % len(ch)]


def tirer(etat, rng=None):
    """Une seule boucle au hasard sur tous les inscrits."""
    rng = rng or secrets.SystemRandom()
    cles = list(etat["ordre"])
    rng.shuffle(cles)
    etat["chaine"] = cles
    for c in cles:
        etat["p"][c]["vu"] = etat["p"][c]["receveur_change"] = False
    etat["revele"] = 0


def expiree(etat, maintenant):
    return maintenant >= etat.get("expire", float("inf"))


def action(etat, nom, message, maintenant, rng=None):
    t = message.get("type")
    k = cle_nom(nom)
    moi = etat["p"].get(k)
    est_hote = k == etat["hote"]
    phase = etat["phase"]

    if phase == "fermee":
        return _erreur(nom, "Ce tirage est fermé.")

    if t == "rcp_rejoindre":
        if moi is not None:
            if not _badge(moi, message):
                return _erreur(nom, "Photo trop lourde ou illisible.")
            etat["version"] += 1
            return []
        if phase != "inscription":
            return _erreur(nom, "Le tirage est déjà fait : demande à l'organisateur de le refaire pour t'ajouter.")
        if len(etat["ordre"]) >= CONFIG["max"]:
            return _erreur(nom, f"{CONFIG['max']} participants au plus.")
        p = {"nom": _texte(nom, 16) or "Joueur", "metier": "autre", "libre": "", "photo": None,
             "arrive": maintenant, "vu": False}
        if not _badge(p, message):
            p["photo"] = None
        etat["p"][k] = p
        etat["ordre"].append(k)
        etat["version"] += 1
        return [_a(None, {"type": "rcp_arrivee", "nom": p["nom"]})]

    if t == "rcp_badge":
        if moi is None:
            return _erreur(nom, "Inscris-toi d'abord au tirage.")
        if not _badge(moi, message):
            return _erreur(nom, "Photo trop lourde ou illisible.")
        etat["version"] += 1
        return []

    if t == "rcp_quitter":
        if moi is None:
            return []
        if phase != "inscription":
            return _erreur(nom, "Le tirage est fait : seul l'organisateur peut le refaire.")
        _retirer(etat, k)
        etat["version"] += 1
        return []

    if t == "rcp_renommer":
        # Changer un prenom sans casser le tirage : la meme place (badge,
        # receveur, organisation) passe sous le nouveau prenom. Chacun peut
        # changer le sien ; l organisateur peut changer celui de n importe qui
        # (« qui »). L ancien prenom est retenu : un telephone qui revient avec
        # lui apprend son nouveau prenom (vue privee, renomme_en).
        qui = message.get("qui")
        if qui is not None and cle_nom(qui) != k:
            if not est_hote:
                return _erreur(nom, "Seul l'organisateur peut changer le prénom de quelqu'un d'autre.")
            kc = cle_nom(qui)
        else:
            kc = k
        cible = etat["p"].get(kc)
        if cible is None:
            return _erreur(nom, "Inscris-toi d'abord au tirage." if kc == k else "Ce participant n'est pas dans le tirage.")
        # Un « / » ne passe pas dans l adresse de connexion (le site fait le meme remplacement).
        nouveau = _texte(str(message.get("nom") or "").replace("/", "-"), 16)
        kn = cle_nom(nouveau)
        if not nouveau.strip(".") or any(ord(c) < 32 for c in nouveau):
            return _erreur(nom, "Prénom vide ou illisible.")
        if kn != kc and kn in etat["p"]:
            return _erreur(nom, f"« {nouveau} » est déjà pris dans ce tirage.")
        ancien_nom = cible["nom"]
        cible["nom"] = nouveau
        if kn != kc:
            etat["p"][kn] = etat["p"].pop(kc)
            etat["ordre"] = [kn if c == kc else c for c in etat["ordre"]]
            etat["chaine"] = [kn if c == kc else c for c in etat["chaine"]]
            if etat["hote"] == kc:
                etat["hote"] = kn
            for d in etat.get("desistes", {}).values():
                d["avant"], d["apres"] = (kn if x == kc else x for x in (d["avant"], d["apres"]))
            anciens = etat.setdefault("anciens", {})
            for a, v in list(anciens.items()):
                if v == kc:
                    anciens[a] = kn
            anciens[kc] = kn
            anciens.pop(kn, None)
        etat["version"] += 1
        evts = [_a(ancien_nom, {"type": "rcp_renomme", "nom": nouveau, "ancien": ancien_nom, "par": None if kc == k else (moi["nom"] if moi else nom)})]
        if kc != k:
            evts.append(_a(nom, {"type": "rcp_info", "message": f"{ancien_nom} s'appelle maintenant {nouveau}."}))
        return evts

    if t == "rcp_vu":
        if moi is None or phase == "inscription" or moi["vu"]:
            return []
        moi["vu"] = True
        moi["receveur_change"] = False
        etat["version"] += 1
        return []

    # --- Reserve a l organisateur -------------------------------------
    if not est_hote:
        return _erreur(nom, "Seul l'organisateur du tirage peut faire ça.")

    if t == "rcp_exclure":
        cible = cle_nom(message.get("nom", ""))
        if cible not in etat["p"]:
            return []
        if phase != "inscription":
            return _erreur(nom, "Annule d'abord le tirage pour retirer quelqu'un.")
        if cible == etat["hote"]:
            return _erreur(nom, "Passe d'abord l'organisation à quelqu'un d'autre.")
        _retirer(etat, cible)
        etat["version"] += 1
        return []

    if t in ("rcp_desister", "rcp_revenir"):
        if phase != "tire" or etat["revele"]:
            return _erreur(nom, "Possible seulement après le tirage et avant la révélation.")
        cible = cle_nom(message.get("nom", ""))
        return (_desister if t == "rcp_desister" else _revenir)(etat, nom, cible)

    if t == "rcp_hote":
        cible = cle_nom(message.get("nom", ""))
        if cible not in etat["p"] or cible == etat["hote"]:
            return []
        etat["hote"] = cible
        etat["version"] += 1
        return []

    if t == "rcp_tirer":
        if phase != "inscription":
            return _erreur(nom, "Le tirage est déjà fait.")
        if len(etat["ordre"]) < CONFIG["min"]:
            return _erreur(nom, f"Il faut au moins {CONFIG['min']} participants.")
        tirer(etat, rng)
        etat["phase"] = "tire"
        etat["desistes"] = {}
        etat["tire_a"] = maintenant
        etat["version"] += 1
        return [_a(None, {"type": "rcp_tirage_fait"})]

    if t == "rcp_annuler":
        # Retour aux inscriptions (quelqu un arrive ou part) : le tirage est perdu.
        if phase not in ("tire", "revele"):
            return []
        etat["phase"] = "inscription"
        etat["desistes"] = {}
        etat["chaine"] = []
        etat["tire_a"] = None
        etat["revele"] = 0
        for p in etat["p"].values():
            p["vu"] = p["receveur_change"] = False
        etat["version"] += 1
        return [_a(None, {"type": "rcp_tirage_annule"})]

    if t in ("rcp_reveler", "rcp_tout_reveler"):
        if phase == "inscription":
            return _erreur(nom, "Le tirage n'est pas encore fait.")
        n = len(etat["chaine"])
        if etat["revele"] >= n:
            return []
        etat["revele"] = n if t == "rcp_tout_reveler" else etat["revele"] + 1
        if etat["revele"] >= n:
            etat["phase"] = "revele"
        etat["version"] += 1
        i = etat["revele"] - 1
        de, a = etat["chaine"][i], etat["chaine"][(i + 1) % n]
        return [_a(None, {"type": "rcp_paire", "de": etat["p"][de]["nom"], "a": etat["p"][a]["nom"],
                          "rang": etat["revele"], "total": n})]

    if t == "rcp_cacher":
        # Remet la revelation a zero (repetition avant le soir, ou fausse manip).
        if phase not in ("tire", "revele"):
            return []
        etat["phase"] = "tire"
        etat["revele"] = 0
        etat["version"] += 1
        return []

    if t == "rcp_fermer":
        etat["phase"] = "fermee"
        etat["version"] += 1
        return []

    return []


def _retirer(etat, cle):
    etat["p"].pop(cle, None)
    etat["ordre"] = [c for c in etat["ordre"] if c != cle]


def _desister(etat, nom, cible):
    """
    Quelqu un ne vient plus, apres le tirage : la chaine est raccordee. Celui
    qui lui donnait donne a la personne suivante ; rien ne change pour les
    autres, qui ont peut-etre deja leur recipient. Sa place est gardee
    (« desistes ») pour pouvoir le remettre.
    """
    if cible not in etat["chaine"]:
        return _erreur(nom, "Cette personne n'est pas dans le tirage.")
    if cible == etat["hote"]:
        return _erreur(nom, "Passe d'abord l'organisation à quelqu'un d'autre.")
    ch = etat["chaine"]
    if len(ch) <= CONFIG["min"]:
        return _erreur(nom, f"Il faut garder au moins {CONFIG['min']} participants.")
    i = ch.index(cible)
    avant, apres = ch[i - 1], ch[(i + 1) % len(ch)]
    etat.setdefault("desistes", {})[cible] = {"p": etat["p"][cible], "avant": avant, "apres": apres}
    ch.pop(i)
    _retirer(etat, cible)
    _nouveau_receveur(etat, avant)
    return _prevenir_changement(nom, etat["desistes"][cible]["p"]["nom"] + " est retiré du tirage.")


def _revenir(etat, nom, cible):
    """Finalement, il vient : il reprend sa place dans la chaine (ou la plus proche encore la)."""
    d = etat.get("desistes", {}).get(cible)
    if d is None:
        return _erreur(nom, "Cette personne n'est pas dans la liste des absents.")
    if cible in etat["p"]:
        return _erreur(nom, "Ce prénom est déjà pris dans le tirage.")
    ch = etat["chaine"]
    if d["avant"] in ch:
        i = ch.index(d["avant"]) + 1
    elif d["apres"] in ch:
        i = ch.index(d["apres"])
    else:
        i = len(ch)
    ch.insert(i, cible)
    # Son receveur a pu changer pendant son absence : il redecouvre son tirage.
    meme = ch[(i + 1) % len(ch)] == d["apres"]
    etat["p"][cible] = d["p"]
    etat["ordre"].append(cible)
    del etat["desistes"][cible]
    if not meme:
        _nouveau_receveur(etat, cible)
    _nouveau_receveur(etat, ch[i - 1])
    return _prevenir_changement(nom, d["p"]["nom"] + " est de retour dans le tirage.")


def _nouveau_receveur(etat, cle):
    p = etat["p"][cle]
    p["vu"] = False
    p["receveur_change"] = True
    etat["version"] += 1


def _prevenir_changement(nom, texte):
    # Sans dire qui : l organisateur ne doit pas apprendre une paire.
    return [_a(nom, {"type": "rcp_info", "message": texte + " Quelqu'un a un nouveau receveur : demande à tout le "
                     "monde de rouvrir la page du tirage."})]


def _devoiles(etat):
    """Ceux dont le metier est devoile a tous : les deux de chaque paire deja revelee."""
    revele = paires_revelees(etat)
    return set(revele) | set(revele.values())


def _badge_de(p):
    return {"metier": p["metier"], "libre": p["libre"], "photo": p["photo"]}


def _participant(etat, cle, revele, devoiles):
    """
    Les metiers (et la photo, souvent deguisee) restent caches aux autres
    jusqu a la revelation : chacun ne voit que le sien (vue privee), celui de
    son receveur, et l organisateur la liste. metier_ok dit seulement s il
    est indique.
    """
    p = etat["p"][cle]
    visible = cle in devoiles
    out = {"nom": p["nom"], "metier": p["metier"] if visible else None, "libre": p["libre"] if visible else "",
           "photo": p["photo"] if visible else None,
           "vu": p["vu"], "hote": cle == etat["hote"], "metier_ok": metier_renseigne(p)}
    if cle in revele:
        out["donne_a"] = etat["p"][revele[cle]]["nom"]
    return out


def paires_revelees(etat):
    ch, n = etat["chaine"], len(etat["chaine"])
    return {ch[i]: ch[(i + 1) % n] for i in range(min(etat["revele"], n))}


def vue_publique(etat):
    revele = paires_revelees(etat)
    ch = etat["chaine"]
    return {
        "type": "rcp_etat",
        "phase": etat["phase"],
        "version": etat["version"],
        "hote": etat["p"].get(etat["hote"], {}).get("nom"),
        "participants": [_participant(etat, c, revele, _devoiles(etat)) for c in etat["ordre"]],
        # Paires revelees dans l ordre de la chaine (le soir, a l ecran).
        "revelees": [{"de": etat["p"][d]["nom"], "a": etat["p"][revele[d]]["nom"]} for d in ch if d in revele],
        "revele": etat["revele"],
        "total": len(ch),
        "tire_a": etat["tire_a"],
        "min": CONFIG["min"],
        "max": CONFIG["max"],
        "expire": etat["expire"],
    }


def vue_privee(etat, nom):
    """Memes cles pour tous : rien ne permet de deviner le tirage d un autre."""
    k = cle_nom(nom)
    inscrit = k in etat["p"]
    nouveau = etat.get("anciens", {}).get(k) if not inscrit else None
    r = _receveur(etat, k) if inscrit and etat["phase"] in ("tire", "revele") else None
    return {
        "type": "rcp_moi",
        "nom": etat["p"][k]["nom"] if inscrit else None,
        "inscrit": inscrit,
        # Prenom change entre-temps (par soi-meme ailleurs, ou par l organisateur).
        "renomme_en": etat["p"][nouveau]["nom"] if nouveau in etat["p"] else None,
        "hote": k == etat["hote"],
        "donne_a": etat["p"][r]["nom"] if r else None,
        "donne_a_metier": etat["p"][r]["metier"] if r else None,
        "donne_a_libre": etat["p"][r]["libre"] if r else None,
        "donne_a_photo": etat["p"][r]["photo"] if r else None,
        # Son receveur n est plus le meme qu au tirage (quelqu un s est desiste) : a redecouvrir.
        "receveur_change": bool(inscrit and etat["p"][k].get("receveur_change")),
        # L organisateur peut remettre ceux qu il a retires apres le tirage.
        "absents": [d["p"]["nom"] for d in etat.get("desistes", {}).values()] if inscrit and k == etat["hote"] else None,
        # Son propre badge (cache aux autres dans la vue publique).
        "badge": _badge_de(etat["p"][k]) if inscrit else None,
        # L organisateur recoit les metiers de tous (pour preparer les fiches).
        "metiers": [dict(_badge_de(etat["p"][c]), nom=etat["p"][c]["nom"], metier_ok=metier_renseigne(etat["p"][c]))
                    for c in etat["ordre"]] if inscrit and k == etat["hote"] else None,
    }


def badges(etat):
    """Les metiers par prenom (sans photo), pour l accueil de la soiree : seulement ceux deja devoiles."""
    d = _devoiles(etat)
    return {p["nom"]: {"metier": p["metier"], "libre": p["libre"]} for c, p in etat["p"].items() if c in d}
