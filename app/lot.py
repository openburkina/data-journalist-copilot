#sert a traiter beaucoup de fichiers d'un coup : on les regroupe par format, puis une seule recette par groupe, validee une seule fois
# le parcours : creer un lot -> y deposer les fichiers -> analyser (rien n'est enregistre) -> creer un dataset par groupe accepte
import collections
import difflib
import json
import logging
import os
import re
import threading
import unicodedata
import uuid
from datetime import datetime

import openpyxl
import pandas as pd

from app.config import COLONNES_ORIGINE
from app.bdd.connexion import fabrique_session
from app.bdd.depot import calculer_empreinte, enregistrer_fichier
from app.bdd.models import Dataset, Source
from app.constructeur import appliquer_transformations, decrire_operation, lire_fusions
from app.diagnostic import colonnes_fusionnees, proposer_colonnes, remarque_montant_fusionne
from app.modele_transformation import TransformationSpec
from app.sauvegarde import DOSSIER_RESULTATS, ecrire_excel

# les fichiers reçus sont gardés tels quels, ce dossier n'est pas envoyé sur GitHub
DOSSIER_DEPOTS = "data/depots"
# choix métier : un fichier déposé fait 50 Mo au maximum, et c'est un .xlsx ou un .csv
TAILLE_MAX = 50 * 1024 * 1024
EXTENSIONS = (".xlsx", ".csv")
# choix métier : deux titres de colonne qui se ressemblent à 85 % désignent la même colonne (ex : "maché" et "marché")
SEUIL_TITRE = 0.85
# choix métier : deux feuilles sont du même format si au moins la moitié de leurs colonnes correspondent
SEUIL_GROUPE = 0.5
# mots qui changent le sens d'un titre : deux titres ne sont jamais réunis si l'un les a et pas l'autre
MOTS_QUI_COMPTENT = ("htva", "ttc", "fcfa", "usd", "lu", "corrig", "negoci")
EXEMPLES_MAX = 5

# l'avancement des analyses en cours (dans la mémoire du serveur), lot_id -> dictionnaire
EN_COURS = {}
VERROU_CREATION = threading.Lock() # un seul dataset créé à la fois : un double clic ne crée pas deux versions


def dossier_du_lot(lot_id):
    # vient de l'extérieur : lot_id (envoyé par le client, on ne lui fait pas confiance)
    # détermine ici : le dossier du lot, ou None si cet identifiant n'existe pas

    # IDENTIFIANT VÉRIFIÉ (ex : "../../app" ne doit jamais devenir un chemin)
    if not re.fullmatch(r"[0-9a-f]{32}", lot_id):
        return None
    chemin = os.path.join(DOSSIER_DEPOTS, lot_id)
    return chemin if os.path.isdir(chemin) else None


def creer_lot():
    # rien ne vient de l'extérieur : on prépare un dossier vide pour recevoir les fichiers
    lot_id = uuid.uuid4().hex # 32 caractères au hasard
    os.makedirs(os.path.join(DOSSIER_DEPOTS, lot_id, "fichiers"))
    return {"code": "succes", "lot_id": lot_id}


def ajouter_fichier(lot_id, nom, contenu):
    # vient de l'extérieur : lot_id, nom (le nom du fichier) et contenu (ses octets)
    # détermine ici : le fichier est rangé tel quel dans le lot, ou un message qui dit pourquoi il est refusé
    dossier = dossier_du_lot(lot_id)
    if dossier is None:
        return {"code": "clarification", "message": "ce dépôt n'existe pas"}

    # NOM SÛR (ex : "../../main.py" ----> "main.py") : on ne garde que le nom, sans les caractères interdits par Windows
    nom = os.path.basename(nom.replace("\\", "/")).strip()
    nom = re.sub(r'[<>:"|?*\x00-\x1f]', "_", nom)
    if not nom.lower().endswith(EXTENSIONS):
        return {"code": "clarification", "message": "seuls les fichiers .xlsx et .csv sont acceptés"}
    if not contenu or len(contenu) > TAILLE_MAX:
        return {"code": "clarification", "message": "fichier vide ou de plus de 50 Mo"}

    # deux fichiers différents peuvent avoir le même nom : le second reçoit "(2)"
    base, extension = os.path.splitext(nom)
    chemin = os.path.join(dossier, "fichiers", nom)
    numero = 2
    while os.path.exists(chemin):
        chemin = os.path.join(dossier, "fichiers", f"{base} ({numero}){extension}")
        numero += 1
    with open(chemin, "wb") as fichier: # wb : on écrit les octets tels quels
        fichier.write(contenu)
    return {"code": "succes"}


