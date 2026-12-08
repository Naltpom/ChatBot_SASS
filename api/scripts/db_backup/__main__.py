"""`python3 -m db_backup <commande>` :

- `loop` : service du conteneur, une copie chaque jour à DB_BACKUP_TIME (fuseau DB_BACKUP_TZ), plus une tout de suite
  au démarrage s'il n'y a pas de copie réussie depuis 24 h ;
- `run` : une copie maintenant ;
- `check` : réglages, base, version de pg_dump et accès au stockage, sans rien écrire ;
- `list` : copies présentes dans le stockage ;
- `restore --key K --to URL` : télécharge la copie K, vérifie son sha256 et la restaure dans la base URL.

Code de sortie 0 si tout va bien, 1 sinon.
"""
from __future__ import annotations

import argparse
import os
import secrets
import shutil
import signal
import sys
import tempfile
import time
from datetime import datetime, timezone
from typing import Optional

from . import runs, schedule
from .config import ConfigError, Settings, clean_error, parse_database_url
from .dump import BackupError, Pg, file_digest
from .storage import Storage, s3_from_settings

SLEEP_STEP_SECONDS = 300


def make_key(now: datetime, prefix: str) -> str:
    """`<prefix>/AAAA/MM/chapote-AAAA-MM-JJTHHMMSSZ-<8 hex>.dump` (UTC) : le suffixe aléatoire sépare deux copies
    de la même seconde."""
    u = now.astimezone(timezone.utc)
    return f"{prefix}/{u:%Y/%m}/chapote-{u:%Y-%m-%dT%H%M%SZ}-{secrets.token_hex(4)}.dump"


def run_backup(settings: Settings, storage: Optional[Storage], pg: Pg, now: Optional[datetime] = None) -> str:
    """Une copie. Rend la clé envoyée ; lève BackupError (noté `failed` dans la table) sinon."""
    run_id = runs.start(pg)
    key: Optional[str] = None
    workdir: Optional[str] = None
    try:
        if storage is None:
            raise BackupError("config_missing", "stockage non configuré : " + ", ".join(settings.missing_storage()))
        server_version = pg.check_dump_version()
        key = make_key(now or datetime.now(timezone.utc), settings.prefix)
        if _exists(storage, key):
            raise BackupError("key_exists", f"la clé {key} existe déjà")
        workdir = tempfile.mkdtemp(prefix="db_backup-")
        path = os.path.join(workdir, "copie.dump")
        pg.dump(path)
        sha256, size = file_digest(path)
        try:
            storage.upload(path, key, {"sha256": sha256, "size-bytes": str(size), "server-version": server_version})
        except Exception as e:  # noqa: BLE001 — toute erreur du client S3 devient un passage en échec
            raise BackupError("upload_failed", f"envoi : {type(e).__name__} {e}") from e
        runs.finish_ok(pg, run_id, key=key, size=size, sha256=sha256, server_version=server_version)
        return key
    except BackupError as e:
        e.message = clean_error(e.message, (pg.conn.password, settings.s3_secret_access_key))
        runs.finish_failed(pg, run_id, code=e.code, error=e.message, key=key if e.code != "key_exists" else None)
        raise
    except Exception as e:  # noqa: BLE001 — passage noté en échec, puis l'erreur remonte
        message = clean_error(f"{type(e).__name__} {e}", (pg.conn.password, settings.s3_secret_access_key))
        runs.finish_failed(pg, run_id, code="unexpected", error=message, key=key)
        raise BackupError("unexpected", message) from e
    finally:
        if workdir:
            shutil.rmtree(workdir, ignore_errors=True)


def _exists(storage: Storage, key: str) -> bool:
    try:
        return storage.exists(key)
    except Exception as e:  # noqa: BLE001
        raise BackupError("storage_unreachable", f"stockage : {type(e).__name__} {e}") from e


def restore(storage: Storage, pg: Pg, key: str, target_url: str) -> None:
    target = parse_database_url(target_url)
    workdir = tempfile.mkdtemp(prefix="db_restore-")
    try:
        path = os.path.join(workdir, "copie.dump")
        meta = storage.download(key, path)
        sha256, _ = file_digest(path)
        expected = (meta or {}).get("sha256")
        if expected and expected != sha256:
            raise BackupError("sha256_mismatch", "la copie téléchargée ne correspond pas à son sha256")
        pg.restore(path, target)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _storage(settings: Settings) -> Optional[Storage]:
    return None if settings.missing_storage() else s3_from_settings(settings)


