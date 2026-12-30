# transformer les pages du Quotidien des marchés publics en deux tables : les marchés et les soumissionnaires
# un gabarit : les règles pour lire UN format de document qui revient (ici les "Résultats provisoires")
# aucun LLM ici : seulement la place des cases et leurs mots. Ce qui n'est pas sûr est signalé, puis relu par le journaliste
import re

from app.constructeur import PAS_DE_VALEUR, lire_montant, separer_case, trouver_taxe
from app.documents.polices import ILLISIBLE
from app.noms import sans_accents

LARGEUR_BANDEAU = 440 # une case plus large (en points, la page en fait 595) traverse tout le tableau
LISTE_DE_PRESTATAIRES = "une liste de prestataires (IFU, nom, RCCM), sans offres ni montants, n'est pas reprise"
TAUX_TVA = 0.18 # au Burkina Faso, TTC = hors taxes + 18 %

# les mêmes titres que dans les fichiers Excel remplis à la main : les nouvelles lignes peuvent compléter un dataset existant
MONTANTS = {("lu", "HTVA"): "Montants en FCFA lus H-TVA", ("lu", "TTC"): "Montants en FCFA lus TTC",
            ("corrige", "HTVA"): "Montants en FCFA corrigés H-TVA", ("corrige", "TTC"): "Montants en FCFA corrigés TTC",
            ("lu", None): "Montants en FCFA lus (taxe non précisée)", ("corrige", None): "Montants en FCFA corrigés (taxe non précisée)"}
COLONNES_SOUMISSIONNAIRES = ["Page du PDF", "Numéro du marché", "Lot", "Soumissionnaires", *MONTANTS.values(), "Rang", "Observations", "Attributaire"]
COMMUNES = ("Numéro du marché", "Lot", "Attributaire") # la même valeur sur toutes les lignes d'un marché ou d'un lot
COLONNES_MARCHES = ["Page du PDF", "Autorité contractante", "TYPE DE MARCHÉ", "Numéro du marché", "Date du marché", "Objet du marché", "Financement",
                    "Date de dépouillement /Ouverture et analyse", "Nombre de plis", "Date de délibération"]

TYPES = r"demandes? (?:de )?prix|demandes? de cotations?|appel d.offres?|manifestation d.\s?int[eé]r[eê]t|demande de propositions?"
NOM = re.compile(r"soumis ?sionnaire|nom d(?:u|es?) .*(candidat|entreprise|soumis)|nom des consultants|^consultants?$|^entreprises?$|^candidats?$|^nom$")
DATE = r"(\d{1,2}(?:er)?\s*(?:/\s*\d{1,2}\s*/\s*|\s+[a-zûé]+\s+)\d{4})"


def simple(texte):
    # détermine ici : le texte sur une ligne, sans accents ni majuscules, avec des apostrophes droites
    return " ".join(sans_accents(texte.replace("’", "'")).split())


def sur_une_ligne(texte):
    # "N°2024-\n02/RCOS" ----> "N°2024-02/RCOS" ; ailleurs un retour à la ligne devient un espace
    return " ".join(re.sub(r"([-/])\n", r"\1", texte).split())


def chercher(motif, texte):
    trouve = re.search(motif, texte, re.IGNORECASE)
    return " ".join(trouve.group(1).split()).strip(" .:;,-") if trouve else None


