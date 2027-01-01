# Interface locale

Interface française React + Three.js. Aucun chiffre de démonstration, aucun appel
Comtrade ni secret dans le navigateur. Les données proviennent uniquement de
`GET /api/meta` et `GET /api/view` servis par le serveur Python local.

```sh
cd web
npm ci
npm run build
```

Le serveur local sert ensuite `web/dist/`. Pour le développement uniquement,
`npm run dev` écoute sur `127.0.0.1` et transmet `/api` à `127.0.0.1:8765`.
Les versions des dépendances sont épinglées et le lockfile est versionné.

- Globe 3D : rotation et zoom manuels, sélection des pays observés et arcs dirigés.
- Réseau : pays déplaçables, liens dirigés, sélection au clavier ou à la souris.
- Couverture : compteurs et conventions sans extrapolation des données absentes.

Les totaux Monde (code 0) ne sont jamais dessinés. Le globe représente les
120 principaux liens géographiques et le réseau les 50 principaux liens, avec
un avertissement explicite si la sélection en contient davantage. Le classement
des partenaires et les indicateurs restent ceux de la réponse API complète.
La part d’un partenaire utilise le dénominateur bilatéral observé de la sélection.
Les flux M et X restent séparés. Les montants sont exprimés en USD courants.

Le rendu WebGL peut être indisponible sur certaines machines ; le réseau et la
couverture restent utilisables. Aucune texture distante, police distante, service
de télémétrie ou authentification n’est nécessaire.

## Fond cartographique

`public/countries.geojson` provient de **Natural Earth 5.1.2**, couche des pays
administratifs à l’échelle 1:110m :

- [Source du fichier, dépôt des auteurs](https://github.com/nvkelso/natural-earth-vector/blob/v5.1.2/geojson/ne_110m_admin_0_countries.geojson).
- [Conditions officielles : domaine public](https://www.naturalearthdata.com/about/terms-of-use/).

Le fichier est conservé localement. Les frontières sont généralisées et ne
constituent pas une prise de position sur les territoires contestés. Un pays
présent sur le fond de carte ne prouve aucune couverture statistique. Les
coordonnées des nœuds commerciaux sont fournies par l’API locale.
