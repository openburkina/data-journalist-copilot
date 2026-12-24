# construit un nouveau dataset à partir de la Transformation Spec validée. Le fichier d'origine n'est jamais modifié
import re
from datetime import datetime

import openpyxl
import pandas as pd


def lire_nombre(texte):
    # vient de l'extérieur : un texte qui doit contenir seulement un nombre
    # détermine ici : le nombre, ou None si le texte est mal écrit

    # NOMBRE BIEN ÉCRIT ? (3 formes acceptées, séparées par | qui veut dire "ou"), -? : un signe moins facultatif
    # milliers par groupes de 3 chiffres : "1 500 000" ; simple ou à virgule : "30", "1,5" ; à point : "1.5" mais pas "1.000"
    # choix métier : un espace entre groupes de 3 chiffres = milliers ("lot 2 100 mois" ----> 2100, on lit ce qui est écrit)
    # choix métier : un nombre mal écrit ("1 00", "1.000") donne une case vide, on ne devine pas
    bien_ecrit = r"-?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:,\d+)?|\d+(?:,\d+)?|\d+\.(?:\d{1,2}|\d{4,}))"
    texte = texte.strip() # enlève les espaces au début et à la fin
    # re.fullmatch : le texte en entier doit suivre une des formes
    if not re.fullmatch(bien_ecrit, texte):
        return None
    # re.sub : remplace les espaces par rien ; "1 000" ----> "1000" ; puis la virgule devient un point
    return float(re.sub(r"\s", "", texte).replace(",", "."))


def convertir_case(valeur, from_unit, factor):
    # vient de l'extérieur : valeur (le contenu d'une case), from_unit (ex : "mois") et factor (ex : 30) écrits dans la demande
    # détermine ici : deux choses, la nouvelle valeur et le problème rencontré (None si tout va bien)

    # CONVERSION D'UNE CASE (ex : "2 mois /lot" ----> 60)
    # pd.isna (pandas) : répond True si la case est vide
    if pd.isna(valeur):
        return valeur, None # une case vide reste vide, ce n'est pas un problème

    # str : transforme en texte, car 30 est un nombre ; casefold (Python) : tout en minuscules, "Mois" = "mois"
    texte = str(valeur).casefold()
    unite = from_unit.casefold()
    if unite not in texte:
        return valeur, None # pas de "mois" : on ne touche pas, ex : 30 ----> 30

    # FOURCHETTE (ex : "2 à 3 mois") : on ne sait pas si c'est 2 ou 3
    # un chiffre, puis un mot ou un signe qui relie (à, a, au, ou, et, -, –, /), puis un nombre collé à l'unité
    # re.search : cherche le motif n'importe où dans le texte
    # choix métier : une fourchette donne une case vide, on ne choisit pas à la place de l'utilisateur
    if re.search(r"\d\s*(?:à|a|au|ou|et|-|–|/)\s*\d+(?:(?:\s+|[.,])\d+)*\s*" + re.escape(unite), texte):
        return None, f"'{valeur}' non convertie : c'est une fourchette, à vérifier"

    # re (Python) : les expressions régulières, un motif qu'on cherche dans un texte
    # ici on prend tout le bloc de chiffres collé à l'unité, avec ses espaces, points et virgules
    # \d+ : un ou plusieurs chiffres ; (?:(?:\s+|[.,])\d+)* : un séparateur puis encore des chiffres, autant de fois qu'il y en a
    # les grandes parenthèses : c'est ce bloc que findall rend ; re.escape : l'unité est cherchée telle quelle
    # ex : "3 lots de 2 mois" ----> ["2"] ; "1 000 mois" ----> ["1 000"]
    nombres = re.findall(r"(\d+(?:(?:\s+|[.,])\d+)*)\s*" + re.escape(unite), texte)

    # on veut exactement un nombre : zéro ("un mois") ou plusieurs ("2 mois ou 3 mois"), on ne devine pas
    # choix métier : exactement un nombre juste avant l'unité.
    if len(nombres) != 1:
        return None, f"'{valeur}' non convertie : il faut un seul nombre avant '{from_unit}'"
    nombre = nombres[0]

    nombre = lire_nombre(nombre) # la même lecture que pour le cast
    if nombre is None:
        return None, f"'{valeur}' non convertie : nombre mal écrit, à vérifier"
    return nombre * factor, None # "1,5" ----> 1.5 ----> 45.0


