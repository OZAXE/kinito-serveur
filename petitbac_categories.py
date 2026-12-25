"""
Les categories et les lettres du Petit Bac du comptoir.

Une categorie : (theme, texte, lettres a eviter, genre). Les lettres a eviter
sont celles ou presque personne ne trouverait : la categorie ne sort jamais avec.
genre : "prenom" (Marie et Maria sont deux reponses), "nom" (un nom propre peut
commencer par son article : La Rochelle vaut pour L comme pour R), ou None.

Depot public : aucun nom de joueur ici.
"""
# K, Q, U, W, X, Y et Z ne sortent jamais. Les rares : une par partie au plus.
PB_LETTRES = "ABCDEFGLMNPRSTV"
PB_RARES = "HIJO"

PB_THEMES = {
    "classique": "Classique",
    "bar": "Au comptoir",
    "soiree": "En soirée",
    "potes": "Entre potes",
    "culture": "Culture",
    "bouffe": "Bouffe",
    "absurde": "N'importe quoi",
}

_TEXTES = {
    "classique": """
Un prénom de fille|||prenom
Un prénom de garçon|||prenom
Un animal|
Un pays|HO|nom
Une ville de France|I|nom
Une ville à l'étranger||nom
Un métier|
Un objet de la maison|HIJN
Un vêtement ou un accessoire|AEFHIOV
Une partie du corps|HIRS
Une marque connue||nom
Un sport|DILMO
Un instrument de musique|DEIJLNR
Un verbe qui se mime|
Un truc rouge|EHIJOND
Un moyen de transport|DEIJLNO
Un truc qu'on trouve dans un sac|HIJNOVD
Une plante, une fleur ou un arbre|DI
Un truc qui fait du bruit|IJNOL
Un gros mot (pas trop gros)|DHIJLNORV
Un truc qu'on trouve à la plage|DHIJLN
Un truc qui coûte cher|HGN
Une matière à l'école|BDIJLNOR
Un truc qu'on trouve dans une salle de bain|AHIJNOV
Une qualité|
Un défaut|
""",
    "bar": """
Un alcool ou un cocktail|EHIONF
Une marque de bière ou d'alcool|EINOV|nom
Une boisson sans alcool|ABDFHINR
Un truc posé sur un comptoir|DHIJLNOR
Un truc qui se boit cul sec|ADEFHILNO
Un truc à grignoter à l'apéro|DEHILN
Un nom de bar qui n'existe pas (encore)||nom
Une raison de trinquer|I
Une excuse pour ne pas payer sa tournée|HI
Une phrase de barman|HI
Une chose à ne jamais dire au videur|HI
Un truc qu'on perd dans un bar|DEHINORA
Un type de client qu'on croise au bar|
Un truc qu'on ne met pas dans une pinte|
Un truc qui colle au sol à 3 h du matin|DEHINO
Un nom de cocktail à inventer||nom
Un sujet de conversation de comptoir|HO
Un truc pour ouvrir une bière|AEFHIJNO
Une raison de changer de bar|HIOG
Un truc écrit dans les toilettes d'un bar|HI
Un truc qu'on fait en attendant sa bière|HO
""",
    "soiree": """
Un truc qu'on fait quand on a trop bu|HO
Une excuse pour rentrer plus tôt|HIO
Une excuse pour arriver en retard|HO
Un remède contre la gueule de bois|HIN
Un truc qu'on regrette le lendemain|HI
Un déguisement|O
Un objet qu'on ramène sans savoir pourquoi|HIO
Un truc qui gâche une soirée|HO
Un jeu de soirée|EHINOG
Un truc à apporter chez les gens|HIO
Un truc qu'on casse en soirée|DHIJNO
Une bonne idée à 4 h du matin|HI
Une mauvaise idée à 4 h du matin|HI
Un endroit où s'endormir en soirée|HIOJ
Une résolution du Nouvel An|HO
Un truc qu'on crie en soirée|
Un pas de danse, ou un nom pour en inventer un||nom
Un truc qu'on retrouve dans sa poche le lendemain|DHINOL
Un message à ne pas envoyer après minuit|H
Une chanson pour mettre l'ambiance|H|nom
Un truc qui se passe toujours en boîte|HIO
Un endroit où continuer la soirée|HIJNO
Un truc qu'on dit à son Uber|HI
Un cadeau nul|IO
""",
    "potes": """
Un compliment pour la personne à ta droite|
Un défaut de la personne à ta gauche|
Un surnom pour la personne en face de toi||nom
Un métier qui irait bien à quelqu'un de la table|
Un animal qui ressemble à quelqu'un de la table|INO
Un super-pouvoir inutile|HO
Un truc que tout le monde fait en cachette|HI
Un truc qu'on dit à son ex|HI
Un mensonge qu'on dit à ses parents|HI
Un truc qu'on dit pour draguer|HI
Un truc qui fait fuir un rencard|
Un endroit pour un premier rendez-vous|DHINOJ
Un truc qu'on fait en vacances entre potes|HI
Un mot pour décrire cette table|
Un truc à ne pas dire à ta belle-mère|H
Une bonne raison de se faire larguer|
Un truc qu'on emprunte et qu'on ne rend jamais|DHIN
Un prénom pour un chien||prenom
Un nom d'équipe pour cette table||nom
Un truc qu'on fait quand on s'ennuie|HI
Un sujet qui finit toujours en dispute|
Un talent caché|HIO
Un truc qu'on ne prête à personne|HIO
""",
    "culture": """
Un film|HIO|nom
Une série|INJ|nom
Un chanteur, une chanteuse ou un groupe||nom
Une chanson|H|nom
Un acteur ou une actrice|HINO|nom
Un personnage de dessin animé|EV|nom
Un jeu vidéo|EHIJNVB|nom
Un méchant de fiction|AEINOR|nom
Un sportif ou une sportive|EIO|nom
Une personne célèbre qui est morte||nom
Un super-héros ou une super-héroïne|EJLNOPR|nom
Un personnage de l'histoire de France|EIOT|nom
Un humoriste|HINOTV|nom
Une émission de télé|AEGHIR|nom
Un titre de film qui n'existe pas||nom
Un nom de groupe de rock à inventer||nom
Un truc qu'on trouve dans tous les films de Noël|AEHIO
Un réseau social, un site ou une appli|HJOE|nom
Un monument ou un lieu célèbre|DFHIJO|nom
Un personnage de jeu vidéo|EFHIJNOV|nom
""",
    "bouffe": """
Un fruit ou un légume|DEHIJV
Un plat|DEINJ
Un dessert|DEHIJLNO
Un fromage|DHIJLNO|nom
Un truc qu'on met dans un kebab|DEGILNRV
Un ingrédient de pizza|DEGIL
Un truc qui se mange avec les doigts|DEILHJV
Un truc qui pue|DIJN
Un truc à manger après une soirée|DEHIJLOV
Un bonbon ou une friandise|DEHIJOV|nom
Un truc qui traîne au fond du frigo|DHIN
Un truc qu'on détestait à la cantine|DIJ
Une sauce ou une épice|DEIJLO
Un truc à mettre dans une raclette|DEGHILNRV
Un parfum de glace|DEGHIJLO
Un plat que tu rates à chaque fois|DEIJNH
Un truc qu'on ne mangerait que pour de l'argent|IJN
Un ustensile de cuisine|DHIJNOV
Une chaîne de restos ou de supermarchés|EGJNORV|nom
Un plat de Noël|AEHIJNV
""",
    "absurde": """
Un truc plus grand qu'une vache|JH
Un truc plus petit qu'une cacahuète|DEHIJOV
Un truc à ne pas mettre au micro-ondes|HI
Un truc à ne pas dire dans un ascenseur|
Un truc qui n'a rien à faire dans un lit|HI
Une raison d'appeler la police|O
Un truc qu'on ne veut pas entendre d'un pilote d'avion|
Un truc qu'on ne veut pas entendre d'un chirurgien|
Une arme dans une bagarre de bar|DEHIJNO
Un cri de guerre|
Un nom de maladie qui n'existe pas||nom
Un truc qui rentre dans une chaussure|DHI
Un truc qui serait mieux avec du fromage|DHI
Un truc à crier en sautant dans une piscine|
Un nom de parfum raté||nom
Une excuse pour la police|HO
Un sport qui devrait être aux Jeux olympiques|HI
Un truc qu'un chat pense de toi|
Un truc à faire avant la fin du monde|HI
Un truc qu'on ne devrait pas lécher|DHI
Un truc qu'on peut lancer sur quelqu'un|DHI
Un cadeau pour un extraterrestre|HI
Une loi à inventer|
Un truc à cacher sous un lit|HI
Le dernier mot d'un cascadeur|
""",
}


