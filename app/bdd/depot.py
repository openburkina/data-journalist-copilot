#sert a enregistrer un fichier dans le depot
import functools
import hashlib
import os
import logging
from app.bdd.connexion import fabrique_session
from app.bdd.models import Base, Source, Dataset, FichierBrut, VersionDataset, Transformation, TransformationLot, FicheDataset, StatutDataset
from app.contexte import construire_contexte
from app.bdd.fichiers import chemin_lisible, garder_le_contenu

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

def enregistrer_fichier(chemin, nom_source, nom_dataset, periode=None, feuille=None, journal=None, journal_lot=None):
    # vient de l'exterieur : chemin, nom_source, nom_dataset, periode, feuille (seulement pour un Excel)
    # journal : seulement pour un résultat du Dataset Builder, comment il a été fabriqué (voir la table transformation)
    # journal_lot : la même chose pour un dataset fabriqué à partir d'un dépôt de plusieurs fichiers
    # determine ici : nom du fichier, empreinte, taille, colonnes, numero de version

    resultat = construire_contexte(chemin, feuille) # lit le fichier, renvoie indisponible s'il est introuvable ou vide
    if resultat["code"] != "succes":
        return resultat
    colonnes = resultat["contexte"]["colonnes"]

    empreinte = calculer_empreinte(chemin)
    garder_le_contenu(chemin, empreinte) # seulement en ligne (GARDER_FICHIERS_EN_BASE)

    with fabrique_session() as session:
        if journal_lot is not None: # la table du journal des lots est créée la première fois, sans toucher aux autres
            Base.metadata.create_all(session.get_bind(), tables=[TransformationLot.__table__])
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
        if journal_lot is not None:
            session.flush()
            session.add(TransformationLot(version_resultat_id=version.id, **journal_lot))
        session.commit() # un seul commit : tout est enregistre, ou rien

        return {"code": "succes", "dataset_id": dataset.id, "numero": numero, "fichier_brut_id": fichier.id}

def fiche_en_dictionnaire(fiche, statut=None):
    # vient de l'exterieur : une ligne de la table fiche_dataset et une de statut_dataset, ou None
    # determine ici : la meme en dictionnaire ; sans fiche, tout est vide et rien n'est retire
    return {
        "lien_origine": (fiche.lien_origine or "") if fiche else "",
        "licence": (fiche.licence or "") if fiche else "",
        "confidentiel": bool(fiche.confidentiel) if fiche else False,
        "retire": bool(fiche.retire) if fiche else False,
        "valide": bool(statut.valide) if statut else False,
        "perime": bool(statut.perime) if statut else False,
    }

def fiabilite(fiche, colonnes):
    # vient de l'exterieur : la fiche d'un dataset et les colonnes de sa version
    # determine ici : la phrase affichee a cote du dataset. Des regles, jamais le LLM
    etat = "relu par l'équipe" if fiche["valide"] else "non validé par l'équipe"
    if "Page du PDF" in (colonnes or {}): # colonne ajoutee seulement par la lecture d'un PDF (gabarit_quotidien.py)
        etat = "contient des lignes lues dans un PDF, " + etat
    return ("périmé, " if fiche["perime"] else "") + etat

def lire_fiches():
    # determine ici : {dataset_id: sa fiche} pour les datasets qui en ont une
    with fabrique_session() as session:
        Base.metadata.create_all(session.get_bind(), tables=[FicheDataset.__table__, StatutDataset.__table__]) # creees la premiere fois
        fiches = {fiche.dataset_id: fiche for fiche in session.query(FicheDataset).all()}
        statuts = {statut.dataset_id: statut for statut in session.query(StatutDataset).all()}
        return {i: fiche_en_dictionnaire(fiches.get(i), statuts.get(i)) for i in {**fiches, **statuts}}

def lire_fiche(dataset_id):
    # vient de l'exterieur : dataset_id
    # determine ici : la fiche complete (avec la description, qui est rangee dans la table dataset)
    fiches = lire_fiches()
    with fabrique_session() as session:
        dataset = session.query(Dataset).filter_by(id=dataset_id).first()
        if dataset is None:
            return {"code": "clarification", "message": "ce dataset n'existe pas"}
        return {"code": "succes", "description": dataset.description or "", **fiches.get(dataset_id, fiche_en_dictionnaire(None))}

def enregistrer_fiche(dataset_id, description, lien_origine, licence, confidentiel, retire, valide=False, perime=False):
    # vient de l'exterieur : ce que le responsable a ecrit dans la fiche
    # determine ici : rien, on verifie et on range
    lien_origine = lien_origine.strip()
    # choix metier : un lien commence par http:// ou https://, sinon il pourrait faire executer du code dans la page
    if lien_origine and not lien_origine.lower().startswith(("http://", "https://")):
        return {"code": "clarification", "message": "le lien doit commencer par http:// ou https://"}
    with fabrique_session() as session:
        Base.metadata.create_all(session.get_bind(), tables=[FicheDataset.__table__, StatutDataset.__table__])
        dataset = session.query(Dataset).filter_by(id=dataset_id).first()
        if dataset is None:
            return {"code": "clarification", "message": "ce dataset n'existe pas"}
        dataset.description = description.strip()[:1000] or None
        session.merge(FicheDataset(dataset_id=dataset_id, lien_origine=lien_origine[:500], licence=licence.strip()[:200],
                                   confidentiel=confidentiel, retire=retire)) # merge : ajoute, ou remplace
        session.merge(StatutDataset(dataset_id=dataset_id, valide=valide, perime=perime))
        session.commit()
    return {"code": "succes"}

