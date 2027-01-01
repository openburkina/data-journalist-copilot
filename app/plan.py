# le plan de données : pour un sujet, quels datasets prendre, ce qu'ils couvrent, leurs limites et ce qui manque
# le LLM lit le sujet et désigne des colonnes ; tous les comptes sont faits ici, sur les fichiers
import json
import logging

import pandas as pd
import requests

from app.bdd.depot import fiabilite, fiche_en_dictionnaire, lire_fiches, recuperer_catalogue
from app.config import COLONNES_ORIGINE, DATASETS_PRESELECTIONNES, MAX_TOKENS_SPEC
from app.llm.appel_llm import envoyer_au_llm
from app.llm.prompt_plan import PROMPT_PLAN
from app.noms import sans_accents
from app.proposition import isoler_json
from app.recherche.datasets import classer_les_datasets
from app.sauvegarde import derniere_version, lire_tableau
from app.validation.controle_plan import valider_fiche_sujet
from app.validation.controle_question import controle_question


def lire_le_sujet(sujet, catalogue):
    # détermine ici : (fiche vérifiée, None) ou (None, pourquoi le sujet n'a pas pu être analysé)
    montres = [{c: e[c] for c in ("dataset_id", "nom", "description", "colonnes") if c in e} for e in catalogue]
    texte = f"Datasets : {json.dumps(montres, ensure_ascii=False)}\n\nSujet : {sujet}"
    erreur = None
    for essai in range(3):
        try:
            demande = texte + (f"\n\nTa réponse précédente a été rejetée : {erreur}" if erreur else "")
            brut = json.loads(isoler_json(envoyer_au_llm(PROMPT_PLAN, demande, MAX_TOKENS_SPEC) or ""))
            return valider_fiche_sujet(brut, sujet, catalogue), None
        except requests.exceptions.HTTPError as e:
            logging.warning(f"plan : erreur du service {e}")
            if e.response.status_code < 500: # quota ou clé : réessayer ne sert à rien
                break
        except (requests.exceptions.RequestException, KeyError, IndexError) as e:
            logging.warning(f"plan : modèle injoignable ou enveloppe inattendue : {e}")
        except ValueError as e: # JSONDecodeError en fait partie
            erreur = str(e)
            logging.warning(f"plan : fiche rejetée : {erreur}")
    return None, "le sujet n'a pas pu être analysé : ni indicateurs ni lacunes ne sont vérifiés"


def annees_du_tableau(tableau):
    # détermine ici : (colonne de date la mieux remplie, {année: nombre de lignes}, lignes sans date), ou (None, {}, 0)
    candidates = {}
    for colonne in tableau.columns:
        valeurs = tableau[colonne]
        if pd.api.types.is_datetime64_any_dtype(valeurs):
            candidates[colonne] = valeurs.dt.year
        elif sans_accents(str(colonne)).strip() == "annee" and pd.api.types.is_numeric_dtype(valeurs):
            candidates[colonne] = valeurs
    if not candidates:
        return None, {}, 0
    colonne = max(candidates, key=lambda c: candidates[c].notna().sum())
    annees = candidates[colonne].dropna().astype(int)
    return str(colonne), {int(a): int(n) for a, n in annees.value_counts().sort_index().items()}, len(tableau) - len(annees)


def lignes_avec_le_mot(tableau, mot):
    # détermine ici : le nombre de lignes dont une case de texte contient ce mot (sans accents ni majuscules)
    mot = sans_accents(mot)
    trouvees = pd.Series(False, index=tableau.index)
    for colonne in tableau.columns:
        if colonne not in COLONNES_ORIGINE and not pd.api.types.is_numeric_dtype(tableau[colonne]):
            trouvees |= tableau[colonne].map(lambda v: isinstance(v, str) and mot in sans_accents(v))
    return int(trouvees.sum())


