#sert a creer les tables dans la BDD, a lancer une fois
from sqlalchemy import inspect
from app.bdd.connexion import moteur
from app.bdd.models import Base

def creer_tables():
    Base.metadata.create_all(moteur) # cree les tables qui n'existent pas encore, ne touche pas a celles qui existent
    #Base.metadata liste les tables qui heritent de Base
if __name__ == "__main__":
    creer_tables()
    print("tables dans la BDD :", inspect(moteur).get_table_names()) # inspect = regarde ce qui existe vraiment
