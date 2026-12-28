# scanovhweb

Application web locale pour suivre les serveurs OVHcloud ECO et leurs variantes RAM/disques.

## Fonctionnalités

- Configuration d’un serveur de référence avec prix TTC et caractéristiques, sauvegardée dans `data/state.json`.
- Filtres : **France + 8c/16t** par défaut, **tous les serveurs France**, et jusqu’à 5 filtres personnalisés générés par LLM, avec critères SSD/NVMe/SATA à inclure ou exclure.
- Scan manuel et scans automatiques planifiables depuis l’accueil, avec une plage horaire, un intervalle et une minute configurables. Par défaut : **9h, 12h, 15h et 18h**.
- Interface responsive avec navigation par onglets (`Accueil`, `Résultats`, `Planif.`, `Réglages`), fiches d’offres dépliables sur mobile et accueil avec chiffres clés/meilleure affaire.
- Frais d’installation HT/TTC calculés pour chaque variante et affichés dans les résultats et les notifications.
- Offres triées par prix récurrent TTC croissant, avec les prix inconnus en dernier.
- Historique de tous les scans, persisté dans `data/state.json` ; l’accueil n’affiche que les 10 derniers scans et les anciens sont dans `/archives`.
- Mention **ISO** pour un scan identique au précédent, avec lien vers le détail complet.
- Dates des scans converties dans le fuseau configuré et affichées sans les secondes.
- Progression pendant le scan en **5 étapes**, actualisée automatiquement dans la page.
- Analyse LLM des différences avec le serveur de référence dans une colonne dédiée.
- Notification email des nouvelles offres disponibles via les paramètres SMTP de `.env`.
- Tableau avec colonnes RAM, disques, fréquences CPU base/max, prix TTC récurrent total (plan + options RAM/disques) et analyse LLM.
- Comparaison du prix TTC de chaque variante avec le serveur de référence.

## Usage local uniquement

Cette application est volontairement **loopback-only** : elle écoute sur `127.0.0.1:4001` et refuse tout autre binding. Elle n’est pas prévue pour être exposée publiquement ou derrière un reverse proxy.

### Docker sur Linux

```bash
cp .env.example .env
docker compose up --build
```

Ouvrez [l’application locale](http://127.0.0.1:4001).

Le conteneur utilise `network_mode: host` et aucun port n’est publié. Les données sont persistées dans `./data`.

Variante sans Compose :

```bash
docker build -t scanovhweb .
docker run --rm --network host --env-file .env -v "$PWD/data:/data" scanovhweb
```

### Sans Docker

```bash
python3 -m scanovhweb
```

## Planification

Le formulaire **Planification des scans** de l’accueil permet d’activer ou désactiver les scans automatiques et de choisir l’heure de début, l’heure de fin, l’intervalle en heures et la minute. La configuration est conservée dans `data/state.json` et prise en compte par le planificateur sans redémarrage.

Pour un scan toutes les heures à la minute 32, renseigne **début 0h**, **fin 23h**, **intervalle 1 h** et **minute 32**. Les scans auront alors lieu à 00:32, 01:32, etc., dans le fuseau configuré.

## Fuseau horaire

Le fuseau utilisé pour les scans automatiques, les dates et le dernier scan automatique est configurable avec `APP_TIMEZONE` dans `.env`. La valeur par défaut est `Europe/Paris` ; utilisez un fuseau IANA comme `Europe/Paris`, `Europe/London` ou `UTC`.

## Emails

Copiez `.env.example` vers `.env` et renseignez `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` et `SMTP_TO`. Activez ensuite `EMAIL_ENABLED=true`.

Pour un serveur SMTP en SSL implicite (port 465), mettez `SMTP_USE_SSL=true` et `SMTP_USE_TLS=false`. Pour STARTTLS (port 587), laissez `SMTP_USE_TLS=true` et `SMTP_USE_SSL=false`. `SMTP_TIMEOUT` règle le timeout en secondes. Les erreurs SMTP et LLM sont visibles dans les logs Docker.

## Accès

Identifiant par défaut : `admin`, mot de passe par défaut : `NASC`.
Personnalisez `APP_USERNAME` et `APP_PASSWORD` dans `.env`.

## LLM (Mistral par défaut)

Renseignez `LLM_API_KEY` dans `.env`. `LLM_BASE_URL` et `LLM_MODEL` sont configurables ; le modèle par défaut est `mistral-large-latest`. Le prompt de budget considère **+30 %/mois acceptable**, **+50 %/mois limite** et **au-delà de +75 %/mois trop cher**. Sans clé API, les fonctions LLM sont désactivées.

Les filtres de disques sont générés avec des champs structurés et sont aussi déduits de la description si le LLM les omet. Pendant l’enrichissement, la progression indique l’offre en cours, par exemple **« Analyse LLM de l’offre 10 sur 15 »**.

## API locale

- `/api/status` : état du scan, progression, planification et erreur éventuelle.
- `/api/servers` : variantes du dernier scan.
- `/api/report` : rapport complet du dernier scan.
- `/api/history` : historique de tous les scans.
- `/resultats`, `/planification` et `/reglages` : écrans dédiés accessibles depuis la navigation.
- `/archives` : page des archives des scans.
- `/scans/<index>` : détail d’un scan.

Pendant un scan, la progression en 5 étapes est actualisée toutes les 2 secondes et la page se recharge automatiquement à sa fin.

## Publication GHCR

Sur une machine avec Docker et un token GitHub ayant le droit `write:packages` :

```bash
docker build -t ghcr.io/nokoa77/scanovhweb:latest .
echo "$GITHUB_TOKEN" | docker login ghcr.io -u nokoa77 --password-stdin
docker push ghcr.io/nokoa77/scanovhweb:latest
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```
