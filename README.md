# scanovhweb

Application web locale pour suivre les serveurs OVHcloud ECO et leurs variantes RAM/disques.

## Fonctionnalités

- Configuration d’un serveur de référence avec loyer récurrent TTC, frais d’installation, caractéristiques et préférences de serveur en langage naturel, sauvegardée dans `data/state.json`.
- Préférences de serveur indicatives et filtres d’offres éliminatoires clairement distingués. Les filtres peuvent porter sur les pays, cœurs/threads, la plage CPU, la RAM min/max, les frais d’installation max TTC, le loyer récurrent max TTC et les types de disques.
- Scan manuel et deux passages automatiques optionnels et indépendants, configurés dans **Réglages → Planification**, avec chacun une plage horaire, un intervalle et une minute configurables. Par défaut, le premier passage est à **9h, 12h, 15h et 18h**.
- Interface responsive avec navigation par onglets (`Accueil`, `Résultats`, `Planification` — raccourci vers Réglages, `Réglages`, `Archives`, `Déconnexion`), icônes distinctes et déconnexion en rouge, fiches d’offres dépliables sur mobile et accueil avec chiffres clés/meilleure affaire.
- Frais d’installation HT/TTC calculés pour chaque variante et affichés dans les résultats et les notifications.
- Offres triées par prix récurrent TTC croissant, avec les prix inconnus en dernier. La meilleure affaire de l’accueil renvoie directement vers OVHcloud.
- Historique de tous les scans, persisté dans `data/state.json` ; la page Résultats n’affiche que le dernier scan, y compris en version complète s’il est ISO. `/archives` présente les scans du plus récent au plus ancien, numérotés chronologiquement (le plus ancien = 1), avec le meilleur prix.
- L’accueil rappelle la date et le type du scan utilisé. Si le dernier scan est ISO, un lien permet encore d’ouvrir les derniers résultats complets connus.
- Mention **ISO** avec le nombre de réponses et le meilleur prix dans les archives ; la page Résultats affiche directement le contenu du dernier scan même s’il est ISO.
- Dates des scans converties dans le fuseau configuré et affichées sans les secondes.
- Progression pendant le scan en **5 étapes**, actualisée automatiquement dans la page.
- Analyse LLM des différences avec le serveur de référence dans une colonne dédiée.
- Notification email des nouvelles offres disponibles, avec destinataire, activation globale et choix indépendant pour les scans automatiques ou manuels dans **Réglages → Alertes e-mail** ; le serveur SMTP reste configurable dans `.env`.
- Tableau avec colonnes RAM, disques, fréquences CPU base/max, prix TTC récurrent total (plan + options RAM/disques) et analyse LLM.
- Connexion par un formulaire web avec mot de passe et cookie de session ; l’authentification Basic reste disponible pour les clients API.

## Usage local uniquement

Cette application est volontairement **loopback-only** : elle écoute sur `127.0.0.1:4001` et refuse tout autre binding. Elle n’est pas prévue pour être exposée publiquement ou derrière un reverse proxy.

### Docker sur Linux

```bash
cp .env.example .env
docker compose up --build
```

