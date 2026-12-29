# les tables lues dans un PDF : lire, relire avec le journaliste, puis les envoyer comme un fichier Excel ordinaire
# PDF -> texte réparé -> cases -> gabarit -> relecture -> Excel -> dépôt (diagnostic, recette, création ou ajout)
import collections
import io
import os

import openpyxl
import pymupdf

from app import lot
from app.bdd.connexion import fabrique_session, moteur
from app.bdd.depot import calculer_empreinte
from app.bdd.fichiers import chemin_lisible
from app.bdd.models import Base, Document, ExtractionDocument, FichierBrut
from app.documents.cases import lire_cases
from app.documents.gabarit_quotidien import COLONNES_MARCHES, COLONNES_SOUMISSIONNAIRES, COMMUNES, LISTE_DE_PRESTATAIRES, lire_resultats, signaler
from app.documents.polices import assembler, lire_lettres, reparer

NETTETE = 110 # choix métier : l'image d'une page est faite à 110 points par pouce, lisible sur un téléphone et légère


def chercher_pdf(document_id):
    # vient de l'extérieur : document_id
    # détermine ici : le chemin du PDF et son nom, ou un message ; un PDF changé depuis son dépôt n'est jamais lu
    with fabrique_session() as session:
        document = session.query(Document).filter_by(id=document_id).first()
        if document is None:
            return {"code": "clarification", "message": "ce document n'existe pas"}
        fichier = session.query(FichierBrut).filter_by(id=document.fichier_brut_id).first()
        chemin = chemin_lisible(fichier.chemin, fichier.empreinte)
        if not os.path.isfile(chemin) or calculer_empreinte(chemin) != fichier.empreinte:
            return {"code": "indisponible", "message": "le PDF a disparu ou a changé, redéposez-le"}
        return {"code": "succes", "chemin": chemin, "nom": fichier.nom_fichier}


def dessiner_page(document_id, numero):
    # détermine ici : l'image d'une page (PNG), pour comparer avec ce qui a été lu
    pdf = chercher_pdf(document_id)
    if pdf["code"] != "succes":
        return pdf
    with pymupdf.open(pdf["chemin"]) as ouvert:
        if not 1 <= numero <= len(ouvert):
            return {"code": "clarification", "message": "cette page n'existe pas"}
        return {"code": "succes", "contenu": ouvert[numero - 1].get_pixmap(dpi=NETTETE).tobytes("png")}


DOUTES_MONTRES = 20 # l'écran en montre un à la fois : inutile d'envoyer les 36 000 lignes d'un gros numéro


def montrer(extraction):
    # vient de l'extérieur : les tables lues
    # détermine ici : les comptes, et les premiers doutes, chacun avec sa ligne et le nombre de doutes semblables
    doutes = signaler(extraction.marches, extraction.lignes, extraction.confirmes)
    tables = {"marches": extraction.marches, "soumissionnaires": extraction.lignes}
    familles = collections.Counter(famille(d, tables) for d in doutes) # Counter : compte combien de fois chaque famille revient
    return {"code": "succes", "marches": len(extraction.marches), "lignes": len(extraction.lignes), "remarques": extraction.remarques, "reste": len(doutes),
            "doutes": [{**d, "ligne": tables[d["table"]][d["numero"]], "semblables": familles[famille(d, tables)]} for d in doutes[:DOUTES_MONTRES]]}


def famille(doute, tables):
    # choix métier : deux doutes sont semblables s'ils ont le même marché, la même colonne et la même raison
    return doute["table"], tables[doute["table"]][doute["numero"]]["Numéro du marché"], doute["colonne"], doute["raison"]


def lire_tableaux(document_id):
    # vient de l'extérieur : document_id
    # détermine ici : les tables lues (une seule fois : ensuite on rend celles qui sont corrigées)
    Base.metadata.create_all(moteur, tables=[ExtractionDocument.__table__])
    with fabrique_session() as session:
        extraction = session.query(ExtractionDocument).filter_by(document_id=document_id).first()
        if extraction is not None:
            return montrer(extraction)
    pdf = chercher_pdf(document_id)
    if pdf["code"] != "succes":
        return pdf

    with pymupdf.open(pdf["chemin"]) as ouvert:
        corrections, _ = reparer(ouvert)
        pages = []
        for page, correction in zip(ouvert, corrections):
            blocs = lire_lettres(page, correction)
            pages.append((page.number + 1, lire_cases(page, blocs), " ".join(assembler(b) for b in blocs)))
    marches, lignes, remarques = lire_resultats(pages)
    if not lignes:
        liste = next((r for r in remarques if LISTE_DE_PRESTATAIRES in r), None)
        if liste: # ex : le n° 4199 bis
            return {"code": "clarification", "message": f"pas d'offres dans ce document. {liste}"}
        return {"code": "clarification", "message": "aucun tableau de résultats reconnu : seul le format du Quotidien des marchés publics est lu"}
    with fabrique_session() as session:
        extraction = ExtractionDocument(document_id=document_id, marches=marches, lignes=lignes, remarques=remarques, confirmes=[], corrections=[])
        session.add(extraction)
        session.commit()
        return montrer(extraction)


