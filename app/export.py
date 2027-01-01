# exporter un dataset : un seul fichier Excel avec les données ET d'où elles viennent
# feuilles : Données, Sources, Fichiers d'origine, Dictionnaire, Transformations, Correspondances, À vérifier
# tout est recopié des journaux enregistrés par le programme, rien n'est inventé par un LLM
import io
import logging
import re

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from sqlalchemy import inspect

import pandas as pd

from app.qualite import rapport_de_qualite
from app.bdd.connexion import fabrique_session
from app.bdd.depot import fiabilite, fiche_en_dictionnaire, lire_fiches
from app.bdd.fichiers import chemin_lisible
from app.bdd.models import Dataset, FichierBrut, Source, Transformation, TransformationLot, VersionDataset
from app.constructeur import decrire_operation
from app.lot import COLONNES_ORIGINE
from app.modele_spec import type_de_colonne
from app.modele_transformation import colonne_signalee
from app.sauvegarde import lire_tableau

LARGEUR_EXEMPLE = 80 # choix métier : l'exemple du dictionnaire est coupé à 80 caractères


def lire_origine(session, version, avec_lots):
    # vient de l'extérieur : une version d'un dataset
    # détermine ici : ses fichiers d'origine, ses transformations dans l'ordre, ses cases à vérifier et l'histoire de chaque colonne
    dataset = session.query(Dataset).filter_by(id=version.dataset_id).first()
    source = session.query(Source).filter_by(id=dataset.source_id).first().nom
    ici = {"source": source, "dataset": dataset.nom, "version": version.numero}
    colonnes_de_la_version = list(version.colonnes)

    def fichier(nom, feuille, empreinte):
        return {**ici, "fichier": nom, "feuille": feuille or "", "empreinte": empreinte}

    def colonne_neuve(origine, fichiers):
        return {**ici, "origine": origine, "unite": "", "fichiers": fichiers, "transformations": []}

    lot = session.query(TransformationLot).filter_by(version_resultat_id=version.id).first() if avec_lots else None
    journal = None if lot else session.query(Transformation).filter_by(version_resultat_id=version.id).first()

    # 1. UN DATASET FABRIQUÉ À PARTIR D'UN DÉPÔT : les fichiers reçus et la recette
    if lot is not None:
        fichiers = [fichier(e["fichier"], e["feuille"], e["empreinte"]) for e in lot.entrees]
        colonnes = {}
        for nom in colonnes_de_la_version:
            if nom in COLONNES_ORIGINE:
                colonnes[nom] = colonne_neuve("ajoutée par le programme : dit d'où vient chaque ligne", [])
                continue
            titres, venues_de = [], []
            for feuille in lot.renommages:
                trouves = [ancien.strip() for ancien, nouveau in feuille["colonnes"].items() if nouveau == nom]
                if trouves:
                    titres += [t for t in trouves if t not in titres]
                    venues_de.append(feuille["fichier"])
            autres = [t for t in titres if t != nom]
            origine = "colonne des fichiers reçus" + (" (titrée " + ", ".join(f"« {t} »" for t in autres) + ")" if autres else "")
            colonnes[nom] = colonne_neuve(origine, list(dict.fromkeys(venues_de)) or [f["fichier"] for f in fichiers]) # dict.fromkeys : enlève les doublons en gardant l'ordre
        etapes_avant, problemes, operations = [], [], lot.operations
        for p in lot.problemes:
            problemes.append({**ici, **p})
        for retiree in lot.lignes_retirees:
            problemes.append({**ici, **retiree, "message": "ligne retirée : elle recopiait les titres des colonnes"})

    # 2. UN DATASET FABRIQUÉ PAR LE CONSTRUCTEUR : on remonte à la version transformée
    elif journal is not None:
        avant = session.query(VersionDataset).filter_by(id=journal.version_source_id).first()
        parent = lire_origine(session, avant, avec_lots)
        fichiers, etapes_avant, problemes = parent["fichiers"], parent["etapes"], parent["problemes"]
        colonnes = dict(parent["colonnes"])
        operations = journal.operations
        ajouts = {} # pour chaque dataset ajouté par jointure : l'histoire de ses colonnes
        for entree in journal.entrees: # les datasets ajoutés par jointure
            if entree["dataset_id"] == avant.dataset_id:
                continue
            autre = session.query(VersionDataset).filter_by(dataset_id=entree["dataset_id"], numero=entree["version"]).first()
            if autre is None:
                continue
            ajoute = lire_origine(session, autre, avec_lots)
            fichiers = fichiers + ajoute["fichiers"]
            etapes_avant = etapes_avant + ajoute["etapes"]
            problemes = problemes + ajoute["problemes"]
            ajouts[entree["dataset_id"]] = ajoute["colonnes"]
        for p in journal.problemes:
            problemes = problemes + [{**ici, **p}]

    # 3. UN FICHIER DÉPOSÉ TEL QUEL
    else:
        brut = session.query(FichierBrut).filter_by(id=version.fichier_brut_id).first()
        fichiers = [fichier(brut.nom_fichier, version.feuille, brut.empreinte)]
        colonnes = {nom: colonne_neuve("colonne du fichier reçu", [brut.nom_fichier]) for nom in colonnes_de_la_version}
        etapes_avant, problemes, operations = [], [], []

    # CE QUE CHAQUE ÉTAPE A FAIT À CHAQUE COLONNE (ex : le délai est maintenant en "jours")
    for operation in operations:
        # select, dedupe et filter : select enlève des colonnes, les deux autres n'agissent que sur les lignes
        if operation["operation"] == "select":
            colonnes = {nom: infos for nom, infos in colonnes.items() if nom in operation["columns"] or nom in COLONNES_ORIGINE}
            continue
        if operation["operation"] in ("dedupe", "filter"):
            continue
        if operation["operation"] == "join": # les colonnes arrivent à cette étape, avec les mêmes noms que dans constructeur.py
            for nom, infos in ajouts.get(operation["other_dataset_id"], {}).items():
                if nom != operation["other_column"]:
                    colonnes[nom if nom not in colonnes else f"{nom} (jointure)"] = dict(infos)
            continue
        nom = operation["column"]
        infos = colonnes.get(nom)
        if infos is None:
            continue
        if operation["operation"] == "split":
            for nouvelle in operation["into"]:
                colonnes[nouvelle] = {**infos, "origine": f"partie de « {nom} », coupée au signe « {operation['separator']} »",
                                      "transformations": list(infos["transformations"])}
            continue
        if operation["operation"] == "rename": # la colonne garde son histoire sous son nouveau titre
            colonnes[operation["new_name"]] = {**infos, "transformations": infos["transformations"] + [decrire_operation(operation)]}
            del colonnes[nom]
            continue
        if operation["operation"] == "flag_outliers":
            colonnes[colonne_signalee(nom)] = {**infos, "origine": f"calculée par le programme à partir de « {nom} »",
                                               "unite": "", "transformations": [decrire_operation(operation)]}
            continue
        colonnes[nom] = {**infos, "transformations": infos["transformations"] + [decrire_operation(operation)]}
        if operation["operation"] == "convert_unit" and operation["factor"] != 1:
            colonnes[nom]["unite"] = operation["to_unit"]
    # les cast faits après un split portent sur les nouvelles colonnes, déjà créées ci-dessus

    etapes = etapes_avant + [{**ici, "operation": operation} for operation in operations]
    return {"fichiers": fichiers, "etapes": etapes, "problemes": problemes, "colonnes": colonnes}


