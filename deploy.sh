#!/usr/bin/env bash
# Déploiement / mise à jour de ChatBot SaaS (chapote.fr).
# Récupère le dernier code, rebuild les images et redémarre la stack prod.
#
# ORDRE DE DÉPLOIEMENT (important) : l'app ne migre PLUS au démarrage (sinon, en
# multi-worker, la migration bloque le boot de TOUS les réplicas). Les migrations
# Alembic sont une étape DÉDIÉE, jouée UNE seule fois, AVANT de (re)démarrer l'app :
#   1) build des images   2) `alembic upgrade head` (un seul process)   3) up -d.
# L'app suppose donc une base déjà migrée. Voir docs/CI.md + README.
# Usage : ./deploy.sh
set -euo pipefail
cd "$(dirname "$0")"

# Branche à déployer : 1er argument (passé par le workflow Deploy), `master` par
# défaut. On checkout PUIS reset --hard sur origin/<branche> pour que le serveur
# reflète EXACTEMENT la branche choisie. Indispensable : un simple `git pull`
# pullait l'upstream de la branche COURANTE — si le serveur restait parké sur une
# vieille branche (ex. un hotfix), tous les déploiements re-livraient ce vieux
# code en silence (le workflow affichait quand même « success »). Les fichiers
# non suivis (sauvegardes .env.bak, etc.) sont préservés par reset --hard.
DEPLOY_BRANCH="${1:-master}"
echo "==> checkout + sync sur la branche : ${DEPLOY_BRANCH}"
git fetch origin --quiet
git checkout "${DEPLOY_BRANCH}"
git reset --hard "origin/${DEPLOY_BRANCH}"

# Version déployée (docs/CI.md « Versions ») : le tag vX.Y.Z posé par le workflow Deploy sur master
# (« v1.1.2 »), sinon le dernier tag + l'écart (« v1.1.2-3-gabc1234 », autre branche), sinon le sha court.
# Passée aux builds (docker-compose.prod.yml) : API (GET /api/version), cm, chapote.fr, music.
git fetch origin --tags --force --quiet || echo "   ⚠ tags non récupérés : version approximative" >&2
APP_VERSION="$(git describe --tags --match 'v[0-9]*' --always 2>/dev/null || git rev-parse --short HEAD)"
export APP_VERSION
echo "==> version : ${APP_VERSION}"

# Mois de la base de géolocalisation DB-IP téléchargée au build de l'API (api/Dockerfile, repli sur le mois précédent).
GEOIP_MONTH="$(date +%Y-%m)"
export GEOIP_MONTH

