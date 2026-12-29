# construit un nouveau dataset à partir de la Transformation Spec validée. Le fichier d'origine n'est jamais modifié
import re
import unicodedata
from datetime import datetime
from xml.etree import ElementTree

import openpyxl
import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.utils.cell import range_boundaries

from app.calculateur import appliquer_filtre, seuils_inhabituels, simplifier
from app.config import COLONNES_ORIGINE
from app.modele_transformation import colonne_signalee
from app.noms import cle_stricte

# choix métier : le message sur les doublons cite au maximum 20 numéros de ligne
LIGNES_CITEES = 20
# choix métier : la phrase d'une étape cite au maximum 8 noms, puis dit combien il en reste
NOMS_CITES = 8


def lire_nombre(texte):
    # vient de l'extérieur : un texte qui doit contenir seulement un nombre
    # détermine ici : le nombre, ou None si le texte est mal écrit

    # NOMBRE BIEN ÉCRIT ? (3 formes acceptées, séparées par | qui veut dire "ou"), -? : un signe moins facultatif
    # milliers par groupes de 3 chiffres : "1 500 000" ; simple ou à virgule : "30", "1,5" ; à point : "1.5" mais pas "1.000"
    # choix métier : un espace entre groupes de 3 chiffres = milliers ("lot 2 100 mois" ----> 2100, on lit ce qui est écrit)
    # choix métier : un nombre mal écrit ("1 00", "1.000") donne une case vide, on ne devine pas
    bien_ecrit = r"-?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:,\d+)?|\d+(?:,\d+)?|\d+\.(?:\d{1,2}|\d{4,}))"
    texte = texte.strip() # enlève les espaces au début et à la fin
    # choix métier : avec au moins DEUX points, ce sont des milliers ("3.065.000" ----> 3065000) ; "3.065" reste douteux
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{3}){2,}", texte):
        texte = texte.replace(".", "")
    # re.fullmatch : le texte en entier doit suivre une des formes
    if not re.fullmatch(bien_ecrit, texte):
        return None
    # re.sub : remplace les espaces par rien ; "1 000" ----> "1000" ; puis la virgule devient un point
    return float(re.sub(r"\s", "", texte).replace(",", "."))


def recoller_les_lignes(texte):
    # vient de l'extérieur : le texte d'une case, avec ses retours à la ligne
    # détermine ici : le même texte sur une seule ligne, sans guillemets

    # RECOLLER LES LIGNES (ex : "29 152" puis "149" à la ligne ----> "29 152 149", un nombre coupé par le PDF)
    # DEUX MONTANTS L'UN SOUS L'AUTRE (ex : "4 761 500" puis "114 670 000") : collés, on lirait 4761500114670000
    # choix métier : un montant complet a au moins deux groupes ; entre deux montants complets on met "|",
    # qui fait refuser la case au lieu d'inventer un nombre
    montant_complet = r"[1-9]\d{0,2}(?:[ \u00a0\u202f]\d{3})+"
    lignes = [ligne.strip() for ligne in re.split(r"[\r\n\t]+", texte.replace('"', ""))]
    resultat = lignes[0]
    for ligne in lignes[1:]:
        # re.match : le motif au début de la ligne ; (?!\d) : pas suivi d'un autre chiffre
        deux_montants = re.search(montant_complet + "$", resultat) and re.match(montant_complet + r"(?!\d)", ligne)
        resultat += (" | " if deux_montants else " ") + ligne
    return resultat.strip()


def trouver_taxe(texte):
    # vient de l'extérieur : un titre de colonne ou le texte d'une case
    # détermine ici : "TTC", "HTVA", "les deux" ou None si rien n'est dit
    texte = texte.casefold()
    trouvees = []
    if re.search(r"ttc", texte):
        trouvees.append("TTC")
    # h[\s.-]*tva : "HTVA", "H-TVA", "H TVA" ; \bht\b : le mot "HT" seul
    if re.search(r"h[\s.-]*tva|\bht\b|hors tax", texte):
        trouvees.append("HTVA")
    if len(trouvees) == 2:
        return "les deux"
    return trouvees[0] if trouvees else None


