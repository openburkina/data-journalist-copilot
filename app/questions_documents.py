# répondre à une question à partir des PDF du dépôt (RAG : retrouver des passages, puis les donner au LLM)
# question -> recherche des passages proches -> LLM -> vérification des citations -> réponse avec ses sources
import logging
import re

import requests

from app.bdd.connexion import fabrique_session, moteur
from app.bdd.models import Base, Chunk, DecoupageMarche, Document, FichierBrut, PassageMarche, Source
from app.config import EXTRAITS_PAR_QUESTION
from app.documents.marches import decouper_par_marche
from app.llm.appel_llm import envoyer_au_llm
from app.llm.prompt_documents import PROMPT_DOCUMENTS
from app.proposition import isoler_json
from app.recherche.index import classer
from app.tableaux_documents import chercher_pdf
from app.validation.controle_question import controle_question
from app.validation.controle_reponse_documents import valider_reponse_documents
from app.validation.controle_spec import valider_format_spec, valider_refus


def preparer_marches(document_id):
    # vient de l'extérieur : document_id
    # détermine ici : le nombre de marchés du document ; le découpage est fait une seule fois, à la première question
    with fabrique_session() as session:
        fait = session.get(DecoupageMarche, document_id)
        if fait is not None:
            return fait.nombre_marches
        chunks = [(c.page, c.texte) for c in session.query(Chunk).filter_by(document_id=document_id).order_by(Chunk.numero)]
    try:
        pdf = chercher_pdf(document_id)
        if pdf["code"] != "succes":
            return 0
        passages = decouper_par_marche(pdf["chemin"], chunks)
    except Exception: # la question doit quand même recevoir une réponse, avec les chunks ordinaires
        logging.exception(f"découpage par marché impossible pour le document {document_id}")
        return 0
    nombre = len({p["rang"] for p in passages if p["rang"]})
    with fabrique_session() as session:
        session.add(DecoupageMarche(document_id=document_id, nombre_marches=nombre))
        session.add_all(PassageMarche(document_id=document_id, **p) for p in passages)
        session.commit()
    return nombre


def lire_passages(document_id=None):
    # vient de l'extérieur : document_id (None = tous les documents)
    # détermine ici : {numéro du passage : son texte et sa provenance}, et le nombre de marchés reconnus
    Base.metadata.create_all(moteur, tables=[Document.__table__, Chunk.__table__, DecoupageMarche.__table__, PassageMarche.__table__])
    passages, total = {}, 0
    with fabrique_session() as session:
        requete = (session.query(Document, FichierBrut, Source)
                   .join(FichierBrut, Document.fichier_brut_id == FichierBrut.id)
                   .join(Source, FichierBrut.source_id == Source.id))
        if document_id is not None:
            requete = requete.filter(Document.id == document_id)
        documents = requete.order_by(Document.id).all()
    for document, fichier, source in documents:
        commun = {"document_id": document.id, "titre": document.titre, "source": source.nom,
                  "fichier": fichier.nom_fichier, "empreinte": fichier.empreinte}
        nombre = preparer_marches(document.id)
        total += nombre
        with fabrique_session() as session:
            if nombre:
                for p in session.query(PassageMarche).filter_by(document_id=document.id).order_by(PassageMarche.id):
                    # numéro négatif : pour ne pas se confondre avec un chunk dans la table des vecteurs
                    passages[-p.id] = {**commun, "page": p.page, "texte": p.texte, "rang": p.rang, "numero": p.numero,
                                       "marche": p.marche or "marché non identifié, vérifiez la page"}
            else:
                for chunk in session.query(Chunk).filter_by(document_id=document.id).order_by(Chunk.id):
                    passages[chunk.id] = {**commun, "page": chunk.page, "texte": chunk.texte}
    return passages, total


def marches_demandes(question, passages):
    # vient de l'extérieur : la question et les passages
    # détermine ici : seulement les passages du marché dont la question écrit le numéro ; sinon tous
    def serre(texte):
        return re.sub(r"\s+", "", texte).casefold()
    ecrite = serre(question)
    choisis = {}
    for i, p in passages.items():
        numero = serre(re.sub(r"^\s*N\s?°", "", p.get("numero") or ""))
        # le numéro entier : "2026-01" ne doit pas être trouvé dans "2026-012"
        if len(numero) >= 4 and re.search(rf"(?<![0-9]){re.escape(numero)}(?![\w/-])", ecrite):
            choisis[i] = p
    return choisis or passages


def nommer_les_marches(reponse, extraits):
    # détermine ici : la réponse, avec après chaque renvoi [n] le marché dont vient l'extrait (écrit par le programme, pas par le LLM)
    def nom(renvoi):
        marche = extraits[int(renvoi.group(1)) - 1].get("marche")
        return f"{renvoi.group(0)} (marché : {marche})" if marche else renvoi.group(0)
    return re.sub(r"\[(\d+)\]", nom, reponse)


def ecrire_extraits(extraits):
    # détermine ici : le texte envoyé au LLM, chaque extrait avec son numéro, son document, sa page et son marché
    return "\n\n".join(f"EXTRAIT {n} ({e['titre']}, page {e['page']}{', marché : ' + e['marche'] if e.get('marche') else ''}) :\n{e['texte']}"
                       for n, e in enumerate(extraits, start=1))


def repondre_sur_documents(question, document_id=None):
    # vient de l'extérieur : la question et, si on veut, un seul document
    # détermine ici : une réponse vérifiée avec ses citations, ou un message ; dans les deux cas les passages les plus proches

    # 1. LA QUESTION
    try:
        question = controle_question(question)
    except ValueError as e:
        return {"code": "question_refusee", "message": str(e)}

    # 2. LA RECHERCHE des passages proches
    passages, total_marches = lire_passages(document_id)
    if not passages:
        return {"code": "clarification", "message": "aucun document déposé"}
    # le titre du document est ajouté au texte : un passage seul ne dit pas toujours de quoi il parle
    passages = marches_demandes(question, passages)
    textes = {i: f"{p['titre']}. {p.get('marche', '')}. {p['texte']}" for i, p in passages.items()}
    classement, methode = classer("chunk", textes, question, EXTRAITS_PAR_QUESTION)
    if not classement:
        return {"code": "clarification", "message": "aucun passage ne parle de cela", "methode": methode, "passages": []}
    extraits = [passages[i] for i, _ in classement]
    proches = [{c: e[c] for c in ("document_id", "titre", "source", "page", "texte", "marche") if c in e} for e in extraits]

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
                                  **{c: extrait[c] for c in ("document_id", "titre", "source", "page", "fichier", "empreinte", "marche") if c in extrait}})
            texte_reponse = nommer_les_marches(reponse["reponse"], extraits)
            repondus = {(e["document_id"], e["rang"]) for e in (extraits[c["extrait"] - 1] for c in reponse["citations"]) if e.get("rang")}
            if total_marches > len(repondus) and any(extraits[c["extrait"] - 1].get("marche") for c in reponse["citations"]):
                texte_reponse += f"\n\nAttention : {total_marches} marchés ont été repérés ; cette réponse ne vaut que pour ceux qui sont nommés."
            return {"code": "succes", "reponse": texte_reponse, "citations": citations, "methode": methode, "passages": proches}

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
