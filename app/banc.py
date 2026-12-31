#banc d'essai : des questions fixes avec leurs réponses attendues. Lancer le serveur, puis dans un 2e terminal : python -m app.banc
# les attentes de banc/questions.json sont calculées à part sur le fichier Excel et relues sur le PDF, pas recopiées des réponses de l'application
import json
import re
import sys
import time

import requests

ADRESSE = "http://127.0.0.1:8000"
FICHIER = "banc/questions.json"
PAUSE_SECONDES = 3 # le modèle gratuit limite le nombre de questions par minute


def juger(cas, statut, corps):
    # vient de l'extérieur : le cas attendu, le code HTTP et le corps de la réponse
    # détermine ici : ("REUSSI" | "RATE" | "PAS TESTE", explication)
    code = corps.get("code")
    if statut in (401, 429) or statut >= 500 or code == "indisponible":
        return "PAS TESTE", f"service indisponible ou quota atteint (HTTP {statut})"
    texte = corps.get("reponse") or corps.get("message") or ""
    if code != cas["code"]:
        return "RATE", f"code « {code} » au lieu de « {cas['code']} » : {texte[:200]}"
    if "valeurs" in cas:
        resultat = corps.get("resultat") or {}
        lignes = resultat.get("lignes")
        trouvees = [l.get("valeur_calculee") for l in lignes] if lignes and "valeur_calculee" in lignes[0] else [resultat.get("valeur_calculee")] # sans groupe, le chiffre est à part
        if not all(isinstance(v, (int, float)) for v in trouvees) or len(trouvees) != len(cas["valeurs"]) \
                or any(abs(a - b) > 0.01 for a, b in zip(sorted(trouvees), sorted(cas["valeurs"]))):
            return "RATE", f"valeurs {trouvees} au lieu de {cas['valeurs']} ; compris : {texte[:200]}"
    serre = re.sub(r"\s+", "", texte) # « 1 108 666 455 » doit être trouvé quels que soient les espaces
    manquants = [m for m in cas.get("contient", []) if m not in serre]
    if manquants:
        return "RATE", f"absent de la réponse : {manquants} ; réponse : {texte[:200]}"
    return "REUSSI", ""


def trouver(liste, champ, nom, cle):
    # détermine ici : le numéro de l'élément dont le champ est ce nom (dataset) ou le contient (document), sinon None
    for element in liste:
        if element.get(champ) == nom or (cle == "document_id" and nom in str(element.get(champ))):
            return element.get(cle, element.get("id"))
    return None


def lancer(cas_prevus, lire, envoyer, pause=PAUSE_SECONDES):
    # vient de l'extérieur : les cas, et comment lire et envoyer au serveur
    # détermine ici : [(nom du cas, verdict, explication)]
    datasets, documents = lire("/datasets"), lire("/documents")
    resultats = []
    for cas in cas_prevus:
        corps = {"question": cas["question"]}
        if "document" in cas:
            route, numero = "/documents/question", trouver(documents, "titre", cas["document"], "document_id")
            corps["document_id"] = numero
        else:
            route, numero = "/question", trouver(datasets, "dataset", cas["dataset"], "dataset_id")
            corps["dataset_id"] = numero
        if numero is None:
            verdict, explication = "PAS TESTE", "dataset ou document absent du dépôt"
        else:
            try:
                verdict, explication = juger(cas, *envoyer(route, corps))
            except (requests.exceptions.RequestException, ValueError) as e:
                verdict, explication = "PAS TESTE", f"pas de réponse lisible : {e}"
        print(f"{verdict:9}  {cas['nom']}" + (f"\n           {explication}" if explication else ""), flush=True)
        resultats.append((cas["nom"], verdict, explication))
        time.sleep(pause)
    return resultats


def lire_serveur(route):
    return requests.get(ADRESSE + route, timeout=30).json()


def envoyer_serveur(route, corps):
    r = requests.post(ADRESSE + route, json=corps, timeout=300)
    return r.status_code, r.json()


if __name__ == "__main__":
    with open(FICHIER, encoding="utf-8") as f:
        cas_prevus = json.load(f)
    try:
        resultats = lancer(cas_prevus, lire_serveur, envoyer_serveur)
    except requests.exceptions.ConnectionError:
        raise SystemExit("Le serveur ne répond pas : lance d'abord « uvicorn main:app » dans un autre terminal.")
    compte = {v: sum(1 for r in resultats if r[1] == v) for v in ("REUSSI", "RATE", "PAS TESTE")}
    print(f"\n{compte['REUSSI']} réussis, {compte['RATE']} ratés, {compte['PAS TESTE']} pas testés, sur {len(resultats)}")
    sys.exit(1 if compte["RATE"] else 0)