def lire_montant(valeur, colonne=""):
    # vient de l'extérieur : valeur (le contenu d'une case) et colonne (son titre, qui dit la taxe et la monnaie)
    # détermine ici : deux choses, le nombre (ou None) et la raison du refus (ou None)

    # MONTANT ÉCRIT AVEC DES MOTS (ex : "17 051 000 F CFA TTC" dans une colonne TTC ----> 17051000)
    # les cases recopiées d'un PDF ont des guillemets et des retours à la ligne au milieu d'un nombre
    texte = recoller_les_lignes(str(valeur))

    # choix métier : un montant TTC n'entre jamais dans une colonne hors taxes, et l'inverse non plus
    # (une colonne dont le titre ne dit aucune taxe accepte le montant, et le diagnostic vérifie qu'elle n'en mélange pas deux)
    taxe = trouver_taxe(texte)
    if taxe == "les deux":
        return None, "la case donne un montant HTVA et un TTC"
    taxe_colonne = trouver_taxe(colonne)
    if taxe is not None and taxe_colonne is not None and taxe != taxe_colonne:
        return None, f"la case dit « {taxe} », pas la colonne"

    # choix métier : une colonne qui ne dit pas USD est en francs CFA
    monnaie_colonne = "USD" if "usd" in colonne.casefold() else "FCFA"
    if re.search(r"usd|\$", texte, re.IGNORECASE) and monnaie_colonne != "USD":
        return None, "la case est en USD, pas la colonne"
    if re.search(r"cfa|francs", texte, re.IGNORECASE) and monnaie_colonne != "FCFA":
        return None, "la case est en francs CFA, pas la colonne"

    # on enlève les mots reconnus, il ne doit rester que le nombre
    mots = r"ttc|h[\s.-]*tva|\bht\b|hors taxes?|francs?\s+cfa|f\.?\s*cfa|cfa|usd|\$"
    texte = re.sub(mots, " ", texte, flags=re.IGNORECASE).strip()
    # "TTC : 74 217 339" ou "1 850 000." : la ponctuation au début et à la fin ne change pas le montant
    # (au début on n'enlève jamais le "-", il voudrait dire un nombre négatif)
    texte = re.sub(r"^[\s:=]+|[\s.;,_-]+$", "", texte)
    nombre = lire_nombre(texte)

    # EN LETTRES PUIS EN CHIFFRES (ex : "cinquante millions (50 000 000)" ----> 50000000, "Dix (10)" ----> 10)
    # choix métier : un seul nombre, entre parenthèses, entouré de mots sans aucun autre chiffre ; deux lots dans une case restent à vérifier
    if nombre is None:
        parties = re.fullmatch(r"([^\d()]*)\(\s*(\d[\d .\u00a0\u202f]*)\)([^\d()]*)", texte)
        # [^\W\d_] : une lettre
        if parties and re.search(r"[^\W\d_]", parties.group(1) + parties.group(3)):
            nombre = lire_nombre(parties.group(2))
    if nombre is None:
        return None, "ce n'est pas un nombre bien écrit"
    return nombre, None


