# harmoniser les noms d'une colonne : montrer les écritures d'un même nom, puis créer la version suivante du dataset
# le programme propose (voir noms.py), le journaliste valide, et l'ancienne version est gardée
import logging
import os
from datetime import datetime

import pandas as pd
from sqlalchemy import inspect

from app.bdd.connexion import fabrique_session
from app.bdd.depot import enregistrer_fichier
from app.bdd.models import Dataset, TransformationLot, VersionDataset
from app.constructeur import appliquer_transformations
from app.lot import COLONNES_ORIGINE, VERROU_CREATION
from app.modele_spec import type_de_colonne
from app.noms import TITRES_DE_NOMS, cle_stricte, proposer_groupes
from app.sauvegarde import DOSSIER_RESULTATS, derniere_version, ecrire_excel, lire_tableau



def colonnes_de_noms(dataset_id):
    # vient de l'extérieur : dataset_id
    # détermine ici : les colonnes de texte qu'on peut harmoniser, les colonnes de noms d'abord
    with fabrique_session() as session:
        version = session.query(VersionDataset).filter_by(dataset_id=dataset_id).order_by(VersionDataset.numero.desc()).first()
        if version is None:
            return {"code": "clarification", "message": "ce dataset n'existe pas"}
        colonnes = dict(version.colonnes)
    textes = [nom for nom, genre in colonnes.items()
              if type_de_colonne(genre) == "texte" and nom not in COLONNES_ORIGINE and "contact" not in nom.casefold()]
    # sorted avec une clé True/False : False passe avant True, donc les colonnes de noms sont devant
    textes.sort(key=lambda nom: not any(mot in nom.casefold() for mot in TITRES_DE_NOMS))
    return {"code": "succes", "colonnes": textes}


