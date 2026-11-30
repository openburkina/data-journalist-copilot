#sert a deposer les fichiers de depart dans le depot, on peut le relancer sans danger
from app.bdd.depot import enregistrer_fichier

FICHIER = "data/SEGUERIM_2895.xlsx"
SOURCE = "DGCMEF" # qui publie le Quotidien des marches publics

# nom du dataset dans le depot : nom de la feuille dans l'Excel
DATASETS = {
    "Marches attribues": "RESULTAT",
    "Soumissionnaires": "Soumissionaire",
    "Appels d'offres": "Appels dofffre",
}

if __name__ == "__main__":
    for nom_dataset, feuille in DATASETS.items():
        resultat = enregistrer_fichier(FICHIER, SOURCE, nom_dataset, periode="2020", feuille=feuille)
        print(nom_dataset, "->", resultat)
