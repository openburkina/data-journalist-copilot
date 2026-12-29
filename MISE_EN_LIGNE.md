# Mettre l'application en ligne

Rien n'est publié tout seul. Ce fichier dit quoi faire le jour où tu décides de le faire.

## Choix conseillé

- **Render** pour l'application (un « Web Service » gratuit).
- **Neon** pour la base PostgreSQL (gratuite, sans date de fin, avec pgvector).

Pourquoi pas la base gratuite de Render : elle est supprimée après 30 jours.
Pourquoi pas Vercel : il refuse par défaut un envoi de plus de 4,5 Mo, et un de tes fichiers en fait 7,9.

Les offres gratuites changent : relis les limites sur les deux sites avant de créer les comptes.

## Ce que l'offre gratuite implique

- 512 Mo de mémoire. Le dépôt de tes 10 fichiers monte à environ 300 Mo : ça tient, avec peu de marge.
- Très peu de processeur : analyser les fichiers prendra plusieurs minutes (une seule fois).
- L'application s'endort après 15 minutes sans visite, et met environ une minute à se réveiller.
- Son disque est effacé à chaque redémarrage : d'où `GARDER_FICHIERS_EN_BASE=1`, qui copie les fichiers dans la base.

## Les étapes

1. **Le code** doit être sur GitHub (ton `git push`).
2. **Neon** : crée un projet, copie l'adresse de connexion (elle commence par `postgresql://`).
3. **Render** : crée un « Web Service » à partir du dépôt GitHub.
   - Build Command : `pip install -r requirements.txt`
   - Start Command : `python -m app.bdd.creer_tables && uvicorn main:app --host 0.0.0.0 --port $PORT`
4. **Les variables** (dans Render, jamais dans le code) :

| Nom | Valeur |
|---|---|
| `URL_BDD` | l'adresse copiée chez Neon |
| `OPENROUTER_API_KEY` | ta clé |
| `MOT_DE_PASSE_ADMIN` | un mot de passe long que tu choisis |
| `GARDER_FICHIERS_EN_BASE` | `1` |
| `QUESTIONS_PAR_HEURE` | `30` |
| `QUESTIONS_PAR_HEURE_PAR_VISITEUR` | `10` |
| `PYTHON_VERSION` | `3.13.5` (les bibliothèques demandent au moins Python 3.12) |

5. Ouvre l'adresse donnée par Render, va dans **Imports**, dépose tes 10 fichiers (le mot de passe est demandé), crée les datasets.
6. Remplis la **fiche** de chaque dataset (description, lien d'origine).

## Vérifier

- Poser une question sans mot de passe : elle répond.
- Essayer de déposer un fichier sans mot de passe : refusé.
- Attendre 20 minutes, rouvrir, poser une question sur un dataset : le chiffre est le même (les fichiers sont revenus de la base).

## Ce que ça ne fait pas

- Un dépôt commencé est perdu si le serveur redémarre pendant l'analyse : il faut redéposer.
- Les données de ton ordinateur ne sont pas copiées : on les redépose en ligne.
- La limite de questions repart à zéro à chaque redémarrage.
- Le modèle gratuit d'OpenRouter a son propre quota : quand il est atteint, les questions sont refusées jusqu'à sa remise à zéro.
