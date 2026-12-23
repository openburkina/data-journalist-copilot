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


# une operation est soit un cast, soit un convert_unit. Pydantic lit le champ "operation" pour savoir laquelle
OperationSpec = Annotated[CastSpec | ConvertUnitSpec, Field(discriminator="operation")]


class TransformationSpec(BaseModel): # la demande complete
    model_config = ConfigDict(extra="forbid")
    dataset_id: StrictInt
    transformations: list[OperationSpec] = Field(min_length=1) # au moins une, executees dans l'ordre
