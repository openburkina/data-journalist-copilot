#sert a nettoyer le texte extrait d'un PDF : espaces, mots coupes, en-tetes et pieds de page qui se repetent
import re
import unicodedata
from app.config import SEUIL_REPETITION, MIN_PAGES_REPETITION, LONGUEUR_MAX_REPETE


def normaliser(texte):
    # vient de l'exterieur : le texte brut d'un paragraphe (avec ses retours a la ligne)
    # determine ici : le meme texte sur une seule ligne, avec des espaces propres
    texte = unicodedata.normalize("NFKC", texte) # ramene les caracteres speciaux a leur forme simple (ligature ﬁ -> fi, espace insecable -> espace)
    texte = texte.replace("­", "").replace("​", "") # caracteres invisibles qui genent la recherche
    # LIMITE : "porte-monnaie" coupé en fin de ligne devient "portemonnaie"
    texte = re.sub(r"([A-Za-zÀ-ÿ])-\s*\n\s*([a-zà-ÿ])", r"\1\2", texte) # mot coupe en fin de ligne : "informa-\ntique" -> "informatique"
    texte = re.sub(r"\s+", " ", texte) # retours a la ligne et espaces multiples -> un seul espace
    return texte.strip()


# LIMITE à corriger : des paragraphes courts qui ne diffèrent que par les chiffres (ex : des montants) sont pris pour un pied de page et supprimés
def forme(paragraphe):
    # un paragraphe sans ses chiffres, pour reconnaitre que "Page 3 sur 12" et "Page 4 sur 12" sont le meme pied de page
    return re.sub(r"\d+", "#", paragraphe).lower()


def nettoyer_pages(pages):
    # vient de l'exterieur : les pages sorties de extraire_pages
    # determine ici : les memes pages, avec des paragraphes propres et sans les en-tetes / pieds de page repetes
    propres = []
    for page in pages:
        paragraphes = [normaliser(p) for p in page["paragraphes"]]
        propres.append({"page": page["page"], "paragraphes": [p for p in paragraphes if p]}) # on enleve les paragraphes devenus vides

    if len(propres) >= MIN_PAGES_REPETITION: # en dessous, impossible de savoir ce qui se repete
        nombre_de_pages = {} # forme du paragraphe : sur combien de pages elle apparait
        for page in propres:
            for f in {forme(p) for p in page["paragraphes"]}: # un ensemble : repete deux fois sur la meme page, il ne compte qu'une fois
                nombre_de_pages[f] = nombre_de_pages.get(f, 0) + 1
        repetes = {f for f, n in nombre_de_pages.items() if n / len(propres) >= SEUIL_REPETITION}

        for page in propres:
            page["paragraphes"] = [p for p in page["paragraphes"] if not (forme(p) in repetes and len(p) <= LONGUEUR_MAX_REPETE)] # un long paragraphe qui se repete est du vrai contenu, on le garde

    return propres


if __name__ == "__main__":
    def pages_de(*listes): # fabrique des pages a la main : une liste de paragraphes par page
        return [{"page": i + 1, "paragraphes": liste} for i, liste in enumerate(listes)]

    def textes(pages): # pour afficher : les paragraphes de chaque page
        return [p["paragraphes"] for p in pages]

    print("1. mot coupe          ->", repr(normaliser("materiel informa-\ntique livre")), "(attendu : 'materiel informatique livre')")
    print("2. tiret garde        ->", repr(normaliser("appel d'offres-\nType A")), "(attendu : 'appel d'offres- Type A', majuscule apres le tiret : pas un mot coupe)")
    print("3. espaces et lignes  ->", repr(normaliser("  un   texte\nsur  deux\r\nlignes ")), "(attendu : 'un texte sur deux lignes')")
    print("4. ligature           ->", repr(normaliser("le ﬁnancement")), "(attendu : 'le financement')")
    print("5. paragraphe vide    ->", textes(nettoyer_pages(pages_de(["  \n ", "Du texte."]))), "(attendu : [['Du texte.']])")

    trois = pages_de(
        ["Quotidien des marches", "Texte A", "Page 1 sur 3"],
        ["Quotidien des marches", "Texte B", "Page 2 sur 3"],
        ["Quotidien des marches", "Texte C", "Page 3 sur 3"],
    )
    print("6. en-tete et pied    ->", textes(nettoyer_pages(trois)), "(attendu : [['Texte A'], ['Texte B'], ['Texte C']])")

    deux = pages_de(["Quotidien des marches", "Texte A"], ["Quotidien des marches", "Texte B"])
    print("7. seulement 2 pages  ->", textes(nettoyer_pages(deux)), "(attendu : rien n'est enleve)")

    long_texte = "Article de loi " + "x" * 200 # plus long que LONGUEUR_MAX_REPETE
    longs = pages_de([long_texte, "A"], [long_texte, "B"], [long_texte, "C"])
    print("8. long paragraphe    ->", [len(p["paragraphes"]) for p in nettoyer_pages(longs)], "(attendu : [2, 2, 2], un long paragraphe repete est garde)")

    une_fois = pages_de(["Texte A", "Texte B"], ["Texte C"], ["Texte D"])
    print("9. rien ne se repete  ->", textes(nettoyer_pages(une_fois)), "(attendu : tout est garde)")