# ---------- reconnaître les colonnes et les formats ----------

def normaliser(titre):
    # vient de l'extérieur : un titre de colonne
    # détermine ici : le même titre écrit simplement, pour comparer (le titre d'origine n'est pas changé ici)
    # ex : "Montants en FCFA lus H-TVA.    " ----> "montants en fcfa lus htva"
    texte = unicodedata.normalize("NFKD", str(titre)).encode("ascii", "ignore").decode().casefold() # sans accents
    texte = re.sub(r"\bh[\s.-]*tva\b", "htva", texte) # "H-TVA" = "HTVA" = "H TVA"
    return re.sub(r"[^a-z0-9]+", " ", texte).strip() # la ponctuation devient un espace


def signature(titre_simple):
    # vient de l'extérieur : un titre normalisé
    # détermine ici : les mots qui comptent qu'il contient, ex : "montant lu usd ttc" ----> {"lu", "usd", "ttc"}
    mots = titre_simple.split()
    trouves = {mot for mot in MOTS_QUI_COMPTENT if any(m == mot or (len(mot) > 3 and m.startswith(mot)) for m in mots)}
    if "lus" in mots:
        trouves.add("lu")
    return trouves | set(re.findall(r"\d+", titre_simple)) # | : réunit les deux ensembles


def ressemblance(a, b):
    # vient de l'extérieur : deux titres normalisés
    # détermine ici : une note entre 0 (rien à voir) et 1 (identiques)
    if a == b:
        return 1.0
    # choix métier : "H-TVA" et "TTC" se ressemblent à 90 % mais ne sont jamais la même colonne
    if signature(a) != signature(b):
        return 0.0
    # SequenceMatcher (Python) : la part des lettres que les deux textes ont en commun, dans l'ordre
    note = difflib.SequenceMatcher(None, a, b).ratio()
    court, long = sorted([a, b], key=len)
    # titre raccourci : "date de depouillement" = le début de "date de depouillement ouverture et analyse"
    if len(court) >= 15 and difflib.SequenceMatcher(None, court, long[:len(court)]).ratio() >= 0.92:
        note = max(note, SEUIL_TITRE)
    return note


def correspondances(titres, colonnes_du_groupe):
    # vient de l'extérieur : les titres d'une feuille et les colonnes déjà connues du groupe (normalisés)
    # détermine ici : {position dans la feuille : position dans le groupe}, chaque colonne servant une seule fois
    paires = []
    for i, titre in enumerate(titres):
        for j, colonne in enumerate(colonnes_du_groupe):
            note = ressemblance(titre, colonne)
            if note >= SEUIL_TITRE:
                paires.append((-note, abs(i - j), i, j)) # les meilleures notes d'abord, puis les positions les plus proches
    trouvees = {}
    for _, _, i, j in sorted(paires):
        if i not in trouvees and j not in trouvees.values():
            trouvees[i] = j
    # TITRE ÉCRASÉ PAR UNE FAUTE (ex : "z" à la place de "Autorité contractante") : on se fie à la position
    # choix métier : seulement pour un titre de moins de 3 caractères ; le renommage est montré avant d'accepter
    for i, titre in enumerate(titres):
        if i not in trouvees and i < len(colonnes_du_groupe) and i not in trouvees.values():
            if len(titre) < 3 or len(colonnes_du_groupe[i]) < 3:
                trouvees[i] = i
    return trouvees


