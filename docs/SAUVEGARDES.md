# Sauvegardes de la base

Copie de la base Postgres de production chaque nuit dans un bucket S3, hors du serveur. Code : `api/scripts/db_backup/`
(service compose `db-backup`, image `api/Dockerfile.db-backup`) ; surveillance : `api/src/services/db_backups.py`.

## Où sont les copies

| élément | valeur |
|---|---|
| bucket | `chapote-db-backups` (OVH Object Storage, région GRA), privé, sans versioning |
| clé d'une copie | `postgres/AAAA/MM/chapote-AAAA-MM-JJTHHMMSSZ-<8 hex>.dump` (heure UTC, format custom de `pg_dump`) |
| métadonnées | `sha256`, `size-bytes`, `server-version` |
| durée de conservation | 30 jours, par la règle de cycle de vie du bucket ; envois multipart inachevés purgés au bout d'1 jour |
| accès | utilisateur S3 `chapote-backup` : lecture, écriture, liste ; **pas** de `s3:DeleteObject` |

- Aucune copie n'est gardée sur le disque du serveur : le fichier du dump vit dans le conteneur le temps de l'envoi.
- Le service n'efface ni n'écrase jamais rien : avant chaque envoi, il vérifie que la clé n'existe pas (sinon : échec
  `key_exists`). Seule la règle de cycle de vie supprime les copies. À la création ou à la modification de cette règle,
  vérifier que son filtre de préfixe couvre `postgres/`.
- Quiconque a les clés de `chapote-backup` peut lire toutes les données copiées.

## Réglages

Dans le `.env` du serveur seulement (jamais en CI ni dans le dépôt), lus par le service `db-backup` de
`docker-compose.prod.yml` :

| variable | rôle | défaut |
|---|---|---|
| `S3_ENDPOINT`, `S3_REGION` | point d'accès S3 d'OVH | — |
| `S3_BUCKET_BACKUPS` | bucket des copies | — |
| `S3_BACKUP_ACCESS_KEY_ID`, `S3_BACKUP_SECRET_ACCESS_KEY` | clés de `chapote-backup` | — |
| `DB_BACKUP_TIME`, `DB_BACKUP_TZ` | heure locale de la copie quotidienne | `03:15`, `Europe/Paris` |
| `DB_BACKUP_PREFIX` | dossier des copies dans le bucket | `postgres` |
| `DB_BACKUP_PG_IMAGE` | image de base (même version majeure que le serveur copié) | `pgvector/pgvector:pg15` |
| `DB_BACKUP_CHECK_TABLES` | tables qui doivent être non vides après restauration (virgules) | `users` |
| `DB_BACKUP_MAX_AGE_HOURS` | (service `api`) alerte sans copie réussie depuis ce nombre d'heures ; 0 : pas de surveillance | `26` |

Sans les variables S3, chaque passage est noté en échec (`config_missing`) et l'alerte part.

## Garder les secrets hors du serveur

La copie contient les jetons des réseaux et des boîtes mail **chiffrés** par les clés du `.env`. Sans ces clés, une
copie restaurée est utilisable pour les comptes et les plannings, mais tous ces jetons sont illisibles. Garder une
copie à jour du `.env` de production (au moins `ENCRYPTION_KEY`, `MAILBOX_ENCRYPTION_KEY`, `JWT_SECRET_KEY`,
`POSTGRES_PASSWORD`, et les clés S3 de sauvegarde) **hors du serveur**, dans le gestionnaire de mots de passe. Toute
modification de ces clés se reporte aussi là.

## Déroulé d'une nuit

1. Le service `db-backup` (boucle Python, `restart: unless-stopped`, livré et relancé par `deploy.sh`) se réveille à
   `DB_BACKUP_TIME`. Au démarrage, il fait une copie tout de suite s'il n'y en a pas eu de réussie depuis 24 h.
2. Il note un passage `running` dans la table `db_backup_runs`, vérifie que `pg_dump` n'est pas plus ancien que le
   serveur (sinon `pg_dump_too_old`), lance `pg_dump --format=custom --lock-wait-timeout=5min`, envoie la copie, puis
   note `ok` avec la clé, la taille, le sha256 et la version du serveur.
3. **Contrôle de restauration** : la copie est relue depuis le bucket, son sha256 vérifié, puis restaurée dans un
   Postgres temporaire lancé dans le conteneur (`initdb` dans `/tmp`, socket Unix seulement). Vérifications :
   extensions `vector`, `pg_trgm`, `unaccent` ; table `alembic_version` présente et remplie ; tables de
   `DB_BACKUP_CHECK_TABLES` non vides. Puis le serveur temporaire et ses fichiers sont effacés. Le résultat va dans
   `restore_ok` (en échec : `restore_ok` faux, avec code et message ; une erreur imprévue du contrôle est notée en
   échec avec le code `restore_unexpected`).

Mémoire et disque : le contrôle occupe quelques minutes la nuit l'équivalent de la taille de la base.

## Alerte

L'API (qui n'a pas les clés S3) lit `db_backup_runs` une fois par heure et envoie un e-mail à chaque admin de chapote
(superadmins compris) pour :