def convertir_type(valeur, to):
    # vient de l'extérieur : valeur (le contenu d'une case) et to ("numerique", "date" ou "texte") écrit dans la demande
    # détermine ici : deux choses, la nouvelle valeur et le problème rencontré (None si tout va bien)

    # CHANGEMENT DE TYPE D'UNE CASE (le cast, ex : le texte "1 500" ----> le nombre 1500)
    if pd.isna(valeur):
        return valeur, None # une case vide reste vide

    if to == "texte":
        # pandas lit parfois 30 comme 30.0 quand la colonne a des vides, on enlève le ".0"
        if isinstance(valeur, float) and valeur.is_integer(): # isinstance : répond True si la valeur est de ce type
            return str(int(valeur)), None
        return str(valeur), None

    if to == "numerique":
        # pd.api.types.is_number (pandas) : la case est déjà un nombre, on ne touche pas
        if pd.api.types.is_number(valeur):
            return valeur, None
        nombre = lire_nombre(str(valeur))
        if nombre is None:
            return None, f"'{valeur}' non convertie : ce n'est pas un nombre bien écrit"
        return nombre, None

    # il reste "date"
    if isinstance(valeur, datetime): # Excel donne parfois directement une date, on la garde
        return valeur, None
    # choix métier : le jour avant le mois ("03/04/2026" = 3 avril) ; 3 écritures acceptées
    # LIMITE : "3 avril 2026" n'est pas lue, elle donne une case vide signalée
    for forme in ["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"]: # %d le jour, %m le mois, %Y l'année sur 4 chiffres
        try:
            # strptime (Python) : lit un texte comme une date en suivant la forme ; strip enlève les espaces autour
            return datetime.strptime(str(valeur).strip(), forme), None
        except ValueError: # le texte ne suit pas cette forme, on essaie la suivante
            pass
    return None, f"'{valeur}' non convertie : ce n'est pas une date reconnue"