def lire_marche(texte, autorite, page):
    # vient de l'extérieur : le texte de présentation d'un marché, l'autorité écrite au-dessus et la page
    # détermine ici : une ligne de la table des marchés
    texte = sur_une_ligne(texte)
    # LE NUMÉRO est celui qui suit "demande de prix", "appel d'offres"... (le texte cite aussi d'autres numéros : décisions, lettres)
    fin = r"(?=\s+(?:du|pour|portant|études?|en|relati\w*|de la|suivant|en vue|lanc\w*)\b|\s*[;:,]|\s*$)"
    trouve = re.search(rf"({TYPES})([^°]{{0,45}}?)N\s?°\s*:?\s*(\d[\w./\-– □]*?){fin}", texte, re.IGNORECASE)
    numero = re.sub(r"\s*([/\-–])\s*", r"\1", trouve.group(3)).strip(" /-") if trouve else None
    genre = re.search(TYPES, texte, re.IGNORECASE)
    objet = chercher(r"\b(?:objet\s*:?(?: relatif à)?|pour|relati\w* (?:à|a|aux?)|recrutement)\s+(.{15,400}?)(?=\.?\s*(?:Financement|Publication|Date|R[ée]f[ée]rence|Avis publi|Paru|Convocation|Lettre de|Budget|Nombre|$))", texte[trouve.end() if trouve else 0:])
    # "Trois (03)" ou "03" ; "lot 1 : 03, lot 4 : 02" ne donne pas un seul nombre, on laisse vide
    plis = chercher(r"nombre\s+(?:de |d.)?(?:plis|soumissionnaires|concurrents)[^:]{0,20}:\s*((?:[a-zé]+\s*)?\(\d+\)|\d+)", texte)
    chiffres = re.findall(r"\d+", plis or "")
    return {
        "Page du PDF": page, "Autorité contractante": sur_une_ligne(autorite), "TYPE DE MARCHÉ": genre.group(0).capitalize() if genre else None,
        "Numéro du marché": f"N°{numero}" if numero else None,
        "Date du marché": chercher(rf"^\s*du\s+{DATE}", texte[trouve.end():]) if trouve else None,
        "Objet du marché": objet, "Financement": chercher(r"financements?\s*:+\s*(.{3,120}?)(?=\s*(?:[;.]|Publication|Date|R[ée]f[ée]rence|Nombre|$))", texte),
        "Date de dépouillement /Ouverture et analyse": chercher(rf"(?:d[ée]pouillement|ouverture|examen)[^:]{{0,40}}:[\s\-:a-zé]*{DATE}", texte),
        "Nombre de plis": int(chiffres[0]) if len(chiffres) == 1 else None,
        "Date de délibération": chercher(rf"d[ée]lib[ée]ration\s*:?[\sa-zé:]*{DATE}", texte),
    }


def presentation_en_deux_colonnes(case, cases):
    # vient de l'extérieur : une case et les cases de la page
    # détermine ici : le texte de présentation d'un marché écrit en deux colonnes, ou None
    texte = case["texte"]
    if not re.match(TYPES, simple(texte)) or len(texte) >= 80:
        return None
    droite = next((c for c in cases if abs(c["y0"] - case["y0"]) < 4 and c["x0"] >= case["x1"] - 3 and re.search(r"n ?°", c["texte"], re.IGNORECASE)), None)
    if not droite:
        return None
    presentation = f"{texte} {droite['texte']}"
    for c in cases: # les lignes suivantes : "Financement | Etat, exercice 2025"
        if c["y0"] >= case["y1"] - 3 and abs(c["x0"] - case["x0"]) < 4:
            suite = next((s for s in cases if s is not c and abs(s["y0"] - c["y0"]) < 4 and abs(s["x0"] - droite["x0"]) < 4 and abs(s["x1"] - droite["x1"]) < 4), None)
            if suite is None:
                break
            presentation += f". {c['texte'].strip(' :')} : {suite['texte']}"
    return presentation


def pages_de_resultats(pages):
    # vient de l'extérieur : les pages du journal
    # détermine ici : les numéros de page des résultats provisoires
    # avant 2025 chaque page porte le titre "Résultats provisoires" ; depuis, seul le sommaire (page 2) dit où ils sont
    titrees = {n for n, _, texte in pages if n > 2 and "resultats provisoires" in simple(texte)}
    sommaire = simple(next((texte for n, _, texte in pages if n == 2), ""))
    if len(titrees) > 5 or "resultats provisoires" not in sommaire:
        return titrees
    suite = sommaire.split("resultats provisoires", 1)[1]
    resultats, _, avis = suite.partition(" avis ")
    debuts, fins = re.findall(r"p\. ?(\d+)", resultats), re.findall(r"p\. ?(\d+)", avis)
    if not debuts:
        return titrees
    fin = int(fins[0]) if fins else pages[-1][0] + 1
    return titrees | set(range(int(debuts[0]), fin))


