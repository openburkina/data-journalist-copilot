# verifier la reponse du llm
import json

CHAMPS_AUTORISES={"intent","metric","group_by","limit"}

def valider_format_spec(texte): # verifie que  la spec extraite est bien du json avant de  convertir en dict

    try:
        texte_dict=json.loads(texte) # texte/json->dict
    except (json.JSONDecodeError, TypeError) as e: # TypeError : le LLM a renvoye une reponse vide (None)
        raise ValueError("Réponds uniquement par l’objet JSON, sans texte ni balises autour.") from e

    return texte_dict



def valider_contenu_spec(spec, colonnes=None): #verifie que le dict contient tout les champs et que les valeurs sont du bon type. Si colonnes est donne, verifie aussi que metric et group_by sont de vraies colonnes
    if not isinstance(spec,dict):
        raise ValueError("La spec doit etre un objet  json (dict) ,pas un nombre/ une liste")

    elements_en_trop= set( spec.keys() ) -  CHAMPS_AUTORISES # A-B, soustraction entre deux ensembles renvoi ce qu'il y'a dans A mais pas dans B
    if elements_en_trop:
        raise ValueError(f"ces elements { sorted(elements_en_trop )} ne font pas partie de la spec")

    manquants = CHAMPS_AUTORISES - set(spec) # Tout ce qu'il y'a dans champs autorise et que y'a pas dans la spec est manquant
    if manquants:
        raise ValueError(f"champs manquants : {sorted(manquants)}")

    if spec["group_by"] is not None and type(spec["group_by"]) is not str:
        raise ValueError("spec['group_by'] doit être un string ou null")

    if spec["limit"]  is not None :
        if type( spec["limit"] ) is not int :
            raise ValueError(" spec ['limit'] doit etre un entier >=1 ou null " )

        if  spec["limit"] < 1 :
            raise ValueError("spec['limit'] doit être un entier >= 1")

    if colonnes is not None: # les colonnes du dataset, ex: {"region": "object", "montant": "int64"}
        if type(spec["metric"]) is not str:
            raise ValueError("spec['metric'] doit etre un string")
        if spec["metric"] not in colonnes:
            raise ValueError(f"metric '{spec['metric']}' n'existe pas dans le dataset. Colonnes possibles : {list(colonnes)}")
        if spec["group_by"] is not None and spec["group_by"] not in colonnes:
            raise ValueError(f"group_by '{spec['group_by']}' n'existe pas dans le dataset. Colonnes possibles : {list(colonnes)}")

    return spec







if __name__ == "__main__":
    specs_a_tester = [
        '{"intent": "total", "metric": "montant", "group_by": null, "limit": 5}',     # valide
        '{"intent": "total", "metric": "montant", "group_by": null, "limit": true}',  # limit bool
        '{"intent": "total", "metric": "montant", "group_by": null, "limit": "5"}',   # limit texte
        '{"intent": "total", "metric": "montant", "group_by": null, "limit": 5, "couleur": "bleu"}',  # champ en trop
        '42',                                                                          # pas un objet
        '{"intent": "total", "metric": "montant", "group_by": null, "limit": null}',
        '{"intent": "total", "metric": "montant", "group_by": null, "limit": 0}',  # doit être rejeté
        '{"intent": "total", "metric": "montant", "limit": 5}',  # group_by manquant
    ]
    for texte in specs_a_tester:
        try:
            spec = valider_format_spec(texte)
            valider_contenu_spec(spec)
            print("OK     :", texte,"=",spec)
        except ValueError as e:
            print("REJETÉ :", e)