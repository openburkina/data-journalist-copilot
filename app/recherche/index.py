# ranger les vecteurs et retrouver les textes les plus proches d'une question
# sert aux chunks des documents ("chunk") et aux fiches des datasets ("dataset")
import collections
import functools
import hashlib
import logging
import math
import re

import numpy as np
from sqlalchemy import text

from app.bdd.connexion import fabrique_session, moteur
from app.bdd.models import Base, Vecteur
from app.config import MODELE_EMBEDDING, TEXTES_PAR_ENVOI
from app.noms import sans_accents
from app.recherche.embeddings import RechercheIndisponible, calculer_vecteurs

# des mots trop courants pour dire de quoi parle un texte (recherche par mots)
MOTS_VIDES = {"les", "des", "une", "sur", "que", "qui", "quoi", "pour", "par", "dans", "aux", "est", "sont", "avec", "mes",
              "ses", "leur", "quel", "quels", "quelle", "quelles", "veux", "voir", "savoir", "comment", "combien", "cette", "ces"}


def assurer_la_table():
    Base.metadata.create_all(moteur, tables=[Vecteur.__table__]) # créée la première fois, sans toucher aux autres


@functools.lru_cache # lru_cache : la réponse est calculée une fois puis gardée
def pgvector_disponible():
    # détermine ici : True si la base est PostgreSQL avec l'extension pgvector (elle calcule les distances elle-même)
    if moteur.dialect.name != "postgresql":
        return False
    try:
        with moteur.begin() as connexion:
            connexion.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        return True
    except Exception as e: # pgvector pas installé sur ce serveur : Python fera le calcul
        logging.info(f"pgvector indisponible, le calcul se fait en Python : {e}")
        return False


def empreinte_du_texte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def indexer(objet, textes):
    # vient de l'extérieur : la sorte d'objet, et textes : {numéro de l'objet: son texte}
    # détermine ici : les vecteurs qui manquent (ou dont le texte a changé), calculés et rangés
    assurer_la_table()
    with fabrique_session() as session:
        rangs = session.query(Vecteur.objet_id, Vecteur.empreinte_texte).filter(
            Vecteur.objet == objet, Vecteur.modele == MODELE_EMBEDDING, Vecteur.objet_id.in_(list(textes))).all()
    connus = dict(rangs)
    manquants = [i for i, texte in textes.items() if connus.get(i) != empreinte_du_texte(texte)]

    for debut in range(0, len(manquants), TEXTES_PAR_ENVOI):
        paquet = manquants[debut:debut + TEXTES_PAR_ENVOI]
        vecteurs = calculer_vecteurs([textes[i] for i in paquet], "passage")
        with fabrique_session() as session: # un commit par paquet : ce qui est fait reste, même si la suite échoue
            session.query(Vecteur).filter(Vecteur.objet == objet, Vecteur.modele == MODELE_EMBEDDING,
                                          Vecteur.objet_id.in_(paquet)).delete()
            for i, vecteur in zip(paquet, vecteurs):
                session.add(Vecteur(objet=objet, objet_id=i, modele=MODELE_EMBEDDING,
                                    empreinte_texte=empreinte_du_texte(textes[i]), valeurs=vecteur))
            session.commit()
    return len(manquants)


def plus_proches(objet, question, ids, k):
    # vient de l'extérieur : la sorte d'objet, le vecteur de la question, les objets permis et combien on en veut
    # détermine ici : [(numéro, proximité)] du plus proche au moins proche. Proximité = cosinus, 1 = même direction
    with fabrique_session() as session:
        if pgvector_disponible():
            # <=> (pgvector) : la distance cosinus entre deux vecteurs ; 1 - distance = la proximité
            requete = text("SELECT objet_id, 1 - (CAST(CAST(valeurs AS text) AS vector) <=> CAST(:question AS vector)) AS proximite "
                           "FROM vecteur WHERE objet = :objet AND modele = :modele AND objet_id = ANY(:ids) "
                           "ORDER BY proximite DESC LIMIT :k")
            lignes = session.execute(requete, {"question": str(list(question)), "objet": objet,
                                               "modele": MODELE_EMBEDDING, "ids": ids, "k": k}).all()
            return [(ligne.objet_id, float(ligne.proximite)) for ligne in lignes]

        lignes = session.query(Vecteur.objet_id, Vecteur.valeurs).filter(
            Vecteur.objet == objet, Vecteur.modele == MODELE_EMBEDDING, Vecteur.objet_id.in_(ids)).all()
    if not lignes:
        return []
    matrice = np.array([valeurs for _, valeurs in lignes], dtype=float) # une ligne par texte
    cible = np.array(question, dtype=float)
    # le cosinus : le produit des deux vecteurs divisé par leurs longueurs
    longueurs = np.linalg.norm(matrice, axis=1) * np.linalg.norm(cible)
    proximites = matrice @ cible / np.where(longueurs == 0, 1, longueurs)
    classement = sorted(zip((i for i, _ in lignes), proximites.tolist()), key=lambda paire: -paire[1])
    return classement[:k]


def mots_utiles(texte):
    # détermine ici : les mots d'un texte, sans accents ni majuscules, sans les mots courants ni le "s" du pluriel
    return [mot.rstrip("s") for mot in re.findall(r"[a-z0-9]+", sans_accents(texte))
            if (len(mot) >= 3 or mot.isdigit()) and mot not in MOTS_VIDES]


def par_mots(textes, question, k):
    # vient de l'extérieur : les textes, la question et combien on en veut
    # détermine ici : les textes qui partagent des mots avec la question ; un mot rare compte plus qu'un mot fréquent
    cherches = set(mots_utiles(question))
    comptes = {i: collections.Counter(mots_utiles(texte)) for i, texte in textes.items()}
    rarete = {mot: math.log(1 + len(textes) / n) for mot in cherches
              if (n := sum(mot in compte for compte in comptes.values()))} # := : calcule n et le garde
    scores = [(i, sum(poids for mot, poids in rarete.items() if mot in compte)) for i, compte in comptes.items()]
    return sorted([paire for paire in scores if paire[1] > 0], key=lambda paire: -paire[1])[:k]


def classer(objet, textes, question, k):
    # vient de l'extérieur : la sorte d'objet, les textes candidats {numéro: texte}, la question et combien on en veut
    # détermine ici : ([(numéro, score)], méthode) ; méthode "sens" (vecteurs) ou "mots" si le modèle ne répond pas
    if not textes:
        return [], "sens"
    try:
        indexer(objet, textes)
        question_en_vecteur = calculer_vecteurs([question], "query")[0]
        return plus_proches(objet, question_en_vecteur, list(textes), k), "sens"
    except RechercheIndisponible as e:
        logging.warning(f"recherche par le sens indisponible, recherche par mots : {e}")
        return par_mots(textes, question, k), "mots"
