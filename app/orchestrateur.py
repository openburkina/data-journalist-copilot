import logging

from app.llm.appel_llm import appel_llm
from app.validation.controle_question import controle_question
from app.validation.controle_spec import valider_format_spec ,valider_contenu_spec
import requests,json



def traitement_question(question,contexte):

    try:
        question = controle_question(question)
        logging.info("question ok , precedons a l'appel LLM")
    except ValueError as e:
        logging.warning(f"erreur:{e}")
        return {"code":"question_refusee","message":str(e)}

    erreur = None
    compteur_erreur_spec=0
    for i in range(3):

        try:
            spec_json= appel_llm(question,contexte,erreur)
            logging.info(f"Reponse LLM recuperee :{spec_json}, procedons a la verificaion de la reponse")
            spec_dict=valider_format_spec(spec_json) # verifie que format=json et converti en dict
            logging.info(f"Le format est ok , conversion en dict reussi :{spec_dict}. Verifions le contenu")
            spec_finale= valider_contenu_spec(spec_dict, contexte["colonnes"])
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

# Bloc erreur valider_format_spec () et erreur  valider_contenu_spec
        except ValueError as e: # si je mets Value error en haut, il avale tout donc je le mets en bas.
            erreur= str(e)
            logging.warning(f"erreur:{erreur}")
            code="erreur_spec"
            dernier_echec={"code":code,"message":str(e)}
            compteur_erreur_spec+=1
            continue


    else:

        logging.error(f"3 essais sans succès : {dernier_echec}, fautes de spec : {compteur_erreur_spec}")

        if  compteur_erreur_spec >=2:
            return {"code": "clarification", "message": "reformulez votre question"}

        else:

            return {"code": "indisponible", "message": "réessayez plus tard"}


# En cas de succes:
    return { "code":"succes","spec" : spec_finale }




if __name__ == "__main__":
    VALIDE = '{"intent": "total", "metric": "montant", "group_by": null, "limit": 5}' # spec valide
    FAUSSE = '{"intent": "total", "metric": "montant", "group_by": null}'   # il manque limit
    reponse = requests.Response()  # une réponse vide, créée à la main
    reponse.status_code = 401  # on lui donne un code
    panne_api = requests.exceptions.HTTPError("401 simulé", response=reponse) # On lui cre une erreur
    reponse_erreur_serveur=requests.Response()
    panne_serveur=requests.exceptions.Timeout("500 simulé", response=reponse_erreur_serveur)
    reponse_quota_atteint=requests.Response()
    reponse_quota_atteint.status_code=429
    panne_quota=requests.exceptions.HTTPError("429 simulé", response=reponse_quota_atteint)


    def faux_appel_llm(question, contexte, erreur=None):
        print("   le LLM reçoit comme erreur :", erreur)# On affiche toujours l'erreur precedente.
        carte = pile.pop(0)
        if isinstance(carte, Exception):
            raise carte
        return carte


    appel_llm = faux_appel_llm
    contexte = {"colonnes": {"montant": "int"}}


    print("=== 1. valide d'emblée ===")
    pile = [VALIDE] # pile= suite de reponse LLM
    print(traitement_question("Quel est le total ?", contexte))

    print("=== 2. fausse, fausse, valide ===")
    pile = [FAUSSE, FAUSSE, VALIDE]
    print(traitement_question("Quel est le total ?", contexte))

    print("=== 3. trois Timeout ===")
    pile = [requests.exceptions.Timeout("simulé"), requests.exceptions.Timeout("simulé"),
    requests.exceptions.Timeout("simulé")]
    print(traitement_question("Quel est le total ?", contexte))

    print("=== 4. fausse, fausse, Timeout ===")
    pile = [FAUSSE, FAUSSE, requests.exceptions.Timeout("simulé")]
    print(traitement_question("Quel est le total ?", contexte))

    print("=== 5. fausse, Timeout, Timeout ===")
    pile = [FAUSSE, requests.exceptions.Timeout("simulé"), requests.exceptions.Timeout("simulé")]
    print(traitement_question("Quel est le total ?", contexte))

    print("=== 6. fausse, Timeout, fausse ===")
    pile = [FAUSSE, requests.exceptions.Timeout("simulé"), FAUSSE]
    print(traitement_question("Quel est le total ?", contexte))

    print("=== .7 Timeout, Timeout, fausse ===")
    pile = [requests.exceptions.Timeout("simulé"), requests.exceptions.Timeout("simulé"), FAUSSE]
    print(traitement_question("Quel est le total ?", contexte))

    print("=== .8 Panne_401, VALIDE, VALIDE ===")
    pile = [panne_api, VALIDE, VALIDE]
    print(traitement_question("Quel est le total ?", contexte))
    print(pile)

    print("=== 9. Panne_500, VALIDE, VALIDE ===")
    reponse_500 = requests.Response()
    reponse_500.status_code = 500
    panne_serveur = requests.exceptions.HTTPError("500 simulé", response=reponse_500)
    print(traitement_question("Quel est le total ?", contexte))

    print("=== 10. Panne_429, VALIDE, VALIDE ===")
    pile = [panne_quota, VALIDE, VALIDE]
    print(traitement_question("Quel est le total ?", contexte))
    print(pile)