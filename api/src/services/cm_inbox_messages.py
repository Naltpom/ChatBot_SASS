"""Gardes des messages privés et du commentaire d'appel : compte du périmètre, droits, plateforme, pièce jointe,
texte, permissions du compte, limite de débit.

Elles lèvent les HTTPException des routes de routers/cm_inbox (mêmes codes, mêmes `detail`) et s'appellent dans
l'ordre des routes ; les automatisations s'en servent aussi.
"""
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.services import cm_access
from src.services import cm_inbox as inbox
from src.services import cm_inbox_actions as actions
from src.services import platforms
from src.services.cm_tenant import Tenant

TOO_MANY_MESSAGES = "Beaucoup de messages d'un coup : réessayez dans un moment."
TOO_MANY_REPLIES = "Beaucoup de réponses d'un coup : réessayez dans un moment."


def instagram_only(platform: str) -> None:
    """Messages par id de la personne et commentaire d'appel : 400 `platform_unsupported` hors Instagram."""
    if platform != "instagram":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "platform_unsupported",
                                                          "message": "Instagram seulement."})


def check_attachment(platform: str, attachment: Optional[dict]) -> None:
    """Pièce jointe : Instagram seulement (400 `attachment_unsupported`)."""
    if attachment is not None and platform != "instagram":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "attachment_unsupported",
                                                          "message": "Pièce jointe : Instagram seulement."})


def comment_text(text: str) -> str:
    """Texte d'un commentaire d'appel sans les espaces autour ; vide : 422 `empty_text`."""
    if not text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            {"code": "empty_text", "message": "Écrivez le commentaire."})
    return text.strip()


async def account(db: AsyncSession, tenant: Tenant, account_id: int, platform: str = "instagram"):
    """Compte de `platform` visible par `tenant` ; inconnu, révoqué, d'un autre tiroir ou hors partage : 404."""
    acc = await db.get(platforms.get(platform).model, account_id)
    if acc is None or acc.revoked_at is not None or not cm_access._same_tenant(acc, tenant) \
            or not cm_access.account_allowed(tenant, platform, acc.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    return acc


async def dm_account(db: AsyncSession, tenant: Tenant, account_id: int, platform: str = "instagram"):
    """Compte dont les messages privés sont lisibles : 404 (`account`), puis permission « messages » et mode routine
    d'Instagram (403 `permission_pending`, `dm_check` de la plateforme)."""
    acc = await account(db, tenant, account_id, platform)
    platforms.get(platform).dm_check(acc)
    return acc


async def check_rate(tenant: Tenant, message: str) -> None:
    """Limite de débit des réponses et messages du tiroir : 429 avec `message`."""
    # Lu à l'appel : les tests remplacent actions.reply_limiter.
    if not await actions.reply_limiter.check(tenant.key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, message)


def check_media_comment(acc) -> None:
    """Commentaire d'appel possible sur ce compte Instagram : connecté par l'API (sinon `routine_api`), à jour et avec
    la permission des commentaires (sinon `reconnect_ig` ou `comments_ig`), en 403 `permission_pending`."""
    caps = inbox.capabilities("instagram", acc)
    if caps["source"] != "api":
        raise inbox.pending("routine_api")
    if not caps["reply"]:
        raise inbox.pending("reconnect_ig" if caps.get("reconnect") else "comments_ig")


async def dm_sender(db: AsyncSession, tenant: Tenant, account_id: int, platform: str = "instagram",
                    attachment: Optional[dict] = None):
    """Compte d'un envoi de message privé : droit d'écrire du tiroir (403), compte (`dm_account`), droit d'écrire sur
    le compte (403), pièce jointe (`check_attachment`), limite de débit (429)."""
    cm_access.require(tenant, "edit")
    acc = await dm_account(db, tenant, account_id, platform)
    cm_access.require_account(tenant, platform, acc.id, "edit")
    check_attachment(platform, attachment)
    await check_rate(tenant, TOO_MANY_MESSAGES)
    return acc


async def media_commenter(db: AsyncSession, tenant: Tenant, account_id: int):
    """Compte Instagram d'un commentaire d'appel : droit d'écrire du tiroir (403), compte (404, sans `dm_check`), droit
    d'écrire sur le compte (403), `check_media_comment`, limite de débit (429)."""
    cm_access.require(tenant, "edit")
    acc = await account(db, tenant, account_id, "instagram")
    cm_access.require_account(tenant, "instagram", acc.id, "edit")
    check_media_comment(acc)
    await check_rate(tenant, TOO_MANY_REPLIES)
    return acc
