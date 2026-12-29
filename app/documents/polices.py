# retrouver le vrai texte d'un PDF dont les polices sont mal encodées
# ex : la page 5 du Quotidien n° 4009 s'affiche bien, mais son texte sort en "!"#$%&'()*"
# idée : le dessin de chaque lettre est rangé dans le PDF ; une lettre abîmée a le même dessin que la même lettre ailleurs, bien encodée
import collections
import hashlib
import io
import json
import logging
import os
import unicodedata

import pymupdf
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen, RecordingPen
from fontTools.ttLib import TTFont

logging.getLogger("fontTools").setLevel(logging.ERROR) # fontTools signale chaque petite anomalie d'une police, on ne garde que les erreurs

ILLISIBLE = "□" # écrit à la place d'une lettre qu'on n'a pas su retrouver : jamais devinée, toujours signalée
# choix métier : une police est saine si au moins 80 % de ses lettres sont d'accord avec les autres polices du document
PART_SAINE = 0.8


# LA MÉMOIRE DES LETTRES : {empreinte d'un dessin: la lettre}, apprise dans les polices saines de plusieurs numéros du Quotidien
# ex : aucune police saine du n° 4047 ne contient "X", mais celle d'un autre numéro oui, avec le même dessin
MEMOIRE = {}
CHEMIN_MEMOIRE = os.path.join(os.path.dirname(__file__), "lettres.json")
if os.path.isfile(CHEMIN_MEMOIRE):
    with open(CHEMIN_MEMOIRE, encoding="utf-8") as fichier:
        MEMOIRE = json.load(fichier)


def empreinte_du_dessin(forme):
    return hashlib.sha256(repr(forme).encode("utf-8")).hexdigest()[:16]


def tracer(police, glyphes, nom, plume):
    glyphes[nom].draw(plume)
    return plume.value


def lire_dessins(octets):
    # vient de l'extérieur : le fichier d'une police rangée dans le PDF
    # détermine ici : {numéro du dessin: (sa forme, ses morceaux)} ; " " quand le dessin est vide ou presque
    police = TTFont(io.BytesIO(octets), lazy=True)
    glyphes, unites = police.getGlyphSet(), police["head"].unitsPerEm

    def forme(nom):
        # DecomposingRecordingPen (fontTools) : note chaque trait du dessin ; ramené à 2048 pour comparer deux polices
        traits = tracer(police, glyphes, nom, DecomposingRecordingPen(glyphes))
        return tuple((geste, tuple((round(p[0] * 2048 / unites), round(p[1] * 2048 / unites)) if p else None for p in points)) for geste, points in traits)

    dessins = {}
    for numero, nom in enumerate(police.getGlyphOrder()):
        contour = BoundsPen(glyphes)
        glyphes[nom].draw(contour)
        if contour.bounds is None or contour.bounds[3] - contour.bounds[1] < unites * 0.01:
            dessins[numero] = (" ", ())
            continue
        # une lettre accentuée est souvent faite de deux dessins : "é" = "e" + accent
        morceaux = [valeurs[0] for geste, valeurs in tracer(police, glyphes, nom, RecordingPen()) if geste == "addComponent"]
        dessins[numero] = (forme(nom), tuple(forme(m) for m in morceaux) if len(morceaux) == 2 else ())
    return dessins


