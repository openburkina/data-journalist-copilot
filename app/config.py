#majuscule est une convention python pour les constantes
import logging
import os
from dotenv import load_dotenv

load_dotenv() # Ajoute le content de .env a la var d'env




#constantes dans llm/appel_llm
MAX_LONGUEUR_QUESTION = 500
API_URL= "https://openrouter.ai/api/v1/chat/completions"
API_KEY = os.getenv("OPENROUTER_API_KEY") # Recup depuis la var d'env
MODELE_LLM="nvidia/nemotron-3-ultra-550b-a55b:free"
TIMEOUT_SECONDES=30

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

