# Choix métier et limites

Un choix métier : une décision sur ce que l'application doit faire avec les données ou la question, que Python n'impose pas.
Règle : chaque nouveau choix est commenté à l'endroit du code, puis ajouté ici.
État du code au 23/12/2026.

## À corriger en priorité (le résultat peut être faux ou perdu)

| Problème | Exemple | Où | Vérifié |
|---|---|---|---|
| Le nettoyage supprime des lignes courtes qui ne diffèrent que par les chiffres | trois pages avec « Montant : 500 FCFA », « 900 », « 700 » : les trois lignes disparaissent | `app/documents/nettoyage.py`, `forme` | par un essai |
| Un fichier déplacé ou supprimé après le dépôt provoque une erreur non rattrapée | | `app/bdd/depot.py`, `recuperer_infos_dataset` | en lisant le code |
| Une question d'exemple de l'accueil n'a pas de réponse | « Montant total proposé par soumissionnaire ? » : les montants sont du texte, et la somme par groupe n'est pas calculée | `static/index.html`, `EXEMPLES` | en lisant le code |

## La question et le LLM

| Choix | Où | Limite |
|---|---|---|
| Question de 500 caractères au maximum, jamais vide | `config.py`, `controle_question.py` | la valeur est écrite deux fois (aussi dans `index.html`) |
| Le LLM ne calcule jamais : il écrit une spec, le programme calcule | `llm/prompt_llm.py` | |
| Le LLM reçoit la question et le catalogue (noms, source, période, colonnes, description), jamais les lignes | `bdd/depot.py`, `recuperer_catalogue` | il ne sait pas quelles valeurs contient une colonne |
| Le journaliste peut choisir un dataset, sinon le LLM choisit | `main.py` | |
| Le LLM peut refuser : aucun dataset, ambiguïté, croisement de datasets, cause, prévision, autre analyse | `llm/prompt_llm.py` | sa raison est coupée à 300 caractères |
| 3 essais au maximum ; une spec fausse est renvoyée au LLM avec l'erreur | `orchestrateur.py` | |
| Au moins 2 specs fausses sur 3 : « reformulez ». Sinon : « réessayez plus tard » | `orchestrateur.py` | |
| Quota atteint ou erreur de clé : arrêt immédiat, sans nouvel essai | `orchestrateur.py` | |
| Modèle gratuit d'OpenRouter, 30 secondes d'attente, 500 tokens (morceaux de mots) | `config.py`, `llm/appel_llm.py` | le modèle réellement appelé peut changer |

## La validation de la spec d'analyse

