# compléter un dataset existant avec les lignes d'un nouveau dépôt
# ex : le mois suivant, on dépose la nouvelle revue et on l'ajoute à "Soumissionnaires" ----> version 2
# la recette n'est pas devinée une deuxième fois : on rejoue celle du dataset, pour garder les mêmes colonnes et les mêmes types
import os
import re
from datetime import datetime

import pandas as pd
from openpyxl.utils import get_column_letter
from sqlalchemy import inspect

from app.bdd.connexion import fabrique_session
from app.bdd.fichiers import chemin_lisible
from app.bdd.depot import calculer_empreinte, enregistrer_fichier
from app.bdd.models import Dataset, FichierBrut, Source, TransformationLot, VersionDataset
from app.constructeur import appliquer_transformations, cles_des_lignes
from app.diagnostic import est_un_identifiant
from app.lot import (COLONNES_ORIGINE, EXEMPLES_MAX, SEUIL_GROUPE, VERROU_CREATION, correspondances,
                     dossier_du_lot, ecrire_etat, fichiers_intacts, lire_etat, normaliser)
from app.sauvegarde import DOSSIER_RESULTATS, ecrire_excel

PAGE_DU_PDF, NUMERO_MARCHE = "Page du PDF", "Numéro du marché" # deux colonnes des tables lues dans un PDF


def derniere_version(session, dataset_id):
    # vient de l'extérieur : la session de la base et dataset_id
    # détermine ici : la dernière version et son journal de dépôt ; le journal est None si ce dataset ne vient pas d'un dépôt
    version = session.query(VersionDataset).filter_by(dataset_id=dataset_id).order_by(VersionDataset.numero.desc()).first()
    # inspect (SQLAlchemy) : la table des journaux n'existe pas tant qu'aucun dépôt n'a été accepté
    if version is None or not inspect(session.get_bind()).has_table(TransformationLot.__tablename__):
        return version, None
    return version, session.query(TransformationLot).filter_by(version_resultat_id=version.id).first()


def colonnes_de_depart(colonnes, operations):
    # vient de l'extérieur : les colonnes d'un dataset et sa recette
    # détermine ici : les colonnes venues des fichiers, sans celles que la recette a fabriquées ni les colonnes d'origine
    fabriquees = {nom for operation in operations if operation["operation"] == "split" for nom in operation["into"]}
    return [c for c in colonnes if c not in fabriquees and c not in COLONNES_ORIGINE]


def relier_les_colonnes(nouvelles, anciennes):
    # vient de l'extérieur : les colonnes du nouveau dépôt et celles du dataset
    # détermine ici : {nom dans le dépôt : nom dans le dataset}, et la part des colonnes reliées (entre 0 et 1)
    liens = correspondances([normaliser(c) for c in nouvelles], [normaliser(c) for c in anciennes])
    part = len(liens) / max(len(nouvelles), len(anciennes), 1)
    return {nouvelles[i]: anciennes[j] for i, j in liens.items()}, part


def datasets_compatibles(colonnes):
    # vient de l'extérieur : les colonnes d'un groupe déposé
    # détermine ici : les datasets qu'il peut compléter
    # choix métier : seulement un dataset fabriqué par un dépôt (on connaît sa recette), avec au moins la moitié des colonnes en commun
    trouves = []
    with fabrique_session() as session:
        for dataset in session.query(Dataset).order_by(Dataset.id).all():
            version, journal = derniere_version(session, dataset.id)
            if journal is None:
                continue
            _, part = relier_les_colonnes(colonnes, colonnes_de_depart(version.colonnes, journal.operations))
            if part >= SEUIL_GROUPE:
                source = session.query(Source).filter_by(id=dataset.source_id).first()
                trouves.append({"dataset_id": dataset.id, "nom": dataset.nom, "source": source.nom, "version": version.numero})
    return trouves


def etat_pour_l_ecran(lot_id):
    # vient de l'extérieur : lot_id
    # détermine ici : l'état du dépôt, avec pour chaque groupe les datasets qu'il peut compléter
    etat = lire_etat(lot_id)
    for groupe in etat.get("groupes") or []:
        groupe["compatibles"] = datasets_compatibles(groupe.get("colonnes", []))
    return etat


