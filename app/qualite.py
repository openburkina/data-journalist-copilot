# rapport de qualité d'un dataset : ce qu'un journaliste doit savoir avant de citer un chiffre
# tout est compté par le programme, rien ne vient d'un LLM, et aucune donnée n'est modifiée
import datetime

import pandas as pd

from app.noms import sans_accents

PART_DE_NOMBRES = 0.8 # choix métier : une colonne de texte faite à 80 % de nombres devrait être une colonne de nombres
ANNEE_MINIMUM = 2000  # choix métier : une date avant 2000 ou dans le futur est à vérifier


def est_un_nombre(valeur):
    try:
        float(str(valeur).replace(" ", "").replace("\xa0", "").replace(",", "."))
        return True
    except ValueError:
        return False


def remarques_de_la_colonne(remplies):
    # vient de l'extérieur : les cases remplies d'une colonne
    # détermine ici : les problèmes à signaler, en phrases
    remarques = []
    textes = remplies[remplies.map(lambda v: isinstance(v, str))]

    ecritures = {} # même texte sans majuscules, accents ni espaces en trop -> les écritures rencontrées
    for texte in textes:
        ecritures.setdefault(" ".join(sans_accents(texte).lower().split()), set()).add(texte)
    variantes = sum(len(formes) > 1 for formes in ecritures.values())
    if variantes:
        remarques.append(f"{variantes} valeur(s) écrite(s) de plusieurs façons")

    nombres = sum(est_un_nombre(t) for t in textes)
    if len(textes) and nombres / len(textes) >= PART_DE_NOMBRES:
        autres = len(textes) - nombres
        remarques.append("nombres rangés comme du texte" + (f", dont {autres} case(s) qui ne sont pas des nombres" if autres else ""))

    suspectes = sum(isinstance(v, datetime.date) and not (ANNEE_MINIMUM <= v.year and v.year <= datetime.date.today().year) for v in remplies)
    if suspectes:
        remarques.append(f"{suspectes} date(s) avant {ANNEE_MINIMUM} ou dans le futur")
    return remarques


def rapport_de_qualite(tableau):
    # vient de l'extérieur : le tableau du dataset
    # détermine ici : une ligne par colonne [colonne, cases vides, % vides, valeurs différentes, remarques]
    lignes = []
    for colonne in tableau.columns:
        cases = tableau[colonne]
        vides = cases.isna() | cases.map(lambda v: isinstance(v, str) and not v.strip())
        remplies = cases[~vides]
        lignes.append([colonne, int(vides.sum()), round(float(vides.mean()) * 100, 1) if len(cases) else 0,
                       int(remplies.astype(str).nunique()), " ; ".join(remarques_de_la_colonne(remplies))])
    lignes.append(["(lignes entières)", None, None, None, f"{int(tableau.astype(str).duplicated().sum())} ligne(s) en double sur {len(tableau)}"])
    return lignes