def regrouper(feuilles):
    # vient de l'extérieur : la liste des feuilles lues, chacune avec ses "titres"
    # détermine ici : les groupes de même format, et pour chaque feuille le nom commun de chacune de ses colonnes
    groupes = []
    for feuille in feuilles:
        simples = [normaliser(titre) for titre in feuille["titres"]]
        meilleur, note_du_meilleur, liens_du_meilleur = None, 0, {}
        for groupe in groupes:
            liens = correspondances(simples, groupe["simples"])
            note = len(liens) / max(len(simples), len(groupe["simples"]), 1)
            if note >= SEUIL_GROUPE and note > note_du_meilleur:
                meilleur, note_du_meilleur, liens_du_meilleur = groupe, note, liens
        if meilleur is None:
            meilleur, liens_du_meilleur = {"simples": [], "ecritures": [], "feuilles": []}, {}
            groupes.append(meilleur)

        positions = {} # titre de la feuille -> position de la colonne dans le groupe
        for i, titre in enumerate(feuille["titres"]):
            if i in liens_du_meilleur:
                j = liens_du_meilleur[i]
            else: # colonne nouvelle pour ce groupe
                j = len(meilleur["simples"])
                meilleur["simples"].append(simples[i])
                meilleur["ecritures"].append(collections.Counter()) # Counter : compte combien de fois chaque écriture revient
            meilleur["ecritures"][j][titre.strip()] += 1
            positions[titre] = j
        feuille["positions"] = positions
        meilleur["feuilles"].append(feuille)

    for groupe in groupes:
        # choix métier : le nom d'une colonne est l'écriture la plus fréquente parmi les fichiers
        noms = []
        for ecritures in groupe["ecritures"]:
            nom = ecritures.most_common(1)[0][0] # most_common(1) : l'écriture la plus fréquente
            while nom in noms or nom in COLONNES_ORIGINE:
                nom += " (2)"
            noms.append(nom)
        groupe["noms"] = noms
        for feuille in groupe["feuilles"]:
            feuille["renommage"] = {titre: noms[j] for titre, j in feuille["positions"].items()}
    return groupes


# ---------- lire les fichiers et préparer chaque groupe ----------

def lire_feuilles(chemin):
    # vient de l'extérieur : le chemin d'un fichier du lot
    # détermine ici : la liste de ses feuilles : (nom, tableau, cellules fusionnées)
    if chemin.lower().endswith(".csv"):
        # sep=None : pandas devine le séparateur (virgule ou point-virgule)
        try:
            tableau = pd.read_csv(chemin, sep=None, engine="python", encoding="utf-8-sig")
        except UnicodeDecodeError: # un CSV enregistré par Excel sous Windows
            tableau = pd.read_csv(chemin, sep=None, engine="python", encoding="latin-1")
        return [(None, tableau, {})]

    tableaux = pd.read_excel(chemin, sheet_name=None) # toutes les feuilles d'un coup
    classeur = openpyxl.load_workbook(chemin, read_only=True) # ouvert une seule fois pour les fusions de toutes les feuilles
    return [(nom, tableau, lire_fusions(chemin, nom, classeur)) for nom, tableau in tableaux.items()]


