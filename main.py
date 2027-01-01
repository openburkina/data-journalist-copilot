#point d'entree de l'API
import logging
from pathlib import Path
from urllib.parse import quote, unquote

from fastapi import BackgroundTasks, Depends, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, FileResponse, Response
from pydantic import BaseModel

from app.calculateur import calculer
from app.bdd.depot import enregistrer_fiche, lire_fiche, lister_datasets, recuperer_catalogue, recuperer_infos_dataset
from app.bdd.depot_documents import ajouter_pdf, lister_documents, recuperer_chunks
from app.questions_documents import repondre_sur_documents
from app.tableaux_documents import corriger, dessiner_page, envoyer_au_depot, lire_tableaux
from app.recherche.datasets import chercher_datasets, preparer_catalogue
from app.orchestrateur import traitement_question
from app.validation.controle_precedent import verifier_precedent
from app.reponse import construire_reponse
from app.sauvegarde import construire_dataset
from app.proposition import proposer_transformations
from app import complement, lot
from app.export import exporter_dataset
from app.harmonisation import appliquer_harmonisation, colonnes_de_noms, proposer_harmonisation
from app.acces import AccesRefuse, exiger_acces, limiter_les_questions
from app.config import CODES_METIER_ET_HTTP

app = FastAPI()

# les routes qui ajoutent des données demandent le droit d'entrer (voir app/acces.py)
PROTEGE = [Depends(exiger_acces)]
# les routes qui appellent un modèle sont limitées quand l'application est en ligne
LIMITE = [Depends(limiter_les_questions)]

def repondre(resultat): # le code métier donne le code HTTP
    return JSONResponse(status_code=CODES_METIER_ET_HTTP[resultat["code"]], content=resultat)

@app.exception_handler(AccesRefuse)
def refuser_l_acces(request: Request, refus: AccesRefuse):
    return repondre({"code": refus.code, "message": refus.message, "reponse": refus.message}) # "reponse" : ce que l'écran affiche pour une question

PAGE = Path(__file__).parent / "static" / "index.html" # l'interface, dans app/static/

@app.get("/", include_in_schema=False) # http://127.0.0.1:8000/ affiche l'interface
def accueil():
    return FileResponse(PAGE)

class Demande(BaseModel): # ce que le client doit envoyer. FastAPI refuse tout seul (code 422) si la question manque ou si un champ n'a pas le bon type
    question: str
    dataset_id: int | None = None # facultatif : si le journaliste le donne, on interroge ce dataset. Sinon le LLM choisit dans le catalogue
    precedent: dict | None = None # la question d'avant et sa spec, revérifiées par le backend

@app.get("/datasets") # une requete GET sur /datasets appelle cette fonction
def liste_datasets():
    return lister_datasets()

# choix métier : la réponse montre au maximum 50 cases qui ont résisté, la liste complète est dans le journal
MAX_PROBLEMES_AFFICHES = 50

class Construction(BaseModel): # ce que le client envoie pour fabriquer un dataset
    nom: str # le nom du nouveau dataset
    demande: dict # la Transformation Spec telle quelle : elle est contrôlée ensuite, sans conversion de type

@app.post("/datasets/construire", dependencies=PROTEGE) # POST : la requête crée quelque chose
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

class Proposition(BaseModel): # ce que le client envoie pour demander une proposition
    dataset_id: int
    phrase: str # ex: "convertis les délais en jours"

@app.post("/datasets/proposer", dependencies=PROTEGE) # le LLM propose les opérations, rien n'est exécuté
def proposer(proposition: Proposition):
    resultat = proposer_transformations(proposition.dataset_id, proposition.phrase)
    return JSONResponse(status_code=CODES_METIER_ET_HTTP[resultat["code"]], content=resultat)

# HARMONISER LES NOMS (voir app/harmonisation.py) : choisir la colonne, voir les propositions, puis appliquer ce qui est coché

class ColonneDeNoms(BaseModel):
    colonne: str

class ChoixDesNoms(BaseModel): # ce que le journaliste a validé
    colonne: str
    version_vue: int # la version qu'il a regardée
    surs: bool = True # appliquer les regroupements sûrs
    acceptes: list[str] = [] # les clés des noms proches qu'il a cochés

@app.get("/datasets/{dataset_id}/noms", dependencies=PROTEGE)
def colonnes_a_harmoniser(dataset_id: int):
    return repondre(colonnes_de_noms(dataset_id))

@app.post("/datasets/{dataset_id}/noms/proposer", dependencies=PROTEGE) # rien n'est modifié
def proposer_les_noms(dataset_id: int, demande: ColonneDeNoms):
    try:
        resultat = proposer_harmonisation(dataset_id, demande.colonne)
    except Exception:
        logging.exception("erreur pendant la proposition des noms")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}
    return repondre(resultat)

@app.post("/datasets/{dataset_id}/noms/appliquer", dependencies=PROTEGE)
def appliquer_les_noms(dataset_id: int, choix: ChoixDesNoms):
    try:
        resultat = appliquer_harmonisation(dataset_id, choix.colonne, choix.version_vue, choix.surs, choix.acceptes)
    except Exception:
        logging.exception("erreur pendant l'harmonisation")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}
    return repondre(resultat)