def _lire():
    liste = []
    for theme, bloc in _TEXTES.items():
        for ligne in bloc.strip().splitlines():
            champs = ligne.split("|")
            genre = next((c for c in champs[2:] if c), None)
            liste.append((theme, champs[0], champs[1], genre))
    return liste


PB_CATEGORIES = _lire()

# De quoi faire jouer les bots du mode test : des mots passe-partout, par lettre.
PB_MOTS_BOTS = {
    "A": ["Ananas", "Accordéon", "Aspirateur", "Autruche"],
    "B": ["Banane", "Bretzel", "Brouette", "Bernard"],
    "C": ["Cacahuète", "Camembert", "Chaussette", "Chameau"],
    "D": ["Dentiste", "Dromadaire", "Dinosaure", "Dindon"],
    "E": ["Éléphant", "Escargot", "Escabeau", "Épinard"],
    "F": ["Fromage", "Flamant rose", "Fourchette", "Ficelle"],
    "G": ["Girafe", "Guitare", "Gaufre", "Grenouille"],
    "H": ["Hibou", "Haricot", "Hamster", "Harmonica"],
    "I": ["Igloo", "Iguane", "Infirmier", "Imprimante"],
    "J": ["Jambon", "Jongleur", "Jardinier", "Jonquille"],
    "L": ["Lampadaire", "Limonade", "Lasagnes", "Licorne"],
    "M": ["Moustache", "Mojito", "Marmotte", "Mayonnaise"],
    "N": ["Nouille", "Navet", "Notaire", "Nénuphar"],
    "O": ["Olive", "Omelette", "Orteil", "Otarie"],
    "P": ["Pantoufle", "Pastis", "Parapluie", "Pingouin"],
    "R": ["Raclette", "Radiateur", "Robinet", "Rhinocéros"],
    "S": ["Saucisson", "Serpillière", "Sardine", "Spaghetti"],
    "T": ["Tartiflette", "Tabouret", "Tequila", "Trombone"],
    "V": ["Vodka", "Vélo", "Valise", "Vétérinaire"],
}