# -----------------------------------------------------------------------------
# Build du plugin WordPress « Chapote Bot Manager » (AVANT le build de l'app)
# -----------------------------------------------------------------------------
# Produit, dans app/public/downloads/ (servi par nginx de l'app sous /downloads/) :
#   - chapote-bot-manager-VERSION.zip  archive versionnée (dossier racine chapote-bot-manager/)
#   - chapote-bot-manager.zip          dernier stable (copie de l'archive ci-dessus)
#   - chapote-bot-manager.json         manifeste d'auto-update WordPress
# Idempotent : régénère tout à chaque exécution ; ne conserve que les 5 archives
# versionnées les plus récentes. Robuste : n'interrompt jamais le déploiement de
# l'app (warnings non bloquants).
build_wp_plugin() {
  local plugin_parent="integrations/wordpress"
  local plugin_slug="chapote-bot-manager"
  local plugin_dir="${plugin_parent}/${plugin_slug}"
  local plugin_main="${plugin_dir}/${plugin_slug}.php"
  local downloads_dir="app/public/downloads"

  # Le plugin peut être absent sur d'anciennes branches : on n'échoue pas le deploy.
  if [ ! -f "$plugin_main" ]; then
    echo "   ⚠ plugin introuvable ($plugin_main) — étape ignorée." >&2
    return 0
  fi

  # 1) Version lue dans l'en-tête du plugin (ligne « Version: X.Y.Z »).
  local version
  version="$(grep -m1 -E '^[[:space:]]*\*?[[:space:]]*Version:' "$plugin_main" 2>/dev/null \
    | sed -E 's/.*Version:[[:space:]]*//; s/[[:space:]]*$//' || true)"
  if [ -z "$version" ]; then
    echo "   ⚠ version introuvable dans $plugin_main — étape ignorée." >&2
    return 0
  fi
  echo "   version détectée : $version"

  mkdir -p "$downloads_dir"

  # Chemins absolus : l'archive est créée depuis le dossier parent du plugin
  # pour que le zip contienne un dossier racine « chapote-bot-manager/ » (exigence WP).
  local downloads_abs zip_abs
  downloads_abs="$(cd "$downloads_dir" && pwd)"
  zip_abs="${downloads_abs}/${plugin_slug}-${version}.zip"

  # 2) Archive versionnée, en excluant .git, node_modules et fichiers .map.
  rm -f "$zip_abs"
  if command -v zip >/dev/null 2>&1; then
    ( cd "$plugin_parent" && zip -r -q -X "$zip_abs" "$plugin_slug" \
        -x "${plugin_slug}/.git/*" "${plugin_slug}/node_modules/*" "*.map" )
  elif command -v python3 >/dev/null 2>&1; then
    # Repli sans la commande `zip` : module zipfile de Python 3.
    python3 - "$plugin_dir" "$plugin_slug" "$zip_abs" <<'PY'
import os, sys, zipfile
src, slug, out = sys.argv[1], sys.argv[2], sys.argv[3]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk(src):
        # Exclure .git et node_modules de la descente.
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules")]
        for name in files:
            if name.endswith(".map"):
                continue
            full = os.path.join(root, name)
            rel = os.path.relpath(full, src)
            # Préfixe « chapote-bot-manager/ » = dossier racine dans l'archive.
            z.write(full, os.path.join(slug, rel))
PY
  else
    echo "   ✗ ni 'zip' ni 'python3' disponibles — archive non générée." >&2
    return 0
  fi
  if [ ! -f "$zip_abs" ]; then
    echo "   ✗ échec de création de l'archive ${zip_abs}." >&2
    return 0
  fi
  echo "   ✓ archive : ${zip_abs}"

  # 3) Copie « dernier stable ».
  cp -f "$zip_abs" "${downloads_abs}/${plugin_slug}.zip"
  echo "   ✓ dernier stable : ${downloads_abs}/${plugin_slug}.zip"

  # 3bis) Variante WordPress.org : MÊME plugin SANS l'updater auto-hébergé.
  #       Un plugin du dépôt .org ne DOIT PAS embarquer son propre updater
  #       (Plugin Check « Plugin Updater Detected » -> rejet ; il court-circuiterait
  #       les MAJ du dépôt). Le chargement est conditionnel (file_exists), donc
  #       l'absence de ce fichier est sans danger. C'est CE zip qu'on soumet à .org.
  local wporg_abs="${downloads_abs}/${plugin_slug}-wporg.zip"
  local updater_rel="${plugin_slug}/includes/class-chapote-bo-updater.php"
  rm -f "$wporg_abs"
  if command -v zip >/dev/null 2>&1; then
    ( cd "$plugin_parent" && zip -r -q -X "$wporg_abs" "$plugin_slug" \
        -x "${plugin_slug}/.git/*" "${plugin_slug}/node_modules/*" "*.map" "$updater_rel" )
  elif command -v python3 >/dev/null 2>&1; then
    python3 - "$plugin_dir" "$plugin_slug" "$wporg_abs" <<'PY'
import os, sys, zipfile
src, slug, out = sys.argv[1], sys.argv[2], sys.argv[3]
skip = "includes/class-chapote-bo-updater.php"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules")]
        for name in files:
            if name.endswith(".map"):
                continue
            rel = os.path.relpath(os.path.join(root, name), src).replace(os.sep, "/")
            if rel == skip:
                continue
            z.write(os.path.join(root, name), os.path.join(slug, rel))
PY
  fi
  [ -f "$wporg_abs" ] && echo "   ✓ variante WordPress.org (sans updater) : ${wporg_abs}"

  # 4) Manifeste d'auto-update (last_updated en ISO 8601 UTC).
  local now_iso
  now_iso="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  cat > "${downloads_abs}/${plugin_slug}.json" <<JSON
{
  "name": "Chapote Bot Manager",
  "slug": "chapote-bot-manager",
  "version": "${version}",
  "download_url": "https://chapote.fr/downloads/chapote-bot-manager.zip",
  "requires": "5.8",
  "tested": "7.0",
  "requires_php": "7.4",
  "last_updated": "${now_iso}",
  "homepage": "https://chapote.fr"
}
JSON
  echo "   ✓ manifeste : ${downloads_abs}/${plugin_slug}.json"

  # 5) Prune : ne garder que les 5 archives versionnées les plus récentes
  #    (chapote-bot-manager-X.Y.Z.zip uniquement ; le « dernier stable » sans
  #    version et la variante « -wporg » ne commencent pas par un chiffre -> préservés).
  local old
  old="$(ls -1t "${downloads_abs}/${plugin_slug}"-[0-9]*.zip 2>/dev/null | tail -n +6 || true)"
  if [ -n "$old" ]; then
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      rm -f "$f" && echo "   ↪ purge ancienne archive : $(basename "$f")"
    done <<< "$old"
  fi
}
echo "==> build plugin WordPress (chapote-bot-manager)"
build_wp_plugin

