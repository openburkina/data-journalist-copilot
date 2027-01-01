#majuscule est une convention python pour les constantes
import logging
import os
from dotenv import load_dotenv

load_dotenv() # Ajoute le content de .env a la var d'env




#------constantes dans llm/appel_llm

# choix métier : une question de 500 caractères au maximum
MAX_LONGUEUR_QUESTION = 500

API_URL= "https://openrouter.ai/api/v1/chat/completions"
API_KEY = os.getenv("OPENROUTER_API_KEY") # Recup depuis la var d'env
# choix métier : 2000 tokens au maximum, certains modèles gratuits réfléchissent avant d'écrire la spec
MAX_TOKENS_SPEC = 2000

# choix métier : le routeur gratuit d'OpenRouter ; LIMITE : le modèle réellement appelé peut changer
MODELE_LLM="openrouter/free"
TIMEOUT_SECONDES=30


#-------constantes dans app/documents/nettoyage.py
SEUIL_REPETITION = 0.5 # un paragraphe present sur au moins la moitie des pages est un en-tete ou un pied de page
MIN_PAGES_REPETITION = 3 # en dessous de 3 pages, on ne peut pas savoir ce qui se repete
LONGUEUR_MAX_REPETE = 150 # un long paragraphe qui se repete est du vrai contenu, on le garde

#---------constantes dans app/documents/decoupage.py
TAILLE_MAX_CHUNK = 1000 # nombre de caracteres maximum dans un chunk

#----------constantes dans app/lot.py, app/constructeur.py et app/export.py
# les colonnes ajoutées par le programme à un dataset fabriqué à partir de fichiers : d'où vient chaque ligne
COLONNES_ORIGINE = ["Fichier d'origine", "Feuille d'origine", "Ligne d'origine"]

#-----------constantes dans app/recherche/ (recherche par le sens) et app/questions_documents.py
API_URL_EMBEDDING = "https://openrouter.ai/api/v1/embeddings"
# choix métier : un modèle gratuit qui connaît le français ; LIMITE : son éditeur (NVIDIA) enregistre les textes envoyés
MODELE_EMBEDDING = os.getenv("MODELE_EMBEDDING", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2") # "sentence-transformers/..." = sur ce PC
TEXTES_PAR_ENVOI = 32 # nombre de textes envoyés en une requête au modèle
# choix métier : au-delà de 5 datasets, seuls les 5 plus proches de la question sont montrés au LLM
DATASETS_PRESELECTIONNES = 5
LIGNES_APERCU = 3 # choix métier : 3 lignes d'exemple par dataset envoyées au LLM
LONGUEUR_VALEUR_APERCU = 60
EXTRAITS_PAR_QUESTION = 5 # choix métier : 5 passages de documents envoyés au LLM pour une question

#---------constantes dans app/bdd/connexion.py
URL_BDD = os.getenv("URL_BDD", "sqlite:///depot.db") # par defaut un fichier sqlite, on pourra mettre postgresql dans .env
# les hébergeurs donnent une adresse en "postgres://" ou "postgresql://" : on précise le pilote installé, psycopg2
# (depuis SQLAlchemy 2.1, "postgresql://" tout seul désigne un autre pilote, qui n'est pas dans requirements.txt)
for debut in ("postgres://", "postgresql://"):
    if URL_BDD.startswith(debut):
        URL_BDD = "postgresql+psycopg2://" + URL_BDD.removeprefix(debut)

#----------constantes pour la mise en ligne (voir MISE_EN_LIGNE.md)
# "1" : une copie de chaque fichier est gardée en base, pour les hébergeurs qui effacent le disque
GARDER_FICHIERS_EN_BASE = os.getenv("GARDER_FICHIERS_EN_BASE", "") == "1"
# choix métier : en ligne, chaque question coûte une requête au quota gratuit ; 0 = pas de limite (sur ton ordinateur)
QUESTIONS_PAR_HEURE = int(os.getenv("QUESTIONS_PAR_HEURE", "0")) # pour tous les visiteurs ensemble
# choix métier : quand la limite est activée, un même visiteur a droit à 10 questions par heure
QUESTIONS_PAR_HEURE_PAR_VISITEUR = int(os.getenv("QUESTIONS_PAR_HEURE_PAR_VISITEUR", "10"))

#constantes dans app/reponse.py
CODES_METIER_ET_HTTP = {
    "succes": 200,
    "clarification": 400,
    "indisponible": 500,
    "question_refusee": 400,
    "quotas_requetes_atteint": 429,
    "mot_de_passe": 401,
    "acces_interdit": 403,
}

#------constantes dans app/acces.py
# le mot de passe pour ajouter des données (dépôt, constructeur), écrit dans .env, jamais dans le code
MOT_DE_PASSE_ADMIN = os.getenv("MOT_DE_PASSE_ADMIN", "")




#
logging.basicConfig(
    filename="app.log",                                   # sinon : affichage dans le terminal (si on ne fait pas la config)
    level=logging.INFO,
    encoding="utf-8",
    format="%(asctime)s %(levelname)s %(message)s",
)