# EXPORTER UN DATASET avec ses sources (voir app/export.py)
# choix métier : ouvert comme les questions, ce sont des données publiques

@app.get("/datasets/{dataset_id}/export")
def exporter(dataset_id: int, version: int | None = None):
    try:
        resultat = exporter_dataset(dataset_id, version)
    except Exception:
        logging.exception("erreur pendant l'export")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}
    if resultat["code"] != "succes":
        return repondre(resultat)
    # Content-Disposition : dit au navigateur d'enregistrer le fichier sous ce nom ; quote : les accents passent
    return Response(resultat["contenu"], media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(resultat['nom'])}"})

# LA FICHE D'UN DATASET (description, lien d'origine, licence, confidentiel, retiré)

class Fiche(BaseModel):
    description: str = ""
    lien_origine: str = ""
    licence: str = ""
    confidentiel: bool = False
    retire: bool = False
    valide: bool = False
    perime: bool = False

@app.get("/datasets/{dataset_id}/fiche")
def voir_la_fiche(dataset_id: int):
    return repondre(lire_fiche(dataset_id))

@app.post("/datasets/{dataset_id}/fiche", dependencies=PROTEGE)
def changer_la_fiche(dataset_id: int, fiche: Fiche):
    return repondre(enregistrer_fiche(dataset_id, **fiche.model_dump())) # ** : chaque champ devient un argument

# LA RECHERCHE par le sens (voir app/recherche/)

class Sujet(BaseModel):
    sujet: str

@app.post("/datasets/rechercher", dependencies=LIMITE)
def rechercher(demande: Sujet):
    try:
        resultat = chercher_datasets(demande.sujet)
    except Exception:
        logging.exception("erreur pendant la recherche de datasets")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}
    return repondre(resultat)

# LE DEPOT EN MASSE (voir app/lot.py) : créer le dépôt, envoyer les fichiers un par un, analyser, puis accepter groupe par groupe

@app.post("/lots", dependencies=PROTEGE)
def nouveau_lot():
    return repondre(lot.creer_lot())

@app.post("/lots/{lot_id}/fichiers", dependencies=PROTEGE) # un fichier par requête : le corps de la requête est le fichier lui-même
async def deposer_fichier(lot_id: str, request: Request):
    # vient de l'extérieur : le fichier (corps de la requête) et son nom (en-tête X-Nom-Fichier)
    if int(request.headers.get("content-length", 0)) > lot.TAILLE_MAX:
        return repondre({"code": "clarification", "message": "fichier de plus de 50 Mo"})
    nom = unquote(request.headers.get("x-nom-fichier", "")) # unquote : "%C3%A9" redevient "é"
    return repondre(lot.ajouter_fichier(lot_id, nom, await request.body()))

@app.post("/lots/{lot_id}/analyser", dependencies=PROTEGE)
def analyser(lot_id: str, taches: BackgroundTasks):
    resultat = lot.demarrer_analyse(lot_id)
    if resultat["code"] == "succes": # l'analyse continue après la réponse, le client suit avec GET /lots/{lot_id}
        taches.add_task(lot.analyser_lot, lot_id)
    return repondre(resultat)

@app.get("/lots/{lot_id}", dependencies=PROTEGE)
def etat_du_lot(lot_id: str):
    return repondre(complement.etat_pour_l_ecran(lot_id))

class Acceptation(BaseModel): # ce que le responsable envoie pour accepter un groupe
    nom: str
    source: str
    periode: str = ""

@app.post("/lots/{lot_id}/groupes/{numero}/creer", dependencies=PROTEGE)
def creer_depuis_le_lot(lot_id: str, numero: int, acceptation: Acceptation):
    try:
        resultat = lot.creer_dataset_du_groupe(lot_id, numero, acceptation.nom, acceptation.source, acceptation.periode)
    except Exception:
        logging.exception("erreur pendant la création du dataset du lot")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}
    return repondre(resultat)

class Complement(BaseModel): # ce que le responsable envoie pour ajouter un groupe à un dataset existant
    dataset_id: int
    periode: str = ""
    garder_presentes: bool = False # ajouter aussi les lignes déjà présentes
    confirmer: bool = False # False : seulement l'aperçu
    version_vue: int | None = None

@app.post("/lots/{lot_id}/groupes/{numero}/completer", dependencies=PROTEGE)
def completer_depuis_le_lot(lot_id: str, numero: int, demande: Complement):
    try:
        resultat = complement.completer_dataset(lot_id, numero, demande.dataset_id, demande.periode,
                                                demande.garder_presentes, demande.confirmer, demande.version_vue)
    except Exception:
        logging.exception("erreur pendant l'ajout au dataset")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}
    return repondre(resultat)


