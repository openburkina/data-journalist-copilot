#sert a creer la connexion a la BDD
from sqlalchemy import create_engine, text
from app.config import URL_BDD

moteur = create_engine(URL_BDD)
# create_engine(URL_BDD) lit ce texte (URL_BDD) et construit un objet, le moteur, qui contient :
    #le type de base (postgresql) et le pilote, le petit programme qui sait parler à cette base (psycopg2) ;
    #un réservoir de connexions qu'il réutilise au lieu d'en rouvrir une à chaque question.

if __name__ == "__main__":
    with moteur.connect() as connexion: # ouvre la connexion et la ferme toute seule a la fin
        resultat = connexion.execute(text("SELECT 1")) # SELECT 1: la question la plus simple possible a la BDD
        #text(...) sert à dire à SQLAlchemy : « cette chaîne est du SQL brut, envoie-la telle quelle ».
        print("connexion ok, la BDD repond :", resultat.scalar()) # scalar = la premiere valeur recue