def recoller_les_nombres(texte):
    # vient de l'extérieur : une case de montant
    # détermine ici : les nombres coupés par un retour à la ligne, ex : "12 959" puis "232" ----> "12 959 232"
    texte = re.sub(r"(?<=\d)[ \xa0]?\n(?=\d{3}(?: \d{3})*(?!\d))", " ", texte)
    # coupé au milieu d'un groupe : "30 701 3" puis "35" ----> "30 701 335", seulement si le résultat est bien rangé par trois
    colle = re.sub(r"(?<=\d)\n(?=\d)", "", texte)
    if re.fullmatch(r"\d{1,3}(?: \d{3})+", colle):
        texte = colle
    # "1,289,149,968" : avec au moins deux virgules, ce sont des milliers
    return re.sub(r"\d{1,3}(?:,\d{3}){2,}(?![\d,])", lambda m: m.group(0).replace(",", " "), texte)


def genre_du_bandeau(texte):
    # vient de l'extérieur : le texte d'une case qui traverse le tableau
    # détermine ici : "attributaire", "lot", "marche", "autorite" ou None
    t = simple(texte)
    if re.match(r"attributaires?\b|la commission d.attribution", t):
        return "attributaire"
    if re.match(r"(budget previsionnel ?: ?)?lot ?(n ?)?(\d|unique)", t): # simple() a enlevé le signe "°"
        return "lot"
    if re.match(r"(sous )?domaine ?\d* ?:", t): # les listes de prestataires sont rangées par domaine
        return "lot"
    if re.match(r"nb\b", t): # "NB : l'attribution s'est faite selon la clause de la demande de prix" n'annonce pas un marché
        return None
    if re.search(TYPES, t) and len(t) > 60:
        return "marche"
    if len(t) < 130 and texte.upper() == texte and not re.match(r"synthese|recapitulatif|resultats|rectificatif|le reste|p ?=", t):
        return "autorite"
    return None


def lire_entete(cases, nom):
    # vient de l'extérieur : les cases d'un tableau et la case "Soumissionnaires"
    # détermine ici : le bas des titres, et les colonnes [(x0, x1, sorte)]
    dessous = [c["y0"] for c in cases if abs(c["x0"] - nom["x0"]) < 6 and c["y0"] >= nom["y1"] - 2]
    bas = min(dessous) if dessous else nom["y1"]
    titres = [c for c in cases if c["y1"] <= bas + 2 and c["y1"] > nom["y0"] + 2]
    colonnes = []
    for c in titres:
        # une case de titre qui en a d'autres sous elle ("Montant lu" au-dessus de "HT" et "TTC") n'est pas une colonne
        if any(a is not c and a["y0"] >= c["y1"] - 2 and a["x0"] >= c["x0"] - 3 and a["x1"] <= c["x1"] + 3 for a in titres):
            continue
        milieu = (c["x0"] + c["x1"]) / 2
        titre = simple(" ".join(a["texte"] for a in sorted(titres, key=lambda a: a["y0"]) if a["x0"] <= milieu <= a["x1"]))
        sorte = sorte_de_colonne(titre)
        # "Montant corrigé en FCFA TTC" au-dessus de "HTVA" : le titre le plus proche des montants décide de la taxe
        dessous = trouver_taxe(simple(c["texte"]))
        if isinstance(sorte, tuple) and sorte[1] == "les deux" and dessous in ("HTVA", "TTC"):
            sorte = (sorte[0], dessous, sorte[2])
        colonnes.append((c["x0"], c["x1"], sorte, titre))
    return bas, colonnes


def est_un_titre_de_nom(texte):
    # "Soumission-\nnaires" coupé par la largeur de la colonne est reconnu aussi
    if re.match(r"montant|prix|note|nombre", simple(texte)): # "Montant mini TTC des soumissionnaires" est un montant
        return False
    return bool(NOM.search(simple(texte)) or re.search(r"soumissionnaires?$|^nomduconsultant", re.sub(r"[ -]", "", simple(texte))))


