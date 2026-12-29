# qui a le droit d'ajouter des données dans le dépôt, et combien de questions on peut poser en ligne
# les questions et le catalogue restent ouverts à tous ; déposer, transformer ou créer un dataset est protégé
import collections
import hmac
import time
from urllib.parse import unquote

from fastapi import Request

from app.config import MOT_DE_PASSE_ADMIN, QUESTIONS_PAR_HEURE, QUESTIONS_PAR_HEURE_PAR_VISITEUR

# les adresses de l'ordinateur qui fait tourner le serveur
ADRESSES_LOCALES = ("127.0.0.1", "::1")


class AccesRefuse(Exception): # main.py la transforme en réponse {"code", "message"}
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# pour chaque visiteur (et "*" pour tous), l'heure de ses dernières questions ; remis à zéro au redémarrage
QUESTIONS_RECENTES = collections.defaultdict(collections.deque) # deque : une file, on ajoute à droite et on retire à gauche


def limiter_les_questions(request: Request):
    # vient de l'extérieur : la requête
    # détermine ici : rien si la question peut passer, sinon AccesRefuse
    if not QUESTIONS_PAR_HEURE:
        return
    maintenant = time.time()
    # x-forwarded-for : derrière un hébergeur, l'adresse du visiteur est la première de cette liste
    visiteur = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "?")
    files = [(QUESTIONS_RECENTES[visiteur], QUESTIONS_PAR_HEURE_PAR_VISITEUR), (QUESTIONS_RECENTES["*"], QUESTIONS_PAR_HEURE)]
    for file, maximum in files:
        while file and file[0] < maintenant - 3600: # on oublie les questions de plus d'une heure
            file.popleft()
        # LIMITE : l'adresse peut être falsifiée ; la limite pour tous les visiteurs ensemble, elle, ne se contourne pas
        if len(file) >= maximum:
            raise AccesRefuse("quotas_requetes_atteint", "trop de questions en ce moment, réessayez dans une heure")
    for file, _ in files:
        file.append(maintenant)


def exiger_acces(request: Request):
    # vient de l'extérieur : la requête (l'adresse d'où elle vient et l'en-tête X-Mot-De-Passe)
    # détermine ici : rien si elle a le droit de passer, sinon AccesRefuse
    if not MOT_DE_PASSE_ADMIN:
        # choix métier : sans mot de passe défini, seul l'ordinateur du serveur peut ajouter des données
        if request.client and request.client.host in ADRESSES_LOCALES:
            return
        raise AccesRefuse("acces_interdit", "ajout fermé : aucun mot de passe n'est défini sur le serveur")

    recu = unquote(request.headers.get("x-mot-de-passe", "")) # unquote : "%C3%A9" redevient "é"
    # compare_digest : compare en prenant toujours le même temps, on ne peut pas deviner le mot lettre par lettre
    if not hmac.compare_digest(recu.encode(), MOT_DE_PASSE_ADMIN.encode()):
        raise AccesRefuse("mot_de_passe", "mot de passe refusé" if recu else "mot de passe nécessaire")
