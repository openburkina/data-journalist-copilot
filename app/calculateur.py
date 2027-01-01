#sert a calculer le resultat a partir de la spec validee : un chiffre, un chiffre par groupe, une evolution, une comparaison,
#une repartition en pourcentages, les valeurs inhabituelles ou un apercu du contenu
import functools

import pandas as pd

from app.bdd.connexion import fabrique_session
from app.bdd.fichiers import chemin_lisible
from app.bdd.models import VersionDataset, FichierBrut
from app.modele_spec import type_de_colonne
from app.noms import TITRES_DE_NOMS

VIDE = "(non renseigné)" # ce qu'on affiche pour une case vide
BASE_FAIBLE = 5 # choix métier : moins de 5 lignes (pour une moyenne, ou dans une période comparée), le chiffre est signalé comme fragile
PERIODES_VIDES_MAX = 120 # choix métier : au-delà, les périodes vides ne sont pas ajoutées (ex : une seule date en 2100 en créerait 75)
ECART_INHABITUEL = 3 # choix métier : voir valeurs_inhabituelles
MINIMUM_POUR_INHABITUEL = 8 # choix métier : avec moins de 8 valeurs, rien ne permet de dire ce qui est habituel
LIGNES_INHABITUELLES_MAX = 200 # choix métier : au plus 200 lignes envoyées à l'écran, et on dit combien il y en a en tout


# lru_cache : garde les derniers résultats. Le même fichier (même empreinte) n'est pas relu à chaque question
# choix métier : les 4 derniers tableaux lus sont gardés en mémoire ; 25 000 lignes mettent plusieurs secondes à se lire
@functools.lru_cache(maxsize=4)
def lire_fichier(chemin, feuille, empreinte):
    # vient de l'extérieur : où est le fichier, sa feuille, et son empreinte (elle change si le fichier change)
    if chemin.lower().endswith(".xlsx"):
        return pd.read_excel(chemin, sheet_name=feuille if feuille is not None else 0)
    return pd.read_csv(chemin)


def charger_tableau(dataset_id):
    # vient de l'exterieur : dataset_id (celui de la spec validee)
    # determine ici : le tableau pandas de la derniere version de ce dataset
    with fabrique_session() as session:
        version = session.query(VersionDataset).filter_by(dataset_id=dataset_id).order_by(VersionDataset.numero.desc()).first()
        fichier = session.query(FichierBrut).filter_by(id=version.fichier_brut_id).first()
        chemin = chemin_lisible(fichier.chemin, fichier.empreinte)
        feuille, empreinte = version.feuille, fichier.empreinte

    return lire_fichier(chemin, feuille, empreinte).copy() # copy : le calcul ne touche pas au tableau gardé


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
    if isinstance(valeur, float) and valeur.is_integer():
        return str(int(valeur)) # choix métier : 1.0 s'affiche "1" (pandas lit en decimal une colonne de nombres qui a des cases vides)
    return str(valeur).strip()


def ecrire_periode(date, periode):
    # vient de l'exterieur : la date d'une case, et la periode de la spec ("annee", "trimestre" ou "mois")
    # determine ici : le texte de la periode, ex : "2020", "2020 T2" ou "2020-04"
    if pd.isna(date):
        return VIDE
    if periode == "annee":
        return str(date.year)
    if periode == "trimestre":
        return f"{date.year} T{date.quarter}" # quarter (pandas) : le numero du trimestre, de 1 a 4
    return f"{date.year}-{date.month:02d}" # 02d : le mois sur deux chiffres, pour que le classement par texte suive le temps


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


def compter_differentes(colonne):
    # vient de l'exterieur : la colonne des lignes a compter
    # determine ici : le nombre de valeurs differentes, les cases vides ne comptent pas
    # choix métier : les majuscules et les espaces en trop ne comptent pas, deux orthographes differentes comptent pour deux
    ecritures = (ecrire_valeur(valeur) for valeur in colonne.dropna())
    differentes = {" ".join(simplifier(texte).split()) for texte in ecritures if texte != VIDE}
    differentes.discard("") # une case qui ne contient que des espaces
    return len(differentes)


