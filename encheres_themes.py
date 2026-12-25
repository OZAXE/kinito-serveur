"""
Themes des Encheres : « Je peux citer 8 ... en 30 secondes ».

Chaque theme est un pluriel sans article, qui se lit apres un nombre. mise :
le nombre de depart, facile pour n importe qui. Un bon theme a au moins une
quinzaine de reponses que la table peut verifier de tete. Depot public : aucun
theme ne parle des joueurs, ni d une ville.
"""

# (mise a prix, [themes])
_PAR_MISE = {
    3: [
        # Le bar et la fete
        "cocktails", "marques de bière", "marques de vodka, de rhum ou de whisky", "sortes de shots", "jeux à boire",
        "bières belges", "vins ou cépages", "alcools qu'on boit cul sec", "excuses pour ne pas boire ce soir",
        "remèdes contre la gueule de bois", "façons de dire qu'on est bourré", "chansons à boire ou de fin de soirée",
        "excuses pour rentrer plus tôt", "choses qu'on perd en soirée", "choses qu'on regrette le lendemain d'une soirée",
        "endroits où s'endormir en soirée", "phrases de mec bourré", "façons de trinquer ou de dire « santé »",
        "tubes de Nouvel An", "choses qu'un videur peut te reprocher", "techniques de drague nulles",
        "messages à ne pas envoyer à 4 h du matin", "bonnes résolutions que personne ne tient",
        "mauvaises idées de tatouage", "choses à ne pas dire à un premier rendez-vous",
        "raisons de se faire virer d'un bar", "surnoms qu'on donne à son ou sa partenaire",
        "excuses pour annuler au dernier moment", "choses qu'on fait seulement quand on a bu",
        "questions qui gênent à un repas de famille",
        # Ecrans et musique
        "films de Noël", "films avec une voiture au centre de l'histoire", "films qui font pleurer", "films d'horreur",
        "acteurs qui ont joué un super-héros", "comédies françaises", "répliques de films cultes", "méchants de films",
        "séries avec des policiers", "génériques de dessins animés", "émissions de télé-réalité", "animateurs télé",
        "films en noir et blanc ou muets", "films avec des animaux qui parlent", "films de guerre", "films de braquage ou de gangsters",
        "groupes de rock", "rappeurs français", "chanteuses françaises", "chansons avec un prénom dans le titre",
        "chansons avec un pays ou une ville dans le titre", "chansons des années 80", "tubes de l'été", "DJ ou artistes électro",
        "chansons de Johnny Hallyday", "chansons de Disney", "artistes morts qu'on écoute encore", "humoristes",
        "personnages des Simpson", "personnages de Star Wars", "personnages de Harry Potter", "personnages d'Astérix",
        "jeux vidéo avec Mario", "personnages de mangas", "youtubeurs ou streameurs",
        # Savoir
        "présidents français", "présidents américains", "inventeurs ou scientifiques", "peintres", "écrivains français",
        "rois ou reines", "batailles ou guerres", "monuments du monde", "fleuves ou rivières", "montagnes ou massifs",
        "îles", "déserts, mers ou océans", "mots en verlan", "proverbes", "expressions avec un animal",
        "expressions avec une partie du corps", "mots qui riment avec « bière »", "mots de plus de quatre syllabes",
        "mots qui finissent par « -ette »", "mots espagnols", "mots allemands", "gros mots dans une autre langue",
        "figures de la mythologie", "dinosaures", "philosophes", "constellations, planètes ou étoiles",
        # Sport
        "joueurs de l'équipe de France de foot", "footballeurs étrangers", "joueurs de tennis", "pilotes de Formule 1",
        "champions olympiques", "basketteurs", "rugbymen", "cyclistes", "stades", "entraîneurs de foot",
        "gestes interdits au foot", "sports où on se bat", "sports sans ballon qui se jouent en équipe",
    ],
    4: [
        # Le bar et la fete
        "choses qu'on trouve derrière un comptoir", "choses qu'on trouve par terre après une soirée", "choses qui se boivent sans alcool",
        "sirops ou diluants pour cocktails", "choses qu'on grignote à l'apéro", "choses qu'on mange à 4 h du matin",
        "accessoires de déguisement", "thèmes de soirée déguisée", "métiers où on travaille la nuit", "choses qui font du bruit la nuit",
        "choses à emporter en festival", "jeux de cartes", "jeux de société", "choses dans les toilettes d'un bar",
        "choses qu'on fait dans la salle de bain", "mots pour dire « argent »", "mots pour dire « fête »", "insultes polies",
        "choses qu'on trouve dans un sac à main", "choses qu'on cache quand les parents arrivent", "cadeaux nuls",
        "raisons d'être en retard au travail", "phrases qu'on entend en réunion", "mots anglais utilisés au bureau",
        "choses qu'on trouve dans un bureau", "applis sur un téléphone", "choses qui coûtent plus de 1 000 euros",
        "choses qu'on achète à la dernière minute", "choses qu'on trouve sous un canapé", "bruits d'animaux",
        # Manger
        "fromages", "sortes de pâtes", "plats italiens", "plats asiatiques", "desserts", "sauces", "épices ou aromates",
        "garnitures de pizza", "choses qui se tartinent", "sortes de pain ou de viennoiserie", "charcuteries",
        "plats qu'on mange en hiver", "plats avec des pommes de terre", "bonbons", "parfums de chips", "marques de céréales ou de biscuits",
        "parfums de glace bizarres", "poissons", "fruits exotiques", "légumes verts", "choses qui se mangent avec les doigts",
        "spécialités régionales françaises", "choses qu'on met dans un burger", "chaînes de fast-food ou de restaurants",
        "aliments jaunes", "aliments rouges", "aliments qui sentent mauvais", "choses qu'on mange à Noël",
        # Le monde
        "départements français", "pays d'Afrique", "pays d'Asie", "pays d'Amérique", "capitales d'Europe", "capitales hors d'Europe",
        "pays qui ont du rouge sur leur drapeau", "pays où on roule à gauche ou en tuk-tuk", "langues parlées dans le monde", "monnaies",
        "États américains", "villes d'Italie ou d'Espagne", "pays où il fait très froid", "lieux où partir en vacances",
        # Culture populaire
        "films Disney ou Pixar", "films de super-héros", "séries américaines", "jeux télévisés", "acteurs français", "actrices",
        "personnages de Disney", "Pokémon", "super-héros", "jeux vidéo", "instruments de musique", "chanteurs ou chanteuses morts",
        "styles de musique", "danses", "personnages de contes", "personnages historiques", "duos célèbres", "barbus célèbres",
        "chauves célèbres", "roux ou rousses célèbres", "blondes ou blonds célèbres", "moustachus célèbres",
        # Le quotidien
        "marques de voitures", "marques de vêtements", "marques de luxe", "marques de téléphones ou d'ordinateurs", "supermarchés ou magasins",
        "applis ou sites pour draguer", "réseaux sociaux ou messageries", "marques avec un animal dans le logo", "marques de sport",
        "matières à l'école", "punitions", "outils", "appareils électroménagers", "objets ronds", "objets qui tiennent dans la poche",
        "objets qui ont des roues", "choses qui volent", "choses qui piquent", "choses qui collent", "choses qui se plient",
        "choses qui explosent", "choses qui tournent", "choses molles", "choses qui brillent", "choses qui sentent bon",
        "choses froides", "choses qu'on branche", "choses qu'on trouve dans une voiture", "choses qu'on trouve à la plage",
        "choses qu'on trouve chez le médecin", "choses qu'on trouve dans un hôtel", "choses qu'on trouve dans un camping",
        "phobies ou peurs", "maladies", "os, muscles ou organes", "signes astrologiques ou fêtes du calendrier",
        "façons de se déplacer sans moteur", "choses qu'on casse", "choses qu'on oublie tout le temps", "choses qu'on fait en cachette",
        "choses qui énervent en voiture", "choses qui énervent chez un colocataire", "tâches ménagères que personne ne veut faire",
        # Nature
        "animaux de la mer", "oiseaux", "insectes", "animaux de la ferme", "animaux de la savane", "races de chiens",
        "animaux qui commencent par la lettre C", "animaux qui commencent par la lettre P", "fleurs", "arbres", "animaux dangereux",
        # Une lettre
        "métiers qui commencent par la lettre P", "métiers qui commencent par la lettre C", "prénoms qui commencent par la lettre J",
        "prénoms de grand-mère", "prénoms de grand-père", "prénoms mixtes", "villes qui commencent par la lettre M",
        "pays qui commencent par la lettre B", "mots qui commencent par « bar- »", "choses à manger qui commencent par la lettre P",
        "choses à manger qui commencent par la lettre C", "verbes qui commencent par la lettre B",
    ],
    5: [
        "sports", "métiers", "fruits", "légumes", "pays d'Europe", "couleurs", "vêtements", "parties du corps", "meubles",
        "choses qu'on trouve dans une cuisine", "choses qu'on trouve dans un frigo", "animaux à quatre pattes", "choses en bois",
        "choses en métal", "choses en verre", "boissons", "métiers avec un uniforme", "sports qui se jouent avec un ballon",
        "choses qu'on trouve dans une trousse ou un cartable", "choses qu'on met dans une valise", "mots de cinq lettres",
        "équipes ou clubs de foot", "villes françaises", "prénoms de fille en A", "métiers qu'on voulait faire enfant",
        "choses qu'on trouve à la fête foraine", "choses à la télé", "chanteurs ou groupes", "films", "ingrédients de gâteau",
    ],
}

EN_THEMES = [(mise, texte) for mise, textes in _PAR_MISE.items() for texte in textes]
