
import pandas as pd
import logging


def construire_contexte(chemin):
    try:
        df = pd.read_csv(chemin)


    except FileNotFoundError as e: #
        logging.error(f"fichier introuvable dans {chemin} , erreur:{e}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}
    except PermissionError as e:
        logging.error(f"je n'ai pas la permision pour ouvrir{chemin}, erreur:{e}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}
    except UnicodeDecodeError as e:
        logging.error(f"erreur decodage de {chemin}, erreur:{e}")
        return {"code": "indisponible", "message": "service momentanément indisponible"}
    except pd.errors.EmptyDataError as e: #exception pandas pour fichier vide
        logging.error(f"fichier {chemin} est vide , erreur:{e}")
        return {"code":"indisponible","message":"service momentanément indisponible"}

    if df.empty: # reponds a : le df est vide, true ou false
        logging.error(f"fichier {chemin} est vide, il n'ya que l'en tete ")
        return {"code":"indisponible","message":"service momentanément indisponible"}

    contexte = {
        "colonnes": {col: str(type_) for col, type_ in df.dtypes.items()}, # Sous forme de dict car y'a deux valeurs a afficher , colonne et type

        # dtype contient colonne :type et parcours sans item recup que colonne .  .items permet de regrouper les 2 et les rendre accessibles
        "echantillon": df.head(3).to_dict(orient="records"),  # orient=records permet d'afficher ligne par ligne
    }

    return {"code": "succes", "contexte": contexte}


if __name__ == "__main__":
    print(construire_contexte("data/marche.csv")) # test fichier valide
    print(construire_contexte("data/vide.csv")) # fichier vide
    print( construire_contexte("data/videss.csv") ) # fichier introuvable
    print( construire_contexte("data/entete_seul.csv") ) #fichier avec en tete seulement