def separer_case(valeur, separator):
    # vient de l'extérieur : valeur (le contenu d'une case) et separator (ex : "--") écrit dans la demande
    # détermine ici : trois choses, la première partie, la deuxième, et le problème rencontré (None si tout va bien)

    # SÉPARATION D'UNE CASE EN DEUX (ex : "7 056 400--13 328 100" ----> "7 056 400" et "13 328 100")
    if pd.isna(valeur):
        return None, None, None

    texte = str(valeur)
    # choix métier : des tirets seuls ("-", "-----") ou le mot "NEANT" veulent dire "pas de valeur", ce n'est pas un problème
    # (n[ée]ant)? : le mot avec ou sans accent, facultatif ; [-"\s]* : des tirets, guillemets ou espaces autour
    if re.fullmatch(r'[-"\s]*(n[ée]ant)?[-"\s]*', texte, re.IGNORECASE):
        return None, None, None

    # les cases recopiées d'un PDF ont des guillemets et des retours à la ligne en plein milieu d'un nombre
    # choix métier : on enlève les guillemets ; un retour à la ligne (\n) ou une tabulation (\t) devient un espace
    # ex : "29 152\n149" ----> "29 152 149"
    texte = re.sub(r"\s*[\r\n\t]\s*", " ", texte.replace('"', ""))

    # ÉCRITURE AVEC DES MOTS (ex : "Mini HTVA 3 020 500 Max HTVA 6 224 500" ----> "3 020 500" et "6 224 500")
    # mini? : "min" ou "mini" ; (htva|ttc)? : la taxe écrite ou pas ; :? : deux-points ou pas ; (.+?) et (.+) : les deux montants
    # re.IGNORECASE : majuscules ou minuscules, peu importe
    motif = r"mini?\s*(htva|ttc)?\s*:?\s*(.+?)\s*maxi?\s*(htva|ttc)?\s*:?\s*(.+)"
    mots = re.fullmatch(motif, texte.strip(), re.IGNORECASE)
    if mots: # None si le texte n'a pas cette forme
        # groups : rend ce qu'il y a dans les parenthèses, dans l'ordre
        taxe_mini, premier, taxe_maxi, second = mots.groups()
        # choix métier : un minimum hors taxes avec un maximum toutes taxes comprises, on ne garde rien
        if taxe_mini and taxe_maxi and taxe_mini.upper() != taxe_maxi.upper():
            return None, None, f"'{valeur}' non séparée : le minimum et le maximum n'ont pas la même taxe"
        return premier, second, None

    # re.split : coupe le texte là où il trouve le motif et rend la liste des morceaux
    # le motif : le séparateur, puis son dernier signe répété ; avec "--", "---" compte aussi
    morceaux = re.split(re.escape(separator) + re.escape(separator[-1]) + "*", texte)
    morceaux = [morceau.strip() for morceau in morceaux]

    # on veut exactement deux morceaux remplis
    # choix métier : un seul montant (pas de séparateur) ----> les deux colonnes restent vides, on ne sait pas si c'est un minimum
    if len(morceaux) != 2 or "" in morceaux:
        return None, None, f"'{valeur}' non séparée : il faut deux valeurs autour de '{separator}'"

    return morceaux[0], morceaux[1], None


def lire_fusions(chemin, feuille=None):
    # vient de l'extérieur : chemin (le fichier Excel) et feuille (son nom)
    # détermine ici : pour chaque colonne, les groupes de cellules fusionnées, ex : {"Numéro du marché": [(1, 35), (36, 39)]}

    # LECTURE DES CELLULES FUSIONNÉES (pandas les oublie : la valeur reste dans la première case, les autres sont vides)
    # openpyxl : la bibliothèque qui ouvre un fichier Excel avec sa mise en forme
    classeur = openpyxl.load_workbook(chemin)
    page = classeur[feuille] if feuille is not None else classeur.worksheets[0] # worksheets[0] = la première feuille

    fusions = {}
    for plage in page.merged_cells.ranges: # chaque rectangle de cellules fusionnées
        if plage.min_row == 1: # la ligne 1 est celle des titres
            continue
        titre = page.cell(1, plage.min_col).value # le titre de la colonne
        # choix métier : les titres sont sur la ligne 1, donc la ligne Excel 2 est la "ligne 1" de données
        # setdefault (Python) : crée la liste vide si le titre n'y est pas encore
        fusions.setdefault(titre, []).append((plage.min_row - 1, plage.max_row - 1))
    return fusions


def nettoyer_cle(valeur):
    # vient de l'extérieur : valeur (le numéro écrit dans une case)
    # détermine ici : le même numéro écrit d'une seule façon, seulement pour comparer (la case n'est pas modifiée)

    # NETTOYAGE D'UN NUMÉRO (ex : " N°2020-062/DMP " et "2020-062/dmp" ----> "2020-062/dmp")
    if pd.isna(valeur):
        return None
    # choix métier : les espaces, les majuscules et le "N°" du début ne comptent pas
    texte = re.sub(r"\s", "", str(valeur)).casefold()
    # ^ : seulement au début du texte ; [°º] : les deux signes qui se ressemblent ; \.?:? : un point ou deux-points en plus
    return re.sub(r"^n[°º]\.?:?", "", texte)


