#sert a lire un PDF et a sortir le texte de chaque page, en paragraphes bruts (pas encore nettoyes)
import logging
import pymupdf # la bibliotheque qui sait lire un PDF (PyMuPDF)

from app.documents.polices import assembler, lire_lettres, reparer


def extraire_pages(chemin):
    # vient de l'exterieur : chemin du PDF
    # determine ici : le titre inscrit dans le PDF, et pour chaque page la liste de ses paragraphes bruts
    try:
        with pymupdf.open(chemin) as pdf: # le with ferme le fichier tout seul a la fin
            if pdf.needs_pass: # PDF protege par un mot de passe : impossible de le lire
                logging.error(f"le PDF {chemin} est protege par un mot de passe")
                return {"code": "clarification", "message": "ce PDF est protégé par un mot de passe"}

            corrections, abimees = reparer(pdf) # les polices mal encodees : "!"#$%" redevient du vrai texte
            if abimees:
                logging.info(f"{chemin} : {len(abimees)} polices mal encodees, texte retrouve")

            pages = []
            for numero, (page, correction) in enumerate(zip(pdf, corrections), start=1): # numero = 1 pour la 1re page, comme dans un lecteur PDF
                if correction: # seulement les pages abimees : on reconstruit leurs paragraphes lettre par lettre
                    paragraphes = [assembler(bloc) for bloc in lire_lettres(page, correction)]
                    pages.append({"page": numero, "paragraphes": paragraphes})
                    continue
                paragraphes = []
                for bloc in page.get_text("blocks"): # un bloc = un morceau de texte d'un seul tenant (paragraphe, titre...)
                    # un bloc est un tuple : (x0, y0, x1, y1, texte, numero_du_bloc, type). Type 0 = texte, 1 = image
                    if bloc[6] == 0:
                        paragraphes.append(bloc[4])
                pages.append({"page": numero, "paragraphes": paragraphes}) # une page scannee (que des images) a une liste vide

            titre_pdf = (pdf.metadata or {}).get("title") or "" # le titre n'est pas toujours rempli dans un PDF
            # choix metier : un titre comme "Resultats.qxd" est le fichier de travail du graphiste, pas un titre
            if titre_pdf.lower().endswith((".qxd", ".indd", ".doc", ".docx", ".pdf", ".xls", ".xlsx", ".pptx")):
                titre_pdf = ""

    except pymupdf.FileNotFoundError as e:
        logging.error(f"PDF introuvable dans {chemin} , erreur:{e}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}
    except PermissionError as e:
        logging.error(f"je n'ai pas la permision pour ouvrir {chemin}, erreur:{e}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}
    except pymupdf.FileDataError as e: # fichier vide, qui n'est pas un PDF, ou abime
        logging.error(f"{chemin} n'est pas un PDF lisible , erreur:{e}")
        return {"code": "clarification", "message": "ce fichier n'est pas un PDF lisible"}

    return {"code": "succes", "titre_pdf": titre_pdf, "pages": pages}


if __name__ == "__main__":
    import os
    import tempfile

    def fabriquer_pdf(chemin, pages): # pages : une liste, un element par page. Chaque page = la liste de ses paragraphes
        pdf = pymupdf.open() # un PDF neuf, vide
        for paragraphes in pages:
            page = pdf.new_page()
            for i, texte in enumerate(paragraphes):
                haut = 72 + 120 * i # chaque paragraphe dans sa propre zone, pour qu'ils forment des blocs separes
                page.insert_textbox(pymupdf.Rect(72, haut, 520, haut + 100), texte, fontsize=11)
        pdf.save(chemin)
        pdf.close()

    def voir(resultat): # une ligne lisible : le code, puis le nombre de paragraphes de chaque page (ou le message)
        if resultat["code"] == "succes":
            return resultat["code"], [len(p["paragraphes"]) for p in resultat["pages"]]
        return resultat["code"], resultat["message"]

    with tempfile.TemporaryDirectory() as dossier: # un dossier temporaire, supprime a la fin : on ne touche pas a tes fichiers
        valide = os.path.join(dossier, "valide.pdf")
        fabriquer_pdf(valide, [["Premier paragraphe.", "Deuxieme paragraphe."], ["Page deux."]])
        print("1. PDF de 2 pages        ->", voir(extraire_pages(valide)), "(attendu : succes, [2, 1])")

        avec_blanche = os.path.join(dossier, "avec_blanche.pdf")
        fabriquer_pdf(avec_blanche, [["Du texte."], []])
        print("2. page sans texte       ->", voir(extraire_pages(avec_blanche)), "(attendu : succes, [1, 0])")

        print("3. PDF introuvable       ->", voir(extraire_pages(os.path.join(dossier, "absent.pdf"))), "(attendu : indisponible)")

        vide = os.path.join(dossier, "vide.pdf")
        open(vide, "wb").close() # un fichier de 0 octet
        print("4. fichier vide          ->", voir(extraire_pages(vide)), "(attendu : clarification)")

        faux = os.path.join(dossier, "faux.pdf")
        with open(faux, "w") as f:
            f.write("ceci n'est pas un PDF")
        print("5. texte nomme .pdf      ->", voir(extraire_pages(faux)), "(attendu : clarification)")

        protege = os.path.join(dossier, "protege.pdf")
        pdf = pymupdf.open()
        pdf.new_page().insert_text((72, 72), "secret")
        pdf.save(protege, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="mdp", owner_pw="mdp")
        pdf.close()
        print("6. PDF avec mot de passe ->", voir(extraire_pages(protege)), "(attendu : clarification)")