def preparer_groupe(groupe):
    # vient de l'extérieur : un groupe (ses feuilles, leurs tableaux, leurs fusions, leurs renommages)
    # détermine ici : le dataset nettoyé du groupe, la recette, les cases à vérifier et les remarques

    morceaux = []
    recopiees, montants_fusionnes = [], [] # les colonnes qui ont des cellules fusionnées dans au moins un fichier
    retirees = [] # les lignes qui recopient les titres au milieu des données
    for feuille in groupe["feuilles"]:
        tableau = feuille["tableau"]
        vides = tableau.isna().all(axis=1) # les lignes entièrement vides dans le fichier

        # LES TITRES RECOPIÉS (ex : une ligne "Numéro du marché | Lot | Soumissionnaires" dans les données)
        # choix métier : une ligne dont au moins deux cases répètent leur propre titre n'est pas une donnée, elle est retirée
        titres_repetes = sum(
            tableau[titre].map(lambda v: isinstance(v, str) and normaliser(v) == normaliser(titre)).astype(int)
            for titre in feuille["titres"]
        )
        repetes = (titres_repetes >= 2) & ~vides if feuille["titres"] else vides & False
        retirees += [{"fichier": feuille["fichier"], "feuille": feuille["feuille"], "ligne": int(i) + 2} for i in tableau.index[repetes]]

        # 1. LES CELLULES FUSIONNÉES, fichier par fichier : la ligne 3 d'un fichier n'est pas la ligne 3 d'un autre
        a_remplir, gardees = colonnes_fusionnees(tableau, feuille["fusions"])
        montants_fusionnes += [feuille["renommage"].get(titre, titre) for titre in gardees]
        if a_remplir:
            operations = [{"operation": "handle_missing", "column": titre, "method": "fill_merged"} for titre in a_remplir]
            tableau, _ = appliquer_transformations(tableau, operations, feuille["fusions"])
            recopiees += [feuille["renommage"].get(titre, titre) for titre in a_remplir]

        # 2. LES NOMS COMMUNS, puis d'où vient chaque ligne
        tableau = tableau[~vides & ~repetes].rename(columns=feuille["renommage"]) # ~ : "toutes les lignes sauf" celles-là
        # les colonnes sans titre et entièrement vides ne servent à rien
        inutiles = [c for c in tableau.columns if c.startswith("Unnamed") and tableau[c].isna().all()]
        tableau = tableau.drop(columns=inutiles)
        # index + 2 : la ligne 1 d'Excel porte les titres, et pandas compte à partir de 0
        origine = pd.DataFrame({
            COLONNES_ORIGINE[0]: feuille["fichier"],
            COLONNES_ORIGINE[1]: feuille["feuille"] or "",
            COLONNES_ORIGINE[2]: tableau.index + 2,
        }, index=tableau.index)
        morceaux.append(pd.concat([origine, tableau], axis=1)) # axis=1 : côte à côte

    # concat : les feuilles l'une sous l'autre ; une colonne absente d'un fichier reste vide pour ses lignes
    ensemble = pd.concat(morceaux, ignore_index=True)
    ordre = COLONNES_ORIGINE + [nom for nom in groupe["noms"] if nom in ensemble.columns]
    ensemble = ensemble[ordre + [c for c in ensemble.columns if c not in ordre]]

    # 3. LA RECETTE, la même pour tous les fichiers du groupe : les règles du diagnostic sur l'ensemble
    operations, remarques = proposer_colonnes(ensemble.drop(columns=COLONNES_ORIGINE))
    if operations: # la même vérification de forme que pour une demande du journaliste
        operations = TransformationSpec(dataset_id=0, transformations=operations).model_dump()["transformations"]
    resultat, problemes = appliquer_transformations(ensemble, operations)

    remarques += [remarque_montant_fusionne(nom) for nom in dict.fromkeys(montants_fusionnes)] # dict.fromkeys : sans les répétitions
    fusions = [{"operation": "handle_missing", "column": nom, "method": "fill_merged"} for nom in dict.fromkeys(recopiees)]
    recette = fusions + operations # les numéros des étapes affichées suivent cette liste

    # chaque case à vérifier retrouve son fichier et sa ligne
    for probleme in problemes:
        ligne = resultat.iloc[probleme["ligne"] - 1] # iloc : la ligne à cette position
        probleme["operation"] += len(fusions)
        probleme["fichier"] = ligne[COLONNES_ORIGINE[0]]
        probleme["feuille"] = ligne[COLONNES_ORIGINE[1]]
        probleme["ligne"] = int(ligne[COLONNES_ORIGINE[2]])

    doubles = int(resultat.drop(columns=COLONNES_ORIGINE).duplicated().sum())
    if doubles:
        remarques.append(f"{doubles} ligne(s) en double, non retirées (« Transformer ce dataset » peut les retirer)")
    if retirees:
        premiere = retirees[0]
        remarques.append(f"{len(retirees)} ligne(s) qui recopient les titres, retirée(s) (ex : {premiere['fichier']}, ligne {premiere['ligne']})")
    return resultat, recette, problemes, remarques, retirees, ensemble # ensemble : avant la recette