def joindre(tableau, autre, column, other_column):
    # vient de l'extérieur : tableau (le dataset modifié), autre (le dataset ajouté), et les deux colonnes communes
    # détermine ici : deux choses, le tableau avec les colonnes ajoutées et la liste (ligne, message) des lignes non reliées

    # JOINTURE (ex : chaque soumissionnaire reçoit la date et l'objet de son marché)
    autre = autre.dropna(axis=1, how="all") # les colonnes totalement vides ne sont pas dans le catalogue

    # lignes_par_numero : pour chaque numéro nettoyé, les lignes de l'autre dataset qui le portent
    lignes_par_numero = {}
    for position, valeur in enumerate(autre[other_column]):
        numero_nettoye = nettoyer_cle(valeur)
        if numero_nettoye is not None:
            lignes_par_numero.setdefault(numero_nettoye, []).append(position)

    positions = [] # pour chaque ligne du tableau, la ligne de l'autre dataset à recopier, None si aucune
    problemes = []
    for ligne, valeur in enumerate(tableau[column], start=1):
        trouvees = lignes_par_numero.get(nettoyer_cle(valeur), [])
        # choix métier : on relie seulement s'il y a exactement une ligne en face, les autres lignes sont gardées
        if len(trouvees) == 1:
            positions.append(trouvees[0])
            continue
        positions.append(None)
        if pd.isna(valeur):
            problemes.append((ligne, f"'{column}' vide, ligne non reliée"))
        elif not trouvees:
            problemes.append((ligne, f"'{valeur}' absent de l'autre dataset"))
        else:
            problemes.append((ligne, f"'{valeur}' présent {len(trouvees)} fois dans l'autre dataset"))

    resultat = tableau.copy()
    for nom in autre.columns:
        if nom == other_column:
            continue
        # choix métier : un nom déjà pris reçoit "(jointure)", on n'écrase jamais une colonne
        nouveau_nom = nom if nom not in resultat.columns else f"{nom} (jointure)"
        # iloc (pandas) : la case à cette position
        valeurs = [None if position is None else autre[nom].iloc[position] for position in positions]
        resultat[nouveau_nom] = pd.Series(valeurs, index=resultat.index)
    return resultat, problemes


