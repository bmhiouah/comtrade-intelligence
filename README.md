# Comtrade Intelligence

Pipeline Python configurable pour conserver des réponses UN Comtrade et des
observations commerciales propres dans SQLite. Premier périmètre : énergie.
Les instructions d’utilisation et les résultats de vérification seront complétés
avec la première ingestion réelle.

Le projet reste dans un sous-dossier pour préserver les classeurs et vidéos déjà
présents dans le dossier parent. Aucune dépendance d’exécution hors bibliothèque
standard Python ; Python 3.11 ou plus récent.

## Structure

- `configs/` : périmètre TOML et sélection de produits CSV.
- `src/comtrade_intelligence/` : configuration, client, validation et stockage.
- `tests/` : tests de correction et de reprise.
- `data/` : base locale ignorée par Git.
- `.env` : clé privée ignorée par Git, jamais incluse dans une URL.