@app.post("/documents", dependencies=PROTEGE) # déposer un PDF : le corps de la requête est le fichier
async def deposer_un_document(request: Request):
    # vient de l'extérieur : le fichier, et les en-têtes X-Nom-Fichier, X-Source, X-Periode
    if int(request.headers.get("content-length", 0)) > lot.TAILLE_MAX:
        return repondre({"code": "clarification", "message": "fichier de plus de 50 Mo"})
    entetes = {nom: unquote(request.headers.get(nom, "")) for nom in ("x-nom-fichier", "x-source", "x-periode")} # unquote : "%C3%A9" redevient "é"
    contenu = await request.body()
    try:
        # run_in_threadpool : la lecture du PDF se fait à côté, le serveur continue de répondre aux autres
        resultat = await run_in_threadpool(ajouter_pdf, entetes["x-nom-fichier"], contenu, entetes["x-source"], entetes["x-periode"] or None)
    except Exception:
        logging.exception("erreur pendant le dépôt d'un document")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}
    return repondre(resultat)

# LES TABLEAUX D'UN PDF (voir app/tableaux_documents.py) : lire, relire case par case, envoyer au dépôt

def sans_planter(action, *arguments): # une erreur imprévue est notée, le client ne voit pas les détails
    try:
        return action(*arguments)
    except Exception:
        logging.exception(f"erreur pendant {action.__name__}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}

@app.get("/documents/{document_id}/pages/{numero}") # l'image d'une page
def image_de_la_page(document_id: int, numero: int):
    resultat = sans_planter(dessiner_page, document_id, numero)
    if resultat["code"] != "succes":
        return repondre(resultat)
    return Response(resultat["contenu"], media_type="image/png", headers={"Cache-Control": "max-age=3600"})

@app.post("/documents/{document_id}/tableaux", dependencies=PROTEGE)
def tableaux_du_document(document_id: int):
    return repondre(sans_planter(lire_tableaux, document_id))

class Correction(BaseModel):
    table: str # "marches" ou "soumissionnaires"
    numero: int
    colonne: str
    valeur: str | None = None # None : la case est confirmée telle quelle
    semblables: bool = False # True : confirmer aussi les doutes semblables du même marché

@app.post("/documents/{document_id}/tableaux/corriger", dependencies=PROTEGE)
def corriger_un_tableau(document_id: int, c: Correction):
    return repondre(sans_planter(corriger, document_id, c.table, c.numero, c.colonne, c.valeur, c.semblables))

@app.post("/documents/{document_id}/tableaux/envoyer", dependencies=PROTEGE)
def envoyer_les_tableaux(document_id: int):
    return repondre(sans_planter(envoyer_au_depot, document_id))

class QuestionDocuments(BaseModel):
    question: str
    document_id: int | None = None # None = tous les documents

@app.post("/documents/question", dependencies=LIMITE) # ouvert comme les questions sur les datasets
def question_aux_documents(demande: QuestionDocuments):
    try:
        resultat = repondre_sur_documents(demande.question, demande.document_id)
    except Exception:
        logging.exception("erreur pendant la question sur les documents")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}
    return repondre(resultat)

@app.get("/documents") # les PDF deposes dans le depot
def liste_documents():
    return lister_documents()

@app.get("/documents/{document_id}/chunks") # le texte d'un document, decoupe. ?page=3 pour une seule page
def chunks_du_document(document_id: int, page: int | None = None): # FastAPI refuse tout seul (422) si document_id n'est pas un entier
    resultat = recuperer_chunks(document_id, page)
    return JSONResponse(status_code=CODES_METIER_ET_HTTP[resultat["code"]], content=resultat)

@app.post("/question", dependencies=LIMITE)
def poser_question(demande: Demande):
    # 1. on recupere le catalogue : un seul dataset si le journaliste l'a choisi, sinon tous les datasets du depot
    catalogue = recuperer_catalogue(demande.dataset_id)

    # 2. si ca echoue, on s'arrete ici avec ce code. Sinon le LLM choisit le dataset (s'il y en a plusieurs) et propose une spec, validee par le backend
    if catalogue["code"] != "succes":
        resultat = catalogue
    else:
        # seuls les datasets proches de la question sont montrés au LLM (et jamais un dataset retiré)
        spec_avant = (demande.precedent or {}).get("spec")
        a_garder = spec_avant.get("dataset_id") if isinstance(spec_avant, dict) else None
        visibles = preparer_catalogue(demande.question, catalogue["catalogue"], demande.dataset_id, a_garder)
        if not visibles:
            resultat = {"code": "clarification", "message": "ce dataset a été retiré" if demande.dataset_id else "aucun dataset disponible"}
        else:
            resultat = traitement_question(demande.question, visibles, verifier_precedent(demande.precedent, visibles))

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
    if "jointure" in resultat: # le journaliste pourra reunir les deux datasets
        contenu["jointure"] = resultat["jointure"]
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


from app.plan import construire_plan


class SujetDuPlan(BaseModel):
    sujet: str


@app.post("/datasets/plan", dependencies=LIMITE) # le plan de données d'un sujet (voir app/plan.py)
def plan_de_donnees(demande: SujetDuPlan):
    try:
        resultat = construire_plan(demande.sujet)
    except Exception:
        logging.exception("erreur pendant le plan de données")
        resultat = {"code": "indisponible", "message": "service momentanément indisponible"}
    return repondre(resultat)