- une copie en échec (`failed`, avec son code) ;
- un contrôle de restauration en échec (`ok` avec `restore_ok` faux) ;
- une copie `ok` restée sans résultat de contrôle (`restore_ok` vide) plus de 3 h après sa fin (contrôle interrompu,
  service arrêté pendant le contrôle) ;
- un passage resté `running` plus de 3 h (passé en `failed`, code `interrupted`) ;
- aucune copie réussie depuis `DB_BACKUP_MAX_AGE_HOURS` (service arrêté, jamais lancé) : ligne `missing`, au plus une
  par 24 h.

Chaque ligne n'est alertée qu'une fois (`alerted_at`).

## Commandes

Depuis le dossier du dépôt sur le serveur :

```sh
# Réglages, base, version de pg_dump et accès au bucket, sans rien écrire (lancé aussi en fin de deploy.sh)
docker compose -f docker-compose.prod.yml run --rm db-backup python3 -m db_backup check
# Une copie maintenant, avec son contrôle de restauration
docker compose -f docker-compose.prod.yml run --rm db-backup python3 -m db_backup run
# Copies présentes dans le bucket (date, taille, clé)
docker compose -f docker-compose.prod.yml run --rm db-backup python3 -m db_backup list
# Postgres temporaire et extensions, sans bucket ni base (aussi lancé en CI)
docker compose -f docker-compose.prod.yml run --rm db-backup python3 -m db_backup selftest
# Derniers passages
docker compose -f docker-compose.prod.yml exec db psql -U <utilisateur> -d <base> \
  -c "SELECT id, status, started_at, object_key, restore_ok, error_code FROM db_backup_runs ORDER BY id DESC LIMIT 10"
```

## Télécharger une copie

Avec n'importe quel client S3, et les clés de `chapote-backup` placées dans l'environnement (jamais en argument) :

```sh
export AWS_ACCESS_KEY_ID=… AWS_SECRET_ACCESS_KEY=…     # depuis le gestionnaire de mots de passe
aws --endpoint-url "$S3_ENDPOINT" --region "$S3_REGION" s3 ls s3://chapote-db-backups/postgres/ --recursive
aws --endpoint-url "$S3_ENDPOINT" --region "$S3_REGION" s3 cp s3://chapote-db-backups/<clé> ./copie.dump
sha256sum copie.dump    # à comparer à la métadonnée sha256 (aws s3api head-object)
```

## Restaurer

La base cible doit exister et être vide. La restauration se fait d'un bloc (`--single-transaction --exit-on-error`) :
au premier échec, rien n'est gardé.

**Mot de passe** : jamais dans une URL ni un argument de commande (visible dans la liste des processus et
l'historique du shell). `restore --to` refuse une URL qui en contient un ; il est lu dans `PGPASSWORD` :

```sh
read -rs PGPASSWORD && export PGPASSWORD
docker compose -f docker-compose.prod.yml run --rm -e PGPASSWORD db-backup \
  python3 -m db_backup restore --key <clé> --to "postgresql://<utilisateur>@<hôte>:<port>/<base>?sslmode=require"
unset PGPASSWORD
```

`restore` télécharge la copie, vérifie son sha256, puis lance
`pg_restore --no-owner --no-privileges --exit-on-error --single-transaction`. Avec un fichier déjà téléchargé :
`PGPASSWORD=… pg_restore --no-owner --no-privileges --exit-on-error --single-transaction -h <hôte> -p <port> -U <utilisateur> -d <base> copie.dump`
(un `pg_restore` de version majeure supérieure ou égale à celle de la copie).

### Nouveau serveur

1. Installer le dépôt et le `.env` (copie gardée hors du serveur, voir plus haut), démarrer seulement `db`.
2. Restaurer la dernière copie dans la base `POSTGRES_DB` vide, avec l'utilisateur `POSTGRES_USER`.
3. `./deploy.sh` : les migrations alembic partent de la version contenue dans la copie, puis toute la stack démarre.
4. Vérifier la connexion, un planning, et `db_backup check`.

### Base gérée OVH

- Restaurer avec `--no-owner --no-privileges` (ce que fait `restore`) : les rôles de la base d'origine n'existent pas
  chez OVH.
- Les extensions `vector`, `pg_trgm` et `unaccent` doivent être autorisées côté OVH : à vérifier avant toute
  migration, **`vector` surtout**. Si l'utilisateur n'a pas le droit de les créer, les activer d'abord depuis
  l'interface OVH.
- Prendre l'URL de connexion fournie par OVH, sans mot de passe, avec `?sslmode=require`.
- Pour copier ensuite cette base : mettre son URL dans `DATABASE_URL` (avec `ssl=require`) et `DB_BACKUP_PG_IMAGE` à
  la version majeure du serveur (par exemple `pgvector/pgvector:pg16`) ; sinon les copies échouent en
  `pg_dump_too_old`, et l'alerte part.

## Cas connus

- `pg_dump` pendant une migration : l'attente de verrou est bornée à 5 min, la copie échoue alors en `dump_failed`,
  alertée, et la nuit suivante repart normalement (ou `run` à la main).
- Version du serveur supérieure à celle de l'image : `pg_dump_too_old`, voir `DB_BACKUP_PG_IMAGE`.
