"""
Distribuer des gorgees : la regle commune aux jeux ou un joueur choisit a qui
il donne les siennes (Qui de nous ?, Le Juste Pinte).
"""


def lire_distribution(pour, donneur, nb, partis):
    """
    A qui le donneur donne ses nb gorgees : une liste de nb places ([2, 2, 5] =
    deux a la place 2, une a la place 5), jamais lui ni un absent. None si la
    liste ne tient pas debout.
    """
    if not isinstance(pour, list) or len(pour) != nb:
        return None
    for j in pour:
        if isinstance(j, bool) or not isinstance(j, int) or not 0 <= j < len(partis):
            return None
        if j == donneur or partis[j]:
            return None
    return sorted(pour)


def dire_distribution(pour, noms):
    """« Bob 2, Chloé 1 »."""
    return ", ".join(f"{noms[j]} {pour.count(j)}" for j in sorted(set(pour)))
