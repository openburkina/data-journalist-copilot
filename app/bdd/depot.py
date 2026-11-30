#sert a enregistrer un fichier dans le depot
import hashlib
import os
from app.bdd.connexion import fabrique_session
from app.bdd.models import Source, Dataset, FichierBrut, VersionDataset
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

def enregistrer_fichier(chemin, nom_source, nom_dataset, periode=None):
    # vient de l'exterieur : chemin, nom_source, nom_dataset, periode
    # determine ici : nom du fichier, empreinte, taille, colonnes, numero de version

    resultat = construire_contexte(chemin) # lit le fichier, renvoie indisponible s'il est introuvable ou vide
    if resultat["code"] != "succes":
        return resultat
    colonnes = resultat["contexte"]["colonnes"]

    empreinte = calculer_empreinte(chemin)

    with fabrique_session() as session:
        deja_depose = session.query(FichierBrut).filter_by(empreinte=empreinte).first()
        if deja_depose is not None:
            return {"code": "clarification", "message": "ce fichier a deja ete depose"}

        source = trouver_ou_creer_source(session, nom_source)
        dataset = trouver_ou_creer_dataset(session, source, nom_dataset)

        fichier = FichierBrut(
            source_id=source.id,
            nom_fichier=os.path.basename(chemin), # marche.csv, sans le dossier
            chemin=os.path.abspath(chemin), # chemin complet, pour le retrouver quel que soit le dossier de lancement
            empreinte=empreinte,
            taille_octets=os.path.getsize(chemin),
        )
        session.add(fichier)
        session.flush() # pour avoir fichier.id

        numero = session.query(VersionDataset).filter_by(dataset_id=dataset.id).count() + 1 # 1re version = 1, puis 2, 3...
        version = VersionDataset(
            dataset_id=dataset.id,
            fichier_brut_id=fichier.id,
            numero=numero,
            periode=periode,
            colonnes=colonnes,
        )
        session.add(version)
        session.commit() # un seul commit : tout est enregistre, ou rien

        return {"code": "succes", "dataset_id": dataset.id, "numero": numero, "fichier_brut_id": fichier.id}
