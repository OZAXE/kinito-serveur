"""
Mots du Mime du comptoir. Un mot doit pouvoir se raconter, se resumer en UN
indice et se mimer : des gens, des objets et des gestes, rien d abstrait.
Pas de question sur une ville, ni sur une vraie personne.
"""

SOIREE = """
videur
barman
gueule de bois
tire-bouchon
shot de tequila
karaoké
boule à facettes
planche apéro
bière-pong
cul sec
trinquer
dernier verre
Uber qui n'arrive pas
file d'attente aux toilettes
selfie de groupe
DJ
champagne
chaussures qui collent
danser sur une table
kebab de 4 h du matin
perdre son téléphone
taxi
cacahuètes
baby-foot
fléchettes
billard
flipper
addition
pourboire
tireuse à bière
fût de bière
décapsuleur
paille
glaçon
cocktail
citron vert
verre cassé
vestiaire
tatouage raté
ex qui débarque
voisin qui râle
appeler la police
matelas gonflable
dormir dans la baignoire
chenille
slow
macarena
limbo
déguisement
confettis
cotillons
feu d'artifice
compte à rebours
embrasser sous le gui
bonnes résolutions
discours de mariage
enterrement de vie de garçon
strip-teaseur
jarretière
roulette russe
poker
tricher aux cartes
machine à sous
crêpe flambée
raclette
fondue
barbecue
merguez
chips
pizza froide
huître
escargot
saucisson
camembert qui pue
bouteille de rouge
bouchon coincé
mal aux cheveux
aspirine
éthylotest
eau pétillante
ouvre-boîte
"""

METIERS = """
pompier
chirurgien
dentiste
plombier
boulanger
coiffeur
magicien
clown
chef d'orchestre
boxeur
catcheur
sumo
arbitre
gardien de but
facteur
hôtesse de l'air
pilote d'avion
contrôleur de train
policier
cambrioleur
espion
pirate
chevalier
cow-boy
vampire
zombie
momie
sorcière
fantôme
astronaute
roi
président
avocat
juge
prof de sport
moniteur d'auto-école
stagiaire
patron
serveur débordé
cuisinier
boucher
jardinier
bûcheron
pêcheur
berger
mime
statue vivante
mannequin
photographe
peintre
sculpteur
rappeur
guitariste
batteur
violoniste
danseuse étoile
dompteur de lions
funambule
hypnotiseur
voyante
père Noël
lutin
bonhomme de neige
bébé
grand-mère
touriste
naturiste
influenceur
livreur de pizza
déménageur
éboueur
agent immobilier
égyptologue
ninja
samouraï
gladiateur
homme des cavernes
"""

ACTIONS = """
éternuer
ronfler
bâiller
se brosser les dents
se raser
se maquiller
prendre une douche froide
se couper les ongles
passer l'aspirateur
faire la vaisselle
repasser une chemise
changer une ampoule
changer une couche
monter un meuble en kit
planter un clou
scier une planche
peindre un plafond
tondre la pelouse
promener son chien
ramasser une crotte
traire une vache
monter à cheval
faire du ski
tomber à ski
surf
plongeon
nager le crawl
se noyer
ramer
pêcher à la ligne
escalade
saut en parachute
saut à l'élastique
haltères
faire des pompes
yoga
pétanque
bowling
golf
tennis
tir à l'arc
escrime
judo
corde à sauter
trampoline
patin à glace
vélo sans selle
trottinette
faire un créneau
crevaison
panne d'essence
faire du stop
rater son train
passer un portique d'aéroport
porter une valise trop lourde
plier une carte routière
passer un entretien d'embauche
dormir en réunion
photocopieuse en panne
télétravail en pyjama
demander une augmentation
applaudir
demande en mariage
gifle
chatouilles
bouder
pleurer devant un film
avoir le vertige
avoir envie de faire pipi
marcher sur un Lego
se cogner l'orteil
avaler de travers
manger trop épicé
manger des spaghettis
éplucher un oignon
casser un œuf
faire sauter une crêpe
souffler ses bougies
ouvrir un cadeau raté
bras de fer
se coincer dans une porte
marcher contre le vent
chasser un moustique
lancer un sort
"""

CHOSES = """
kangourou
girafe
éléphant
singe
gorille
crocodile
serpent
autruche
pingouin
flamant rose
hibou
coq
poule
canard
vache
cochon
mouton
taureau
licorne
dragon
dinosaure
requin
baleine
poulpe
crabe
méduse
tortue
grenouille
araignée
abeille
papillon
chauve-souris
koala
paresseux
hérisson
hamster
chat qui ignore son maître
caniche
loup-garou
ascenseur
escalator
porte tambour
machine à laver
grille-pain
micro-ondes
réveil
ventilateur
parapluie
échelle
brouette
tronçonneuse
marteau-piqueur
perceuse
extincteur
hélicoptère
sous-marin
montgolfière
grand huit
tapis roulant
balançoire
toboggan
hamac
canapé-lit
chaise longue
douche
toilettes sèches
papier toilette
brosse à dents électrique
sèche-cheveux
perruque
moustache
talons aiguilles
string
maillot de bain
nœud papillon
bretelles
cravate
lunettes de soleil
casque de moto
gants de boxe
menottes
clé perdue
code secret
mot de passe oublié
télécommande
manette de jeu
robot
aimant
yo-yo
bulles de savon
ballon de baudruche
marionnette
accordéon
harmonica
cornemuse
tambour
sapin de Noël
boule à neige
traîneau
luge
bataille de boules de neige
igloo
"""

THEMES = {"soiree": SOIREE, "metiers": METIERS, "actions": ACTIONS, "choses": CHOSES}
MM_MOTS = [m.strip() for t in THEMES.values() for m in t.strip().splitlines() if m.strip()]