def resumer_groupe(numero, groupe, resultat, recette, problemes, remarques):
    # (les lignes retirées sont déjà dites dans les remarques)
    # vient de l'extérieur : un groupe préparé
    # détermine ici : ce que le responsable lit avant d'accepter
    exceptions = []
    for etape in range(1, len(recette) + 1):
        cas = [p for p in problemes if p["operation"] == etape]
        if cas:
            exceptions.append({"etape": etape, "nombre": len(cas),
                               "exemples": [f"{p['fichier']}, ligne {p['ligne']} : {p['message'][:160]}" for p in cas[:EXEMPLES_MAX]]})

    renommages = collections.Counter() # (ancien, nouveau) -> nombre de fichiers concernés
    for feuille in groupe["feuilles"]:
        for ancien, nouveau in feuille["renommage"].items():
            if ancien.strip() != nouveau:
                renommages[(ancien.strip(), nouveau)] += 1

    noms_de_feuilles = collections.Counter((f["feuille"] or os.path.splitext(f["fichier"])[0]).strip().capitalize() for f in groupe["feuilles"])
    return {
        "numero": numero,
        "nom_propose": f"{noms_de_feuilles.most_common(1)[0][0]} (lot)",
        "fichiers": [f["fichier"] + (f" [{f['feuille']}]" if f["feuille"] else "") for f in groupe["feuilles"]],
        "lignes": len(resultat),
        "renommages": [{"de": de, "vers": vers, "fichiers": n} for (de, vers), n in renommages.items()],
        "etapes": [decrire_operation(operation) for operation in recette],
        "exceptions": exceptions,
        "a_verifier": len(problemes),
        "remarques": remarques,
        "cree": None,
    }


def ecrire_etat(dossier, etat):
    # vient de l'extérieur : le dossier du lot et son état
    # détermine ici : le fichier lot.json, écrit à côté puis renommé pour ne jamais être lu à moitié
    with open(os.path.join(dossier, "lot.tmp"), "w", encoding="utf-8") as fichier:
        json.dump(etat, fichier, ensure_ascii=False)
    os.replace(os.path.join(dossier, "lot.tmp"), os.path.join(dossier, "lot.json"))


def demarrer_analyse(lot_id):
    # vient de l'extérieur : lot_id
    # détermine ici : si l'analyse peut commencer (elle tourne ensuite en arrière-plan, voir analyser_lot)
    dossier = dossier_du_lot(lot_id)
    if dossier is None:
        return {"code": "clarification", "message": "ce dépôt n'existe pas"}
    if lot_id in EN_COURS or os.path.exists(os.path.join(dossier, "lot.json")):
        return {"code": "clarification", "message": "ce dépôt est déjà analysé"}
    total = len(os.listdir(os.path.join(dossier, "fichiers")))
    if total == 0:
        return {"code": "clarification", "message": "aucun fichier accepté dans ce dépôt"}
    EN_COURS[lot_id] = {"etat": "analyse", "fait": 0, "total": total}
    return {"code": "succes"}


