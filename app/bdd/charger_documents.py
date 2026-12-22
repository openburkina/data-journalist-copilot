#sert a deposer les PDF du dossier data/documents dans le depot, on peut le relancer sans danger
import os
from app.bdd.depot_documents import enregistrer_document

DOSSIER = "data/documents" # y mettre les PDF a deposer
SOURCE = "DGCMEF" # qui publie le Quotidien des marches publics
PERIODE = None # a remplir si on la connait, ex: "2020"

if __name__ == "__main__":
    if not os.path.isdir(DOSSIER):
        print("dossier introuvable :", DOSSIER, "-> cree-le et mets-y tes PDF")
    else:
        for nom in sorted(os.listdir(DOSSIER)):
            if nom.lower().endswith(".pdf"): # les autres fichiers du dossier sont ignores
                resultat = enregistrer_document(os.path.join(DOSSIER, nom), SOURCE, periode=PERIODE)
                print(nom, "->", resultat)