def lire_date_en_lettres(texte):
    # vient de l'extérieur : le texte d'une case
    # détermine ici : la date, ou None s'il n'y a pas exactement une date écrite avec le nom du mois

    # DATE EN LETTRES (ex : "vendredi le 12 Juillet 2019" ----> 12/07/2019)
    mois = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre", "novembre", "decembre"]
    # normalize + encode : enlève les accents, "février" ----> "fevrier"
    sans_accent = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().casefold()
    trouvees = re.findall(r"(\d{1,2})\s*(?:er)?\s+(" + "|".join(mois) + r")\s+(\d{4})", sans_accent)
    # choix métier : deux nombres seulement (le jour et l'année) ; "mardi 04 au mercredi 05 août" reste à vérifier
    if len(trouvees) != 1 or len(re.findall(r"\d+", sans_accent)) != 2:
        return None
    jour, nom_du_mois, annee = trouvees[0]
    try:
        return datetime(int(annee), mois.index(nom_du_mois) + 1, int(jour))
    except ValueError: # une date qui n'existe pas, ex : 31 février
        return None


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

    # DEUX DURÉES DANS LA CASE (ex : "1 mois 15 jours") : convertir une seule ferait disparaître l'autre
    # set : garde chaque mot une seule fois, donc plus d'un élément = plusieurs unités différentes
    # choix métier : on n'additionne pas, la case est vidée et signalée
    if unite in ("mois", "jour") and len(set(re.findall(r"\d\)?\s*(mois|jour|semaine)", texte))) > 1:
        return None, f"'{valeur}' non convertie : deux durées différentes, à vérifier"

    # re (Python) : les expressions régulières, un motif qu'on cherche dans un texte
    # ici on prend tout le bloc de chiffres collé à l'unité, avec ses espaces, points et virgules
    # \d+ : un ou plusieurs chiffres ; (?:(?:\s+|[.,])\d+)* : un séparateur puis encore des chiffres, autant de fois qu'il y en a
    # les grandes parenthèses : c'est ce bloc que findall rend ; re.escape : l'unité est cherchée telle quelle
    # ex : "3 lots de 2 mois" ----> ["2"] ; "1 000 mois" ----> ["1 000"]
    nombres = re.findall(r"(\d+(?:(?:\s+|[.,])\d+)*)\s*" + re.escape(unite), texte)

    # NOMBRE ENTRE PARENTHÈSES (ex : "soixante (60) jours" ----> "60"), l'écriture des textes administratifs
    # choix métier : seulement si c'est le seul nombre de la case ("deux (2) à trois (3) mois" reste à vérifier)
    if not nombres and len(re.findall(r"\d+", texte)) == 1:
        nombres = re.findall(r"\((\d+)\)\s*" + re.escape(unite), texte)

    # on veut exactement un nombre : zéro ("un mois") ou plusieurs ("2 mois ou 3 mois"), on ne devine pas
    # choix métier : exactement un nombre juste avant l'unité.
    if len(nombres) != 1:
        return None, f"'{valeur}' non convertie : il faut un seul nombre avant '{from_unit}'"
    nombre = nombres[0]

    nombre = lire_nombre(nombre) # la même lecture que pour le cast
    if nombre is None:
        return None, f"'{valeur}' non convertie : nombre mal écrit, à vérifier"
    return nombre * factor, None # "1,5" ----> 1.5 ----> 45.0


# choix métier : une case faite seulement d'espaces, de tirets, de "/" ou du mot "NEANT" veut dire "pas de valeur"
PAS_DE_VALEUR = r'[-−–_/"\s]*(n[ée]ant)?[-−–_/"\s]*'


def convertir_type(valeur, to, colonne=""):
    # vient de l'extérieur : valeur (le contenu d'une case), to ("numerique", "date" ou "texte") écrit dans la demande, et le titre de la colonne
    # détermine ici : deux choses, la nouvelle valeur et le problème rencontré (None si tout va bien)

    # CHANGEMENT DE TYPE D'UNE CASE (le cast, ex : le texte "1 500" ----> le nombre 1500)
    if pd.isna(valeur):
        return valeur, None # une case vide reste vide

    # PAS DE VALEUR (ex : " ", "-" ou "NEANT" ----> case vide, sans rien signaler)
    if to != "texte" and isinstance(valeur, str) and re.fullmatch(PAS_DE_VALEUR, valeur, re.IGNORECASE):
        return None, None

    if to == "texte":
        # pandas lit parfois 30 comme 30.0 quand la colonne a des vides, on enlève le ".0"
        if isinstance(valeur, float) and valeur.is_integer(): # isinstance : répond True si la valeur est de ce type
            return str(int(valeur)), None
        return str(valeur), None

    if to == "numerique":
        # pd.api.types.is_number (pandas) : la case est déjà un nombre, on ne touche pas
        if pd.api.types.is_number(valeur):
            return valeur, None
        nombre, raison = lire_montant(valeur, colonne)
        if nombre is None:
            return None, f"'{valeur}' non convertie : {raison}"
        return nombre, None

    # il reste "date"
    if isinstance(valeur, datetime): # Excel donne parfois directement une date, on la garde
        return valeur, None
    # choix métier : le jour avant le mois ("03/04/2026" = 3 avril) ; 3 écritures acceptées
    # et les dates avec le nom du mois en français, voir lire_date_en_lettres
    # PETITES SALETÉS D'ÉCRITURE (ex : "du 12/ 02/ 2025 ;" ----> "12/02/2025")
    # choix métier : on enlève les espaces autour des "/", la ponctuation finale et un "du" ou "le" au début ; les chiffres ne changent pas
    propre = re.sub(r"\s*/\s*", "/", str(valeur).strip())
    propre = re.sub(r"[\s;.,_]+$", "", propre)
    propre = re.sub(r"^(du|le)\s+", "", propre, flags=re.IGNORECASE)
    for forme in ["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"]: # %d le jour, %m le mois, %Y l'année sur 4 chiffres
        try:
            # strptime (Python) : lit un texte comme une date en suivant la forme
            return datetime.strptime(propre, forme), None
        except ValueError: # le texte ne suit pas cette forme, on essaie la suivante
            pass
    date = lire_date_en_lettres(str(valeur))
    if date is not None:
        return date, None
    return None, f"'{valeur}' non convertie : ce n'est pas une date reconnue"