def analyser_lot(lot_id):
    # vient de l'extérieur : lot_id (un dépôt prêt)
    # détermine ici : les groupes, leurs recettes et leurs cases à vérifier. Aucun dataset n'est créé
    dossier = dossier_du_lot(lot_id)
    try:
        feuilles, refuses, deja_vus = [], [], {}
        for nom in sorted(os.listdir(os.path.join(dossier, "fichiers"))):
            chemin = os.path.join(dossier, "fichiers", nom)
            empreinte = calculer_empreinte(chemin)
            # choix métier : le même contenu déposé deux fois n'est compté qu'une fois
            if empreinte in deja_vus:
                refuses.append({"fichier": nom, "raison": f"même contenu que « {deja_vus[empreinte]} »"})
            else:
                deja_vus[empreinte] = nom
                try:
                    avant = len(feuilles)
                    for feuille, tableau, fusions in lire_feuilles(chemin):
                        tableau.columns = [str(c) for c in tableau.columns] # un titre peut être un nombre ou une date
                        if tableau.dropna(how="all").empty:
                            continue # une feuille sans aucune donnée est ignorée
                        feuilles.append({
                            "fichier": nom, "feuille": feuille, "empreinte": empreinte, "tableau": tableau,
                            "fusions": {str(titre): plages for titre, plages in fusions.items()},
                            # les colonnes sans titre ("Unnamed") ne servent pas à reconnaître le format
                            "titres": [c for c in tableau.columns if not c.startswith("Unnamed")],
                        })
                    if len(feuilles) == avant:
                        refuses.append({"fichier": nom, "raison": "aucune donnée"})
                except Exception: # un fichier abîmé ne doit pas arrêter les autres
                    logging.exception(f"lot {lot_id} : fichier illisible {nom}")
                    refuses.append({"fichier": nom, "raison": "illisible"})
            EN_COURS[lot_id]["fait"] += 1

        groupes = []
        # les groupes les plus gros d'abord
        for numero, groupe in enumerate(sorted(regrouper(feuilles), key=lambda g: -len(g["feuilles"])), start=1):
            resultat, recette, problemes, remarques, retirees, brut = preparer_groupe(groupe)
            # le résultat est gardé tel qu'il a été montré : "accepter" enregistre exactement celui-là
            # to_pickle (pandas) : écrit un objet Python sur le disque, pour le relire tel quel
            pd.to_pickle({
                "tableau": resultat,
                "brut": brut, # avant la recette : sert à compléter un dataset existant, qui a sa propre recette
                "journal": {
                    "entrees": [{"fichier": f["fichier"], "feuille": f["feuille"], "empreinte": f["empreinte"]} for f in groupe["feuilles"]],
                    "renommages": [{"fichier": f["fichier"], "feuille": f["feuille"], "colonnes": f["renommage"]} for f in groupe["feuilles"]],
                    "operations": recette,
                    "problemes": problemes,
                    "lignes_retirees": retirees,
                },
            }, os.path.join(dossier, f"groupe{numero}.pkl"))
            resume = resumer_groupe(numero, groupe, resultat, recette, problemes, remarques)
            resume["colonnes"] = [c for c in brut.columns if c not in COLONNES_ORIGINE]
            groupes.append(resume)

        ecrire_etat(dossier, {"etat": "pret", "groupes": groupes, "refuses": refuses})
    except Exception:
        logging.exception(f"lot {lot_id} : analyse interrompue")
        ecrire_etat(dossier, {"etat": "echec", "message": "l'analyse a échoué"})
    finally: # exécuté dans tous les cas
        EN_COURS.pop(lot_id, None)