def calculer_valeur(tableau, spec):
    # vient de l'exterieur : des lignes du dataset (toutes, ou celles d'un seul groupe) et la spec validee
    # determine ici : le chiffre pour ces lignes
    if spec["aggregation"] == "count":
        return len(tableau) # le nombre de lignes
    if spec["aggregation"] == "distinct":
        return compter_differentes(tableau[spec["metric"]])
    return agreger(tableau[spec["metric"]], spec["aggregation"]) # somme, moyenne, minimum ou maximum


def sans_resultat(raison, couverture=None): # la demande est valide mais il n'y a pas de chiffre honnête à donner
    return {"calcule": False, "raison": raison, "valeur_calculee": None, "lignes": [], "couverture": couverture}


def numero_de_periode(texte, periode):
    # vient de l'extérieur : une période écrite par ecrire_periode, et sa sorte
    # détermine ici : son rang, pour voir ce qui manque entre deux, ex : "2024-03" ----> 2024 x 12 + 2
    if periode == "annee":
        return int(texte)
    if periode == "trimestre":
        annee, trimestre = texte.split(" T")
        return int(annee) * 4 + int(trimestre) - 1
    annee, mois = texte.split("-")
    return int(annee) * 12 + int(mois) - 1


def texte_de_periode(numero, periode): # l'inverse de numero_de_periode
    if periode == "annee":
        return str(numero)
    if periode == "trimestre":
        return f"{numero // 4} T{numero % 4 + 1}" # // : la division sans les décimales ; % : le reste
    return f"{numero // 12}-{numero % 12 + 1:02d}"


def combler_les_periodes(lignes, colonne_date, periode):
    # vient de l'extérieur : les périodes d'une évolution, déjà dans l'ordre du temps
    # détermine ici : les mêmes, avec les périodes sans aucune ligne remises à leur place
    datees = [g for g in lignes if g["libelle"] != VIDE]
    if len(datees) < 2:
        return lignes, None
    connues = {numero_de_periode(g["libelle"], periode): g for g in datees}
    premier, dernier = min(connues), max(connues)
    manquantes = dernier - premier + 1 - len(connues)
    if manquantes == 0:
        return lignes, None
    if manquantes > PERIODES_VIDES_MAX:
        return lignes, {"nombre": manquantes, "affichees": False}

    completes = []
    for numero in range(premier, dernier + 1):
        if numero in connues:
            completes.append(connues[numero])
        else:
            texte = texte_de_periode(numero, periode)
            # choix métier : "aucune ligne" et non 0 : la donnée peut simplement manquer
            completes.append({colonne_date: texte, "libelle": texte, "nombre": 0, "valeur_calculee": None, "vide": True})
    sans_date = [g for g in lignes if g["libelle"] == VIDE]
    return completes + sans_date, {"nombre": manquantes, "affichees": True}


def decrire_colonne(nom, colonne):
    # vient de l'extérieur : une colonne du dataset
    # détermine ici : ce qu'elle contient : son type, ses cases remplies et un résumé
    remplies = colonne.dropna()
    type_colonne = type_de_colonne(str(colonne.dtype))
    infos = {"nom": str(nom), "type": type_colonne, "remplies": len(remplies), "vides": len(colonne) - len(remplies), "differentes": int(remplies.nunique())} # nunique : combien de valeurs différentes
    if remplies.empty:
        return infos
    if type_colonne == "texte":
        # choix métier : les écritures qui ne diffèrent que par les majuscules comptent ensemble, les 5 plus fréquentes sont montrées
        textes = remplies.map(ecrire_valeur)
        cles = textes.map(simplifier)
        premieres = textes.groupby(cles).first() # la première écriture rencontrée de chaque valeur
        comptes = cles.value_counts() # value_counts : combien de fois chaque valeur, de la plus fréquente à la plus rare
        infos["differentes"] = len(comptes)
        infos["frequentes"] = [{"valeur": premieres[cle], "nombre": int(n)} for cle, n in comptes.head(5).items()]
    else:
        infos["de"], infos["a"] = agreger(remplies, "min"), agreger(remplies, "max")
        if type_colonne == "date":
            infos["annees"] = sorted(int(annee) for annee in remplies.dt.year.unique())
    return infos