echo "==> build images (api, app, music, cm, emails)"
docker compose -f docker-compose.prod.yml build

# Migrations Alembic AVANT de (re)démarrer l'app : un SEUL process, hors runtime.
# `run --rm` réutilise l'image/env du service api (DATABASE_URL, etc.) et override
# la commande. L'advisory lock (env.py) sérialise/borne toute acquisition.
# Idempotent : base déjà à head -> aucun DDL. Échec ici => on N'AVANCE PAS au up
# (set -e), l'ancienne app reste en place plutôt que tourner sur un schéma faux.
echo "==> migrations Alembic (alembic upgrade head, hors boot app)"
docker compose -f docker-compose.prod.yml run --rm api alembic upgrade head

echo "==> up -d (recréation des conteneurs modifiés)"
docker compose -f docker-compose.prod.yml up -d

echo "==> attente santé API"
for i in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:10080/health >/dev/null 2>&1; then
    echo "✅ API en ligne : $(curl -fsS http://127.0.0.1:10080/health)"
    break
  fi
  sleep 2
done

# Worker des tâches de fond (publications à l'heure, suivi, notifications) : battement vu par son healthcheck.
# Non bloquant, comme les contrôles ci-dessous : seulement signalé.
echo "==> attente santé worker"
WORKER_STATE=""
for i in $(seq 1 60); do
  WORKER_STATE="$(docker inspect -f '{{.State.Health.Status}}' chatbot-worker 2>/dev/null || true)"
  [ "$WORKER_STATE" = "healthy" ] && break
  sleep 2
done
if [ "$WORKER_STATE" = "healthy" ]; then
  echo "✅ worker en ligne"
else
  echo "⚠ worker pas en bonne santé (${WORKER_STATE:-absent}) : docker logs chatbot-worker" >&2
fi

# emails.chapote.fr : le conteneur nginx répond (le module lui-même dépend d'EMAILS_ENABLED).
# Non bloquant : un échec ici n'annule pas le déploiement, il est seulement signalé.
EMAILS_PORT_VAL="$(grep -E '^EMAILS_PORT=' .env 2>/dev/null | tail -1 | cut -d= -f2)"
if curl -fsS -o /dev/null "http://127.0.0.1:${EMAILS_PORT_VAL:-3004}/" 2>/dev/null; then
  echo "✅ emails.chapote.fr (conteneur emails) en ligne"
else
  echo "⚠ conteneur emails injoignable sur 127.0.0.1:${EMAILS_PORT_VAL:-3004}" >&2
fi

# Copie de la base (docs/SAUVEGARDES.md) : réglages, base et bucket joignables. Non bloquant, comme ci-dessus.
if docker compose -f docker-compose.prod.yml run --rm db-backup python3 -m db_backup check; then
  echo "✅ copie de la base : contrôle OK"
else
  echo "⚠ copie de la base : contrôle en échec (voir ci-dessus)" >&2
fi

echo "==> état de la stack"
docker compose -f docker-compose.prod.yml ps
echo "✅ Déploiement terminé — https://chapote.fr"
