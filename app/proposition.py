#sert a transformer une phrase du journaliste en liste d'operations, sans rien executer
import json
import logging

import pandas as pd
import requests

from app.bdd.depot import recuperer_catalogue
from app.constructeur import decrire_operation
from app.llm.appel_llm import envoyer_au_llm
from app.llm.prompt_transformation import PROMPT_TRANSFORMATION
from app.modele_transformation import TransformationSpec
from app.noms import sans_accents
from app.sauvegarde import derniere_version, executer, lire_tableau
from app.validation.controle_question import controle_question
from app.validation.controle_spec import valider_format_spec, valider_refus
from app.validation.controle_transformation import chercher_dataset, valider_metier_transformation

# choix métier : 3 exemples de cases par colonne, 60 caractères au maximum
NOMBRE_EXEMPLES = 3
LONGUEUR_EXEMPLE = 60


def exemples_par_colonne(tableau):
    # vient de l'extérieur : le tableau du dataset à transformer
    # détermine ici : quelques cases de chaque colonne, pour que le LLM voie comment elles sont écrites

    # EXEMPLES ENVOYÉS AU LLM (ex : sans eux, il ne peut pas savoir qu'une case contient "2 mois")
    exemples = {}
    for colonne in tableau.columns:
        # choix métier : la colonne des contacts (téléphones, personnes) n'est jamais envoyée au LLM
        if "contact" in str(colonne).casefold():
            continue
        valeurs = list(dict.fromkeys(str(v) for v in tableau[colonne].dropna())) # dict.fromkeys : enlève les doublons, garde l'ordre
        # les cases avec des lettres d'abord : "2 mois" en apprend plus que "30"
        valeurs.sort(key=lambda v: not any(c.isalpha() for c in v))
        exemples[colonne] = [v[:LONGUEUR_EXEMPLE] for v in valeurs[:NOMBRE_EXEMPLES]]
    return exemples


def isoler_json(texte):
    # vient de l'extérieur : texte (la réponse du LLM)
    # détermine ici : seulement la partie entre la première "{" et la dernière "}"

    # RÉPONSE ENTOURÉE (ex : "Voici la liste : ```json {...} ```" ----> "{...}")
    # les modèles gratuits ajoutent souvent une phrase ou des balises autour du JSON
    debut, fin = texte.find("{"), texte.rfind("}") # find : première position, rfind : dernière ; -1 si absent
    return texte[debut:fin + 1] if 0 <= debut < fin else texte


def mots_inventes(operations, phrase):
    # vient de l'extérieur : les opérations proposées par le LLM et la phrase du journaliste
    # détermine ici : les mots que le LLM veut écrire dans les données et que le journaliste n'a pas écrits

    # LE LLM N'INVENTE PAS DE DONNÉES (ex : "remplace H par Homme" : "Homme" vient bien du journaliste)
    # choix métier : dans un remplacement de codes, chaque nouveau mot doit être dans la phrase
    simple = sans_accents(phrase) # sans accents ni majuscules
    return [sens for o in operations if o["operation"] == "map_codes"
            for sens in o["mapping"].values() if sans_accents(sens) not in simple]


def compter_les_lignes(demande):
    # vient de l'extérieur : la demande vérifiée
    # détermine ici : {"lignes_avant", "lignes_apres"} si des lignes vont être retirées, sinon {}
    if not any(o["operation"] in ("filter", "dedupe") for o in demande["transformations"]):
        return {}
    try:
        execution = executer(demande) # le calcul est fait pour voir, rien n'est enregistré
    except Exception: # le décompte est une aide : s'il échoue, on montre quand même les étapes
        logging.exception("erreur pendant le décompte des lignes")
        return {}
    if execution["code"] != "succes":
        return {}
    return {"lignes_avant": execution["lignes_avant"], "lignes_apres": len(execution["tableau"])}


