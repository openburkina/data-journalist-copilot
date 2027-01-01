import logging

from app.llm.appel_llm import appel_llm
from app.validation.controle_question import controle_question
from app.validation.controle_spec import verifier_jointure
from app.validation.controle_spec import valider_format_spec, valider_refus, valider_schema_spec, valider_metier_spec
import requests,json

MAX_LONGUEUR_REFUS = 300 # le LLM ecrit lui-meme la raison d'un refus : on la coupe pour ne jamais afficher un texte tres long



def traitement_question(question,catalogue,precedent=None):
    # vient de l'exterieur : question (ecrite par le journaliste) et catalogue (la liste des datasets possibles : un seul si le journaliste a choisi, sinon tous)
    # determine ici : le dataset choisi + la spec validee, ou un refus du LLM, ou une erreur

    try:
        question = controle_question(question)
        logging.info("question ok , precedons a l'appel LLM")
    except ValueError as e:
        logging.warning(f"erreur:{e}")
        return {"code":"question_refusee","message":str(e)}

    erreur = None
    compteur_erreur_spec=0
    # choix métier : 3 essais au maximum auprès du LLM, puis on abandonne
    for i in range(3):

        try:
            spec_json= appel_llm(question,catalogue,erreur,precedent)
            logging.info(f"Reponse LLM recuperee :{spec_json}, procedons a la verificaion de la reponse")
            spec_dict=valider_format_spec(spec_json) # verifie que format=json et converti en dict
            logging.info(f"Le format est ok , conversion en dict reussi :{spec_dict}. Verifions s'il refuse de repondre")

            raison_refus = valider_refus(spec_dict) # le LLM refuse (aucun dataset ne convient, question ambigue...) : ce n'est pas une erreur, c'est sa reponse
            if raison_refus is not None:
                logging.info(f"Le LLM refuse de repondre : {raison_refus}")
                refus = {"code":"clarification","message":raison_refus[:MAX_LONGUEUR_REFUS]}
                jointure = verifier_jointure(spec_dict, catalogue) # deux datasets a reunir ? verifie par le backend
                if jointure is not None:
                    refus["jointure"] = jointure
                return refus # pas de nouvel essai : un refus n'est pas a corriger

            logging.info("Ce n'est pas un refus. Verifions la forme de la spec")
            spec_complete=valider_schema_spec(spec_dict) # filtre 1 : les champs et leurs types (pydantic), rend un dict complet
            logging.info(f"La forme est ok :{spec_complete}. Verifions le sens avec le catalogue")
            spec_finale= valider_metier_spec(spec_complete, catalogue) # filtre 2 : le dataset existe, les colonnes existent, les operations sont permises
            logging.info(f"Spec validee ,le contenu de la spec est : {spec_finale}")
            break

# Bloc erreur appel_llm (04 erreurs possibles : format corps reponse, timeout, erreur code, erreur serveur)
        except (requests.exceptions.Timeout,requests.exceptions.ConnectionError) as e:
            logging.warning(f"Serveur LLM injoignable ou trop lent : {e}")
            dernier_echec = {"code": "erreur_serveur", "message": str(e)}
            continue


        except (json.JSONDecodeError, KeyError,IndexError) as e: #erreurs liees au format de l'envellope
            logging.warning(f"erreur:{e}")
            logging.warning("enveloppe inattendue . On reessai mais c'est pas la faute au LLM ")
            dernier_echec = {"code": "erreur_format_envellope", "message": str(e)}
            continue
        except requests.exceptions.HTTPError as e:
            code_erreur_http= e.response.status_code

            if code_erreur_http >=500:
                logging.warning(f"server error:{code_erreur_http}")
                dernier_echec = {"code": "erreur_HTTP", "message": str(e)}
                continue
            elif code_erreur_http == 429: # 429 pour un quota d'utilisation atteint.
                logging.warning(f"limite de requêtes atteinte:{code_erreur_http}")
                return {"code":"quotas_requetes_atteint","message":"trop de demandes en ce moment, réessayez dans quelques minutes"}
            else :
                logging.error(f"HTTP {code_erreur_http} : clé API ou requête")
                return  {"code":"indisponible","message":"service momentanement indisponible"}

# Bloc erreur valider_format_spec(), valider_refus(), valider_schema_spec() et valider_metier_spec()
        except ValueError as e: # si je mets Value error en haut, il avale tout donc je le mets en bas.
            erreur= str(e)
            logging.warning(f"erreur:{erreur}")
            code="erreur_spec"
            dernier_echec={"code":code,"message":str(e)}
            compteur_erreur_spec+=1
            continue


    else:

        logging.error(f"3 essais sans succès : {dernier_echec}, fautes de spec : {compteur_erreur_spec}")

        # choix métier : au moins 2 specs fausses -> on demande de reformuler la question, sinon c'est le service qui est en cause
        if  compteur_erreur_spec >=2:
            return {"code": "clarification", "message": "reformulez votre question"}

        else:

            return {"code": "indisponible", "message": "réessayez plus tard"}


# En cas de succes:
    return { "code":"succes","spec" : spec_finale }




