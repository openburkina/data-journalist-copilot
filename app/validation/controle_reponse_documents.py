# vérifie la réponse du LLM sur des documents, avant de la montrer
# le LLM écrit ; le programme contrôle que ce qui est écrit se trouve vraiment dans les extraits
import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError

from app.validation.controle_spec import lire_erreurs_pydantic

# choix métier : un passage de moins de 10 caractères ne prouve rien
PASSAGE_MINIMUM = 10


class Citation(BaseModel): # la preuve d'une phrase : le numéro d'un extrait et un passage recopié de cet extrait
    model_config = ConfigDict(extra="forbid")
    extrait: StrictInt
    passage: StrictStr


class ReponseDocuments(BaseModel): # ce que le LLM doit écrire
    model_config = ConfigDict(extra="forbid")
    reponse: StrictStr = Field(min_length=1, max_length=2000)
    citations: list[Citation] = Field(min_length=1)


def comparable(texte):
    # vient de l'extérieur : un texte
    # détermine ici : le même, pour comparer sans tenir compte des accents, des majuscules, des apostrophes ni des espaces
    texte = unicodedata.normalize("NFKD", texte.replace("’", "'"))
    texte = "".join(c for c in texte if not unicodedata.combining(c)) # combining : les accents, séparés de leur lettre par NFKD
    return " ".join(texte.casefold().split())


def nombres(texte):
    # vient de l'extérieur : un texte
    # détermine ici : ses nombres, écrits d'une seule façon, ex : "1 500 000" et "1.500.000" ----> "1500000"
    texte = " ".join(unicodedata.normalize("NFKC", texte).split())
    trouves = re.findall(r"\d+(?:[ .]\d{3})*(?:,\d+)?", texte)
    return {re.sub(r"[ .]", "", nombre) for nombre in trouves}


def nombres_montres(extrait):
    # détermine ici : les nombres que le LLM a vus pour cet extrait : ceux du texte et ceux du nom de son marché
    return nombres(extrait["texte"]) | nombres(extrait.get("marche", ""))


def valider_reponse_documents(brut, extraits):
    # vient de l'extérieur : brut (le dict écrit par le LLM) et les extraits qu'on lui a montrés (dans l'ordre, numérotés à partir de 1)
    # détermine ici : la réponse vérifiée, sinon une ValueError avec toutes les erreurs

    # 1. LA FORME
    try:
        resultat = ReponseDocuments.model_validate(brut).model_dump()
    except ValidationError as e:
        raise ValueError(lire_erreurs_pydantic(e)) from e

    erreurs = []
    cites = set()
    # 2. CHAQUE PASSAGE EXISTE, mot pour mot, dans l'extrait annoncé
    for citation in resultat["citations"]:
        numero, passage = citation["extrait"], comparable(citation["passage"]).strip(' ."«»')
        if not 1 <= numero <= len(extraits):
            erreurs.append(f"l'extrait {numero} n'existe pas")
        elif len(passage) < PASSAGE_MINIMUM:
            erreurs.append(f"le passage cité pour l'extrait {numero} est trop court")
        elif passage not in comparable(extraits[numero - 1]["texte"]):
            erreurs.append(f"le passage cité pour l'extrait {numero} ne s'y trouve pas mot pour mot")
        else:
            cites.add(numero)

    # 3. CHAQUE [n] DE LA RÉPONSE a sa citation
    marques = {int(n) for n in re.findall(r"\[(\d+)\]", resultat["reponse"])}
    if not marques:
        erreurs.append("la réponse ne renvoie à aucun extrait : écris son numéro entre crochets")
    elif marques - {c["extrait"] for c in resultat["citations"]}:
        erreurs.append("un numéro entre crochets n'a pas de citation")

    # 4. AUCUN NOMBRE INVENTÉ OU CALCULÉ : chaque nombre de la réponse est écrit dans un extrait cité
    sans_marques = re.sub(r"\[\d+\]", " ", resultat["reponse"])
    connus = set()
    for numero in cites:
        connus |= nombres_montres(extraits[numero - 1])
    inventes = nombres(sans_marques) - connus
    if inventes:
        erreurs.append(f"ces nombres ne sont pas dans les extraits cités : {', '.join(sorted(inventes))}")

    # 5. PHRASE PAR PHRASE : ses nombres viennent de SES extraits, et ses extraits parlent d'un seul marché
    morceaux = re.split(r"((?:\[\d+\][\s,]*)+)", resultat["reponse"]) # [phrase, renvois, phrase, renvois, reste]
    for phrase, renvois in zip(morceaux[::2], morceaux[1::2]):
        les_siens = [extraits[n - 1] for n in (int(x) for x in re.findall(r"\d+", renvois)) if 1 <= n <= len(extraits)]
        ailleurs = nombres(phrase) - set().union(*(nombres_montres(e) for e in les_siens)) - inventes
        if ailleurs:
            erreurs.append(f"ces nombres ne sont pas dans l'extrait cité par leur phrase : {', '.join(sorted(ailleurs))}")
        if len({(e.get("document_id"), e.get("rang")) for e in les_siens if "rang" in e}) > 1:
            erreurs.append("une phrase mélange plusieurs marchés : écris une phrase par marché")
    if nombres(morceaux[-1]) - inventes:
        erreurs.append("chaque nombre doit être suivi du numéro de son extrait entre crochets")

    if erreurs:
        raise ValueError(" ; ".join(erreurs))
    return resultat


if __name__ == "__main__": # les essais, lancés seulement quand on exécute ce fichier
    extraits = [{"texte": "Le marché de fournitures est attribué à SODIBO pour un montant de 1 500 000 F CFA."}]
    passage = "attribué à SODIBO pour un montant de 1 500 000 F CFA"
    essais = {
        "juste": {"reponse": "SODIBO a obtenu le marché pour 1.500.000 F CFA [1].", "citations": [{"extrait": 1, "passage": passage}]},
        "nombre inventé": {"reponse": "Le marché vaut 2 000 000 F CFA [1].", "citations": [{"extrait": 1, "passage": passage}]},
        "passage inventé": {"reponse": "SODIBO a gagné [1].", "citations": [{"extrait": 1, "passage": "SODIBO est la meilleure offre"}]},
        "sans renvoi": {"reponse": "SODIBO a gagné.", "citations": [{"extrait": 1, "passage": passage}]},
    }
    for nom, essai in essais.items():
        try:
            valider_reponse_documents(essai, extraits)
            print(nom, "-> OK")
        except ValueError as e:
            print(nom, "-> REJETÉ :", e)