def decrire(tableau):
    # vient de l'extérieur : les lignes gardées par les filtres
    # détermine ici : un aperçu calculé de chaque colonne (ex : quelles années, quelles autorités)
    if tableau.empty:
        return sans_resultat("aucune ligne ne correspond")
    # choix métier : les colonnes d'origine (fichier, feuille, ligne) ne décrivent pas les données : on dit seulement combien de fichiers
    colonnes = [decrire_colonne(nom, tableau[nom]) for nom in tableau.columns if not str(nom).endswith("d'origine")]
    description = {"lignes": len(tableau), "colonnes": colonnes}
    if "Fichier d'origine" in tableau.columns:
        description["fichiers"] = int(tableau["Fichier d'origine"].nunique())
    return {"calcule": True, "valeur_calculee": len(tableau), "lignes": [], "couverture": None, "description": description}


def colonnes_qui_nomment(tableau):
    # détermine ici : les colonnes qui disent de quelle ligne on parle (un nom d'entreprise, un numéro de marché)
    textes = [c for c in tableau.columns if type_de_colonne(str(tableau[c].dtype)) == "texte" and not str(c).endswith("d'origine")]
    noms = [c for c in textes if any(mot in str(c).casefold() for mot in TITRES_DE_NOMS)][:2]
    numeros = [c for c in textes if str(c).casefold().startswith(("numéro", "numero", "n°"))][:1]
    return noms + numeros or textes[:2]


def seuils_inhabituels(valeurs):
    # vient de l'extérieur : les valeurs remplies d'une colonne numérique
    # détermine ici : le seuil bas, le seuil haut, et la raison s'il est impossible de les donner (None si tout va bien)
    # sert aux questions (ci-dessous) et au constructeur (flag_outliers) : la même règle aux deux endroits
    if len(valeurs) < MINIMUM_POUR_INHABITUEL:
        return None, None, f"il faut au moins {MINIMUM_POUR_INHABITUEL} valeurs pour dire ce qui est inhabituel, il y en a {len(valeurs)}"

    # quantile(0.25) : la valeur sous laquelle se trouve un quart des lignes ; la moitié "du milieu" est entre 0.25 et 0.75
    bas_du_milieu, haut_du_milieu = valeurs.quantile(0.25), valeurs.quantile(0.75)
    etendue = haut_du_milieu - bas_du_milieu
    if etendue == 0:
        return None, None, f"au moins la moitié des lignes ont la même valeur ({ecrire_valeur(float(bas_du_milieu))}) : impossible de dire ce qui sort du lot"
    # choix métier : inhabituel = à plus de 3 fois cette étendue du milieu (1,5 fois, l'usage, signale trop de montants)
    return bas_du_milieu - ECART_INHABITUEL * etendue, haut_du_milieu + ECART_INHABITUEL * etendue, None


def valeurs_inhabituelles(tableau, spec, couverture):
    # vient de l'extérieur : les lignes dont la case metric est remplie, et la spec (intent outlier_detection)
    # détermine ici : les lignes dont la valeur est très loin de celles des autres
    colonne = spec["metric"]
    valeurs = tableau[colonne]
    seuil_bas, seuil_haut, raison = seuils_inhabituels(valeurs)
    if raison is not None:
        return sans_resultat(raison, couverture)

    trouvees = tableau[(valeurs < seuil_bas) | (valeurs > seuil_haut)] # | : "ou"
    # choix métier : les plus grandes d'abord ; kind="stable" : à valeur égale, l'ordre du fichier
    trouvees = trouvees.sort_values(colonne, ascending=spec["order"] == "asc", kind="stable")
    montrees = min(spec["limit"] or LIGNES_INHABITUELLES_MAX, LIGNES_INHABITUELLES_MAX)

    nomment = colonnes_qui_nomment(tableau)
    lignes = []
    a_montrer = trouvees.head(montrees)
    # tolist : les valeurs en nombres ordinaires de Python, que le JSON sait écrire
    for (numero, ligne), valeur in zip(a_montrer.iterrows(), a_montrer[colonne].tolist()):
        noms = [ecrire_valeur(ligne[c]) for c in nomment if pd.notna(ligne[c])]
        # D'OÙ VIENT LA LIGNE, pour que le journaliste aille vérifier
        if "Fichier d'origine" in tableau.columns and "Ligne d'origine" in tableau.columns:
            fichier, numero_ligne = ecrire_valeur(ligne["Fichier d'origine"]), ecrire_valeur(ligne["Ligne d'origine"])
            origine = f"{fichier}, ligne {numero_ligne}"
        else:
            origine = f"ligne {numero + 2} du fichier" # + 2 : la ligne 1 porte les titres, et pandas compte à partir de 0
        lignes.append({"libelle": " · ".join(noms) or VIDE, "valeur_calculee": valeur, "origine": origine,
                       "sens": "haut" if valeur > seuil_haut else "bas"})

    bilan = {"colonne": colonne, "nombre": len(trouvees), "seuil_bas": round(float(seuil_bas), 2), "seuil_haut": round(float(seuil_haut), 2)}
    return {"calcule": True, "valeur_calculee": len(trouvees), "lignes": lignes, "couverture": couverture, "inhabituelles": bilan}