def separer_case(valeur, separator, single_value="empty", colonne=""):
    # vient de l'extérieur : valeur (le contenu d'une case), separator (ex : "--") et single_value écrits dans la demande, et le titre de la colonne
    # détermine ici : trois choses, la première partie, la deuxième, et le problème rencontré (None si tout va bien)

    # SÉPARATION D'UNE CASE EN DEUX (ex : "7 056 400--13 328 100" ----> "7 056 400" et "13 328 100")
    if pd.isna(valeur):
        return None, None, None

    texte = str(valeur)
    # choix métier : des tirets seuls ("-", "-----") ou le mot "NEANT" veulent dire "pas de valeur", ce n'est pas un problème
    # (n[ée]ant)? : le mot avec ou sans accent, facultatif ; [-"\s]* : des tirets, guillemets ou espaces autour
    if re.fullmatch(PAS_DE_VALEUR, texte, re.IGNORECASE):
        return None, None, None

    # les cases recopiées d'un PDF ont des guillemets et des retours à la ligne en plein milieu d'un nombre
    # choix métier : on enlève les guillemets ; un retour à la ligne (\n) ou une tabulation (\t) devient un espace,
    # sauf entre deux montants complets (voir recoller_les_lignes)
    texte = recoller_les_lignes(texte)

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

    # UNE SEULE BORNE (ex : "mini: 2 886 420 HTVA" sur sa ligne, le maximum est écrit sur la ligne suivante)
    # (?![^\W\d_]) : pas suivi d'une lettre, sinon "Ministère" serait pris pour "mini"
    borne = re.fullmatch(r"(mini(?:mum)?|maxi(?:mum)?|min|max)(?![^\W\d_])[\s.:=]*(.*)", texte.strip(), re.IGNORECASE)
    if borne and single_value == "both":
        mot, reste = borne.groups()
        if not re.search(r"\w", reste): # le mot "mini:" tout seul : aucun montant à perdre
            return None, None, None
        if lire_montant(reste, colonne)[0] is None:
            return None, None, f"'{valeur}' : ni une fourchette ni un montant lisible"
        # choix métier : "mini" remplit seulement la colonne minimum, "maxi" seulement la colonne maximum
        if mot.lower().startswith("mi"):
            return reste, None, None
        return None, reste, None

    # re.split : coupe le texte là où il trouve le motif et rend la liste des morceaux
    # le motif : le séparateur, puis son dernier signe répété ; avec "--", "---" compte aussi
    morceaux = re.split(re.escape(separator) + re.escape(separator[-1]) + "*", texte)
    morceaux = [morceau.strip() for morceau in morceaux]

    # UN SEUL MONTANT (ex : "28 175 000" avec single_value="both" ----> minimum 28175000 et maximum 28175000)
    # choix métier : le montant seul va dans les deux colonnes, pour que les sommes portent sur toutes les lignes
    if len(morceaux) == 1 and single_value == "both":
        if lire_montant(morceaux[0], colonne)[0] is not None:
            return morceaux[0], morceaux[0], None
        return None, None, f"'{valeur}' : ni une fourchette ni un montant lisible"

    # on veut exactement deux morceaux remplis
    # choix métier : avec single_value="empty", un montant seul laisse les deux colonnes vides
    if len(morceaux) != 2 or "" in morceaux:
        return None, None, f"'{valeur}' non séparée : il faut deux valeurs autour de '{separator}'"

    return morceaux[0], morceaux[1], None


def plages_fusionnees(classeur, page):
    # vient de l'extérieur : un fichier Excel ouvert en lecture seule et une de ses feuilles
    # détermine ici : les rectangles de cellules fusionnées, ex : "A2:A36"

    # un .xlsx est une archive : en lecture seule openpyxl ne donne pas les fusions, on les lit dans le XML de la feuille
    # _archive et _worksheet_path : l'archive ouverte et le chemin de la feuille dedans (openpyxl 3.1)
    plages = []
    with classeur._archive.open(page._worksheet_path) as xml:
        for _, element in ElementTree.iterparse(xml): # iterparse : lit le XML au fil de l'eau
            if element.tag.endswith("}mergeCell"):
                plages.append(element.get("ref"))
            element.clear() # l'élément lu est vidé, pour ne pas garder toute la feuille en mémoire
    return plages


