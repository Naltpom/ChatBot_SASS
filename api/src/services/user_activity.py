"""Dernière activité des comptes, par app et par plateforme : sessions web et app cm (table commune des sessions),
téléphones de l'app Ghost Hands. Tout est lu, rien n'est écrit. « En ligne » se déduit côté client de `last_seen_at`."""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.auth_session import UserSession
from src.models.music import MusicAppDevice
from src.services.auth_sessions import system_name

WINDOW = timedelta(days=90)
WEB_APPS = {"music": "music", "cm": "cm", "cm-mobile": "cm", "chapote": "chapote"}


def _phone(user_agent: str | None) -> str:
    system = system_name(user_agent) or ""
    if system == "Android":
        return "android"
    return "ios" if system in ("iPhone", "iPad") or "CFNetwork" in (user_agent or "") else "mobile"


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

    for uid, app, ua, at in (await db.execute(
            select(UserSession.user_id, UserSession.app, UserSession.user_agent, func.max(UserSession.last_seen_at))
            .where(UserSession.user_id.in_(ids), UserSession.app.in_(WEB_APPS), UserSession.last_seen_at >= since)
            .group_by(UserSession.user_id, UserSession.app, UserSession.user_agent))).all():
        keep(uid, (WEB_APPS[app], _phone(ua) if app == "cm-mobile" else "web"), at)
    for uid, platform, at in (await db.execute(
            select(MusicAppDevice.user_id, MusicAppDevice.platform, func.max(MusicAppDevice.last_used_at))
            .where(MusicAppDevice.user_id.in_(ids), MusicAppDevice.last_used_at >= since)
            .group_by(MusicAppDevice.user_id, MusicAppDevice.platform))).all():
        keep(uid, ("ghosthands", platform or "mobile"), at)
    return {uid: [{"app": a, "platform": p, "last_seen_at": _iso(at)}
                  for (a, p), at in sorted(rows.items(), key=lambda kv: kv[1], reverse=True)]
            for uid, rows in out.items()}