def calculer_sur_tableau(tableau, spec):
    # vient de l'exterieur : le tableau du dataset et la spec validee
    # determine ici : les nombres. Le LLM n'intervient pas, c'est pandas qui compte
    for filtre in spec["filters"]:
        tableau = appliquer_filtre(tableau, filtre)

    if spec["intent"] == "compare": # deux périodes face à face : voir comparer
        return comparer(tableau, spec)
    if spec["intent"] == "describe": # un aperçu du contenu : voir decrire
        return decrire(tableau)

    # LES LIGNES SANS VALEUR (ex : une somme des montants alors que la plupart des lignes n'en ont pas)
    # choix métier : elles sont écartées du calcul, et on dit toujours combien, pour que le total ne paraisse pas complet
    couverture = None # reste None quand on compte simplement des lignes
    if spec["metric"] is not None: # choix métier : on ne garde que les lignes dont la case metric est remplie
        remplies = tableau[spec["metric"]].notna() # notna (pandas) : True pour les cases qui ne sont pas vides
        couverture = {"colonne": spec["metric"], "comptees": int(remplies.sum()), "sans_valeur": int((~remplies).sum())} # ~ : "le contraire"
        tableau = tableau[remplies]

    if spec["intent"] == "outlier_detection": # les lignes qui sortent du lot : voir valeurs_inhabituelles
        return valeurs_inhabituelles(tableau, spec, couverture)

    total = calculer_valeur(tableau, spec) # le chiffre sur toutes les lignes gardees, sans les groupes

    if not spec["group_by"]: # sans groupe : un seul chiffre, "valeur_calculee" est le gros chiffre affiche par l'interface
        lignes = [{"nombre": total}] if spec["aggregation"] == "count" else []
        return {"calcule": True, "valeur_calculee": total, "lignes": lignes, "couverture": couverture}

    # CALCUL PAR GROUPE (ex : "total des lots par type de marché ?")
    # tableau : le contenu du dataset chargé par pandas (après les filtres)
    # une ligne : un enregistrement entier, avec toutes ses colonnes
    # spec["group_by"] : les noms des colonnes sur lesquelles on regroupe

    groupes = {} # cle = les valeurs simplifiees, pour que "DEMANDE DE PRIX" et "Demande de prix" aillent ensemble
    # iterrows (pandas) : donne les lignes une par une ; "numero" reçoit le numéro de la ligne (le premier est 0)
    for numero, ligne in tableau.iterrows(): # iterrows donne les lignes une par une, avec leur numero

        if spec["intent"] == "trend": # une evolution : le groupe est la periode de la date (annee, trimestre ou mois)
            valeurs = [ecrire_periode(ligne[spec["group_by"][0]], spec["period"])]
        else:
            # les cases de cette ligne dans les colonnes de group_by, en texte
            # ex : ["Demande de prix à commandes", "1"]
            valeurs = [ecrire_valeur(ligne[colonne]) for colonne in spec["group_by"]]
        # la même chose simplifiée (minuscules), pour reconnaître le groupe
        # tuple (Python) : une liste non modifiable ; une liste ne peut pas servir de clé de dictionnaire
        cle = tuple(simplifier(v) for v in valeurs)
        if cle not in groupes:
            # zip (Python) : met deux listes face à face (nom de colonne, valeur)
            # dict : transforme ces paires en dictionnaire
            # ex : {"TYPE DE MARCHÉ": "Demande de prix à commandes", "Nombre de lots": "1"}
            groupes[cle] = dict(zip(spec["group_by"], valeurs)) # on garde la premiere ecriture rencontree
            groupes[cle]["nombre"] = 0
            groupes[cle]["numeros"] = [] # les numeros des lignes de ce groupe
            groupes[cle]["libelle"] = " · ".join(valeurs) # le nom affiché, à part : une colonne appelée "nombre" serait écrasée par le compte
        groupes[cle]["nombre"] += 1
        groupes[cle]["numeros"].append(numero) # on retient quelle ligne est dans le groupe

    for groupe in groupes.values():
        numeros = groupe.pop("numeros") # pop : enleve "numeros" du groupe et le donne (l'interface n'en a pas besoin)
        # .loc (pandas) : les lignes qui ont ces numeros. Puis le meme calcul que sur tout le dataset
        groupe["valeur_calculee"] = calculer_valeur(tableau.loc[numeros], spec)
        if spec["aggregation"] == "mean": # choix métier : une moyenne sur très peu de lignes est fragile, on le signale
            groupe["base_faible"] = len(numeros) < BASE_FAIBLE

    periodes_vides = None
    if spec["intent"] == "trend":
        # choix métier : de la periode la plus ancienne a la plus recente, les lignes sans date a la fin
        lignes = sorted(groupes.values(), key=lambda g: (g["libelle"] == VIDE, g["libelle"])) # False passe avant True
        lignes, periodes_vides = combler_les_periodes(lignes, spec["group_by"][0], spec["period"])
    else:
        # choix métier : on classe sur le chiffre calcule, du plus grand au plus petit si rien n'est demande
        lignes = sorted(groupes.values(), key=lambda g: g["valeur_calculee"], reverse=spec["order"] != "asc")

    # RÉPARTITION : la part de chaque groupe dans le total (ex : 45 marchés sur 171 ----> 26,3 %)
    if spec["intent"] == "distribution":
        if not lignes:
            return sans_resultat("aucune ligne ne correspond", couverture)
        if total <= 0 or any(g["valeur_calculee"] < 0 for g in lignes): # any : au moins un
            return sans_resultat("une répartition n'a pas de sens avec un total nul ou des valeurs négatives", couverture)
        for groupe in lignes:
            groupe["part"] = round(groupe["valeur_calculee"] / total * 100, 1)

    coupees = []
    if spec["limit"] is not None:
        lignes, coupees = lignes[:spec["limit"]], lignes[spec["limit"]:]

    resultat = {"calcule": True, "valeur_calculee": total, "lignes": lignes, "couverture": couverture}
    if spec["intent"] == "distribution" and coupees: # ce que la limite ne montre pas, pour que les parts ne trompent pas
        resultat["reste"] = {"groupes": len(coupees), "part": round(sum(g["valeur_calculee"] for g in coupees) / total * 100, 1)}
    if periodes_vides:
        resultat["periodes_vides"] = periodes_vides
    return resultat


