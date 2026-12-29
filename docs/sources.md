# Sources et contrat de données

Documentation consultée le 29 décembre 2026. Les quotas et accès peuvent changer.

- [Documentation API officielle](https://comtrade.un.org/en/api-docs) : preview
  public `/public/v1/preview/C/A/HS`, paramètres de sélection, plafond public de
  500 lignes et authentification par en-tête `Ocp-Apim-Subscription-Key`.
- [Aide API officielle](https://uncomtrade.org/docs/un-comtrade-api/) : endpoint
  authentifié `/data/v1/get`, distinction preview, données finales et bulk.
- [Abonnements officiels](https://uncomtrade.org/docs/subscriptions/) : l’offre
  individuelle gratuite annonce 100 000 enregistrements par appel et 500 appels
  par jour. Le projet utilise un budget inférieur et vérifie les erreurs réelles.
- [Client Python de l’ONU](https://github.com/uncomtrade/comtradeapicall) : source
  officielle de comparaison ; rappelle qu’un maxRecords n’assure pas la complétude.
  Le projet utilise directement HTTP pour garder les octets bruts et contrôler les
  transactions, sans dépendre de pandas pour l’ingestion.
- [Hiérarchie des codes](https://uncomtrade.org/docs/are-6-digit-commodity-codes-included-in-4-digit-commodity-codes-or-are-they-separate/)
  : les niveaux 2/4/6 chiffres s’incluent, d’où une sélection exclusive HS6.
- [Classification déclarée et conversions](https://uncomtrade.org/docs/reported-and-converted-data-commodity-conversion-issues/)
  : révisions et conversions peuvent changer le périmètre d’un code et la
  continuité des séries. Le projet garde la classification effective et les flags.

Référentiels JSON téléchargés et archivés dans SQLite :

- [Index](https://comtradeapi.un.org/files/v1/app/reference/ListofReferences.json).
- [Déclarants](https://comtradeapi.un.org/files/v1/app/reference/Reporters.json)
  (251 = France, note territoriale France/Monaco).
- [Partenaires](https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json).
- [Produits HS combinés](https://comtradeapi.un.org/files/v1/app/reference/HS.json)
  et [HS 2022 / H6](https://comtradeapi.un.org/files/v1/app/reference/H6.json).
- [Unités](https://comtradeapi.un.org/files/v1/app/reference/QuantityUnits.json).
- [Flux](https://comtradeapi.un.org/files/v1/app/reference/tradeRegimes.json).
- [Douane](https://comtradeapi.un.org/files/v1/app/reference/CustomsCodes.json).
- [Transport](https://comtradeapi.un.org/files/v1/app/reference/ModeOfTransportCodes.json).

Les six codes retenus sont validés comme terminaux dans le référentiel de la
révision effective avant validation de la partition. Aucun modèle de données de
production, stocks ou prix de marché n’est ajouté.