def sorte_de_colonne(titre):
    if est_un_titre_de_nom(titre):
        return "nom"
    # une case de titre "Observations" contient parfois les bornes calculées ("0,85M : 19 016 418 TTC") : ce n'est pas un montant
    for mot, sorte in (("observation", "observations"), ("appreciation", "observations")):
        if re.search(rf"\b{mot}", titre):
            return sorte
    # les colonnes de calcul de la commission ne sont pas des offres
    # choix métier : un montant négocié, ou "après ajustement" (quantités ajoutées, préférence locale), n'est ni lu ni corrigé
    if re.search(r"prevision|moyenne|ponder|borne|toleranc|differen|ecart|variation|seuil|negoci|ajuste|enveloppe|note", titre):
        return None
    if re.search(r"montant|prix|offre financiere|\bh ?tva|\bttc", titre):
        borne = "mini" if re.search(r"\bmin", titre) else "maxi" if re.search(r"\bmax", titre) else None
        return ("corrige" if re.search(r"corrig|evaluee?", titre) else "lu", trouver_taxe(titre + (" ttc" if re.search(r"\bttc", titre) else "")), borne)
    for mot, sorte in (("rang", "rang"), ("classe", "rang"), ("lot", "lot")):
        if re.search(rf"\b{mot}", titre):
            return sorte
    return "numero" if re.fullmatch(r"n ?o?( ?d'?ordre| ordre| ?pli)?", titre) else None


def vider(texte):
    # "-", "-----", "NEANT" ou "RAS" (rien à signaler) ----> None : pas de valeur
    return None if texte is None or re.fullmatch(PAS_DE_VALEUR + r"|\W*RAS\W*", texte, re.IGNORECASE) else texte


def decouper_montants(texte):
    # vient de l'extérieur : une case qui contient plusieurs montants
    # détermine ici : [(borne, taxe, montant)], ou None si une seule ligne ne se comprend pas
    # ex : "Mini: 1 300 000 HTVA" puis "1 534 000 TTC" ----> [("mini", "HTVA", ...), ("mini", "TTC", ...)]
    texte = re.sub(r"\n(?=(?:F? ?CFA )?(?:HTVA|HT-HD|HT|TTC)\s*(?:\n|$))", " ", texte) # la taxe seule sur sa ligne va avec le montant au-dessus
    borne, morceaux = None, []
    for ligne in texte.split("\n"):
        trouve = re.fullmatch(r"\W*(?:(min|max)\w*)?\s*(HTVA|HT|TTC)?[\s:]*([\d ]*)\W*(?:F ?CFA)?\s*(HTVA|HT-HD|HT|TTC)?\W*", ligne.strip(), re.IGNORECASE)
        if trouve is None:
            return None
        if trouve.group(1):
            borne = "mini" if trouve.group(1).lower() == "min" else "maxi"
        if trouve.group(3).strip(): # "MINI HTVA :" sans rien derrière : pas de valeur
            morceaux.append((borne, trouver_taxe(trouve.group(2) or trouve.group(4) or ""), trouve.group(3).strip()))
    return morceaux


def ranger_montant(ligne, etape, taxe, borne, texte):
    # vient de l'extérieur : la ligne en construction, "lu" ou "corrige", la taxe et la borne du titre (mini, maxi ou None), et la case
    # détermine ici : dans quelle colonne va le montant ; ce qui est écrit dans la case passe avant le titre
    if vider(texte) is None:
        return
    texte = recoller_les_nombres(re.sub(r"\bMt\s*:\s*", "", texte)) # "Mt: 7 624 000 HT" : "Mt" veut dire montant
    if trouver_taxe(texte) == "les deux" or re.search(r"\n(?:HTVA|HT-HD|HT|TTC)\b", texte):
        morceaux = decouper_montants(texte)
        if morceaux and all(t for _, t, _ in morceaux):
            for b, t, montant in morceaux:
                ajouter_montant(ligne, MONTANTS[(etape, t)], f"{b or borne} : {montant}" if b or borne else montant)
            return
        # sinon (ex : "13 945 188 TTC Remise de 6,75% accordé sur le montant total HTVA") on ne découpe pas : à relire
    dite = trouver_taxe(texte) or taxe
    ajouter_montant(ligne, MONTANTS[(etape, dite if dite != "les deux" else None)], f"{borne} : {texte}" if borne else texte)


