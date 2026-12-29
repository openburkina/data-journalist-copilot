# répondre à une question à partir des PDF du dépôt (RAG : retrouver des passages, puis les donner au LLM)
# question -> recherche des passages proches -> LLM -> vérification des citations -> réponse avec ses sources
import logging

import requests

from app.bdd.connexion import fabrique_session, moteur
from app.bdd.models import Base, Chunk, Document, FichierBrut, Source
from app.config import EXTRAITS_PAR_QUESTION
from app.llm.appel_llm import envoyer_au_llm
from app.llm.prompt_documents import PROMPT_DOCUMENTS
from app.proposition import isoler_json
from app.recherche.index import classer
from app.validation.controle_question import controle_question
from app.validation.controle_reponse_documents import valider_reponse_documents
from app.validation.controle_spec import valider_format_spec, valider_refus


def lire_passages(document_id=None):
    # vient de l'extérieur : document_id (None = tous les documents)
    # détermine ici : {numéro du chunk : son texte et sa provenance}
    Base.metadata.create_all(moteur, tables=[Document.__table__, Chunk.__table__])
    passages = {}
    with fabrique_session() as session:
        requete = (session.query(Chunk, Document, FichierBrut, Source)
                   .join(Document, Chunk.document_id == Document.id)
                   .join(FichierBrut, Document.fichier_brut_id == FichierBrut.id)
                   .join(Source, FichierBrut.source_id == Source.id))
        if document_id is not None:
            requete = requete.filter(Document.id == document_id)
        for chunk, document, fichier, source in requete.order_by(Chunk.id).all():
            passages[chunk.id] = {"document_id": document.id, "titre": document.titre, "source": source.nom,
                                  "page": chunk.page, "texte": chunk.texte, "fichier": fichier.nom_fichier,
                                  "empreinte": fichier.empreinte}
    return passages


def ecrire_extraits(extraits):
    # détermine ici : le texte envoyé au LLM, chaque extrait avec son numéro, son document et sa page
    return "\n\n".join(f"EXTRAIT {n} ({e['titre']}, page {e['page']}) :\n{e['texte']}" for n, e in enumerate(extraits, start=1))


def repondre_sur_documents(question, document_id=None):
    # vient de l'extérieur : la question et, si on veut, un seul document
    # détermine ici : une réponse vérifiée avec ses citations, ou un message ; dans les deux cas les passages les plus proches

    # 1. LA QUESTION
    try:
        question = controle_question(question)
    except ValueError as e:
        return {"code": "question_refusee", "message": str(e)}

    # 2. LA RECHERCHE des passages proches
    passages = lire_passages(document_id)
    if not passages:
        return {"code": "clarification", "message": "aucun document déposé"}
    # le titre du document est ajouté au texte : un passage seul ne dit pas toujours de quoi il parle
    textes = {i: f"{p['titre']}. {p['texte']}" for i, p in passages.items()}
    classement, methode = classer("chunk", textes, question, EXTRAITS_PAR_QUESTION)
    if not classement:
        return {"code": "clarification", "message": "aucun passage ne parle de cela", "methode": methode, "passages": []}
    extraits = [passages[i] for i, _ in classement]
    proches = [{c: e[c] for c in ("document_id", "titre", "source", "page", "texte")} for e in extraits]

    def sans_reponse(code, message): # même sans réponse, le journaliste peut lire les passages trouvés
        return {"code": code, "message": message, "methode": methode, "passages": proches}

    # 3. LE LLM, puis 4. LA VÉRIFICATION ; choix métier : 3 essais au maximum
    texte = f"{ecrire_extraits(extraits)}\n\nQuestion : {question}"
    erreur = None
    for _ in range(3):
        try:
            message = texte if erreur is None else f"{texte}\n\nTa réponse précédente a été rejetée : {erreur}"
            brut = envoyer_au_llm(PROMPT_DOCUMENTS, message, max_tokens=2000)
            if not brut:
                continue
            ecrit = valider_format_spec(isoler_json(brut))
            raison = valider_refus(ecrit)
            if raison is not None:
                return sans_reponse("clarification", raison[:300])
            reponse = valider_reponse_documents(ecrit, extraits)

            # LES SOURCES viennent de la base, jamais du texte du LLM
            citations = []
            for citation in reponse["citations"]:
                extrait = extraits[citation["extrait"] - 1]
                citations.append({"numero": citation["extrait"], "passage": citation["passage"],
                                  **{c: extrait[c] for c in ("document_id", "titre", "source", "page", "fichier", "empreinte")}})
            return {"code": "succes", "reponse": reponse["reponse"], "citations": citations, "methode": methode, "passages": proches}

        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 429:
                return sans_reponse("quotas_requetes_atteint", "trop de demandes en ce moment, réessayez dans quelques minutes")
            logging.warning(f"documents, erreur HTTP : {e}")
            if e.response.status_code < 500:
                return sans_reponse("indisponible", "le modèle est indisponible")
        except (requests.exceptions.RequestException, KeyError, IndexError, TypeError) as e:
            logging.warning(f"documents, LLM injoignable ou réponse inattendue : {e}")
        except ValueError as e: # réponse illisible ou citation fausse : on le dit au LLM
            erreur = str(e)
            logging.warning(f"documents, réponse rejetée : {erreur}")

    if erreur is not None:
        return sans_reponse("clarification", "aucune réponse prouvée par les documents")
    return sans_reponse("indisponible", "le modèle ne répond pas, réessayez plus tard")
