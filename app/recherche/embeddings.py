# transformer des textes en vecteurs (embeddings) avec un modèle en ligne
# un embedding : une liste de nombres qui représente le sens d'un texte ; deux textes au sens proche ont des vecteurs proches
import requests

from app.config import API_KEY, API_URL_EMBEDDING, MODELE_EMBEDDING, TIMEOUT_SECONDES


class RechercheIndisponible(Exception): # le modèle ne répond pas : on se rabat sur la recherche par mots
    pass


def calculer_vecteurs(textes, role):
    # vient de l'extérieur : des textes, et role : "query" (une question) ou "passage" (un texte à retrouver)
    # détermine ici : un vecteur par texte, dans le même ordre
    if not API_KEY:
        raise RechercheIndisponible("pas de clé OpenRouter")
    # choix métier : ce modèle demande "query: " ou "passage: " devant le texte
    corps = {"model": MODELE_EMBEDDING, "input": [f"{role}: {texte}" for texte in textes]}
    try:
        r = requests.post(API_URL_EMBEDDING, headers={"Authorization": f"Bearer {API_KEY}"}, json=corps, timeout=TIMEOUT_SECONDES)
        r.raise_for_status()
        donnees = sorted(r.json()["data"], key=lambda d: d["index"]) # index : la place du texte dans la liste envoyée
        vecteurs = [d["embedding"] for d in donnees]
    except (requests.exceptions.RequestException, KeyError, TypeError, ValueError) as e:
        raise RechercheIndisponible(str(e)) from e
    if len(vecteurs) != len(textes):
        raise RechercheIndisponible("le modèle n'a pas rendu un vecteur par texte")
    return vecteurs
