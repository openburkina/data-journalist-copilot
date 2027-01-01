# trouver les datasets qui parlent d'une question, et préparer ce que le LLM en voit
import logging

import pandas as pd

from app.bdd.connexion import fabrique_session, moteur
from app.bdd.depot import lire_fiches, recuperer_catalogue
from app.bdd.models import ApercuVersion, Base
from app.config import COLONNES_ORIGINE, DATASETS_PRESELECTIONNES, LIGNES_APERCU, LONGUEUR_VALEUR_APERCU
from app.recherche.index import classer
from app.sauvegarde import derniere_version, lire_tableau
from app.validation.controle_question import controle_question


def apercu(dataset_id):
    # vient de l'extérieur : dataset_id
    # détermine ici : les 3 lignes les mieux remplies de sa dernière version, gardées en base après la première lecture
    Base.metadata.create_all(moteur, tables=[ApercuVersion.__table__])
    infos = derniere_version(dataset_id)
    with fabrique_session() as session:
        garde = session.query(ApercuVersion).filter_by(version_id=infos["version_id"]).first()
        if garde is not None:
            return garde.lignes
    try:
        tableau = lire_tableau(infos)
    except OSError as e:
        logging.warning(f"aperçu impossible : {e}")
        return []

    # choix métier : les contacts (téléphones, personnes) et les colonnes d'origine ne sont jamais montrés
    colonnes = [c for c in tableau.columns if "contact" not in str(c).casefold() and c not in COLONNES_ORIGINE]
    tableau = tableau[colonnes].dropna(axis=1, how="all")
    # notna().sum(axis=1) : le nombre de cases remplies de chaque ligne ; stable : à égalité, l'ordre du fichier
    mieux_remplies = tableau.notna().sum(axis=1).sort_values(ascending=False, kind="stable").index[:LIGNES_APERCU]
    lignes = [{str(c): str(v)[:LONGUEUR_VALEUR_APERCU] for c, v in tableau.loc[i].items() if pd.notna(v)} for i in mieux_remplies]

    with fabrique_session() as session:
        session.merge(ApercuVersion(version_id=infos["version_id"], lignes=lignes)) # merge : ajoute, ou remplace
        session.commit()
    return lignes


def texte_du_dataset(entree, confidentiel):
    # vient de l'extérieur : un dataset du catalogue
    # détermine ici : le texte qui résume de quoi il parle, c'est lui qui est transformé en vecteur
    morceaux = [entree["nom"], entree.get("description", ""), f"Source : {entree['source']}",
                "Colonnes : " + ", ".join(c for c in entree["colonnes"] if c not in COLONNES_ORIGINE)]
    if not confidentiel: # un dataset confidentiel : seuls son nom et ses colonnes sortent
        valeurs = dict.fromkeys(v for ligne in apercu(entree["dataset_id"]) for v in ligne.values()) # sans les répétitions
        morceaux.append("Exemples : " + ", ".join(valeurs))
    return ". ".join(m for m in morceaux if m)


def classer_les_datasets(question, catalogue, fiches, combien):
    # détermine ici : ([(dataset_id, score)], méthode) pour les datasets du catalogue
    textes = {e["dataset_id"]: texte_du_dataset(e, fiches.get(e["dataset_id"], {}).get("confidentiel", False)) for e in catalogue}
    return classer("dataset", textes, question, combien)


def preparer_catalogue(question, catalogue, dataset_choisi=None, a_garder=None):
    # vient de l'extérieur : la question, le catalogue et le dataset choisi par le journaliste (None = tous)
    # détermine ici : les datasets que le LLM a le droit de voir, avec quelques lignes d'exemple

    # 1. les datasets retirés ne sont plus proposés
    fiches = lire_fiches()
    catalogue = [e for e in catalogue if not fiches.get(e["dataset_id"], {}).get("retire")]

    # 2. PRÉSÉLECTION : avec beaucoup de datasets, seuls les plus proches de la question sont gardés
    if dataset_choisi is None and len(catalogue) > DATASETS_PRESELECTIONNES:
        try:
            controle_question(question) # une question vide ou trop longue sera refusée ensuite : pas de recherche
        except ValueError:
            return catalogue[:DATASETS_PRESELECTIONNES]
        classement, methode = classer_les_datasets(question, catalogue, fiches, DATASETS_PRESELECTIONNES)
        gardes = {dataset_id for dataset_id, _ in classement}
        # choix métier : si la recherche par mots ne trouve rien, le LLM voit tout plutôt que rien
        if gardes:
            catalogue = [e for e in catalogue if e["dataset_id"] in gardes or e["dataset_id"] == a_garder] # a_garder : le dataset de la question d'avant
        logging.info(f"présélection ({methode}) : {sorted(gardes)}")

    # 3. quelques lignes d'exemple, pour que le LLM écrive les bonnes valeurs dans les filtres
    for entree in catalogue:
        if not fiches.get(entree["dataset_id"], {}).get("confidentiel"):
            entree["exemples"] = apercu(entree["dataset_id"])
    return catalogue


def chercher_datasets(sujet):
    # vient de l'extérieur : le sujet écrit par le journaliste
    # détermine ici : les datasets proposés, du plus proche au moins proche
    try:
        sujet = controle_question(sujet)
    except ValueError as e:
        return {"code": "question_refusee", "message": str(e)}
    catalogue = recuperer_catalogue()
    if catalogue["code"] != "succes":
        return catalogue
    fiches = lire_fiches()
    visibles = [e for e in catalogue["catalogue"] if not fiches.get(e["dataset_id"], {}).get("retire")]
    classement, methode = classer_les_datasets(sujet, visibles, fiches, DATASETS_PRESELECTIONNES)
    return {"code": "succes", "methode": methode, "propositions": [{"dataset_id": i, "score": round(s, 3)} for i, s in classement]}
