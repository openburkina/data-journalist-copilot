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

#constantes dans app/reponse.py
CODES_POSSIBLE = ["succes","clarification","indisponible","question_refusee","quotas_requetes_atteint"]

logging.basicConfig(
    filename="app.log",                                   # sinon : affichage dans le terminal
    level=logging.INFO,
    encoding="utf-8",
    format="%(asctime)s %(levelname)s %(message)s",
)
