"""Réglages lus dans l'environnement et conversion de DATABASE_URL en paramètres libpq."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Mapping, Optional
from urllib.parse import parse_qs, unquote, urlsplit

LOCK_WAIT_TIMEOUT = "5min"
DUMP_TIMEOUT_SECONDS = 3 * 3600
QUERY_TIMEOUT_SECONDS = 120
ERROR_MAX = 500
# Valeurs de `ssl` d'asyncpg (et de `sslmode` de libpq) reprises telles quelles par libpq.
_SSLMODES = {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}
_SSL_TRUE = {"true", "1", "yes", "on"}
_SSL_FALSE = {"false", "0", "no", "off"}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Conn:
    """Connexion libpq. Le mot de passe ne sort que par `env()` (PGPASSWORD du sous-processus)."""
    host: str
    port: int
    dbname: str
    user: str
    password: str = field(default="", repr=False)
    sslmode: Optional[str] = None

    def env(self) -> dict[str, str]:
        out = {"PGHOST": self.host, "PGPORT": str(self.port), "PGDATABASE": self.dbname, "PGUSER": self.user}
        if self.password:
            out["PGPASSWORD"] = self.password
        if self.sslmode:
            out["PGSSLMODE"] = self.sslmode
        return out

    def with_db(self, dbname: str) -> "Conn":
        return Conn(self.host, self.port, dbname, self.user, self.password, self.sslmode)


def parse_database_url(url: str) -> Conn:
    """`postgresql[+driver]://user:pass@host:port/db?ssl=require` → Conn."""
    if not url:
        raise ConfigError("DATABASE_URL manquante")
    parts = urlsplit(url)
    if parts.scheme.split("+", 1)[0] not in ("postgresql", "postgres"):
        raise ConfigError("DATABASE_URL n'est pas une URL postgresql")
    dbname = unquote(parts.path.lstrip("/"))
    if not parts.hostname or not dbname:
        raise ConfigError("DATABASE_URL sans hôte ou sans base")
    query = {k.lower(): v[-1] for k, v in parse_qs(parts.query).items()}
    return Conn(host=parts.hostname, port=parts.port or 5432, dbname=dbname, user=unquote(parts.username or ""),
                password=unquote(parts.password or ""), sslmode=_sslmode(query))


def _sslmode(query: Mapping[str, str]) -> Optional[str]:
    raw = (query.get("sslmode") or query.get("ssl") or "").strip().lower()
    if not raw:
        return None
    if raw in _SSLMODES:
        return raw
    if raw in _SSL_TRUE:
        return "require"
    if raw in _SSL_FALSE:
        return "disable"
    raise ConfigError("valeur ssl inconnue dans DATABASE_URL")


@dataclass(frozen=True)
class Settings:
    database_url: str
    s3_endpoint: str
    s3_region: str
    s3_bucket: str
    s3_access_key_id: str = field(repr=False)
    s3_secret_access_key: str = field(repr=False)
    backup_time: str = "03:15"
    backup_tz: str = "Europe/Paris"
    prefix: str = "postgres"
    pg_bin_dir: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Settings":
        return cls(
            database_url=env.get("DATABASE_URL", ""),
            s3_endpoint=env.get("S3_ENDPOINT", ""),
            s3_region=env.get("S3_REGION", ""),
            s3_bucket=env.get("S3_BUCKET_BACKUPS", ""),
            s3_access_key_id=env.get("S3_BACKUP_ACCESS_KEY_ID", ""),
            s3_secret_access_key=env.get("S3_BACKUP_SECRET_ACCESS_KEY", ""),
            backup_time=env.get("DB_BACKUP_TIME", "") or "03:15",
            backup_tz=env.get("DB_BACKUP_TZ", "") or "Europe/Paris",
            prefix=(env.get("DB_BACKUP_PREFIX", "") or "postgres").strip("/"),
            pg_bin_dir=env.get("PG_BIN_DIR", ""),
        )

    def missing_storage(self) -> list[str]:
        names = {"S3_ENDPOINT": self.s3_endpoint, "S3_REGION": self.s3_region, "S3_BUCKET_BACKUPS": self.s3_bucket,
                 "S3_BACKUP_ACCESS_KEY_ID": self.s3_access_key_id,
                 "S3_BACKUP_SECRET_ACCESS_KEY": self.s3_secret_access_key}
        return [k for k, v in names.items() if not v]


def clean_error(text: str, secrets: tuple[str, ...] = ()) -> str:
    """Message court sur une ligne, secrets masqués : il part dans la table et dans l'e-mail d'alerte."""
    out = text or ""
    for s in secrets:
        if s:
            out = out.replace(s, "***")
    out = re.sub(r"(postgres(?:ql)?(?:\+\w+)?://[^:/@\s]*:)[^@\s]*@", r"\1***@", out)
    out = " ".join(out.split())
    return out[:ERROR_MAX]
