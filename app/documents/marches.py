#sert a couper un Quotidien des marches publics marche par marche : un passage ne melange jamais deux marches, et il sait duquel il parle
# aucun LLM ici. En cas de doute le marche reste "non identifie" : mieux vaut ne rien dire que nommer le mauvais
import re

import pymupdf

from app.config import TAILLE_MAX_CHUNK
from app.documents.cases import lire_cases
from app.documents.decoupage import decouper_page
from app.documents.gabarit_quotidien import LARGEUR_BANDEAU, genre_du_bandeau, lire_marche, pages_de_resultats, presentation_en_deux_colonnes, simple, sur_une_ligne
from app.documents.polices import assembler, lire_lettres, reparer

# choix métier : si les cases contiennent moins de 80 % du texte d'une page, son texte ordinaire est aussi gardé
PART_DANS_LES_CASES = 0.8


def lire_pages(chemin):
    # vient de l'extérieur : le chemin du PDF
    # détermine ici : [(numéro de page, ses cases, tout son texte)]
    with pymupdf.open(chemin) as pdf:
        corrections, _ = reparer(pdf)
        pages = []
        for page, correction in zip(pdf, corrections):
            blocs = lire_lettres(page, correction)
            pages.append((page.number + 1, lire_cases(page, blocs), "\\n".join(assembler(b) for b in blocs)))
    return pages


def libelle(marche):
    # détermine ici : le nom court d'un marché, ex : "N°2026-001/MS · CHU DE BOGODOGO · acquisition de gants"
    objet = (marche["Objet du marché"] or "")[:90]
    return " · ".join(m for m in (marche["Numéro du marché"] or "numéro non lu", marche["Autorité contractante"], objet) if m)


def ranger_par_marche(pages):
    # vient de l'extérieur : les pages lues
    # détermine ici : les morceaux [{page, rang, numero, marche, lignes}] des pages de résultats ; rang None = marché non identifié
    lues = pages_de_resultats(pages)
    morceaux, autorite, marche, rang, total = [], "", None, None, 0

    def ajouter(page, texte):
        if not morceaux or (morceaux[-1]["page"], morceaux[-1]["rang"]) != (page, rang):
            morceaux.append({"page": page, "rang": rang, "numero": marche and marche["Numéro du marché"],
                             "marche": marche and libelle(marche), "lignes": []})
        morceaux[-1]["lignes"].append(texte)

    precedente = None
    for page, cases, _ in pages:
        if page not in lues:
            continue
        if precedente != page - 1: # un saut de page : le marché d'avant ne continue pas
            marche, rang = None, None
        precedente = page
        cases = sorted(cases, key=lambda c: (c["y0"], c["x0"]))
        rangee, haut, attente = [], None, [] # les cases côte à côte forment une seule ligne : le nom reste avec son montant

        def vider_la_rangee():
            if rangee:
                ajouter(page, " | ".join(rangee))
                rangee.clear()

        for case in cases:
            texte = case["texte"]
            bandeau = case["x1"] - case["x0"] > LARGEUR_BANDEAU
            genre = genre_du_bandeau(texte) if bandeau else None
            presentation = None if bandeau else presentation_en_deux_colonnes(case, cases)
            if genre == "marche" or presentation:
                vider_la_rangee()
                total += 1
                marche, rang = lire_marche(presentation or texte, autorite, page), total
            elif genre == "autorite": # une nouvelle autorité : le marché précédent est terminé
                vider_la_rangee()
                autorite, marche, rang = texte, None, None
                attente = [sur_une_ligne(texte)] # le nom de l'autorité ira avec le marché qui suit
                haut = None
                continue
            elif bandeau and genre is None and len(texte) > 60 and re.search(r"n ?°", texte, re.IGNORECASE) and not simple(texte).startswith("nb"):
                vider_la_rangee()
                marche, rang = None, None # sans doute la présentation d'un marché, mais non reconnue
            if haut is None or bandeau or abs(case["y0"] - haut) >= 3:
                vider_la_rangee()
                haut = case["y0"]
            if attente:
                ajouter(page, attente.pop())
            rangee.append(sur_une_ligne(texte))
        vider_la_rangee()
        if attente:
            ajouter(page, attente.pop())
    return morceaux


def decouper_par_marche(chemin, chunks):
    # vient de l'extérieur : le PDF et ses chunks ordinaires [(page, texte)]
    # détermine ici : les passages [{page, rang, numero, marche, texte}], ou [] si aucun marché n'est reconnu
    pages = lire_pages(chemin)
    morceaux = ranger_par_marche(pages)
    if not any(m["rang"] for m in morceaux):
        return []
    passages = [{**{c: m[c] for c in ("page", "rang", "numero", "marche")}, "texte": texte}
                for m in morceaux for texte in decouper_page(m["lignes"], TAILLE_MAX_CHUNK)]
    couvertes = set() # les pages dont le texte est presque entièrement dans les cases
    for page, cases, texte in pages:
        total = len("".join(texte.split()))
        if total and len("".join("".join(c["texte"] for c in cases).split())) / total >= PART_DANS_LES_CASES:
            couvertes.add(page)
    avec_marches = {m["page"] for m in morceaux}
    passages += [{"page": page, "rang": None, "numero": None, "marche": None, "texte": texte}
                 for page, texte in chunks if page not in avec_marches or page not in couvertes]
    return sorted(passages, key=lambda p: p["page"])
