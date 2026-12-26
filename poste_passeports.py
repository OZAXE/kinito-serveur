"""
Les passeports du Poste-frontiere : des gens inventes, tires au hasard.

Chaque passeport a un nom, une destination, et les champs de CHAMPS. A chaque
champ sa question, que le Douanier lit sur son telephone. Une valeur doit se
dire d une traite et s inventer facilement : c est ce que fait un contrebandier
quand la sienne est illisible. Aucun joueur reel ici (depot public).
"""
import random

# cle -> (titre sur le passeport, question du Douanier)
CHAMPS = {
    "metier": ("Métier", "Vous faites quoi dans la vie ?"),
    "patron": ("Patron", "Il s'appelle comment, votre patron ?"),
    "raison": ("Raison du voyage", "Vous allez faire quoi là-bas ?"),
    "logement": ("Logement", "Vous dormez où ?"),
    "duree": ("Durée du séjour", "Vous restez combien de temps ?"),
    "valise": ("Dans la valise", "Il y a quoi dans cette valise ?"),
}

PRENOMS = [
    "Gontran", "Huguette", "Maurice", "Ginette", "Anatole", "Bernadette", "Casimir", "Yvonne", "Firmin", "Gisèle",
    "Hippolyte", "Josiane", "Léopold", "Marcelline", "Norbert", "Odette", "Philibert", "Raymonde", "Sigismond", "Suzette",
    "Théodule", "Ursule", "Valentin", "Wanda", "Zéphyrin", "Apolline", "Barnabé", "Clotilde", "Dagobert", "Ernestine",
    "Fulbert", "Germaine", "Honorine", "Isidore", "Jacquotte", "Lucette", "Médard", "Nestor", "Paulette", "Roger",
]
NOMS = [
    "Lacruche", "Bouchon", "Pinteau", "Moussard", "Tonnelier", "Grelot", "Poivrot", "Cabosse", "Dubidon", "Fricotin",
    "Gobelet", "Houblon", "Jambonneau", "Lamoule", "Mirliton", "Pantoufle", "Quenelle", "Ratapoil", "Saucisson", "Tartignole",
    "Verjus", "Bigorneau", "Chapardeur", "Dupastis", "Escargot", "Fromageot", "Galopin", "Croûton", "Lebigoudi", "Mollusque",
    "Navarin", "Papillote", "Radis", "Sardine", "Trombone", "Vinasse", "Bretzel", "Cornichon", "Limonade", "Ravioli",
]
DESTINATIONS = [
    "Lisbonne", "Oslo", "Naples", "Reykjavik", "Marrakech", "Dublin", "Tokyo", "Bruges", "Cracovie", "La Havane",
    "Katmandou", "Bucarest", "Ibiza", "Séville", "Helsinki", "Montréal", "Venise", "Le Caire", "Athènes", "Berlin",
    "Zanzibar", "Honolulu", "Glasgow", "Acapulco", "Monaco", "Budapest", "Las Vegas", "Tbilissi", "Copenhague", "Bangkok",
]
VALEURS = {
    "metier": [
        "dresseur de caniches", "goûteur de fromage", "réparateur d'accordéons", "croque-mort", "vendeur de parapluies",
        "coiffeur pour moutons", "professeur de claquettes", "éleveur d'escargots", "souffleur de verre", "notaire",
        "pilote de montgolfière", "testeur de matelas", "chasseur de fantômes", "détective privé", "ramoneur",
        "cuisinier sur un sous-marin", "doublure de cascadeur", "facteur à vélo", "sculpteur sur beurre", "dentiste pour chevaux",
        "arbitre de pétanque", "scaphandrier", "imitateur d'oiseaux", "gardien de phare", "magicien pour mariages",
        "cireur de parquet", "chef d'orchestre", "vendeur de barbe à papa", "maître-nageur", "inspecteur des ascenseurs",
        "décorateur de vitrines", "collecteur de champignons", "clown de rodéo", "accordeur de pianos", "loueur de pédalos",
        "traducteur de modes d'emploi", "plombier de château", "nez dans une parfumerie", "chauffeur de petit train", "apiculteur",
    ],
    "raison": [
        "un mariage", "un enterrement", "un championnat de ping-pong", "retrouver un vieil amour", "acheter un âne",
        "une cure de silence", "vendre un tableau", "un concours de barbes", "apprendre à surfer", "un baptême",
        "rendre un livre emprunté", "un stage de poterie", "fuir ma belle-mère", "un salon du camping-car", "goûter les saucisses",
        "une chasse au trésor", "un congrès de moustachus", "soigner mon dos", "un procès", "une finale de fléchettes",
        "chanter dans une chorale", "récupérer mon chat", "une opération des dents", "un festival de fanfares", "observer les baleines",
        "réclamer un héritage", "tourner une publicité", "un tournoi de belote", "dormir, enfin", "ouvrir une crêperie",
        "un pèlerinage", "photographier des volcans", "une dégustation de bière", "voir la neige", "un entretien d'embauche",
        "une réunion d'anciens élèves", "présenter mes excuses", "adopter un perroquet", "un marathon déguisé", "changer d'air",
    ],
    "logement": [
        "chez ma tante", "au camping municipal", "à l'hôtel de la gare", "dans un couvent", "sur un bateau",
        "chez un ancien collègue", "dans une yourte", "à l'auberge de jeunesse", "au palace, dernier étage", "dans ma voiture",
        "chez l'habitant", "dans un phare", "au motel du rond-point", "chez mon ex", "dans une cabane",
        "à l'ambassade", "dans un wagon-lit", "au presbytère", "dans un château", "chez mon avocat",
        "dans un igloo", "au-dessus d'un bar", "dans un moulin", "chez une voyante", "au refuge de montagne",
        "dans une ferme", "à la belle étoile", "dans un studio sans fenêtre", "chez mes beaux-parents", "dans une caravane",
    ],
    "duree": [
        "une seule nuit", "deux jours", "trois jours", "le week-end", "cinq jours", "une semaine", "neuf jours", "dix jours",
        "deux semaines", "trois semaines", "un mois", "six semaines", "trois mois", "six mois", "un an", "quarante-huit heures",
        "jusqu'à dimanche", "jusqu'au printemps", "treize jours", "deux heures",
    ],
    "valise": [
        "douze réveils", "une collection de cuillères", "un costume de homard", "des bocaux de cornichons", "trois perruques",
        "un accordéon", "des chaussettes, rien d'autre", "un jambon entier", "une boule de bowling", "un trophée de pêche",
        "quarante cartes postales", "un fer à repasser", "un nain de jardin", "des partitions", "une robe de mariée",
        "un service à raclette", "des bottes en caoutchouc", "un buste de Napoléon", "un hamac", "six bougies parfumées",
        "une perceuse", "un puzzle de mille pièces", "des maracas", "une lampe de chevet", "un kilo de réglisse",
        "un maillot de bain", "une encyclopédie", "un tuba", "des graines de tournesol", "une couette",
        "un aquarium vide", "du matériel de peinture", "un manteau de fourrure", "des palmes", "un ventilateur",
        "une boîte à outils", "un jeu de quilles", "du fromage qui sent fort", "un parapluie cassé", "vingt briquets",
    ],
}


def tirer_passeports(n):
    """n passeports, sans rien en commun : [{"nom", "destination", "champs": {cle: valeur}}]."""
    prenoms, noms = random.sample(PRENOMS, 2 * n), random.sample(NOMS, 2 * n)
    destinations = random.sample(DESTINATIONS, n)
    tires = {cle: random.sample(valeurs, n) for cle, valeurs in VALEURS.items()}
    passeports = []
    for k in range(n):
        champs = {cle: tires[cle][k] for cle in tires}
        champs["patron"] = f"{prenoms[n + k]} {noms[n + k]}"
        passeports.append({"nom": f"{prenoms[k]} {noms[k]}", "destination": destinations[k],
                           "champs": {cle: champs[cle] for cle in CHAMPS}})
    return passeports
