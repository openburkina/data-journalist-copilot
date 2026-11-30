# Assemble la reponse à partir de la spec

import logging
from app.config import  CODES_METIER_ET_HTTP


def construire_reponse(resultat_orchestrateur):

    if resultat_orchestrateur["code"] not in CODES_METIER_ET_HTTP: # Soit le code ne fait pas parti des codes attendus
        logging.error(f"{resultat_orchestrateur['code']} ne fait pas partie des codes attendus")
        raise RuntimeError(f"{resultat_orchestrateur['code']} ne fait pas partie des codes attendus") # on leve n'importe quelle erreur differente de Value error qui est reserve aux erreurs du llm

    if resultat_orchestrateur["code"] == "succes":  # Soit c'est le succes et on construit une phrase
        spec = resultat_orchestrateur["spec"]

        phrase = f"J'ai compris : {spec['intent']} de {spec['metric']}"
        if spec["group_by"] is not None:
            phrase += f", regroupé par {spec['group_by']}"
        if spec["limit"] is not None:
            phrase += f", limité à {spec['limit']} résultats"
        phrase += "."
        return phrase


    else : # Soit le code est un code different du code "succes" et on affiche le message

        return resultat_orchestrateur["message"]





if __name__=="__main__":
    spec_sans_group_by_avec_limit={"intent": "total", "metric": "montant", "group_by": None, "limit": 5}
    spec_avec_group_by_et_avec_limit={"intent": "total", "metric": "montant", "group_by": "noms", "limit": 5}
    spec_sans_group_by_et_sans_limit={"intent": "total", "metric": "montant","group_by": None, "limit": None}
    spec_avec_group_by_et_sans_limit={"intent": "total", "metric": "montant","group_by": "noms", "limit": None}

    result_a={"code":"succes","spec":spec_sans_group_by_avec_limit}
    result_b={"code":"succes","spec":spec_avec_group_by_et_avec_limit}
    result_f={"code":"succes","spec":spec_sans_group_by_et_sans_limit}
    result_g={"code":"succes","spec":spec_avec_group_by_et_sans_limit}
    result_c={"code":"indisponible","message":"réessayez plus tard"}
    result_d={"code":"clarification","message":"reformulez votre question"}
    result_e={"code":"zgeg","message":"ohh merde"}
    result_h={"code":"quotas_requetes_atteint","message":"reessayez plus tard"}
    result_i = {"code": "question_refusee", "message": "posez votre question"}

    for r in [result_a, result_b, result_c, result_d, result_e, result_g, result_f,result_h,result_i]:
        try:
            print("\n",construire_reponse(r))
        except RuntimeError as e:
            print("\nPLANTE :", e)