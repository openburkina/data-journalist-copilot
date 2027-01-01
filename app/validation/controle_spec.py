# verifier la reponse du llm
import json
import datetime
import re
from pydantic import ValidationError

from app.modele_spec import AnalysisSpec, OPERATEURS_PAR_TYPE, TYPES_PAR_AGGREGATION, type_de_colonne


def valider_format_spec(texte): # verifie que  la spec extraite est bien du json avant de  convertir en dict

    try:
        texte_dict=json.loads(texte) # texte/json->dict
    except (json.JSONDecodeError, TypeError) as e: # TypeError : le LLM a renvoye une reponse vide (None)
        raise ValueError("Réponds uniquement par l’objet JSON, sans texte ni balises autour.") from e

    return texte_dict



def valider_refus(spec_dict): # le LLM peut refuser de repondre (aucun dataset ne convient, question ambigue...) en ecrivant {"refus": "la raison"}
    # vient de l'exterieur : spec_dict, ce que le LLM a ecrit, deja converti en dict
    # determine ici : la raison du refus si c'est un refus, None si c'est une spec normale
    if not isinstance(spec_dict, dict) or "refus" not in spec_dict: # isinstance d'abord : "refus" in 42 planterait
        return None

    if not set(spec_dict) <= {"refus", "jointure"} or type(spec_dict["refus"]) is not str or not spec_dict["refus"].strip(): # un refus ne contient que le champ refus, avec un vrai texte
        raise ValueError("un refus s'ecrit uniquement {\"refus\": \"la raison en une phrase\"}")

    return spec_dict["refus"].strip()



def verifier_jointure(spec_dict, catalogue):
    # vient de l'exterieur : le refus ecrit par le LLM (avec peut-etre une "jointure") et le catalogue
    # determine ici : la jointure verifiee avec les noms des datasets, ou None
    # choix métier : une proposition fausse est oubliee et le refus reste, on ne relance pas le LLM pour ca
    jointure = spec_dict.get("jointure")
    champs = {"dataset_id", "other_dataset_id", "column", "other_column"}
    if not isinstance(jointure, dict) or set(jointure) != champs:
        return None
    ids = (jointure["dataset_id"], jointure["other_dataset_id"])
    if any(type(i) is not int for i in ids) or ids[0] == ids[1]:
        return None
    dataset, autre = (chercher_dataset(catalogue, i) for i in ids)
    if dataset is None or autre is None:
        return None
    colonne, autre_colonne = jointure["column"], jointure["other_column"]
    if type(colonne) is not str or type(autre_colonne) is not str:
        return None
    if colonne not in dataset["colonnes"] or autre_colonne not in autre["colonnes"]:
        return None
    return {**jointure, "nom": dataset["nom"], "autre_nom": autre["nom"]}



def lire_erreurs_pydantic(e): # transforme l'erreur de pydantic (longue, en anglais) en texte court que le LLM peut comprendre
    # vient de l'exterieur : e, une ValidationError de pydantic
    # determine ici : un texte avec toutes les erreurs d'un coup
    messages = []
    for erreur in e.errors(): # une erreur par champ fautif
        champ = ".".join(str(morceau) for morceau in erreur["loc"]) # ex: filters.0.operator (le 0 = le 1er filtre)
        if erreur["type"] == "missing":
            messages.append(f"champ manquant : {champ}")
        elif erreur["type"] == "extra_forbidden":
            messages.append(f"champ interdit : {champ}")
        elif champ == "": # l'erreur porte sur toute la spec, pas sur un champ
            messages.append("la spec doit etre un objet JSON, pas un nombre, un texte ou une liste")
        else:
            messages.append(f"{champ} : {erreur['msg']}")
    return " ; ".join(messages)



def valider_schema_spec(spec): # filtre 1 : la forme. Les champs sont-ils tous la, sans champ en trop, avec le bon type ? (c'est pydantic qui verifie)
    # vient de l'exterieur : spec, le dict ecrit par le LLM
    # determine ici : la spec complete en dict (les champs facultatifs absents sont remplis avec leur valeur par defaut)
    try:
        spec_modele = AnalysisSpec.model_validate(spec) # dict -> objet AnalysisSpec, leve ValidationError si la forme est fausse
    except ValidationError as e: # ValidationError est deja une sous-classe de ValueError, on la convertit pour avoir un message court
        raise ValueError(lire_erreurs_pydantic(e)) from e

    return spec_modele.model_dump() # objet -> dict, pour que la suite du code travaille avec des dicts comme avant



