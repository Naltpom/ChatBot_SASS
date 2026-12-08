"""Passages notés dans la table `db_backup_runs` de la base copiée, lue par la surveillance de l'API.

Valeurs passées en variables psql (`:'nom'`, citées par psql) : jamais collées dans le texte SQL.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from typing import Optional

from .dump import BackupError, Pg

_NOW = "timezone('utc', now())"


def _warn(action: str, e: BackupError) -> None:
    print(f"db_backup : {action} non noté dans db_backup_runs ({e.code})", file=sys.stderr)


def start(pg: Pg) -> Optional[int]:
    """Ligne `running`. None si la table est injoignable : la copie passe quand même."""
    try:
        out = pg.psql(f"INSERT INTO db_backup_runs (status, started_at) VALUES ('running', {_NOW}) RETURNING id;")
        return int(out.splitlines()[0])
    except (BackupError, ValueError, IndexError) as e:
        _warn("début", e if isinstance(e, BackupError) else BackupError("bad_output"))
        return None


def finish_ok(pg: Pg, run_id: Optional[int], *, key: str, size: int, sha256: str, server_version: str) -> None:
    sql = (f"UPDATE db_backup_runs SET status = 'ok', finished_at = {_NOW}, object_key = :'key', "
           "size_bytes = CAST(:'size' AS bigint), sha256 = :'sha', server_version = :'ver' WHERE id = CAST(:'id' AS int);")
    _write(pg, run_id, sql, {"key": key, "size": str(size), "sha": sha256, "ver": server_version}, "fin")


def finish_failed(pg: Pg, run_id: Optional[int], *, code: str, error: str, key: Optional[str] = None) -> None:
    """Échec noté, ou ligne `failed` créée si le début n'a pas pu l'être (la surveillance doit le voir)."""
    variables = {"code": code[:40], "err": error, "key": key or ""}
    if run_id is None:
        sql = ("INSERT INTO db_backup_runs (status, started_at, finished_at, error_code, error, object_key) "
               f"VALUES ('failed', {_NOW}, {_NOW}, :'code', :'err', NULLIF(:'key', ''));")
        _write(pg, None, sql, variables, "échec")
        return
    sql = (f"UPDATE db_backup_runs SET status = 'failed', finished_at = {_NOW}, error_code = :'code', error = :'err', "
           "object_key = NULLIF(:'key', '') WHERE id = CAST(:'id' AS int);")
    _write(pg, run_id, sql, variables, "échec")


def _write(pg: Pg, run_id: Optional[int], sql: str, variables: dict[str, str], action: str) -> None:
    if run_id is not None:
        variables = {**variables, "id": str(run_id)}
    try:
        pg.psql(sql, variables)
    except BackupError as e:
        _warn(action, e)


def last_ok(pg: Pg) -> Optional[datetime]:
    """Fin de la dernière copie réussie (aware, UTC). None si aucune ou table illisible."""
    try:
        out = pg.psql("SELECT to_char(max(coalesce(finished_at, started_at)), 'YYYY-MM-DD\"T\"HH24:MI:SS') "
                      "FROM db_backup_runs WHERE status = 'ok';")
    except BackupError as e:
        _warn("lecture", e)
        return None
    if not out:
        return None
    return datetime.fromisoformat(out).replace(tzinfo=timezone.utc)
