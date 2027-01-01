# Comtrade Intelligence

Pipeline Python configurable pour conserver des réponses UN Comtrade et des
observations commerciales propres dans SQLite. Premier périmètre : énergie.
Le même code servira ensuite à l’agriculture et aux métaux en changeant les
fichiers de configuration. Les questions analytiques et graphiques viendront
après validation des données.

Le code, les configurations, la base et l’historique Git sont directement dans le
dossier du projet. Les anciens classeurs et présentations éventuellement présents
sont préservés et exclus de Git. Aucune dépendance d’exécution hors bibliothèque
standard Python ; Python 3.11 ou plus récent.

## Démarrage

Depuis ce dossier :

```sh
python3 -m venv .venv
source .venv/bin/activate
export PYTHONPATH="$PWD/src"
python -m comtrade_intelligence plan
python -m comtrade_intelligence configure-key
python -m comtrade_intelligence ingest
python -m comtrade_intelligence status
python -m unittest discover -s tests -v
```

`configure-key` demande la clé avec une saisie masquée et crée `.env` avec les
permissions `0600`. Si `.env` existe déjà, le modifier dans un éditeur local.
Ne jamais envoyer ce fichier sur GitHub. La variable d’environnement
`COMTRADE_API_KEY` est prioritaire. Aucun gestionnaire de mots de passe ni fichier
extérieur au projet n’est consulté.

Il est aussi possible d’installer la commande `comtrade` avec `python -m pip
install -e .`. L’installation n’est pas nécessaire avec `PYTHONPATH=src` ou les
cibles `make plan`, `make ingest`, `make status`, `make test`.

Sans clé, `auto` utilise le **preview public**. `ingest --mode authenticated`
exige une clé et échoue explicitement si elle est absente ou refusée.
`ingest --mode preview` permet un essai public séparé. Le mode est inscrit dans
la base ; ne pas additionner les versions preview et authentifiées.

## Premier périmètre

`configs/energy.toml` sélectionne **France (251, territoire statistique France et
Monaco), 2023, annuel, partenaire Monde (0), importations M et exportations X**.
Un périmètre historique réduit facilite la première vérification. Ce choix ne
prétend pas représenter toute l’énergie ni les données les plus récentes.

| Code HS6 | Sélection |
| --- | --- |
| 270112 | Charbon bitumineux non aggloméré |
| 270900 | Pétrole brut |
| 271012 | Huiles légères et préparations de pétrole |
| 271111 | Gaz naturel liquéfié |
| 271121 | Gaz naturel à l’état gazeux |
| 271600 | Électricité |

Ces six sous-positions du chapitre 27 ne se recouvrent pas. Elles ne couvrent ni
tout le chapitre 27, ni tous les produits liés à l’énergie. Aucun total « énergie »
n’est fabriqué. Les libellés du CSV sont des résumés ; les définitions officielles
et leurs unités sont conservées dans les référentiels JSON.

La requête `HS` demande la nomenclature déclarée ; chaque réponse conserve sa
**révision effective**, par exemple `H6` = HS 2022, et les indicateurs de
classification originale/convertie. Pour imposer une révision, configurer `H6`,
`H5`, `H4` ou `H3`. Une réponse vide ne prouve pas une absence de commerce : le
déclarant peut ne pas avoir de données dans cette révision/période.

Modifier `periods`, `reporters`, `partners`, `flows` dans le TOML, puis le CSV
`code,label_fr`. Codes produits sous forme de texte à **six chiffres**, sans
doublons ; pas de chapitres 2 chiffres ni de postes 4 chiffres. Un code comme
`010121` conserve son zéro initial. Fréquences `A` (YYYY) et `M` (YYYYMM) prises en
charge. `--config chemin.toml` précède la sous-commande. Les chemins de la base et
du CSV sont relatifs au TOML, donc indépendants du répertoire du terminal.

Chaque couple période/déclarant/partenaire/produit/flux est une requête séparée.
La configuration par défaut représente **12 partitions**, pas un téléchargement
mondial. `max_partitions=100` bloque les expansions involontaires. Monde (0) et
partenaires individuels ne peuvent pas coexister dans la même configuration.

## Base locale et fiabilité

La base `data/comtrade.sqlite3` est locale et ignorée par Git.

- `raw_responses` conserve les octets des réponses, URL sans clé, empreinte SHA256,
  horodatage UTC, état de validation et identifiant d’exécution.
- `reference_snapshots` conserve les référentiels officiels utilisés.
- `current_trades` expose les observations courantes validées en colonnes SQL.
- `trade_versions` et `response_rows` relient les versions successives à chaque
  extraction, y compris un retour à une valeur antérieure.