def chercher_dataset(catalogue, dataset_id): # renvoie le dataset du catalogue qui a cet id, None s'il n'y est pas
    for dataset in catalogue:
        if dataset["dataset_id"] == dataset_id:
            return dataset
    return None



def verifier_valeur(valeur, type_colonne): # la valeur d'un filtre a-t-elle le bon type pour cette colonne ?
    # vient de l'exterieur : la valeur ecrite par le LLM, et le type de la colonne ("texte", "numerique" ou "date")
    # determine ici : un message d'erreur, ou None si tout va bien
    if type_colonne == "texte":
        if type(valeur) is not str:
            return "value doit etre un texte (entre guillemets) car la colonne est du texte"

    elif type_colonne == "numerique":
        if type(valeur) not in (int, float): # type() et pas isinstance : isinstance(True, int) vaut True
            return "value doit etre un nombre (sans guillemets) car la colonne est numerique"

    elif type_colonne == "date":
        if type(valeur) is not str:
            return "value doit etre une date ecrite en texte, au format AAAA-MM-JJ"
        try:
            datetime.date.fromisoformat(valeur) # leve ValueError si ce n'est pas une vraie date (ex: 2023-13-45)
        except ValueError:
            return f"value '{valeur}' n'est pas une date valide au format AAAA-MM-JJ"

    return None



# comment une periode s'ecrit, la meme ecriture que celle du calculateur (ecrire_periode) ; fullmatch : tout le texte doit correspondre
ECRITURE_DES_PERIODES = {"annee": (r"\d{4}", "2024"), "trimestre": (r"\d{4} T[1-4]", "2024 T1"), "mois": (r"\d{4}-(0[1-9]|1[0-2])", "2024-03")}


def verifier_comparaison(spec, colonnes):
    # vient de l'exterieur : la spec (intent compare) et les colonnes du dataset
    # determine ici : la liste des erreurs
    comparaison, periode = spec["compare"], spec["period"]
    if comparaison is None:
        return ["compare demande le champ compare : {\"date_column\": ..., \"start\": ..., \"end\": ..., \"measure\": ...}"]
    erreurs = []
    colonne = comparaison["date_column"]
    if colonne not in colonnes:
        erreurs.append(f"compare.date_column '{colonne}' n'existe pas dans le dataset {spec['dataset_id']}")
    elif type_de_colonne(colonnes[colonne]) != "date":
        erreurs.append(f"compare demande une colonne de date dans date_column, mais '{colonne}' est de type {colonnes[colonne]}")
    if colonne in spec["group_by"]:
        erreurs.append("la colonne de date ne doit pas etre dans group_by : les periodes sont dans compare")

    if periode is None:
        erreurs.append("compare demande period : 'annee', 'trimestre' ou 'mois'")
    else:
        forme, exemple = ECRITURE_DES_PERIODES[periode]
        mal_ecrites = [nom for nom in ("start", "end") if not re.fullmatch(forme, comparaison[nom])]
        for nom in mal_ecrites:
            erreurs.append(f"compare.{nom} '{comparaison[nom]}' : avec period '{periode}', ecris par exemple \"{exemple}\"")
        # choix metier : start est toujours la periode la plus ancienne, sinon une hausse s'afficherait comme une baisse
        if not mal_ecrites and comparaison["start"] >= comparaison["end"]:
            erreurs.append("compare.start doit etre une periode plus ancienne que compare.end")

    metric = spec["metric"]
    if spec["aggregation"] not in ("count", "distinct") and metric in colonnes and type_de_colonne(colonnes[metric]) != "numerique":
        erreurs.append(f"compare calcule un ecart : '{metric}' doit etre une colonne numerique")
    if spec["group_by"] and spec["order"] is None:
        erreurs.append("compare par groupe demande order : 'desc' (la plus forte hausse d'abord) ou 'asc' (la plus forte baisse d'abord)")
    if not spec["group_by"] and (spec["order"] is not None or spec["limit"] is not None):
        erreurs.append("compare sans group_by donne un seul resultat : order et limit doivent etre null")
    return erreurs