def lire_fusions(chemin, feuille=None, classeur=None):
    # vient de l'extérieur : chemin (le fichier Excel), feuille (son nom) et classeur (le fichier déjà ouvert, pour ne pas le relire à chaque feuille)
    # détermine ici : pour chaque colonne, les groupes de cellules fusionnées, ex : {"Numéro du marché": [(1, 35), (36, 39)]}

    # LECTURE DES CELLULES FUSIONNÉES (pandas les oublie : la valeur reste dans la première case, les autres sont vides)
    # openpyxl : la bibliothèque qui ouvre un fichier Excel avec sa mise en forme
    # read_only : les cases ne sont pas gardées en mémoire. En lecture complète, un fichier de 8 Mo mis en forme
    # jusqu'à la dernière colonne d'Excel demandait 1,3 Go, et le serveur plantait chez un petit hébergeur
    if classeur is None:
        classeur = openpyxl.load_workbook(chemin, read_only=True)
    page = classeur[feuille] if feuille is not None else classeur.worksheets[0] # worksheets[0] = la première feuille
    titres = next(page.iter_rows(min_row=1, max_row=1, values_only=True), ()) # la ligne 1 seulement

    fusions = {}
    for plage in plages_fusionnees(classeur, page):
        # range_boundaries : "A2:A36" ----> colonne 1, ligne 2, colonne 1, ligne 36
        colonne, premiere_ligne, _, derniere_ligne = range_boundaries(plage)
        if premiere_ligne == 1: # la ligne 1 est celle des titres
            continue
        titre = titres[colonne - 1] if colonne <= len(titres) else None # le titre de la colonne
        # choix métier : les titres sont sur la ligne 1, donc la ligne Excel 2 est la "ligne 1" de données
        # setdefault (Python) : crée la liste vide si le titre n'y est pas encore
        fusions.setdefault(titre, []).append((premiere_ligne - 1, derniere_ligne - 1))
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
    # tableau.index + 1 : le numéro de ligne d'origine, même si un filtre a retiré des lignes avant
    for ligne, valeur in zip(tableau.index + 1, tableau[column]):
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


def cles_des_lignes(tableau, colonnes):
    # vient de l'extérieur : un tableau et les colonnes à comparer
    # détermine ici : une "clé" par ligne, identique pour deux lignes qui disent la même chose
    def simple(valeur):
        if pd.isna(valeur):
            return ""
        if pd.api.types.is_number(valeur):
            return repr(float(valeur)) # 5 et 5.0 sont la même valeur
        # les mêmes caractères invisibles qu'à l'écriture sont enlevés, et les espaces comptent pour un seul
        return " ".join(ILLEGAL_CHARACTERS_RE.sub("", str(valeur)).split())

    # reindex : les colonnes dans cet ordre, vides si le tableau ne les a pas
    return [tuple(simple(v) for v in ligne) for ligne in tableau.reindex(columns=colonnes).itertuples(index=False, name=None)]


def ecrire_entier(nombre):
    # vient de l'extérieur : un nombre
    # détermine ici : le même, sans décimales et avec des espaces entre les milliers, ex : 25253 ----> "25 253"
    return f"{nombre:,.0f}".replace(",", " ")


def garder_colonnes(tableau, colonnes):
    # vient de l'extérieur : le tableau et les colonnes demandées (select)
    # détermine ici : le tableau avec seulement ces colonnes, dans l'ordre demandé

    # GARDER DES COLONNES (ex : "garde le soumissionnaire et le montant")
    # choix métier : les colonnes d'origine (fichier, feuille, ligne) restent toujours, pour pouvoir vérifier chaque ligne
    origine = [c for c in COLONNES_ORIGINE if c in tableau.columns and c not in colonnes]
    return tableau[list(colonnes) + origine]


def renommer(tableau, colonne, nouveau):
    # vient de l'extérieur : le tableau, le titre actuel et le nouveau titre
    # détermine ici : le même tableau avec le nouveau titre

    # une colonne entièrement vide peut déjà porter ce titre (elle n'est pas dans le catalogue) : on l'enlève
    if nouveau in tableau.columns:
        tableau = tableau.drop(columns=[nouveau])
    return tableau.rename(columns={colonne: nouveau})