@functools.lru_cache(maxsize=16) # garde les derniers resultats : un fichier inchange (meme empreinte) n'est pas relu a chaque question
def lire_contexte(chemin, feuille, empreinte):
    return construire_contexte(chemin, feuille) # ta fonction

def datasets_d_origine(session, version, fiches):
    # vient de l'exterieur : la version interrogee et les fiches des datasets
    # determine ici : les datasets d'origine qui ont servi a la construire, liste vide si elle n'a pas ete construite
    # choix métier : on remonte jusqu'aux datasets d'origine, meme si un dataset construit a servi a en construire un autre
    # choix métier : seules les constructions sur des datasets sont suivies (journal "transformation"), pas les imports par lot
    journal = session.query(Transformation).filter_by(version_resultat_id=version.id).first()
    if journal is None:
        return []

    origines = []
    deja_vus = set() # (dataset_id, version) : un dataset utilise deux fois n'est cite qu'une fois
    a_visiter = list(journal.entrees) # une copie : la liste s'allonge quand on remonte d'un cran
    for entree in a_visiter:
        cle = (entree["dataset_id"], entree["version"])
        if cle in deja_vus:
            continue
        deja_vus.add(cle)

        ancienne = session.query(VersionDataset).filter_by(dataset_id=entree["dataset_id"], numero=entree["version"]).first()
        avant = None if ancienne is None else session.query(Transformation).filter_by(version_resultat_id=ancienne.id).first()
        if avant is not None: # lui aussi a ete construit : on regarde de quoi
            a_visiter.extend(avant.entrees)
            continue

        dataset = session.query(Dataset).filter_by(id=entree["dataset_id"]).first()
        fichier = None if ancienne is None else session.query(FichierBrut).filter_by(id=ancienne.fichier_brut_id).first()
        source = None if dataset is None else session.query(Source).filter_by(id=dataset.source_id).first()
        fiche = fiches.get(entree["dataset_id"], fiche_en_dictionnaire(None))
        origines.append({
            "source": source.nom if source else None,
            "dataset": dataset.nom if dataset else f"dataset {entree['dataset_id']}",
            "version": entree["version"],
            "fichier": fichier.nom_fichier if fichier else None,
            "feuille": ancienne.feuille if ancienne else None,
            "empreinte": entree["empreinte"], # celle notee au moment de la construction
            "lien_origine": fiche["lien_origine"] or None,
            "licence": fiche["licence"] or None,
        })
    return origines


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

        chemin = chemin_lisible(fichier.chemin, fichier.empreinte)
        # le fichier a-t-il disparu, ou ete touche depuis le depot ?
        if not os.path.isfile(chemin) or calculer_empreinte(chemin) != fichier.empreinte:
            logging.error(f"le fichier {fichier.chemin} est absent ou ne correspond plus a son empreinte du depot")
            return {"code": "indisponible", "message": "service momentanément indisponible"}

        resultat = dict(lire_contexte(chemin, version.feuille, fichier.empreinte)) # dict : une copie, on va y ajouter la provenance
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
            "depose_le": fichier.depose_le.date().isoformat() if fichier.depose_le else None, # la date du depot du fichier
        }
        fiche = lire_fiches().get(dataset.id, fiche_en_dictionnaire(None))
        resultat["provenance"].update({"lien_origine": fiche["lien_origine"] or None, "licence": fiche["licence"] or None,
                                         "fiabilite": fiabilite(fiche, version.colonnes)})
        resultat["provenance"]["origines"] = datasets_d_origine(session, version, lire_fiches())
        return resultat

def lister_datasets():
    # rien ne vient de l'exterieur : on liste ce qu'il y a dans le depot
    liste = []
    fiches = lire_fiches()
    with fabrique_session() as session:
        for dataset in session.query(Dataset).all():
            fiche = fiches.get(dataset.id, fiche_en_dictionnaire(None))
            source = session.query(Source).filter_by(id=dataset.source_id).first()
            version = session.query(VersionDataset).filter_by(dataset_id=dataset.id).order_by(VersionDataset.numero.desc()).first()
            liste.append({
                "dataset_id": dataset.id,
                "dataset": dataset.nom,
                "source": source.nom,
                "derniere_version": version.numero if version else None,
                "periode": version.periode if version else None,
                "feuille": version.feuille if version else None,
                "description": dataset.description or "",
                "fiabilite": fiabilite(fiche, version.colonnes if version else None),
                **fiche, # ** : lien_origine, licence, confidentiel, retire, valide, perime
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