def ajouter_montant(ligne, colonne, texte):
    if ligne[colonne] == texte: # "corrigé" et "corrigé après rabais" avec le même montant : une seule fois
        return
    ligne[colonne] = f"{ligne[colonne]}\n{texte}" if ligne[colonne] else texte


def valeurs(texte, colonne):
    # détermine ici : [nombre] ou [minimum, maximum] ; None si le montant n'est pas lisible
    nombre, _ = lire_montant(texte, colonne)
    if nombre is not None:
        return [nombre]
    seul = re.fullmatch(r"\W*(?:min|max)\w*\W*([\d ]+)\D*", texte, re.IGNORECASE)
    if seul: # ex : "mini : 2 348 540", sans maximum : le dépôt remplit seulement la colonne minimum
        nombre, _ = lire_montant(seul.group(1), colonne)
        return None if nombre is None else [nombre]
    minimum, maximum, _ = separer_case(texte, "--", "both", colonne)
    if minimum is None or maximum is None:
        return None
    nombres = [lire_montant(m, colonne)[0] for m in (minimum, maximum)]
    return None if None in nombres else nombres


def doutes_de_la_ligne(ligne):
    # vient de l'extérieur : une ligne de soumissionnaire
    # détermine ici : {colonne: pourquoi il faut la relire}
    # ce qui est commun aux lignes d'un lot est signalé une seule fois (voir signaler)
    doutes = {c: "un signe est illisible" for c, v in ligne.items() if isinstance(v, str) and ILLISIBLE in v and c not in COMMUNES}
    if re.match(r"(non )?conforme|\d[\d ]{5,}$|neant|-", simple(ligne["Soumissionnaires"])): # le garde-fou si les colonnes sont mal comprises
        doutes["Soumissionnaires"] = "ce n'est pas un nom d'entreprise"
    lus = {}
    for (etape, taxe), colonne in MONTANTS.items():
        if ligne[colonne]:
            lus[(etape, taxe)] = valeurs(ligne[colonne], colonne)
            if lus[(etape, taxe)] is None:
                doutes[colonne] = "montant mal écrit"
            elif taxe is None:
                doutes[colonne] = "ni « HTVA » ni « TTC » n'est écrit"
    for etape in ("lu", "corrige"): # un contrôle que le journal lui-même rate parfois : TTC = hors taxes + 18 %
        ht, ttc = lus.get((etape, "HTVA")), lus.get((etape, "TTC"))
        if ht and ttc and len(ht) == len(ttc) and any(abs(b - a * (1 + TAUX_TVA)) > max(5, a * 0.001) for a, b in zip(ht, ttc)):
            doutes[MONTANTS[(etape, "TTC")]] = "TTC différent de hors taxes + 18 %"
    return doutes


def signaler(marches, lignes, confirmes=()):
    # vient de l'extérieur : les deux tables, et ce que le journaliste a déjà confirmé ["soumissionnaires/3/Rang", ...]
    # détermine ici : ce qui reste à relire [{table, numero, colonne, raison}]
    trouves, vues, confirmes = [], set(), set(confirmes)
    for numero, marche in enumerate(marches):
        for colonne, valeur in marche.items():
            if colonne == "Numéro du marché" and not valeur:
                trouves.append(("marches", numero, colonne, "numéro à compléter"))
            elif isinstance(valeur, str) and ILLISIBLE in valeur:
                trouves.append(("marches", numero, colonne, "un signe est illisible"))
                vues.add((colonne, valeur))
    for numero, ligne in enumerate(lignes):
        trouves += [("soumissionnaires", numero, colonne, raison) for colonne, raison in doutes_de_la_ligne(ligne).items()]
        for colonne in COMMUNES:
            if ligne[colonne] and ILLISIBLE in ligne[colonne] and (colonne, ligne[colonne]) not in vues:
                trouves.append(("soumissionnaires", numero, colonne, "un signe est illisible"))
                vues.add((colonne, ligne[colonne]))
    return [{"table": t, "numero": n, "colonne": c, "raison": r} for t, n, c, r in trouves if f"{t}/{n}/{c}" not in confirmes]


