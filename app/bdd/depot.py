#sert a enregistrer un fichier dans le depot
import hashlib
from app.bdd.models import Source, Dataset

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
