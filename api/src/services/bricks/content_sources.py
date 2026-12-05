"""Sources de choix `x-source` de Content, servies à toutes les briques : `platforms`, `accounts`, `groups`,
`ref_keys`. Un compte est désigné par « <plateforme>:<id> » (`account_value`)."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select

from src.models.cm import CmGroup
from src.services import cm_access, cm_references, platforms
from src.services import cm_bricks as b
from src.services import cm_service as cm


def account_value(platform: str, account_id: int) -> str:
    return f"{platform}:{account_id}"


def parse_account(value: object) -> Optional[tuple[str, int]]:
    platform, _, account_id = str(value).partition(":")
    return (platform, int(account_id)) if platform and account_id.isdigit() else None


def _platforms(db, tenant) -> list[dict]:
    return [{"value": a.name, "label": a.label} for a in platforms.ALL]


async def _accounts(db, tenant) -> list[dict]:
    return [{"value": account_value(p, acc.id), "label": f"{platforms.get(p).label} · {cm.account_name(p, acc)}"}
            for p, acc in await cm.tenant_accounts(db, tenant)]


async def _groups(db, tenant) -> list[dict]:
    rows = (await db.execute(select(CmGroup).where(tenant.where(CmGroup)).order_by(CmGroup.name))).scalars()
    return [{"value": g.id, "label": g.name} for g in rows if cm_access.group_allowed(tenant, g.id)]


async def _ref_keys(db, tenant) -> list[dict]:
    return [{"value": k.key, "label": k.label}
            for k in await cm_references.drawer_keys(db, cm_references.drawer_of(tenant))]


b.source("platforms", _platforms)
b.source("accounts", _accounts)
b.source("groups", _groups)
b.source("ref_keys", _ref_keys)
