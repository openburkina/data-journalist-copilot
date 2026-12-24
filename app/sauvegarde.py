#sert a fabriquer un nouveau dataset avec le Dataset Builder, et a garder la trace de ce qui a ete fait
import datetime
import logging
import os

import pandas as pd

from app.bdd.connexion import fabrique_session
from app.bdd.depot import calculer_empreinte, enregistrer_fichier, recuperer_catalogue
from app.bdd.models import Source, Dataset, FichierBrut, VersionDataset, Transformation
from app.constructeur import appliquer_transformations, lire_fusions
from app.modele_transformation import TransformationSpec
from app.validation.controle_transformation import valider_metier_transformation

# choix métier : les résultats sont rangés à part des fichiers reçus, ce dossier n'est pas envoyé sur GitHub
DOSSIER_RESULTATS = "data/derives"


def derniere_version(dataset_id):
    # vient de l'extérieur : dataset_id
    # détermine ici : tout ce qu'il faut savoir sur la dernière version de ce dataset (fichier, feuille, empreinte)
    with fabrique_session() as session:
        dataset = session.query(Dataset).filter_by(id=dataset_id).first()
        version = session.query(VersionDataset).filter_by(dataset_id=dataset_id).order_by(VersionDataset.numero.desc()).first()
        fichier = session.query(FichierBrut).filter_by(id=version.fichier_brut_id).first()
        source = session.query(Source).filter_by(id=dataset.source_id).first()
        return {
            "dataset_id": dataset.id, "nom": dataset.nom, "source": source.nom, "source_id": source.id,
            "version_id": version.id, "numero": version.numero, "periode": version.periode,
            "chemin": fichier.chemin, "feuille": version.feuille, "empreinte": fichier.empreinte,
        }


def lire_tableau(infos):
    # vient de l'extérieur : infos (le résultat de derniere_version)
    # détermine ici : le tableau pandas, après avoir vérifié que le fichier est bien celui qui a été déposé

    # CONTRÔLE DU FICHIER (ex : quelqu'un a ouvert l'Excel et changé un montant après le dépôt)
    # choix métier : un fichier absent ou modifié depuis son dépôt n'est jamais transformé
    if not os.path.isfile(infos["chemin"]) or calculer_empreinte(infos["chemin"]) != infos["empreinte"]:
        raise OSError(f"le fichier {infos['chemin']} est absent ou ne correspond plus à son empreinte")
    if infos["chemin"].lower().endswith(".xlsx"):
        return pd.read_excel(infos["chemin"], sheet_name=infos["feuille"] if infos["feuille"] is not None else 0)
    return pd.read_csv(infos["chemin"])


def ecrire_excel(tableau, chemin):
    # vient de l'extérieur : tableau (le résultat) et chemin (où l'écrire)
    # détermine ici : le fichier Excel, avec les nombres qui restent des nombres et les dates des dates

    # ÉCRITURE DU RÉSULTAT (ex : une case qui commence par "=" doit rester du texte)
    # ExcelWriter (pandas) : prépare le fichier, et laisse retoucher les cases avant de l'enregistrer
    with pd.ExcelWriter(chemin, engine="openpyxl") as ecrivain:
        tableau.to_excel(ecrivain, sheet_name="resultat", index=False) # index=False : sans la colonne des numéros de ligne
        for ligne in ecrivain.sheets["resultat"].iter_rows():
            for case in ligne:
                # openpyxl prend un texte qui commence par "=" pour une formule : la valeur serait perdue à la relecture
                if case.data_type == "f":
                    case.data_type = "s" # "s" : du texte


def nom_reserve(nom_dataset, source_id):
    # vient de l'extérieur : nom_dataset (le nom choisi pour le résultat) et source_id
    # détermine ici : True si ce nom est déjà celui d'un dataset d'origine

    # PROTECTION DES DATASETS D'ORIGINE (ex : appeler le résultat "Soumissionnaires" le ferait passer devant l'original)
    with fabrique_session() as session:
        dataset = session.query(Dataset).filter_by(source_id=source_id, nom=nom_dataset).first()
        if dataset is None:
            return False
        versions = session.query(VersionDataset).filter_by(dataset_id=dataset.id).all()
        for version in versions:
            if session.query(Transformation).filter_by(version_resultat_id=version.id).first() is None:
                return True # une version qui ne vient pas du Dataset Builder
        return False