| Choix | Où | Limite |
|---|---|---|
| Trois familles : un chiffre, un classement, une évolution | `modele_spec.py` | ni comparaison, ni distribution, ni valeurs anormales |
| Aucun champ en trop, aucune conversion de type (« 5 » n'est pas 5) | `modele_spec.py` | |
| Le LLM ne peut citer qu'un dataset et des colonnes qui existent | `validation/controle_spec.py` | |
| Somme et moyenne : nombres. Min et max : nombres ou dates. Compter : tout | `modele_spec.py` | |
| Les opérateurs permis dépendent du type de la colonne | `modele_spec.py` | |
| Un classement exige un groupe et un sens ; une évolution exige une colonne de date et une période | `validation/controle_spec.py` | |
| Tout ce qui n'est ni nombre ni date est traité comme du texte | `modele_spec.py`, `type_de_colonne` | un seul « 2 mois /lot » rend toute la colonne texte |

## Le calcul

| Choix | Où | Limite |
|---|---|---|
| Comparaison de textes sans majuscules ni espaces au bord | `calculateur.py`, `simplifier` | les accents et la ponctuation comptent : « C.H.U. » et « CHU » restent différents |
| Une case vide ne respecte aucun filtre, même « différent de » | `calculateur.py`, `appliquer_filtre` | |
| Compter une colonne = compter ses cases remplies | `calculateur.py` | |
| Somme ou moyenne d'une colonne vide : « aucune valeur », pas 0 | `calculateur.py`, `agreger` | rien n'indique combien de cases étaient vides |
| Les groupes gardent la première écriture rencontrée ; une case vide devient « (non renseigné) » | `calculateur.py` | |
| Classement du plus grand au plus petit si rien n'est demandé | `calculateur.py` | avec une limite, les ex aequo sont coupés selon l'ordre du fichier |
| Pas de somme, moyenne, min ou max par groupe, ni d'évolution | `calculateur.py` | la validation les accepte, le calcul les refuse ensuite |
| Si le calcul plante, on rend quand même la spec et la provenance | `main.py` | |

## Le dépôt

| Choix | Où | Limite |
|---|---|---|
| Le fichier d'origine n'est jamais modifié ; son empreinte (sha256) est vérifiée avant de répondre | `bdd/depot.py` | |
| Un nouveau fichier = une nouvelle version, l'ancienne est gardée | `bdd/depot.py` | les calculs prennent toujours la dernière |
| Le même fichier et la même feuille ne sont pas déposés deux fois pour un dataset | `bdd/depot.py` | |
| Les colonnes totalement vides sont enlevées, un fichier sans ligne est refusé | `contexte.py` | |
| Un fichier qui ne finit pas par .xlsx est lu comme un CSV | `contexte.py`, `calculateur.py` | un .xls serait mal lu |
| SQLite par défaut, PostgreSQL si `URL_BDD` est rempli | `config.py` | |

## Les documents (PDF)

| Choix | Où | Limite |
|---|---|---|
| PDF protégé ou sans texte : refusé | `documents/extraction.py`, `bdd/depot_documents.py` | les scans ne sont pas lus |
| Mot coupé en fin de ligne recollé | `documents/nettoyage.py` | « porte-monnaie » coupé devient « portemonnaie » |
| Un paragraphe court (150 caractères au plus) présent sur au moins la moitié des pages (à partir de 3) est un en-tête ou un pied de page | `documents/nettoyage.py`, `config.py` | voir « À corriger en priorité » |
| Morceaux de 1000 caractères au maximum, jamais à cheval sur deux pages, pour citer la page | `documents/decoupage.py` | une phrase peut être séparée de sa suite à la page suivante |

## Le constructeur de dataset

| Choix | Où | Limite |
|---|---|---|
| Liste fermée d'opérations : `cast` et `convert_unit` pour l'instant | `modele_transformation.py` | 9 opérations du cahier des charges manquent |
| Les opérations s'exécutent dans l'ordre de la liste ; un mauvais ordre est refusé, pas corrigé | `validation/controle_transformation.py` | |
| `convert_unit` exige une colonne de texte, car il cherche le mot de l'unité dans les cases | `validation/controle_transformation.py` | ne sait pas convertir une colonne de nombres (ex : FCFA en millions) |
| Une case sans le mot de l'unité reste inchangée | `constructeur.py`, `convertir_case` | |
| `cast` vers numérique : la case doit contenir seulement un nombre bien écrit, sinon case vide et message | `constructeur.py`, `convertir_type` | « 5 000 FCFA » donne vide : il faut d'abord enlever l'unité avec `convert_unit` (facteur 1) |
| `cast` vers date : jour avant le mois ; formes `03/04/2026`, `03-04-2026`, `2026-04-03` | `constructeur.py`, `convertir_type` | « 3 avril 2026 » n'est pas lue |
| On prend le nombre juste avant l'unité ; zéro ou plusieurs : case vide et message pour la trace. Un espace entre groupes de 3 chiffres est lu comme séparateur de milliers (« 1 000 » = 1000, donc « lot 2 100 mois » = 2100 : on lit ce qui est écrit). Un nombre mal écrit (« 1 00 », « 1.000 ») donne une case vide, une fourchette aussi (« 2 à 3 mois », « 2-3 mois ») | `constructeur.py`, `convertir_case` | « lot 1 - 3 mois » est pris pour une fourchette ; « 2 jusqu'à 3 mois » n'est pas reconnu et donne 90 |
| Une case qui résiste est signalée avec le numéro de l'opération et de la ligne ; « ligne 1 » est la première ligne sous les titres | `constructeur.py`, `appliquer_transformations` | ce n'est pas le numéro de ligne affiché par Excel |
| `handle_missing` / `fill_merged` : on recopie seulement dans les cellules fusionnées du fichier Excel ; une autre case vide est signalée | `constructeur.py`, `lire_fusions` | Excel seulement, titres sur la ligne 1 ; à faire avant toute opération qui enlèverait des lignes |
| `split` (séparer une colonne en deux) est ajouté à la liste d'opérations du document d'architecture ; la colonne d'origine est gardée | `modele_transformation.py`, `constructeur.py` | |
| `split` : des tirets seuls ou « NEANT » donnent deux cases vides, sans signalement | `constructeur.py`, `separer_case` | |
| `split` : guillemets enlevés ; un retour à la ligne ou une tabulation devient un espace | `constructeur.py`, `separer_case` | le `cast` seul ne fait pas ce nettoyage : « 6 459 / 500 » coupé sur deux lignes y est refusé |
| `split` : sans les deux valeurs (ex : un seul montant), les deux cases restent vides et sont signalées | `constructeur.py`, `separer_case` | la somme des colonnes minimum et maximum ne compte pas les montants seuls |
| `split` : « Mini … Max … » est aussi reconnu, quel que soit le séparateur demandé | `constructeur.py`, `separer_case` | écrit pour des montants (mots « min », « max », « HTVA », « TTC ») |
| `split` : un minimum HTVA avec un maximum TTC donne deux cases vides, signalées | `constructeur.py`, `separer_case` | |
| Le facteur est écrit dans la demande (1 mois = 30 jours) | `modele_transformation.py` | approximation : un mois ne fait pas toujours 30 jours |

## L'interface

| Choix | Où | Limite |
|---|---|---|
| Les discussions restent dans le navigateur, jamais envoyées au serveur | `static/index.html` | perdues si on change d'appareil |
| Une discussion porte sur un seul choix de données | `static/index.html` | |
| « Dire mon sujet » compare les mots du sujet aux titres des datasets | `static/index.html`, `recommander` | ce n'est pas une recherche dans les données |
| La citation reprend les 12 premiers caractères de l'empreinte | `static/index.html`, `ecrire_citation` | |
| « Fichier vérifié » est mémorisé après une réponse | `static/index.html`, `memoriser_empreinte` | le fichier a pu changer depuis |
| 10 barres affichées, puis « Voir les autres » | `static/index.html` | |
| Le conseil affiché pour une question refusée parle d'« explication » | `static/index.html`, `ce_qui_manque` | faux : ce refus concerne une question vide ou trop longue |

## La jointure

| Choix | Où | Limite |
|---|---|---|
| Toutes les lignes du dataset modifié sont gardées, les non reliées sont signalées | `constructeur.py`, `joindre` | |
| Les numéros sont comparés sans espaces, sans majuscules et sans le « N° » du début ; les cases ne sont pas modifiées | `constructeur.py`, `nettoyer_cle` | une faute de saisie dans un numéro empêche la liaison |
| Un numéro présent plusieurs fois en face : la ligne n'est pas reliée | `constructeur.py`, `joindre` | |
| Une colonne ajoutée dont le nom existe déjà reçoit « (jointure) » | `constructeur.py`, `joindre` | |

## La sauvegarde et le journal

| Choix | Où | Limite |
|---|---|---|
| Le résultat devient un nouveau dataset, l'original n'est jamais remplacé | `sauvegarde.py`, `nom_reserve` | |
| Les résultats sont rangés dans `data/derives/`, non envoyé sur GitHub | `sauvegarde.py`, `.gitignore` | le journal n'existe que dans la base locale |
| Un fichier absent ou modifié depuis son dépôt n'est jamais transformé | `sauvegarde.py`, `lire_tableau` | |
| Les mêmes opérations sur les mêmes fichiers ne sont pas enregistrées deux fois | `sauvegarde.py`, `numero_deja_fait` | après une correction d'une règle de lecture dans le code, il faut un autre nom de dataset |
| Le journal note les opérations, les cases qui ont résisté, la version et l'empreinte de chaque fichier utilisé | table `transformation` | il ne note pas la version du code |
| La réponse de la route montre au maximum 50 cases qui ont résisté | `main.py`, `MAX_PROBLEMES_AFFICHES` | les autres se lisent dans la base |
| Le dataset construit entre dans le catalogue comme les autres | `sauvegarde.py` | le LLM voit l'original et le dataset construit, il peut choisir l'un ou l'autre |

## Limites vues en essayant 10 fichiers de la revue (23/12/2026)

Les règles ont d'abord été écrites à partir d'un seul fichier (`SEGUERIM_2895.xlsx`).

| Constat | Exemple | Effet |
|---|---|---|
| Fautes de saisie dans les noms des feuilles et des colonnes | « SOMISSIONNNAIRE », « Numéro du maché » | sans effet sur la demande : elle nomme la colonne telle qu'elle est écrite dans le fichier |
| Le numéro du marché est préfixé « N° » dans une feuille et pas dans l'autre | « N°2024-004/CC/DAAF/SMP » | pris en charge : `join` ignore le « N° » |
| Le numéro est écrit une fois par groupe sans cellules fusionnées | fichiers 4160, 4066, 4113 | beaucoup de lignes restent sans numéro, signalées |
| La colonne du numéro est entièrement vide | fichier 4199 | jointure impossible |
| Minimum et maximum sur des lignes ou cellules séparées | « mini: 19 084 600 » puis « maxi: 30 206 925 » | `split` ne les sépare pas |
| Deux montants qui sont HTVA et TTC, pas minimum et maximum | « 59 296 000 HTVA / 69 969 280 TTC » | ne pas les traiter comme une paire min/max |
| Minimum et maximum séparés par une tabulation | « 4 761 500    11 467 000 » | non séparés, signalés |
| Unité écrite après le montant | « 18 791 500 TTC » | `split` et `cast` refusent la case |
| Autres façons de dire « pas de valeur » | « − », « / », « RAS », « Non évalué » | signalées |
| Délai écrit en lettres avec le nombre entre parenthèses | « soixante (60) jours » | seulement 43 délais convertis sur 138 |
