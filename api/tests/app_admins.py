"""Tests : un « superadmin » d'avant les adhésions par app (docs/COMPTES.md) = admin de chaque app. Depuis la refonte,
être admin de chapote.fr ne donne rien sur cm, music ou emails : les tests qui administrent ces apps donnent
explicitement le rôle admin de l'app (user_apps)."""
from sqlalchemy import select

from src.models.user import UserApp

ALL_APPS = ("chapote", "cm", "music", "emails")


async def make_admin(db, user, apps=ALL_APPS, *, commit: bool = False) -> None:
    for app in apps:
        row = (await db.execute(select(UserApp).where(UserApp.user_id == user.id, UserApp.app == app))).scalar_one_or_none()
        if row is None:
            db.add(UserApp(user_id=user.id, app=app, status="active", role="admin"))
        else:
            row.status, row.role = "active", "admin"
    await db.flush()
    if hasattr(user, "_chapote_apps"):
        try:
            delattr(user, "_chapote_apps")
        except AttributeError:
            pass
    if commit:
        await db.commit()
