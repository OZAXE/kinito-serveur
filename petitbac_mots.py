"""
Comparer les reponses du Petit Bac : bonne lettre, et meme reponse ou pas.

« Le mojito », « Mojitos » et « mogito » sont une seule reponse. Mais une lettre
d ecart fait aussi de vrais mots differents (Iran et Irak, Poire et Poivre,
Canard et Canari) : la tolerance depend de la longueur et du genre de l ecart.
Pur, sans etat.
"""
import re
import unicodedata

ARTICLES = {"le", "la", "les", "l", "un", "une", "des", "du", "de", "d"}
POSSESSIFS = {"mon", "ma", "mes", "ton", "ta", "tes", "son", "sa", "ses"}
VOYELLES = set("aeiouy")


def mots(texte):
    """Les mots, sans accent ni majuscule ni ponctuation : « L'Œuf ! » donne ["l", "oeuf"]."""
    t = texte.lower().replace("œ", "oe").replace("æ", "ae")
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", t)


def initiales(texte, genre=None):
    """
    Les lettres pour lesquelles la reponse compte. Un article ne compte pas (sinon
    « Le mojito » vaudrait pour L), sauf dans un nom propre ; un possessif compte.
    """
    m = mots(texte)
    acceptees = set()
    while m:
        reste = m[1:]
        if not reste or m[0] not in ARTICLES or genre == "nom":
            acceptees.add(m[0][0].upper())
        if not reste or m[0] not in ARTICLES | POSSESSIFS:
            break
        m = reste
    return acceptees


def _utiles(texte):
    m = mots(texte)
    return [x for x in m if x not in ARTICLES | POSSESSIFS] or m


def _son(mot):
    """Comme ca se prononce, en gros : Vodka et Vodca, Tequila et Tekila, Theo et Teo."""
    for a, b in (("ph", "f"), ("ch", "$"), ("qu", "k"), ("q", "k"), ("h", ""), ("eau", "o"), ("au", "o"),
                 ("ai", "e"), ("ei", "e"), ("y", "i"), ("z", "s")):
        mot = mot.replace(a, b)
    mot = re.sub(r"c(?=[ei])", "s", mot).replace("c", "k")
    return re.sub(r"(.)\1+", r"\1", mot)


def _ecart(a, b, maxi):
    """Le nombre de fautes de frappe entre deux mots (lettre en trop, oubliee, changee ou inversee)."""
    if abs(len(a) - len(b)) > maxi:
        return maxi + 1
    avant, ligne = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        neuve = [i]
        for j, y in enumerate(b, 1):
            c = min(ligne[j] + 1, neuve[j - 1] + 1, ligne[j - 1] + (x != y))
            if avant and i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                c = min(c, avant[j - 2] + 1)
            neuve.append(c)
        avant, ligne = ligne, neuve
    return ligne[-1]


def _une_faute(a, b):
    """a et b, a une faute l un de l autre : la faute est-elle une etourderie plutot qu un autre mot ?"""
    court = min(len(a), len(b))
    if court < 5:            # Mule, Moule
        return False
    k = next((k for k in range(court) if a[k] != b[k]), court)
    if len(a) == len(b):
        if a[k + 1:] != b[k + 1:]:
            return True                                              # deux lettres inversees
        return court >= 6 and (a[k] in VOYELLES) == (b[k] in VOYELLES)   # Canard, Canari
    en_trop = max(a, b, key=len)[k]
    return court >= 6 or en_trop in VOYELLES                         # Mojto, Mojito mais pas Poire, Poivre


def memes(a, b, genre=None):
    """Vrai si a et b sont la meme reponse."""
    ma, mb = _utiles(a), _utiles(b)
    if genre != "prenom":        # au pluriel ou au singulier (mais Jade et Jades sont deux prenoms)
        ma, mb = ([x[:-1] if len(x) > 3 and x[-1] in "sx" else x for x in m] for m in (ma, mb))
    a, b = "".join(ma), "".join(mb)
    if a == b:
        return True
    if any(c.isdigit() for c in a + b):      # Rocky 2 et Rocky 3
        return False
    if _son(a) == _son(b):
        return True
    if genre == "prenom":
        return False
    fautes = _ecart(a, b, 2)
    if fautes == 1:
        return _une_faute(a, b)
    return fautes == 2 and min(len(a), len(b)) >= 10


def regrouper(reponses, genre=None):
    """[(joueur, texte)] -> [{"texte", "joueurs"}] : une ligne par reponse differente, les plus partagees devant."""
    groupes = []
    for joueur, texte in reponses:
        proches = [g for g in groupes if any(memes(texte, t, genre) for _, t in g)]
        neuf = [(joueur, texte)] + [x for g in proches for x in g]
        groupes = [g for g in groupes if g not in proches] + [neuf]
    lignes = []
    for g in groupes:
        g.sort()
        ecrits = [t for _, t in g]
        lignes.append({"texte": max(ecrits, key=lambda t: (ecrits.count(t), -ecrits.index(t))),
                       "joueurs": [j for j, _ in g]})
    return sorted(lignes, key=lambda x: (-len(x["joueurs"]), x["joueurs"]))
