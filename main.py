#point d'entree de l'API
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.bdd.depot import lister_datasets, recuperer_infos_dataset
from app.orchestrateur import traitement_question
from app.reponse import construire_reponse
from app.config import CODES_METIER_ET_HTTP

app = FastAPI()

class Demande(BaseModel): # ce que le client doit envoyer. FastAPI refuse tout seul (code 422) si un champ manque ou n'a pas le bon type
    question: str
    dataset_id: int

@app.get("/datasets") # une requete GET sur /datasets appelle cette fonction
def liste_datasets():
    return lister_datasets()

@app.post("/question")
def poser_question(demande: Demande):
    # 1. on recupere les infos du dataset choisi (colonnes, echantillon, provenance)
    infos = recuperer_infos_dataset(demande.dataset_id)

    # 2. si ca echoue, on s'arrete ici avec ce code. Sinon le LLM propose une spec, validee par le backend
    if infos["code"] != "succes":
        resultat = infos
    else:
        resultat = traitement_question(demande.question, infos["contexte"])

    # 3. on construit la phrase de reponse
    try:
        phrase = construire_reponse(resultat)
    except RuntimeError: # code inattendu
        return JSONResponse(status_code=500, content={"code": "indisponible", "reponse": "Service momentanement indisponible"})

    contenu = {"code": resultat["code"], "reponse": phrase}
    if resultat["code"] == "succes":
        contenu["spec"] = resultat["spec"]
        contenu["provenance"] = infos["provenance"] # d'ou viennent les donnees

    return JSONResponse(status_code=CODES_METIER_ET_HTTP[resultat["code"]], content=contenu)
