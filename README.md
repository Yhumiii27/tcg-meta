# Robot des decks méta

Contenu du dépôt public `tcg-meta`. Une fois par jour, GitHub Actions lance `collecte.py`, qui écrit `data/lorcana.json` et `data/riftbound.json`. TCG Cave lit ces fichiers.

- Lorcana : data from [Lorcanahunter](https://lorcanahunter.com) (API développeur).
- Riftbound : data provided by [TopDeck.gg](https://topdeck.gg) (API v2). Sans part de méta ni taux de victoire, conformément aux [règles de Riot](https://developer.riotgames.com/policies/riftbound).

Aucun nom de joueur n'est publié. Projet personnel et non commercial, sans lien avec Disney, Ravensburger ou Riot Games.

## Secrets

Dans Settings → Secrets and variables → Actions : `LORCANAHUNTER_CLIENT_ID`, `LORCANAHUNTER_CLIENT_SECRET`, `TOPDECK_API_KEY`. Une source sans clé est ignorée.

## Tests

`python3 -m unittest discover -s tests`
