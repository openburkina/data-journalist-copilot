# vérifie que la Transformation Spec a du sens pour le dataset choisi, avant de toucher à une seule cellule
from app.config import COLONNES_ORIGINE
from app.modele_spec import OPERATEURS_PAR_TYPE, type_de_colonne
from app.modele_transformation import colonne_signalee
from app.validation.controle_spec import chercher_dataset, verifier_valeur


def colonnes_nommees(operation):
    # vient de l'extérieur : une opération
    # détermine ici : les colonnes dont elle a besoin (select et dedupe en nomment plusieurs, les autres une seule)
    if operation["operation"] in ("select", "dedupe"):
        return operation["columns"]
    return [operation["column"]]


def verifier_filtre(operation, type_colonne):
    # vient de l'extérieur : un filtre et le type de sa colonne
    # détermine ici : un message d'erreur, ou None si la condition a du sens
    operateur, valeur = operation["operator"], operation["value"]
    if operateur == "not_empty":
        return None if valeur is None else "avec 'not_empty' il n'y a pas de value"
    if valeur is None:
        return f"l'opérateur '{operateur}' demande une value"
    if operateur not in OPERATEURS_PAR_TYPE[type_colonne]:
        return f"l'opérateur '{operateur}' ne s'applique pas à une colonne de type {type_colonne}. Si un cast la précède, mets filter après"
    return verifier_valeur(valeur, type_colonne) # la même vérification que pour les filtres d'une question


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

    lignes_retirees = False # passe à True après un filter ou un dedupe

    # enumerate (Python) : donne le numéro en même temps que l'élément ; start=1 pour compter à partir de 1
    for numero, operation in enumerate(demande["transformations"], start=1):
        genre = operation["operation"]
        nommees = colonnes_nommees(operation)
        inconnues = [c for c in nommees if c not in types]
        if inconnues: # colonne inconnue : pas de type, on ne peut rien vérifier d'autre
            erreurs.append(f"opération {numero} : la colonne '{inconnues[0]}' n'existe pas. Colonnes : {list(types)}")
            continue # continue (Python) : on passe directement à l'opération suivante
        if len(nommees) != len(set(nommees)):
            erreurs.append(f"opération {numero} : la même colonne est écrite deux fois")
            continue
        if genre == "select": # après un select, les autres colonnes n'existent plus (sauf celles d'origine, toujours gardées)
            types = {nom: types[nom] for nom in nommees + [c for c in COLONNES_ORIGINE if c in types]}
            continue
        if genre == "dedupe":
            lignes_retirees = True
            continue
        colonne = nommees[0]

        if genre == "filter":
            erreur = verifier_filtre(operation, types[colonne])
            if erreur:
                erreurs.append(f"opération {numero} : {erreur}")
            lignes_retirees = True

        if genre in ("rename", "map_codes") and colonne in COLONNES_ORIGINE:
            erreurs.append(f"opération {numero} : '{colonne}' dit d'où vient chaque ligne, on ne la modifie pas")
            continue

        if genre == "rename":
            nouveau = operation["new_name"]
            if nouveau in types or nouveau in COLONNES_ORIGINE:
                erreurs.append(f"opération {numero} : une colonne s'appelle déjà '{nouveau}'")
            else: # même ordre, un seul titre change
                types = {nouveau if nom == colonne else nom: type_ for nom, type_ in types.items()}
            continue

        if genre == "map_codes":
            types[colonne] = "texte"

        if genre == "flag_outliers":
            if types[colonne] != "numerique":
                erreurs.append(f"opération {numero} : flag_outliers demande une colonne numérique, '{colonne}' est de type {types[colonne]}. Si un cast la précède, mets flag_outliers après")
            elif colonne_signalee(colonne) in types:
                erreurs.append(f"opération {numero} : '{colonne}' est déjà signalée")
            else:
                types[colonne_signalee(colonne)] = "texte"

        # les cellules fusionnées se repèrent par leur numéro de ligne dans le fichier : aucune ligne ne doit manquer
        if genre == "handle_missing" and lignes_retirees:
            erreurs.append(f"opération {numero} : handle_missing doit venir avant filter et dedupe")

        # convert_unit cherche un mot (ex : "mois") dans les cellules, donc il lui faut du texte
        if operation["operation"] == "convert_unit" and types[colonne] != "texte":
            erreurs.append(f"opération {numero} : convert_unit impossible sur '{colonne}' (type {types[colonne]}), il faut du texte. Si un cast la précède, mets convert_unit avant")

        # on n'harmonise que des noms, donc du texte
        if operation["operation"] == "harmonize_entities" and types[colonne] != "texte":
            erreurs.append(f"opération {numero} : harmonisation impossible sur '{colonne}' (type {types[colonne]}), il faut du texte")

        # join a besoin d'un deuxième dataset et d'une colonne commune dans celui-ci
        if operation["operation"] == "join":
            autre = chercher_dataset(catalogue, operation["other_dataset_id"])
            if autre is None:
                erreurs.append(f"opération {numero} : le dataset {operation['other_dataset_id']} n'existe pas dans le catalogue")
            elif operation["other_column"] not in autre["colonnes"]:
                erreurs.append(f"opération {numero} : la colonne '{operation['other_column']}' n'existe pas dans l'autre dataset. Colonnes : {list(autre['colonnes'])}")
            else: # les colonnes ajoutées existent pour les opérations suivantes (mêmes noms que dans constructeur.py)
                for nom, type_pandas in autre["colonnes"].items():
                    if nom != operation["other_column"]:
                        nouveau_nom = nom if nom not in types else f"{nom} (jointure)"
                        types[nouveau_nom] = type_de_colonne(type_pandas)

        # split coupe un texte en deux, il lui faut du texte et deux noms de colonnes libres
        if operation["operation"] == "split":
            premier, second = operation["into"]
            if types[colonne] != "texte":
                erreurs.append(f"opération {numero} : split impossible sur '{colonne}' (type {types[colonne]}), il faut du texte")
            elif premier == second or premier in types or second in types:
                erreurs.append(f"opération {numero} : les deux nouvelles colonnes doivent avoir des noms différents et pas encore utilisés")
            else: # les deux nouvelles colonnes existent pour les opérations suivantes, ex : un cast
                types[premier] = "texte"
                types[second] = "texte"

        # après un cast la colonne change de type, donc on met la note à jour pour les opérations suivantes
        # ex : "texte" ---> "numerique". Les données, elles, ne changent pas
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
        "filtre avant le cast": [{"operation": "filter", "column": "Delai d'exécution (jours)", "operator": ">", "value": 30}],
        "ancien titre après un renommage": [{"operation": "rename", "column": "Delai d'exécution (jours)", "new_name": "Délai"}, caster],
    }
    for nom, operations in essais.items():
        try:
            valider_metier_transformation({"dataset_id": 3, "transformations": operations}, catalogue)
            print(nom, "-> OK")
        except ValueError as e:
            print(nom, "-> REJETE :", e)