def lire_soumissionnaire(page, cases, case, bande, colonnes, marche, lot, lignes):
    # vient de l'extérieur : la case du nom, et la bande à lire (la même case, ou celle d'un de ses lots)
    # détermine ici : une ligne de plus dans la table des soumissionnaires
    # "ATTRIBUTION | SI3E pour un montant de neuf millions..." : la phrase d'attribution, pas un soumissionnaire
    phrase = next((c for c in cases if c is not case and abs(c["y0"] - case["y0"]) < 4 and c["x0"] >= case["x1"] - 3
                   and re.search(r"pour un (montant|cout|prix)|est retenue? pour|infructueu", simple(c["texte"])) and c["x1"] - c["x0"] > 200), None)
    if phrase:
        for l in lignes:
            if l["marche"] is marche and l["valeurs"]["Attributaire"] is None:
                l["valeurs"]["Attributaire"] = sur_une_ligne(phrase["texte"])
        return
    ligne = dict.fromkeys(COLONNES_SOUMISSIONNAIRES)
    ligne.update({"Page du PDF": page, "Numéro du marché": marche["Numéro du marché"], "Lot": lot, "Soumissionnaires": sur_une_ligne(case["texte"])})
    for voisine in cases:
        milieu_y, milieu_x = (voisine["y0"] + voisine["y1"]) / 2, (voisine["x0"] + voisine["x1"]) / 2
        sorte = next((c[2] for c in colonnes if c[0] - 3 <= milieu_x <= c[1] + 3), None)
        # une case "Lot" fusionnée couvre plusieurs soumissionnaires
        couvre = voisine["y0"] <= bande["y0"] + 3 and voisine["y1"] >= bande["y1"] - 3
        if voisine is case or not (bande["y0"] <= milieu_y <= bande["y1"] or couvre and (sorte == "lot" or bande is not case and not isinstance(sorte, tuple))) or voisine["x1"] - voisine["x0"] > LARGEUR_BANDEAU:
            continue
        if isinstance(sorte, tuple):
            ranger_montant(ligne, *sorte, voisine["texte"])
        elif sorte == "observations":
            ligne["Observations"] = f"{ligne['Observations']}\n{voisine['texte']}" if ligne["Observations"] else voisine["texte"]
        elif sorte == "rang":
            ligne["Rang"] = vider(sur_une_ligne(voisine["texte"]))
        elif sorte == "lot" and lot is None:
            ligne["Lot"] = vider(voisine["texte"])
    # LE CLASSEMENT contient parfois l'explication (ex : "Non conforme : absence de la carte d'artisan. Non classé")
    if ligne["Rang"] and len(ligne["Rang"]) > 14 and ligne["Observations"] is None:
        ligne["Observations"] = ligne["Rang"]
        court = re.search(r"non class[ée]e?|\d+ ?-?(?:er|[èe]me|e)\b", ligne["Rang"], re.IGNORECASE)
        ligne["Rang"] = court.group(0) if court else None
    if simple(case["texte"]) not in ("neant", ""):
        lignes.append({"marche": marche, "valeurs": ligne})


