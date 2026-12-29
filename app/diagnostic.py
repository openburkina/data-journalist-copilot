#sert a diagnostiquer un tableau sans l'ouvrir a la main : quels nettoyages il lui faut, et quelles cases vont resister
# aucun LLM ici : des règles fixes, donc le même fichier donne toujours le même diagnostic, et ça ne coûte rien
import re
import sys

import pandas as pd

from app.constructeur import appliquer_transformations, convertir_type, decrire_operation, lire_fusions, separer_case, trouver_taxe, PAS_DE_VALEUR
from app.modele_transformation import TransformationSpec

# choix métier : on propose un nettoyage si au moins 8 cases remplies sur 10 ont la même forme
SEUIL = 0.8
# choix métier : une colonne dont le titre contient un de ces mots est un identifiant, on ne la passe jamais en nombres
MOTS_IDENTIFIANT = ("numéro", "numero", "n°", "contact", "référence", "reference")
TITRES_IDENTIFIANT = ("lot", "rang") # le titre exact : "Nombre de lots" reste un nombre


def forme_de_la_case(valeur, titre=""):
    # vient de l'extérieur : valeur (le contenu d'une case) et titre (le nom de sa colonne)
    # détermine ici : à quoi elle ressemble : "vide", "nombre", "date", "duree", "fourchette", "chiffres" ou "texte"

    # RECONNAÎTRE UNE CASE (ex : "2 mois /lot" ----> "duree", "1 500 000" ----> "nombre")
    if pd.isna(valeur):
        return "vide"
    texte = str(valeur).strip().casefold()
    # choix métier : des tirets seuls ou "NEANT" veulent dire "pas de valeur", comme pour la séparation
    if re.fullmatch(PAS_DE_VALEUR, texte):
        return "vide"
    # on demande au moteur lui-même : [1] est le problème qu'il rencontre, None si la case se lit bien
    if convertir_type(valeur, "numerique", titre)[1] is None:
        return "nombre"
    if convertir_type(valeur, "date")[1] is None:
        return "date"
    # \d\)? : un chiffre, suivi ou non d'une parenthèse : "2 mois", "(03) mois"
    # choix métier : au-delà de 60 caractères c'est une phrase qui parle d'une durée, pas une durée
    if len(texte) <= 60 and re.search(r"\d\)?\s*(mois|jour)", texte):
        return "duree"
    # FOURCHETTE : le moteur arrive à en tirer un minimum, un maximum, ou les deux ("a--b", "mini ... maxi", "maxi: b")
    premier, second, probleme = separer_case(valeur, "--", "both", titre)
    if probleme is None:
        montants = [x for x in (premier, second) if x is not None]
        if not montants: # juste le mot "mini:" : la case ne contient aucun montant
            return "vide"
        if all(convertir_type(x, "numerique", titre)[1] is None for x in montants):
            return "fourchette"
    if re.match(r"\d", texte): # re.match : seulement au début du texte
        return "chiffres"
    return "texte"


def est_un_identifiant(titre):
    # vient de l'extérieur : un titre de colonne
    # détermine ici : True si ses cases sont des numéros qu'on ne calcule pas (ex : "Numéro du marché", "Lot")
    return any(mot in titre.casefold() for mot in MOTS_IDENTIFIANT) or titre.strip().casefold() in TITRES_IDENTIFIANT


