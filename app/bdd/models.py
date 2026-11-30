#sert a definir la BDD
from sqlalchemy import Column, Integer, String, DateTime, JSON, ForeignKey, func
from sqlalchemy.orm import declarative_base

Base = declarative_base() # la classe de depart, toutes nos tables vont en heriter

class Source(Base): # une classe = une table
    __tablename__ = "source" # le nom de la table dans PostgreSQL
    id = Column(Integer, primary_key=True) # numero unique, la BDD le donne toute seule
    nom = Column(String, nullable=False) # qui publie, ex: INSD. nullable=False : obligatoire
    site_web = Column(String) # facultatif
    cree_le = Column(DateTime, server_default=func.now()) # date d'ajout, remplie par la BDD

class Dataset(Base):
    __tablename__ = "dataset"
    id = Column(Integer, primary_key=True)
    source_id = Column(Integer, ForeignKey("source.id"), nullable=False) # a quelle source il appartient
    nom = Column(String, nullable=False) # ex: Marche public par region (nom du type de donnees,pas de l'element)
    description = Column(String) # facultatif
    cree_le = Column(DateTime, server_default=func.now())

class FichierBrut(Base):
    __tablename__ = "fichier_brut"
    id = Column(Integer, primary_key=True)
    source_id = Column(Integer, ForeignKey("source.id"), nullable=False) # d'ou vient le fichier
    nom_fichier = Column(String, nullable=False) # ex: marche.csv
    chemin = Column(String, nullable=False) # ou il est range sur le disque
    empreinte = Column(String, nullable=False) # signature du contenu (sha256), change si le fichier change
    #L'empreinte (aussi appelée hash, ici sha256) est une signature calculée à partir du contenu du fichier : une longue suite de caractères.e même fichier donne toujours la même empreinte ;
    #si on change un seul caractère dans le fichier, l'empreinte change complètement.
    #Elle sert à prouver, plus tard, que le fichier utilisé pour un calcul est bien celui qu'on avait reçu, et à repérer qu'on dépose deux fois le même fichier.
    taille_octets = Column(Integer) # facultatif
    depose_le = Column(DateTime, server_default=func.now())

class VersionDataset(Base):
    __tablename__ = "version_dataset"
    id = Column(Integer, primary_key=True)
    dataset_id = Column(Integer, ForeignKey("dataset.id"), nullable=False) # de quel dataset c'est une version
    fichier_brut_id = Column(Integer, ForeignKey("fichier_brut.id"), nullable=False) # quel fichier la contient
    numero = Column(Integer, nullable=False) # 1, 2, 3... une nouvelle version = un nouveau numero
    periode = Column(String) # facultatif, ex: 2023
    feuille = Column(String) # pour un fichier Excel : le nom de la feuille. Vide pour un CSV
    colonnes = Column(JSON) # les colonnes et leur type, ex: {"region": "texte", "montant": "nombre"}
    cree_le = Column(DateTime, server_default=func.now())
#Deux colonnes à retenir :
    #numero : quand un nouveau fichier arrive pour le même dataset, on crée la version 2, sans toucher à la version 1. On garde l'historique.
    #colonnes (type JSON) : une colonne qui stocke un petit dictionnaire, ici le nom et le type de chaque colonne du fichier. Le Traducteur en aura besoin pour savoir quelles colonnes existent avant de proposer une analyse.