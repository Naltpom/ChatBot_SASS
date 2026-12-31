"""Quelles partitions l'app montre et lesquelles y sont ouvertes en entier à tous. Un morceau qui a sa vidéo parcours
(`ride_decor`) est dans l'app et ouvert à tous, même sous droits et même s'il n'est pas en vente sur la boutique."""
from contextvars import ContextVar

from sqlalchemy import ColumnElement, and_, or_

from src.core.config import settings
from src.models.music import MusicSheet

# Sur iPhone, seuls les morceaux du domaine public tant que `GH_IOS_PUBLIC_DOMAIN_ONLY` : c'est ce qui a été déclaré
# à la vérification de l'App Store.
_public_only: ContextVar[bool] = ContextVar("gh_public_only", default=False)


def is_ios_client(user_agent: str) -> bool:
    """Les requêtes natives d'iOS (app, widget) passent par CFNetwork, qui signe « Darwin/<version> »."""
    return "Darwin/" in user_agent


class PublicOnlyOnIos:
    """Middleware ASGI : marque la requête de l'app venue d'un iPhone, lue ensuite par `listed()` et `is_listed()`."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/music/app") and settings.GH_IOS_PUBLIC_DOMAIN_ONLY:
            ua = dict(scope.get("headers") or []).get(b"user-agent", b"").decode("latin-1")
            token = _public_only.set(is_ios_client(ua))
            try:
                return await self.app(scope, receive, send)
            finally:
                _public_only.reset(token)
        return await self.app(scope, receive, send)


def listed() -> ColumnElement[bool]:
    shown = and_(MusicSheet.has_notes.is_(True), or_(MusicSheet.published.is_(True), MusicSheet.ride_decor.is_not(None)))
    return and_(shown, MusicSheet.public_domain.is_(True)) if _public_only.get() else shown


def is_listed(s: MusicSheet) -> bool:
    return bool(s.has_notes and (s.published or s.ride_decor) and (s.public_domain or not _public_only.get()))


def is_free(s: MusicSheet) -> bool:
    return bool(s.public_domain or s.ride_decor)