def examiner(entree, jeu, fiche, fiche_dataset):
    # vient de l'extérieur : un dataset, ce que le LLM en dit, la fiche du sujet et la fiche du dataset
    # détermine ici : sa ligne du plan, avec couverture et limites comptées dans le fichier
    tableau = lire_tableau(derniere_version(entree["dataset_id"]))
    total = len(tableau)
    colonne_date, annees, sans_date = annees_du_tableau(tableau)
    couverture, limites = [f"{total} lignes"], []
    if annees:
        couverture.append(f"{min(annees)}" + (f" à {max(annees)}" if max(annees) != min(annees) else "") + f" (colonne « {colonne_date} »)")
        if sans_date:
            limites.append(f"{sans_date} lignes sur {total} sans date")
    else:
        limites.append("aucune colonne de date lisible : période non vérifiable")

    demandees = []
    if fiche["debut"] or fiche["fin"]:
        debut = fiche["debut"] or min(annees, default=fiche["fin"])
        fin = fiche["fin"] or max(max(annees, default=debut), debut)
        demandees = list(range(debut, min(fin, debut + 50) + 1))
        if annees:
            manquantes = [str(a) for a in demandees if a not in annees]
            if manquantes:
                limites.append("aucune ligne pour " + ", ".join(manquantes))
    zones = {zone: lignes_avec_le_mot(tableau, zone) for zone in fiche["zones"]}
    for zone, nombre in zones.items():
        couverture.append(f"« {zone} » écrit dans {nombre} lignes")

    for colonne in dict.fromkeys(jeu["colonnes"].values()):
        vides = int(tableau[colonne].isna().sum())
        if vides:
            limites.append(f"« {colonne} » vide sur {vides} lignes sur {total}")
        if not pd.api.types.is_numeric_dtype(tableau[colonne]) and not pd.api.types.is_datetime64_any_dtype(tableau[colonne]):
            limites.append(f"« {colonne} » est du texte : comptage possible, pas de somme ni de moyenne")

    return {"dataset_id": entree["dataset_id"], "nom": entree["nom"], "source": entree["source"], "pertinence": jeu["pertinence"],
            "repond_a": [f"{indicateur} : colonne « {colonne} »" for indicateur, colonne in jeu["colonnes"].items()],
            "couverture": couverture, "limites": limites, "fiabilite": fiabilite(fiche_dataset, entree["colonnes"]),
            "annees": sorted(a for a in demandees if a in annees), "zones": [z for z, n in zones.items() if n]}


def construire_plan(sujet):
    # vient de l'extérieur : le sujet écrit par le journaliste
    # détermine ici : le plan de données
    try:
        sujet = controle_question(sujet)
    except ValueError as e:
        return {"code": "question_refusee", "message": str(e)}
    catalogue = recuperer_catalogue()
    if catalogue["code"] != "succes":
        return catalogue
    fiches = lire_fiches()
    visibles = [e for e in catalogue["catalogue"] if not fiches.get(e["dataset_id"], {}).get("retire")]
    # avec beaucoup de datasets, on en montre au LLM deux fois plus que pour une question
    if len(visibles) > 2 * DATASETS_PRESELECTIONNES:
        classement, _ = classer_les_datasets(sujet, visibles, fiches, 2 * DATASETS_PRESELECTIONNES)
        gardes = {i for i, _ in classement}
        visibles = [e for e in visibles if e["dataset_id"] in gardes] or visibles[:2 * DATASETS_PRESELECTIONNES]

    fiche, avertissement = lire_le_sujet(sujet, visibles)
    if fiche is None: # sans le LLM : les datasets les plus proches, avec ce que le programme sait compter seul
        classement, _ = classer_les_datasets(sujet, visibles, fiches, DATASETS_PRESELECTIONNES)
        fiche = {"indicateurs": [], "debut": None, "fin": None, "zones": [], "question": None,
                 "jeux": [{"dataset_id": i, "pertinence": "à vérifier", "colonnes": {}} for i, _ in classement]}

    entrees = {e["dataset_id"]: e for e in visibles}
    jeux = []
    for jeu in fiche["jeux"]:
        try:
            jeux.append(examiner(entrees[jeu["dataset_id"]], jeu, fiche, fiches.get(jeu["dataset_id"], fiche_en_dictionnaire(None))))
        except OSError as e:
            logging.warning(f"plan : dataset {jeu['dataset_id']} illisible : {e}")

    # choix métier : d'abord le plus d'indicateurs couverts, puis la pertinence, puis les années couvertes
    jeux.sort(key=lambda j: (-len(j["repond_a"]), j["pertinence"] != "forte", -len(j["annees"])))

    lacunes = []
    if avertissement is None:
        suivis = {r.split(" : colonne ")[0] for j in jeux for r in j["repond_a"]}
        lacunes += [f"aucun dataset ne donne : {i}" for i in fiche["indicateurs"] if i not in suivis]
        if not jeux:
            lacunes.append("aucun dataset du dépôt ne correspond à ce sujet")
        for zone in fiche["zones"]:
            if jeux and not any(zone in j["zones"] for j in jeux):
                lacunes.append(f"aucune ligne ne mentionne « {zone} »")
        if fiche["debut"] and jeux:
            couvertes = {a for j in jeux for a in j["annees"]}
            absentes = [str(a) for a in range(fiche["debut"], (fiche["fin"] or max(couvertes, default=fiche["debut"])) + 1) if a not in couvertes]
            if absentes:
                lacunes.append("aucune donnée pour " + ", ".join(absentes[:20]))
    for jeu in jeux:
        del jeu["annees"], jeu["zones"]
    return {"code": "succes", "sujet": sujet, "jeux": jeux, "lacunes": lacunes, "question": fiche["question"], "avertissement": avertissement}
