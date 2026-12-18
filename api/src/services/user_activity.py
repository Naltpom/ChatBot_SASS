"""Dernière activité des comptes, par app et par plateforme : sessions web (table commune des sessions), téléphones
de l'app cm et de l'app Ghost Hands. Tout est lu, rien n'est écrit. « En ligne » se déduit côté client de `last_seen_at`."""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.auth_session import UserSession
from src.models.cm_mobile import CmMobileDevice
from src.models.music import MusicAppDevice

WINDOW = timedelta(days=90)
WEB_APPS = {"music": "music", "cm": "cm", "chapote": "chapote"}


def _iso(d) -> str:
    return d.isoformat() + "Z"


async def activity(db: AsyncSession, ids: list[int]) -> dict[int, list[dict]]:
    """Par compte, une entrée par (app, plateforme), la plus récente d'abord."""
    out: dict[int, dict[tuple[str, str], object]] = {i: {} for i in ids}
    if not ids:
        return {}
    since = utcnow() - WINDOW

    def keep(uid: int, key: tuple[str, str], at) -> None:
        if at is not None and (key not in out[uid] or out[uid][key] < at):
            out[uid][key] = at

    for uid, app, at in (await db.execute(
            select(UserSession.user_id, UserSession.app, func.max(UserSession.last_seen_at))
            .where(UserSession.user_id.in_(ids), UserSession.app.in_(WEB_APPS), UserSession.last_seen_at >= since)
            .group_by(UserSession.user_id, UserSession.app))).all():
        keep(uid, (WEB_APPS[app], "web"), at)
    # L'app cm s'authentifie avec le jeton du téléphone : son activité se lit sur le téléphone, pas sur la session.
    for uid, platform, at in (await db.execute(
            select(CmMobileDevice.user_id, CmMobileDevice.platform, func.max(CmMobileDevice.last_used_at))
            .where(CmMobileDevice.user_id.in_(ids), CmMobileDevice.last_used_at >= since)
            .group_by(CmMobileDevice.user_id, CmMobileDevice.platform))).all():
        keep(uid, ("cm", platform or "mobile"), at)
    for uid, platform, at in (await db.execute(
            select(MusicAppDevice.user_id, MusicAppDevice.platform, func.max(MusicAppDevice.last_used_at))
            .where(MusicAppDevice.user_id.in_(ids), MusicAppDevice.last_used_at >= since)
            .group_by(MusicAppDevice.user_id, MusicAppDevice.platform))).all():
        keep(uid, ("ghosthands", platform or "mobile"), at)
    return {uid: [{"app": a, "platform": p, "last_seen_at": _iso(at)}
                  for (a, p), at in sorted(rows.items(), key=lambda kv: kv[1], reverse=True)]
            for uid, rows in out.items()}
