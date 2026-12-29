# retrouver les fichiers déposés, même si le disque du serveur a été effacé
# en ligne, beaucoup d'hébergeurs effacent le disque à chaque redémarrage : on garde alors une copie des fichiers dans la base
import logging
import os
import tempfile

from app.bdd.connexion import fabrique_session, moteur
from app.bdd.models import Base, ContenuFichier
from app.config import GARDER_FICHIERS_EN_BASE

# les fichiers reconstruits depuis la base vont dans le dossier temporaire du système
DOSSIER_RESTAURES = os.path.join(tempfile.gettempdir(), "depot_restaure")


def garder_le_contenu(chemin, empreinte):
    # vient de l'extérieur : un fichier qu'on vient de déposer
    # détermine ici : rien, il copie le fichier dans la base si la mise en ligne le demande
    if not GARDER_FICHIERS_EN_BASE:
        return
    Base.metadata.create_all(moteur, tables=[ContenuFichier.__table__]) # créée la première fois
    with fabrique_session() as session:
        if session.query(ContenuFichier.empreinte).filter_by(empreinte=empreinte).first() is None:
            with open(chemin, "rb") as fichier:
                session.add(ContenuFichier(empreinte=empreinte, octets=fichier.read()))
            session.commit()


def chemin_lisible(chemin, empreinte):
    # vient de l'extérieur : où le fichier était rangé, et son empreinte
    # détermine ici : un chemin où le lire. L'empreinte est toujours revérifiée ensuite par celui qui lit
    if os.path.isfile(chemin) or not GARDER_FICHIERS_EN_BASE:
        return chemin
    # choix métier : le nom reconstruit porte l'empreinte, deux fichiers différents ne se mélangent jamais
    restaure = os.path.join(DOSSIER_RESTAURES, empreinte + os.path.splitext(chemin)[1].lower())
    if os.path.isfile(restaure):
        return restaure
    Base.metadata.create_all(moteur, tables=[ContenuFichier.__table__])
    with fabrique_session() as session:
        garde = session.query(ContenuFichier).filter_by(empreinte=empreinte).first()
    if garde is None:
        logging.error(f"fichier introuvable sur le disque et dans la base : {chemin}")
        return chemin
    os.makedirs(DOSSIER_RESTAURES, exist_ok=True)
    with open(restaure, "wb") as fichier:
        fichier.write(garde.octets)
    return restaure