def ecrire_feuille(classeur, titre, entetes, lignes, largeurs):
    # vient de l'extérieur : le classeur, le titre de la feuille, les titres des colonnes, les lignes et la largeur des colonnes
    feuille = classeur.create_sheet(titre)
    for rang, largeur in enumerate(largeurs):
        feuille.column_dimensions[chr(ord("A") + rang)].width = largeur
    feuille.freeze_panes = "A2" # la ligne des titres reste visible quand on descend

    def case(valeur, gras=False):
        if isinstance(valeur, str):
            # les textes recopiés d'un PDF peuvent contenir des caractères invisibles qu'Excel refuse
            valeur = ILLEGAL_CHARACTERS_RE.sub("", valeur)
            if valeur.startswith("=") or gras:
                c = WriteOnlyCell(feuille, value=valeur)
                c.data_type = "s" # "s" : du texte, jamais une formule
                if gras:
                    c.font = Font(bold=True)
                return c
        return valeur

    feuille.append([case(t, gras=True) for t in entetes])
    for ligne in lignes:
        feuille.append([case(v) for v in ligne])


def exporter_dataset(dataset_id, numero=None):
    # vient de l'extérieur : le dataset et, si on veut une ancienne, le numéro de version
    # détermine ici : le fichier Excel (en octets) et son nom, ou le message qui dit pourquoi il n'est pas fait
    with fabrique_session() as session:
        demande = session.query(VersionDataset).filter_by(dataset_id=dataset_id)
        version = (demande.filter_by(numero=numero) if numero else demande.order_by(VersionDataset.numero.desc())).first()
        if version is None:
            return {"code": "clarification", "message": "ce dataset ou cette version n'existe pas"}
        brut = session.query(FichierBrut).filter_by(id=version.fichier_brut_id).first()
        infos = {"chemin": chemin_lisible(brut.chemin, brut.empreinte), "feuille": version.feuille, "empreinte": brut.empreinte}
        avec_lots = inspect(session.get_bind()).has_table(TransformationLot.__tablename__)
        origine = lire_origine(session, version, avec_lots)
        nom = session.query(Dataset).filter_by(id=dataset_id).first().nom
        numero, colonnes = version.numero, dict(version.colonnes)
    fiche = lire_fiches().get(dataset_id, fiche_en_dictionnaire(None))

    try:
        tableau = lire_tableau(infos, dtype=object) # contrôle l'empreinte : on n'exporte jamais un fichier modifié à la main
    except OSError as e:
        logging.error(f"export : {e}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}

    classeur = Workbook(write_only=True) # write_only : écrit ligne par ligne, beaucoup plus rapide pour 25 000 lignes

    # 1. LES DONNÉES ; where : les cases vides de pandas (NaN) deviennent de vraies cases vides
    propre = tableau.astype(object).where(tableau.notna(), None)
    largeurs = [22] * min(len(propre.columns), 26)
    ecrire_feuille(classeur, "Données", list(propre.columns), propre.itertuples(index=False, name=None), largeurs)

    # la qualité : à lire avant de citer un chiffre
    ecrire_feuille(classeur, "Qualité", ["Colonne", "Cases vides", "% vides", "Valeurs différentes", "Remarques"],
                   rapport_de_qualite(propre), [44, 12, 9, 18, 90])

    # 2. LES SOURCES, colonne par colonne
    def histoire(colonne):
        sans_histoire = {"source": "", "dataset": "", "version": "", "origine": "", "unite": "", "fichiers": [], "transformations": []}
        # une colonne entièrement vide n'est pas au catalogue : on dit au moins qu'elle est vide
        if colonne not in origine["colonnes"] and tableau[colonne].isna().all():
            return {**sans_histoire, "origine": "colonne entièrement vide"}
        return origine["colonnes"].get(colonne) or sans_histoire

    ecrire_feuille(classeur, "Sources", ["Colonne", "Source (producteur)", "Dataset d'origine", "Version", "Fichiers d'origine"],
                   [[c, histoire(c)["source"], histoire(c)["dataset"], histoire(c)["version"], " ; ".join(histoire(c)["fichiers"])] for c in tableau.columns],
                   [44, 22, 30, 9, 90])
    ecrire_feuille(classeur, "Fichiers d'origine", ["Source (producteur)", "Dataset", "Version", "Fichier", "Feuille", "Empreinte SHA-256"],
                   [[f["source"], f["dataset"], f["version"], f["fichier"], f["feuille"], f["empreinte"]] for f in origine["fichiers"]],
                   [22, 30, 9, 44, 24, 70])

    # la référence à citer et les conditions de réutilisation, lues dans la fiche (jamais inventées)
    ecrire_feuille(classeur, "Référence", ["Information", "Valeur"],
                   [["Dataset", nom], ["Version", numero], ["Fiabilité", fiabilite(fiche, colonnes)],
                    ["Lien d'origine", fiche["lien_origine"] or "non renseigné"], ["Licence", fiche["licence"] or "non renseignée"]], [24, 110])

    # 3. LE DICTIONNAIRE DES VARIABLES
    dictionnaire = []
    for colonne in tableau.columns:
        remplies = tableau[colonne].dropna()
        exemple = " ".join(str(remplies.iloc[0]).split())[:LARGEUR_EXEMPLE] if len(remplies) else ""
        h = histoire(colonne)
        # choix métier : l'unité n'est écrite que si une conversion l'a enregistrée, on ne la devine pas
        dictionnaire.append([colonne, type_de_colonne(colonnes[colonne]) if colonne in colonnes else "", h["unite"], h["origine"],
                             " ; ".join(h["transformations"]), len(remplies), len(tableau) - len(remplies), exemple])
    ecrire_feuille(classeur, "Dictionnaire", ["Variable", "Type", "Unité", "Origine", "Transformations appliquées", "Cases remplies", "Cases vides", "Exemple"],
                   dictionnaire, [44, 12, 10, 50, 70, 15, 13, 50])

    # 4. LE JOURNAL : de quoi refaire le même résultat
    ecrire_feuille(classeur, "Transformations", ["Ordre", "Dataset", "Version", "Transformation"],
                   [[rang, e["dataset"], e["version"], decrire_operation(e["operation"])] for rang, e in enumerate(origine["etapes"], start=1)],
                   [8, 30, 9, 120])

    # 5. LES NOMS HARMONISÉS : quelle écriture est devenue quel nom
    correspondances = [[e["operation"]["column"], de, vers] for e in origine["etapes"] if e["operation"]["operation"] == "harmonize_entities"
                       for de, vers in e["operation"]["mapping"].items() if de != vers]
    ecrire_feuille(classeur, "Correspondances", ["Colonne", "Écriture trouvée", "Nom retenu"], correspondances, [30, 70, 60])

    # 6. CE QUI RESTE À VÉRIFIER
    ecrire_feuille(classeur, "À vérifier", ["Dataset", "Version", "Fichier", "Feuille", "Ligne", "Remarque"],
                   [[p["dataset"], p["version"], p.get("fichier", ""), p.get("feuille", ""), p.get("ligne"), p["message"]] for p in origine["problemes"]],
                   [30, 9, 40, 24, 8, 120])

    memoire = io.BytesIO() # le fichier est fabriqué en mémoire, rien n'est laissé sur le disque
    classeur.save(memoire)
    # choix métier : le nom du fichier garde les lettres, chiffres, espaces, "_" et "-" ; la version est toujours dans le nom
    nom_propre = " ".join(re.sub(r"[^\w\s-]", " ", nom).split()) or "dataset"
    return {"code": "succes", "nom": f"{nom_propre} v{numero}.xlsx", "contenu": memoire.getvalue()}
