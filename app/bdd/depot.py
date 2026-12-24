#sert a enregistrer un fichier dans le depot
import hashlib
import os
import logging
from app.bdd.connexion import fabrique_session
from app.bdd.models import Source, Dataset, FichierBrut, VersionDataset, Transformation
from app.contexte import construire_contexte

def calculer_empreinte(chemin):
    with open(chemin, "rb") as fichier: # rb = on lit les octets du fichier, tels quels
        contenu = fichier.read()
    return hashlib.sha256(contenu).hexdigest() # la signature du contenu, en texte

def trouver_ou_creer_source(session, nom_source):
    source = session.query(Source).filter_by(nom=nom_source).first() # cherche une source avec ce nom, None si elle n'existe pas
    if source is None:
        source = Source(nom=nom_source)
        session.add(source)
        session.flush() # envoie a la BDD pour que la source recoive son id, sans valider (pas de commit)
    return source

def trouver_ou_creer_dataset(session, source, nom_dataset):
    dataset = session.query(Dataset).filter_by(source_id=source.id, nom=nom_dataset).first()
    if dataset is None:
        dataset = Dataset(source_id=source.id, nom=nom_dataset)
        session.add(dataset)
        session.flush()
    return dataset

def enregistrer_fichier(chemin, nom_source, nom_dataset, periode=None, feuille=None, journal=None):
    # vient de l'exterieur : chemin, nom_source, nom_dataset, periode, feuille (seulement pour un Excel)
    # journal : seulement pour un résultat du Dataset Builder, comment il a été fabriqué (voir la table transformation)
    # determine ici : nom du fichier, empreinte, taille, colonnes, numero de version

    resultat = construire_contexte(chemin, feuille) # lit le fichier, renvoie indisponible s'il est introuvable ou vide
    if resultat["code"] != "succes":
        return resultat
    colonnes = resultat["contexte"]["colonnes"]

    empreinte = calculer_empreinte(chemin)

    with fabrique_session() as session:
        source = trouver_ou_creer_source(session, nom_source)
        dataset = trouver_ou_creer_dataset(session, source, nom_dataset)

        fichier = session.query(FichierBrut).filter_by(empreinte=empreinte).first() # le meme fichier peut deja etre la (autre feuille)
        if fichier is None:
            fichier = FichierBrut(
                source_id=source.id,
                nom_fichier=os.path.basename(chemin), # marche.csv, sans le dossier
                chemin=os.path.abspath(chemin), # chemin complet, pour le retrouver quel que soit le dossier de lancement
                empreinte=empreinte,
                taille_octets=os.path.getsize(chemin),
            )
            session.add(fichier)
            session.flush() # pour avoir fichier.id

        deja_depose = session.query(VersionDataset).filter_by(dataset_id=dataset.id, fichier_brut_id=fichier.id, feuille=feuille).first()
        if deja_depose is not None: # ce dataset a deja une version venant de ce fichier et de cette feuille
            return {"code": "clarification", "message": "ce fichier a deja ete depose pour ce dataset"}

        numero = session.query(VersionDataset).filter_by(dataset_id=dataset.id).count() + 1 # 1re version = 1, puis 2, 3...
        version = VersionDataset(
            dataset_id=dataset.id,
            fichier_brut_id=fichier.id,
            numero=numero,
            periode=periode,
            feuille=feuille,
            colonnes=colonnes,
        )
        session.add(version)
        if journal is not None:
            session.flush() # pour avoir version.id
            session.add(Transformation(version_resultat_id=version.id, **journal)) # **journal : chaque clé du dictionnaire devient un champ
        session.commit() # un seul commit : tout est enregistre, ou rien

        return {"code": "succes", "dataset_id": dataset.id, "numero": numero, "fichier_brut_id": fichier.id}

