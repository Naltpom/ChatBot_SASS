"""Appels des binaires Postgres (psql, pg_dump, pg_restore). Connexion par variables PG* du sous-processus : rien de
secret sur une ligne de commande."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional

from .config import DUMP_TIMEOUT_SECONDS, LOCK_WAIT_TIMEOUT, QUERY_TIMEOUT_SECONDS, Conn, clean_error

# (argv, env, stdin, timeout) → CompletedProcess ; les tests passent un faux.
Runner = Callable[[list[str], dict[str, str], Optional[str], int], subprocess.CompletedProcess]

# Variables du conteneur qui n'ont rien à faire dans un sous-processus (clés du stockage, URL avec mot de passe).
_DROPPED_PREFIXES = ("PG", "S3_", "DATABASE_URL", "AWS_")


class BackupError(Exception):
    """Échec d'un passage, avec un code stable (`pg_dump_too_old`, `key_exists`…) noté dans la table."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code


def default_runner(argv, env, stdin, timeout):
    return subprocess.run(argv, env=env, input=stdin, capture_output=True, text=True, timeout=timeout, check=False)


@dataclass
class Pg:
    conn: Conn
    bin_dir: str = ""
    runner: Runner = default_runner

    def bin(self, name: str) -> str:
        return os.path.join(self.bin_dir, name) if self.bin_dir else name

    def env(self, conn: Optional[Conn] = None) -> dict[str, str]:
        base = {k: v for k, v in os.environ.items() if not k.startswith(_DROPPED_PREFIXES)}
        base.update((conn or self.conn).env())
        return base

    def run(self, argv: list[str], *, stdin: Optional[str] = None, timeout: int = QUERY_TIMEOUT_SECONDS,
            conn: Optional[Conn] = None, code: str = "command_failed") -> str:
        try:
            res = self.runner(argv, self.env(conn), stdin, timeout)
        except FileNotFoundError as e:
            raise BackupError("binary_missing", f"{os.path.basename(argv[0])} introuvable") from e
        except subprocess.TimeoutExpired as e:
            raise BackupError("timeout", f"{os.path.basename(argv[0])} : délai dépassé") from e
        if res.returncode != 0:
            secret = (conn or self.conn).password
            raise BackupError(code, clean_error(f"{os.path.basename(argv[0])} : {res.stderr or res.stdout}", (secret,)))
        return res.stdout or ""

    def psql(self, sql: str, variables: Optional[dict[str, str]] = None, *, conn: Optional[Conn] = None,
             code: str = "query_failed") -> str:
        """Requête lue sur l'entrée standard : psql n'interpole les variables (`:'nom'`) que là, jamais avec -c."""
        argv = [self.bin("psql"), "-X", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1"]
        for k, v in (variables or {}).items():
            argv += ["-v", f"{k}={v}"]
        return self.run(argv, stdin=sql, conn=conn, code=code).strip()

    def server_version(self) -> tuple[int, str]:
        out = self.psql("SELECT current_setting('server_version_num') || '|' || current_setting('server_version');",
                        code="db_unreachable")
        num, _, text = out.partition("|")
        return int(num) // 10000, text.split()[0] if text else num

    def client_major(self, name: str = "pg_dump") -> int:
        out = self.run([self.bin(name), "--version"])
        m = re.search(r"\)\s*(\d+)", out) or re.search(r"(\d+)\.", out)
        if not m:
            raise BackupError("binary_version", f"version de {name} illisible")
        return int(m.group(1))

    def check_dump_version(self) -> str:
        server_major, server_text = self.server_version()
        client = self.client_major("pg_dump")
        # pg_dump refuse un serveur plus récent que lui : on s'arrête là, sans rien écrire.
        if client < server_major:
            raise BackupError("pg_dump_too_old", f"pg_dump {client} plus ancien que le serveur {server_text}")
        return server_text

    def dump(self, path: str) -> None:
        self.run([self.bin("pg_dump"), "--format=custom", "--no-password", f"--lock-wait-timeout={LOCK_WAIT_TIMEOUT}",
                  f"--file={path}"], timeout=DUMP_TIMEOUT_SECONDS, code="dump_failed")

    def restore(self, path: str, target: Conn) -> None:
        # --dbname ne porte que le nom : hôte, utilisateur et mot de passe viennent des PG* de la cible.
        self.run([self.bin("pg_restore"), "--no-password", "--no-owner", "--no-privileges", "--exit-on-error",
                  "--single-transaction", f"--dbname={target.dbname}", path],
                 conn=target, timeout=DUMP_TIMEOUT_SECONDS, code="restore_failed")


def file_digest(path: str) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size
