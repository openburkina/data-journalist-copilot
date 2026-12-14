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


def calculer_sur_tableau(tableau, spec):
    # vient de l'exterieur : le tableau du dataset et la spec validee
    # determine ici : les nombres. Le LLM n'intervient pas, c'est pandas qui compte
    if spec["aggregation"] != "count" or spec["intent"] == "trend":
        return {"calcule": False, "raison": "ce calcul n'est pas encore pris en charge (seulement le comptage)"}

    for filtre in spec["filters"]:
        tableau = appliquer_filtre(tableau, filtre)

    if spec["metric"] is not None: # compter une colonne = compter ses cases remplies
        tableau = tableau[tableau[spec["metric"]].notna()]

    total = len(tableau)
    if not spec["group_by"]:
        return {"calcule": True, "total": total, "lignes": [{"nombre": total}]}

    groupes = {} # cle = les valeurs simplifiees, pour que "DEMANDE DE PRIX" et "Demande de prix" aillent ensemble
    for _, ligne in tableau.iterrows(): # iterrows donne les lignes une par une
        valeurs = [ecrire_valeur(ligne[colonne]) for colonne in spec["group_by"]]
        cle = tuple(simplifier(v) for v in valeurs)
        if cle not in groupes:
            groupes[cle] = dict(zip(spec["group_by"], valeurs)) # on garde la premiere ecriture rencontree
            groupes[cle]["nombre"] = 0
        groupes[cle]["nombre"] += 1

    lignes = sorted(groupes.values(), key=lambda g: g["nombre"], reverse=spec["order"] != "asc") # sans ordre demande : du plus grand au plus petit
    if spec["limit"] is not None:
        lignes = lignes[:spec["limit"]]

    return {"calcule": True, "total": total, "lignes": lignes}


def calculer(spec):
    return calculer_sur_tableau(charger_tableau(spec["dataset_id"]), spec)
