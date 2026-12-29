#sert a appeler le llm
import json
import requests
import logging
from app.llm.prompt_llm  import PROMPT_SYSTEM
from app.config import API_KEY,API_URL,TIMEOUT_SECONDES,MODELE_LLM, MAX_TOKENS_SPEC


def appel_llm(question,catalogue,erreur=None):
    #Ce bloc permet d'ajouter un message d'erreur au content du post s'il y'a Value Error aux essais precedents
    texte_user = f"Catalogue des datasets : {json.dumps(catalogue, ensure_ascii=False)}\n\nQuestion : {question}" # json.dumps ecrit le catalogue en vrai JSON (null, pas None), ensure_ascii=False garde les accents
    if erreur: 
        texte_user+=f"\n\nTa réponse précédente a été rejetée : {erreur}"


    return envoyer_au_llm(PROMPT_SYSTEM, texte_user, MAX_TOKENS_SPEC)  # choix métier : réponse du LLM limitée à 500 tokens (morceaux de mots), une spec est courte


def envoyer_au_llm(prompt_systeme, texte_user, max_tokens):
    # vient de l'exterieur : les consignes, le texte a traiter et la longueur maximale de la reponse
    # determine ici : le texte repondu par le LLM

    # Ce bloc sert a former le corps de la requete post et varie en fonction du llm
    en_tete={
        "Authorization": f"Bearer {API_KEY}",
    }
    corps = {
        "model": MODELE_LLM,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": prompt_systeme},
            {"role": "user", "content": texte_user},
        ],
    }

    # Ce bloc sert a envoyer la question envellopee au LLM et a recuperer la reponse dans r .
    r=requests.post(API_URL,headers=en_tete,json=corps,timeout=TIMEOUT_SECONDES)


    #Ce bloc sert a verifier le code de statut de la reponse . Si y'a erreur , on leve une exception
    r.raise_for_status()  # leve HTTPError si le code est 4xx ou 5xx



    r_dict = r.json()  # convertit l'envellope en dict , l'envellope est toujours au bon format , pour l'instant sinon le serveur peut aussi se tromper
                        #leve un json.JSONDecodeError si la reponse http n'est pas en json

    logging.info(f"modele : {r_dict.get('model')}, fin : {r_dict['choices'][0].get('finish_reason')}")
    # Varie en fonction du llm
    spec_json=r_dict["choices"][0]["message"]["content"] #recup la spec en json qui se trouve dans la 1re valeur du champ content , dans le champ text

    return spec_json