def est_vide(valeur):
    # vient de l'extérieur : le contenu d'une case
    # détermine ici : True si la case ne donne aucune valeur
    # choix métier : comme pour le cast, des espaces, des tirets ou "NEANT" comptent pour une case vide
    if pd.isna(valeur):
        return True
    return isinstance(valeur, str) and re.fullmatch(PAS_DE_VALEUR, valeur, re.IGNORECASE) is not None


def filtrer(tableau, operation):
    # vient de l'extérieur : le tableau et un filtre (column, operator, value)
    # détermine ici : le tableau avec seulement les lignes qui respectent la condition, et la phrase qui dit combien sont parties

    # RETIRER DES LIGNES (ex : "garde seulement les marchés de plus de 10 000 000")
    colonne = operation["column"]
    if operation["operator"] == "not_empty":
        gardees = tableau[~tableau[colonne].map(est_vide).astype(bool)] # ~ : "le contraire"
    else:
        # la même règle que pour les filtres d'une question (majuscules ignorées, une case vide ne respecte aucune condition)
        gardees = appliquer_filtre(tableau, operation)

    retirees = len(tableau) - len(gardees)
    message = f"{ecrire_entier(retirees)} ligne(s) retirée(s) par la condition sur '{colonne}'"
    vides = int(tableau[colonne].map(est_vide).sum())
    if vides and operation["operator"] != "not_empty": # on le dit : elles sont parties sans qu'on les ait visées
        message += f", dont {ecrire_entier(vides)} à case vide"
    return gardees, message


def retirer_doublons(tableau, colonnes):
    # vient de l'extérieur : le tableau et les colonnes à comparer (liste vide = toutes)
    # détermine ici : le tableau sans les lignes en double, et la phrase qui dit lesquelles sont parties

    # LIGNES EN DOUBLE (ex : le même marché recopié deux fois)
    # choix métier : on garde la première ; les colonnes d'origine ne comptent pas (deux fichiers différents, même marché)
    comparees = colonnes or [c for c in tableau.columns if c not in COLONNES_ORIGINE]
    # duplicated (pandas) : True pour une ligne déjà vue plus haut
    en_double = pd.Series(cles_des_lignes(tableau, comparees), index=tableau.index, dtype=object).duplicated()
    retirees = [ligne + 1 for ligne in tableau.index[en_double]] # ligne 1 = la première sous les titres
    if not retirees:
        return tableau, None
    citees = ", ".join(str(ligne) for ligne in retirees[:LIGNES_CITEES]) + ("…" if len(retirees) > LIGNES_CITEES else "")
    return tableau[~en_double], f"{ecrire_entier(len(retirees))} ligne(s) en double retirée(s) (lignes {citees})"


def remplacer_codes(colonne, mapping):
    # vient de l'extérieur : les cases d'une colonne et la table donnée par le journaliste, ex : {"H": "Homme"}
    # détermine ici : les nouvelles cases, et la phrase sur les codes qui ne sont pas dans la table

    # REMPLACER DES CODES (ex : "H" ----> "Homme")
    # choix métier : les majuscules et les espaces au bord ne comptent pas ; un code absent de la table reste tel quel
    par_code = {simplifier(code): sens for code, sens in mapping.items()}
    deja_remplaces = {simplifier(sens) for sens in mapping.values()}
    nouvelles, inconnus = [], []
    for valeur in colonne:
        if pd.isna(valeur):
            nouvelles.append(valeur)
            continue
        texte, _ = convertir_type(valeur, "texte") # 1.0 ----> "1"
        cle = simplifier(texte)
        nouvelles.append(par_code.get(cle, texte))
        if cle not in par_code and cle not in deja_remplaces:
            inconnus.append(texte)

    if not inconnus:
        return nouvelles, None
    exemples = ", ".join(f"'{texte}'" for texte in list(dict.fromkeys(inconnus))[:5]) # dict.fromkeys : sans les répétitions
    return nouvelles, f"{len(inconnus)} case(s) hors de la table, laissée(s) telle(s) quelle(s) : {exemples}"


