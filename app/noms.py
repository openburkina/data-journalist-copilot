# reconnaître un même nom écrit de plusieurs façons, ex : "G.P.S SARL" et "GPS Sarl"
# ici on ne fait que comparer des textes : le programme propose, c'est le journaliste qui valide (voir harmonisation.py)
import collections
import difflib
import re
import unicodedata

# les colonnes dont le titre contient un de ces mots contiennent des noms (d'entreprises ou d'administrations)
TITRES_DE_NOMS = ("soumissionnaire", "attributaire", "autorit", "societe", "société", "entreprise", "fournisseur", "titulaire")

# choix métier : deux noms dont les lettres se ressemblent à 90 % sont proposés, à vérifier (ex : "KISWENDSIDA" et "KISWENDESIDA")
SEUIL_RESSEMBLANCE = 0.9
# choix métier : en dessous de 8 lettres, une seule lettre change tout (ex : "SODIB" et "SOFIB"), on ne compare pas les lettres
LONGUEUR_MIN_RESSEMBLANCE = 8
# choix métier : ces mots disent la forme de l'entreprise, pas son nom (ex : "AFAR TRADING" et "AFAR TRADING SARL")
FORMES = {"sarl", "sa", "sas", "sasu", "suarl", "snc", "ets", "etablissement", "etablissements", "entreprise", "societe", "ste"}

# choix métier : ces mots sont trop fréquents pour distinguer deux entreprises (ex : "ALYAM MULTI SERVICE" n'est pas "BASYAM MULTI SERVICE")
MOTS_COURANTS = {"service", "technologie", "technology", "international", "internationale", "multi", "groupe", "group",
                 "distribution", "commerce", "general", "generale", "travaux", "prestation", "consulting", "burkina", "faso",
                 "afrique", "africa", "informatique", "trading", "business", "center", "centre", "corporation", "plus",
                 "construction", "compagnie", "company", "security", "securite", "solution", "equipement", "consult", "voyage",
                 "immobilier", "industrie", "logistic", "bureau", "agence", "cabinet", "complexe", "vision", "et", "de", "du", "des", "la", "le", "d", "l"}

# un numéro de téléphone : au moins 8 chiffres, avec ou sans espaces, points, tirets ou barres entre eux
TELEPHONE = re.compile(r"(?:\(?\+226\)?[\s.]*)?(?:\d[\s.\-/]*){8,}")


def nom_propre(texte):
    # vient de l'extérieur : un nom tel qu'il est écrit dans une case
    # détermine ici : le même nom sans téléphone, sur une seule ligne

    # CASE AVEC TÉLÉPHONE (ex : "SOCIETE CHARBEL 63 20 90 00 / 78 28 43 25" ----> "SOCIETE CHARBEL")
    # choix métier : un numéro de téléphone collé au nom ne fait pas partie du nom
    sans_numero = TELEPHONE.sub(" ", str(texte))
    sans_numero = re.sub(r"\b(tel|tél|téléphone)\b\s*[.:]*\s*$", "", sans_numero.strip(), flags=re.IGNORECASE)
    # split puis join : les retours à la ligne et les doubles espaces deviennent un seul espace
    return " ".join(sans_numero.split()).strip(" ,;:-/")


def sans_accents(texte):
    # NFKD (unicodedata) : sépare la lettre de son accent, puis encode("ascii", "ignore") jette l'accent ; "é" ----> "e"
    return unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().casefold()


def mots(texte):
    # vient de l'extérieur : un nom
    # détermine ici : ses mots en minuscules sans accents, ex : "S.A.R.L. Wend-Panga" ----> ["sarl", "wend", "panga"]
    simple = sans_accents(nom_propre(texte)).replace("&", " et ")
    # les sigles écrits avec des points sont recollés : "s.a.r.l" ----> "sarl"
    simple = re.sub(r"\b(?:[a-z]\s?[.,]\s?){2,}[a-z]?\b\.?", lambda m: " " + re.sub(r"[^a-z]", "", m.group()) + " ", simple)
    return re.findall(r"[a-z0-9]+", simple)


def cle_stricte(texte):
    # vient de l'extérieur : un nom
    # détermine ici : ses lettres et ses chiffres seulement. Deux noms avec la même clé sont le même nom écrit autrement
    # ex : "GLOBAL-TECHNOLOGY" et "Global Technology" ----> "globaltechnology"
    return "".join(mots(texte))


def cle_du_noyau(texte):
    # vient de l'extérieur : un nom
    # détermine ici : le nom sans sa forme juridique ni le sigle entre parenthèses à la fin, "" s'il ne reste rien
    propre = nom_propre(texte)
    sans_sigle = re.sub(r"\([^()]{1,15}\)\s*$", "", propre).strip()
    if len(mots(sans_sigle)) >= 2: # sinon le sigle est peut-être tout le nom
        propre = sans_sigle
    return "".join(mot for mot in mots(propre) if mot not in FORMES)


