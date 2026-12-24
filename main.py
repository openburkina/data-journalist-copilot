#point d'entree de l'API
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel

from app.calculateur import calculer
from app.bdd.depot import lister_datasets, recuperer_catalogue, recuperer_infos_dataset
from app.bdd.depot_documents import lister_documents, recuperer_chunks
from app.orchestrateur import traitement_question
from app.reponse import construire_reponse
from app.sauvegarde import construire_dataset
from app.config import CODES_METIER_ET_HTTP

app = FastAPI()

PAGE = Path(__file__).parent / "static" / "index.html" # l'interface, dans app/static/

@app.get("/", include_in_schema=False) # http://127.0.0.1:8000/ affiche l'interface
def accueil():
    return FileResponse(PAGE)

class Demande(BaseModel): # ce que le client doit envoyer. FastAPI refuse tout seul (code 422) si la question manque ou si un champ n'a pas le bon type
    question: str
    dataset_id: int | None = None # facultatif : si le journaliste le donne, on interroge ce dataset. Sinon le LLM choisit dans le catalogue

@app.get("/datasets") # une requete GET sur /datasets appelle cette fonction
def liste_datasets():
    return lister_datasets()

# choix métier : la réponse montre au maximum 50 cases qui ont résisté, la liste complète est dans le journal
MAX_PROBLEMES_AFFICHES = 50

class Construction(BaseModel): # ce que le client envoie pour fabriquer un dataset
    nom: str # le nom du nouveau dataset
    demande: dict # la Transformation Spec telle quelle : elle est contrôlée ensuite, sans conversion de type

@app.post("/datasets/construire") # POST : la requête crée quelque chose
def construire(construction: Construction):
    # vient de l'extérieur : construction (le nom et la Transformation Spec)
    # détermine ici : la réponse envoyée au client, avec le bon code HTTP

    try:
        resultat = construire_dataset(construction.demande, construction.nom)
    except Exception: # une erreur imprévue pendant la transformation : on la note, le client ne voit pas les détails
        logging.exception("erreur pendant la construction du dataset")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}

    if resultat["code"] == "succes":
        resultat["nombre_problemes"] = len(resultat["problemes"])
        resultat["problemes"] = resultat["problemes"][:MAX_PROBLEMES_AFFICHES] # [:50] : les 50 premiers
    return JSONResponse(status_code=CODES_METIER_ET_HTTP[resultat["code"]], content=resultat)

@app.get("/documents") # les PDF deposes dans le depot
def liste_documents():
    return lister_documents()

@app.get("/documents/{document_id}/chunks") # le texte d'un document, decoupe. ?page=3 pour une seule page
def chunks_du_document(document_id: int, page: int | None = None): # FastAPI refuse tout seul (422) si document_id n'est pas un entier
    resultat = recuperer_chunks(document_id, page)
    return JSONResponse(status_code=CODES_METIER_ET_HTTP[resultat["code"]], content=resultat)

@app.post("/question")
def poser_question(demande: Demande):
    # 1. on recupere le catalogue : un seul dataset si le journaliste l'a choisi, sinon tous les datasets du depot
    catalogue = recuperer_catalogue(demande.dataset_id)

    # 2. si ca echoue, on s'arrete ici avec ce code. Sinon le LLM choisit le dataset (s'il y en a plusieurs) et propose une spec, validee par le backend
    if catalogue["code"] != "succes":
        resultat = catalogue
    else:
        resultat = traitement_question(demande.question, catalogue["catalogue"])

    # 3. la spec est validee : on lit le fichier du dataset choisi (controle de l'empreinte) pour avoir sa provenance
    if resultat["code"] == "succes":
        infos = recuperer_infos_dataset(resultat["spec"]["dataset_id"])
        if infos["code"] != "succes":
            resultat = infos
        else:
            resultat["provenance"] = infos["provenance"] # d'ou viennent les donnees

    # 4. on construit la phrase de reponse
    try:
        phrase = construire_reponse(resultat)
    except RuntimeError: # code inattendu
        return JSONResponse(status_code=500, content={"code": "indisponible", "reponse": "Service momentanement indisponible"})

    contenu = {"code": resultat["code"], "reponse": phrase}
    if resultat["code"] == "succes":
        contenu["spec"] = resultat["spec"]
        contenu["provenance"] = resultat["provenance"]
        # 5. le calcul est fait par le programme, a partir de la spec validee
        try:
            contenu["resultat"] = calculer(resultat["spec"])
        except Exception: # si le calcul plante, on garde quand meme la spec et la provenance
            logging.exception("erreur pendant le calcul")
            contenu["resultat"] = {"calcule": False, "raison": "le calcul a échoué"}

    return JSONResponse(status_code=CODES_METIER_ET_HTTP[resultat["code"]], content=contenu)