def signaler_inhabituelles(colonne):
    # vient de l'extérieur : les cases d'une colonne numérique
    # détermine ici : "oui" ou "non" pour chaque case, et la phrase qui donne les seuils

    # SIGNALER SANS RIEN RETIRER (ex : un marché 100 fois plus gros que les autres reste, avec "oui" à côté)
    nombres = pd.to_numeric(colonne)
    seuil_bas, seuil_haut, raison = seuils_inhabituels(nombres.dropna())
    if raison is not None:
        return [None] * len(colonne), raison
    signes = [None if pd.isna(n) else ("oui" if n < seuil_bas or n > seuil_haut else "non") for n in nombres]
    # on ne cite que les seuils qui ont servi (un seuil bas négatif sur des montants n'a pas de sens)
    seuils = []
    if (nombres < seuil_bas).any():
        seuils.append(f"sous {ecrire_entier(seuil_bas)}")
    if (nombres > seuil_haut).any():
        seuils.append(f"au-dessus de {ecrire_entier(seuil_haut)}")
    suite = " : " + " ou ".join(seuils) if seuils else ""
    return signes, f"{ecrire_entier(signes.count('oui'))} valeur(s) inhabituelle(s){suite}"


def appliquer_transformations(tableau, transformations, fusions=None, autres=None):
    # vient de l'extérieur : tableau (le dataset lu par pandas), transformations (la liste validée, dans l'ordre demandé)
    # fusions (le résultat de lire_fusions, None si le fichier n'est pas un Excel)
    # et autres (les datasets à joindre, rangés par leur id, ex : {2: tableau des marchés})
    # détermine ici : deux choses, le nouveau tableau et la liste des cases qui ont résisté

    # APPLICATION DE LA LISTE, DANS L'ORDRE (ex : "mois en jours" puis "colonne en nombres")
    # tableau.copy (pandas) : une copie, pour ne jamais toucher à l'original
    resultat = tableau.copy()
    problemes = []

    # les phrases sur une opération entière (et pas sur une case) n'ont pas de numéro de ligne
    def noter(numero, message):
        if message is not None:
            problemes.append({"operation": numero, "ligne": None, "message": message})

    for numero, operation in enumerate(transformations, start=1):
        # LES OPÉRATIONS SUR PLUSIEURS COLONNES
        if operation["operation"] == "select":
            resultat = garder_colonnes(resultat, operation["columns"])
            continue
        if operation["operation"] == "dedupe":
            resultat, message = retirer_doublons(resultat, operation["columns"])
            noter(numero, message)
            continue

        colonne = operation["column"]

        if operation["operation"] == "rename":
            resultat = renommer(resultat, colonne, operation["new_name"])
            continue
        if operation["operation"] == "filter":
            resultat, message = filtrer(resultat, operation)
            noter(numero, message)
            continue
        if operation["operation"] == "map_codes":
            nouvelles, message = remplacer_codes(resultat[colonne], operation["mapping"])
            resultat[colonne] = pd.Series(nouvelles, index=resultat.index, dtype="object")
            noter(numero, message)
            continue
        if operation["operation"] == "flag_outliers":
            signes, message = signaler_inhabituelles(resultat[colonne])
            nouvelle = colonne_signalee(colonne)
            if nouvelle in resultat.columns: # seulement possible si c'est une colonne entièrement vide
                resultat = resultat.drop(columns=[nouvelle])
            # insert (pandas) : la colonne est placée juste après celle qu'elle décrit
            resultat.insert(resultat.columns.get_loc(colonne) + 1, nouvelle, pd.Series(signes, index=resultat.index, dtype="object"))
            noter(numero, message)
            continue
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

        # HARMONISER LES NOMS (ex : "Gps Sarl" et "G.P.S SARL" ----> "GPS SARL")
        # choix métier : une écriture est reconnue même si les majuscules, les points ou les espaces changent (voir noms.py)
        if operation["operation"] == "harmonize_entities":
            par_cle = {cle_stricte(de): vers for de, vers in operation["mapping"].items()}
            # map (pandas) : applique la fonction à chaque case ; .get(..., v) : la case reste telle quelle si son nom n'est pas dans la liste
            resultat[colonne] = resultat[colonne].map(lambda v: par_cle.get(cle_stricte(v), v) if isinstance(v, str) else v)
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
            for ligne, valeur in zip(resultat.index + 1, resultat[colonne]):
                premier, second, probleme = separer_case(valeur, operation["separator"], operation.get("single_value", "empty"), colonne)
                premiers.append(premier)
                seconds.append(second)
                if probleme is not None:
                    problemes.append({"operation": numero, "ligne": ligne, "message": probleme})
            nom_premier, nom_second = operation["into"]
            resultat[nom_premier] = pd.Series(premiers, index=resultat.index, dtype="object")
            resultat[nom_second] = pd.Series(seconds, index=resultat.index, dtype="object")
            continue # on passe à l'opération suivante

        nouvelles = [] # les nouvelles valeurs de la colonne, case par case

        # choix métier : "ligne 1" = la première ligne sous les titres, même si un filtre a retiré des lignes avant
        for ligne, valeur in zip(resultat.index + 1, resultat[colonne]):
            if operation["operation"] == "convert_unit":
                nouvelle, probleme = convertir_case(valeur, operation["from_unit"], operation["factor"])
            else: # il reste "cast"
                nouvelle, probleme = convertir_type(valeur, operation["to"], colonne)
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


