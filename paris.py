"""
Le pari des elimines (BeerBattle, Cal 12), moteur pur.

Un joueur sorti de la partie mise sur le prochain a sortir. S il a raison, il
donne une gorgee a qui il veut (a l oral) ; sinon il la boit. Un pari pose ne
change plus jusqu a la prochaine sortie, puis chacun peut miser de nouveau.

paris : dict {index du parieur (texte, pour le JSON) : index de la cible}.
"""


def placer(paris, i, cible, vivants):
    """
    Pose le pari du joueur i ; vivants[k] dit si k est encore en jeu. Rend
    False, sans rien changer, si le pari est refuse.
    """
    if not 0 <= i < len(vivants) or vivants[i] or str(i) in paris:
        return False
    if isinstance(cible, bool) or not isinstance(cible, int) or not 0 <= cible < len(vivants) or not vivants[cible]:
        return False
    paris[str(i)] = cible
    return True


def resoudre(paris, sortis):
    """Des joueurs sortent : rend {"gagnants", "perdants"} et vide les paris. None si personne n avait mise."""
    if not paris:
        return None
    resultat = {"gagnants": sorted(int(i) for i, c in paris.items() if c in sortis),
                "perdants": sorted(int(i) for i, c in paris.items() if c not in sortis)}
    paris.clear()
    return resultat