def mettre_face_a_face(avant, apres, spec):
    # vient de l'extérieur : les lignes d'un groupe dans la période d'avant et dans celle d'après
    # détermine ici : les deux valeurs, l'écart et le pourcentage, ex : 4 marchés puis 10 ----> écart 6, +150 %
    valeurs = []
    for lignes in (avant, apres):
        valeur = calculer_valeur(lignes, spec)
        # choix métier : un groupe absent d'une période vaut 0 pour un nombre ou une somme ; une moyenne de rien n'existe pas
        if valeur is None and spec["aggregation"] == "sum":
            valeur = 0
        valeurs.append(valeur)
    valeur_avant, valeur_apres = valeurs
    ecart = pourcentage = None
    if valeur_avant is not None and valeur_apres is not None:
        ecart = valeur_apres - valeur_avant
        if valeur_avant != 0: # choix métier : partir de 0 ne donne pas de pourcentage
            pourcentage = round(ecart / abs(valeur_avant) * 100, 1)
    return {"avant": valeur_avant, "apres": valeur_apres, "ecart": ecart, "pourcentage": pourcentage,
            "nombre_avant": len(avant), "nombre_apres": len(apres), "base_faible": min(len(avant), len(apres)) < BASE_FAIBLE,
            # valeur_calculee : ce qui sert à classer
            "valeur_calculee": pourcentage if spec["compare"]["measure"] == "percentage" else ecart}


