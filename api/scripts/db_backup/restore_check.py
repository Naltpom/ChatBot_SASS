"""Contrôle de restauration : la copie est relue depuis le stockage, restaurée dans un Postgres temporaire lancé dans
le conteneur, vérifiée, puis tout est effacé. Résultat noté dans `restore_ok` de la ligne de la copie ; un échec est
alerté par la surveillance de l'API.

Le serveur temporaire n'écoute que sur une socket Unix dans son dossier de /tmp : il n'est joignable par personne
d'autre et n'entre pas en conflit avec un autre Postgres. initdb refuse de tourner en root : le conteneur tourne en
utilisateur postgres.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from typing import Optional

from .config import Conn, clean_error
from .dump import BackupError, Pg, default_runner, file_digest
from .storage import Storage

EXTENSIONS = ("vector", "pg_trgm", "unaccent")
DEFAULT_TABLES = ("users",)
START_TIMEOUT_SECONDS = 120
_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class Result:
    ok: bool
    code: Optional[str] = None
    message: str = ""


def tables_from_env(value: Optional[str]) -> tuple[str, ...]:
    """DB_BACKUP_CHECK_TABLES : tables qui doivent être non vides après restauration, séparées par des virgules."""
    names = tuple(t.strip() for t in (value or "").split(",") if t.strip())
    bad = [t for t in names if not _IDENT.match(t)]
    if bad:
        raise ValueError("nom de table invalide dans DB_BACKUP_CHECK_TABLES")
    return names or DEFAULT_TABLES


def fetch(storage: Storage, key: str, path: str) -> None:
    """Télécharge la copie et vérifie son sha256 (métadonnée posée à l'envoi)."""
    meta = storage.download(key, path)
    sha256, _ = file_digest(path)
    expected = (meta or {}).get("sha256")
    if expected and expected != sha256:
        raise BackupError("sha256_mismatch", "la copie téléchargée ne correspond pas à son sha256")


class TempServer:
    """Postgres jetable (initdb, pg_ctl) dans un dossier de /tmp, effacé à la sortie."""

    def __init__(self, bin_dir: str = "", runner=default_runner, base_dir: str = "/tmp"):
        self.bin_dir, self.runner, self.base_dir = bin_dir, runner, base_dir
        self.root = ""
        self.started = False

    def _pg(self) -> Pg:
        return Pg(self.conn("postgres"), self.bin_dir, self.runner)

    def conn(self, dbname: str) -> Conn:
        return Conn(host=self.root, port=5432, dbname=dbname, user="postgres")

    def __enter__(self) -> "TempServer":
        # /tmp plutôt que TMPDIR : le chemin de la socket Unix est limité à une centaine de caractères.
        self.root = tempfile.mkdtemp(prefix="db_check-", dir=self.base_dir)
        try:
            pg = self._pg()
            data = os.path.join(self.root, "data")
            pg.run([pg.bin("initdb"), "-D", data, "-U", "postgres", "--auth=trust", "-E", "UTF8", "--no-sync"],
                   timeout=START_TIMEOUT_SECONDS, code="restore_server")
            options = f"-c listen_addresses='' -k {self.root} -p 5432 -c fsync=off"
            pg.run([pg.bin("pg_ctl"), "-D", data, "-l", os.path.join(self.root, "server.log"), "-w",
                    "-t", str(START_TIMEOUT_SECONDS), "-o", options, "start"],
                   timeout=START_TIMEOUT_SECONDS + 10, code="restore_server")
            self.started = True
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc) -> None:
        if self.started:
            pg = self._pg()
            try:
                pg.run([pg.bin("pg_ctl"), "-D", os.path.join(self.root, "data"), "-m", "immediate", "-w", "stop"],
                       timeout=START_TIMEOUT_SECONDS, code="restore_server")
            except BackupError:
                pass
            self.started = False
        if self.root:
            shutil.rmtree(self.root, ignore_errors=True)

    def psql(self, sql: str, dbname: str = "postgres", code: str = "restore_check") -> str:
        return self._pg().psql(sql, conn=self.conn(dbname), code=code)


def verify(server: TempServer, dbname: str, tables: tuple[str, ...]) -> None:
    found = set(server.psql("SELECT extname FROM pg_extension;", dbname).split())
    missing = [e for e in EXTENSIONS if e not in found]
    if missing:
        raise BackupError("restore_extensions", "extensions absentes après restauration : " + ", ".join(missing))
    if server.psql("SELECT to_regclass('public.alembic_version') IS NOT NULL;", dbname) != "t" or \
            server.psql("SELECT count(*) FROM alembic_version;", dbname) in ("", "0"):
        raise BackupError("restore_alembic", "alembic_version absente ou vide après restauration")
    for table in tables:
        if server.psql(f"SELECT to_regclass('public.{table}') IS NOT NULL;", dbname) != "t":
            raise BackupError("restore_empty_table", f"table {table} absente après restauration")
        if server.psql(f'SELECT count(*) FROM public."{table}";', dbname) == "0":
            raise BackupError("restore_empty_table", f"table {table} vide après restauration")


def check(storage: Storage, key: str, bin_dir: str = "", tables: tuple[str, ...] = DEFAULT_TABLES,
          runner=default_runner) -> Result:
    workdir = tempfile.mkdtemp(prefix="db_check-dl-")
    try:
        path = os.path.join(workdir, "copie.dump")
        try:
            fetch(storage, key, path)
        except BackupError:
            raise
        except Exception as e:  # noqa: BLE001 — toute erreur du client S3 devient un contrôle en échec
            raise BackupError("restore_download", f"lecture de la copie : {type(e).__name__} {e}") from e
        with TempServer(bin_dir, runner) as server:
            server.psql("CREATE DATABASE restore_check;")
            Pg(server.conn("postgres"), bin_dir, runner).restore(path, server.conn("restore_check"))
            verify(server, "restore_check", tables)
        return Result(True)
    except BackupError as e:
        return Result(False, e.code, clean_error(e.message))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def record(pg: Pg, key: str, result: Result) -> None:
    """`restore_ok` de la copie `key` ; en échec, code et message du contrôle."""
    if result.ok:
        sql = "UPDATE db_backup_runs SET restore_ok = true WHERE object_key = :'key';"
        variables = {"key": key}
    else:
        sql = ("UPDATE db_backup_runs SET restore_ok = false, error_code = :'code', error = :'err' "
               "WHERE object_key = :'key';")
        variables = {"key": key, "code": (result.code or "restore_check")[:40], "err": result.message}
    try:
        pg.psql(sql, variables)
    except BackupError as e:
        print(f"db_backup : contrôle de restauration non noté dans db_backup_runs ({e.code})")


def selftest(bin_dir: str = "", runner=default_runner) -> None:
    """Sans stockage ni base externe : initdb, démarrage, extensions de la base, arrêt. Lève BackupError sinon."""
    with TempServer(bin_dir, runner) as server:
        for ext in EXTENSIONS:
            server.psql(f"CREATE EXTENSION {ext};", code="selftest")
        found = set(server.psql("SELECT extname FROM pg_extension;").split())
        if not set(EXTENSIONS) <= found:
            raise BackupError("selftest", "extensions absentes")
