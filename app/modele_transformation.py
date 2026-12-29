# decrit la Transformation Spec : tout ce qu'on a le droit de demander pour modifier un dataset
# la validation et l'execution partiront de ce fichier
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StrictStr, StringConstraints

# un titre de colonne : un texte, sans espaces au debut ni a la fin, de 1 a 120 caracteres
TitreDeColonne = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=120)]


def colonne_signalee(colonne):
    # vient de l'exterieur : le titre d'une colonne
    # determine ici : le titre de la colonne ajoutee par flag_outliers
    return f"{colonne} (inhabituelle)"


class CastSpec(BaseModel): # changer le type d'une colonne
    model_config = ConfigDict(extra="forbid") # un champ en trop est refuse
    operation: Literal["cast"]
    column: StrictStr
    to: Literal["numerique", "date", "texte"] # les memes mots que type_de_colonne


class ConvertUnitSpec(BaseModel): # changer l'unite, ex: des mois vers des jours
    model_config = ConfigDict(extra="forbid")
    operation: Literal["convert_unit"]
    column: StrictStr
    from_unit: StrictStr # le mot cherche dans les cellules, ex: "mois"
    to_unit: StrictStr # l'unite obtenue, ex: "jours", notee dans la trace
    factor: StrictFloat = Field(gt=0) # combien de to_unit vaut 1 from_unit


class SplitSpec(BaseModel): # separer une colonne en deux, ex: "montant minimum--montant maximum"
    model_config = ConfigDict(extra="forbid")
    operation: Literal["split"]
    column: StrictStr
    separator: StrictStr = Field(min_length=1) # ce qui est entre les deux valeurs, ex: "--"
    into: list[StrictStr] = Field(min_length=2, max_length=2) # les noms des deux nouvelles colonnes, exactement deux
    single_value: Literal["empty", "both"] = "empty" # une case avec une seule valeur : vide, ou recopiée dans les deux colonnes


class HandleMissingSpec(BaseModel): # traiter les cases vides d'une colonne
    model_config = ConfigDict(extra="forbid")
    operation: Literal["handle_missing"]
    column: StrictStr
    method: Literal["fill_merged"] # recopier la valeur dans les cellules fusionnees du fichier Excel


class JoinSpec(BaseModel): # ajouter a chaque ligne les colonnes d'un autre dataset, grace a une valeur commune
    model_config = ConfigDict(extra="forbid")
    operation: Literal["join"]
    column: StrictStr # la colonne commune dans le dataset modifie, ex: "Numéro du marché"
    other_dataset_id: StrictInt # le dataset qu'on vient ajouter
    other_column: StrictStr # la colonne commune dans cet autre dataset, son nom peut etre different


class HarmonizeSpec(BaseModel): # ramener les écritures d'un même nom à une seule, ex : "G.P.S SARL" ----> "GPS SARL"
    model_config = ConfigDict(extra="forbid")
    operation: Literal["harmonize_entities"]
    column: StrictStr
    mapping: dict[StrictStr, StrictStr] = Field(min_length=1) # écriture trouvée -> nom retenu, validé par le journaliste


class SelectSpec(BaseModel): # garder seulement certaines colonnes, ex : le lot, le soumissionnaire et le montant
    model_config = ConfigDict(extra="forbid")
    operation: Literal["select"]
    columns: list[StrictStr] = Field(min_length=1) # les colonnes gardees, dans l'ordre voulu


class RenameSpec(BaseModel): # changer le titre d'une colonne
    model_config = ConfigDict(extra="forbid")
    operation: Literal["rename"]
    column: StrictStr
    new_name: TitreDeColonne


class FilterSpec(BaseModel): # garder seulement les lignes qui respectent une condition
    model_config = ConfigDict(extra="forbid")
    operation: Literal["filter"]
    column: StrictStr
    operator: Literal["=", "!=", ">", ">=", "<", "<=", "contains", "not_empty"] # les memes que pour les questions, plus "not_empty" (la case est remplie)
    value: StrictStr | StrictInt | StrictFloat | None = None # pas de valeur avec "not_empty"


class DedupeSpec(BaseModel): # retirer les lignes en double, on garde la premiere
    model_config = ConfigDict(extra="forbid")
    operation: Literal["dedupe"]
    columns: list[StrictStr] = [] # les colonnes comparees ; liste vide = toutes


class MapCodesSpec(BaseModel): # remplacer des codes par leur sens, ex : "H" ----> "Homme"
    model_config = ConfigDict(extra="forbid")
    operation: Literal["map_codes"]
    column: StrictStr
    mapping: dict[StrictStr, StrictStr] = Field(min_length=1) # code ecrit dans les cases -> ce qu'on ecrit a la place


class FlagOutliersSpec(BaseModel): # ajouter une colonne qui dit quelles valeurs sortent du lot, rien n'est retire
    model_config = ConfigDict(extra="forbid")
    operation: Literal["flag_outliers"]
    column: StrictStr


# Pydantic lit le champ "operation" pour savoir de quelle operation il s'agit
OperationSpec = Annotated[
    CastSpec | ConvertUnitSpec | SplitSpec | HandleMissingSpec | JoinSpec | HarmonizeSpec
    | SelectSpec | RenameSpec | FilterSpec | DedupeSpec | MapCodesSpec | FlagOutliersSpec,
    Field(discriminator="operation")]


class TransformationSpec(BaseModel): # la demande complete
    model_config = ConfigDict(extra="forbid")
    dataset_id: StrictInt
    transformations: list[OperationSpec] = Field(min_length=1) # au moins une, executees dans l'ordre
