# vérifie que la Transformation Spec a du sens pour le dataset choisi, avant de toucher à une seule cellule
from app.modele_spec import type_de_colonne
from app.validation.controle_spec import chercher_dataset


def valider_metier_transformation(demande, catalogue):
    # vient de l'extérieur : demande (la Transformation Spec en dict, forme déjà vérifiée par pydantic) et catalogue (les datasets lus dans la base)
    # détermine ici : la demande si tout a du sens, sinon une ValueError avec toutes les erreurs d'un coup

    dataset = chercher_dataset(catalogue, demande["dataset_id"]) # le dataset qui a cet id, None s'il n'existe pas
    if dataset is None:
        raise ValueError(f"dataset_id {demande['dataset_id']} n'existe pas dans le catalogue")

    # VÉRIFICATION DES OPÉRATIONS UNE PAR UNE (ex : "convertis les mois en jours, puis transforme la colonne en nombres")
    # dataset["colonnes"] : les noms des colonnes et leur type pandas, ex : {"Delai d'exécution (jours)": "object"}
    # types : notre note, le type de chaque colonne : "texte", "numerique" ou "date"
    # erreurs : la liste des problèmes trouvés

    # {nom: ... for nom, type_pandas in ....items()} (Python) : fabrique un dictionnaire à partir d'un autre, une paire à la fois
    # ex : {"Delai d'exécution (jours)": "object"} ----> {"Delai d'exécution (jours)": "texte"}
    types = {nom: type_de_colonne(type_pandas) for nom, type_pandas in dataset["colonnes"].items()}
    erreurs = []

    # enumerate (Python) : donne le numéro en même temps que l'élément ; start=1 pour compter à partir de 1
    for numero, operation in enumerate(demande["transformations"], start=1):
        colonne = operation["column"]
        if colonne not in types: # colonne inconnue : pas de type, on ne peut rien vérifier d'autre
            erreurs.append(f"opération {numero} : la colonne '{colonne}' n'existe pas. Colonnes : {list(types)}")
            continue # continue (Python) : on passe directement à l'opération suivante

        # convert_unit cherche un mot (ex : "mois") dans les cellules, donc il lui faut du texte
        if operation["operation"] == "convert_unit" and types[colonne] != "texte":
            erreurs.append(f"opération {numero} : convert_unit impossible sur '{colonne}' (type {types[colonne]}), il faut du texte. Si un cast la précède, mets convert_unit avant")

        # après un cast la colonne change de type, donc on met la note à jour pour les opérations suivantes
        # ex : "texte" ----> "numerique". Les données, elles, ne changent pas
        if operation["operation"] == "cast":
            types[colonne] = operation["to"]

    if erreurs:
        raise ValueError(" ; ".join(erreurs)) # join (Python) : colle les textes de la liste, séparés par " ; "
    return demande


if __name__ == "__main__": # les essais, lancés seulement quand on exécute ce fichier
    catalogue = [{"dataset_id": 3, "colonnes": {"Delai d'exécution (jours)": "object"}}]
    convertir = {"operation": "convert_unit", "column": "Delai d'exécution (jours)", "from_unit": "mois", "to_unit": "jours", "factor": 30.0}
    caster = {"operation": "cast", "column": "Delai d'exécution (jours)", "to": "numerique"}
    essais = {
        "bon ordre": [convertir, caster],
        "mauvais ordre": [caster, convertir],
        "colonne inconnue": [{**caster, "column": "Delai"}], # {**caster, ...} (Python) : une copie de caster, avec une autre colonne
    }
    for nom, operations in essais.items():
        try:
            valider_metier_transformation({"dataset_id": 3, "transformations": operations}, catalogue)
            print(nom, "-> OK")
        except ValueError as e:
            print(nom, "-> REJETE :", e)