def proposer_transformations(dataset_id, phrase):
    # vient de l'extérieur : dataset_id (le dataset choisi par le journaliste) et phrase (ce qu'il veut)
    # détermine ici : une Transformation Spec vérifiée et ses phrases, ou un refus, ou une erreur. Rien n'est exécuté

    try:
        phrase = controle_question(phrase)
    except ValueError as e:
        return {"code": "question_refusee", "message": str(e)}

    catalogue = recuperer_catalogue()
    if catalogue["code"] != "succes":
        return catalogue
    catalogue = catalogue["catalogue"]
    dataset = chercher_dataset(catalogue, dataset_id)
    if dataset is None:
        return {"code": "clarification", "message": "ce dataset n'existe pas"}

    try:
        tableau = lire_tableau(derniere_version(dataset_id))
    except OSError as e:
        logging.error(f"proposition : {e}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}

    contexte = {
        "dataset_a_transformer": {**dataset, "exemples": exemples_par_colonne(tableau)}, # ** : recopie les clés du dataset
        "autres_datasets": [d for d in catalogue if d["dataset_id"] != dataset_id],
    }
    texte = f"{json.dumps(contexte, ensure_ascii=False)}\n\nDemande : {phrase}"

    erreur = None
    fautes = 0
    # choix métier : 3 essais au maximum auprès du LLM, comme pour les questions
    for _ in range(3):
        try:
            message = texte if erreur is None else f"{texte}\n\nTa réponse précédente a été rejetée : {erreur}"
            # choix métier : 2000 tokens, certains modèles gratuits en dépensent beaucoup avant de répondre
            brut = envoyer_au_llm(PROMPT_TRANSFORMATION, message, max_tokens=2000)
            if not brut: # None ou texte vide : le modèle n'a rien répondu, on réessaie
                logging.warning("proposition : réponse vide du LLM")
                continue
            reponse = valider_format_spec(isoler_json(brut))

            raison = valider_refus(reponse)
            if raison is not None:
                return {"code": "clarification", "message": raison[:300]}

            if set(reponse) != {"transformations"}:
                raise ValueError('le JSON doit contenir uniquement le champ "transformations"')
            # choix métier : le LLM ne choisit jamais quels noms sont la même entreprise, cela se fait avec "Harmoniser les noms"
            if any(isinstance(o, dict) and o.get("operation") == "harmonize_entities" for o in reponse["transformations"]):
                return {"code": "clarification", "message": "pour regrouper des noms écrits différemment, utilisez « Harmoniser les noms »"}
            # choix métier : le dataset est celui choisi par le journaliste, pas par le LLM
            demande = TransformationSpec(dataset_id=dataset_id, transformations=reponse["transformations"]).model_dump()
            valider_metier_transformation(demande, catalogue)
            if mots_inventes(demande["transformations"], phrase):
                return {"code": "clarification", "message": "écrivez la correspondance dans votre demande, ex : remplace H par Homme et F par Femme"}
            return {"code": "succes", "demande": demande, "etapes": [decrire_operation(o) for o in demande["transformations"]],
                    **compter_les_lignes(demande)} # ** : ajoute les deux clés s'il y en a

        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 429:
                return {"code": "quotas_requetes_atteint", "message": "trop de demandes en ce moment, réessayez dans quelques minutes"}
            logging.warning(f"proposition, erreur HTTP : {e}")
            if e.response.status_code < 500: # clé ou requête : inutile de réessayer
                return {"code": "indisponible", "message": "service momentanément indisponible"}
        except (requests.exceptions.RequestException, KeyError, IndexError, TypeError) as e:
            logging.warning(f"proposition, LLM injoignable ou réponse inattendue : {e}")
        except ValueError as e: # JSON illisible, champ refusé ou colonne inconnue : on le dit au LLM
            erreur = str(e)
            fautes += 1
            logging.warning(f"proposition rejetée : {erreur}")

    if fautes >= 2:
        return {"code": "clarification", "message": "reformulez votre demande"}
    return {"code": "indisponible", "message": "réessayez plus tard"}
