#majuscule est une convention python pour les constantes
import logging
import os
from dotenv import load_dotenv

load_dotenv() # Ajoute le content de .env a la var d'env




#constantes dans llm/appel_llm
# choix métier : une question de 500 caractères au maximum
MAX_LONGUEUR_QUESTION = 500
API_URL= "https://openrouter.ai/api/v1/chat/completions"
API_KEY = os.getenv("OPENROUTER_API_KEY") # Recup depuis la var d'env
# choix métier : le routeur gratuit d'OpenRouter ; LIMITE : le modèle réellement appelé peut changer
MODELE_LLM="openrouter/free"
TIMEOUT_SECONDES=30

#constantes dans app/documents/nettoyage.py
SEUIL_REPETITION = 0.5 # un paragraphe present sur au moins la moitie des pages est un en-tete ou un pied de page
MIN_PAGES_REPETITION = 3 # en dessous de 3 pages, on ne peut pas savoir ce qui se repete
LONGUEUR_MAX_REPETE = 150 # un long paragraphe qui se repete est du vrai contenu, on le garde

#constantes dans app/documents/decoupage.py
TAILLE_MAX_CHUNK = 1000 # nombre de caracteres maximum dans un chunk

#constantes dans app/bdd/connexion.py
URL_BDD = os.getenv("URL_BDD", "sqlite:///depot.db") # par defaut un fichier sqlite, on pourra mettre postgresql dans .env

#constantes dans app/reponse.py
CODES_METIER_ET_HTTP = {
    "succes": 200,
    "clarification": 400,
    "indisponible": 500,
    "question_refusee": 400,
    "quotas_requetes_atteint": 429,
}




#
logging.basicConfig(
    filename="app.log",                                   # sinon : affichage dans le terminal (si on ne fait pas la config)
    level=logging.INFO,
    encoding="utf-8",
    format="%(asctime)s %(levelname)s %(message)s",
)

