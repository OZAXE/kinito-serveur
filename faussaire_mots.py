"""
Mots du Faussaire. Un mot doit se dessiner a plusieurs, un trait chacun : une
chose qu on reconnait a sa forme. Rien d abstrait, aucune vraie personne.

Le Faussaire connait le theme : il doit rester assez de mots differents dans
chacun pour qu il ne puisse pas deviner (20 au moins). Pris, il choisit entre
des mots du MEME theme : pas de quasi-synonymes dans une liste.
"""
FA_THEMES = {
    "animal": "Un animal",
    "bar": "Au bar",
    "manger": "À manger",
    "objet": "Un objet de la maison",
    "lieu": "Un lieu ou un bâtiment",
    "transport": "Un moyen de transport",
    "personnage": "Un personnage ou un métier",
    "sport": "Sport et loisirs",
    "dehors": "Dans la nature",
}

FA_MOTS = {
    "animal": """
        Chat; Éléphant; Girafe; Escargot; Serpent; Poisson rouge; Pieuvre; Crabe; Tortue; Lapin; Canard; Hérisson;
        Papillon; Araignée; Requin; Baleine; Cochon; Mouton; Cheval; Crocodile; Kangourou; Pingouin; Hibou; Souris;
        Méduse; Chameau; Abeille; Flamant rose""",
    "bar": """
        Pinte de bière; Verre à vin; Bouteille de champagne; Tireuse à bière; Tire-bouchon; Décapsuleur; Fléchettes;
        Table de billard; Baby-foot; Tabouret; Cocktail avec un parasol; Shot de tequila; Boule à facettes; Micro;
        Flipper; Glaçons; Cendrier; Planche de charcuterie; Cacahuètes; Fût de bière; Paille; Platine de DJ;
        Addition; Jeu de cartes; Juke-box""",
    "manger": """
        Pizza; Hamburger; Croissant; Banane; Ananas; Fraise; Cerises; Glace en cornet; Sushi; Œuf au plat; Baguette;
        Carotte; Champignon; Fromage à trous; Gâteau d'anniversaire; Hot-dog; Frites; Citrouille; Sucette; Raclette;
        Poulet rôti; Crêpe; Raisin; Donut; Brochette; Pop-corn; Avocat""",
    "objet": """
        Parapluie; Lunettes; Ciseaux; Brosse à dents; Canapé; Lampe; Télévision; Aspirateur; Clé; Réveil; Échelle;
        Marteau; Bougie; Cafetière; Casserole; Balai; Toilettes; Baignoire; Lit; Machine à laver; Fer à repasser;
        Téléphone; Valise; Ampoule; Arrosoir; Miroir; Guitare; Poubelle""",
    "lieu": """
        Tour Eiffel; Château fort; Phare; Pyramide; Église; Igloo; Moulin; Prison; Camping; Piscine; Pont; Station-service;
        Fête foraine; Cimetière; Aéroport; Tour de Pise; Cabane dans un arbre; Usine; Stade; Cirque; Feu rouge; Garage;
        Ferme; Plage; Éolienne""",
    "transport": """
        Vélo; Voiture; Hélicoptère; Avion; Fusée; Train; Bateau à voile; Sous-marin; Trottinette; Moto; Tracteur;
        Montgolfière; Camion; Bus; Skateboard; Téléphérique; Ambulance; Barque; Poussette; Parachute; Traîneau;
        Soucoupe volante; Caravane; Tapis volant""",
    "personnage": """
        Père Noël; Pirate; Sorcière; Fantôme; Robot; Vampire; Clown; Roi; Cuisinier; Pompier; Astronaute; Cow-boy; Ninja;
        Sirène; Momie; Magicien; Chevalier; Plongeur; Ange; Diable; Danseuse; Médecin; Bonhomme de neige; Licorne;
        Extraterrestre; Dragon; Épouvantail""",
    "sport": """
        Panier de basket; Ballon de rugby; Raquette de tennis; Boxe; Ski; Surf; Plongeoir; Tir à l'arc; Golf; Bowling;
        Haltères; Trampoline; Toboggan; Balançoire; Cerf-volant; Pétanque; Pêche; Échecs; Podium; Patins à roulettes;
        Yo-yo; Saut à la perche; Escalade; Cage de foot; Corde à sauter""",
    "dehors": """
        Cactus; Palmier; Volcan; Arc-en-ciel; Soleil; Nuage de pluie; Montagne enneigée; Tournesol; Île déserte; Cascade;
        Feu de camp; Toile d'araignée; Lune; Étoile filante; Éclair; Sapin; Rose; Tornade; Nid; Vague; Trèfle; Flocon;
        Grotte; Tente; Coquillage; Feuille morte""",
}
FA_MOTS = {theme: [" ".join(m.split()) for m in mots.split(";")] for theme, mots in FA_MOTS.items()}
