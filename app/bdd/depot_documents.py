#sert a enregistrer un PDF dans le depot (le document et ses chunks), et a relire ce qui est enregistre
import logging
import os
import re
from app.bdd.connexion import fabrique_session, moteur
from app.bdd.models import Base, Source, FichierBrut, Document, Chunk
from app.bdd.depot import calculer_empreinte, trouver_ou_creer_source
from app.bdd.fichiers import garder_le_contenu # les memes fonctions que pour les CSV et les Excel
from app.documents.extraction import extraire_pages
from app.documents.nettoyage import nettoyer_pages
from app.documents.decoupage import decouper


# choix métier : les PDF déposés sont rangés ici, ce dossier n'est pas envoyé sur GitHub
DOSSIER_DOCUMENTS = "data/documents"


def assurer_les_tables():
    Base.metadata.create_all(moteur, tables=[Source.__table__, FichierBrut.__table__, Document.__table__, Chunk.__table__]) # créées la première fois


def ajouter_pdf(nom_fichier, contenu, nom_source, periode=None):
    # vient de l'exterieur : le nom du fichier, ses octets, qui le publie et la période (facultative)
    # determine ici : où le ranger, puis le même dépôt que pour un PDF posé dans le dossier

    # LE NOM DU FICHIER vient de l'extérieur : on ne garde que le nom (sans dossier) et les caractères sûrs
    nom = re.sub(r"[^\w .()-]", "_", os.path.basename(nom_fichier.replace("\\", "/"))).strip(" .")
    if not nom.lower().endswith(".pdf"):
        return {"code": "clarification", "message": "il faut un fichier PDF"}
    if not nom_source.strip():
        return {"code": "clarification", "message": "il faut le nom de la source (qui publie ce document)"}

    os.makedirs(DOSSIER_DOCUMENTS, exist_ok=True)
    chemin = os.path.join(DOSSIER_DOCUMENTS, nom)
    radical, extension = os.path.splitext(nom)
    numero = 2
    while os.path.exists(chemin): # on n'écrase jamais un fichier déjà là
        with open(chemin, "rb") as deja:
            if deja.read() == contenu:
                break
        chemin = os.path.join(DOSSIER_DOCUMENTS, f"{radical} ({numero}){extension}")
        numero += 1
    nouveau = not os.path.exists(chemin)
    if nouveau:
        with open(chemin, "wb") as fichier:
            fichier.write(contenu)

    resultat = enregistrer_document(chemin, nom_source.strip(), periode)
    if resultat["code"] != "succes" and nouveau: # rien n'a été enregistré : on ne laisse pas un fichier orphelin
        os.remove(chemin)
    return resultat


