# retrouver les cases des tableaux d'une page de PDF
# un PDF ne contient pas de "tableau" : seulement des lettres et des traits. Une case = les quatre traits qui entourent une lettre
import collections

from app.documents.polices import assembler

EPAISSEUR = 2.5 # un rectangle plus fin que ça (en points) est un trait
TOLERANCE = 1.5 # deux traits à moins de 1,5 point sont le même


def lire_traits(page):
    # vient de l'extérieur : une page
    # détermine ici : les traits horizontaux (y, x0, x1) et verticaux (x, y0, y1)
    horizontaux, verticaux = [], []

    def ajouter(x0, y0, x1, y1):
        if y1 - y0 <= EPAISSEUR and x1 - x0 > 3:
            horizontaux.append(((y0 + y1) / 2, x0, x1))
        elif x1 - x0 <= EPAISSEUR and y1 - y0 > 1:
            verticaux.append(((x0 + x1) / 2, y0, y1))

    for dessin in page.get_drawings():
        if dessin.get("color") is None and dessin.get("fill") is None:
            continue # un tracé sans couleur ne se voit pas
        cadre = dessin["rect"]
        # une forme pleine, simple et épaisse est un bandeau de couleur : ses bords ne sont pas des bordures de case
        if dessin.get("color") is None and len(dessin["items"]) <= 6 and cadre.width > EPAISSEUR and cadre.height > EPAISSEUR:
            continue
        for element in dessin["items"]:
            if element[0] == "l": # une ligne entre deux points
                a, b = element[1], element[2]
                ajouter(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y))
            elif element[0] == "re": # un rectangle fin est un trait ; un grand est un fond de couleur, il ne compte pas
                ajouter(element[1].x0, element[1].y0, element[1].x1, element[1].y1)
    horizontaux, verticaux = recoller(horizontaux), recoller(verticaux)

    # LES SOULIGNÉS (ex : "Date de dépouillement" souligné) : une bordure touche un trait vertical à ses deux bouts, un souligné non
    def touche(x, y):
        return any(abs(v[0] - x) < 3 and v[1] - 3 <= y <= v[2] + 3 for v in verticaux)
    return [h for h in horizontaux if touche(h[1], h[0]) and touche(h[2], h[0])], verticaux


def recoller(traits):
    # vient de l'extérieur : des traits (place, début, fin), souvent dessinés case par case
    # détermine ici : les mêmes, les bouts alignés et qui se touchent réunis en un seul trait
    resultat = []
    for place, debut, fin in sorted(traits, key=lambda t: (round(t[0]), t[1])):
        for trait in reversed(resultat[-60:]):
            if abs(trait[0] - place) < TOLERANCE and debut <= trait[2] + TOLERANCE and fin >= trait[1] - TOLERANCE:
                trait[1], trait[2] = min(trait[1], debut), max(trait[2], fin)
                break
        else: # else d'un for : exécuté si aucun break, donc c'est un nouveau trait
            resultat.append([place, debut, fin])
    return resultat


def lire_cases(page, blocs):
    # vient de l'extérieur : une page et ses lettres (rendues par lire_lettres)
    # détermine ici : les cases qui contiennent du texte : [{x0, y0, x1, y1, texte}], de haut en bas
    horizontaux, verticaux = lire_traits(page)
    par_case = collections.defaultdict(list)
    for lettre in (l for bloc in blocs for l in bloc):
        if lettre["c"].isspace():
            continue
        x, y = (lettre["x0"] + lettre["x1"]) / 2, lettre["base"] - lettre["taille"] * 0.3
        # LES QUATRE TRAITS : le plus proche au-dessus, en dessous, à gauche et à droite de la lettre
        haut = max((t[0] for t in horizontaux if t[0] <= y and t[1] - 1 <= x <= t[2] + 1), default=None)
        bas = min((t[0] for t in horizontaux if t[0] > y and t[1] - 1 <= x <= t[2] + 1), default=None)
        gauche = max((t[0] for t in verticaux if t[0] <= x and t[1] - 1 <= y <= t[2] + 1), default=None)
        droite = min((t[0] for t in verticaux if t[0] > x and t[1] - 1 <= y <= t[2] + 1), default=None)
        if None not in (gauche, droite) and (haut is not None or bas is not None):
            # un tableau coupé par la fin de la page n'a pas toujours son trait du haut ou du bas
            haut, bas = page.rect.y0 if haut is None else haut, page.rect.y1 if bas is None else bas
            par_case[tuple(round(v) for v in (gauche, haut, droite, bas))].append(lettre)

    # deux lettres d'une même case peuvent tomber sur des traits à 1 point près : on réunit ces cases jumelles
    # le bas ne compte pas : une case qui contient un petit tableau a des lettres au-dessus et à côté de lui
    cases = []
    for (x0, y0, x1, y1), lettres in sorted(par_case.items(), key=lambda c: (c[0][1], c[0][0])):
        jumelle = next((c for c in cases if all(abs(a - b) <= 2 for a, b in zip((c["x0"], c["y0"], c["x1"]), (x0, y0, x1)))), None)
        if jumelle:
            jumelle["lettres"] += lettres
            jumelle["y1"] = max(jumelle["y1"], y1)
        else:
            cases.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "lettres": lettres})
    return [{**{k: c[k] for k in ("x0", "y0", "x1", "y1")}, "texte": assembler(c["lettres"])} for c in cases]