def lire_la_colonne(dataset_id, colonne):
    # vient de l'extérieur : le dataset et la colonne choisie
    # détermine ici : (infos de la dernière version, tableau) ou le message qui dit pourquoi ce n'est pas possible
    colonnes = colonnes_de_noms(dataset_id)
    if colonnes["code"] != "succes":
        return colonnes, None, None
    if colonne not in colonnes["colonnes"]:
        return {"code": "clarification", "message": "cette colonne n'existe pas ou n'est pas du texte"}, None, None
    infos = derniere_version(dataset_id)
    try:
        # dtype=object : chaque case reste telle qu'elle est écrite (le texte "001" ne devient pas le nombre 1)
        tableau = lire_tableau(infos, dtype=object)
    except OSError as e:
        logging.error(f"harmonisation : {e}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}, None, None
    return {"code": "succes"}, infos, tableau


def proposer_harmonisation(dataset_id, colonne):
    # vient de l'extérieur : le dataset et la colonne des noms
    # détermine ici : les regroupements proposés. Rien n'est modifié ni enregistré
    etat, infos, tableau = lire_la_colonne(dataset_id, colonne)
    if etat["code"] != "succes":
        return etat
    unites, groupes = proposer_groupes(tableau[colonne])

    surs = [{"nom": u["nom"], "lignes": u["lignes"],
             "ecritures": [[ecriture, lignes] for ecriture, lignes in u["ecritures"].most_common()]}
            # any : un seul nom mal écrit suffit (ex : un numéro de téléphone collé au nom)
            for u in unites if any(ecriture != u["nom"] for ecriture in u["ecritures"])]
    a_verifier = [{"nom": g["chef"]["nom"], "lignes": g["chef"]["lignes"],
                   # round : 0.956 ----> 96 (le score de correspondance montré au journaliste)
                   "membres": [{"cle": u["cle"], "nom": u["nom"], "lignes": u["lignes"], "score": round(score * 100), "raison": raison}
                               for u, score, raison in g["membres"]]}
                  for g in groupes if g["membres"]]
    a_verifier.sort(key=lambda g: -(g["lignes"] + sum(m["lignes"] for m in g["membres"])))
    return {
        "code": "succes", "colonne": colonne, "version_vue": infos["numero"],
        "ecritures": sum(len(u["ecritures"]) for u in unites), # le nombre d'écritures différentes aujourd'hui
        "noms_surs": len({u["nom"] for u in unites}), # ce qu'il en reste après les regroupements sûrs
        "surs": surs, "a_verifier": a_verifier,
    }


def correspondances_choisies(unites, groupes, surs, acceptes):
    # vient de l'extérieur : les propositions, et le choix du journaliste (les sûrs oui/non, les clés des noms acceptés)
    # détermine ici : {écriture dans le fichier : nom retenu}
    cible = {}
    if surs:
        for unite in unites:
            # choix métier : le nom retenu est gardé même sans variante, ex : "Sofatu Sarl" reçu plus tard deviendra "SOFATU SARL"
            for ecriture in [*unite["ecritures"], unite["nom"]]:
                cible[ecriture] = unite["nom"]
    for groupe in groupes:
        choisis = [u for u, _, _ in groupe["membres"] if u["cle"] in acceptes]
        if choisis: # accepter "B est A" réunit toutes les écritures de A et de B sous le nom de A
            for unite in [groupe["chef"], *choisis]:
                for ecriture in [*unite["ecritures"], unite["nom"]]:
                    cible[ecriture] = groupe["chef"]["nom"]
    return cible


def journal_du_depot(version_id):
    # vient de l'extérieur : version_id
    # détermine ici : le journal de dépôt de cette version, None si elle ne vient pas d'un dépôt de fichiers
    with fabrique_session() as session:
        if not inspect(session.get_bind()).has_table(TransformationLot.__tablename__):
            return None
        journal = session.query(TransformationLot).filter_by(version_resultat_id=version_id).first()
        if journal is None:
            return None
        return {cle: getattr(journal, cle) for cle in ("entrees", "renommages", "operations", "problemes", "lignes_retirees")}


def appliquer_harmonisation(dataset_id, colonne, version_vue, surs, acceptes):
    # vient de l'extérieur : le dataset, la colonne, la version montrée au journaliste et ce qu'il a coché
    # détermine ici : la nouvelle version du dataset, ou le message qui dit pourquoi elle n'est pas créée
    with VERROU_CREATION: # un double clic ne crée pas deux versions
        etat, infos, tableau = lire_la_colonne(dataset_id, colonne)
        if etat["code"] != "succes":
            return etat
        if infos["numero"] != version_vue:
            return {"code": "clarification", "message": "le dataset a changé depuis la proposition, refaites-la"}
        # les propositions sont recalculées ici : on n'applique que des regroupements que le programme a proposés
        unites, groupes = proposer_groupes(tableau[colonne])
        mapping = correspondances_choisies(unites, groupes, surs, set(acceptes))
        if not mapping:
            return {"code": "clarification", "message": "aucun regroupement choisi"}

        operation = {"operation": "harmonize_entities", "column": colonne, "mapping": mapping}
        resultat, _ = appliquer_transformations(tableau, [operation])
        avant, apres = tableau[colonne].dropna(), resultat[colonne].dropna()
        modifiees = int((avant != apres).sum())
        # le nombre d'écritures différentes, compté comme dans la proposition : une case sans lettre ni chiffre (ex : "-") n'est pas un nom
        compter_les_noms = lambda cases: len({c for c in cases if isinstance(c, str) and cle_stricte(c)})
        if not modifiees:
            return {"code": "clarification", "message": "aucune case à changer"}

        os.makedirs(DOSSIER_RESULTATS, exist_ok=True)
        horodatage = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        chemin = os.path.join(DOSSIER_RESULTATS, f"noms_dataset{dataset_id}_{horodatage}.xlsx")
        ecrire_excel(resultat, chemin)

        # LE JOURNAL (ex : savoir plus tard que "G.P.S SARL" a été remplacé par "GPS SARL")
        # choix métier : un dataset venu d'un dépôt garde sa recette, pour que les prochains fichiers soient harmonisés pareil
        ancien = journal_du_depot(infos["version_id"])
        journaux = {}
        if ancien is not None:
            journaux["journal_lot"] = {**ancien, "operations": ancien["operations"] + [operation]}
        else:
            journaux["journal"] = {
                "version_source_id": infos["version_id"],
                "entrees": [{"dataset_id": dataset_id, "version": infos["numero"], "empreinte": infos["empreinte"]}],
                "operations": [operation], "problemes": [],
            }
        enregistrement = enregistrer_fichier(chemin, infos["source"], infos["nom"], periode=infos["periode"], feuille="resultat", **journaux)
        if enregistrement["code"] != "succes":
            os.remove(chemin)
            return enregistrement
        return {"code": "succes", "dataset_id": dataset_id, "numero": enregistrement["numero"], "nom": infos["nom"],
                "cases_modifiees": modifiees, "avant": compter_les_noms(avant), "apres": compter_les_noms(apres)}