def _pg(settings: Settings) -> Pg:
    return Pg(parse_database_url(settings.database_url), settings.pg_bin_dir)


def cmd_run(settings: Settings) -> int:
    try:
        key = run_backup(settings, _storage(settings), _pg(settings))
    except ConfigError as e:
        print(f"copie impossible : {e}", file=sys.stderr)
        return 1
    except BackupError as e:
        print(f"copie en échec ({e.code}) : {e.message}", file=sys.stderr)
        return 1
    print(f"copie envoyée : {key}")
    return 0


def cmd_loop(settings: Settings) -> int:
    pg = _pg(settings)
    if schedule.needs_catch_up(runs.last_ok(pg), datetime.now(timezone.utc)):
        print("db_backup : pas de copie réussie depuis 24 h, copie de rattrapage")
        cmd_run(settings)
    while True:
        due = schedule.next_run(datetime.now(timezone.utc), settings.backup_time, settings.backup_tz)
        print(f"db_backup : prochaine copie {due:%Y-%m-%d %H:%M} UTC", flush=True)
        # Attente par tranches : une horloge corrigée ou une veille du serveur ne décale pas le passage.
        while (left := (due - datetime.now(timezone.utc)).total_seconds()) > 0:
            time.sleep(min(left, SLEEP_STEP_SECONDS))
        cmd_run(settings)


def cmd_check(settings: Settings) -> int:
    ok = True
    missing = settings.missing_storage()
    if missing:
        print("stockage : variables manquantes " + ", ".join(missing))
        ok = False
    try:
        schedule.next_run(datetime.now(timezone.utc), settings.backup_time, settings.backup_tz)
        print(f"planification : {settings.backup_time} ({settings.backup_tz})")
    except Exception as e:  # noqa: BLE001
        print(f"planification invalide : {type(e).__name__}")
        ok = False
    try:
        pg = _pg(settings)
        print(f"base : serveur {pg.check_dump_version()}, pg_dump {pg.client_major('pg_dump')}")
        print(f"dernière copie réussie : {runs.last_ok(pg) or 'aucune'}")
    except (BackupError, ConfigError) as e:
        print(f"base : {getattr(e, 'code', 'config')} {clean_error(str(e))}")
        ok = False
    if not missing:
        try:
            s3_from_settings(settings).probe(settings.prefix + "/")
            print(f"stockage : bucket {settings.s3_bucket} joignable")
        except Exception as e:  # noqa: BLE001
            print(f"stockage : {type(e).__name__} {clean_error(str(e), (settings.s3_secret_access_key,))}")
            ok = False
    print("OK" if ok else "ÉCHEC")
    return 0 if ok else 1


def cmd_list(settings: Settings) -> int:
    if settings.missing_storage():
        print("stockage : variables manquantes " + ", ".join(settings.missing_storage()), file=sys.stderr)
        return 1
    for item in s3_from_settings(settings).list(settings.prefix + "/"):
        print(f"{item.modified:%Y-%m-%d %H:%M} {item.size:>14} {item.key}")
    return 0


def cmd_restore(settings: Settings, key: str, target_url: str) -> int:
    if settings.missing_storage():
        print("stockage : variables manquantes " + ", ".join(settings.missing_storage()), file=sys.stderr)
        return 1
    try:
        restore(s3_from_settings(settings), Pg(parse_database_url(target_url), settings.pg_bin_dir), key, target_url)
    except (BackupError, ConfigError) as e:
        print(f"restauration en échec : {getattr(e, 'code', 'config')} {clean_error(str(e))}", file=sys.stderr)
        return 1
    print(f"copie {key} restaurée")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="db_backup")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("loop", "run", "check", "list"):
        sub.add_parser(name)
    p = sub.add_parser("restore")
    p.add_argument("--key", required=True)
    p.add_argument("--to", required=True, help="URL postgresql de la base cible")
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    if args.command == "loop":
        return cmd_loop(settings)
    if args.command == "run":
        return cmd_run(settings)
    if args.command == "check":
        return cmd_check(settings)
    if args.command == "list":
        return cmd_list(settings)
    return cmd_restore(settings, args.key, args.to)


if __name__ == "__main__":
    # PID 1 d'un conteneur : sans gestionnaire, SIGTERM est ignoré et l'arrêt attend le SIGKILL. L'image Postgres
    # arrête ses conteneurs par SIGINT.
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda signum, _frame: sys.exit(128 + signum))
    sys.exit(main())