def valider_metier_spec(spec, catalogue): # filtre 2 : le sens. La spec est bien ecrite (filtre 1), mais a-t-elle du sens pour ce dataset ?
    # vient de l'exterieur : spec (le dict complet rendu par valider_schema_spec) et catalogue (la liste des datasets possibles)
    # determine ici : si le dataset existe, si les colonnes existent, si chaque operation est permise sur le type de sa colonne

    dataset = chercher_dataset(catalogue, spec["dataset_id"])
    if dataset is None: # monde ferme : le LLM ne peut citer qu'un dataset qui existe dans le catalogue
        ids_possibles = [d["dataset_id"] for d in catalogue]
        raise ValueError(f"dataset_id {spec['dataset_id']} n'existe pas dans le catalogue. dataset_id possibles : {ids_possibles}")

    colonnes = dataset["colonnes"] # ex: {"region": "str", "montant": "int64"}
    erreurs = [] # on garde toutes les erreurs pour les renvoyer d'un coup au LLM, pas une par essai
    colonne_inconnue = False # passe a True des qu'une colonne n'existe pas, pour donner au LLM la liste des vraies colonnes

    # 1. metric : la colonne sur laquelle on calcule
    metric = spec["metric"]
    aggregation = spec["aggregation"]
    if metric is None:
        if aggregation != "count": # compter des lignes n'a pas besoin de colonne, une somme si
            erreurs.append(f"metric est obligatoire avec aggregation '{aggregation}' (null n'est permis qu'avec 'count')")
    elif metric not in colonnes:
        erreurs.append(f"metric '{metric}' n'existe pas dans le dataset {spec['dataset_id']}")
        colonne_inconnue = True
    else:
        type_metric = type_de_colonne(colonnes[metric])
        if type_metric not in TYPES_PAR_AGGREGATION[aggregation]:
            erreurs.append(f"aggregation '{aggregation}' impossible sur '{metric}' : cette colonne est de type {colonnes[metric]} ({type_metric}), il faut une colonne {' ou '.join(TYPES_PAR_AGGREGATION[aggregation])}")

    # 2. group_by : les colonnes de regroupement
    for colonne in spec["group_by"]:
        if colonne not in colonnes:
            erreurs.append(f"group_by '{colonne}' n'existe pas dans le dataset {spec['dataset_id']}")
            colonne_inconnue = True
    if len(set(spec["group_by"])) != len(spec["group_by"]): # un set enleve les doublons : s'il est plus court, une colonne est ecrite deux fois
        erreurs.append("group_by contient deux fois la meme colonne")

    # 3. les regles propres a chaque famille d'analyse (intent)
    intent = spec["intent"]
    if intent == "rank":
        if not spec["group_by"]: # une liste vide est consideree comme fausse
            erreurs.append("rank demande au moins une colonne dans group_by (on classe des groupes)")
        if spec["order"] is None:
            erreurs.append("rank demande order : 'desc' (du plus grand au plus petit) ou 'asc'")

    if intent == "trend":
        if len(spec["group_by"]) != 1:
            erreurs.append("trend demande exactement une colonne de date dans group_by")
        elif spec["group_by"][0] in colonnes and type_de_colonne(colonnes[spec["group_by"][0]]) != "date": # si la colonne n'existe pas, c'est deja signale plus haut
            erreurs.append(f"trend demande une colonne de date dans group_by, mais '{spec['group_by'][0]}' est de type {colonnes[spec['group_by'][0]]}")
        if spec["period"] is None:
            erreurs.append("trend demande period : 'annee', 'trimestre' ou 'mois'")
        if spec["order"] is not None:
            erreurs.append("trend est deja classe par date : order doit etre null")
        if spec["limit"] is not None:
            erreurs.append("trend ne prend pas de limit : limit doit etre null")

    if intent == "describe":
        if aggregation != "count" or metric is not None or spec["group_by"] or spec["order"] is not None or spec["limit"] is not None:
            erreurs.append("describe decrit tout le dataset : aggregation 'count', metric null, group_by [], order null, limit null")

    if intent == "distribution":
        if not spec["group_by"]:
            erreurs.append("distribution demande au moins une colonne dans group_by")
        if aggregation not in ("count", "sum"): # des moyennes ou des maximums ne s'additionnent pas en un total
            erreurs.append("distribution calcule des parts d'un total : aggregation 'count' ou 'sum'")
        for colonne in spec["group_by"]:
            if colonne in colonnes and type_de_colonne(colonnes[colonne]) == "date":
                erreurs.append(f"'{colonne}' est une date : pour une repartition dans le temps, utilise trend")

    if intent == "outlier_detection":
        if aggregation != "count":
            erreurs.append("outlier_detection ne calcule pas de total : aggregation 'count'")
        if metric is None or (metric in colonnes and type_de_colonne(colonnes[metric]) != "numerique"):
            erreurs.append("outlier_detection demande une colonne numerique dans metric")
        if spec["group_by"]:
            erreurs.append("outlier_detection regarde les lignes une par une : group_by doit etre []")

    if intent == "compare":
        erreurs += verifier_comparaison(spec, colonnes)
        if spec["compare"] is not None and spec["compare"]["date_column"] not in colonnes:
            colonne_inconnue = True
    elif spec["compare"] is not None:
        erreurs.append("compare sert seulement avec intent compare : compare doit etre null")

    if intent not in ("trend", "compare") and spec["period"] is not None:
        erreurs.append("period sert seulement avec trend ou compare : period doit etre null")

    # 4. les filtres : la colonne existe, l'operateur est permis pour son type, la valeur a le bon type
    for i, filtre in enumerate(spec["filters"]): # enumerate donne le numero du filtre (0, 1, 2...) en plus du filtre
        nom_filtre = f"filters[{i}]"
        if filtre["column"] not in colonnes:
            erreurs.append(f"{nom_filtre} : la colonne '{filtre['column']}' n'existe pas dans le dataset {spec['dataset_id']}")
            colonne_inconnue = True
            continue # sans colonne, pas de type : on ne peut pas verifier le reste de ce filtre

        type_filtre = type_de_colonne(colonnes[filtre["column"]])
        if filtre["operator"] not in OPERATEURS_PAR_TYPE[type_filtre]:
            erreurs.append(f"{nom_filtre} : l'operateur '{filtre['operator']}' n'est pas permis sur '{filtre['column']}' (type {type_filtre}). Operateurs permis : {OPERATEURS_PAR_TYPE[type_filtre]}")

        erreur_valeur = verifier_valeur(filtre["value"], type_filtre)
        if erreur_valeur is not None:
            erreurs.append(f"{nom_filtre} : {erreur_valeur}")

    if colonne_inconnue:
        erreurs.append(f"colonnes du dataset {spec['dataset_id']} : {list(colonnes)}") # la liste est donnee une seule fois, a la fin

    if erreurs:
        raise ValueError(" ; ".join(erreurs))

    return spec







