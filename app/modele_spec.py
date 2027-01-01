# decrit la spec d'analyse : tout ce que le LLM a le droit de demander. Le prompt, la validation et plus tard le calculateur partent de ce fichier
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

# les familles d'analyses (le champ intent). Ce sont celles du doc d'architecture que le calculateur saura faire :
#   aggregate : un chiffre, ou un chiffre par groupe (nombre, somme, moyenne, min, max)
#   rank      : un classement : le meme calcul par groupe, trie, avec un limit (ex: le top 5)
#   trend     : une evolution dans le temps : le meme calcul par periode (annee, trimestre, mois)
#   compare   : deux periodes face a face, au total ou par groupe (ex: qui a le plus progresse entre 2020 et 2025). Couvre aussi rank_change
#   describe  : un apercu du contenu : les colonnes, leurs annees, leurs valeurs les plus frequentes
#   distribution : la part de chaque groupe dans le total, en pourcentage (nombre de lignes ou somme)
#   outlier_detection : les lignes dont la valeur d'une colonne numerique sort du lot


class FiltreSpec(BaseModel): # une condition pour ne garder que certaines lignes : une colonne, un operateur, une valeur
    model_config = ConfigDict(extra="forbid") # un champ en trop est refuse (ex: "valeur" au lieu de "value")
    column: StrictStr # Strict = aucune conversion : "5" reste un texte, il ne devient pas le nombre 5
    operator: Literal["=", "!=", ">", ">=", "<", "<=", "contains"] # Literal = seulement une de ces valeurs
    value: Any # son bon type depend de la colonne (texte, nombre ou date), on le verifie dans le filtre metier


class ComparaisonSpec(BaseModel): # les deux periodes a comparer, ex: 2020 puis 2025
    model_config = ConfigDict(extra="forbid")
    date_column: StrictStr # la colonne de date qui place chaque ligne dans une periode
    start: StrictStr # la periode d'avant : "2020", "2020 T1" ou "2020-03" selon period
    end: StrictStr # la periode d'apres, ecrite pareil
    measure: Literal["difference", "percentage"] = "difference" # difference = apres moins avant ; percentage = la meme chose en % d'avant


class AnalysisSpec(BaseModel): # la spec complete. Les champs sans "= ..." sont obligatoires, les autres ont une valeur par defaut
    model_config = ConfigDict(extra="forbid")
    intent: Literal["aggregate", "rank", "trend", "compare", "describe", "distribution", "outlier_detection"]
    dataset_id: StrictInt # le dataset choisi : doit etre un dataset_id du catalogue (verifie dans le filtre metier)
    aggregation: Literal["count", "distinct", "sum", "mean", "min", "max"]
    metric: StrictStr | None = None # la colonne sur laquelle on calcule. None = on compte les lignes (seulement avec count)
    group_by: list[StrictStr] = [] # les colonnes de regroupement. Liste vide = un seul resultat pour tout le dataset
    filters: list[FiltreSpec] = [] # liste vide = on garde toutes les lignes
    period: Literal["annee", "trimestre", "mois"] | None = None # seulement avec trend et compare
    order: Literal["asc", "desc"] | None = None # desc = du plus grand au plus petit. Obligatoire avec rank, et avec compare par groupe
    compare: ComparaisonSpec | None = None # seulement avec compare
    # la partie de la question a laquelle la spec ne repond pas. Une liste fermee : le LLM choisit, il n'ecrit aucun texte affiche
    non_traite: list[Literal["cause", "prevision", "jugement", "autre_analyse"]] = []
    limit: StrictInt | None = Field(default=None, ge=1) # None = pas de limite (on ne coupe jamais les resultats en silence), sinon un entier >= 1


# pandas a beaucoup de types de colonnes (int64, float64, str, object, datetime64[ns]...). La spec n'en garde que 3 : numerique, date, texte
def type_de_colonne(type_pandas):
    # vient de l'exterieur : le type pandas d'une colonne, tel qu'il est enregistre dans le depot (ex: "int64")
    # determine ici : "numerique", "date" ou "texte"
    type_pandas = type_pandas.lower()
    if type_pandas.startswith(("int", "uint", "float")): # startswith accepte plusieurs debuts a la fois
        return "numerique"
    if type_pandas.startswith("datetime"):
        return "date"
    return "texte" # object, str... tout le reste est traite comme du texte


# les operateurs permis pour chaque type de colonne ("contains" = le texte contient le mot, la casse est ignoree)
# si tu ajoutes un operateur dans FiltreSpec, ajoute-le ici aussi
OPERATEURS_PAR_TYPE = {
    "texte": ["=", "!=", "contains"],
    "numerique": ["=", "!=", ">", ">=", "<", "<="],
    "date": ["=", "!=", ">", ">=", "<", "<="],
}

# les types de colonnes sur lesquels chaque aggregation a du sens (on ne fait pas la somme d'un texte)
# si tu ajoutes une aggregation dans AnalysisSpec, ajoute-la ici aussi
TYPES_PAR_AGGREGATION = {
    "count": ["texte", "numerique", "date"], # on peut compter n'importe quelle colonne
    "distinct": ["texte", "numerique", "date"], # le nombre de valeurs differentes
    "sum": ["numerique"],
    "mean": ["numerique"],
    "min": ["numerique", "date"],
    "max": ["numerique", "date"],
}