def lire_resultats(pages):
    # vient de l'extérieur : pages [(numéro de page, ses cases, son texte)], dans l'ordre
    # détermine ici : les marchés, les soumissionnaires et les remarques sur ce qui n'a pas été lu
    marches, lignes, remarques = [], [], []
    autorite, marche, lot, colonnes = "", None, None, None
    listes = [] # les pages où commence une liste de prestataires
    page_calee = None # la page où les colonnes ont été remises en place

    def attribuer(texte):
        # le texte d'attribution va sur toutes les lignes du lot ; à la fin d'un marché, sur celles qui n'en ont pas encore
        for l in lignes:
            if l["marche"] is marche and l["valeurs"]["Attributaire"] is None:
                l["valeurs"]["Attributaire"] = sur_une_ligne(texte)

    lues = pages_de_resultats(pages)
    for page, cases, _ in pages:
        # choix métier : seules les pages de résultats provisoires sont lues ; les avis d'appels d'offres ont un autre format
        if page not in lues:
            continue
        cases = sorted(cases, key=lambda c: (c["y0"], c["x0"]))
        faites = set() # les cases déjà utilisées
        for rang, case in enumerate(cases):
            if rang in faites:
                continue
            texte = case["texte"]

            # 1. UN BANDEAU qui traverse le tableau
            if case["x1"] - case["x0"] > LARGEUR_BANDEAU:
                genre = genre_du_bandeau(texte)
                if genre == "autorite":
                    autorite = texte
                elif genre == "marche":
                    marche = lire_marche(texte, autorite, page)
                    marches.append(marche)
                    lot, colonnes = None, None
                elif genre == "lot":
                    # "Budget prévisionnel : Lot 1 : 233 896 750 F CFA" ----> "Lot 1 : budget 233 896 750 F CFA"
                    lot = re.sub(r"^budget prévisionnel\s*:\s*(lot\s*\d+)\s*:", r"\1 : budget", sur_une_ligne(re.split(r"\nP ?=? ?\d", texte)[0]), flags=re.IGNORECASE)
                elif genre == "attributaire":
                    attribuer(texte)
                continue

            # 2. L'ATTRIBUTAIRE : la case à sa droite dit qui a gagné ; le petit tableau qu'elle contient parfois n'est pas relu
            if re.match(r"attributaires?\b|consultants qualifies", simple(texte)):
                droite = [(n, c) for n, c in enumerate(cases) if n != rang and c["x0"] >= case["x1"] - 3 and c["y0"] >= case["y0"] - 3 and c["y0"] < case["y1"] - 2]
                if droite:
                    attribuer(max(droite, key=lambda c: c[1]["x1"] - c[1]["x0"])[1]["texte"])
                    faites |= {n for n, _ in droite}
                elif ":" in texte:
                    attribuer(texte)
                continue

            # 2 bis. LA PRÉSENTATION EN DEUX COLONNES : "Demande de prix | N°2025-019T/MEEA/SG/DMP du 01/07/2025 pour..."
            presentation = presentation_en_deux_colonnes(case, cases)
            if presentation:
                marche = lire_marche(presentation, autorite, page)
                marches.append(marche)
                lot, colonnes = None, None
                continue

            # 2 ter. DES TITRES SANS "Soumissionnaires" : la case au-dessus des noms est vide, on la reconstitue
            if re.match(r"(a\) ?)?(montant|prix)s?\b.*\blu", simple(texte)) and len(texte) < 60 and not any(
                    abs(c["y0"] - case["y0"]) < 14 and est_un_titre_de_nom(c["texte"]) for c in cases):
                bord = min(c["x0"] for c in cases[rang:])
                if case["x0"] - bord > 40:
                    vide = {"x0": bord, "x1": case["x0"], "y0": case["y0"], "y1": case["y1"], "texte": "Soumissionnaires"}
                    suite = [vide] + [c for c in cases[rang:] if c["x1"] - c["x0"] <= LARGEUR_BANDEAU]
                    dessous = [c["y0"] for c in cases if abs(c["x0"] - bord) < 6 and c["y0"] >= case["y1"] - 2]
                    vide["y1"] = min(dessous, default=case["y1"])
                    bas, colonnes = lire_entete(suite, vide)
                    faites |= {n for n, c in enumerate(cases) if c["y0"] >= case["y0"] - 2 and c["y1"] <= bas + 2 and c["x1"] - c["x0"] <= LARGEUR_BANDEAU}
                    continue

            # 3. LES TITRES DES COLONNES
            if est_un_titre_de_nom(texte) and len(texte) < 60:
                suite = [c for c in cases[rang:] if c["x1"] - c["x0"] <= LARGEUR_BANDEAU]
                suite += [c for c in cases[:rang] if abs(c["y0"] - case["y0"]) < 12 and c["x1"] - c["x0"] <= LARGEUR_BANDEAU]
                bas, trouvees = lire_entete(suite, case)
                # une observation courte peut contenir le mot "soumissionnaire" : de vrais titres sont accompagnés d'autres titres connus
                connues = [c for c in trouvees if c[2] not in (None, "nom", "numero")]
                if not connues and any(re.search(r"\b(ifu|rccm)\b|_ifu", c[3]) for c in trouvees):
                    # choix métier : une liste de prestataires (IFU, nom, RCCM, contact) n'est pas une liste d'offres
                    # ex : les 36 418 entreprises du n° 4199 bis fausseraient "qui a soumissionné le plus ?"
                    listes.append(page)
                    colonnes = None
                    continue
                if not connues or any(re.search(r"\d{3} \d{3}|^(non )?conforme", c[3]) for c in trouvees if c[2] != "observations"):
                    continue
                colonnes = trouvees
                faites |= {n for n, c in enumerate(cases) if c["y0"] >= case["y0"] - 12 and c["y1"] <= bas + 2 and c["x1"] - c["x0"] <= LARGEUR_BANDEAU}
                page_calee = page
                for _, _, sorte, titre in colonnes:
                    if sorte is None and titre:
                        remarques.append(f"page {page} : la colonne « {titre[:50]} » n'est pas reprise")
                continue

            # 4. UN SOUMISSIONNAIRE : une case dans la colonne des noms
            # sur la page suivante, les mêmes colonnes sont parfois décalées : une rangée qui a autant de cases les remet en place
            if colonnes and page != page_calee and case["x1"] - case["x0"] < LARGEUR_BANDEAU:
                rangee = sorted((c for c in cases if abs(c["y0"] - case["y0"]) < 3), key=lambda c: c["x0"])
                nom = next((c for c in colonnes if c[2] == "nom"), None)
                en_place = nom and any(abs(c["x0"] - nom[0]) <= 8 and abs(c["x1"] - nom[1]) <= 8 for c in cases)
                # choix métier : un décalage de moins de 30 points, sinon c'est un autre tableau
                if not en_place and len(rangee) == len(colonnes) and all(abs(c["x0"] - a[0]) < 30 for c, a in zip(rangee, sorted(colonnes))):
                    page_calee = page
                    colonnes = [(c["x0"], c["x1"], ancienne[2], ancienne[3]) for c, ancienne in zip(rangee, sorted(colonnes))]
            nom = next((c for c in colonnes or [] if c[2] == "nom"), None)
            if nom is None or abs(case["x0"] - nom[0]) > 8 or abs(case["x1"] - nom[1]) > 8 or marche is None:
                continue
            # UN SOUMISSIONNAIRE, PLUSIEURS LOTS : la colonne "Lots" a plusieurs cases en face de son nom ----> une ligne par lot
            zone_lot = next((c for c in colonnes if c[2] == "lot"), None)
            ses_lots = [c for c in cases if zone_lot and abs(c["x0"] - zone_lot[0]) < 4 and abs(c["x1"] - zone_lot[1]) < 4
                        and case["y0"] - 3 <= c["y0"] and c["y1"] <= case["y1"] + 3]
            for bande in ses_lots if len(ses_lots) > 1 else [case]:
                lire_soumissionnaire(page, cases, case, bande, colonnes, marche, lot, lignes)
            continue

    if listes:
        remarques.append(f"page {listes[0]} : {LISTE_DE_PRESTATAIRES}")
    # LE COMPTE EST-IL BON ? le journal annonce le nombre de plis reçus : un écart montre une ligne oubliée (ou une erreur du journal)
    for m in marches:
        siennes = [l["valeurs"] for l in lignes if l["marche"] is m]
        if not siennes:
            remarques.append(f"page {m['Page du PDF']} : aucun soumissionnaire lu pour {m['Numéro du marché'] or 'un marché sans numéro'}")
        elif m["Nombre de plis"] and len({l["Lot"] for l in siennes}) == 1 and len(siennes) != m["Nombre de plis"]:
            remarques.append(f"page {m['Page du PDF']} : {m['Nombre de plis']} plis annoncés, {len(siennes)} soumissionnaires lus ({m['Numéro du marché']})")
    return marches, [l["valeurs"] for l in lignes], remarques
