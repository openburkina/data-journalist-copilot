# vérifier la fiche du sujet écrite par le LLM : la forme avec pydantic, puis le sens avec le catalogue
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError

from app.noms import sans_accents
from app.validation.controle_spec import lire_erreurs_pydantic


class JeuPropose(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: StrictInt
    pertinence: Literal["forte", "moyenne"]
    colonnes: dict[StrictStr, StrictStr] = {}


class FicheSujet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    indicateurs: list[StrictStr] = Field(max_length=6)
    debut: StrictInt | None = None
    fin: StrictInt | None = None
    zones: list[StrictStr] = []
    question: StrictStr | None = None
    jeux: list[JeuPropose] = []


def valider_fiche_sujet(brut, sujet, catalogue):
    # vient de l'extérieur : le dict écrit par le LLM, le sujet du journaliste et les datasets montrés
    # détermine ici : la fiche vérifiée, sinon une ValueError avec toutes les erreurs
    try:
        fiche = FicheSujet.model_validate(brut).model_dump()
    except ValidationError as e:
        raise ValueError(lire_erreurs_pydantic(e)) from e

    erreurs = []
    colonnes = {e["dataset_id"]: e["colonnes"] for e in catalogue}
    # le LLM n'ajoute ni année ni lieu que le journaliste n'a pas écrit
    annees = {int(a) for a in re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", sujet)}
    for nom in ("debut", "fin"):
        if fiche[nom] is not None and fiche[nom] not in annees:
            erreurs.append(f"{nom} : l'année {fiche[nom]} n'est pas écrite dans le sujet, mets null")
    if fiche["debut"] and fiche["fin"] and fiche["debut"] > fiche["fin"]:
        erreurs.append("debut est après fin")
    for zone in fiche["zones"]:
        if not zone.strip() or sans_accents(zone) not in sans_accents(sujet):
            erreurs.append(f"la zone « {zone} » n'est pas écrite dans le sujet")

    vus = set()
    for jeu in fiche["jeux"]:
        numero = jeu["dataset_id"]
        if numero not in colonnes or numero in vus:
            erreurs.append(f"dataset_id {numero} inconnu ou répété, possibles : {list(colonnes)}")
            continue
        vus.add(numero)
        for indicateur, colonne in jeu["colonnes"].items():
            if indicateur not in fiche["indicateurs"]:
                erreurs.append(f"« {indicateur} » n'est pas dans indicateurs")
            if colonne not in colonnes[numero]:
                erreurs.append(f"la colonne « {colonne} » n'existe pas dans le dataset {numero} : {list(colonnes[numero])}")
    if erreurs:
        raise ValueError(" ; ".join(erreurs))
    return fiche