def partie_distinctive(texte):
    # vient de l'extérieur : un nom
    # détermine ici : ce qui le distingue vraiment, sans les mots courants, ex : "BASYAM MULTI SERVICE" ----> "basyam"
    # rstrip("s") : "services" et "service" comptent pour le même mot
    return "".join(m for m in mots(texte) if m.rstrip("s") not in MOTS_COURANTS and m not in MOTS_COURANTS and m not in FORMES)


def memes_noms_distinctifs(a, b):
    # vient de l'extérieur : les parties distinctives de deux noms
    # détermine ici : True si elles peuvent désigner la même entreprise
    if a == b:
        return True
    # choix métier : courtes, une lettre change tout ("JM SERVICES" n'est pas "JL SERVICES")
    if min(len(a), len(b)) < 5:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def chiffres(cle):
    return re.findall(r"\d+", cle) # ex : "2acommerce" ----> ["2"] : "2A COMMERCE" n'est pas "3A COMMERCE"


def proposer_groupes(valeurs):
    # vient de l'extérieur : toutes les cases d'une colonne de noms
    # détermine ici : deux listes de propositions
    #   surs     : le même nom écrit autrement (majuscules, accents, points, espaces, téléphone)
    #   a_verifier : des noms proches, qu'un humain doit confirmer
    ecritures = collections.defaultdict(collections.Counter) # clé stricte -> {écriture : nombre de lignes}
    for valeur in valeurs:
        if isinstance(valeur, str):
            cle = cle_stricte(valeur)
            if cle:
                ecritures[cle][valeur] += 1

    # UNE "UNITÉ" PAR CLÉ STRICTE, les plus fréquentes d'abord (ex : "GPS SARL", "G.P.S SARL", "GPS Sarl" ensemble)
    unites = []
    for cle, compte in ecritures.items():
        propres = collections.Counter()
        for ecriture, lignes in compte.items():
            propres[nom_propre(ecriture)] += lignes
        # choix métier : le nom retenu est l'écriture la plus fréquente
        unites.append({"cle": cle, "nom": propres.most_common(1)[0][0], "lignes": sum(compte.values()), "ecritures": compte})
    unites.sort(key=lambda u: (-u["lignes"], u["nom"]))

    # LES NOMS PROCHES : chaque unité est comparée seulement au nom principal d'un groupe
    # choix métier : pas de chaîne (A proche de B, B proche de C ne veut pas dire A proche de C)
    groupes = [] # chacun : {"chef": unité, "membres": [(unité, score, raison)]}
    par_noyau, par_debut = {}, collections.defaultdict(list)
    for unite in unites:
        noyau, distinct = cle_du_noyau(unite["nom"]), partie_distinctive(unite["nom"])
        trouve, score, raison = None, 0, ""
        if len(noyau) >= 3 and noyau in par_noyau:
            trouve, raison = par_noyau[noyau], "même nom sans la forme juridique ou le sigle"
            score = difflib.SequenceMatcher(None, unite["cle"], trouve["chef"]["cle"]).ratio()
        elif len(noyau) >= LONGUEUR_MIN_RESSEMBLANCE and "groupement" not in noyau:
            # choix métier : les groupements d'entreprises ne sont pas rapprochés par leurs lettres (un seul membre peut changer)
            # par_debut : on ne compare qu'aux noms qui commencent ou finissent pareil, sinon il y a des millions de comparaisons
            for groupe in par_debut[("d", noyau[:3])] + par_debut[("f", noyau[-4:])]:
                autre = groupe["noyau"]
                if chiffres(autre) != chiffres(noyau) or abs(len(autre) - len(noyau)) > 3:
                    continue
                comparaison = difflib.SequenceMatcher(None, noyau, autre)
                if comparaison.quick_ratio() >= SEUIL_RESSEMBLANCE and memes_noms_distinctifs(groupe["distinct"], distinct): # quick_ratio : une limite haute, rapide à calculer
                    note = comparaison.ratio()
                    if note >= SEUIL_RESSEMBLANCE and note > score:
                        trouve, score, raison = groupe, note, "quelques lettres diffèrent"
        if trouve is not None:
            trouve["membres"].append((unite, score, raison))
            continue
        groupe = {"chef": unite, "noyau": noyau, "distinct": distinct, "membres": []}
        groupes.append(groupe)
        if len(noyau) >= 3:
            par_noyau[noyau] = groupe
        if len(noyau) >= LONGUEUR_MIN_RESSEMBLANCE and "groupement" not in noyau:
            par_debut[("d", noyau[:3])].append(groupe)
            par_debut[("f", noyau[-4:])].append(groupe)
    return unites, groupes