def appliquer_transformations(tableau, transformations, fusions=None, autres=None):
    # vient de l'extérieur : tableau (le dataset lu par pandas), transformations (la liste validée, dans l'ordre demandé)
    # fusions (le résultat de lire_fusions, None si le fichier n'est pas un Excel)
    # et autres (les datasets à joindre, rangés par leur id, ex : {2: tableau des marchés})
    # détermine ici : deux choses, le nouveau tableau et la liste des cases qui ont résisté

    # APPLICATION DE LA LISTE, DANS L'ORDRE (ex : "mois en jours" puis "colonne en nombres")
    # tableau.copy (pandas) : une copie, pour ne jamais toucher à l'original
    resultat = tableau.copy()
    problemes = []

    for numero, operation in enumerate(transformations, start=1):
        colonne = operation["column"]
        # REMPLIR LES CELLULES FUSIONNÉES (ex : un numéro de marché écrit une fois pour 35 lignes)
        # choix métier : on ne recopie que là où le fichier montre une fusion, on ne devine pas à partir d'une case vide
        if operation["operation"] == "handle_missing":
            if fusions is None:
                problemes.append({"operation": numero, "ligne": None, "message": "pas de cellules fusionnées à lire dans ce fichier"})
                continue
            valeurs = list(resultat[colonne])
            for debut, fin in fusions.get(colonne, []): # get : la liste vide si la colonne n'a aucune fusion
                for ligne in range(debut + 1, min(fin, len(valeurs)) + 1):
                    valeurs[ligne - 1] = valeurs[debut - 1] # les listes comptent à partir de 0, d'où le -1
            for ligne, valeur in enumerate(valeurs, start=1):
                if pd.isna(valeur):
                    problemes.append({"operation": numero, "ligne": ligne, "message": f"'{colonne}' vide, hors de toute fusion"})
            resultat[colonne] = pd.Series(valeurs, index=resultat.index, dtype="object")
            continue

        # join ajoute les colonnes d'un autre dataset
        if operation["operation"] == "join":
            resultat, non_reliees = joindre(resultat, autres[operation["other_dataset_id"]], colonne, operation["other_column"])
            for ligne, message in non_reliees:
                problemes.append({"operation": numero, "ligne": ligne, "message": message})
            continue

        # split est à part : il lit une colonne et en crée deux
        # choix métier : la colonne d'origine est gardée, on peut toujours vérifier
        if operation["operation"] == "split":
            premiers = []
            seconds = []
            for ligne, valeur in enumerate(resultat[colonne], start=1):
                premier, second, probleme = separer_case(valeur, operation["separator"])
                premiers.append(premier)
                seconds.append(second)
                if probleme is not None:
                    problemes.append({"operation": numero, "ligne": ligne, "message": probleme})
            nom_premier, nom_second = operation["into"]
            resultat[nom_premier] = pd.Series(premiers, index=resultat.index, dtype="object")
            resultat[nom_second] = pd.Series(seconds, index=resultat.index, dtype="object")
            continue # on passe à l'opération suivante

        nouvelles = [] # les nouvelles valeurs de la colonne, case par case

        # choix métier : "ligne 1" = la première ligne sous les titres
        for ligne, valeur in enumerate(resultat[colonne], start=1):
            if operation["operation"] == "convert_unit":
                nouvelle, probleme = convertir_case(valeur, operation["from_unit"], operation["factor"])
            else: # il reste "cast"
                nouvelle, probleme = convertir_type(valeur, operation["to"])
            nouvelles.append(nouvelle) # append (Python) : ajoute à la fin de la liste
            if probleme is not None:
                problemes.append({"operation": numero, "ligne": ligne, "message": probleme})

        # pd.Series (pandas) : une colonne ; dtype="object" : pandas la prend telle quelle, sans deviner le type
        resultat[colonne] = pd.Series(nouvelles, index=resultat.index, dtype="object")

        # après un cast on donne à la colonne son vrai type, sinon on ne pourra pas faire la somme
        if operation["operation"] == "cast":
            if operation["to"] == "numerique":
                resultat[colonne] = pd.to_numeric(resultat[colonne])
            elif operation["to"] == "date":
                resultat[colonne] = pd.to_datetime(resultat[colonne])

    return resultat, problemes


if __name__ == "__main__": # les essais
    cases = [30, "2 mois /lot", "3 lots de 2 mois", "1,5 Mois", "un mois par lot", "2 mois ou 3 mois", None,
             "1 000 mois", "1 500 000 mois", "lot 2 100 mois", "lot 1, 3 mois", "1.5 mois", "1 00 mois", "1  000 mois", "1.000 mois",
             "2 à 3 mois", "2-3 mois", "entre 2 et 3 mois", "2/3 mois"]
    for case in cases:
        print(repr(case), "---->", convertir_case(case, "mois", 30.0))

    print()
    essais = [("1 500 000", "numerique"), ("2 mois", "numerique"), ("-5", "numerique"), (2.125, "numerique"),
              ("03/04/2026", "date"), ("2026-04-03", "date"), ("3 avril 2026", "date"), ("31/02/2026", "date"),
              (30.0, "texte"), (None, "date")]
    for case, to in essais:
        print(repr(case), to, "---->", convertir_type(case, to))

    print() # essai de la liste entière, avec un petit tableau inventé
    tableau = pd.DataFrame({"Delai": ["2 mois /lot", 30, "1 000 mois", "2 à 3 mois", "trente", None]})
    operations = [{"operation": "convert_unit", "column": "Delai", "from_unit": "mois", "to_unit": "jours", "factor": 30.0},
                  {"operation": "cast", "column": "Delai", "to": "numerique"}]
    resultat, problemes = appliquer_transformations(tableau, operations)
    print(resultat)
    for probleme in problemes:
        print(probleme)
    print("somme :", resultat["Delai"].sum(), "| original :", list(tableau["Delai"]))
