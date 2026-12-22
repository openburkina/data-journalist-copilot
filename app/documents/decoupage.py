#sert a couper le texte nettoye en chunks : des morceaux de texte assez petits pour etre retrouves, et cites avec leur page
import re
from app.config import TAILLE_MAX_CHUNK


def couper_long(texte, taille_max):
    # vient de l'exterieur : un paragraphe, et taille_max (le nombre de caracteres maximum d'un morceau)
    # determine ici : une liste de morceaux, tous de taille_max caracteres au plus. On coupe d'abord entre deux phrases, puis sur un espace
    if len(texte) <= taille_max:
        return [texte]

    phrases = re.split(r"(?<=[.!?;])\s+", texte) # coupe apres un . ! ? ou ; suivi d'un espace
    parties = []
    courante = "" # la partie qu'on est en train de remplir
    for phrase in phrases:
        while len(phrase) > taille_max: # une phrase trop longue a elle seule : on la coupe sur le dernier espace avant taille_max
            if courante:
                parties.append(courante)
                courante = ""
            coupe = phrase.rfind(" ", 0, taille_max + 1) # rfind : le dernier espace, en cherchant de droite a gauche. -1 s'il n'y en a pas
            if coupe <= 0:
                coupe = taille_max # pas d'espace (un mot geant) : on coupe au milieu du mot
            parties.append(phrase[:coupe].strip())
            phrase = phrase[coupe:].strip()

        if not phrase:
            continue
        if courante and len(courante) + 1 + len(phrase) > taille_max: # la phrase ne rentre plus : on ferme la partie
            parties.append(courante)
            courante = phrase
        elif courante:
            courante += " " + phrase
        else:
            courante = phrase

    if courante:
        parties.append(courante)
    return parties


def decouper_page(paragraphes, taille_max):
    # vient de l'exterieur : les paragraphes d'une page, et taille_max
    # determine ici : les chunks de cette page. On colle les paragraphes les uns apres les autres tant que ca rentre
    chunks = []
    courant = "" # le chunk qu'on est en train de remplir
    for paragraphe in paragraphes:
        for partie in couper_long(paragraphe, taille_max): # un paragraphe plus long que taille_max est coupe avant
            if courant and len(courant) + 1 + len(partie) > taille_max: # +1 pour le retour a la ligne entre deux paragraphes
                chunks.append(courant)
                courant = partie
            elif courant:
                courant += "\n" + partie
            else:
                courant = partie
    if courant:
        chunks.append(courant)
    return chunks


def decouper(pages, taille_max=TAILLE_MAX_CHUNK):
    # vient de l'exterieur : les pages nettoyees (sorties de nettoyer_pages), et taille_max (facultative)
    # determine ici : tous les chunks, numerotes dans l'ordre du document. Un chunk ne passe jamais d'une page a l'autre, pour pouvoir citer sa page
    chunks = []
    for page in pages:
        for texte in decouper_page(page["paragraphes"], taille_max):
            chunks.append({"numero": len(chunks) + 1, "page": page["page"], "texte": texte})
    return chunks


if __name__ == "__main__":
    def voir(chunks): # pour afficher : (page, nombre de caracteres) de chaque chunk
        return [(c["page"], len(c["texte"])) for c in chunks]

    court = "a" * 20
    r = decouper([{"page": 1, "paragraphes": [court, court, court]}], taille_max=60)
    print("1. trois paragraphes   ->", voir(r), "(attendu : [(1, 41), (1, 20)] : deux colles, le 3e seul)")

    phrases = "Le marche est attribue. " * 8 # 8 phrases de 23 caracteres
    r = decouper([{"page": 1, "paragraphes": [phrases.strip()]}], taille_max=60)
    print("2. paragraphe long     ->", voir(r), "(attendu : 4 chunks de 47 caracteres, coupes entre deux phrases)")

    r = decouper([{"page": 1, "paragraphes": ["x" * 130]}], taille_max=60)
    print("3. mot geant           ->", voir(r), "(attendu : [(1, 60), (1, 60), (1, 10)])")

    r = decouper([{"page": 1, "paragraphes": ["b" * 40, "c" * 40]}, {"page": 2, "paragraphes": ["d" * 10]}], taille_max=60)
    print("4. deux pages          ->", voir(r), [c["numero"] for c in r], "(attendu : [(1, 40), (1, 40), (2, 10)] [1, 2, 3] : le chunk de la page 2 n'est pas colle a celui de la page 1)")

    print("5. page sans texte     ->", decouper([{"page": 1, "paragraphes": []}, {"page": 2, "paragraphes": ["e" * 5]}], taille_max=60), "(attendu : un seul chunk, de la page 2, numero 1)")
    print("6. aucune page         ->", decouper([]), "(attendu : [])")

    r = decouper([{"page": 1, "paragraphes": ["un", "deux"]}], taille_max=60)
    print("7. retour a la ligne   ->", repr(r[0]["texte"]), "(attendu : 'un\\ndeux')")
