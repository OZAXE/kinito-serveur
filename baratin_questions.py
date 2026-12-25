"""
Questions du Baratin : un fait vrai mais absurde, avec un trou « ... » a remplir.

(categorie, question, vraie reponse, autres ecritures acceptees, trois mensonges de la maison,
 le mot de la fin, source). Regles pour en ajouter :
  - la vraie reponse est verifiee dans la source (cle de SOURCES), jamais de memoire ;
  - elle tient en BA_REPONSE_MAX caracteres, sans point final, et se lit dans la phrase ;
  - les mensonges de la maison sont FAUX et du meme genre que la vraie reponse ;
  - rien sur une vraie personne d aujourd hui, ni sur la table (depot public).
"""
import re
import unicodedata

BA_CATEGORIES = {
    "animaux": "Drôles de bêtes",
    "histoire": "Ça s'est passé",
    "science": "Des savants très sérieux",
    "bar": "Au comptoir",
    "mots": "Drôles de mots",
    "monde": "Records et concours",
    "ecran": "Films et marques",
}
BA_REPONSE_MAX = 60

_W = "https://en.wikipedia.org/wiki/"
SOURCES = {
    "ignobel": _W + "List_of_Ig_Nobel_Prize_winners",
    "insolite": _W + "Wikipedia:Unusual_articles",
    "insolite_sciences": _W + "Wikipedia:Unusual_articles/Science",
    "morts_20e": _W + "List_of_unusual_deaths_in_the_20th_century",
    "morts_antiques": _W + "List_of_unusual_deaths_in_antiquity",
    "morts_modernes": _W + "List_of_unusual_deaths_in_the_early_modern_period",
    "diplomes": _W + "List_of_animals_awarded_human_credentials",
    "inventeurs": _W + "List_of_inventors_killed_by_their_own_invention",
    "inondations": _W + "List_of_non-water_floods",
    "emeus": _W + "Emu_War",
    "animaux_nationaux": _W + "List_of_national_animals",
    "pringles": _W + "Fred_Baur",
    "espace": _W + "List_of_items_smuggled_into_space",
    "nils_olav": _W + "Nils_Olav",
    "tycho": "https://www.mentalfloss.com/article/50409/tycho-brahe-astronomer-drunken-moose",
    "napoleon": "https://www.mentalfloss.com/article/51364/time-napoleon-was-attacked-rabbits",
    "betes": "https://www.mentalfloss.com/article/86578/50-incredible-animal-facts-youll-want-share",
    "groupes": "https://www.mentalfloss.com/article/622256/collective-nouns-groups-animals",
    "envoi_espace": "https://www.mentalfloss.com/article/58171/15-odd-things-weve-sent-space-some-reason",
    "noms": "https://www.mentalfloss.com/article/612485/things-you-didnt-know-had-names",
    "championnats": "https://www.mentalfloss.com/article/84448/15-quirky-world-championships",
    "concours": "https://stacker.com/stories/art-style/25-weird-competitions-around-world",
    "concours2": "https://listverse.com/2022/02/17/ten-quirky-competitions-that-actually-exist/",
    "festivals": "https://www.loveexploring.com/gallerylist/484546/les-27-festivals-les-plus-dingues-du-monde",
    "records": "https://stacker.com/art-culture/50-wacky-guinness-world-records-you-didnt-know-existed",
    "records_table": "https://247wallst.com/special-report/2019/09/13/35-crazy-food-and-drink-world-records/",
    "bieres": "https://vinepair.com/articles/weirdest-beer-ingredients/",
    "bieres2": "https://www.mentalfloss.com/article/54640/8-weirdest-things-people-have-brewed-beer",
    "gueule_de_bois": "https://www.malaymail.com/amp/news/life/2021/04/20/funny-expressions-for-a-hangover-from-around-the-world/1967826",
    "quebec": "https://www.allocine.fr/diaporamas/cinema/diaporama-18654421/",
    "quebec2": "https://www.tendanceouest.com/actualite-133396-20-traductions-quebecoise-de-titre-de-film",
    "entreprises": "https://www.cnbc.com/2015/05/26/19-famous-companies-that-originally-had-different-names.html",
    "expressions": "https://www.ted.com/blog/40-idioms-that-cant-be-translated-literally/",
    "expressions2": "https://www.thenewworld.co.uk/48-bizarre-european-idioms-that-are-lost-in-translation/",
    "expressions3": "https://www.ef.com/cafr/blog/language/expressions-amusantes-differentes-langues/",
    "collections": "https://vitrinelinguistique.oqlf.gouv.qc.ca/23150/banque-de-depannage-linguistique/le-vocabulaire/listes-thematiques/liste-de-noms-de-collections-de-collectionneurs-et-de-collectionneuses",
    "phobies": "https://vitrinelinguistique.oqlf.gouv.qc.ca/24604/banque-de-depannage-linguistique/le-vocabulaire/listes-thematiques/liste-de-phobies",
    "mots_rares": "https://www.laculturegenerale.com/?p=13203",
    "mots_droles": "https://www.demotivateur.fr/lifestyle/top-30-des-mots-les-plus-droles-28540",
    "gentiles": "https://quillbot.com/fr/blog/foire-aux-questions/quels-sont-les-gentiles-les-plus-droles/",
    "musees": "https://generationvoyage.fr/musees-insolites/",
    "musees2": "https://www.lonelyplanet.fr/article/les-10-musees-les-plus-etranges-du-monde",
}