def lire_etat(lot_id):
    # vient de l'extérieur : lot_id
    # détermine ici : où en est ce dépôt : "analyse" (avec l'avancement), "pret" (avec les groupes) ou "echec"
    dossier = dossier_du_lot(lot_id)
    if dossier is None:
        return {"code": "clarification", "message": "ce dépôt n'existe pas"}
    if lot_id in EN_COURS:
        return {"code": "succes", **EN_COURS[lot_id]} # ** : ajoute toutes les clés de ce dictionnaire
    chemin = os.path.join(dossier, "lot.json")
    if not os.path.exists(chemin):
        # le serveur a redémarré pendant l'analyse, ou elle n'a jamais été lancée : le client peut la relancer
        return {"code": "succes", "etat": "interrompu", "total": len(os.listdir(os.path.join(dossier, "fichiers")))}
    with open(chemin, encoding="utf-8") as fichier:
        return {"code": "succes", **json.load(fichier)}


def fichiers_intacts(dossier, entrees):
    # vient de l'extérieur : le dossier du lot et les fichiers analysés (nom et empreinte)
    # détermine ici : False si un fichier reçu a été enlevé ou modifié depuis l'analyse
    for entree in entrees:
        chemin = os.path.join(dossier, "fichiers", entree["fichier"])
        if not os.path.isfile(chemin) or calculer_empreinte(chemin) != entree["empreinte"]:
            logging.error(f"{dossier} : {entree['fichier']} a changé depuis l'analyse")
            return False
    return True


def creer_dataset_du_groupe(lot_id, numero, nom, source, periode=""):
    # vient de l'extérieur : le dépôt, le numéro du groupe accepté, le nom du dataset, la source (qui publie) et la période
    # détermine ici : le dataset enregistré (dataset_id, version, lignes) ou le message qui dit pourquoi il ne l'est pas
    nom, source, periode = nom.strip(), source.strip(), periode.strip()
    if not nom or not source:
        return {"code": "clarification", "message": "il faut un nom pour le dataset et une source"}

    with VERROU_CREATION:
        etat = lire_etat(lot_id)
        groupes = etat.get("groupes")
        if etat["code"] != "succes" or not groupes or not 1 <= numero <= len(groupes):
            return {"code": "clarification", "message": "ce groupe n'existe pas"}
        if groupes[numero - 1]["cree"]:
            return {"code": "clarification", "message": "le dataset de ce groupe est déjà créé"}

        # choix métier : un nom déjà pris pour cette source est refusé ; compléter un dataset se demande à part (complement.py)
        with fabrique_session() as session:
            meme_source = session.query(Source).filter_by(nom=source).first()
            if meme_source and session.query(Dataset).filter_by(source_id=meme_source.id, nom=nom).first():
                return {"code": "clarification", "message": f"« {nom} » existe déjà pour {source} : choisissez un autre nom, ou ajoutez les lignes à ce dataset"}

        dossier = dossier_du_lot(lot_id)
        garde = pd.read_pickle(os.path.join(dossier, f"groupe{numero}.pkl"))
        # les fichiers reçus doivent être exactement ceux qui ont été analysés
        if not fichiers_intacts(dossier, garde["journal"]["entrees"]):
            return {"code": "indisponible", "message": "un fichier a changé depuis l'analyse, redépose les fichiers"}

        os.makedirs(DOSSIER_RESULTATS, exist_ok=True)
        horodatage = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        chemin = os.path.join(DOSSIER_RESULTATS, f"lot_{lot_id[:8]}_groupe{numero}_{horodatage}.xlsx")
        ecrire_excel(garde["tableau"], chemin)
        enregistrement = enregistrer_fichier(chemin, source, nom, periode=periode or None, feuille="resultat", journal_lot=garde["journal"])
        if enregistrement["code"] != "succes":
            os.remove(chemin)
            return enregistrement

        cree = {"dataset_id": enregistrement["dataset_id"], "numero": enregistrement["numero"], "nom": nom}
        groupes[numero - 1]["cree"] = cree
        ecrire_etat(dossier, {"etat": "pret", "groupes": groupes, "refuses": etat["refuses"]})
        return {"code": "succes", "lignes": len(garde["tableau"]), **cree}
