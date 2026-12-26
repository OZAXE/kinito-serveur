"""
La carte du Coup de feu : ce qu il y a sur les postes, et les noms des commandes.

Une ligne par bouton : famille | icone | nom | ce qu en dit le touriste | valeurs.
La famille reunit les sosies, que la fin de partie met expres en meme temps sur
les postes. Le touriste decrit la chose sans jamais la nommer (verifie par
tests/coupdefeu_essai.py). valeurs : un dosage a choisir (« Glacons : 3 ») ;
« ~ » : il faut garder le doigt appuye.
"""

_BOUTONS = """
citron|🍋|Citron jaune|le truc acide couleur soleil
citron|🍈|Citron vert|la petite boule des mojitos
citron|🍸|Zeste de citron|la peau du machin acide
menthe|🌿|Menthe fraîche|la plante qui sent le dentifrice
menthe|🧴|Sirop de menthe|le liquide vert fluo de quand on était petit
grenade|🔴|Sirop de grenadine|le rouge qui coule au fond du verre
grenade|🍎|Jus de grenade|le fruit plein de petits grains, mais à boire
rhum|🥃|Rhum blanc|l'alcool des pirates, le transparent
rhum|🏴‍☠️|Rhum brun|l'alcool des pirates, le foncé
gin|🫒|Gin|l'alcool qui sent le sapin
gin|🫚|Ginger beer|la bulle qui pique, au gingembre
gin|👖|Jean du patron|le pantalon bleu du chef
vodka|❄️|Vodka|l'alcool qui ressemble à de l'eau
tequila|🌵|Tequila|l'alcool du cactus
whisky|🧔|Whisky|l'alcool des vieux messieurs en kilt
whisky|🥤|Whisky coca|le mélange des fins de mariage
eau|💧|Eau plate|le truc gratuit, sans bulles
eau|🫧|Eau gazeuse|le truc gratuit, avec des bulles
eau|🚿|Eau du robinet|ce qui sort du mur
vin|🍷|Vin rouge|le raisin qui tache
vin|🥂|Vin blanc|le raisin des fruits de mer
vin|🌸|Vin rosé|le raisin des vacances
vin|🍾|Champagne|la bouteille qui fait pop
cafe|☕|Café serré|le petit noir qui réveille
cafe|🫖|Café allongé|le grand noir qui réveille
cafe|🍮|Café gourmand|le noir avec plein de mini desserts
olive|🫒|Olive verte|la petite boule salée de l'apéro
olive|🏺|Huile d'olive|ce qu'on verse sur les tomates
paille|🥢|Paille en carton|le tube tout mou qui sauve les tortues
paille|🌾|Paille en bambou|le tube en bois
verre|🍷|Verre à pied|le récipient avec une jambe
verre|🥛|Verre à eau|le récipient de la cantine
verre|🍶|Verre à shot|le minuscule récipient
verre|👓|Verres du patron|ce que le chef a sur le nez
chips|🥔|Chips nature|les patates très fines
chips|🌶️|Chips au paprika|les patates très fines et orange
saucisse|🌭|Saucisson|la viande sèche en rondelles
saucisse|🍢|Saucisse cocktail|la mini viande sur un cure-dent
fromage|🧀|Planche de fromages|le plateau qui sent les pieds
fromage|🥓|Planche de charcuterie|le plateau tout rose
cacahuete|🥜|Cacahuètes|ce qu'on lance aux singes
cacahuete|🌰|Noix de cajou|les petites virgules salées et chères
serviette|🧻|Serviette en papier|ce qui essuie la bouche et se jette
serviette|🧺|Serviette de table|ce qui essuie la bouche et se lave
addition|🧾|L'addition|le papier que personne ne veut payer
addition|💳|Machine à carte|le boîtier qui dit « code bon »
sel|🧂|Sel|les grains blancs, pas sucrés
sel|🍬|Sucre en morceaux|les petits cubes blancs
piment|🔥|Sauce piquante|le liquide qui fait pleurer
parasol|⛱️|Petit parasol|le truc de plage planté dans le verre
bougie|🕯️|Bougie d'anniversaire|ce qu'on souffle une fois par an
karaoke|🎤|Micro du karaoké|l'objet qui fait fuir les clients
chien|🐶|Gamelle du chien|l'assiette de l'animal qui aboie
chat|🐱|Chat du bar|l'animal qui dort sur la caisse
eponge|🧽|Éponge|le carré jaune et vert de l'évier
balai|🧹|Balai|le bâton avec des poils
glacons|🧊|Glaçons|les cubes froids|1,2,3
pression|🍺|Bière pression|la blonde avec de la mousse|25 cl,50 cl,1 litre
musique|🎵|Musique|le bruit de fond|slow,rock,techno
lumiere|💡|Lumières|ce qui éclaire la salle|tamisées,rouges,disco
chauffage|🌡️|Chauffage|ce qui fait transpirer|doux,moyen,à fond
terrasse|🪑|Chaises en plus|de quoi s'asseoir|1,2,3
doses|🥄|Sucre en poudre|la neige des crêpes|1,2,3
croque|🥪|Croque-monsieur|le pain chaud au jambon|nature,avec œuf,brûlé
shaker|🍹|Secouer le shaker|le machin en métal qui fait tchik tchik|~
mousse|🫗|Vider la mousse|jeter le nuage de la blonde|~
siphon|🌊|Déboucher l'évier|le trou qui fait glouglou|~
menage|🪣|Passer la serpillière|laver par terre|~
sonnette|🛎️|Tenir la sonnette|le ding du comptoir, mais long|~
flamme|🎇|Flamber le verre|mettre le feu, exprès|~
"""

# Le nom n aide pas : c est la liste qui compte.
COMMANDES = [
    "Le Déboucheur", "Le Lundi matin", "Le Mojito du pauvre", "La Fausse bonne idée", "Le Dernier métro", "Le Sans-souci",
    "La Belle-mère", "Le Réveil difficile", "Le Petit dernier", "La Tournée du voisin", "Le Contrôle technique",
    "Le Tonton du mariage", "Le Compte à découvert", "La Marée basse", "Le Stagiaire", "La Vengeance du chef",
    "Le Coup de soleil", "Le Dimanche soir", "La Grande Évasion", "Le Trou de mémoire", "Le Faux départ",
    "La Table neuf", "Le Code de la route", "Le Karaoké triste", "La Dent de sagesse", "Le Rendez-vous raté",
    "Le Pantalon neuf", "La Voisine du dessus", "Le Camping", "Le Dernier mot", "La Promesse", "Le Grand huit",
    "Le Taxi perdu", "La Sieste", "Le Texto de trop", "Le Cousin éloigné", "La Pause déjeuner", "Le Parapluie oublié",
    "Le Ticket de caisse", "La Photo floue", "Le Voyage scolaire", "La Chaussette seule", "Le Portier", "Le Bain de minuit",
]


def _lire():
    boutons = {}
    for ligne in _BOUTONS.strip().split("\n"):
        famille, icone, nom, desc, *reste = ligne.split("|")
        valeurs = reste[0].split(",") if reste and reste[0] != "~" else []
        genre = "dose" if valeurs else "tenir" if reste else "simple"
        ident = f"b{len(boutons)}"
        boutons[ident] = {"id": ident, "famille": famille, "icone": icone, "nom": nom, "desc": desc, "genre": genre,
                          "valeurs": valeurs}
    return boutons


BOUTONS = _lire()