QUESTIONS = [
    # ----------------------------------------------------------- Droles de betes
    ("animaux", "En 1932, l'armée australienne est partie en guerre avec deux mitrailleuses contre ...", "des émeus", ["les émeus", "émeus", "émeu", "des emeu"], ["des kangourous", "un crocodile géant", "des lapins"], "Presque mille émeus abattus, et la population n'a quasiment pas baissé.", "emeus"),
    ("animaux", "Au zoo d'Édimbourg, un général de la garde royale de Norvège est ...", "un manchot", ["un pingouin", "manchot", "pingouin", "un manchot royal"], ["un ours polaire", "un élan", "un perroquet"], "Il s'appelle Nils Olav, et il a aussi été fait chevalier.", "nils_olav"),
    ("animaux", "En Alaska, la petite ville de Talkeetna a eu pour maire honoraire ...", "un chat", ["chat"], ["un élan", "un chien de traîneau", "un saumon"], "Il s'appelait Stubbs.", "insolite_sciences"),
    ("animaux", "À la gare de Kishi, au Japon, le poste de chef de gare a été confié à ...", "une chatte", ["un chat", "chat", "chatte"], ["un robot", "un singe", "une chèvre"], "Elle s'appelait Tama.", "insolite_sciences"),
    ("animaux", "Mike, un coq américain, est devenu célèbre pour avoir vécu 18 mois sans ...", "sa tête", ["tête", "la tête", "avoir de tête"], ["ses pattes", "dormir", "ses plumes"], "On l'appelait « le poulet sans tête ».", "insolite_sciences"),
    ("animaux", "Les crottes du wombat ont une forme de ...", "cube", ["cubes", "dé", "carré", "petits cubes"], ["étoile", "spaghetti", "donut"], "Pratique : elles ne roulent pas.", "betes"),
    ("animaux", "Pour ne pas se perdre pendant qu'elles dorment, les loutres de mer ...", "se tiennent la main", ["se donnent la main", "se tiennent par la main", "se tiennent la patte", "se tiennent les mains"], ["ronflent en rythme", "s'attachent avec leur queue", "gardent un œil ouvert"], "Sinon le courant les sépare.", "betes"),
    ("animaux", "Les chats sont incapables de sentir le goût ...", "du sucre", ["sucré", "du sucré", "sucre", "le sucre"], ["du poisson", "du sel", "de l'eau"], "Ton dessert ne risque rien. En théorie.", "betes"),
    ("animaux", "Le bébé tatou à neuf bandes naît toujours avec ...", "trois jumeaux identiques", ["trois jumeaux", "3 jumeaux", "ses trois jumeaux", "trois frères identiques", "des quadruplés"], ["la carapace à l'envers", "une dent en moins", "les yeux ouverts"], "Ce sont toujours des quadruplés.", "betes"),
    ("animaux", "Tous les poissons-clowns naissent ...", "mâles", ["mâle", "garçons", "garçon"], ["aveugles", "blancs", "albinos"], "Certains deviennent femelles plus tard. Le Monde de Nemo n'en parle pas.", "betes"),
    ("animaux", "En 1924, en Pennsylvanie, un labrador aurait été condamné à la prison à vie pour avoir tué ...", "le chat du gouverneur", ["un chat", "le chat du maire", "chat"], ["un facteur", "le perroquet du juge", "une dinde de Noël"], "Il a rejoint la prison d'Eastern State.", "betes"),
    ("animaux", "Un bébé macareux, en anglais, s'appelle ...", "un puffling", ["puffling", "le puffling"], ["un puffinou", "un mini-puff", "un macaron"], "De « puffin », le macareux.", "betes"),
    ("animaux", "En Écosse, l'animal national est ...", "la licorne", ["une licorne", "licorne"], ["le monstre du Loch Ness", "le mouton", "le haggis sauvage"], "Et c'est tout à fait officiel.", "animaux_nationaux"),
    ("animaux", "Pour contourner l'interdiction de leur drapeau, des fermiers danois ont élevé ...", "un cochon rouge et blanc", ["un cochon aux couleurs du drapeau", "un cochon", "des cochons", "cochon", "des cochons rouges et blancs"], ["des poules peintes", "une vache tricolore", "un renard dressé"], "On l'appelle le cochon de protestation danois.", "insolite_sciences"),
    ("animaux", "En anglais, un groupe de corbeaux (ravens) s'appelle ...", "une méchanceté", ["méchanceté", "une cruauté", "unkindness"], ["un enterrement", "une averse", "un complot"], "Leurs cousines les corneilles forment « un meurtre ».", "groupes"),
    ("animaux", "En anglais, un groupe de hiboux s'appelle ...", "un parlement", ["parlement", "parliament", "le parlement"], ["une insomnie", "une bibliothèque", "un jury"], "« A parliament of owls ».", "groupes"),
    ("animaux", "En anglais, un groupe de porcs-épics s'appelle ...", "un picotement", ["picotement", "prickle", "un piquant"], ["un oreiller", "une acupuncture", "un coussin"], "« A prickle of porcupines ».", "groupes"),
    ("animaux", "En anglais, un groupe de wombats s'appelle ...", "une sagesse", ["sagesse", "wisdom", "la sagesse"], ["une sieste", "un canapé", "une bagarre"], "« A wisdom of wombats ».", "groupes"),
    ("animaux", "En anglais, un groupe de zèbres s'appelle ...", "un éblouissement", ["éblouissement", "dazzle", "un éclat"], ["un code-barres", "un pyjama", "un passage piéton"], "« A dazzle of zebras ».", "groupes"),
    ("animaux", "Un poisson a officiellement été enregistré au Royaume-Uni comme professionnel ...", "du transport de déchets", ["des déchets", "transport de déchets", "du recyclage", "du traitement des déchets", "éboueur"], ["de la plomberie", "du sauvetage en mer", "de l'hypnose"], "Algernon, poisson rouge, inscrit en 2021 pour montrer que personne ne vérifiait.", "diplomes"),
    ("animaux", "George, un chat britannique, a été inscrit dans trois registres officiels ...", "d'hypnothérapeutes", ["hypnotiseurs", "d'hypnotiseurs", "d'hypnose", "hypnothérapeutes", "hypnothérapeute"], ["de moniteurs d'auto-école", "de sages-femmes", "de sommeliers"], "Il regardait déjà les gens fixement.", "diplomes"),
    ("animaux", "F.D.C. Willard a signé des articles scientifiques de physique. C'était ...", "un chat", ["chat", "le chat d'un chercheur"], ["un enfant de 6 ans", "un ordinateur", "un perroquet"], "C'est lui l'auteur, noir sur blanc.", "diplomes"),
    ("animaux", "Jack travaillait aux chemins de fer d'Afrique du Sud, à la place de son patron handicapé. Jack était ...", "un babouin", ["babouin", "un singe", "singe"], ["un éléphant", "un chien d'aveugle", "un perroquet"], "Il actionnait les aiguillages.", "insolite"),
    ("animaux", "Wojtek, soldat de l'armée polonaise pendant la Seconde Guerre mondiale, était ...", "un ours", ["ours", "un ours brun"], ["un cheval", "un bouledogue", "un sanglier"], "Il servait dans une compagnie de ravitaillement d'artillerie.", "insolite"),
    ("animaux", "À Moscou, certains chiens errants ont appris à ...", "prendre le métro", ["utiliser le métro", "prendre le metro", "voyager en métro"], ["traverser au feu vert", "mendier en duo", "ouvrir les frigos"], "Aux heures de pointe, comme tout le monde.", "insolite"),
    ("animaux", "Dans les élevages, pour empêcher les poules de se battre, on leur a mis ...", "des lunettes", ["lunettes", "de petites lunettes", "des lunettes de soleil"], ["des moufles", "de la musique classique", "un bonnet"], "Pour qu'elles ne voient plus le rouge.", "insolite_sciences"),

    # ----------------------------------------------------------- Ca s est passe
    ("histoire", "En 1814, à Londres, tout un quartier a été inondé par ...", "de la bière", ["bière", "la bière", "une vague de bière"], ["du thé", "de la soupe", "du vinaigre"], "Une cuve de brasserie avait lâché.", "inondations"),
    ("histoire", "En 1919, une rue de Boston a été ravagée par une énorme vague de ...", "mélasse", ["la mélasse", "de mélasse"], ["ketchup", "peinture rose", "crème anglaise"], "Un réservoir géant avait explosé.", "inondations"),
    ("histoire", "En 1991, aux États-Unis, un incendie d'entrepôt a provoqué une inondation de ...", "beurre", ["beurre fondu", "du beurre"], ["bière sans alcool", "gel douche", "sirop pour la toux"], "C'était à Madison, dans le Wisconsin.", "inondations"),
    ("histoire", "En 2017, en Russie, des rues ont été inondées par des millions de litres de ...", "jus de fruits", ["jus", "jus d'orange", "jus de fruit"], ["vodka", "lait fraise", "eau bénite"], "Un entrepôt de Pepsi s'était effondré.", "inondations"),
    ("histoire", "Vers 1807, après un traité de paix, Napoléon organise une chasse et se fait attaquer par ...", "des lapins", ["lapins", "les lapins", "une horde de lapins", "un lapin"], ["des canards", "un cerf ivre", "ses propres chiens"], "Des lapins d'élevage, qui croyaient qu'on venait les nourrir. L'histoire vient des mémoires d'un général.", "napoleon"),
    ("histoire", "L'astronome Tycho Brahe avait un élan apprivoisé, mort après avoir ...", "bu trop de bière", ["trop bu", "bu de la bière", "trop bu de bière", "été ivre", "bu"], ["avalé un télescope", "mangé un traité de maths", "nagé tout l'hiver"], "Ivre pendant un dîner, il est tombé dans l'escalier du château.", "tycho"),
    ("histoire", "L'astronome Tycho Brahe a perdu dans un duel, en étant ivre, ...", "son nez", ["nez", "le nez", "un bout de nez"], ["son pantalon", "sa femme", "une oreille"], "Il en portait un faux, en métal, collé tous les jours.", "tycho"),
    ("histoire", "Selon la légende, le poète grec Eschyle est mort quand un aigle lui a lâché dessus ...", "une tortue", ["tortue"], ["une enclume", "un poisson", "un mouton"], "L'aigle aurait pris son crâne chauve pour un rocher.", "morts_antiques"),
    ("histoire", "Selon les récits antiques, le philosophe Chrysippe est mort de rire en voyant un âne ...", "manger ses figues", ["manger des figues", "manger une figue", "manger"], ["parler latin", "tomber dans un puits", "porter sa toge"], "Il aurait demandé qu'on lui serve du vin avec.", "morts_antiques"),
    ("histoire", "Selon la légende, le législateur grec Dracon est mort au théâtre, étouffé par ...", "des manteaux et des chapeaux", ["des manteaux", "des chapeaux", "des vêtements", "des habits"], ["une olive", "un rideau de scène", "des couronnes de fleurs"], "Le public les lançait pour l'applaudir.", "morts_antiques"),
    ("histoire", "Le musicien Lully est mort après s'être blessé le pied avec ...", "son bâton de chef d'orchestre", ["sa baguette", "son bâton", "un bâton", "sa baguette de chef d'orchestre", "bâton de direction"], ["un violon", "ses talons hauts", "un clou de clavecin"], "À l'époque, on battait la mesure par terre avec une grande canne.", "morts_modernes"),
    ("histoire", "En 1626, le philosophe Francis Bacon est mort d'un coup de froid après avoir voulu ...", "remplir un poulet de neige", ["congeler un poulet", "mettre de la neige dans un poulet", "farcir un poulet de neige", "congeler une poule"], ["nager dans la Tamise", "dormir sur un toit", "peser un flocon"], "Il testait la conservation de la viande par le froid.", "morts_modernes"),
    ("histoire", "En 1649, l'officier anglais Arthur Aston a été battu à mort avec ...", "sa propre jambe de bois", ["sa jambe de bois", "une jambe de bois", "jambe de bois"], ["un jambon", "un chandelier d'église", "une cornemuse"], "Les soldats pensaient qu'il y cachait de l'or.", "morts_modernes"),
    ("histoire", "Le roi Guillaume III d'Angleterre est mort des suites d'une chute, à cause d'un cheval et ...", "d'une taupinière", ["une taupinière", "une taupe", "d'une taupe", "un trou de taupe"], ["d'une peau de banane", "d'un tonneau", "d'un hérisson"], "Le cheval avait trébuché dessus.", "morts_modernes"),
    ("histoire", "En 1941, l'écrivain Sherwood Anderson est mort après avoir avalé ...", "une olive et son cure-dent", ["une olive", "un cure-dent", "un cure-dents", "olive"], ["un bouton de manchette", "un bouchon de champagne", "un stylo"], "Elle venait d'un cocktail, semble-t-il.", "morts_20e"),
    ("histoire", "En 1912, Franz Reichelt a sauté de la tour Eiffel pour tester ...", "un manteau-parachute", ["un manteau parachute", "un parachute", "son parachute", "un costume parachute"], ["des ailes en plumes", "un parapluie géant", "des bottes à ressort"], "Il l'avait inventé et cousu. Ça n'a pas marché.", "inventeurs"),
    ("histoire", "L'inventeur du tube de chips Pringles a demandé que ses cendres soient placées dans ...", "un tube de Pringles", ["une boîte de Pringles", "un paquet de Pringles", "un tube de chips", "une boîte de chips", "pringles"], ["un sachet de sel", "une friteuse", "un champ de patates"], "Goût original, pour les connaisseurs.", "pringles"),
    ("histoire", "En 1965, l'astronaute John Young a emporté en cachette dans l'espace ...", "un sandwich au corned-beef", ["un sandwich", "sandwich", "un sandwich au bœuf"], ["une flasque de whisky", "son hamster", "un nain de jardin"], "Les miettes ont failli lui attirer de gros ennuis.", "espace"),
    ("histoire", "En 2001, pour la première fois, un cosmonaute s'est fait livrer dans l'espace ...", "une pizza", ["pizza"], ["un kebab", "des sushis", "un bouquet de fleurs"], "Un coup de pub de Pizza Hut.", "envoi_espace"),
    ("histoire", "En 2010, la société SpaceX a envoyé dans l'espace, à bord de sa capsule, ...", "une meule de fromage", ["du fromage", "un fromage", "fromage"], ["un canard en plastique", "une boule de bowling", "un slip kangourou"], "Un hommage à un sketch des Monty Python.", "envoi_espace"),
    ("histoire", "À la cour d'Angleterre, le « Groom of the Stool » était chargé d'accompagner le roi ...", "aux toilettes", ["toilettes", "au petit coin", "aux WC", "au toilette", "sur le trône"], ["à la chasse aux papillons", "au lit pour le border", "chez le dentiste"], "Et c'était un poste très convoité.", "insolite"),
    ("histoire", "Entre le 13e et le 17e siècle, en Europe, des foules entières se mettaient sans raison à ...", "danser", ["danser jusqu'à l'épuisement", "danser sans s'arrêter", "la danse"], ["miauler", "marcher à reculons", "creuser des trous"], "Certains dansaient jusqu'à s'écrouler. Personne ne sait vraiment pourquoi.", "insolite"),
    ("histoire", "Pendant la guerre froide, pour garder au chaud une bombe nucléaire enterrée, les Britanniques ont imaginé d'y mettre ...", "des poulets vivants", ["des poulets", "des poules", "un poulet", "une poule", "poulets"], ["des couvertures en laine", "du porridge", "des radiateurs à charbon"], "Le projet n'a jamais servi.", "insolite_sciences"),

    # ----------------------------------------------------------- Des savants tres serieux
    ("science", "Des chercheurs ont montré que les harengs communiquent entre eux ...", "en pétant", ["par des pets", "en lâchant des gaz", "avec des pets", "en faisant des prouts", "pets", "en prouttant"], ["en clignant des yeux", "en tapant sur les rochers", "en crachant"], "Prix Ig Nobel 2004.", "ignobel"),
    ("science", "Selon une étude primée, une vache donne plus de lait si on lui donne ...", "un prénom", ["un nom", "prénom", "nom", "un petit nom"], ["une couverture", "un miroir", "du chocolat"], "Prix Ig Nobel 2009. Marguerite approuve.", "ignobel"),
    ("science", "Des physiciens ont réussi, avec des aimants, à faire voler ...", "une grenouille", ["grenouille", "des grenouilles"], ["un hamster", "un steak", "une chaussette"], "Prix Ig Nobel 2001.", "ignobel"),
    ("science", "Des chercheurs ont réussi à fabriquer des diamants à partir de ...", "tequila", ["la tequila", "de la tequila"], ["cacahuètes", "cheveux gris", "mayonnaise"], "Prix Ig Nobel 2009.", "ignobel"),
    ("science", "Une étude a prouvé qu'on supporte mieux la douleur en ...", "disant des gros mots", ["jurant", "disant des insultes", "insultant", "criant des gros mots", "disant des jurons", "gros mots"], ["mangeant du fromage", "pensant à sa mère", "tirant la langue"], "Prix Ig Nobel 2010. Putain, ça marche.", "ignobel"),
    ("science", "Des chercheurs ont testé une alarme incendie qui réveille les dormeurs avec une odeur de ...", "wasabi", ["du wasabi", "le wasabi"], ["chaussette", "raclette", "café brûlé"], "Prix Ig Nobel 2011.", "ignobel"),
    ("science", "Pour déplacer un rhinocéros en hélicoptère, des chercheurs ont montré qu'il vaut mieux le suspendre ...", "la tête en bas", ["à l'envers", "par les pattes", "par les pieds", "tête en bas"], ["dans un filet de tennis", "avec un masque de nuit", "à côté d'un autre rhino"], "Prix Ig Nobel 2021.", "ignobel"),
    ("science", "Des chercheurs ont fait marcher des poulets comme des dinosaures en leur attachant aux fesses ...", "un bâton", ["un bâton lesté", "un poids", "une fausse queue", "bâton", "une queue"], ["un ballon d'hélium", "une clochette", "une petite roue"], "Prix Ig Nobel 2015.", "ignobel"),
    ("science", "Un docteur a étudié sérieusement comment des rennes réagissent à des humains déguisés en ...", "ours polaires", ["ours polaire", "ours", "ours blanc", "ours blancs"], ["père Noël", "carottes", "sapins"], "Prix Ig Nobel 2014.", "ignobel"),
    ("science", "Pour diagnostiquer une appendicite, une étude conseille d'observer si le patient a mal ...", "sur un dos d'âne", ["en passant sur un dos d'âne", "sur les dos d'âne", "sur les ralentisseurs", "dos d'âne", "un ralentisseur"], ["en éternuant assis", "devant un film triste", "en mettant ses chaussettes"], "Prix Ig Nobel 2015.", "ignobel"),
    ("science", "Une étude a montré que contempler un beau tableau diminue la douleur quand on se fait ...", "tirer dessus au laser", ["tirer au laser", "un tir de laser", "tirer dessus avec un laser", "brûler au laser"], ["arracher une dent", "épiler", "marcher sur le pied"], "Prix Ig Nobel 2014.", "ignobel"),
    ("science", "Des chercheurs ont testé si les gens parient plus d'argent juste après avoir tenu dans les bras ...", "un crocodile", ["un crocodile vivant", "crocodile", "un croco"], ["un bébé", "leur belle-mère", "un lingot d'or"], "Prix Ig Nobel 2017.", "ignobel"),
    ("science", "Un physicien a publié une étude pour savoir si les chats peuvent être à la fois solides et ...", "liquides", ["liquide"], ["gazeux", "élastiques", "invisibles"], "Prix Ig Nobel 2017. Il suffit de les mettre dans un vase.", "ignobel"),
    ("science", "Pour l'étudier, des scientifiques ont fait respirer de l'hélium à ...", "un alligator", ["une alligator", "un crocodile", "alligator", "un croco"], ["un coq", "un ténor d'opéra", "un lion"], "Prix Ig Nobel 2020. Son cri change de hauteur, comme nous.", "ignobel"),
    ("science", "Des chercheurs ont mesuré une activité cérébrale chez un saumon qui avait un petit défaut : il était ...", "mort", ["décédé", "déjà mort"], ["en plastique", "amoureux", "fumé"], "Prix Ig Nobel 2012 : une leçon sur les statistiques mal faites.", "ignobel"),
    ("science", "Des chercheurs ont séparé en laboratoire, dans une course, des vers sobres et des vers ...", "ivres", ["bourrés", "saouls", "alcoolisés", "soûls", "ivre"], ["dépressifs", "mariés", "gauchers"], "Prix Ig Nobel 2024.", "ignobel"),
    ("science", "Pour éloigner les mouches des vaches, des chercheurs ont essayé de les ...", "peindre en zèbre", ["déguiser en zèbre", "peindre avec des rayures", "rayer comme des zèbres", "peindre comme des zèbres"], ["parfumer à la lavande", "raser entièrement", "habiller en rouge"], "Prix Ig Nobel 2025.", "ignobel"),
    ("science", "Une étude suggère qu'on repère un narcissique en regardant ...", "ses sourcils", ["sourcils", "les sourcils"], ["ses chaussures", "ses oreilles", "son fond d'écran"], "Prix Ig Nobel 2020.", "ignobel"),
    ("science", "Des chercheurs ont testé l'idée que la barbe servirait à mieux encaisser ...", "les coups de poing", ["des coups de poing", "coups de poing", "les coups", "un coup de poing", "les claques"], ["le froid", "les baisers", "les mauvaises nouvelles"], "Prix Ig Nobel 2021.", "ignobel"),
    ("science", "Un inventeur a breveté un réveil qui oblige à se lever parce qu'il ...", "s'enfuit et se cache", ["s'enfuit", "se cache", "roule", "se sauve", "part se cacher"], ["insulte le dormeur", "vide un verre d'eau", "appelle ta mère"], "Prix Ig Nobel 2005.", "ignobel"),
    ("science", "Des psychologues japonais ont appris à des pigeons à distinguer Picasso de ...", "Monet", ["Claude Monet"], ["Mickey", "Dalí", "leur dresseur"], "Prix Ig Nobel 1995.", "betes"),
    ("science", "Selon une étude mathématique, une entreprise marche mieux si on choisit qui est promu ...", "au hasard", ["hasard", "par tirage au sort", "au tirage au sort", "en tirant au sort"], ["à la taille", "au baby-foot", "par ordre alphabétique"], "Prix Ig Nobel 2010.", "ignobel"),
    ("science", "Pour réduire les déchets de cuisine, des chercheurs ont utilisé des bactéries trouvées dans ...", "des crottes de panda", ["le caca de panda", "les crottes de panda", "les excréments de panda", "la bouse de panda", "du caca de panda"], ["des chaussures de sport", "un vieux camembert", "la barbe d'un marin"], "Prix Ig Nobel 2009 : 90 % de déchets en moins.", "ignobel"),
    ("science", "Pour lutter contre les voitures mal garées, le maire de Vilnius a ...", "roulé dessus en blindé", ["roulé dessus avec un tank", "roulé dessus en char", "écrasé avec un tank", "utilisé un tank", "roulé dessus"], ["planté des arbres dedans", "volé leurs roues", "peint les voitures en rose"], "Prix Ig Nobel de la paix 2011.", "ignobel"),
    ("science", "Une étude affirme qu'un expert en vin repère à l'odeur la présence dans son verre ...", "d'une mouche", ["une mouche", "mouche", "d'une seule mouche"], ["d'un cheveu", "d'un glaçon", "d'une larme"], "Prix Ig Nobel 2018. Une seule suffit.", "ignobel"),
    ("science", "Pendant 35 ans, un médecin a mesuré et noté la croissance ...", "de son ongle", ["d'un ongle", "de ses ongles", "d'un de ses ongles", "son ongle", "ongle"], ["de son chat", "de sa moustache", "de sa pile de linge"], "Prix Ig Nobel 2025.", "ignobel"),
    ("science", "Pour économiser, la marine britannique a ordonné à ses marins, au lieu de tirer au canon, de ...", "crier « Bang ! »", ["crier bang", "crier boum", "crier pan", "faire bang", "faire boum avec la bouche", "crier"], ["lancer des patates", "taper sur des casseroles", "éclater des ballons"], "Prix Ig Nobel de la paix 2000.", "ignobel"),
    ("science", "Des chercheurs ont étudié le comportement de cafards, vivants ou morts, une fois ...", "aimantés", ["magnétisés", "aimanté", "magnétisé"], ["amoureux", "peints en vert", "congelés"], "Prix Ig Nobel 2019. Les morts et les vivants ne réagissent pas pareil.", "ignobel"),

    # ----------------------------------------------------------- Au comptoir
    ("bar", "En allemand, avoir la gueule de bois, c'est avoir ...", "un matou", ["un chat", "un gros chat", "chat", "un chat mâle"], ["une enclume", "un hérisson", "la tête carrée"], "« Einen Kater haben ». Miaou.", "gueule_de_bois"),
    ("bar", "En danois, le mot pour la gueule de bois évoque des ouvriers dans la tête : des ...", "charpentiers", ["charpentier", "menuisiers"], ["plombiers", "boulangers", "électriciens"], "« Tømmermænd » : ils tapent toute la matinée.", "gueule_de_bois"),
    ("bar", "En Suède, la gueule de bois porte le nom d'un métier bruyant : ...", "chaudronnier", ["forgeron", "le chaudronnier", "forgeron de cuivre", "un chaudronnier"], ["crieur public", "sonneur de cloches", "bûcheron"], "« Kopparslagare », celui qui martèle le cuivre.", "gueule_de_bois"),
    ("bar", "Au Mexique, quand on a la gueule de bois, on dit qu'on est ...", "cru", ["crudo", "tout cru"], ["bouilli", "en travaux", "un cactus"], "« Estar crudo ». Il ne manque que le citron.", "gueule_de_bois"),
    ("bar", "En Colombie, le mot pour dire gueule de bois désigne aussi ...", "un goyavier", ["une goyave", "la goyave", "goyave", "goyavier"], ["un lama", "un volcan", "un hamac"], "« Guayabo ».", "gueule_de_bois"),
    ("bar", "Au Vietnam, une expression pour la gueule de bois veut dire qu'on est ...", "construit de travers", ["bâti de travers", "de travers", "monté de travers", "mal construit"], ["tombé du buffle", "plein de riz", "assis à l'envers"], "On connaît.", "gueule_de_bois"),
    ("bar", "En Espagne, le mot pour la gueule de bois désigne aussi le mouvement ...", "du ressac", ["de la mer", "des vagues", "ressac", "de la marée", "le ressac"], ["du flamenco", "d'une balançoire", "du taureau"], "« La resaca ». La vague revient toujours.", "gueule_de_bois"),
    ("bar", "Une brasserie de l'Oregon a fait une bière avec une levure trouvée dans ...", "la barbe du brasseur", ["une barbe", "la barbe du patron", "la barbe", "barbe", "de la barbe"], ["une vieille basket", "le nombril du patron", "un piano"], "La « Beard Beer » de Rogue.", "bieres"),
    ("bar", "Au Japon, la bière « Un, Kono Kuro » est faite avec du café passé par ...", "un éléphant", ["l'estomac d'un éléphant", "le ventre d'un éléphant", "les intestins d'un éléphant", "éléphant", "des crottes d'éléphant"], ["une chaussette de sumo", "un volcan", "un temple"], "Les grains sont avalés, puis récupérés.", "bieres2"),
    ("bar", "Aux États-Unis, l'ingrédient secret de la bière « Rocky Mountain Oyster Stout », c'est ...", "des testicules de taureau", ["testicules de taureau", "des couilles de taureau", "couilles de taureau", "des testicules", "testicules"], ["des huîtres fumées", "du goudron", "du bacon d'ours"], "« Huître des montagnes » est un surnom très pudique.", "bieres"),
    ("bar", "En Islande, une brasserie a sorti une bière à base de ...", "viande de baleine", ["baleine", "la baleine", "viande de baleine séchée"], ["neige éternelle", "lave froide", "laine de mouton"], "La bière du plein hiver.", "bieres2"),
    ("bar", "Pour une bière nommée « Big Ass Money », un brasseur a mis dans la cuve des pizzas surgelées et ...", "des billets de banque", ["des billets", "de l'argent", "des couronnes norvégiennes", "billets", "de la monnaie", "des pièces"], ["une cravate", "des tickets de loto", "un portefeuille en cuir"], "Des couronnes norvégiennes, pour être précis.", "bieres"),
    ("bar", "À Philadelphie, la bière « Walker », hommage à une série de zombies, contient ...", "de la cervelle de chèvre", ["cervelle de chèvre", "de la cervelle", "cervelle", "des cerveaux", "cerveau de chèvre"], ["du faux sang", "des ongles en sucre", "de la terre de cimetière"], "Rôtie, quand même.", "bieres"),
    ("bar", "Une brasserie du New Jersey a brassé une bière avec des ...", "palourdes", ["palourde", "coquillages", "des palourdes"], ["bonbons à la menthe", "chaussons de danse", "algues fluo"], "Elle s'appelait « Digger ».", "bieres"),
    ("bar", "Un « tégestophile » collectionne ...", "les objets sur la bière", ["les sous-bocks", "des objets de bière", "les objets de bière", "les bières", "la bière", "des sous-bocks"], ["les tickets de caisse", "les tatouages ratés", "les parapluies cassés"], "Il y en a un dans chaque bande.", "collections"),
    ("bar", "En anglais, le mot rare « barm » désigne, sur une bière, ...", "la mousse", ["mousse", "de la mousse", "le col", "l'écume"], ["le prix", "l'étiquette décollée", "la dernière gorgée"], "Et donc la moustache du premier qui boit.", "noms"),
    ("bar", "En Finlande, la fête Kaljakellunta consiste à boire de la bière en ...", "descendant une rivière en bouée", ["descendant une rivière", "flottant sur une rivière", "bateau gonflable", "bouée", "flottant", "descendant la rivière en bouée"], ["courant tout nu dans la neige", "chantant du tango", "dormant dans un sauna"], "Des milliers de gens, et personne n'organise.", "festivals"),
    ("bar", "En Finlande, au championnat du monde de porter de femme, le prix aligné sur le poids de la femme est de ...", "la bière", ["bière", "de la bière", "son poids en bière"], ["la viande de renne", "la monnaie", "la choucroute"], "La version nord-américaine y ajoute cinq fois son poids en argent.", "concours"),
    ("bar", "Bruce Masters détient un record du monde : il a visité 46 495 ...", "pubs", ["bars", "pub", "bar", "bistrots"], ["toilettes publiques", "ronds-points", "églises"], "Depuis 1960. Respect.", "records_table"),
    ("bar", "Le petit panier en fil de fer qui retient le bouchon de champagne s'appelle ...", "le muselet", ["muselet", "un muselet"], ["la collerette", "le bridon", "la cagoulette"], "Comme une muselière.", "noms"),

    # ----------------------------------------------------------- Droles de mots
    ("mots", "En polonais, pour dire « ce n'est pas mon problème », on dit « pas mon cirque, pas mes ... »", "singes", ["singe", "mes singes"], ["clowns", "éléphants", "acrobates"], "À ressortir au bureau.", "expressions2"),
    ("mots", "En allemand, quelqu'un qui ne voit pas l'évidence a, sur les yeux, des ...", "tomates", ["des tomates", "tomate"], ["saucisses", "escalopes", "volets"], "« Tomaten auf den Augen haben ».", "expressions"),
    ("mots", "En suédois, pour dire « pas de panique », on dit « il n'y a pas de vache sur ... »", "la glace", ["glace", "le lac gelé", "la banquise"], ["le toit", "la route", "le canapé"], "« Det är ingen ko på isen ».", "expressions"),
    ("mots", "En suédois, quelqu'un qui réussit sans effort est arrivé en glissant sur ...", "un sandwich aux crevettes", ["un sandwich", "un sandwich à la crevette", "sandwich aux crevettes", "une tartine aux crevettes"], ["une peau de renne", "un tapis volant", "une savonnette"], "« Glida in på en räkmacka ».", "expressions"),
    ("mots", "En letton, raconter des mensonges se dit « souffler des petits ... »", "canards", ["canard", "canetons"], ["nuages", "trains", "pets"], "« Pūst pīlītes ». Le verbe officiel de ce jeu.", "expressions"),
    ("mots", "En portugais, payer pour la faute d'un autre se dit « payer le ... »", "canard", ["canards"], ["curé", "poulpe", "coiffeur"], "« Pagar o pato ».", "expressions"),
    ("mots", "En finnois, pour dire « je vais te montrer comment on fait », on montre par où ...", "la poule fait pipi", ["pisse la poule", "la poule pisse", "le poulet fait pipi", "le poulet pisse", "urine la poule", "la poule urine"], ["le renne s'est enfui", "le soleil se couche", "l'ours est entré"], "Un vrai cours d'anatomie.", "expressions2"),
    ("mots", "En croate, on dit à quelqu'un qui chante faux qu'un éléphant lui a ... dans l'oreille", "pété", ["peté", "fait un pet", "lâché un pet"], ["barri", "éternué", "chuchoté"], "En polonais, il lui a seulement marché dessus.", "expressions2"),
    ("mots", "En hongrois, quand tout va mal, on est au fond d'une mine de charbon, sous ...", "les fesses d'une grenouille", ["le cul d'une grenouille", "une grenouille", "le derrière d'une grenouille", "le cul de la grenouille"], ["la chaise du patron", "un piano à queue", "le chapeau du diable"], "C'est très bas.", "expressions2"),
    ("mots", "En thaï, pour dire « jamais de la vie », on dit « un après-midi, dans ta prochaine ... »", "vie", ["réincarnation", "existence"], ["baignoire", "belle-famille", "sieste"], "Dans l'après-midi, donc. Pas le matin.", "expressions"),
    ("mots", "En japonais, faire semblant d'être inoffensif se dit « porter sur la tête un ... »", "chat", ["chaton"], ["bol de riz", "poisson rouge", "abat-jour"], "« Neko o kaburu ».", "expressions"),
    ("mots", "En norvégien, « il y a anguille sous roche » se dit « il y a des ... dans la tourbière »", "hiboux", ["hibou", "chouettes"], ["trolls", "chaussettes", "belles-mères"], "« Det er ugler i mosen ».", "expressions3"),
    ("mots", "En islandais, « j'ai eu une idée » se dit « j'ai eu dans la tête une ... »", "mouche", ["mouches"], ["ampoule", "avalanche", "chèvre"], "On espère qu'elle ressort.", "expressions2"),
    ("mots", "En finnois, une expression pour dire qu'on se sent mourir est « lancer dans le coin sa ... »", "cuillère", ["cuiller", "petite cuillère"], ["chaussette", "perruque", "poêle"], "Chez nous, on la pose sur la table.", "expressions2"),
    ("mots", "En serbe, quelqu'un qui n'est au courant de rien est tombé de ...", "Mars", ["la planète Mars"], ["son poney", "la dernière neige", "la soupe"], "Chez nous, c'est la Lune ou les nues.", "expressions2"),
    ("mots", "« Nidoreux » se dit de quelque chose qui sent ...", "l'œuf pourri", ["œuf pourri", "les œufs pourris", "l'oeuf pourri", "le brûlé", "le pourri"], ["le linge propre", "le vieux livre", "la noisette"], "À placer dans l'ascenseur.", "mots_rares"),
    ("mots", "Un « gougnafier », c'est ...", "un bon à rien", ["bon à rien", "un incapable", "un mauvais ouvrier", "un nul", "un goujat"], ["un vendeur de gaufres", "un chapeau de paysan", "un petit canapé"], "Le mot préféré des beaux-pères.", "mots_rares"),
    ("mots", "Une querelle « picrocholine » est une dispute ...", "pour un motif ridicule", ["ridicule", "pour rien", "pour une bêtise", "insignifiante", "sans importance"], ["entre deux ex", "à coups de cornichons", "qui dure toute la nuit"], "Le mot vient de Picrochole, un roi de Rabelais.", "mots_rares"),
    ("mots", "« Embabouiner » quelqu'un, c'est ...", "le flatter pour obtenir quelque chose", ["le flatter", "le séduire", "l'embobiner", "le séduire par des flatteries", "l'amadouer"], ["le coiffer n'importe comment", "l'enfermer dans un placard", "lui voler ses bananes"], "Tu es très en forme ce soir, au fait.", "mots_droles"),
    ("mots", "« Emberlucoquer », vieux verbe français, au sens de « s'emberlucoquer », c'est ...", "s'entêter dans une idée", ["s'entêter", "s'obstiner", "se mettre une idée en tête"], ["se perdre dans un œuf", "s'habiller trop chaud", "s'endormir à table"], "On connaît tous quelqu'un.", "mots_droles"),
    ("mots", "Un « nyctalope », c'est quelqu'un qui ...", "voit dans le noir", ["voit la nuit", "voit dans l'obscurité", "voit bien la nuit", "voit dans la nuit"], ["collectionne les antilopes", "ronfle en dormant", "mange la nuit"], "Et ce n'est pas une insulte.", "mots_droles"),
    ("mots", "Le nom savant du signe « & » est ...", "l'esperluette", ["esperluette", "une esperluette", "le et commercial", "et commercial", "perluette"], ["le tortillon", "la bouclette", "l'entrelacet"], "On dit aussi « et commercial ».", "mots_droles"),
    ("mots", "Un « copocléphile » collectionne ...", "les porte-clés", ["des porte-clés", "porte-clés", "porte-clefs", "les porte-clefs", "les clés"], ["les photos de flics", "les bouchons d'évier", "les moustaches"], "Demande à ta grand-mère, elle en est une.", "collections"),
    ("mots", "Un « pissadouphiliste » collectionne ...", "les pots de chambre", ["des pots de chambre", "pots de chambre", "les urinoirs", "les pots de chambres"], ["les pistolets à eau", "les pissenlits séchés", "les robinets"], "On avait un petit indice dans le mot.", "collections"),
    ("mots", "Un « nanomane » collectionne ...", "les nains de jardin", ["des nains de jardin", "nains de jardin", "les nains"], ["les puces électroniques", "les grains de sable", "les poupées russes"], "Il ne dort jamais vraiment seul.", "collections"),
    ("mots", "Un « dentiscalpiste » collectionne ...", "les cure-dents", ["des cure-dents", "cure-dents", "les cure-dent"], ["les dents de lait", "les fausses dents", "les brosses à dents"], "Neufs, on espère.", "collections"),
    ("mots", "La « géphyrophobie », c'est la peur de ...", "traverser les ponts", ["ponts", "les ponts", "passer sur un pont", "franchir un pont", "traverser un pont", "franchir les ponts"], ["la gelée anglaise", "le vent", "la girafe"], "Pas pratique pour aller à l'île de Ré.", "phobies"),
    ("mots", "La « ptéronophobie », c'est la peur des ...", "plumes", ["plume"], ["dinosaures", "avions", "éternuements"], "Rien à voir avec les ptérodactyles.", "phobies"),
    ("mots", "La « phobophobie », c'est la peur ...", "d'avoir peur", ["de la peur", "la peur", "avoir peur", "des phobies"], ["des phoques", "des films de peur", "des photos"], "Un cercle très vicieux.", "phobies"),
    ("mots", "L'« arachibutyrophobie » est la peur d'avoir, collé au palais, ...", "du beurre de cacahuète", ["beurre de cacahuète", "du beurre de cacahuètes", "le beurre de cacahuète", "de la cacahuète"], ["une araignée", "un chewing-gum", "une hostie"], "Des araignées ? Non, « arachide ».", "noms"),
    ("mots", "La « rhinotillexomanie », c'est la manie de ...", "se curer le nez", ["se mettre les doigts dans le nez", "mettre ses doigts dans le nez", "se gratter le nez", "mettre les doigts dans son nez"], ["imiter les rhinocéros", "renifler les gens", "collectionner les cornes"], "On t'a vu au feu rouge.", "noms"),
    ("mots", "« Kummerspeck », littéralement « lard de chagrin » en allemand, désigne ...", "les kilos pris quand on est triste", ["les kilos pris par tristesse", "les kilos en trop", "la prise de poids", "le poids pris en étant triste", "les kilos"], ["une choucroute de deuil", "une larme de cochon", "un ex collant"], "Rupture, canapé, glace vanille.", "noms"),
    ("mots", "Les habitants de la commune de Poil, dans la Nièvre, s'appellent les ...", "Pixtiens", ["Pixtien"], ["Poilus", "Poilants", "Barbichus"], "Oui, on est déçus aussi.", "gentiles"),
    ("mots", "Les habitants de Villechien, en Normandie, s'appellent les ...", "Toutouvillais", ["Toutouvillois", "Toutouvillai"], ["Chienvillois", "Canichons", "Médorais"], "Et c'est vrai.", "gentiles"),
    ("mots", "Dans la Somme, le village qui s'appelle simplement Y a pour habitants les ...", "Ypsiloniens", ["Ypsilonien", "Upsiloniens"], ["Ygrecs", "Yquois", "Yéyés"], "Au Scrabble, le village ne vaut pas grand-chose.", "gentiles"),

    # ----------------------------------------------------------- Records et concours
    ("monde", "En Angleterre, à Cooper's Hill, des gens dévalent une colline en se cassant la figure pour attraper ...", "un fromage", ["une meule de fromage", "fromage", "un rouleau de fromage"], ["une mariée", "un cochon huilé", "un tonneau de cidre"], "La meule peut dépasser les 110 km/h.", "festivals"),
    ("monde", "En Finlande, il existe un championnat du monde de lancer de ...", "téléphone portable", ["téléphone", "téléphones", "portable", "téléphones portables", "smartphone"], ["belle-mère", "télécommande", "raquette de neige"], "Il a lieu à Savonlinna.", "championnats"),
    ("monde", "Au pays de Galles, on fait la course au tuba et avec des palmes dans ...", "un marécage", ["une tourbière", "la boue", "un fossé de boue", "un marais", "de la boue"], ["une piscine de bière", "un lavomatic", "une église inondée"], "Le championnat du monde de « bog snorkelling ».", "championnats"),
    ("monde", "Aux États-Unis, il existe un championnat du monde de cuisine dont la viande doit être à 80 % ...", "de l'écureuil", ["écureuil", "d'écureuil", "l'écureuil"], ["du raton laveur", "de l'alligator", "du pigeon"], "En Arkansas. Il reste 20 % d'espoir.", "championnats"),
    ("monde", "Au championnat du monde d'« extreme ironing », en montagne ou sous l'eau, il faut ...", "repasser du linge", ["repasser", "repasser une chemise", "repasser ses chemises", "faire du repassage", "faire son repassage"], ["cuire un œuf", "jouer du piano", "se maquiller"], "Le premier championnat a eu lieu à Munich, en 2002.", "concours2"),
    ("monde", "Le « chessboxing » est un sport qui alterne des rounds de boxe et ...", "d'échecs", ["échecs", "les échecs", "une partie d'échecs", "des échecs", "de jeu d'échecs"], ["de tricot", "de dégustation", "de karaoké"], "On gagne par K.-O. ou par échec et mat.", "concours2"),
    ("monde", "En Angleterre, le championnat du monde de « gurning » récompense ...", "la meilleure grimace", ["la grimace la plus moche", "les grimaces", "la grimace", "la plus belle grimace", "la pire grimace", "une grimace"], ["le plus gros mensonge", "le rot le plus long", "la plus vieille pantoufle"], "On passe la tête dans un collier de cheval.", "championnats"),
    ("monde", "En Italie, dans un village fantôme, des adultes disputent un championnat du monde de ...", "cache-cache", ["cache cache"], ["chat perché", "sieste", "pierre-feuille-ciseaux"], "Dix minutes pour rejoindre un matelas sans se faire voir.", "championnats"),
    ("monde", "En Angleterre, il existe un championnat du monde de bras de fer avec ...", "les orteils", ["les pieds", "les doigts de pied", "le gros orteil", "orteils", "les gros orteils"], ["les oreilles", "la langue", "les sourcils"], "Le « toe wrestling ».", "concours"),
    ("monde", "En Thaïlande, à Lopburi, un énorme buffet de fruits est servi chaque année à ...", "des singes", ["singes", "aux singes", "les singes"], ["des fantômes", "des éléphants à la retraite", "des touristes nus"], "Deux tonnes de fruits et légumes.", "festivals"),
    ("monde", "Au Mexique, la nuit du 23 décembre, à Oaxaca, on sculpte des ...", "radis", ["radis géants", "des radis"], ["savons", "saucissons", "piments"], "La « Noche de Rábanos ».", "festivals"),
    ("monde", "Au Canada, dans le Yukon, des gens participent à un concours de cheveux ...", "gelés", ["congelés", "glacés", "gelé"], ["de grand-mère", "en spaghetti", "volés"], "On trempe la tête dans une source chaude, et le froid fait le reste.", "festivals"),
    ("monde", "En Espagne, lors de la fête d'El Colacho, des hommes déguisés en diables sautent par-dessus ...", "des bébés", ["bébés", "des nourrissons", "les bébés"], ["des taureaux", "des belles-mères", "des paellas"], "Les bébés sont allongés sur des matelas.", "festivals"),
    ("monde", "En Turquie, un musée expose environ 16 000 ...", "mèches de cheveux", ["cheveux", "mèches de cheveu", "mèche de cheveux"], ["cuillères à café", "fausses moustaches", "chaussettes seules"], "Celles de visiteuses du monde entier, dans une grotte.", "musees"),
    ("monde", "En Islande, un musée de Reykjavik est entièrement consacré aux ...", "pénis", ["phallus", "zizis", "bites", "pénis d'animaux", "sexes"], ["trolls domestiques", "sièges de toilettes", "bonnets de laine"], "Surtout ceux de mammifères, dans des bocaux.", "musees"),
    ("monde", "À Zagreb, en Croatie, un musée expose des objets laissés par ...", "des ruptures amoureuses", ["des ex", "des couples séparés", "ruptures", "les ruptures", "des relations brisées", "des gens qui ont rompu"], ["des extraterrestres", "des cambrioleurs", "des passagers de bus"], "Le musée des Relations brisées.", "musees"),
    ("monde", "À Southport, en Angleterre, on peut visiter un musée de ...", "la tondeuse à gazon", ["tondeuse à gazon", "la tondeuse", "tondeuses", "tondeuses à gazon"], ["la file d'attente", "la chaussette", "la pluie"], "Dont une ayant appartenu au futur roi Charles.", "musees2"),
    ("monde", "À New Delhi, en Inde, un musée raconte l'histoire ...", "des toilettes", ["toilettes", "les toilettes", "des WC", "des chiottes"], ["du klaxon", "du curry", "de la moustache"], "De la latrine à la cuvette de luxe.", "musees"),
    ("monde", "Kevin Shelley détient un record : 46 ... cassés avec la tête en une minute", "abattants de toilettes", ["sièges de toilettes", "lunettes de toilettes", "cuvettes de WC", "sièges de WC", "lunettes de WC", "abattants de WC"], ["œufs d'autruche", "nains de jardin", "ordinateurs portables"], "En bois, pour les curieux.", "records"),
    ("monde", "En Californie, Zac détient le record de canettes ouvertes en une minute. Zac est ...", "un perroquet", ["perroquet", "un ara", "un oiseau"], ["un dentiste", "un bébé", "un homme sans bras"], "35 canettes, avec le bec.", "records"),
    ("monde", "Le Français Michel Lotito, « Monsieur Mangetout », est connu pour avoir mangé chaque jour ...", "du métal", ["métal", "du fer", "900 g de métal", "de la ferraille", "des métaux"], ["du savon", "de la craie", "un journal entier"], "900 grammes par jour, d'après le Guinness.", "records_table"),
    ("monde", "En 2010, un homme a rallié Londres à Manchester dans une voiture qui roulait ...", "au café", ["café", "avec du café", "grâce au café"], ["à l'huile de frites", "à la bière", "au jus de citron"], "Des centaines de kilomètres sans dormir au volant.", "records_table"),
    ("monde", "Au rassemblement de Guisachan, en Écosse, se retrouvent des centaines de ...", "golden retrievers", ["chiens", "golden retriever", "goldens", "labradors"], ["roux", "joueurs de cornemuse", "sosies de James Bond"], "La race y est née.", "festivals"),
    ("monde", "En Grèce, à Pâques, sur l'île de Chios, deux églises se battent à coups de ...", "fusées", ["feux d'artifice", "roquettes", "fusées artisanales", "pétards"], ["poissons", "œufs durs", "chansons"], "Des fusées faites maison, évidemment.", "festivals"),

    # ----------------------------------------------------------- Films et marques
    ("ecran", "Au Québec, le film « Pulp Fiction » s'appelle ...", "Fiction pulpeuse", ["la fiction pulpeuse"], ["Histoire de jus", "Bagarres et burgers", "Roman charnu"], "Avec ou sans pulpe ?", "quebec"),
    ("ecran", "Au Québec, le film « Fast & Furious » s'appelle ...", "Rapides et dangereux", ["rapide et dangereux"], ["Vite et fâchés", "Chars en colère", "Pressés et pas contents"], "Et il y en a eu toute une série.", "quebec"),
    ("ecran", "Au Québec, le film « Grease » s'appelle ...", "Brillantine", ["la brillantine"], ["Graisse", "Cheveux gras", "Gomina"], "Travolta, lui, n'a pas changé.", "quebec"),
    ("ecran", "Au Québec, le film « Scary Movie » s'appelle ...", "Film de peur", ["un film de peur"], ["Cinéma qui fout la trouille", "Peur bleue", "Film à bouh"], "Au moins, c'est clair.", "quebec"),
    ("ecran", "Au Québec, le film « Dirty Dancing » s'appelle ...", "Danse lascive", ["danses lascives", "la danse lascive"], ["Danse sale", "Valse cochonne", "Le Slow interdit"], "On ne laisse pas Bébé dans un coin.", "quebec"),
    ("ecran", "Au Québec, le film « Chicken Run » s'appelle ...", "Poulets en fuite", ["poulet en fuite", "des poulets en fuite"], ["Sauve qui poule", "La Grande Évasion des œufs", "Cours, poulette"], "Mission accomplie.", "quebec"),
    ("ecran", "Au Québec, le film « Trainspotting » s'appelle ...", "Ferrovipathes", ["ferrovipathe", "les ferrovipathes"], ["Regarde le train", "Les Cheminots perdus", "Terminus toilettes"], "Un ferrovipathe est un fou de trains.", "quebec"),
    ("ecran", "Au Québec, le film « Con Air » s'appelle ...", "Air bagnards", ["air bagnard"], ["Vol de voyous", "Les Cons de l'air", "Taule en plein ciel"], "Décollage immédiat.", "quebec"),
    ("ecran", "Au Québec, le film « Very Bad Trip » s'appelle ...", "Lendemain de veille", ["le lendemain de veille", "lendemains de veille"], ["Gros mal de bloc", "Méchante brosse", "Où est le marié ?"], "Là-bas, c'est le nom de la gueule de bois.", "quebec2"),
    ("ecran", "Au Québec, le film « Moi, moche et méchant » s'appelle ...", "Détestable moi", ["moi détestable"], ["Le Gros Pas fin", "Vilain bonhomme", "Laid pis malin"], "Une traduction mot à mot de « Despicable Me ».", "quebec2"),
    ("ecran", "Au Québec, le film « Get Shorty » s'appelle ...", "C'est le petit qu'il nous faut", ["le petit qu'il nous faut"], ["Attrape le nabot", "Court toujours", "Le Shérif en short"], "Travolta, encore lui.", "quebec"),
    ("ecran", "Au Québec, le film « Mary à tout prix » s'appelle « Marie a un ... »", "je-ne-sais-quoi", ["je ne sais quoi"], ["gros problème", "drôle de gel", "chum de trop"], "Un titre avec un petit quelque chose.", "quebec"),
    ("ecran", "Avant de s'appeler Google, le moteur de recherche s'appelait ...", "BackRub", ["back rub", "massage du dos"], ["FindIt", "Bibliotron", "AskLarry"], "En anglais : « massage du dos ».", "entreprises"),
    ("ecran", "Avant de s'appeler Pepsi, la boisson s'appelait ...", "Brad's Drink", ["la boisson de Brad", "brads drink", "brad drink"], ["Fizzy Bob", "Doctor Bubble", "Coca-Pola"], "Du nom de son inventeur, Caleb Bradham.", "entreprises"),
    ("ecran", "Avant de s'appeler Nike, la marque s'appelait Blue Ribbon ...", "Sports", ["sport"], ["Socks", "Runners", "Chickens"], "« Ruban bleu », comme les premiers prix.", "entreprises"),
    ("ecran", "Avant de s'appeler eBay, le site s'appelait ...", "AuctionWeb", ["auction web"], ["Grenier.com", "SellMyJunk", "BidBid"], "Traduction : « web des enchères ».", "entreprises"),
    ("ecran", "Avant de s'appeler Yahoo, le site s'appelait « Le guide du web de ... »", "Jerry", ["Jerry's"], ["Grand-mère", "Bill", "tonton Sam"], "Jerry Yang, l'un des deux fondateurs.", "entreprises"),
    ("ecran", "Une espèce de crevette au claquement assourdissant porte le nom d'un groupe : ...", "Pink Floyd", ["les Pink Floyd"], ["Metallica", "Les Beatles", "AC/DC"], "« Synalpheus pinkfloydi », avec une pince toute rose.", "insolite_sciences"),
    ("ecran", "Des biologistes ont donné à un champignon le nom d'un héros de dessin animé : ...", "Bob l'éponge", ["bob l'eponge carrée", "bob éponge", "spongebob"], ["Mario", "Un Schtroumpf", "Bugs Bunny"], "« Spongiforma squarepantsii ».", "insolite_sciences"),
    ("ecran", "Une protéine de l'œil a reçu un nom inspiré de ...", "Pikachu", ["un pokémon", "pokémon"], ["Dark Vador", "Sauron", "Sonic"], "La « pikachurine ».", "insolite_sciences"),
]


