"""Chain Maker, secrets du tiroir : valeurs chiffrées (`crypto.encrypt_secret`) désignées par leur nom dans les étapes
(`webhook.url.call`). La valeur n'est jamais rendue par l'API ni écrite au journal ; seule `value` la déchiffre, pour
l'exécution. Contrat : docs/CM_CHAIN_HOOKS.md, « Secrets du tiroir »."""
from __future__ import annotations

import re
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from src.core.time import utcnow
from src.models.cm_chain import CmChainSecret
from src.services import crypto
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain.vars import invalid, iso

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
VALUE_MIN = 8
VALUE_MAX = 4096
SECRETS_MAX = 50
# pg_advisory_xact_lock(classe, id du tiroir) : ajouts d'un tiroir un à la fois (« cSec », organisation ou personne).
_LOCK_ORG, _LOCK_OWNER = 0x63536563, 0x63536564
NAME_MESSAGE = "Nom : une lettre minuscule puis lettres minuscules, chiffres ou _, 40 caractères au plus."
VALUE_MESSAGE = f"Valeur obligatoire : caractères ASCII imprimables, de {VALUE_MIN} à {VALUE_MAX}."


def secret_not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, {"code": "secret_not_found", "message": "Secret introuvable."})


def _name(name: Any) -> str:
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise invalid("secret_name", NAME_MESSAGE, "name")
    return name


def _value(value: Any) -> str:
    """Valeur gardée sans les blancs des bords. ASCII imprimable seulement : elle peut partir dans un en-tête HTTP
    (`Authorization: Bearer …`)."""
    clean = value.strip() if isinstance(value, str) else ""
    if not VALUE_MIN <= len(clean) <= VALUE_MAX or not (clean.isascii() and clean.isprintable()):
        raise invalid("secret_value", VALUE_MESSAGE, "value")
    return clean


async def _row(db, tenant, name: str) -> Optional[CmChainSecret]:
    return (await db.execute(select(CmChainSecret).where(tenant.where(CmChainSecret), CmChainSecret.name == name))
            ).scalar_one_or_none()


async def list_names(db, tenant) -> list[CmChainSecret]:
    return list((await db.execute(select(CmChainSecret).where(tenant.where(CmChainSecret))
                                  .order_by(CmChainSecret.name))).scalars())


async def put(db, tenant, name: Any, value: Any) -> CmChainSecret:
    """Ajoute le secret `name` du tiroir, ou remplace sa valeur ; SECRETS_MAX par tiroir (422 `secrets_max`), comptés
    sous le verrou du tiroir."""
    cm_chain.writable(tenant)
    name, encrypted = _name(name), crypto.encrypt_secret(_value(value))
    lock = (_LOCK_ORG, tenant.org_id) if tenant.org_id else (_LOCK_OWNER, tenant.owner_user_id)
    for _ in range(2):
        await db.execute(text("SELECT pg_advisory_xact_lock(:k, :id)"), {"k": lock[0], "id": lock[1]})
        row = await _row(db, tenant, name)
        if row is not None:
            row.value_enc, row.updated_at = encrypted, utcnow()
            await db.commit()
            return row
        count = await db.scalar(select(func.count()).select_from(CmChainSecret).where(tenant.where(CmChainSecret)))
        if count >= SECRETS_MAX:
            raise invalid("secrets_max", f"{SECRETS_MAX} secrets au plus.", "name")
        row = CmChainSecret(organization_id=tenant.org_id,
                            owner_user_id=None if tenant.org_id else tenant.owner_user_id,
                            name=name, value_enc=encrypted, updated_at=utcnow())
        db.add(row)
        try:
            await db.commit()
            return row
        except IntegrityError:
            # Même nom ajouté en même temps par une autre requête : la sienne est remplacée.
            await db.rollback()
    raise HTTPException(status.HTTP_409_CONFLICT, {"code": "secret_conflict", "message": "Réessayez."})


async def delete(db, tenant, name: Any) -> None:
    cm_chain.writable(tenant)
    row = await _row(db, tenant, _name(name))
    if row is None:
        raise secret_not_found()
    await db.delete(row)
    await db.commit()


async def value(db, tenant, name: Any) -> Optional[str]:
    """Valeur en clair du secret `name` du tiroir ; None s'il n'existe pas ou s'il est indéchiffrable."""
    if not isinstance(name, str) or not NAME_RE.match(name):
        return None
    row = await _row(db, tenant, name)
    return crypto.decrypt_secret(row.value_enc) if row is not None else None


async def choices(db, tenant) -> list[dict]:
    """Source `chain.secrets` : noms des secrets du tiroir."""
    return [{"value": row.name, "label": row.name} for row in await list_names(db, tenant)]


def secret_out(row: CmChainSecret) -> dict:
    return {"name": row.name, "updated_at": iso(row.updated_at)}