def enregistrer_document(chemin, nom_source, periode=None):
    # vient de l'exterieur : chemin du PDF, nom_source (qui le publie), periode (facultative)
    # determine ici : le titre, le nombre de pages, le texte nettoye, les chunks, l'empreinte

    resultat = extraire_pages(chemin) # lit le PDF, renvoie une erreur s'il est introuvable, illisible ou protege
    if resultat["code"] != "succes":
        return resultat

    pages = nettoyer_pages(resultat["pages"])
    chunks = decouper(pages)
    if not chunks: # aucun texte : un PDF scanne (que des images), ou fait seulement d'en-tetes
        logging.error(f"aucun texte lisible dans {chemin}")
        return {"code": "clarification", "message": "aucun texte lisible dans ce PDF (un scan ? la lecture des scans n'est pas encore prise en charge)"}

    pages_avec_texte = {c["page"] for c in chunks} # un ensemble : les pages qui ont au moins un chunk
    pages_sans_texte = [p["page"] for p in pages if p["page"] not in pages_avec_texte]

    nom_fichier = os.path.basename(chemin) # marche.pdf, sans le dossier
    titre = resultat["titre_pdf"].strip() or os.path.splitext(nom_fichier)[0] # le titre du PDF s'il existe, sinon le nom du fichier sans .pdf
    empreinte = calculer_empreinte(chemin)

    assurer_les_tables()
    garder_le_contenu(chemin, empreinte) # seulement en ligne (GARDER_FICHIERS_EN_BASE)
    with fabrique_session() as session:
        source = trouver_ou_creer_source(session, nom_source)

        fichier = session.query(FichierBrut).filter_by(empreinte=empreinte).first() # le meme fichier est peut-etre deja la
        if fichier is None:
            fichier = FichierBrut(
                source_id=source.id,
                nom_fichier=nom_fichier,
                chemin=os.path.abspath(chemin), # chemin complet, pour le retrouver quel que soit le dossier de lancement
                empreinte=empreinte,
                taille_octets=os.path.getsize(chemin),
            )
            session.add(fichier)
            session.flush() # pour avoir fichier.id

        deja_depose = session.query(Document).filter_by(fichier_brut_id=fichier.id).first()
        if deja_depose is not None: # ce PDF a deja ete lu et decoupe
            return {"code": "clarification", "message": "ce document a deja ete depose"}

        document = Document(
            fichier_brut_id=fichier.id,
            titre=titre,
            periode=periode,
            nombre_pages=len(pages),
            nombre_pages_sans_texte=len(pages_sans_texte),
        )
        session.add(document)
        session.flush() # pour avoir document.id

        for chunk in chunks:
            session.add(Chunk(
                document_id=document.id,
                numero=chunk["numero"],
                page=chunk["page"],
                texte=chunk["texte"],
                nombre_caracteres=len(chunk["texte"]),
            ))
        session.commit() # un seul commit : le document et tous ses chunks sont enregistres, ou rien

        return {
            "code": "succes",
            "document_id": document.id,
            "nombre_pages": len(pages),
            "nombre_chunks": len(chunks),
            "pages_sans_texte": pages_sans_texte, # a surveiller : un scan melange au PDF
        }


def lister_documents():
    # rien ne vient de l'exterieur : on liste ce qu'il y a dans le depot
    liste = []
    assurer_les_tables()
    with fabrique_session() as session:
        for document in session.query(Document).order_by(Document.id).all():
            fichier = session.query(FichierBrut).filter_by(id=document.fichier_brut_id).first()
            source = session.query(Source).filter_by(id=fichier.source_id).first()
            liste.append({
                "document_id": document.id,
                "titre": document.titre,
                "source": source.nom,
                "fichier": fichier.nom_fichier,
                "periode": document.periode,
                "nombre_pages": document.nombre_pages,
                "nombre_pages_sans_texte": document.nombre_pages_sans_texte,
                "nombre_chunks": session.query(Chunk).filter_by(document_id=document.id).count(),
            })
    return liste


def recuperer_chunks(document_id, page=None):
    # vient de l'exterieur : document_id, page (facultative : pour ne voir que les chunks d'une page)
    # determine ici : les chunks dans l'ordre du document, avec la provenance. On lit la BDD, pas le PDF : pas besoin de verifier l'empreinte

    with fabrique_session() as session:
        document = session.query(Document).filter_by(id=document_id).first()
        if document is None:
            return {"code": "clarification", "message": "ce document n'existe pas"}

        fichier = session.query(FichierBrut).filter_by(id=document.fichier_brut_id).first()
        source = session.query(Source).filter_by(id=fichier.source_id).first()

        requete = session.query(Chunk).filter_by(document_id=document.id)
        if page is not None:
            requete = requete.filter_by(page=page)
        chunks = requete.order_by(Chunk.numero).all()

        return {
            "code": "succes",
            "provenance": { # d'ou viennent ces textes, a citer avec chaque chunk
                "source": source.nom,
                "document": document.titre,
                "periode": document.periode,
                "fichier": fichier.nom_fichier,
                "empreinte": fichier.empreinte,
            },
            "chunks": [
                {"numero": c.numero, "page": c.page, "texte": c.texte, "nombre_caracteres": c.nombre_caracteres}
                for c in chunks
            ],
        }