def diagnostiquer_colonne(titre, colonne):
    # vient de l'extérieur : titre (le nom de la colonne) et colonne (ses cases)
    # détermine ici : les opérations à proposer, et une remarque si on voit un problème qu'on ne sait pas régler

    # pandas a déjà lu la colonne comme des nombres ou des dates : rien à faire
    if pd.api.types.is_numeric_dtype(colonne) or pd.api.types.is_datetime64_any_dtype(colonne):
        return [], None
    formes = [forme_de_la_case(valeur, titre) for valeur in colonne]
    formes = [forme for forme in formes if forme != "vide"]
    if not formes:
        return [], None

    def part(*voulues): # la proportion des cases remplies qui ont une de ces formes
        return sum(forme in voulues for forme in formes) / len(formes)

    cast = {"operation": "cast", "column": titre, "to": "numerique"}
    if part("date") >= SEUIL:
        return [{"operation": "cast", "column": titre, "to": "date"}], None
    if est_un_identifiant(titre):
        return [], None

    # DURÉES (ex : "2 mois", "30 jours" et 45 dans la même colonne ----> 60, 30 et 45)
    if "duree" in formes and part("duree", "nombre") >= SEUIL:
        textes = " ".join(str(valeur) for valeur in colonne.dropna()).casefold()
        operations = []
        # choix métier : 1 mois = 30 jours ; les autres unités (semaines, années) ne sont pas reconnues
        for unite, facteur in (("mois", 30.0), ("jour", 1.0)):
            if unite in textes:
                operations.append({"operation": "convert_unit", "column": titre, "from_unit": unite, "to_unit": "jours", "factor": facteur})
        return operations + [cast], None

    # choix métier : une colonne dont le titre ne dit pas la taxe mais dont les montants mélangent TTC et HTVA reste en texte
    melange = None
    if trouver_taxe(titre) is None:
        taxes = {trouver_taxe(str(valeur)) for valeur in colonne.dropna()} - {None} # - {None} : sans les cases muettes
        if len(taxes) > 1:
            melange = f"« {titre} » : mélange des montants TTC et HTVA, laissée en texte"

    # MONTANTS ET FOURCHETTES MÉLANGÉS (ex : "28 175 000" et "7 056 400--13 328 100" ----> colonnes minimum et maximum)
    # choix métier : dès qu'il y a une fourchette, on fait deux colonnes ; un montant seul va dans les deux
    if "fourchette" in formes and part("fourchette", "nombre") >= SEUIL:
        if melange:
            return [], melange
        noms = [f"{titre} minimum", f"{titre} maximum"]
        operations = [{"operation": "split", "column": titre, "separator": "--", "into": noms, "single_value": "both"}]
        return operations + [{"operation": "cast", "column": nom, "to": "numerique"} for nom in noms], None

    if part("nombre") >= SEUIL:
        return ([], melange) if melange else ([cast], None)

    if part("chiffres", "nombre", "duree", "fourchette") >= SEUIL:
        return [], f"« {titre} » : surtout des chiffres, mais écrits de façons que je ne sais pas lire"
    # une colonne de montants qui reste en texte est toujours signalée, jamais laissée en silence
    if "montant" in titre.casefold() and part("chiffres", "nombre", "fourchette") >= 0.2:
        return [], f"« {titre} » : montants écrits de trop de façons différentes, laissée en texte"
    return [], None


def colonnes_fusionnees(tableau, fusions):
    # vient de l'extérieur : tableau et fusions (le résultat de lire_fusions, None si ce n'est pas un Excel)
    # détermine ici : deux listes, les colonnes à recopier et les colonnes de montants qu'on ne recopie pas
    a_remplir, montants = [], []
    for titre, groupes in (fusions or {}).items(): # (fusions or {}) : un dictionnaire vide si fusions vaut None
        # fin > debut : la fusion couvre plusieurs lignes (une fusion sur la largeur ne nous concerne pas)
        if titre in tableau.columns and isinstance(titre, str) and any(fin > debut for debut, fin in groupes):
            # choix métier : un montant écrit une fois pour plusieurs lignes n'est pas recopié, une somme le compterait plusieurs fois
            (montants if "montant" in titre.casefold() else a_remplir).append(titre)
    return a_remplir, montants


def remarque_montant_fusionne(titre):
    return f"« {titre} » a des cellules fusionnées, non recopiées : un montant serait compté plusieurs fois"


