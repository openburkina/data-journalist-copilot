#sert a creer les tables dans la BDD, a lancer une fois
import sys
from sqlalchemy import inspect
from app.bdd.connexion import moteur
from app.bdd.models import Base

def creer_tables():
    Base.metadata.create_all(moteur) # cree les tables qui n'existent pas encore, ne touche pas a celles qui existent

def recreer_tables():
    Base.metadata.drop_all(moteur) # ATTENTION : supprime les tables et tout ce qu'elles contiennent
    Base.metadata.create_all(moteur) # puis les recree avec la nouvelle description

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "recreer": # python -m app.bdd.creer_tables recreer
        recreer_tables()
    else:
        creer_tables()
    print("tables dans la BDD :", inspect(moteur).get_table_names()) # inspect = regarde ce qui existe vraiment
