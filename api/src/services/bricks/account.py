"""Briques des comptes et du stockage : palier d'abonnés, compte à reconnecter, Drive presque plein."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from src.models.cm import CmAccountStat, CmDriveLink
from src.services import platforms
from src.services import cm_bricks as b
from src.services.bricks.content_sources import FILTERS, account_value, count_param, matches

STEPS = (100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000)

ACCOUNT_OUTPUTS = {"account.account": "account", "account.platform": "platform", "account.name": "text"}


def _account_data(adapter, acc) -> dict:
    return {"platform": adapter.name, "account_id": acc.id, "name": adapter.account_name(acc)}


def _reconnectable(adapter) -> bool:
    return adapter.model is not None and hasattr(adapter.model, "needs_reconnect")


def _subject(adapter, acc) -> tuple[str, int]:
    return f"{adapter.name}_account", acc.id


async def followers_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    """Paliers franchis par un relevé du jour, mis à jour dans la fenêtre, au-dessus du plus haut chiffre des jours
    précédents. Sans relevé précédent, rien n'est franchi."""
    past = aliased(CmAccountStat)
    best = select(func.max(past.followers)).where(
        past.platform == CmAccountStat.platform, past.account_id == CmAccountStat.account_id,
        past.day < CmAccountStat.day).scalar_subquery()
    rows = (await db.execute(select(CmAccountStat, best.label("best")).where(
        CmAccountStat.updated_at > since, CmAccountStat.updated_at <= until,
        CmAccountStat.followers.is_not(None)))).all()
    accounts: dict[tuple[str, int], object] = {}
    for name in {s.platform for s, _ in rows}:
        adapter = platforms.find(name)
        if adapter is None or adapter.model is None:
            continue
        ids = [s.account_id for s, _ in rows if s.platform == name]
        found = (await db.execute(select(adapter.model).where(adapter.model.id.in_(ids)))).scalars()
        accounts.update({(name, acc.id): acc for acc in found})
    out = []
    for s, prev in rows:
        acc = accounts.get((s.platform, s.account_id))
        if prev is None or acc is None:
            continue
        adapter = platforms.find(s.platform)
        out += [b.Emitted(
            key="account.followers.threshold", drawer=(acc.organization_id, acc.owner_user_id),
            subject=_subject(adapter, acc),
            data={**_account_data(adapter, acc), "followers": s.followers, "step": step},
            dedup=f"account:{s.platform}:{acc.id}:followers:{step}") for step in STEPS if prev < step <= s.followers]
    return out


async def reconnect_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    """Comptes à reconnecter modifiés dans la fenêtre : une occurrence par compte et par jour au plus, comme la
    notification de cm_push."""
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
            subject=_subject(adapter, acc), data=_account_data(adapter, acc),
            dedup=f"account:{adapter.name}:{acc.id}:reconnect:{acc.updated_at:%Y%m%d}") for acc in accounts]
    return out


async def _followers_matches(ctx, params, event) -> bool:
    return await matches(ctx, params, event) and event.data["step"] == params["value"]


async def _account_vars(ctx, params, event) -> dict:
    d = event.data
    out = {"account.account": account_value(d["platform"], d["account_id"]), "account.platform": d["platform"],
           "account.name": d.get("name")}
    if "followers" in d:
        out["account.followers"] = d["followers"]
    return out


async def _drive_matches(ctx, params, event) -> bool:
    return b.in_drawer(ctx.tenant, event)


async def _drive_vars(ctx, params, event) -> dict:
    drive_id = event.subject[1] if event.subject else None
    link = await ctx.db.scalar(select(CmDriveLink).where(CmDriveLink.id == drive_id, ctx.tenant.where(CmDriveLink))) \
        if drive_id is not None else None
    return {"drive.id": drive_id, "drive.name": link.name if link else None, "drive.state": event.data.get("state")}


b.trigger(
    "account.followers.threshold", version=1, provider="account",
    label="Palier d'abonnés", label_en="Follower milestone",
    summary="quand un compte dépasse {value} abonnés", summary_en="when an account passes {value} followers",
    params={"type": "object", "required": ["value"], "properties": {
        "value": count_param(STEPS, "Palier d'abonnés", "Follower milestone"), **FILTERS}},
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
    evaluate=matches, run=_account_vars, history=reconnect_events,
)

b.trigger(
    "storage.drive.almost_full", version=1, provider="storage",
    label="Drive presque plein", label_en="Drive almost full",
    summary="quand un Drive est presque plein", summary_en="when a Drive is almost full",
    params={"type": "object", "properties": {}},
    outputs={"drive.id": "integer", "drive.name": "text", "drive.state": "text"},
    source=b.Outbox(), evaluate=_drive_matches, run=_drive_vars,
)
