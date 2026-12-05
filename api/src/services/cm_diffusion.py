"""Diffusion par plateforme (Administration → Diffusion, superadmin) : publication programmée active ou non.

Une case par plateforme du registre (services/platforms) dont la publication programmée peut être coupée
(`manual_switch`) ; le podcast n'en a pas : cm publie lui-même dans son flux, toujours à l'heure. Cochée (défaut, sans
ligne en base) : cm publie à l'heure prévue. Décochée : à l'heure prévue, cm n'envoie RIEN à la plateforme ; la cible
passe « à publier à la main » (T_MANUAL, services/cm_jobs.dispatch_target), la personne reçoit la notification
« C'est l'heure pour … » (type `manual_due`, services/cm_push.py) et publie elle-même depuis la fiche (vidéo,
miniature et textes à copier), puis « Publié dans l'app » (POST /targets/{id}/published-by-hand).

Exemple : tant que l'application TikTok de Chapote n'a pas passé l'audit de TikTok, un compte public ne reçoit qu'un
brouillon sans légende ; TikTok est donc décoché.

Vaut pour tous les utilisateurs (réglage de la plateforme, pas d'un compte). Changer la case ne touche pas les
cibles déjà passées « à la main » : elles attendent la personne. Les cibles encore programmées suivent la case au
moment de leur heure. Lecture dans un SAVEPOINT : table absente (migration pas encore jouée) = tout coché.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm_admin import CmPlatformSetting
from src.services import platforms


class UnknownPlatform(KeyError):
    pass


async def _rows(db: AsyncSession) -> dict[str, CmPlatformSetting]:
    try:
        async with db.begin_nested():
            return {r.platform: r for r in (await db.execute(select(CmPlatformSetting))).scalars()}
    except Exception:            # table absente (base pas encore migrée) : la publication programmée s'applique
        return {}


def _switchable(platform: str) -> bool:
    a = platforms.find(platform)
    return a is not None and a.manual_switch


async def manual_platforms(db: AsyncSession) -> set[str]:
    """Plateformes dont la publication programmée est coupée."""
    return {p for p, r in (await _rows(db)).items() if not r.scheduled and _switchable(p)}


async def is_scheduled(db: AsyncSession, platform: str) -> bool:
    return platform not in await manual_platforms(db)


def manual_notice(platform: str) -> str:
    a = platforms.find(platform)
    label = a.label if a is not None else platform
    return (f"Publication programmée coupée pour {label} : publiez la vidéo vous-même (vidéo, miniature et texte "
            "dans la fiche), puis « Publié dans l'app ».")


def iso(d) -> Optional[str]:
    return d.isoformat() + "Z" if d else None


async def overview(db: AsyncSession) -> list[dict]:
    """Les plateformes du registre dont la publication programmée peut être coupée, dans son ordre : publication
    programmée ou non, dernier changement."""
    rows = await _rows(db)
    out = []
    for a in platforms.ALL:
        if not a.manual_switch:
            continue
        r = rows.get(a.name)
        out.append({"platform": a.name, "label": a.label, "scheduled": True if r is None else bool(r.scheduled),
                    "updated_at": iso(r.updated_at) if r else None})
    return out


async def set_scheduled(db: AsyncSession, platform: str, scheduled: bool, by: Optional[int]) -> None:
    """Coche ou décoche la publication programmée d'une plateforme. Pas de commit."""
    if not _switchable(platform):
        raise UnknownPlatform(platform)
    now = utcnow()
    await db.execute(pg_insert(CmPlatformSetting).values(platform=platform, scheduled=scheduled, updated_by=by, updated_at=now)
                     .on_conflict_do_update(index_elements=["platform"],
                                            set_={"scheduled": scheduled, "updated_by": by, "updated_at": now}))
