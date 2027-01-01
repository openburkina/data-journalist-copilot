# vérifier l'échange précédent d'une discussion, renvoyé par l'écran avec la nouvelle question
import logging

from app.validation.controle_question import controle_question
from app.validation.controle_spec import valider_schema_spec, valider_metier_spec


def verifier_precedent(precedent, catalogue):
    # vient de l'extérieur : precedent ({"question": ..., "spec": ...}, gardé par le navigateur, donc modifiable) et catalogue
    # détermine ici : l'échange vérifié, ou None si on ne peut pas s'y fier
    if not isinstance(precedent, dict):
        return None

    # choix métier : un échange précédent invalide est ignoré, la nouvelle question est traitée quand même
    try:
        question = controle_question(precedent.get("question"))  # la même vérification qu'une question neuve
        spec = precedent.get("spec")
        if spec is not None:  # None : la question précédente avait été refusée, on ne garde que son texte
            spec = valider_metier_spec(valider_schema_spec(spec), catalogue)
    except ValueError as e:
        logging.warning(f"échange précédent ignoré : {e}")
        return None

    return {"question": question, "spec": spec}
