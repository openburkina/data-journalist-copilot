#sert a calculer le resultat a partir de la spec validee. Version minimale : on sait seulement compter
import pandas as pd

from app.bdd.connexion import fabrique_session
from app.bdd.models import VersionDataset, FichierBrut

VIDE = "(non renseigné)" # ce qu'on affiche pour une case vide


def charger_tableau(dataset_id):
    # vient de l'exterieur : dataset_id (celui de la spec validee)
    # determine ici : le tableau pandas de la derniere version de ce dataset
    with fabrique_session() as session:
        version = session.query(VersionDataset).filter_by(dataset_id=dataset_id).order_by(VersionDataset.numero.desc()).first()
        fichier = session.query(FichierBrut).filter_by(id=version.fichier_brut_id).first()
        chemin = fichier.chemin
        feuille = version.feuille

    if chemin.lower().endswith(".xlsx"):
        return pd.read_excel(chemin, sheet_name=feuille if feuille is not None else 0)
    return pd.read_csv(chemin)


def simplifier(texte): # pour comparer deux textes sans tenir compte des majuscules ni des espaces au bord
    return str(texte).strip().casefold()


def appliquer_filtre(tableau, filtre):
    # vient de l'exterieur : le tableau et un filtre de la spec (column, operator, value)
    # determine ici : le tableau avec seulement les lignes qui respectent le filtre
    colonne = tableau[filtre["column"]]
    operateur = filtre["operator"]
    valeur = filtre["value"]

    if pd.api.types.is_datetime64_any_dtype(colonne):
        valeur = pd.Timestamp(valeur) # "2020-01-01" -> vraie date
    elif not pd.api.types.is_numeric_dtype(colonne):
        colonne = colonne.map(simplifier, na_action="ignore") # na_action : les cases vides restent vides
        valeur = simplifier(valeur)

    if operateur == "contains":
        garde = colonne.str.contains(valeur, regex=False, na=False) # regex=False : le mot est cherche tel quel
    elif operateur == "=":
        garde = colonne == valeur
    elif operateur == "!=":
        garde = colonne != valeur
    elif operateur == ">":
        garde = colonne > valeur
    elif operateur == ">=":
        garde = colonne >= valeur
    elif operateur == "<":
        garde = colonne < valeur
    else: # "<=" : la validation n'en laisse pas passer d'autre
        garde = colonne <= valeur

    return tableau[garde & colonne.notna()] # une case vide ne respecte aucun filtre


def ecrire_valeur(valeur): # la valeur d'une case, prete a etre affichee
    if pd.isna(valeur):
        return VIDE
    if isinstance(valeur, pd.Timestamp):
        return valeur.strftime("%Y-%m-%d")
    return str(valeur).strip()


def agreger(colonne, aggregation):
    colonne = colonne.dropna()
    if colonne.empty: # si colonne est vide: retourne None
        return None

    if aggregation == "sum":
        resultat=colonne.sum()
    elif aggregation == "mean":
        resultat=colonne.mean()
    elif aggregation == "max":
        resultat=colonne.max()
    elif aggregation == "min":
        resultat=colonne.min()

    if isinstance(resultat, pd.Timestamp):  # une date (min ou max sur une colonne de date)
        return ecrire_valeur(resultat)  #avant : Timestamp('2020-01-31 00:00:00') un objet date---->après : "2020-01-31 un simple texte
    #ecrire_valeur enlève l'heure (ici 00:00:00, qui n'apporte rien) et en fait un texte.
    
    return resultat.item()  # nombre pandas -> nombre python
    #Pandas a ses propres types (int64), faits pour calculer vite sur de grandes colonnes. Mais mon API répond en JSON (le format texte que l'interface lit), et l'outil qui l'écrit ne connaît pas int64


def calculer_sur_tableau(tableau, spec):
    # vient de l'exterieur : le tableau du dataset et la spec validee
    # determine ici : les nombres. Le LLM n'intervient pas, c'est pandas qui compte
    if spec["intent"] == "trend" or (spec["aggregation"] != "count" and spec["group_by"]):
        return {"calcule": False, "raison": "ce calcul n'est pas encore pris en charge (évolution dans le temps, ou somme, moyenne, minimum et maximum par groupe)"}

    for filtre in spec["filters"]:
        tableau = appliquer_filtre(tableau, filtre)

    if spec["metric"] is not None: # compter une colonne = compter ses cases remplies
        tableau = tableau[tableau[spec["metric"]].notna()]

    total = len(tableau)

    if spec["aggregation"] != "count" and not spec["group_by"]: # somme, moyenne, min ou max, sans groupe
        valeur = agreger(tableau[spec["metric"]], spec["aggregation"]) # ta fonction fait le calcul(somme, moyenne, min ou max)
        return {"calcule": True, "valeur_calculee": valeur, "lignes": []} # "valeur_calculee" est le gros chiffre affiche par l'interface
    if not spec["group_by"]: #sans groupe mais count
        return {"calcule": True, "valeur_calculee": total, "lignes": [{"nombre": total}]}

    # COMPTAGE PAR GROUPE (ex : "combien de marchés par type et par nombre de lots ?")
    # tableau : le contenu du dataset chargé par pandas (après les filtres)
    # une ligne : un enregistrement entier, avec toutes ses colonnes
    # spec["group_by"] : les noms des colonnes sur lesquelles on regroupe

    groupes = {} # cle = les valeurs simplifiees, pour que "DEMANDE DE PRIX" et "Demande de prix" aillent ensemble
    # iterrows (pandas) : donne les lignes une par une ; "_" reçoit le numéro de ligne, qu'on n'utilise pas


    for _, ligne in tableau.iterrows(): # iterrows donne les lignes une par une

        # les cases de cette ligne dans les colonnes de group_by, en texte
        # ex : ["Demande de prix à commandes", "1.0"]
        valeurs = [ecrire_valeur(ligne[colonne]) for colonne in spec["group_by"]]
        # la même chose simplifiée (minuscules), pour reconnaître le groupe
        # tuple (Python) : une liste non modifiable ; une liste ne peut pas servir de clé de dictionnaire
        cle = tuple(simplifier(v) for v in valeurs)
        if cle not in groupes:
            # zip (Python) : met deux listes face à face (nom de colonne, valeur)
            # dict : transforme ces paires en dictionnaire
            # ex : {"TYPE DE MARCHÉ": "Demande de prix à commandes", "Nombre de lots": "1.0"}
            groupes[cle] = dict(zip(spec["group_by"], valeurs)) # on garde la premiere ecriture rencontree
            groupes[cle]["nombre"] = 0
        groupes[cle]["nombre"] += 1

    lignes = sorted(groupes.values(), key=lambda g: g["nombre"], reverse=spec["order"] != "asc") # sans ordre demande : du plus grand au plus petit
    if spec["limit"] is not None:
        lignes = lignes[:spec["limit"]]

    return {"calcule": True, "valeur_calculee": total, "lignes": lignes}


def calculer(spec):
    return calculer_sur_tableau(charger_tableau(spec["dataset_id"]), spec)