# =============================================================
# COMPARER DEUX REPONSES
# =============================================================
_VIDES = {"le", "la", "les", "l", "un", "une", "des", "du", "de", "d", "au", "aux", "a", "en", "c", "est", "ce", "sont",
          "son", "sa", "ses", "avec", "par", "dans", "the", "et"}


def simplifier(texte):
    """« Des Émeus ! » -> « emeu » : sans accent, ponctuation, petits mots ni pluriel."""
    t = texte.lower().replace("œ", "oe").replace("æ", "ae")
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
    mots = re.sub(r"[^a-z0-9]+", " ", t).split()
    utiles = [m for m in mots if m not in _VIDES] or mots
    return " ".join(m[:-1] if len(m) > 3 and m[-1] in "sx" else m for m in utiles)


def _distance(a, b, limite):
    """Nombre de fautes de frappe entre a et b (limite + 1 si davantage)."""
    if abs(len(a) - len(b)) > limite:
        return limite + 1
    ligne = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        avant, ligne[0] = ligne[0], i
        for j, y in enumerate(b, 1):
            avant, ligne[j] = ligne[j], min(ligne[j] + 1, ligne[j - 1] + 1, avant + (x != y))
    return ligne[-1]


def pareil(a, b):
    """La meme reponse, a une faute de frappe pres (deux pour une longue) ?"""
    a, b = simplifier(a), simplifier(b)
    if not a or not b:
        return False
    if a == b:
        return True
    # Des nombres ne se confondent jamais, ni les mots courts (« chat » n est pas « char »).
    if re.search(r"\d", a + b) or min(len(a), len(b)) < 6:
        return False
    limite = 2 if min(len(a), len(b)) >= 12 else 1
    return _distance(a, b, limite) <= limite


def est_vraie(question, texte):
    return any(pareil(texte, v) for v in (question[2], *question[3]))


def cle(question):
    """Ce qui reconnait une question d une partie a l autre."""
    return question[1]


def questions(categories):
    return [q for q in QUESTIONS if q[0] in categories]
