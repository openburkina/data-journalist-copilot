# Assemble la reponse à partir de la spec

import logging
from app.config import  CODES_METIER_ET_HTTP

# la spec est ecrite pour le programme (en anglais), ici on la raconte au journaliste en francais
AGREGATIONS_EN_MOTS = {"count": "le nombre", "distinct": "le nombre de valeurs différentes", "sum": "la somme", "mean": "la moyenne", "min": "le minimum", "max": "le maximum"}
OPERATEURS_EN_MOTS = {"=": "est égal à", "!=": "est différent de", ">": "est supérieur à", ">=": "est supérieur ou égal à", "<": "est inférieur à", "<=": "est inférieur ou égal à", "contains": "contient"}
PERIODES_EN_MOTS = {"annee": "par année", "trimestre": "par trimestre", "mois": "par mois"}


PARTIES_SANS_REPONSE = {
    "cause": "les causes, ces données ne disent pas pourquoi",
    "prevision": "la prévision, je ne calcule que sur le passé enregistré",
    "jugement": "le jugement, je ne dis pas si un résultat est bon, normal ou suspect",
    "autre_analyse": "une autre partie de la question, que je ne sais pas encore calculer",
}


def construire_reponse(resultat_orchestrateur):
    # vient de l'exterieur : resultat_orchestrateur (le dict rendu par l'orchestrateur). Si c'est un succes, la route y a ajoute la provenance
    # determine ici : la phrase affichee au journaliste

    if resultat_orchestrateur["code"] not in CODES_METIER_ET_HTTP: # Soit le code ne fait pas parti des codes attendus
        logging.error(f"{resultat_orchestrateur['code']} ne fait pas partie des codes attendus")
        raise RuntimeError(f"{resultat_orchestrateur['code']} ne fait pas partie des codes attendus") # on leve n'importe quelle erreur differente de Value error qui est reserve aux erreurs du llm

    if resultat_orchestrateur["code"] == "succes":  # Soit c'est le succes et on construit une phrase
        spec = resultat_orchestrateur["spec"]
        nom_dataset = resultat_orchestrateur["provenance"]["dataset"] # le dataset que le LLM a choisi (ou que le journaliste a impose)

        if spec["intent"] == "describe":
            sujet = "un aperçu du contenu"
        elif spec["intent"] == "outlier_detection":
            sujet = f"les valeurs inhabituelles de {spec['metric']}"
        elif spec["intent"] == "distribution":
            sujet = "la répartition " + ("du nombre de lignes" if spec["metric"] is None else f"de {AGREGATIONS_EN_MOTS[spec['aggregation']]} de {spec['metric']}")
        elif spec["metric"] is None: # c'est un count sans colonne : on compte les lignes
            sujet = "le nombre de lignes"
        else:
            sujet = f"{AGREGATIONS_EN_MOTS[spec['aggregation']]} de {spec['metric']}"
        comparaison = spec.get("compare")
        if comparaison: # deux périodes face à face
            mesure = "en pourcentage" if comparaison["measure"] == "percentage" else "en écart"
            sujet = f"l'évolution ({mesure}) entre {comparaison['start']} et {comparaison['end']}, d'après « {comparaison['date_column']} », pour {sujet}"
        phrase = f"J'ai compris : {sujet} dans « {nom_dataset} »"

        if spec["group_by"]: # une liste vide est consideree comme fausse
            phrase += f", regroupé par {', '.join(spec['group_by'])}"
        if spec["period"] is not None and not comparaison:
            phrase += f" ({PERIODES_EN_MOTS[spec['period']]})"
        if spec["filters"]:
            conditions = [] # une condition par filtre, reliees par "et"
            for filtre in spec["filters"]:
                valeur = filtre["value"]
                if type(valeur) is str: # un texte ou une date s'affiche entre guillemets, un nombre non
                    valeur = f"« {valeur} »"
                conditions.append(f"{filtre['column']} {OPERATEURS_EN_MOTS[filtre['operator']]} {valeur}")
            phrase += ", en gardant les lignes où " + " et ".join(conditions)
        if comparaison and spec["order"] is not None:
            phrase += ", la plus forte hausse d'abord" if spec["order"] == "desc" else ", la plus forte baisse d'abord"
        elif spec["order"] == "desc":
            phrase += ", du plus grand au plus petit"
        elif spec["order"] == "asc":
            phrase += ", du plus petit au plus grand"
        if spec["limit"] is not None:
            phrase += f", limité à {spec['limit']} résultats"
        phrase += "."
        # choix métier : les textes sont ecrits ici, jamais par le LLM
        for partie in dict.fromkeys(spec.get("non_traite") or []): # dict.fromkeys : enleve les doublons et garde l'ordre
            phrase += f" Sans réponse : {PARTIES_SANS_REPONSE[partie]}."
        return phrase


    else : # Soit le code est un code different du code "succes" et on affiche le message

        return resultat_orchestrateur["message"]





if __name__=="__main__":
    provenance = {"dataset": "Ventes"}

    # une spec complete, comme celle rendue par valider_schema_spec (tous les champs sont la)
    spec_somme_par_region={"intent": "aggregate", "dataset_id": 1, "aggregation": "sum", "metric": "montant", "group_by": ["region"], "filters": [], "period": None, "order": None, "limit": None}
    spec_compte_simple={"intent": "aggregate", "dataset_id": 1, "aggregation": "count", "metric": None, "group_by": [], "filters": [], "period": None, "order": None, "limit": None}
    spec_top_3={"intent": "rank", "dataset_id": 1, "aggregation": "count", "metric": None, "group_by": ["region"], "filters": [], "period": None, "order": "desc", "limit": 3}
    spec_evolution={"intent": "trend", "dataset_id": 1, "aggregation": "sum", "metric": "montant", "group_by": ["date_vente"], "filters": [], "period": "mois", "order": None, "limit": None}
    spec_avec_filtres={"intent": "aggregate", "dataset_id": 1, "aggregation": "mean", "metric": "montant", "group_by": [], "filters": [{"column": "region", "operator": "contains", "value": "Nord"}, {"column": "date_vente", "operator": ">=", "value": "2023-01-01"}], "period": None, "order": None, "limit": None}

    result_a={"code":"succes","spec":spec_somme_par_region,"provenance":provenance}
    result_b={"code":"succes","spec":spec_compte_simple,"provenance":provenance}
    result_f={"code":"succes","spec":spec_top_3,"provenance":provenance}
    result_g={"code":"succes","spec":spec_evolution,"provenance":provenance}
    result_j={"code":"succes","spec":spec_avec_filtres,"provenance":provenance}
    result_c={"code":"indisponible","message":"réessayez plus tard"}
    result_d={"code":"clarification","message":"reformulez votre question"}
    result_e={"code":"zgeg","message":"ohh merde"}
    result_h={"code":"quotas_requetes_atteint","message":"reessayez plus tard"}
    result_i = {"code": "question_refusee", "message": "posez votre question"}

    for r in [result_a, result_b, result_f, result_g, result_j, result_c, result_d, result_e, result_h, result_i]:
        try:
            print("\n",construire_reponse(r))
        except RuntimeError as e:
            print("\nPLANTE :", e)
