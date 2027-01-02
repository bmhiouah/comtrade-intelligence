# Lecture du globe

La vue commence avec toutes les familles sélectionnées, l’UE27 regroupée et les
25 principaux corridors. Le curseur permet d’afficher de 5 à 80 routes ; la part
de valeur représentée utilise toutes les routes du périmètre comme dénominateur.
Les routes cachées restent dans SQLite. Année, famille, flux et acteur sont
indépendants ; cliquer sur un acteur ou un corridor ouvre son détail.

Les familles sont des regroupements analytiques disjoints des produits HS27 :
charbon/combustibles solides, pétrole brut, produits pétroliers, gaz, électricité
et autres produits HS27. Cette dernière catégorie inclut des usages non
énergétiques. Les valeurs s’additionnent en USD courants, jamais en mélangeant
des quantités exprimées dans différentes unités.

Une seule déclaration de flux est utilisée : importations ou exportations.
Les déclarations miroir ne sont pas additionnées. Les agrégats géographiques
du fournisseur et le partenaire Monde ne deviennent pas des pays sur le globe.

L’UE27 est construite à partir de ses membres, avec les échanges internes exclus
de cette vue groupée et affichés séparément. Ce regroupement ne signifie pas
toute l’Europe ; Royaume-Uni et Russie restent distincts.
[Liste officielle des membres](https://european-union.europa.eu/principles-countries-history/eu-countries_en).

La couleur d’une route indique sa famille dominante ; le détail montre le mélange
de produits. La taille des points indique le volume de valeur observé. Le mode
couleur directionnelle représente les sortants moins les entrants observés, et
ne constitue pas une balance commerciale nationale complète. Les arcs relient
des acteurs géographiques ; ce ne sont pas des itinéraires maritimes ou pipelines.

Le réseau et l’onglet de couverture conservent leur fonctionnement précédent.
