#point d'entree de l'API
from fastapi import FastAPI
from app.bdd.depot import lister_datasets

app = FastAPI()

@app.get("/datasets") # une requete GET sur /datasets appelle cette fonction
#« quand quelqu'un envoie un GET sur l'adresse /datasets,fastApi appelle la fonction juste en dessous »
def liste_datasets():
    return lister_datasets()