Ouvrez [l’application locale](http://127.0.0.1:4001).

Le conteneur utilise `network_mode: host` et aucun port n’est publié. Les données sont persistées dans `./data`.

Les logs applicatifs sont envoyés sur la sortie standard/erreur du conteneur. Pour les suivre pendant l’utilisation :

```bash
docker compose logs -f --tail=200 scanovhweb
```

Le niveau `INFO` affiche le démarrage, les scans, les appels de génération de filtre et les erreurs détaillées. Pour voir aussi les requêtes LLM sans journaliser les clés API, passez `LOG_LEVEL=DEBUG` dans `.env` puis recréez le conteneur.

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

Le formulaire **Planification des scans** se trouve dans **Réglages**, dans la section `Planification`. Le formulaire permet de configurer deux passages indépendants. Chaque passage a son propre bouton d’activation, son heure de début, son heure de fin, son intervalle en heures et sa minute. La configuration est conservée dans `data/state.json` et prise en compte par le planificateur sans redémarrage. L’ancienne route `/planification` redirige vers cette section.

Pour un scan toutes les heures à la minute 32, renseigne **début 0h**, **fin 23h**, **intervalle 1 h** et **minute 32**. Les scans auront alors lieu à 00:32, 01:32, etc., dans le fuseau configuré. Le second passage peut utiliser un autre créneau ; s’il coïncide avec un scan déjà lancé, il est considéré comme couvert.

## Fuseau horaire

Le fuseau utilisé pour les scans automatiques, les dates et les derniers scans automatiques est configurable avec `APP_TIMEZONE` dans `.env`. La valeur par défaut est `Europe/Paris` ; utilisez un fuseau IANA comme `Europe/Paris`, `Europe/London` ou `UTC`.

## Emails

Configurez le serveur SMTP dans `.env` avec `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS`, `SMTP_USE_SSL` et `SMTP_TIMEOUT`. Le destinataire des alertes, l’activation globale et les envois après scans automatiques ou manuels se règlent dans **Réglages → Alertes e-mail**. Les menus **Oui/Non** permettent d’activer indépendamment chaque type de scan. Les anciennes variables `EMAIL_ENABLED` et `SMTP_TO` restent acceptées comme valeurs de secours si aucun réglage d’interface n’a encore été enregistré.

Pour un serveur SMTP en SSL implicite (port 465), mettez `SMTP_USE_SSL=true` et `SMTP_USE_TLS=false`. Pour STARTTLS (port 587), laissez `SMTP_USE_TLS=true` et `SMTP_USE_SSL=false`. `SMTP_TIMEOUT` règle le timeout en secondes. Les erreurs SMTP et LLM sont visibles dans les logs Docker.

## Accès

La page `/login` demande uniquement le mot de passe, configurable avec `APP_PASSWORD` (valeur par défaut : `NASC`). La session utilise un cookie `HttpOnly` et `SameSite=Strict`, avec une expiration de 12 heures. `/logout` termine la session.

`APP_USERNAME` (par défaut : `admin`) et `APP_PASSWORD` restent également utilisables avec l’authentification Basic pour les appels API compatibles.

## Providers IA

Le provider est configurable avec `LLM_PROVIDER` :

- `mistral` (défaut) : renseignez `LLM_API_KEY`. `LLM_BASE_URL` vaut `https://api.mistral.ai/v1` par défaut et `LLM_MODEL` vaut `mistral-5-flash` par défaut.
- `openai-compatible` (aussi accepté : `openai`, `local`) : renseignez `LLM_BASE_URL`, par exemple l’URL `/v1` d’un serveur local, et `LLM_MODEL`. `LLM_API_KEY` est facultatif pour un provider local.

Tous les appels passent par le même client. Pour Mistral, les analyses utilisent `reasoning_effort=low`, `max_tokens=300` et `prompt_cache_key=scanovhweb-reference` ; la génération de filtres utilise `reasoning_effort=low` et `max_tokens=500` pour laisser de la place aux tokens de reasoning. Lorsque le reasoning est actif, le paramètre `temperature` est omis pour éviter l’erreur « temperature is controlled by reasoning_effort ». Les providers OpenAI-compatibles reçoivent un payload standard avec `temperature=0.2`, sans `reasoning_effort` ni `prompt_cache_key`.

Les **préférences de serveur** sont un texte libre et indicatif décrivant le serveur de location idéal : vitesse du CPU, frais d’installation, loyer récurrent et RAM, avec ou sans comparaison au serveur de référence. Elles sont transmises au LLM pour estimer si chaque offre répond peu, moyennement ou beaucoup à ces souhaits. Elles ne suppriment aucune offre et ne constituent pas un filtre.

Les **filtres d’offres** sont au contraire éliminatoires : les variantes qui ne respectent pas le filtre actif sont retirées avant l’analyse. Ils peuvent être créés manuellement ou décrits en langage naturel pour le LLM. Ils couvrent les pays, les cœurs/threads, les disques, la plage de fréquence CPU, la RAM min/max, les frais d’installation max TTC et le loyer récurrent max TTC. La plage CPU est comparée à la plage de fréquences annoncée par OVH ; une valeur inconnue ou absente est exclue lorsque le critère correspondant est actif. Les filtres personnalisés sont numérotés `perso1` à `perso5`, après `défaut1` et `défaut2`, et peuvent être supprimés.

Les variantes ISO réutilisent l’analyse du scan précédent lorsque leur signature est identique.

Pour Mistral, le bouton manuel utilise les appels synchrones et les scans automatiques utilisent l’API Batch JSONL avec `custom_id` égal à la clé de variante. Les autres providers utilisent les appels synchrones, y compris pendant les scans automatiques. Les logs indiquent le nombre d’appels LLM et les tokens prompt, completion, total et cache par scan.

Les filtres sont générés avec des champs structurés et les critères explicitement présents dans la description sont aussi déduits si le LLM les omet. Si la réponse LLM est vide ou illisible, l’application essaie d’extraire un JSON même avec du markdown, puis utilise un fallback déterministe pour les critères reconnaissables (par exemple « France SSD » ou une description CPU/RAM/prix). Les autres réponses invalides conservent une erreur détaillée et sont journalisées avec un extrait de la réponse.

Pendant l’enrichissement, la progression indique l’offre en cours, par exemple **« Analyse LLM de l’offre 10 sur 15 »**.

Référence du modèle Mistral : [Mistral 5 Flash](https://docs.mistral.ai/models/mistral-5-flash).

## API locale

- `/api/status` : état du scan, progression, planification et erreur éventuelle.
- `/api/servers` : variantes du dernier scan.
- `/api/report` : rapport complet du dernier scan.
- `/api/history` : historique de tous les scans.
- `/resultats` et `/reglages` : écrans dédiés accessibles depuis la navigation ; la planification est dans `/reglages#planification`.
- `/planification` : ancienne route redirigée vers `/reglages#planification`.
- `/archives` : page des archives des scans.
- `/scans/<index>` : détail d’un scan.
- `/login` et `/logout` : connexion et déconnexion web.

Pendant un scan, la progression en 5 étapes est actualisée toutes les 2 secondes et la page se recharge automatiquement à sa fin.

## Publication GHCR

Sur une machine avec Docker et un token GitHub ayant le droit `write:packages` :

```bash
docker build -t ghcr.io/nokoa77/scanovhweb:latest .
echo "$GITHUB_TOKEN" | docker login ghcr.io -u nokoa77 --password-stdin
docker push ghcr.io/nokoa77/scanovhweb:latest
```

## Soutien

Si scanovhweb te facilite la vie, tu peux m'offrir un café sur [Ko-fi](https://ko-fi.com/nokoa77) pour m’encourager à continuer !

## Tests

```bash
python3 -m unittest discover -s tests -v
```
