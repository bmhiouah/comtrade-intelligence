# Vérification réelle

Vérification achevée le **30 décembre 2026 (UTC)**, avec Python local 3.14.8.
Le projet est directement dans le dossier `comtrade-intelligence` du Bureau,
sans dossier homonyme imbriqué. Le classeur de comparaison préexistant est
préservé et exclu du dépôt. Git, la clé privée et la base ont été conservés lors
du déplacement puis du renommage.

## Périmètre observé

- Source : API officielle UN Comtrade, `/data/v1/get/C/A/HS`.
- Accès **authentifié**, avec clé transmise exclusivement par en-tête HTTP.
- Un contrôle séparé sur le même endpoint sans clé a été refusé (401/403).
- Déclarant 251 : France, territoire statistique France et Monaco.
- Période annuelle 2023 ; partenaire 0 (Monde) ; flux M et X.
- Produits : 270112, 270900, 271012, 271111, 271121, 271600.
- Les douze observations reçues utilisent la révision effective **H6 / HS 2022**.

## Résultats mesurés

| Contrôle | Résultat |
| --- | --- |
| Partitions terminées | 12 / 12 |
| Observations courantes | 12 |
| Versions de contenu | 12 |
| Réponses brutes archivées après actualisation ciblée | 22 : 13 données et 9 référentiels |
| Relance du périmètre complet | 12 partitions sautées, 0 nouvelle requête |
| Actualisation réelle d’une partition inchangée | 1 nouvelle réponse brute, toujours 12 observations et 12 versions |
| Quantités indisponibles (`NULL`) | 2 |
| Poids nets indisponibles (`NULL`) | 4 |
| Unités de quantité reçues | 8 observations en kg, 2 en 1000 kWh, 2 N/A |
| Revalidation des observations depuis leurs octets bruts | 12 conformes |
| Empreintes SHA256 des réponses brutes | Toutes conformes |
| SQLite `integrity_check` | ok |
| SQLite `foreign_key_check` | 0 anomalie |

Les neuf référentiels archivés sont ListofReferences, Reporters, partnerAreas,
QuantityUnits, tradeRegimes, CustomsCodes, ModeOfTransportCodes, HS et H6.
Les quantités N/A proviennent du pétrole brut dans cette extraction ; elles
n’ont pas été transformées en vrais zéros. Les poids nets manquants concernent
le pétrole brut et l’électricité. Aucun prix ou stock n’a été déduit.

La première exécution avait été interrompue après deux partitions. La reprise a
réutilisé ces deux partitions et chargé les dix restantes. Le journal conserve
cet événement comme interruption ; la dernière extraction ciblée est terminée.
Une sauvegarde cohérente du premier état complet est conservée localement dans
`data/verified-first-ingestion.sqlite3`, via l’API de sauvegarde SQLite. Les
métriques techniques sont dans `data/verification_metrics.json`. Ces fichiers,
la base principale et `.env` ne sont pas publiés sur GitHub.

## Tests et revue indépendante

**28 tests hors réseau passent**, y compris avec
`-W error::ResourceWarning`. La CI teste Python 3.11 et 3.14, sans clé.

Une revue indépendante en lecture seule a confirmé les transactions, le rollback,
l’historique des versions et l’absence d’exposition de clé dans les erreurs.
Elle a identifié un défaut dans l’identité de partition : le plafond `maxRecords`
créait initialement une nouvelle partition pour la même sélection métier.
La correction exclut les options de transport de l’identité, conserve la requête
exacte dans les réponses brutes et réutilise les identifiants historiques.

Les nouveaux tests vérifient changement du plafond avec réponses non vides puis
vides, suppression correcte du snapshot courant et conservation de l’historique.
Sur la base réelle, un changement de plafond de 500 à 1000 a réutilisé les douze
partitions, sans nouvel appel réseau ni doublon.

## Limites

Douze observations démontrent le fonctionnement sur le petit périmètre demandé,
pas une couverture mondiale ni l’exhaustivité des statistiques énergétiques.
Les manquants restent manquants. Les données Comtrade peuvent être révisées et
le contrôle de plafond ne remplace pas une analyse de disponibilité par pays.
Les quotas et accès réels restent ceux du compte et du service.

Le dossier a bien été renommé sur disque. L’entrée du projet dans l’application
Codex peut encore pointer vers l’ancien chemin : aucun outil disponible ne
permet d’en modifier l’enregistrement et l’accès automatisé à l’interface Codex
est bloqué. Rouvrir le dossier `comtrade-intelligence` dans Codex si nécessaire.

[Code public et historique](https://github.com/bmhiouah/comtrade-intelligence)
