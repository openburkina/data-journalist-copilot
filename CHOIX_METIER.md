# Choix métier et limites

Un choix métier : une décision sur ce que l'application doit faire avec les données ou la question, que Python n'impose pas.
Règle : chaque nouveau choix est commenté à l'endroit du code, puis ajouté ici.
État du code au 24/12/2026.

## À corriger en priorité (le résultat peut être faux ou perdu)

| Problème | Exemple | Où | Vérifié |
|---|---|---|---|
| Le nettoyage supprime des lignes courtes qui ne diffèrent que par les chiffres | trois pages avec « Montant : 500 FCFA », « 900 », « 700 » : les trois lignes disparaissent | `app/documents/nettoyage.py`, `forme` | par un essai |
| Un fichier déplacé ou supprimé après le dépôt provoque une erreur non rattrapée | | `app/bdd/depot.py`, `recuperer_infos_dataset` | en lisant le code |
| Une question d'exemple de l'accueil n'a pas de réponse | « Montant total proposé par soumissionnaire ? » : les montants sont du texte | `static/index.html`, `EXEMPLES` | en lisant le code |
| Une somme ne dit pas combien de lignes n'ont pas de montant | sur les 10 fichiers, 24 903 lignes sur 25 656 n'ont pas de montant hors taxes lu : le total affiché ne porte que sur les autres | `app/calculateur.py`, `app/reponse.py` | par un essai |
| Un même soumissionnaire écrit de deux façons compte pour deux | 7 317 écritures différentes, hors majuscules 6 765 : un classement peut être faux | `app/calculateur.py` (pas d'harmonisation des noms) | par un essai |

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
| Somme, moyenne, min et max ne prennent que les cases remplies de la colonne calculée | `calculateur.py`, `calculer_sur_tableau` | un groupe sans aucune case remplie n'apparaît pas |
| Un classement par groupe se fait sur le chiffre calculé, pas sur le nombre de lignes | `calculateur.py` | une moyenne sur une seule ligne peut arriver en tête |
| Évolution : de la période la plus ancienne à la plus récente, les lignes sans date dans « (non renseigné) » à la fin | `calculateur.py` | |
| Évolution : une période sans aucune ligne n'est pas affichée | `calculateur.py` | un mois vide ne se voit que par son absence |
| Un nombre entier s'affiche sans « .0 » | `calculateur.py`, `ecrire_valeur` | |
| Une colonne de regroupement nommée exactement « nombre », « numeros » ou « valeur_calculee » perd son libellé | `calculateur.py`, `calculer_sur_tableau` | le nom du groupe est écrasé par les champs du même nom |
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
|Question sur un PDF : la citation et la page sont vérifiées, pas le marché concerné. La réponse peut venir d'un autre marché.
## Le constructeur de dataset

| Choix | Où | Limite |
|---|---|---|
| Liste fermée d'opérations : `cast`, `convert_unit`, `handle_missing` (seulement `fill_merged`), `join`, et `split` | `modele_transformation.py` | 7 opérations du cahier des charges manquent |
| Les opérations s'exécutent dans l'ordre de la liste ; un mauvais ordre est refusé, pas corrigé | `validation/controle_transformation.py` | |
| `convert_unit` exige une colonne de texte, car il cherche le mot de l'unité dans les cases | `validation/controle_transformation.py` | ne sait pas convertir une colonne de nombres (ex : FCFA en millions) |
| Une case sans le mot de l'unité reste inchangée | `constructeur.py`, `convertir_case` | |
| `cast` vers numérique : la case doit contenir un nombre bien écrit, seul ou avec les mots reconnus (voir « Les montants et les dates »), sinon case vide et message | `constructeur.py`, `convertir_type` | « 5 000 litres » donne vide : il faut d'abord enlever l'unité avec `convert_unit` (facteur 1) |
| `cast` vers date : jour avant le mois ; `03/04/2026`, `03-04-2026`, `2026-04-03`, ou avec le nom du mois (« vendredi le 12 juillet 2019 ») | `constructeur.py`, `convertir_type` | « 3 avril » sans année n'est pas lu |
| On prend le nombre juste avant l'unité ; zéro ou plusieurs : case vide et message pour la trace. Un espace entre groupes de 3 chiffres est lu comme séparateur de milliers (« 1 000 » = 1000, donc « lot 2 100 mois » = 2100 : on lit ce qui est écrit). Un nombre mal écrit (« 1 00 », « 1.000 ») donne une case vide, une fourchette aussi (« 2 à 3 mois », « 2-3 mois ») | `constructeur.py`, `convertir_case` | « lot 1 - 3 mois » est pris pour une fourchette ; « 2 jusqu'à 3 mois » n'est pas reconnu et donne 90 |
| Une case qui résiste est signalée avec le numéro de l'opération et de la ligne ; « ligne 1 » est la première ligne sous les titres | `constructeur.py`, `appliquer_transformations` | ce n'est pas le numéro de ligne affiché par Excel |
| `handle_missing` / `fill_merged` : on recopie seulement dans les cellules fusionnées du fichier Excel ; une autre case vide est signalée | `constructeur.py`, `lire_fusions` | Excel seulement, titres sur la ligne 1 ; à faire avant toute opération qui enlèverait des lignes |
| `split` (séparer une colonne en deux) est ajouté à la liste d'opérations du document d'architecture ; la colonne d'origine est gardée | `modele_transformation.py`, `constructeur.py` | |
| `split` : des tirets, « / » ou « NEANT » seuls donnent deux cases vides, sans signalement | `constructeur.py`, `separer_case` | |
| `split` et `cast` : guillemets enlevés ; un retour à la ligne ou une tabulation devient un espace, sauf entre deux montants complets (la case est alors refusée) | `constructeur.py`, `recoller_les_lignes` | un très grand nombre coupé entre deux groupes complets serait refusé lui aussi |
| `split` : avec un seul montant, les deux cases restent vides et sont signalées, sauf avec `single_value: both` (le montant va dans les deux), utilisé par le dépôt | `constructeur.py`, `separer_case` | la somme des minimums et celle des maximums comptent toutes deux le montant seul |
| `split` : « Mini … Max … » est aussi reconnu ; avec `both`, « mini: » ou « maxi: » seul ne remplit que sa colonne | `constructeur.py`, `separer_case` | écrit pour des montants |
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
| Pas de barre quand le résultat est une date (min ou max), seulement le texte | `static/index.html`, `dessiner_barres` | |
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

## La proposition d'opérations par le LLM

| Choix | Où | Limite |
|---|---|---|
| Le LLM propose, rien n'est exécuté : le journaliste envoie ensuite la liste à la construction | `proposition.py` | |
| Le dataset transformé est celui choisi par le journaliste, pas par le LLM | `proposition.py` | |
| 3 exemples de 60 caractères par colonne sont envoyés au LLM, jamais la colonne « Contact » | `proposition.py`, `exemples_par_colonne` | les autres colonnes partent chez OpenRouter, noms des soumissionnaires compris ; une autre colonne de données personnelles ne serait pas reconnue |
| Les phrases à relire sont écrites par le programme à partir de la liste | `proposition.py`, `decrire_operation` | |
| 3 essais au maximum | `proposition.py` | le modèle gratuit peut oublier une opération ou échouer : le journaliste relit avant d'accepter |

## L'écran du constructeur

| Choix ou limite | Où |
|---|---|
| Rien n'est modifié tant que le journaliste n'a pas appuyé sur « Accepter et créer » | `static/index.html`, `feuille_constructeur` |
| On accepte toutes les étapes ou aucune : on ne peut pas en retirer une seule, il faut reformuler | `static/index.html`, `feuille_constructeur` |
| Si la phrase change, les étapes déjà proposées sont jetées | `static/index.html`, `feuille_constructeur` |
| Le nom proposé est « <nom du dataset> nettoyé », modifiable | `static/index.html`, `ouvrir_constructeur` |
| L'écran montre 10 cases à vérifier au maximum, les autres restent dans le journal | `static/index.html`, `CASES_AFFICHEES` |

## Les durées (complément)

| Choix | Où | Limite |
|---|---|---|
| Un nombre entre parenthèses est lu seulement si c'est le seul nombre de la case | `constructeur.py`, `convertir_case` | « deux (2) à trois (3) mois » reste à vérifier |
| Une case qui donne deux durées (« 1 mois 15 jours ») est vidée et signalée, jamais additionnée | `constructeur.py`, `convertir_case` | |

## Les montants et les dates

| Choix | Où | Limite |
|---|---|---|
| Un montant TTC n'entre pas dans une colonne hors taxes, et l'inverse non plus ; une case qui donne les deux est refusée | `constructeur.py`, `lire_montant` | une colonne dont le titre ne dit aucune taxe accepte les deux ; le diagnostic la laisse en texte si elle les mélange |
| Une colonne qui ne dit pas USD est en francs CFA ; un montant dans l'autre monnaie est refusé | `constructeur.py`, `lire_montant` | aucune conversion de monnaie |
| Les mots TTC, HTVA, HT, hors taxes, francs CFA, USD et la ponctuation du début ou de la fin sont ignorés ; un « - » au début est gardé | `constructeur.py`, `lire_montant` | |
| « cinquante millions (50 000 000) » : on lit le nombre entre parenthèses s'il est le seul de la case | `constructeur.py`, `lire_montant` | si les lettres et les chiffres se contredisent, on prend les chiffres sans le voir |
| Au moins deux points sont des milliers (« 3.065.000 ») ; « 3.065 » reste à vérifier | `constructeur.py`, `lire_nombre` | |
| Dates : on enlève les espaces autour des « / », la ponctuation finale, « du » ou « le » au début ; les chiffres ne changent pas | `constructeur.py`, `convertir_type` | |
| Date avec le nom du mois : lue si les seuls nombres sont le jour et l'année | `constructeur.py`, `lire_date_en_lettres` | « du mardi 04 au mercredi 05 août » est signalé |

## Le diagnostic d'un fichier

| Choix | Où | Limite |
|---|---|---|
| Des règles fixes, sans LLM : le même fichier donne toujours le même diagnostic | `diagnostic.py` | il ne comprend que les formes qu'on lui a apprises |
| Un nettoyage est proposé si au moins 8 cases remplies sur 10 ont la même forme | `diagnostic.py`, `SEUIL` | une colonne très mélangée est seulement signalée |
| Une colonne dont le titre contient « numéro », « n° », « contact » ou « référence », ou s'appelle « lot » ou « rang », n'est jamais passée en nombres | `diagnostic.py`, `MOTS_IDENTIFIANT`, `TITRES_IDENTIFIANT` | un identifiant sous un autre titre ne serait pas reconnu |
| 1 mois = 30 jours ; les semaines et les années ne sont pas converties | `diagnostic.py`, `diagnostiquer_colonne` | |
| Au-delà de 60 caractères, une case est une phrase et non une durée | `diagnostic.py`, `forme_de_la_case` | |
| Des tirets, « / » ou « NEANT » seuls veulent dire « pas de valeur » | `constructeur.py`, `PAS_DE_VALEUR` | « RAS » et « Non évalué » ne sont pas reconnus |
| Une case vide hors de toute fusion n'est pas comptée comme à vérifier | `diagnostic.py`, `diagnostiquer` | ex : seul le gagnant a un attributaire |
| Les doublons sont comptés après la recette et jamais retirés | `diagnostic.py`, `diagnostiquer` | la décision reste au journaliste |
| Le diagnostic ne modifie et n'enregistre rien | `diagnostic.py` | l'essai à blanc travaille sur une copie |
| Une colonne de montants qui contient des fourchettes est séparée en « … minimum » et « … maximum » ; un montant seul va dans les deux | `diagnostic.py`, `diagnostiquer_colonne` | la colonne d'origine est gardée |
| Une colonne « montant » écrite de trop de façons est laissée en texte, avec une remarque | `diagnostic.py`, `diagnostiquer_colonne` | aucune somme possible sur cette colonne |
| Les cellules fusionnées d'une colonne « montant » ne sont pas recopiées | `diagnostic.py`, `colonnes_fusionnees` | sinon un montant serait compté plusieurs fois ; les autres lignes restent vides |
| Les gros fichiers sont lents à lire | | les 10 fichiers d'essai (25 656 lignes pour le plus gros groupe) s'analysent en 45 à 90 secondes |

## Le dépôt de plusieurs fichiers

| Choix | Où | Limite |
|---|---|---|
| Seuls les .xlsx et .csv, 50 Mo au maximum chacun | `lot.py`, `TAILLE_MAX`, `EXTENSIONS` | un .xls est refusé |
| Un fichier au contenu identique à un autre du même dépôt n'est compté qu'une fois | `lot.py`, `analyser_lot` | |
| Deux feuilles vont dans le même groupe si au moins la moitié de leurs colonnes correspondent | `lot.py`, `SEUIL_GROUPE` | une feuille très différente fait un groupe à elle seule |
| Deux titres sont la même colonne s'ils se ressemblent à 85 %, ou si l'un (15 caractères au moins) est le début de l'autre | `lot.py`, `ressemblance` | deux colonnes proches mais de sens différent pourraient être réunies : lire les colonnes renommées avant d'accepter |
| Jamais réunis si les mots HTVA, TTC, FCFA, USD, lu, corrigé, négocié ou les chiffres diffèrent | `lot.py`, `signature` | la liste de mots est fixe |
| Un titre de moins de 3 caractères (ex : « z ») prend le nom de la colonne à la même position | `lot.py`, `correspondances` | faux si les colonnes sont dans un autre ordre : le renommage est montré |
| Le nom gardé est l'écriture la plus fréquente | `lot.py`, `regrouper` | ce peut être la faute, si elle est majoritaire |
| Une ligne qui recopie au moins 2 titres est retirée, et signalée | `lot.py`, `preparer_groupe` | |
| Chaque ligne garde son fichier, sa feuille et son numéro de ligne d'origine | `lot.py`, `COLONNES_ORIGINE` | |
| La source est obligatoire et demandée une fois pour le dépôt ; un nom de dataset déjà pris pour elle est refusé | `lot.py`, `creer_dataset_du_groupe` | pour ajouter des lignes, choisir « Compléter » |
| On accepte un groupe entier : on ne retire pas une étape et on ne fusionne pas deux groupes | `static/index.html`, `carte_du_groupe` | |
| Les fichiers reçus restent dans `data/depots/`, non envoyé sur GitHub | `lot.py`, `.gitignore` | rien ne les supprime |
| L'avancement de l'analyse est gardé en mémoire ; si le serveur redémarre, l'écran relance l'analyse une fois | `lot.py`, `lire_etat` ; `index.html`, `suivre_le_depot` | un seul processus serveur à la fois |
| Le navigateur garde le numéro du dépôt, la source et la période : après un rechargement, le dépôt est retrouvé | `index.html`, `depot_a_reprendre` | seulement le dernier dépôt, sur le même navigateur ; les noms de datasets retapés sont perdus |
| Un envoi coupé avant la fin n'est pas analysé : il faut redéposer | `index.html`, `depot_a_reprendre` | |

## Compléter un dataset existant

| Choix | Où | Limite |
|---|---|---|
| Seul un dataset fabriqué par un dépôt, avec au moins la moitié des colonnes en commun, est proposé | `complement.py`, `datasets_compatibles` | un dataset passé par le constructeur ne peut pas être complété |
| S'il n'y en a qu'un, il est choisi d'office | `index.html`, `suivre_le_depot` | rien n'est écrit sans aperçu puis confirmation |
| La recette du dataset est rejouée ; une colonne déjà en nombres ou en dates le reste, les cases illisibles sont signalées | `complement.py`, `rejouer_la_recette` | une colonne laissée en texte à la création n'est pas convertie ensuite |
| Un fichier déjà présent (même contenu, même feuille) n'est pas repris | `complement.py`, `completer_dataset` | |
| Une ligne identique à une ligne du dataset n'est pas ajoutée, sauf case décochée | `complement.py`, `completer_dataset` | deux vraies lignes identiques venant de fichiers différents : une seule est gardée ; une ligne corrigée à la source est ajoutée en plus de l'ancienne |
| Une nouvelle version est créée, l'ancienne est gardée ; les périodes sont mises bout à bout | `complement.py`, `reunir_les_periodes` | pas d'écran pour revenir à l'ancienne version |

## Qui a le droit d'ajouter des données

| Choix | Où | Limite |
|---|---|---|
| Le mot de passe est dans `.env` (`MOT_DE_PASSE_ADMIN`) : un seul, pour tout ce qui ajoute ou transforme des données | `acces.py`, `main.py`, `PROTEGE` | pas de comptes : on ne sait pas qui a ajouté quoi |
| Sans mot de passe défini, seul l'ordinateur du serveur peut ajouter des données | `acces.py`, `ADRESSES_LOCALES` | derrière un relais installé sur la même machine, tout le monde paraît local : définir le mot de passe avant de mettre en ligne |
| Le navigateur le garde tant que l'onglet est ouvert | `index.html`, `CLE_MOT` | sans HTTPS, il circule lisible sur le réseau ; le nombre d'essais n'est pas limité |
| Les questions, le catalogue et les documents restent ouverts à tous | `main.py` | en ligne, n'importe qui peut consommer le quota du modèle de langage |

## Limites vues en essayant 10 fichiers de la revue (23/12/2026)

Les règles ont d'abord été écrites à partir d'un seul fichier (`SEGUERIM_2895.xlsx`).

| Constat | Exemple | Effet |
|---|---|---|
| Fautes de saisie dans les noms des feuilles et des colonnes | « SOMISSIONNNAIRE », « Numéro du maché » | sans effet sur la demande : elle nomme la colonne telle qu'elle est écrite dans le fichier |
| Le numéro du marché est préfixé « N° » dans une feuille et pas dans l'autre | « N°2024-004/CC/DAAF/SMP » | pris en charge : `join` ignore le « N° » |
| Le numéro est écrit une fois par groupe sans cellules fusionnées | fichiers 4160, 4066, 4113 | beaucoup de lignes restent sans numéro, signalées |
| La colonne du numéro est entièrement vide | fichier 4199 | jointure impossible |
| Minimum et maximum sur des lignes ou cellules séparées | « mini: 19 084 600 » puis « maxi: 30 206 925 » | chaque ligne remplit sa colonne, la paire reste sur deux lignes |
| Deux montants qui sont HTVA et TTC, pas minimum et maximum | « 59 296 000 HTVA / 69 969 280 TTC » | ne pas les traiter comme une paire min/max |
| Minimum et maximum séparés par une tabulation | « 4 761 500    11 467 000 » | non séparés, signalés |
| Unité écrite après le montant | « 18 791 500 TTC » | pris en charge si la taxe est celle de la colonne |
| Autres façons de dire « pas de valeur » | « − », « / », « RAS », « Non évalué » | « − » et « / » sont pris en charge, « RAS » et « Non évalué » sont signalés |
| Délai écrit en lettres avec le nombre entre parenthèses | « soixante (60) jours » | pris en charge quand c'est le seul nombre de la case |

## Dire sur combien de lignes un chiffre est calculé

- Sous chaque somme, moyenne, minimum ou maximum : « Calculé sur 753 lignes. 24 903 lignes sans valeur dans « … » ne sont pas comptées. »
- Pourquoi : un total seul laisse croire que tout le fichier a été compté.
- Priorité réglée : « Une somme ne dit pas combien de lignes n'ont pas de montant ».

## Harmoniser les noms d'entreprises

- Le programme propose, le journaliste décide. L'IA ne choisit jamais un nom.
- « Sûr » : seuls changent les majuscules, les accents, les points, les espaces ou un numéro de téléphone collé au nom. Appliqué en un clic.
- « À vérifier » : noms proches (lettres semblables à 90 %, ou même nom sans la forme juridique). Rien n'est coché d'avance, le score est affiché.
- Le nom retenu est l'écriture la plus fréquente.
- Pas de chaîne : A proche de B et B proche de C ne réunit pas A et C.
- Les groupements ne sont pas rapprochés par leurs lettres (un seul membre peut changer). Les noms de moins de 8 lettres non plus.
- Limite : un sigle et le nom complet écrits séparément ne sont pas reconnus comme la même entreprise.
- L'ancienne version est gardée, on crée la version suivante.
- Dataset venu d'un dépôt : la correction entre dans la recette, les fichiers ajoutés ensuite sont corrigés pareil.
- Priorité réglée pour les cas sûrs : « Un même soumissionnaire écrit de deux façons compte pour deux ». Les autres attendent une décision.

## Exporter un dataset

- L'export est ouvert à tous, comme les questions.
- Un seul fichier Excel : les données, les sources, les fichiers d'origine, le dictionnaire, les transformations, les correspondances de noms, les lignes à vérifier.
- L'unité n'est écrite que si une conversion l'a enregistrée : on ne la devine pas.
- Depuis une réponse, on exporte la version qui a servi au calcul.
- L'exemple du dictionnaire est coupé à 80 caractères.
- Limite : le statut d'une source (officielle ou non) n'est pas enregistré, donc pas exporté.
- Environ 5 secondes pour 25 000 lignes : à surveiller une fois en ligne.

## Comparer deux périodes

- Une période s'écrit « 2024 », « 2024 T1 » ou « 2024-03 ». La première vient avant la seconde.
- Le classement se fait sur l'écart, en pourcentage seulement si la question le demande.
- Partir de 0 : pas de pourcentage, le groupe est compté à part.
- Groupe absent d'une période : 0 pour un nombre ou une somme ; hors du classement pour une moyenne, un minimum ou un maximum.
- Aucune ligne du tout dans une période : refus avec les périodes présentes, pour ne pas inventer une hausse.
- Les lignes sans date ne vont dans aucune période : leur nombre est affiché.
- « Base faible » : moins de 5 lignes dans une des deux périodes.
- Limite : le dataset des soumissionnaires n'a pas de colonne de date, donc « quel soumissionnaire a le plus progressé » n'a pas de réponse aujourd'hui.

## Répartition en pourcentages

- Pour un nombre de lignes ou une somme seulement : des moyennes ne s'additionnent pas en un total.
- La part est calculée sur toutes les lignes gardées par les filtres, avant la limite. Les groupes coupés sont annoncés avec leur part.
- « (non renseigné) » compte comme un groupe.
- Total nul ou valeur négative : on le dit au lieu de donner des pourcentages.

## Valeurs inhabituelles

- Inhabituel : à plus de 3 fois l'étendue de la moitié du milieu. Sur les fichiers d'essai, les montants en donnent 21 ; le seuil de 1,5, l'usage, en donnait 50.
- Il faut au moins 8 valeurs. Si au moins la moitié des lignes ont la même valeur, on le dit au lieu de donner un chiffre.
- « Inhabituel » ne veut pas dire faux : chaque ligne est montrée avec son fichier et son numéro, pour vérifier.
- Au plus 200 lignes envoyées à l'écran, et on dit combien il y en a en tout.

## Aperçu du contenu d'un jeu

- Les colonnes d'origine (fichier, feuille, ligne) ne sont pas décrites : on dit seulement combien de fichiers.
- Les 5 valeurs les plus fréquentes sont montrées ; les majuscules ne comptent pas.

## Périodes vides et moyennes fragiles

- Dans une évolution, une période sans aucune ligne affiche « aucune ligne » et non 0 : la donnée peut simplement manquer.
- Au-delà de 120 périodes vides, elles ne sont pas ajoutées (une seule date fausse, comme 2100, en créerait des dizaines).
- Une moyenne sur moins de 5 lignes est marquée « base faible ».

## Nettoyage : garder, renommer, filtrer, doublons, codes, signaler

- « Garder des colonnes » conserve toujours les colonnes d'origine (fichier, feuille, ligne).
- Un filtre suit les mêmes règles que les questions : majuscules ignorées, une case vide ne respecte aucune condition. Le nombre de lignes à case vide retirées est dit.
- Avant d'accepter un filtre ou un retrait de doublons, on montre combien de lignes resteront. Un résultat vide n'est pas enregistré.
- Doublons : on garde la première ligne ; les colonnes d'origine ne comptent pas, les majuscules comptent.
- Remplacement de codes : la table vient de la phrase du journaliste. Le modèle ne peut écrire dans les données que des mots que le journaliste a tapés.
- Valeurs inhabituelles : elles sont signalées (« oui »), jamais retirées. Même règle que pour les questions.
- Les cellules fusionnées sont remplies avant tout retrait de lignes.
- Les numéros de ligne restent ceux du fichier de départ, même après un filtre.

## Recherche par le sens

- Modèle d'embeddings : nvidia/nemotron-3.5-embed-1b (gratuit). NVIDIA enregistre les textes envoyés : rien de confidentiel.
- Si le modèle ne répond pas, la recherche se fait par les mots, et on le dit.
- Au-delà de 5 datasets, seuls les 5 plus proches de la question sont montrés au LLM, avec 3 lignes d'exemple chacun (les mieux remplies, sans les contacts).
- Un dataset « confidentiel » : aucune de ses lignes ne sort. Un dataset « retiré » : plus proposé dans les questions.

## Questions sur les PDF

- 5 passages au maximum sont montrés au LLM.
- Une réponse n'est affichée que si chaque passage cité existe mot pour mot (accents et majuscules ignorés) et si chaque nombre de la réponse est écrit dans un extrait cité.
- Le LLM ne calcule rien : s'il faut un total, il refuse.
- Sans réponse prouvée, les passages les plus proches sont quand même montrés.
- La source, la page et l'empreinte viennent de la base, jamais du texte du LLM.

## Mise en ligne

- Les fichiers sont copiés dans la base seulement si GARDER_FICHIERS_EN_BASE=1.
- Sans mot de passe défini, rien ne peut être ajouté depuis Internet.
- En ligne, les questions sont limitées (par visiteur et au total) pour protéger le quota gratuit.
- Le lien d'origine d'une source doit commencer par http:// ou https://.

## Tableaux lus dans les PDF

- Un seul format est reconnu : les pages « Résultats provisoires » du Quotidien des marchés publics. Les avis d'appels d'offres ne sont pas transformés en tableau.
- Aucun LLM et aucune lecture d'image : on utilise la place des traits et des lettres. Un scan n'est donc pas lu.
- Une lettre mal encodée est retrouvée par son dessin. Si on ne la reconnaît pas, on écrit « □ » et on demande une relecture, on ne devine pas.
- Une case est à relire si : un signe est illisible, un montant est mal écrit, ni HTVA ni TTC n'est écrit, ou TTC est différent de hors taxes + 18 %. L'erreur peut venir du journal lui-même.
- Rien n'est utilisable tant qu'une case douteuse n'est pas corrigée ou confirmée par une personne. Chaque correction est gardée (avant, après).
- Le nombre de plis annoncé est comparé au nombre de lignes lues ; un écart est écrit dans les remarques.
- La taxe écrite dans une case passe avant celle du titre de la colonne.
- Le petit tableau de calcul placé dans la case « Attributaire » n'est pas repris.

## Fiabilité d'un dataset

- « Validé » et « périmé » sont cochés par l'équipe, jamais par le LLM. Sans rien cocher, le dataset est « non validé ».
- Un dataset qui contient des lignes lues dans un PDF le dit toujours.

## Tableaux des PDF : plusieurs numéros

- Vérifié sur 12 numéros (décembre 2024 à octobre 2025). Avant 2025, chaque page de résultats porte son titre ; depuis, c'est le sommaire de la page 2 qui dit où ils sont.
- Une liste de prestataires (IFU, nom, RCCM, contact) n'est pas reprise : ce ne sont pas des offres. Ex : les 36 418 lignes du n° 4199 bis fausseraient « qui a soumissionné le plus ? ».
- « Montant négocié » et « montant après ajustement » ne sont ni lus ni corrigés : ces colonnes ne sont pas reprises. Les moyennes, bornes et enveloppes non plus.
- « RAS » dans une case de montant veut dire vide.
- Une entreprise qui répond à plusieurs lots donne une ligne par lot.
- Une lettre que le numéro ne permet pas de retrouver est cherchée dans une mémoire de lettres (app/documents/lettres.json), apprise sur les autres numéros.
- « Garder les semblables » confirme d'un coup les doutes du même marché, de la même colonne et de la même raison. Une correction, elle, ne vaut que pour une case.
- Le journal republie parfois un marché. Une ligne identique n'est pas ajoutée deux fois, même si sa page a changé. Si elle a changé, elle est ajoutée et l'aperçu nomme le marché : c'est au responsable de décider.

## Questions sur les PDF : un passage par marché

- Quotidien des marchés publics : un passage ne parle que d'un marché, et le programme écrit son nom dans la réponse.
- Une phrase ne mélange jamais deux marchés ; ses nombres viennent des extraits qu'elle cite.
- Un numéro de marché écrit dans la question limite la recherche à ce marché.
- Si l'en-tête d'un marché n'est pas reconnu, il est dit « non identifié » plutôt que nommé au hasard.

## Plan de données

- Le LLM lit le sujet et désigne des colonnes ; les lignes, les années, les vides et les lacunes sont comptés par le programme.
- Une année ou un lieu que le journaliste n'a pas écrit est refusé.
- Une zone est « couverte » si le mot apparaît dans les lignes : ce n'est pas une zone géographique vérifiée.
- L'ordre : le plus d'indicateurs couverts, puis la pertinence, puis les années couvertes.

## Mémoire de discussion

- Seul l'échange juste avant est renvoyé : la question et sa demande (spec), jamais les chiffres de la réponse.
- Il vient du navigateur : il est revérifié, et ignoré s'il n'est pas valide.
- Le dataset de l'échange précédent reste proposé au modèle, même si la nouvelle question (« et en 2020 ? ») ne ressemble à aucun dataset.

## Recherche par le sens en local

- Les vecteurs sont calculés sur la machine : aucun texte n'est envoyé à un service pour la recherche.
- Sans la bibliothèque (en ligne), la recherche se fait par les mots.

## Rapport de qualité

- Feuille « Qualité » de l'export : le programme signale, il ne corrige rien.
- Texte fait à 80 % de nombres : signalé. Date avant 2000 ou dans le futur : à vérifier.

## Origine d'un dataset construit

| Choix | Où | Pourquoi |
|---|---|---|
| La réponse cite tous les datasets d'origine, pas seulement le dataset construit | `depot.py` | le journaliste doit citer les vraies sources |
| On remonte jusqu'aux datasets d'origine | `depot.py` | un dataset construit n'est pas une source |
| L'empreinte citée est celle notée à la construction | `depot.py` | elle dit quel fichier a été utilisé, sans le revérifier |
| Les imports par lot ne sont pas détaillés | `depot.py` | leur journal liste des fichiers, pas des datasets |

## Question qui demande deux datasets

| Choix | Où | Pourquoi |
|---|---|---|
| La jointure est proposée, jamais faite toute seule | `index.html` | on ne devine pas une jointure, le journaliste décide |
| Le serveur vérifie les datasets et les colonnes proposés | `controle_spec.py` | le LLM peut inventer un nom |
| Une proposition fausse est oubliée, le refus reste | `controle_spec.py` | pas de nouvel appel au LLM pour ça |

## Compter les valeurs différentes

| Choix | Où | Pourquoi |
|---|---|---|
| « Combien d'entreprises » compte les noms différents, pas les lignes | `prompt_llm.py` | une entreprise peut avoir plusieurs lignes |
| Majuscules et espaces en trop sont ignorés | `calculateur.py` | c'est le même nom |
| Deux orthographes différentes comptent pour deux | `calculateur.py` | pour les réunir, le journaliste harmonise les noms |
| Les cases vides ne comptent pas | `calculateur.py` | on ne sait pas qui c'est |
| Pas de répartition en % sur ce compte | `controle_spec.py` | une même valeur peut être dans deux groupes, les parts ne s'additionnent pas |

## Question à moitié faisable

| Choix | Où | Pourquoi |
|---|---|---|
| La partie calculable reçoit une réponse | `prompt_llm.py` | refuser toute la question fait perdre un chiffre utile |
| La partie laissée de côté est toujours annoncée | `reponse.py` | le journaliste ne doit pas croire que tout est répondu |
| Le LLM choisit dans une liste fermée, il n'écrit pas l'explication | `modele_spec.py` | il pourrait glisser une cause inventée |