if __name__ == "__main__":
    # attendu pour chaque scenario : ecrit dans le print, a comparer avec ce que ca affiche
    VALIDE = '{"intent": "aggregate", "dataset_id": 1, "aggregation": "sum", "metric": "montant", "group_by": [], "filters": [], "period": null, "order": null, "limit": 5}' # spec valide
    FAUSSE = '{"intent": "aggregate", "dataset_id": 1, "aggregation": "sum", "metric": "salaire", "group_by": [], "filters": [], "period": null, "order": null, "limit": 5}'   # salaire n'existe pas dans le dataset 1 (filtre metier)
    FAUSSE_FORME = '{"intent": "aggregate", "dataset_id": 1, "metric": "montant"}'   # il manque aggregation (filtre schema)
    DATASET_INCONNU = '{"intent": "aggregate", "dataset_id": 9, "aggregation": "count"}'   # le dataset 9 n'est pas dans le catalogue
    REFUS = '{"refus": "aucun dataset ne contient le PIB"}'
    REFUS_MAL_ECRIT = '{"refus": "non", "intent": "rank"}'   # un refus ne contient que le champ refus
    reponse = requests.Response()  # une réponse vide, créée à la main
    reponse.status_code = 401  # on lui donne un code
    panne_api = requests.exceptions.HTTPError("401 simulé", response=reponse) # On lui cre une erreur
    reponse_erreur_serveur=requests.Response()
    panne_serveur=requests.exceptions.Timeout("500 simulé", response=reponse_erreur_serveur)
    reponse_quota_atteint=requests.Response()
    reponse_quota_atteint.status_code=429
    panne_quota=requests.exceptions.HTTPError("429 simulé", response=reponse_quota_atteint)


    def faux_appel_llm(question, contexte, erreur=None, precedent=None):
        print("   le LLM reçoit comme erreur :", erreur)# On affiche toujours l'erreur precedente.
        carte = pile.pop(0)
        if isinstance(carte, Exception):
            raise carte
        return carte


    appel_llm = faux_appel_llm
    catalogue = [
        {"dataset_id": 1, "nom": "Ventes", "colonnes": {"montant": "int64", "region": "str"}},
        {"dataset_id": 2, "nom": "Employes", "colonnes": {"salaire": "float64"}},
    ]


    print("=== 1. valide d'emblée === (attendu : succes)")
    pile = [VALIDE] # pile= suite de reponse LLM
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== 2. fausse, fausse, valide === (attendu : succes)")
    pile = [FAUSSE, FAUSSE, VALIDE]
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== 3. trois Timeout === (attendu : indisponible)")
    pile = [requests.exceptions.Timeout("simulé"), requests.exceptions.Timeout("simulé"),
    requests.exceptions.Timeout("simulé")]
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== 4. fausse, fausse, Timeout === (attendu : clarification)")
    pile = [FAUSSE, FAUSSE, requests.exceptions.Timeout("simulé")]
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== 5. fausse, Timeout, Timeout === (attendu : indisponible)")
    pile = [FAUSSE, requests.exceptions.Timeout("simulé"), requests.exceptions.Timeout("simulé")]
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== 6. fausse, Timeout, fausse === (attendu : clarification)")
    pile = [FAUSSE, requests.exceptions.Timeout("simulé"), FAUSSE]
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== .7 Timeout, Timeout, fausse === (attendu : indisponible)")
    pile = [requests.exceptions.Timeout("simulé"), requests.exceptions.Timeout("simulé"), FAUSSE]
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== .8 Panne_401, VALIDE, VALIDE === (attendu : indisponible, la pile reste intacte)")
    pile = [panne_api, VALIDE, VALIDE]
    print(traitement_question("Quel est le total ?", catalogue))
    print(pile)

    print("=== 9. Panne_500, VALIDE, VALIDE === (attendu : succes au 2e appel)")
    reponse_500 = requests.Response()
    reponse_500.status_code = 500
    panne_serveur = requests.exceptions.HTTPError("500 simulé", response=reponse_500)
    pile = [panne_serveur, VALIDE, VALIDE] # sans cette ligne la pile garde les cartes du test d'avant et le 500 n'est jamais teste
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== 10. Panne_429, VALIDE, VALIDE === (attendu : quotas_requetes_atteint, la pile reste intacte)")
    pile = [panne_quota, VALIDE, VALIDE]
    print(traitement_question("Quel est le total ?", catalogue))
    print(pile)

    print("=== 11. refus d'emblée === (attendu : clarification avec la raison du LLM, la pile reste intacte)")
    pile = [REFUS, VALIDE]
    print(traitement_question("Quel est le PIB du Burkina ?", catalogue))
    print(pile)

    print("=== 12. dataset inconnu, valide === (attendu : succes au 2e appel, le LLM recoit la liste des dataset_id possibles)")
    pile = [DATASET_INCONNU, VALIDE]
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== 13. forme fausse, valide === (attendu : succes au 2e appel, le LLM recoit : champ manquant : aggregation)")
    pile = [FAUSSE_FORME, VALIDE]
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== 14. refus mal ecrit, valide === (attendu : succes au 2e appel)")
    pile = [REFUS_MAL_ECRIT, VALIDE]
    print(traitement_question("Quel est le total ?", catalogue))

    print("=== 15. une question vide === (attendu : question_refusee, zero appel au LLM, la pile reste intacte)")
    pile = [VALIDE]
    print(traitement_question("   ", catalogue))
    print(pile)