if __name__ == "__main__":
    catalogue = [
        {"dataset_id": 1, "nom": "Ventes", "colonnes": {"region": "str", "montant": "int64", "date_vente": "datetime64[ns]"}},
        {"dataset_id": 2, "nom": "Employes", "colonnes": {"service": "str", "salaire": "float64"}},
    ]
    specs_a_tester = [
        # ---- ceux-la doivent passer
        ("OK : somme par region",       '{"intent": "aggregate", "dataset_id": 1, "aggregation": "sum", "metric": "montant", "group_by": ["region"], "filters": [], "period": null, "order": null, "limit": null}'),
        ("OK : champs facultatifs absents", '{"intent": "aggregate", "dataset_id": 1, "aggregation": "count"}'),
        ("OK : top 3",                  '{"intent": "rank", "dataset_id": 1, "aggregation": "count", "metric": null, "group_by": ["region"], "order": "desc", "limit": 3}'),
        ("OK : evolution par mois",     '{"intent": "trend", "dataset_id": 1, "aggregation": "count", "group_by": ["date_vente"], "period": "mois"}'),
        ("OK : filtres texte et dates", '{"intent": "aggregate", "dataset_id": 1, "aggregation": "mean", "metric": "montant", "filters": [{"column": "region", "operator": "contains", "value": "Nord"}, {"column": "date_vente", "operator": ">=", "value": "2023-01-01"}]}'),
        ("OK : l'autre dataset",        '{"intent": "aggregate", "dataset_id": 2, "aggregation": "mean", "metric": "salaire", "group_by": ["service"]}'),
        ("OK : refus",                  '{"refus": "aucun dataset ne contient le PIB"}'),
        # ---- rejetes par le filtre 1 (la forme)
        ("schema : champ en trop",      '{"intent": "aggregate", "dataset_id": 1, "aggregation": "count", "couleur": "bleu"}'),
        ("schema : intent manquant",    '{"dataset_id": 1, "aggregation": "count"}'),
        ("OK : apercu du contenu",      '{"intent": "describe", "dataset_id": 1, "aggregation": "count"}'),
        ("OK : repartition",            '{"intent": "distribution", "dataset_id": 1, "aggregation": "sum", "metric": "montant", "group_by": ["region"]}'),
        ("OK : valeurs inhabituelles",  '{"intent": "outlier_detection", "dataset_id": 1, "aggregation": "count", "metric": "montant"}'),
        ("schema : intent inconnu",     '{"intent": "predire", "dataset_id": 1, "aggregation": "count"}'),
        ("metier : repartition de moyennes", '{"intent": "distribution", "dataset_id": 1, "aggregation": "mean", "metric": "montant", "group_by": ["region"]}'),
        ("metier : repartition par date", '{"intent": "distribution", "dataset_id": 1, "aggregation": "count", "group_by": ["date_vente"]}'),
        ("metier : inhabituel sur du texte", '{"intent": "outlier_detection", "dataset_id": 1, "aggregation": "count", "metric": "region"}'),
        ("schema : limit en texte",     '{"intent": "rank", "dataset_id": 1, "aggregation": "count", "group_by": ["region"], "order": "desc", "limit": "5"}'),
        ("schema : limit = 0",          '{"intent": "rank", "dataset_id": 1, "aggregation": "count", "group_by": ["region"], "order": "desc", "limit": 0}'),
        ("schema : group_by en texte",  '{"intent": "aggregate", "dataset_id": 1, "aggregation": "count", "group_by": "region"}'),
        ("schema : operateur inconnu",  '{"intent": "aggregate", "dataset_id": 1, "aggregation": "count", "filters": [{"column": "region", "operator": "like", "value": "N"}]}'),
        ("schema : pas un objet",       '42'),
        ("schema : refus mal ecrit",    '{"refus": "non", "intent": "rank"}'),
        # ---- rejetes par le filtre 2 (le sens)
        ("metier : dataset inconnu",    '{"intent": "aggregate", "dataset_id": 9, "aggregation": "count"}'),
        ("metier : metric inexistant",  '{"intent": "aggregate", "dataset_id": 1, "aggregation": "sum", "metric": "salaire"}'),
        ("metier : somme d'un texte",   '{"intent": "aggregate", "dataset_id": 1, "aggregation": "sum", "metric": "region"}'),
        ("metier : somme sans metric",  '{"intent": "aggregate", "dataset_id": 1, "aggregation": "sum"}'),
        ("metier : rank sans group_by ni order", '{"intent": "rank", "dataset_id": 1, "aggregation": "count"}'),
        ("metier : trend sur du texte", '{"intent": "trend", "dataset_id": 1, "aggregation": "count", "group_by": ["region"], "period": "mois"}'),
        ("metier : trend avec order+limit", '{"intent": "trend", "dataset_id": 1, "aggregation": "count", "group_by": ["date_vente"], "period": "mois", "order": "asc", "limit": 3}'),
        ("metier : period sans trend",  '{"intent": "aggregate", "dataset_id": 1, "aggregation": "count", "period": "mois"}'),
        ("metier : filtre contains sur un nombre", '{"intent": "aggregate", "dataset_id": 1, "aggregation": "count", "filters": [{"column": "montant", "operator": "contains", "value": 5}]}'),
        ("metier : filtre nombre en texte", '{"intent": "aggregate", "dataset_id": 1, "aggregation": "count", "filters": [{"column": "montant", "operator": ">", "value": "5"}]}'),
        ("metier : filtre date mal ecrite", '{"intent": "aggregate", "dataset_id": 1, "aggregation": "count", "filters": [{"column": "date_vente", "operator": ">=", "value": "2023-13-45"}]}'),
        ("metier : filtre colonne inexistante", '{"intent": "aggregate", "dataset_id": 1, "aggregation": "count", "filters": [{"column": "pays", "operator": "=", "value": "BF"}]}'),
    ]
    for nom, texte in specs_a_tester:
        try:
            spec = valider_format_spec(texte)
            raison = valider_refus(spec)
            if raison is not None:
                print(f"{nom:45} -> REFUS  : {raison}")
                continue
            spec = valider_schema_spec(spec)
            spec = valider_metier_spec(spec, catalogue)
            print(f"{nom:45} -> OK")
        except ValueError as e:
            print(f"{nom:45} -> REJETÉ : {e}")
