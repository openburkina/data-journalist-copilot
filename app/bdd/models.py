#sert a definir la BDD
from sqlalchemy import Boolean, Column, Integer, String, Text, DateTime, JSON, ForeignKey, LargeBinary, func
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

class Transformation(Base): # le journal : comment une version a été fabriquée par le Dataset Builder
    __tablename__ = "transformation"
    id = Column(Integer, primary_key=True)
    version_resultat_id = Column(Integer, ForeignKey("version_dataset.id"), nullable=False) # la version créée
    version_source_id = Column(Integer, ForeignKey("version_dataset.id"), nullable=False) # la version transformée
    entrees = Column(JSON, nullable=False) # chaque fichier utilisé : dataset, version, empreinte
    operations = Column(JSON, nullable=False) # la Transformation Spec, dans l'ordre : de quoi refaire le même résultat
    problemes = Column(JSON, nullable=False) # les cases qui ont résisté : opération, ligne, message
    cree_le = Column(DateTime, server_default=func.now())
# une table à part, et pas une colonne ajoutée à version_dataset : create_all crée les tables qui manquent mais ne modifie pas celles qui existent

class TransformationLot(Base): # le journal d'un dataset fabriqué à partir de plusieurs fichiers déposés d'un coup
    __tablename__ = "transformation_lot"
    id = Column(Integer, primary_key=True)
    version_resultat_id = Column(Integer, ForeignKey("version_dataset.id"), nullable=False) # la version créée
    entrees = Column(JSON, nullable=False) # chaque fichier reçu : nom, feuille, empreinte
    renommages = Column(JSON, nullable=False) # pour chaque feuille : ancien titre de colonne -> nouveau
    operations = Column(JSON, nullable=False) # la recette, dans l'ordre
    problemes = Column(JSON, nullable=False) # les cases qui ont résisté : fichier, feuille, ligne, message
    lignes_retirees = Column(JSON, nullable=False) # les lignes qui recopiaient les titres : fichier, feuille, ligne
    cree_le = Column(DateTime, server_default=func.now())

class DecoupageMarche(Base): # un document déjà découpé par marché : combien de marchés on y a reconnus
    __tablename__ = "decoupage_marche"
    document_id = Column(Integer, ForeignKey("document.id"), primary_key=True)
    nombre_marches = Column(Integer, nullable=False) # 0 = pas de marché reconnu, les chunks ordinaires servent

class PassageMarche(Base): # un passage qui ne parle que d'un marché
    __tablename__ = "passage_marche"
    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("document.id"), nullable=False)
    page = Column(Integer, nullable=False)
    rang = Column(Integer) # 1er, 2e... marché du document ; vide = non identifié
    numero = Column(String) # le numéro du marché, s'il a été lu
    marche = Column(Text) # son nom court : numéro, autorité, objet
    texte = Column(Text, nullable=False)

class FicheDataset(Base): # ce que le responsable sait d'un dataset, en plus de ses fichiers
    __tablename__ = "fiche_dataset"
    dataset_id = Column(Integer, ForeignKey("dataset.id"), primary_key=True)
    lien_origine = Column(String) # la page officielle où le fichier a été pris
    licence = Column(String)
    confidentiel = Column(Boolean, nullable=False, default=False) # True : aucune ligne n'est envoyée aux modèles en ligne
    retire = Column(Boolean, nullable=False, default=False) # True : plus proposé dans les questions

class ApercuVersion(Base): # quelques lignes d'une version, lues une seule fois dans le fichier
    __tablename__ = "apercu_version"
    version_id = Column(Integer, ForeignKey("version_dataset.id"), primary_key=True)
    lignes = Column(JSON, nullable=False)

class Vecteur(Base): # le sens d'un texte (un chunk ou un dataset) sous forme d'une liste de nombres : un embedding
    __tablename__ = "vecteur"
    id = Column(Integer, primary_key=True)
    objet = Column(String, nullable=False) # "chunk" ou "dataset"
    objet_id = Column(Integer, nullable=False)
    modele = Column(String, nullable=False) # les vecteurs de deux modèles différents ne se comparent pas
    empreinte_texte = Column(String, nullable=False) # si le texte change, le vecteur est recalculé
    valeurs = Column(JSON, nullable=False)

class ContenuFichier(Base): # les octets d'un fichier, gardés en base quand le disque du serveur est effacé à chaque redémarrage
    __tablename__ = "contenu_fichier"
    empreinte = Column(String, primary_key=True)
    octets = Column(LargeBinary, nullable=False)

class Document(Base):
    __tablename__ = "document"
    id = Column(Integer, primary_key=True)
    fichier_brut_id = Column(Integer, ForeignKey("fichier_brut.id"), nullable=False) # le PDF d'origine, range dans fichier_brut comme les CSV et les Excel (sa source, son empreinte)
    titre = Column(String, nullable=False) # le titre inscrit dans le PDF, sinon le nom du fichier
    periode = Column(String) # facultatif, ex: 2020
    nombre_pages = Column(Integer, nullable=False)
    nombre_pages_sans_texte = Column(Integer, nullable=False) # pages ou on n'a pas pu lire de texte (souvent des scans). 0 = tout le PDF a ete lu
    cree_le = Column(DateTime, server_default=func.now())

class ExtractionDocument(Base): # les tables lues dans un PDF, avec les corrections du journaliste
    __tablename__ = "extraction_document"
    document_id = Column(Integer, ForeignKey("document.id"), primary_key=True)
    marches = Column(JSON, nullable=False)
    lignes = Column(JSON, nullable=False) # les soumissionnaires
    remarques = Column(JSON, nullable=False)
    confirmes = Column(JSON, nullable=False) # les doutes relus et confirmés tels quels
    corrections = Column(JSON, nullable=False) # chaque case changée à la main : avant, après

class StatutDataset(Base): # ce que l'équipe dit de la fiabilité d'un dataset
    __tablename__ = "statut_dataset"
    dataset_id = Column(Integer, ForeignKey("dataset.id"), primary_key=True)
    valide = Column(Boolean, nullable=False, default=False) # relu par l'équipe
    perime = Column(Boolean, nullable=False, default=False) # une version plus récente existe ailleurs

class Chunk(Base):
    __tablename__ = "chunk"
    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("document.id"), nullable=False) # de quel document vient ce morceau
    numero = Column(Integer, nullable=False) # 1, 2, 3... l'ordre du morceau dans le document
    page = Column(Integer, nullable=False) # la page du PDF d'ou vient le texte (un chunk ne passe jamais d'une page a l'autre). Sert a citer la source
    texte = Column(Text, nullable=False) # Text et pas String : un chunk peut faire plusieurs centaines de caracteres
    nombre_caracteres = Column(Integer, nullable=False)
    cree_le = Column(DateTime, server_default=func.now())
#Un chunk est un morceau de texte d'un document, assez petit pour etre retrouve et cite avec sa page.
    #Plus tard, chaque chunk recevra un vecteur (pgvector) pour que la recherche trouve les chunks qui parlent de la question.
