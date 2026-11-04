from app.contexte import construire_contexte
from app.orchestrateur import traitement_question
from app.reponse import construire_reponse

# 1.On prends la question
question = input("Quelle est tu question? :")

# 2. On prepare le contexte , on le mets dans resultat_build_contexte
resultat_build_contexte=construire_contexte("data/marche.csv")

# 3.1 si la preparation du contexte echoue
if resultat_build_contexte["code"] != "succes":

    print(resultat_build_contexte["message"])

else:
# 3.2 Si la preparation reussie, On recupere le resultat_orchestrateur
    resultat_orchestrateur=traitement_question(question,resultat_build_contexte["contexte"]) #(controle question + controle_spec)

# 4.On construit la reponse et on l'affiche
    try:
        print(construire_reponse(resultat_orchestrateur))

    except RuntimeError:
        print("Service momentanement indisponible")