- `checkpoints` et `runs` suivent la reprise et les exécutions.

Le **grain** est un total commercial classique, pas une transaction douanière :
type de commerce + fréquence + période + déclarant + flux + partenaire principal
+ partenaire secondaire + révision HS effective + produit HS6 + procédure
douanière + mode de transport + mode de fourniture. Le mode d’accès est une
dimension technique supplémentaire séparant preview et données authentifiées.
La clé unique empêche les doublons à ce grain. Les filtres classiques imposent
partenaire secondaire 0, douane C00, transport 0 et fourniture 0 ; toute réponse
hors des dimensions demandées est rejetée.

« Atomique » signifie aussi que **remplacement d’une partition, liens de version
et checkpoint de succès sont validés dans la même transaction SQLite**. Un échec
ne laisse pas de demi-partition. Les octets bruts sont archivés avant validation,
donc une réponse rejetée reste inspectable sans toucher au dernier état propre.
SQLite utilise WAL, clés étrangères et synchronisation FULL.

Relancer `ingest` saute les partitions déjà terminées, reprend les partitions
échouées ou interrompues et réutilise les référentiels locaux. Pour rechercher
des révisions :

```sh
python -m comtrade_intelligence ingest --refresh
python -m comtrade_intelligence ingest --refresh --refresh-references
```

Modifier `max_records` change le plafond de transport, sans créer une nouvelle
partition métier. Les identifiants des premières bases restent compatibles ;
chaque URL réellement appelée reste dans la provenance brute.

Une relance sans changement conserve une seule observation et une seule version
de contenu ; `--refresh` ajoute une preuve brute et une nouvelle association de
provenance. Une partition devenue vide retire les observations courantes de
cette partition, tout en gardant leur historique. Des sélecteurs distincts qui
possèdent la même clé naturelle sont refusés : garder une nomenclature de requête
stable par base, ou utiliser des bases séparées pour comparer HS et H6.

### Valeurs, unités et manquants

Les valeurs commerciales sont en USD courants, les poids en kg. La quantité et
la quantité alternative conservent leurs codes/abréviations d’unité et leurs
indicateurs d’estimation. Une quantité dont l’unité officielle est absente,
`-1` (N/A, non spécifiée ou sans quantité), devient `NULL` dans les données propres,
même si le champ brut contient zéro. Tout autre code inconnu du référentiel est
rejeté. Les autres zéros sont conservés. Les valeurs
`NULL` ne sont jamais remplacées par zéro ; les indicateurs booléens absents
restent inconnus. `record_json` et la réponse brute gardent tous les autres
champs du fournisseur, notamment les indicateurs d’agrégation/déclaration.

Ne pas additionner kg et kWh, chapitres et sous-positions, Monde et partenaires,
importations et exportations sans question précise. Ces données décrivent des
**échanges**, pas la production, les stocks, ni les prix de marché en temps réel.
Les valeurs unitaires dérivées ne constituent pas des cours de marché.

### Limites API

L’authentification utilise uniquement l’en-tête `Ocp-Apim-Subscription-Key` ; la
clé ne figure jamais dans une URL, les logs ou les checkpoints. Les erreurs
401/403 arrêtent immédiatement l’exécution. Les erreurs réseau, 408, 429 et
certains 5xx font l’objet de tentatives bornées avec délai exponentiel, aléa et
respect de `Retry-After`. Aucun changement automatique vers preview après un
échec d’authentification. Les redirections HTTP sont refusées.

Réglage prudent : une tentative toutes les 36 s et un budget de 450 tentatives
par jour UTC dans cette base. Cela inclut référentiels et retries. Les créneaux
sont persistés entre les exécutions/processus ; les appels effectués par d’autres
applications avec la même clé ne peuvent pas être comptabilisés ici. Le premier
chargement prend plusieurs minutes. Les quotas réels dépendent du service et de
l’abonnement. Aucun abonnement payant n’est requis par le projet.

Le preview est plafonné à 500 lignes, la configuration authentifiée à 100 000 au
maximum (500 par défaut). **Atteindre le plafond, annoncer davantage de lignes
que reçues ou recevoir une enveloppe incohérente bloque l’écriture propre.** Le
pipeline partitionne d’emblée au produit/pays/période/flux/partenaire. Il ne tente
ni pagination inventée ni téléchargement bulk. Si cette partition minimale reste
tronquée, il s’arrête explicitement. Un résultat inférieur au plafond ne démontre
pas la complétude de la base Comtrade ; aucune absence n’est imputée.