def proposer_colonnes(tableau):
    # vient de l'extérieur : tableau (un dataset, ou plusieurs fichiers de même format mis bout à bout)
    # détermine ici : les opérations à proposer colonne par colonne, et les remarques
    operations = []
    remarques = []
    for titre in tableau.columns:
        if not isinstance(titre, str): # un titre qui est un nombre ou une date : la Spec n'accepte que du texte
            remarques.append(f"titre de colonne qui n'est pas du texte : {titre}")
            continue
        if len(titre.strip()) < 3:
            remarques.append(f"titre de colonne suspect : « {titre} »")
        proposees, remarque = diagnostiquer_colonne(titre, tableau[titre])
        operations += proposees
        if remarque:
            remarques.append(remarque)
    return operations, remarques


def diagnostiquer(tableau, fusions=None):
    # vient de l'extérieur : tableau (lu par pandas) et fusions (le résultat de lire_fusions, None si ce n'est pas un Excel)
    # détermine ici : la recette proposée (opérations et phrases), les cases qui vont résister, et les remarques
    # rien n'est modifié ni enregistré

    operations = []

    # 1. LES CELLULES FUSIONNÉES D'ABORD : il faut remplir les cases avant de les convertir
    a_remplir, gardees = colonnes_fusionnees(tableau, fusions)
    for titre in a_remplir:
        operations.append({"operation": "handle_missing", "column": titre, "method": "fill_merged"})

    # 2. CHAQUE COLONNE
    proposees, remarques = proposer_colonnes(tableau)
    operations += proposees
    remarques += [remarque_montant_fusionne(titre) for titre in gardees]

    # 3. L'ESSAI À BLANC : le moteur exécute la recette sur une copie, pour compter les cases qui résistent
    exceptions = []
    apres = tableau
    if operations:
        # la même vérification de forme que pour une demande du journaliste
        operations = TransformationSpec(dataset_id=0, transformations=operations).model_dump()["transformations"]
        apres, problemes = appliquer_transformations(tableau, operations, fusions) # le tableau d'origine n'est pas touché
        for numero, operation in enumerate(operations, start=1):
            # choix métier : une case vide hors de toute fusion est normale (ex : seul le gagnant a un attributaire)
            if operation["operation"] == "handle_missing":
                continue
            cas = [probleme["message"] for probleme in problemes if probleme["operation"] == numero]
            if cas:
                exceptions.append({"etape": numero, "nombre": len(cas), "exemples": cas[:3]})

    # 4. LES DOUBLONS, comptés après la recette : avant, deux lignes paraissent pareilles quand leur numéro est dans une cellule fusionnée
    doubles = int(apres.dropna(how="all").duplicated().sum()) # duplicated (pandas) : True pour une ligne déjà vue
    if doubles:
        remarques.append(f"{doubles} ligne(s) en double, non retirées")

    return {
        "lignes": len(tableau),
        "operations": operations,
        "etapes": [decrire_operation(operation) for operation in operations],
        "exceptions": exceptions,
        "remarques": remarques,
    }


if __name__ == "__main__":
    # ex : python -m app.diagnostic "data/SEGUERIM_2895.xlsx"
    chemin = sys.argv[1] # sys.argv : ce qui est écrit après la commande
    # sheet_name=None : toutes les feuilles, dans un dictionnaire {nom: tableau}
    for feuille, tableau in pd.read_excel(chemin, sheet_name=None).items():
        tableau = tableau.dropna(axis=1, how="all") # les colonnes totalement vides ne comptent pas
        if tableau.empty:
            print(f"\n=== {feuille} : vide")
            continue
        d = diagnostiquer(tableau, lire_fusions(chemin, feuille))
        print(f"\n=== {feuille} : {d['lignes']} lignes, {len(d['operations'])} étape(s)")
        for numero, etape in enumerate(d["etapes"], start=1):
            cas = next((e for e in d["exceptions"] if e["etape"] == numero), None) # next : le premier trouvé, sinon None
            print(f"  {numero}. {etape}" + (f"   [{cas['nombre']} à vérifier, ex : {cas['exemples'][0][:70]}]" if cas else ""))
        for remarque in d["remarques"]:
            print(f"  ! {remarque}")
