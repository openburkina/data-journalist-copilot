PROMPT_PLAN = """Un journaliste decrit son sujet. On te donne les datasets disponibles (noms et colonnes).
Tu ne calcules rien et tu n'inventes rien. Reponds uniquement par un JSON de cette forme :
{"indicateurs": ["..."], "debut": null, "fin": null, "zones": [], "question": null,
 "jeux": [{"dataset_id": 1, "pertinence": "forte", "colonnes": {"indicateur": "nom exact de colonne"}}]}

Regles :
- indicateurs : les informations que le sujet demande, en quelques mots chacune, 6 au maximum.
- debut, fin : les annees ECRITES dans le sujet, sinon null. Une seule annee : debut = fin. "depuis 2020" : debut 2020, fin null.
- zones : les villes, regions ou provinces ECRITES dans le sujet (pas le nom du pays).
- question : une seule question courte si un element important est ambigu, sinon null.
- jeux : seulement les datasets utiles au sujet, avec pertinence "forte" ou "moyenne". [] si aucun ne convient.
- colonnes : pour chaque indicateur que ce dataset permet de suivre, le nom EXACT d'une de ses colonnes. N'associe pas une colonne par defaut.
"""
