# construit un nouveau dataset à partir de la Transformation Spec validée. Le fichier d'origine n'est jamais modifié
import re

import pandas as pd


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

    # NOMBRE BIEN ÉCRIT ? (3 formes acceptées, séparées par | qui veut dire "ou")
    # milliers par groupes de 3 chiffres : "1 500 000" ; simple ou à virgule : "30", "1,5" ; à point : "1.5" mais pas "1.000"
    # choix métier : un espace entre groupes de 3 chiffres = milliers ("lot 2 100 mois" ----> 2100, on lit ce qui est écrit)
    # choix métier : un nombre mal écrit ("1 00", "1.000") donne une case vide, on ne devine pas
    bien_ecrit = r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:,\d+)?|\d+(?:,\d+)?|\d+\.(?:\d{1,2}|\d{4,})"
    # re.fullmatch : le nombre en entier doit suivre une des formes
    if not re.fullmatch(bien_ecrit, nombre):
        return None, f"'{valeur}' non convertie : nombre mal écrit, à vérifier"

    # re.sub : remplace les espaces par rien ; "1 000" ----> "1000" ; puis "1,5" ----> 1.5 ----> 45.0
    nombre = re.sub(r"\s", "", nombre).replace(",", ".")
    return float(nombre) * factor, None


if __name__ == "__main__": # les essais
    cases = [30, "2 mois /lot", "3 lots de 2 mois", "1,5 Mois", "un mois par lot", "2 mois ou 3 mois", None,
             "1 000 mois", "1 500 000 mois", "lot 2 100 mois", "lot 1, 3 mois", "1.5 mois", "1 00 mois", "1  000 mois", "1.000 mois",
             "2 à 3 mois", "2-3 mois", "entre 2 et 3 mois", "2/3 mois"]
    for case in cases:
        print(repr(case), "---->", convertir_case(case, "mois", 30.0))