def reparer(pdf, noter=None):
    # vient de l'extérieur : un PDF ouvert avec pymupdf
    # détermine ici : pour chaque page, {position d'une lettre: la bonne lettre}, seulement pour les polices abîmées
    # les pages sont corrigées une par une, à la demande : garder toutes les lettres de 595 pages prenait 1,7 Go de mémoire
    pymupdf.TOOLS.set_subset_fontnames(True) # deux morceaux d'Arial ont alors deux noms différents ("ABCDEF+ArialMT")
    dessins = {}
    for page in pdf:
        for reference, _, _, nom, *_ in page.get_fonts(full=True):
            nom = nom[:31] # get_texttrace coupe les noms de police à 31 lettres
            if nom in dessins:
                continue
            dessins[nom] = {}
            try:
                octets = pdf.extract_font(reference)[3]
                if octets:
                    dessins[nom] = lire_dessins(octets)
            except Exception as e: # une police d'un autre format : on garde le texte donné par le PDF
                logging.info(f"police {nom} non analysée : {e}")

    # 1. TOUTES LES LETTRES DU DOCUMENT : (police, numéro du dessin) -> le code annoncé par le PDF
    codes = {}
    for page in pdf:
        for morceau in page.get_texttrace():
            for code, numero, *_ in morceau["chars"]:
                codes[(morceau["font"], numero)] = code

    # 2. LE VOTE : pour chaque forme, combien de polices disent "A", combien disent "!"
    votes = collections.defaultdict(lambda: collections.defaultdict(set))
    morceaux_de = {}
    for (police, numero), code in codes.items():
        forme, morceaux = dessins.get(police, {}).get(numero, (None, ()))
        if forme and forme != " " and morceaux:
            morceaux_de[forme] = morceaux
        if forme and forme != " " and code not in (0, 65533): # 65533 : "lettre inconnue"
            votes[forme][chr(code)].add(police)

    def elue(forme, saines=None):
        compte = {lettre: len(polices if saines is None else polices & saines) for lettre, polices in votes[forme].items()} if forme in votes else {}
        return max(compte, key=compte.get) if compte and max(compte.values()) else None

    # 3. LES POLICES SAINES : celles d'accord avec le vote ; on recommence, en ne laissant plus voter les abîmées
    saines = None
    for _ in range(4):
        accords = collections.defaultdict(list)
        for (police, numero), code in codes.items():
            forme = dessins.get(police, {}).get(numero, (None, ()))[0]
            if forme and forme != " ":
                accords[police].append(elue(forme, saines) == chr(code))
        saines = {police for police, liste in accords.items() if sum(liste) / len(liste) >= PART_SAINE}
    abimees = {police for police in accords if police not in saines}
    if noter is not None: # seulement pour construire la mémoire : les lettres de chaque forme, dites par les polices saines
        for forme in votes:
            for lettre, polices in votes[forme].items():
                noter[empreinte_du_dessin(forme)][lettre] += len(polices & saines)
    if not abimees:
        return [{} for _ in pdf], set()

    # le document passe d'abord ; la mémoire ne sert que pour les lettres qu'il ne permet pas de retrouver
    formes = {f for (police, numero) in codes for f in [dessins.get(police, {}).get(numero, (None, ()))[0]] if f and f != " "}
    dictionnaire = {forme: elue(forme, saines) or MEMOIRE.get(empreinte_du_dessin(forme)) for forme in formes}
    # 4. LES LETTRES ACCENTUÉES RARES : "É" = le dessin de "E" + l'accent déjà vu dans "é"
    bases, accents = {}, {}
    for forme, (base, accent) in morceaux_de.items():
        # NFD (unicodedata) : sépare la lettre et son accent, "é" ----> "e" + accent ; NFC les recolle
        separee = unicodedata.normalize("NFD", dictionnaire.get(forme) or "")
        if len(separee) == 2:
            bases[base], accents[accent] = separee

    def retrouver(police, numero):
        forme, morceaux = dessins[police].get(numero, (" ", ()))
        if forme == " ":
            return " "
        if dictionnaire.get(forme):
            return dictionnaire[forme]
        if morceaux and morceaux[1] in accents:
            lettre = dictionnaire.get(morceaux[0]) or bases.get(morceaux[0])
            composee = unicodedata.normalize("NFC", lettre + accents[morceaux[1]]) if lettre else ""
            if len(composee) == 1:
                return composee
        return ILLISIBLE

    def corriger_la_page(page):
        corrections = {}
        for morceau in page.get_texttrace():
            for code, numero, origine, _ in morceau["chars"]:
                # même dans une police saine, une lettre peut n'avoir aucun code (65533)
                if morceau["font"] in abimees or code == 65533 and dessins.get(morceau["font"]):
                    corrections[position(origine)] = retrouver(morceau["font"], numero)
        return corrections
    return (corriger_la_page(page) for page in pdf), abimees # des parenthèses : chaque page n'est calculée qu'au moment où on la demande


def position(origine):
    return round(origine[0], 1), round(origine[1], 1)


def lire_lettres(page, corrections):
    # vient de l'extérieur : une page et ses corrections (une case de la liste rendue par reparer)
    # détermine ici : les lettres visibles, par paragraphe : [[{c, x0, y0, x1, y1, taille}]]
    # TEXT_CLIP : les lettres cachées (hors du cadre où la page a été collée) ne comptent pas
    blocs = []
    for bloc in page.get_text("rawdict", flags=pymupdf.TEXT_CLIP | pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]:
        lettres = []
        for ligne in bloc.get("lines", []):
            for morceau in ligne["spans"]:
                for lettre in morceau["chars"]:
                    x0, y0, x1, y1 = lettre["bbox"]
                    lettres.append({"c": corrections.get(position(lettre["origin"]), lettre["c"]).replace("\ufffd", ILLISIBLE), "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                                    "base": lettre["origin"][1], "taille": morceau["size"]})
        if lettres:
            blocs.append(lettres)
    return blocs


def assembler(lettres):
    # vient de l'extérieur : des lettres avec leur place
    # détermine ici : le texte, ligne par ligne (un petit "er" en hauteur reste sur sa ligne)
    lignes = []
    for lettre in sorted(lettres, key=lambda l: (l["base"], l["x0"])):
        if lignes and lettre["base"] - lignes[-1][-1]["base"] < 1 or lignes and lettre["base"] - lignes[-1][0]["base"] < lettre["taille"] * 0.55:
            lignes[-1].append(lettre)
        else:
            lignes.append([lettre])
    texte = []
    for ligne in lignes:
        ligne.sort(key=lambda l: l["x0"])
        mots, fin = "", None
        for lettre in ligne:
            if fin is not None and lettre["x0"] - fin > lettre["taille"] * 0.18:
                mots += " " # un vide entre deux lettres : un espace que le PDF n'a pas écrit
            mots += lettre["c"]
            fin = lettre["x1"]
        mots = " ".join(mots.split())
        if mots.startswith(ILLISIBLE + " "): # au début d'une ligne, c'est une puce de liste
            mots = "- " + mots[2:]
        if mots:
            texte.append(mots)
    return "\n".join(texte)