def citer(noms):
    # vient de l'extérieur : une liste de noms
    # détermine ici : « a », « b » et 3 autres
    texte = ", ".join(f"« {nom} »" for nom in noms[:NOMS_CITES])
    reste = len(noms) - NOMS_CITES
    return texte + (f" et {reste} autres" if reste > 0 else "")


def ecrire_condition(operation):
    # vient de l'extérieur : un filtre
    # détermine ici : la condition en français, ex : « Montant » est au moins 10 000 000
    mots = {"=": "vaut", "!=": "est différent de", ">": "est plus grand que", ">=": "est au moins",
            "<": "est plus petit que", "<=": "est au plus", "contains": "contient", "not_empty": "est rempli"}
    valeur = operation["value"]
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    if isinstance(valeur, int):
        valeur = f"{valeur:,}".replace(",", " ") # 10000000 ----> "10 000 000"
    elif isinstance(valeur, str):
        valeur = f"« {valeur} »"
    return f"« {operation['column']} » {mots[operation['operator']]}" + ("" if valeur is None else f" {valeur}")


def decrire_operation(operation):
    # vient de l'extérieur : une opération validée
    # détermine ici : la phrase que le journaliste lit avant d'accepter (écrite par le programme, pas par le LLM)
    if operation["operation"] == "select":
        return f"Garder seulement les colonnes {citer(operation['columns'])}"
    if operation["operation"] == "dedupe":
        memes = f"mêmes valeurs dans {citer(operation['columns'])}" if operation["columns"] else "toutes les colonnes identiques"
        return f"Retirer les lignes en double ({memes}), en gardant la première"
    colonne = operation["column"]
    if operation["operation"] == "rename":
        return f"Renommer « {colonne} » en « {operation['new_name']} »"
    if operation["operation"] == "filter":
        return f"Garder seulement les lignes où {ecrire_condition(operation)}"
    if operation["operation"] == "map_codes":
        paires = [f"« {code} » par « {sens} »" for code, sens in operation["mapping"].items()]
        reste = len(paires) - NOMS_CITES
        return f"Dans « {colonne} », remplacer " + ", ".join(paires[:NOMS_CITES]) + (f" et {reste} autres" if reste > 0 else "")
    if operation["operation"] == "flag_outliers":
        return f"Ajouter la colonne « {colonne_signalee(colonne)} » : « oui » quand la valeur sort du lot, rien n'est retiré"
    if operation["operation"] == "convert_unit" and operation["factor"] == 1:
        return f"Dans « {colonne} », enlever le mot « {operation['from_unit']} » pour garder le nombre"
    if operation["operation"] == "convert_unit":
        return f"Dans « {colonne} », convertir les « {operation['from_unit']} » en {operation['to_unit']} (× {operation['factor']:g})"
    if operation["operation"] == "cast":
        types = {"numerique": "en nombres", "date": "en dates", "texte": "en texte"}
        return f"Passer « {colonne} » {types[operation['to']]}"
    if operation["operation"] == "split":
        premier, second = operation["into"]
        phrase = f"Couper « {colonne} » en deux colonnes, « {premier} » et « {second} », au signe « {operation['separator']} »"
        if operation.get("single_value") == "both":
            phrase += " (une valeur seule va dans les deux)"
        return phrase
    if operation["operation"] == "handle_missing":
        return f"Recopier les cellules fusionnées de « {colonne} »"
    if operation["operation"] == "harmonize_entities":
        remplacees = sum(de != vers for de, vers in operation["mapping"].items()) # les noms déjà bien écrits sont aussi dans la liste
        return f"Harmoniser les noms de « {colonne} » : {remplacees} écritures remplacées par le nom retenu"
    return f"Ajouter les colonnes du dataset {operation['other_dataset_id']}, en reliant « {colonne} » à « {operation['other_column']} »"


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