def numero_deja_fait(nom_dataset, source_id, entrees, operations):
    # vient de l'extérieur : le nom du résultat, sa source, les fichiers utilisés et les opérations demandées
    # détermine ici : le numéro de la version déjà fabriquée exactement comme ça, None s'il n'y en a pas

    # MÊME DEMANDE DEUX FOIS (ex : un double clic sur "construire")
    with fabrique_session() as session:
        dataset = session.query(Dataset).filter_by(source_id=source_id, nom=nom_dataset).first()
        if dataset is None:
            return None
        for version in session.query(VersionDataset).filter_by(dataset_id=dataset.id).all():
            journal = session.query(Transformation).filter_by(version_resultat_id=version.id).first()
            if journal is not None and journal.entrees == entrees and journal.operations == operations:
                return version.numero
        return None


def construire_dataset(demande, nom_dataset):
    # vient de l'extérieur : demande (la Transformation Spec en dict) et nom_dataset (le nom du nouveau dataset)
    # détermine ici : le résultat enregistré (dataset_id, numéro de version, cases qui ont résisté) ou le message d'erreur

    nom_dataset = nom_dataset.strip()
    if not nom_dataset:
        return {"code": "clarification", "message": "il faut un nom pour le nouveau dataset"}

    # 1. LA FORME (pydantic) puis LE SENS (les datasets et les colonnes existent)
    catalogue = recuperer_catalogue()
    if catalogue["code"] != "succes":
        return catalogue
    try:
        # model_dump (pydantic) : redonne un dictionnaire ordinaire
        demande = TransformationSpec(**demande).model_dump()
        valider_metier_transformation(demande, catalogue["catalogue"])
    except ValueError as e: # l'erreur de pydantic est aussi une ValueError
        return {"code": "clarification", "message": str(e)}

    origine = derniere_version(demande["dataset_id"])
    if nom_reserve(nom_dataset, origine["source_id"]):
        return {"code": "clarification", "message": f"'{nom_dataset}' est le nom d'un dataset d'origine, choisis un autre nom"}

    # 2. LECTURE des fichiers utilisés, puis APPLICATION des opérations
    ids_joints = [op["other_dataset_id"] for op in demande["transformations"] if op["operation"] == "join"]
    infos_jointes = {dataset_id: derniere_version(dataset_id) for dataset_id in ids_joints}
    entrees = [
        {"dataset_id": infos["dataset_id"], "version": infos["numero"], "empreinte": infos["empreinte"]}
        for infos in [origine, *infos_jointes.values()] # * : ajoute les éléments un par un dans la liste
    ]
    # choix métier : les mêmes opérations sur les mêmes fichiers ne sont pas enregistrées deux fois
    numero = numero_deja_fait(nom_dataset, origine["source_id"], entrees, demande["transformations"])
    if numero is not None:
        return {"code": "clarification", "message": f"déjà fait : c'est la version {numero} de '{nom_dataset}'"}

    try:
        tableau = lire_tableau(origine)
        autres = {dataset_id: lire_tableau(infos) for dataset_id, infos in infos_jointes.items()}
        fusions = None
        besoin_des_fusions = any(op["operation"] == "handle_missing" for op in demande["transformations"])
        if besoin_des_fusions and origine["chemin"].lower().endswith(".xlsx"):
            fusions = lire_fusions(origine["chemin"], origine["feuille"])
    except OSError as e:
        logging.error(f"dataset builder : {e}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}

    resultat, problemes = appliquer_transformations(tableau, demande["transformations"], fusions, autres)

    # 3. ENREGISTREMENT : un nouveau fichier, un nouveau dataset (ou une nouvelle version), et le journal
    os.makedirs(DOSSIER_RESULTATS, exist_ok=True) # crée le dossier s'il n'existe pas
    # la date et l'heure dans le nom : un résultat n'écrase jamais un autre
    horodatage = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    chemin = os.path.join(DOSSIER_RESULTATS, f"dataset{origine['dataset_id']}_{horodatage}.xlsx")
    ecrire_excel(resultat, chemin)

    journal = {
        "version_source_id": origine["version_id"],
        "entrees": entrees,
        "operations": demande["transformations"],
        "problemes": problemes,
    }
    enregistrement = enregistrer_fichier(chemin, origine["source"], nom_dataset, periode=origine["periode"], feuille="resultat", journal=journal)
    if enregistrement["code"] != "succes":
        os.remove(chemin) # rien n'a été enregistré : on ne laisse pas un fichier orphelin
        return enregistrement

    return {
        "code": "succes",
        "dataset_id": enregistrement["dataset_id"],
        "numero": enregistrement["numero"],
        "lignes": len(resultat),
        "problemes": problemes,
    }
