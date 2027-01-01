# transformer des textes en vecteurs (embeddings) avec un modèle en ligne
# un embedding : une liste de nombres qui représente le sens d'un texte ; deux textes au sens proche ont des vecteurs proches
import functools

import numpy as np
import requests

from app.config import API_KEY, API_URL_EMBEDDING, MODELE_EMBEDDING, TIMEOUT_SECONDES


class RechercheIndisponible(Exception): # le modèle ne répond pas : on se rabat sur la recherche par mots
    pass


@functools.lru_cache # le modèle est chargé une seule fois, puis gardé en mémoire
def modele_local():
    from fastembed import TextEmbedding # importé ici : l'application démarre même sans cette bibliothèque
    return TextEmbedding(model_name=MODELE_EMBEDDING, cache_dir="modeles") # téléchargé au premier usage


def morceaux(texte):
    # ce modèle ne lit que le début d'un texte long (128 tokens) : on le coupe en morceaux d'environ 400 caractères
    parties = [""]
    for mot in texte.split():
        if parties[-1] and len(parties[-1]) + len(mot) >= 400:
            parties.append("")
        parties[-1] += " " + mot
    return parties


def calculer_en_local(textes):
    # vient de l'extérieur : des textes
    # détermine ici : un vecteur par texte, la moyenne des vecteurs de ses morceaux
    try:
        vecteurs = []
        for texte in textes:
            vecteurs.append(np.mean(list(modele_local().embed(morceaux(texte))), axis=0).tolist())
        return vecteurs
    except Exception as e: # bibliothèque absente, téléchargement impossible, mémoire : repli sur les mots
        raise RechercheIndisponible(str(e)) from e


def calculer_vecteurs(textes, role):
    # vient de l'extérieur : des textes, et role : "query" (une question) ou "passage" (un texte à retrouver)
    # détermine ici : un vecteur par texte, dans le même ordre
    if MODELE_EMBEDDING.startswith("sentence-transformers/"):
        return calculer_en_local(textes)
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


if __name__ == "__main__": # essai réel : python -m app.recherche.embeddings
    question, proche, loin = calculer_vecteurs(["avis d'appel d'offres", "annonce d'un marché public", "recette du riz gras"], "passage")
    cos = lambda a, b: float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
    print("proche :", round(cos(question, proche), 2), "| loin :", round(cos(question, loin), 2))
