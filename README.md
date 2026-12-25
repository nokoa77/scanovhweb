# scanovhweb

Application web locale pour suivre les serveurs OVHcloud ECO et leurs variantes RAM/disques.

## Fonctionnalités

- Configuration d’un serveur de référence avec prix TTC et caractéristiques, sauvegardée dans `data/state.json`.
- Filtre **8 cœurs / 16 threads** appliqué par défaut.
- Scan manuel et scans automatiques à **9h, 12h, 15h et 18h**, heure locale du serveur.
- Historique de tous les scans, persisté dans `data/state.json`.
- Notification email des nouvelles offres disponibles via les paramètres SMTP de `.env`.
- Tableau avec colonnes RAM et disques, une ligne par variante de configuration et prix TTC récurrent total (plan + options RAM/disques).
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

## Emails

Copiez `.env.example` vers `.env` et renseignez `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` et `SMTP_TO`. Activez ensuite `EMAIL_ENABLED=true`.

## API locale

- `/api/status` : état du scan, progression et erreur éventuelle.
- `/api/servers` : variantes du dernier scan.
- `/api/report` : rapport complet du dernier scan.
- `/api/history` : historique de tous les scans.

Pendant un scan, la page se recharge automatiquement à sa fin.

## Tests

```bash
python3 -m unittest discover -s tests -v
```