def genre(colonne):
    # vient de l'extérieur : une colonne
    # détermine ici : "numerique", "date", "texte", ou None si elle est vide
    valeurs = colonne.dropna()
    if valeurs.empty:
        return None
    if all(pd.api.types.is_number(v) and not isinstance(v, bool) for v in valeurs):
        return "numerique"
    if all(isinstance(v, datetime) for v in valeurs):
        return "date"
    return "texte"


def rejouer_la_recette(nouveau, ancien, operations):
    # vient de l'extérieur : les nouvelles lignes, le dataset actuel et sa recette
    # détermine ici : les nouvelles lignes transformées comme les anciennes, la recette (parfois complétée) et les cases à vérifier

    # 1. LA RECETTE DU DATASET, sur les colonnes présentes (les cellules fusionnées sont déjà remplies à la lecture)
    presentes = set(nouveau.columns)
    a_rejouer = []
    for rang, operation in enumerate(operations, start=1):
        if operation["operation"] in ("handle_missing", "join") or operation["column"] not in presentes:
            continue
        a_rejouer.append((rang, operation))
        if operation["operation"] == "split":
            presentes |= set(operation["into"])
    resultat, problemes = appliquer_transformations(nouveau, [operation for _, operation in a_rejouer])
    for probleme in problemes:
        probleme["operation"] = a_rejouer[probleme["operation"] - 1][0] # le numéro de l'étape dans la recette du dataset

    # 2. LES MÊMES TYPES (ex : "Nombre de plis" était déjà en nombres, les nouveaux fichiers l'écrivent en texte)
    # choix métier : une colonne de nombres ou de dates le reste, les cases illisibles sont signalées ; les identifiants ne sont pas convertis
    operations = list(operations)
    for colonne in resultat.columns:
        if colonne in COLONNES_ORIGINE or colonne not in ancien.columns or est_un_identifiant(colonne):
            continue
        attendu, recu = genre(ancien[colonne]), genre(resultat[colonne])
        if attendu in ("numerique", "date") and recu not in (None, attendu):
            operation = {"operation": "cast", "column": colonne, "to": attendu}
            resultat, nouveaux = appliquer_transformations(resultat, [operation])
            operations.append(operation)
            for probleme in nouveaux:
                probleme["operation"] = len(operations)
            problemes += nouveaux
    return resultat, operations, problemes


def reunir_les_periodes(avant, nouvelle):
    # vient de l'extérieur : la période du dataset et celle du nouveau dépôt
    # détermine ici : la période de la nouvelle version, ex : "2024" et "2025" ----> "2024, 2025"
    if not nouvelle:
        return avant
    if not avant:
        return nouvelle
    return avant if nouvelle in [p.strip() for p in avant.split(",")] else f"{avant}, {nouvelle}"


def nom_lisible(nom):
    # vient de l'extérieur : un nom de colonne
    # détermine ici : le même, sauf pour une colonne sans titre : "Unnamed: 18" (pandas) ----> "colonne sans titre (S dans Excel)"
    morceaux = nom.split()
    if morceaux[0:1] != ["Unnamed:"] or not morceaux[1].isdigit():
        return nom
    return f"colonne sans titre ({get_column_letter(int(morceaux[1]) + 1)} dans Excel)"


def marches_modifies(ancien, ajoutees):
    # vient de l'extérieur : les lignes du dataset et les lignes qui vont être ajoutées
    # détermine ici : les numéros de marché déjà dans le dataset qui reviennent avec des lignes différentes (rectificatif, réexamen)
    if NUMERO_MARCHE not in ancien.columns or NUMERO_MARCHE not in ajoutees.columns:
        return []
    def cle(numero): # "N°2025-001/ MS" et "n°2025-001/MS" ----> la même clé
        return re.sub(r"\W", "", str(numero)).upper()
    connus = {cle(n) for n in ancien[NUMERO_MARCHE].dropna()}
    return list(dict.fromkeys(str(n) for n in ajoutees[NUMERO_MARCHE].dropna() if cle(n) in connus))


