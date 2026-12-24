# decrit la Transformation Spec : tout ce qu'on a le droit de demander pour modifier un dataset
# la validation et l'execution partiront de ce fichier
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StrictStr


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


# une operation est un cast, un convert_unit, un split, un handle_missing ou un join. Pydantic lit le champ "operation" pour savoir laquelle
OperationSpec = Annotated[CastSpec | ConvertUnitSpec | SplitSpec | HandleMissingSpec | JoinSpec, Field(discriminator="operation")]


class TransformationSpec(BaseModel): # la demande complete
    model_config = ConfigDict(extra="forbid")
    dataset_id: StrictInt
    transformations: list[OperationSpec] = Field(min_length=1) # au moins une, executees dans l'ordre