## Lire et exporter

```sh
python -m comtrade_intelligence status
python -m comtrade_intelligence export data/energy_authenticated.csv --mode authenticated
```

Un export existant n’est pas écrasé. La base peut être ouverte avec DB Browser
for SQLite ou le module `sqlite3` de Python. Exemple SQL :

```sql
SELECT period, reporter_code, product_code, flow,
       primary_value_usd, quantity, quantity_unit, classification
FROM current_trades
WHERE access_mode = 'authenticated'
ORDER BY product_code, flow;
```

## Architecture et tests

- `configs/` : périmètre TOML et sélection de produits CSV.
- `src/comtrade_intelligence/` : configuration, client, validation et stockage.
- `tests/` : tests de correction et de reprise.
- `data/` : base locale ignorée par Git.
- `.env` : clé privée ignorée par Git, jamais incluse dans une URL.

`config.py` valide le périmètre ; `client.py` gère HTTP ; `normalize.py` contrôle
le grain et les mesures ; `store.py` gère les transactions et l’historique ;
`pipeline.py` les assemble ; `cli.py` expose les commandes.

Les tests hors réseau utilisent des données synthétiques. Ils vérifient les
réponses tronquées, filtres ignorés, doublons, manquants/unités, indicateurs,
idempotence, révisions et retours en arrière de données, rollback après erreur
tardive, partitions vides, reprise, erreurs d’authentification et retries.
La CI exécute les tests sur Python 3.11 et 3.14, sans clé ni appels Comtrade.

## Sauvegardes Git et retour en arrière

Chaque commit constitue un jalon du code. La base SQLite et la clé n’en font pas
partie : pour sauvegarder la base ouverte, utiliser l’API `sqlite3.Connection.backup`
ou fermer les processus avant de copier la base et ses éventuels fichiers WAL.

```sh
git log --oneline
git diff
git restore --source=<commit> -- chemin/du/fichier
git diff
git add chemin/du/fichier
git commit -m "Restore earlier file version"
```

Sauvegarder d’abord tout travail local à conserver avant `git restore` : cette
commande remplace le fichier choisi. Pour annuler un commit déjà partagé en
préservant l’historique, utiliser `git revert <commit>`, résoudre les conflits
éventuels, puis `git push`. Éviter les réécritures de branche et les push forcés.
Avant publication : `make test`, `make check-secrets`, `git status` et vérification
des fichiers indexés. Le contrôle de secrets compare la clé locale à l’index et à
l’historique et cherche quelques formes de jetons connus ; il n’est pas exhaustif.

Références, décisions et vérification réelle : [docs/sources.md](docs/sources.md)
et [docs/verification.md](docs/verification.md).


## Plateforme locale et périmètre mondial

Le lanceur **Comtrade Intelligence.app** sur le Bureau ouvre une interface locale :
globe 3D, réseau dirigé et onglet de couverture. Les filtres utilisent uniquement
les observations présentes dans SQLite. Les agrégats Monde et géographiques
restent séparés des indicateurs bilatéraux. Une couverture partielle reste indiquée.

```sh
cd web && npm ci && npm run build && cd ..
PYTHONPATH=src python3 -m comtrade_intelligence launch
PYTHONPATH=src python3 -m comtrade_intelligence energy-collect
PYTHONPATH=src python3 -m comtrade_intelligence --config configs/energy_world_2024_2025.toml coverage
```

La collecte mondiale explicite porte sur les années annuelles **2024 et 2025**.
Le plan comprend tous les jeux disponibles, tous partenaires, M/X, feuilles HS27
selon la révision de chaque déclarant, et contrôles de chapitre séparés. Chaque lot
est rapproché à un comptage indépendant ; les disponibilités sont comparées avant
et après collecte. Les absences de source ne sont jamais remplies artificiellement.
La commande reprend les checkpoints après erreur réseau. Les journaux et données
restent dans `data/`, hors Git. L'interface se consulte même pendant la collecte,
mais cela ne constitue pas une preuve d'exhaustivité.

Le rythme mondial est de deux secondes minimum, sous la limite officielle gratuite
d'un appel/seconde, avec budget local450/jour et respect de Retry-After.
Sources : [abonnements](https://uncomtrade.org/docs/subscriptions/),
[confidentialité](https://uncomtrade.org/docs/data-confidentiality-in-un-comtrade/).
Les exports complets sont bloqués tant que le périmètre n'est pas vérifié ;
`--allow-partial` exige un choix explicite et inscrit l'état de couverture.