def recuperer_infos_dataset(dataset_id):
    # vient de l'exterieur : dataset_id (le dataset choisi par le journaliste)
    # determine ici : la derniere version, son fichier, son chemin, la provenance

    with fabrique_session() as session:
        dataset = session.query(Dataset).filter_by(id=dataset_id).first()
        if dataset is None:
            return {"code": "clarification", "message": "ce dataset n'existe pas"}

        version = session.query(VersionDataset).filter_by(dataset_id=dataset.id).order_by(VersionDataset.numero.desc()).first() # la plus grande = la plus recente
        if version is None:
            return {"code": "clarification", "message": "ce dataset n'a pas encore de version"}

        fichier = session.query(FichierBrut).filter_by(id=version.fichier_brut_id).first()
        source = session.query(Source).filter_by(id=dataset.source_id).first()

        # LIMITE à corriger : si le fichier a été déplacé ou supprimé, l'erreur n'est pas rattrapée
        if calculer_empreinte(fichier.chemin) != fichier.empreinte: # le fichier a-t-il ete touche depuis le depot ?
            logging.error(f"le fichier {fichier.chemin} ne correspond plus a son empreinte du depot")
            return {"code": "indisponible", "message": "service momentanément indisponible"}

        resultat = construire_contexte(fichier.chemin, version.feuille) # ta fonction, avec la feuille de cette version
        if resultat["code"] != "succes":
            return resultat

        resultat["provenance"] = {
            "source": source.nom,
            "dataset": dataset.nom,
            "version": version.numero,
            "periode": version.periode,
            "fichier": fichier.nom_fichier,
            "feuille": version.feuille,
            "empreinte": fichier.empreinte,
        }
        return resultat

def lister_datasets():
    # rien ne vient de l'exterieur : on liste ce qu'il y a dans le depot
    liste = []
    with fabrique_session() as session:
        for dataset in session.query(Dataset).all():
            source = session.query(Source).filter_by(id=dataset.source_id).first()
            version = session.query(VersionDataset).filter_by(dataset_id=dataset.id).order_by(VersionDataset.numero.desc()).first()
            liste.append({
                "dataset_id": dataset.id,
                "dataset": dataset.nom,
                "source": source.nom,
                "derniere_version": version.numero if version else None,
                "periode": version.periode if version else None,
                "feuille": version.feuille if version else None,
            })
    return liste

def recuperer_catalogue(dataset_id=None):
    # vient de l'exterieur : dataset_id, facultatif (le journaliste l'envoie s'il a deja choisi son dataset)
    # determine ici : la liste des datasets possibles avec leurs colonnes. Elles sont lues dans la BDD (enregistrees au depot), on ne relit pas les fichiers

    catalogue = []
    with fabrique_session() as session:
        if dataset_id is None:
            datasets = session.query(Dataset).order_by(Dataset.id).all() # pas de choix du journaliste : tous les datasets du depot, le LLM choisira
        else:
            datasets = session.query(Dataset).filter_by(id=dataset_id).all() # une liste avec 0 ou 1 dataset
            if not datasets:
                return {"code": "clarification", "message": "ce dataset n'existe pas"}

        for dataset in datasets:
            version = session.query(VersionDataset).filter_by(dataset_id=dataset.id).order_by(VersionDataset.numero.desc()).first() # la plus recente
            if version is None: # un dataset sans version ne peut pas etre interroge
                if dataset_id is not None: # le journaliste l'a choisi : on le lui dit
                    return {"code": "clarification", "message": "ce dataset n'a pas encore de version"}
                continue # sinon on le saute simplement

            source = session.query(Source).filter_by(id=dataset.source_id).first()
            entree = {
                "dataset_id": dataset.id,
                "nom": dataset.nom,
                "source": source.nom,
                "periode": version.periode,
                "colonnes": version.colonnes, # {"nom de colonne": "type pandas"}, enregistre au depot
            }
            if dataset.description: # la description est facultative, on ne l'envoie au LLM que si elle existe
                entree["description"] = dataset.description
            catalogue.append(entree)

    if not catalogue: # aucun dataset avec une version : le journaliste n'y peut rien
        logging.error("le catalogue est vide : aucun dataset avec une version dans le depot")
        return {"code": "indisponible", "message": "service momentanément indisponible"}

    return {"code": "succes", "catalogue": catalogue}