def completer_dataset(lot_id, numero, dataset_id, periode="", garder_presentes=False, confirmer=False, version_vue=None):
    # vient de l'extérieur : le dépôt, le groupe, le dataset à compléter, la période, et ce que le responsable a choisi
    # confirmer=False : seulement l'aperçu, rien n'est enregistré ; version_vue : la version montrée à l'aperçu
    # détermine ici : ce qui sera ajouté (aperçu), ou la nouvelle version du dataset
    with VERROU_CREATION:
        etat = lire_etat(lot_id)
        groupes = etat.get("groupes")
        if etat["code"] != "succes" or not groupes or not 1 <= numero <= len(groupes):
            return {"code": "clarification", "message": "ce groupe n'existe pas"}
        if groupes[numero - 1]["cree"]:
            return {"code": "clarification", "message": "les lignes de ce groupe sont déjà enregistrées"}

        with fabrique_session() as session:
            dataset = session.query(Dataset).filter_by(id=dataset_id).first()
            version, journal = derniere_version(session, dataset_id) if dataset else (None, None)
            if journal is None:
                return {"code": "clarification", "message": "seul un dataset fabriqué par un dépôt peut être complété"}
            nom = dataset.nom
            source = session.query(Source).filter_by(id=dataset.source_id).first().nom
            fichier = session.query(FichierBrut).filter_by(id=version.fichier_brut_id).first()
            chemin_actuel, empreinte, numero_version = chemin_lisible(fichier.chemin, fichier.empreinte), fichier.empreinte, version.numero
            feuille, periode_avant = version.feuille, version.periode
            ancien_journal = {cle: getattr(journal, cle) for cle in ("entrees", "renommages", "operations", "problemes", "lignes_retirees")}

        if confirmer and version_vue != numero_version:
            return {"code": "clarification", "message": "le dataset a changé depuis l'aperçu, refaites l'aperçu"}
        if not os.path.isfile(chemin_actuel) or calculer_empreinte(chemin_actuel) != empreinte:
            return {"code": "indisponible", "message": "le fichier du dataset a changé ou a disparu"}
        dossier = dossier_du_lot(lot_id)
        garde = pd.read_pickle(os.path.join(dossier, f"groupe{numero}.pkl"))
        if "brut" not in garde or not fichiers_intacts(dossier, garde["journal"]["entrees"]):
            return {"code": "indisponible", "message": "redéposez les fichiers"}
        # dtype=object : chaque case reste telle qu'elle est écrite (le texte "001" ne devient pas le nombre 1)
        ancien = pd.read_excel(chemin_actuel, sheet_name=feuille, dtype=object)

        # LES FICHIERS DÉJÀ DANS LE DATASET (même contenu et même feuille) : leurs lignes ne sont pas reprises
        deja = {(e["empreinte"], e["feuille"]) for e in ancien_journal["entrees"]}
        entrees = [e for e in garde["journal"]["entrees"] if (e["empreinte"], e["feuille"]) not in deja]
        fichiers_deja = [e["fichier"] for e in garde["journal"]["entrees"] if (e["empreinte"], e["feuille"]) in deja]
        cles_entrees = {(e["fichier"], e["feuille"] or "") for e in entrees}
        brut = garde["brut"]
        a_prendre = [(f, s) in cles_entrees for f, s in zip(brut[COLONNES_ORIGINE[0]], brut[COLONNES_ORIGINE[1]])]
        nouveau = brut[a_prendre].reset_index(drop=True)

        # LES MÊMES NOMS DE COLONNES que le dataset
        depart = colonnes_de_depart(ancien.columns, ancien_journal["operations"])
        colonnes_recues = [c for c in brut.columns if c not in COLONNES_ORIGINE]
        liens, part = relier_les_colonnes(colonnes_recues, depart)
        if part < SEUIL_GROUPE:
            return {"code": "clarification", "message": "ces fichiers n'ont pas le même format que ce dataset"}
        # une colonne non reliée qui porte le nom d'une colonne fabriquée reçoit "(2)", pour ne rien mélanger
        noms = {c: liens.get(c, f"{c} (2)" if c in ancien.columns else c) for c in colonnes_recues}
        nouveau = nouveau.rename(columns=noms)

        if len(nouveau):
            resultat, operations, problemes = rejouer_la_recette(nouveau, ancien, ancien_journal["operations"])
        else:
            resultat, operations, problemes = nouveau, ancien_journal["operations"], []
        for probleme in problemes: # chaque case à vérifier retrouve son fichier et sa ligne
            ligne = resultat.iloc[probleme["ligne"] - 1]
            probleme["fichier"], probleme["feuille"] = ligne[COLONNES_ORIGINE[0]], ligne[COLONNES_ORIGINE[1]]
            probleme["ligne"] = int(ligne[COLONNES_ORIGINE[2]])

        # LES LIGNES DÉJÀ PRÉSENTES (ex : le même marché republié dans un autre fichier)
        # choix métier : la page du PDF ne compte pas, le journal republie parfois un marché dans un autre numéro
        a_ignorer = [*COLONNES_ORIGINE, PAGE_DU_PDF]
        donnees = [c for c in ancien.columns if c not in a_ignorer]
        donnees += [c for c in resultat.columns if c not in a_ignorer and c not in donnees]
        connues = set(cles_des_lignes(ancien, donnees))
        presentes = pd.Series([cle in connues for cle in cles_des_lignes(resultat, donnees)], index=resultat.index, dtype=bool)
        differentes = resultat[~presentes]
        # choix métier : une ligne identique à une ligne du dataset n'est pas ajoutée, sauf si le responsable le demande
        if not garder_presentes and presentes.any():
            resultat = resultat[~presentes]
            gardees = set(zip(resultat[COLONNES_ORIGINE[0]], resultat[COLONNES_ORIGINE[1]], resultat[COLONNES_ORIGINE[2]]))
            problemes = [p for p in problemes if (p["fichier"], p["feuille"], p["ligne"]) in gardees]

        ensemble = pd.concat([ancien, resultat], ignore_index=True)
        apercu = {
            "code": "succes", "enregistre": False, "dataset_id": dataset_id, "nom": nom, "source": source,
            "version": numero_version + 1, "version_vue": numero_version,
            "ajoutees": len(resultat), "presentes": int(presentes.sum()), "total": len(ensemble),
            "fichiers_deja": fichiers_deja, "marches_modifies": marches_modifies(ancien, differentes),
            "colonnes_nouvelles": [nom_lisible(noms[c]) for c in colonnes_recues if c not in liens and nouveau[noms[c]].notna().any()],
            "colonnes_absentes": [nom_lisible(c) for c in depart if c not in liens.values() and ancien[c].notna().any()],
            "a_verifier": len(problemes),
            "exemples": [f"{p['fichier']}, ligne {p['ligne']} : {p['message'][:160]}" for p in problemes[:EXEMPLES_MAX]],
        }
        if not confirmer:
            return apercu
        if not len(resultat):
            return {"code": "clarification", "message": "rien à ajouter : ces lignes sont déjà dans le dataset"}

        # LA NOUVELLE VERSION : l'ancienne est gardée, et le journal dit tout ce qui compose le dataset
        ajoutes = set(zip(resultat[COLONNES_ORIGINE[0]], resultat[COLONNES_ORIGINE[1]]))
        journal_lot = {
            "entrees": ancien_journal["entrees"] + [e for e in entrees if (e["fichier"], e["feuille"] or "") in ajoutes],
            "renommages": ancien_journal["renommages"] + [
                {**r, "colonnes": {titre: noms.get(commun, commun) for titre, commun in r["colonnes"].items()}}
                for r in garde["journal"]["renommages"] if (r["fichier"], r["feuille"] or "") in ajoutes],
            "operations": operations,
            "problemes": ancien_journal["problemes"] + problemes,
            "lignes_retirees": ancien_journal["lignes_retirees"] + [
                l for l in garde["journal"]["lignes_retirees"] if (l["fichier"], l["feuille"] or "") in ajoutes],
        }
        os.makedirs(DOSSIER_RESULTATS, exist_ok=True)
        horodatage = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        chemin = os.path.join(DOSSIER_RESULTATS, f"lot_{lot_id[:8]}_ajout{numero}_{horodatage}.xlsx")
        ecrire_excel(ensemble, chemin)
        enregistrement = enregistrer_fichier(chemin, source, nom, periode=reunir_les_periodes(periode_avant, periode.strip()),
                                             feuille="resultat", journal_lot=journal_lot)
        if enregistrement["code"] != "succes":
            os.remove(chemin)
            return enregistrement

        groupes[numero - 1]["cree"] = {"dataset_id": dataset_id, "numero": enregistrement["numero"], "nom": nom, "ajoutees": len(resultat)}
        ecrire_etat(dossier, {"etat": "pret", "groupes": groupes, "refuses": etat["refuses"]})
        return {**apercu, "enregistre": True, "numero": enregistrement["numero"]}
