"""Briques des comptes et du stockage : palier d'abonnés, compte à reconnecter, Drive presque plein."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from src.models.cm import CmAccountStat, CmDriveLink, CmGroupAccount
from src.services import cm_access, platforms
from src.services import cm_bricks as b

STEPS = (100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000)

FILTERS = {
    "platforms": {"type": "array", "items": {"type": "string"}, "x-source": "platforms"},
    "accounts": {"type": "array", "items": {"type": "string"}, "x-source": "accounts"},
    "groups": {"type": "array", "items": {"type": "integer"}, "x-source": "groups"},
}
ACCOUNT_OUTPUTS = {"account.id": "account", "account.platform": "platform", "account.name": "text"}


async def _matches(ctx: b.RunContext, params: dict, platform: str, account_id: int) -> bool:
    if not cm_access.account_allowed(ctx.tenant, platform, account_id):
        return False
    if params.get("platforms") and platform not in params["platforms"]:
        return False
    if params.get("accounts") and f"{platform}:{account_id}" not in params["accounts"]:
        return False
    if params.get("groups"):
        found = await ctx.db.scalar(select(CmGroupAccount.id).where(
            CmGroupAccount.group_id.in_(params["groups"]), CmGroupAccount.platform == platform,
            CmGroupAccount.account_id == account_id).limit(1))
        return found is not None
    return True


def _account_data(adapter, acc) -> dict:
    return {"platform": adapter.name, "account_id": acc.id, "name": adapter.account_name(acc)}


def _reconnectable(adapter) -> bool:
    return adapter.model is not None and hasattr(adapter.model, "needs_reconnect")


async def followers_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    """Paliers franchis entre le relevé précédent d'un compte et celui du jour, mis à jour dans la fenêtre. Sans
    relevé précédent, rien n'est franchi."""
    stats = (await db.execute(select(CmAccountStat).where(
        CmAccountStat.updated_at > since, CmAccountStat.updated_at <= until,
        CmAccountStat.followers.is_not(None)))).scalars().all()
    out = []
    for s in stats:
        adapter = platforms.find(s.platform)
        if adapter is None or adapter.model is None:
            continue
        prev = await db.scalar(select(CmAccountStat.followers).where(
            CmAccountStat.platform == s.platform, CmAccountStat.account_id == s.account_id,
            CmAccountStat.day < s.day, CmAccountStat.followers.is_not(None),
        ).order_by(CmAccountStat.day.desc()).limit(1))
        acc = await db.get(adapter.model, s.account_id)
        if prev is None or acc is None:
            continue
        out += [b.Emitted(
            key="account.followers.threshold", drawer=(acc.organization_id, acc.owner_user_id),
            subject=("account", acc.id), data={**_account_data(adapter, acc), "followers": s.followers, "step": step},
            dedup=f"account:{s.platform}:{acc.id}:followers:{step}") for step in STEPS if prev < step <= s.followers]
    return out


async def reconnect_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    """Comptes passés à reconnecter : une occurrence par dernière mise à jour du compte (un compte à reconnecter
    n'est plus relevé, donc plus modifié, jusqu'à sa reconnexion)."""
    out = []
    for adapter in platforms.ALL:
        if not _reconnectable(adapter):
            continue
        model = adapter.model
        accounts = (await db.execute(select(model).where(
            model.needs_reconnect.is_(True), model.revoked_at.is_(None),
            model.updated_at > since, model.updated_at <= until))).scalars().all()
        out += [b.Emitted(
            key="account.reconnect.needed", drawer=(acc.organization_id, acc.owner_user_id),
            subject=("account", acc.id), data=_account_data(adapter, acc),
            dedup=f"account:{adapter.name}:{acc.id}:reconnect:{acc.updated_at:%Y%m%dT%H%M%S%f}") for acc in accounts]
    return out


async def _followers_matches(ctx, params, event) -> bool:
    d = event.data
    return d["step"] == params["value"] and await _matches(ctx, params, d["platform"], d["account_id"])


async def _account_matches(ctx, params, event) -> bool:
    return await _matches(ctx, params, event.data["platform"], event.data["account_id"])


async def _account_vars(ctx, params, event) -> dict:
    d = event.data
    out = {"account.id": f"{d['platform']}:{d['account_id']}", "account.platform": d["platform"],
           "account.name": d.get("name")}
    if "followers" in d:
        out["account.followers"] = d["followers"]
    return out


async def _drive_vars(ctx, params, event) -> dict:
    link = await ctx.db.get(CmDriveLink, event.subject[1]) if event.subject else None
    return {"drive.id": event.subject[1] if event.subject else None, "drive.name": link.name if link else None,
            "drive.state": event.data.get("state")}


b.trigger(
    "account.followers.threshold", version=1, provider="account",
    label="Palier d'abonnés", label_en="Follower milestone",
    summary="quand un compte dépasse {value} abonnés", summary_en="when an account passes {value} followers",
    params={"type": "object", "required": ["value"], "properties": {
        "value": {"type": "integer", "enum": list(STEPS)}, **FILTERS}},
    outputs={**ACCOUNT_OUTPUTS, "account.followers": "integer"},
    source=b.Poll(every=timedelta(hours=1), fn=followers_events),
    evaluate=_followers_matches, run=_account_vars, history=followers_events,
)

b.trigger(
    "account.reconnect.needed", version=1, provider="account",
    label="Compte à reconnecter", label_en="Account needs reconnecting",
    summary="quand un compte est à reconnecter", summary_en="when an account needs reconnecting",
    params={"type": "object", "properties": dict(FILTERS)},
    outputs=ACCOUNT_OUTPUTS, source=b.Poll(every=timedelta(minutes=15), fn=reconnect_events),
    evaluate=_account_matches, run=_account_vars, history=reconnect_events,
)

b.trigger(
    "storage.drive.almost_full", version=1, provider="storage",
    label="Drive presque plein", label_en="Drive almost full",
    summary="quand un Drive est presque plein", summary_en="when a Drive is almost full",
    params={"type": "object", "properties": {}},
    outputs={"drive.id": "integer", "drive.name": "text", "drive.state": "text"},
    source=b.Outbox(), run=_drive_vars,
)
