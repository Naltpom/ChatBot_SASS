from __future__ import annotations

from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm_admin import CmNotifLevel
from src.services import cm_notif_catalog as catalog


async def load_levels(db) -> dict[str, str]:
    """Chargeur du catalogue : {type: niveau} des réglages de l'admin."""
    if db is None:
        return {}
    async with db.begin_nested():
        rows = (await db.execute(select(CmNotifLevel.key, CmNotifLevel.level))).all()
    return {k: v for k, v in rows}


catalog.set_level_loader(load_levels)


def _check(key: str, level: Optional[str] = None) -> catalog.NotifType:
    t = catalog.TYPES.get(key)
    if t is None:
        raise KeyError(key)
    if level is not None and level not in catalog.LEVELS:
        raise ValueError(level)
    return t


async def overview(db: AsyncSession, lang: Optional[str]) -> dict:
    """Les types dans l'ordre du catalogue, avec leur niveau par défaut, le niveau en vigueur et ce qu'il donne."""
    overrides = await load_levels(db)
    effective = await catalog.levels(db)
    cats = {c: catalog.CATEGORY_LABEL[c][1 if lang == "en" else 0] for c in catalog.CATEGORIES}
    types = []
    for item in catalog.catalog_out(lang, effective):
        t = catalog.TYPES[item["key"]]
        types.append({**item, "category_label": cats[t.category], "default_level": t.level,
                      "overridden": item["key"] in overrides and overrides[item["key"]] != t.level})
    levels = [{"key": k, "label": catalog.LEVEL_LABEL[k][1 if lang == "en" else 0]} for k in catalog.LEVELS]
    return {"types": types, "levels": levels}


async def set_level(db: AsyncSession, key: str, level: str, by: Optional[int]) -> None:
    """Niveau choisi pour un type ; le niveau du catalogue efface la ligne (retour au défaut). Pas de commit."""
    t = _check(key, level)
    if level == t.level:
        await reset(db, key)
        return
    now = utcnow()
    await db.execute(pg_insert(CmNotifLevel).values(key=key, level=level, updated_by=by, updated_at=now)
                     .on_conflict_do_update(index_elements=["key"], set_={"level": level, "updated_by": by, "updated_at": now}))


async def reset(db: AsyncSession, key: str) -> None:
    _check(key)
    await db.execute(delete(CmNotifLevel).where(CmNotifLevel.key == key))
