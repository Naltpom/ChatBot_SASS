"""Sources de choix `x-source` de Content, servies à toutes les briques : `platforms`, `accounts`, `groups`,
`ref_keys`. Un compte est désigné par « <plateforme>:<id> » (`account_value`). Aussi les filtres communs des
déclencheurs (`FILTERS`, `matches`) et les paramètres de paliers (`count_param`)."""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select

from src.models.cm import CmGroup, CmGroupAccount
from src.cm import platforms
from src.cm.core import access as cm_access
from src.cm.apps.community.references import service as cm_references
from src.services import cm_bricks as b
from src.services import cm_service as cm

FILTERS = {
    "platforms": {"type": "array", "items": {"type": "string"}, "x-source": "platforms",
                  "title": "Plateformes", "title_en": "Platforms"},
    "accounts": {"type": "array", "items": {"type": "string"}, "x-source": "accounts",
                 "title": "Comptes", "title_en": "Accounts"},
    "groups": {"type": "array", "items": {"type": "integer"}, "x-source": "groups",
               "title": "Groupes", "title_en": "Groups"},
}


def _count(n: int, en: bool) -> str:
    text = f"{n:,}"
    return text if en else text.replace(",", "\u202f")


def count_param(values: tuple[int, ...], title: str, title_en: str) -> dict:
    """Paramètre enum de paliers, chaque palier écrit avec le séparateur de milliers de la langue."""
    return {"type": "integer", "enum": list(values), "title": title, "title_en": title_en,
            "x-labels": [_count(n, False) for n in values], "x-labels_en": [_count(n, True) for n in values]}


def account_value(platform: str, account_id: int) -> str:
    return f"{platform}:{account_id}"


def parse_account(value: object) -> Optional[tuple[str, int]]:
    platform, _, account_id = str(value).partition(":")
    return (platform, int(account_id)) if platform and account_id.isdigit() else None


async def groups_of(ctx: b.RunContext, platform: str, account_id: int) -> list[int]:
    """Groupes du tiroir, visibles par la personne, qui contiennent le compte."""
    ids = (await ctx.db.execute(
        select(CmGroupAccount.group_id).join(CmGroup, CmGroup.id == CmGroupAccount.group_id)
        .where(CmGroupAccount.platform == platform, CmGroupAccount.account_id == account_id,
               ctx.tenant.where(CmGroup))
        .order_by(CmGroupAccount.group_id))).scalars()
    return [g for g in ids if cm_access.group_allowed(ctx.tenant, g)]


async def matches(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    """Événement du tiroir, sur un compte visible, retenu par les filtres `FILTERS` (`data.platform`,
    `data.account_id`)."""
    platform, account_id = event.data.get("platform"), event.data.get("account_id")
    if not b.in_drawer(ctx.tenant, event) or not cm_access.account_allowed(ctx.tenant, platform, account_id):
        return False
    if params.get("platforms") and platform not in params["platforms"]:
        return False
    if params.get("accounts") and account_value(platform, account_id) not in params["accounts"]:
        return False
    return not params.get("groups") or bool(set(params["groups"]) & set(await groups_of(ctx, platform, account_id)))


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