def comparer(tableau, spec):
    # vient de l'extérieur : les lignes gardées par les filtres, et la spec (intent compare)
    # détermine ici : l'avant, l'après et l'écart, au total ou groupe par groupe
    demande = spec["compare"]
    de, a = demande["start"], demande["end"]

    # CHAQUE LIGNE DANS SA PÉRIODE (ex : le 12/03/2025 ----> "2025")
    periodes = tableau[demande["date_column"]].map(lambda date: ecrire_periode(date, spec["period"]))
    presentes = sorted(set(periodes) - {VIDE})
    absentes = [p for p in (de, a) if p not in presentes]
    if absentes: # choix métier : sans aucune ligne dans une période, on ne compare pas (0 ressemblerait à une chute ou à un bond)
        connues = ", ".join(presentes[-12:]) or "aucune"
        return {"calcule": False, "raison": f"aucune ligne datée de {' ni de '.join(absentes)} dans ces données (périodes présentes : {connues})",
                "valeur_calculee": None, "lignes": [], "couverture": None}
    sans_date = int((periodes == VIDE).sum())
    dans_les_deux = periodes.isin([de, a])
    tableau, periodes = tableau[dans_les_deux], periodes[dans_les_deux]

    colonne = spec["metric"] or demande["date_column"]
    remplies = tableau[colonne].notna()
    couverture = {"colonne": colonne, "comptees": int(remplies.sum()), "sans_valeur": int((~remplies).sum()), "sans_date": sans_date}
    tableau, periodes = tableau[remplies], periodes[remplies]

    total = mettre_face_a_face(tableau[periodes == de], tableau[periodes == a], spec)
    bilan = {"de": de, "a": a, "mesure": demande["measure"], "total": total, "sans_pourcentage": 0, "incomplets": 0}
    if not spec["group_by"]:
        if total["valeur_calculee"] is None:
            raison = "pas de pourcentage possible en partant de 0" if total["ecart"] is not None else "aucune valeur dans une des deux périodes"
            return {"calcule": False, "raison": raison, "valeur_calculee": None, "lignes": [], "couverture": couverture, "comparaison": bilan}
        return {"calcule": True, "valeur_calculee": total["valeur_calculee"], "lignes": [], "couverture": couverture, "comparaison": bilan}

    # PAR GROUPE : comme dans calculer_sur_tableau, "DEMANDE DE PRIX" et "Demande de prix" vont ensemble
    noms, numeros = {}, {}
    for numero, ligne in tableau.iterrows():
        valeurs = [ecrire_valeur(ligne[c]) for c in spec["group_by"]]
        cle = tuple(simplifier(v) for v in valeurs)
        noms.setdefault(cle, dict(zip(spec["group_by"], valeurs))) # setdefault : garde la première écriture rencontrée
        numeros.setdefault(cle, []).append(numero)

    lignes = []
    for cle, ses_numeros in numeros.items():
        ses_periodes = periodes.loc[ses_numeros]
        groupe = tableau.loc[ses_numeros]
        resultat = mettre_face_a_face(groupe[ses_periodes == de], groupe[ses_periodes == a], spec)
        if resultat["valeur_calculee"] is None: # écarté du classement, mais compté et annoncé
            bilan["sans_pourcentage" if resultat["ecart"] is not None else "incomplets"] += 1
            continue
        lignes.append({**noms[cle], **resultat, "nombre": len(ses_numeros), "libelle": " · ".join(noms[cle].values())})
    lignes.sort(key=lambda g: g["valeur_calculee"], reverse=spec["order"] != "asc")
    if spec["limit"] is not None:
        lignes = lignes[:spec["limit"]]
    return {"calcule": True, "valeur_calculee": total["valeur_calculee"], "lignes": lignes, "couverture": couverture, "comparaison": bilan}


def calculer(spec):
    return calculer_sur_tableau(charger_tableau(spec["dataset_id"]), spec)