def corriger(document_id, table, numero, colonne, valeur, semblables=False):
    # vient de l'extérieur : la case relue ; valeur = le texte corrigé, ou None pour confirmer la case telle quelle
    # semblables : confirmer aussi les doutes de la même famille (jamais pour une correction)
    # détermine ici : les doutes qui restent
    colonnes = {"marches": COLONNES_MARCHES, "soumissionnaires": COLONNES_SOUMISSIONNAIRES}.get(table)
    with fabrique_session() as session:
        extraction = session.query(ExtractionDocument).filter_by(document_id=document_id).first()
        if extraction is None:
            return {"code": "clarification", "message": "ce document n'a pas encore été lu"}
        # des copies : SQLAlchemy ne voit pas un changement fait à l'intérieur d'une liste JSON
        tables = {"marches": [dict(m) for m in extraction.marches], "soumissionnaires": [dict(l) for l in extraction.lignes]}
        if colonnes is None or colonne not in colonnes or colonne == "Page du PDF" or not 0 <= numero < len(tables[table]):
            return {"code": "clarification", "message": "cette case n'existe pas"}

        if valeur is None:
            retenus = [{"table": table, "numero": numero, "colonne": colonne}]
            if semblables:
                doutes = signaler(extraction.marches, extraction.lignes, extraction.confirmes)
                ici = next((d for d in doutes if (d["table"], d["numero"], d["colonne"]) == (table, numero, colonne)), None)
                retenus = [d for d in doutes if ici and famille(d, tables) == famille(ici, tables)]
            extraction.confirmes = extraction.confirmes + [f"{d['table']}/{d['numero']}/{d['colonne']}" for d in retenus]
        else:
            avant, apres = tables[table][numero][colonne], valeur.strip()[:3000] or None
            if colonne == "Nombre de plis" and apres is not None:
                if not apres.isdigit():
                    return {"code": "clarification", "message": "il faut un nombre"}
                apres = int(apres)
            tables[table][numero][colonne] = apres
            # le numéro, le lot et l'attribution sont répétés : corrigés une fois, ils le sont partout sur la même page et les suivantes
            if colonne in COMMUNES and avant is not None:
                for ligne in tables["soumissionnaires"] + (tables["marches"] if colonne == "Numéro du marché" else []):
                    if ligne[colonne] == avant:
                        ligne[colonne] = apres
            elif table == "marches" and colonne == "Numéro du marché": # il manquait : ses lignes sont celles d'avant le marché suivant
                suivantes = [m["Page du PDF"] for m in tables["marches"][numero + 1:]]
                debut, fin = tables["marches"][numero]["Page du PDF"], suivantes[0] if suivantes else 10**6
                for ligne in tables["soumissionnaires"]:
                    if ligne[colonne] is None and debut <= ligne["Page du PDF"] <= fin:
                        ligne[colonne] = apres
            extraction.marches, extraction.lignes = tables["marches"], tables["soumissionnaires"]
            extraction.corrections = extraction.corrections + [{"table": table, "numero": numero, "colonne": colonne, "avant": avant, "apres": apres}]
        session.commit()
        return montrer(extraction)


def ecrire_classeur(marches, lignes):
    # détermine ici : le fichier Excel (en octets), avec les deux feuilles et les titres des fichiers remplis à la main
    classeur = openpyxl.Workbook()
    classeur.remove(classeur.active)
    for titre, colonnes, contenu in (("RESULTAT", COLONNES_MARCHES, marches), ("SOUMISSIONNAIRES", COLONNES_SOUMISSIONNAIRES, lignes)):
        feuille = classeur.create_sheet(titre)
        gardees = [c for c in colonnes if any(l[c] is not None for l in contenu)] # une colonne vide partout n'est pas écrite
        feuille.append(gardees)
        for ligne in contenu:
            feuille.append([ligne[c] for c in gardees])
        for rangee in feuille.iter_rows():
            for case in rangee:
                if case.data_type == "f": # un texte qui commence par "=" n'est jamais une formule
                    case.data_type = "s"
    memoire = io.BytesIO()
    classeur.save(memoire)
    return memoire.getvalue()


def envoyer_au_depot(document_id):
    # vient de l'extérieur : un document dont les tables sont relues
    # détermine ici : un nouveau dépôt prêt à être analysé ; la suite est la même que pour un fichier Excel
    pdf = chercher_pdf(document_id)
    if pdf["code"] != "succes":
        return pdf
    with fabrique_session() as session:
        extraction = session.query(ExtractionDocument).filter_by(document_id=document_id).first()
        if extraction is None:
            return {"code": "clarification", "message": "ce document n'a pas encore été lu"}
        reste = signaler(extraction.marches, extraction.lignes, extraction.confirmes)
        # choix métier : rien n'est utilisable tant qu'il reste une case douteuse, chacune est corrigée ou confirmée par une personne
        if reste:
            return {"code": "clarification", "message": f"il reste {len(reste)} case(s) à relire"}
        contenu = ecrire_classeur(extraction.marches, extraction.lignes)
    nouveau = lot.creer_lot()
    nom = os.path.splitext(pdf["nom"])[0] + " (lu dans le PDF).xlsx"
    ajout = lot.ajouter_fichier(nouveau["lot_id"], nom, contenu)
    return ajout if ajout["code"] != "succes" else {"code": "succes", "lot_id": nouveau["lot_id"]}
