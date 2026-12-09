"""Purge des comptes fermés par « Supprimer mon compte » (services/account_deletion.py), ou par la suppression des
comptes non confirmés de la liste d'attente de cm (services/cm_waitlist_purge.py, qui les purge aussitôt et laisse
ici ceux dont la purge a échoué), au ménage horaire (cm_jobs.housekeeping) qui suit la fermeture, retentée chaque
heure jusqu'à DELETION_DAYS jours au plus.

Ordre, pour un compte (`purge_user`), sous un verrou par compte (chaque worker fait le ménage) :
1. Révocations chez les plateformes, jetons déchiffrés en mémoire seulement : Apple (`account_deletion.revoke_apple`),
   TikTok, YouTube (`revoke_remote`), Google Drive : ses liens et ceux qu'elle a reliés dans le tiroir d'un autre,
   ces derniers marqués déconnectés pour que le tiroir reconnecte son Drive ; ses chaînes Twitch de Clip Maker
   (`twitch_service.revoke_remote`, lignes supprimées avec le compte). Une révocation TikTok, YouTube, Drive ou
   Twitch en échec est journalisée et n'arrête rien (comme pour les comptes provisoires) ; Apple, exigé par l'App Store,
   repousse la purge à l'heure suivante jusqu'à APPLE_FORCE_AFTER, puis la purge se fait quand même et l'adresse
   RGPD est prévenue.
2. Comptes réseau de la personne et de ses équipes : tout ce que cm garde sur eux, effacé par
   `cm_account_data.rgpd_erase_account`, qui valide chaque compte à part ; une purge interrompue reprend aux comptes
   qui restent. Ceux qu'elle a connectés dans le tiroir d'un autre appartiennent à ce tiroir : ils restent.
3. Le reste en une transaction (`_delete_rows`), puis la ligne `users` ; les autres tables suivent par clé étrangère
   (CASCADE ou SET NULL). Les commandes music sont ainsi détachées du compte et gardées : ce sont des pièces
   comptables. Le magasin des médias (registre, journal, totaux par jour) perd tout lien avec la personne et ses
   équipes (`cm_media_store.forget_person`) : ses objets, sans publication, sont effacés par le ménage du registre.
   Après le commit : photo de profil et images des bots (UPLOAD_DIR), photos des groupes (volume média).
Rien n'est touché dans le Drive de la personne : les fichiers rangés y sont à elle.

Une équipe dont la personne est propriétaire et qui a d'autres membres (rejoints après la fermeture) bloque la purge
(`PurgeBlocked`) : c'est un échec comme un autre.
Un échec annule la transaction du compte, les autres comptes continuent. À partir de FAILURE_ALERT_AFTER, un e-mail à
l'adresse RGPD par compte et par ALERT_EVERY au plus (users.deletion_alerted_at). Cas normal : aucun e-mail.
"""
from __future__ import annotations

import contextlib
import logging
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from typing import AsyncIterator, Literal, Optional

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.apple_identity import AppleIdentity
from src.models.bot import Bot
from src.models.cm import CmDriveLink, CmErasedData, CmGroup, CmGroupShare, CmPost, CmTransfer
from src.models.cm_chain import CmChainRun
from src.models.cm_events import CmEvent
from src.models.tiktok import TikTokAccount
from src.models.twitch import TwitchAccount
from src.models.user import (
    Invitation,
    Membership,
    Organization,
    User,
    WebAuthnCredential,
)
from src.services import cm_account_data, cm_archive, cm_group_avatars, cm_media_store, platforms
from src.services import cm_service as cm
from src.services import tiktok_service as tt
from src.services import twitch_service as tw
from src.services.account_deletion import DELETION_DAYS, PRIVACY_EMAIL, revoke_apple
from src.services.crypto import decrypt_secret
from src.services.email_service import send_email

logger = logging.getLogger(__name__)

# Assez de marge avant l'échéance de DELETION_DAYS jours pour que la purge forcée ait encore 24 essais.
APPLE_FORCE_AFTER = timedelta(days=DELETION_DAYS - 1)
FAILURE_ALERT_AFTER = timedelta(days=DELETION_DAYS - 2)
ALERT_EVERY = timedelta(hours=24)
BATCH = 50
# Le ménage passe dans la boucle des tâches planifiées : au-delà, les publications attendraient.
PASS_BUDGET_SECONDS = 60.0
LOCK_CLASS = 0x70757267                      # pg_try_advisory_xact_lock(classe, id du compte) : « purg »

Outcome = Literal["purged", "postponed", "gone", "busy"]

# Compte où le passage précédent s'est arrêté faute de temps : le suivant reprend après lui, ainsi les comptes
# repoussés ou en échec en tête de file n'empêchent jamais d'atteindre les autres.
_resume_after = 0


class PurgeBlocked(Exception):
    """La purge ne peut pas se faire sans une personne (motif lisible, sans donnée personnelle)."""


async def _quietly(label: str, user_id: int, coro) -> None:
    try:
        await coro
    except Exception as e:  # noqa: BLE001 — la purge efface les jetons quand même
        logger.warning("Purge du compte %s : révocation %s en échec (%s)", user_id, label, type(e).__name__)


@contextlib.asynccontextmanager
async def _account_lock(db: AsyncSession, user_id: int) -> AsyncIterator[bool]:
    """Verrou sur sa propre connexion : la purge valide plusieurs fois en route, ce qui lâcherait un verrou de
    transaction pris dans `db`."""
    bind = db.bind
    if not isinstance(bind, AsyncEngine) or bind.dialect.name != "postgresql":
        yield True
        return
    async with bind.connect() as conn:
        got = (await conn.execute(text("SELECT pg_try_advisory_xact_lock(:k, :id)"),
                                  {"k": LOCK_CLASS, "id": user_id})).scalar()
        yield bool(got)


async def _owned_orgs(db: AsyncSession, user_id: int) -> list[int]:
    """Équipes dont la personne est propriétaire ; refus si l'une a un autre membre (rejoint après la fermeture)."""
    org_ids = list((await db.execute(select(Organization.id).where(Organization.owner_user_id == user_id))).scalars())
    if org_ids:
        others = (await db.execute(select(func.count()).select_from(Membership).where(
            Membership.organization_id.in_(org_ids), Membership.user_id != user_id))).scalar_one()
        if others:
            raise PurgeBlocked("équipe dont la personne est propriétaire avec d'autres membres")
    return org_ids


def _tenant(model, user_id: int, org_ids: list[int]):
    owner = model.owner_user_id == user_id
    return or_(owner, model.organization_id.in_(org_ids)) if org_ids else owner


def _in_tenant(row, user_id: int, org_ids: list[int]) -> bool:
    return row.owner_user_id == user_id or row.organization_id in org_ids


async def _apple_pending(db: AsyncSession, user_id: int) -> bool:
    return (await db.execute(select(func.count()).select_from(AppleIdentity).where(
        AppleIdentity.user_id == user_id, AppleIdentity.refresh_token.is_not(None)))).scalar_one() > 0


async def _revoke_drive(db: AsyncSession, user_id: int, org_ids: list[int], now: datetime) -> None:
    links = (await db.execute(select(CmDriveLink).where(
        or_(_tenant(CmDriveLink, user_id, org_ids), CmDriveLink.connected_by_user_id == user_id)))).scalars().all()
    seen: set[str] = set()
    for link in links:
        if link.refresh_token_enc and link.refresh_token_enc not in seen:
            seen.add(link.refresh_token_enc)
            await _quietly("Google Drive", user_id, cm_archive.revoke(link))
    elsewhere = {x.refresh_token_enc for x in links if x.refresh_token_enc and not _in_tenant(x, user_id, org_ids)}
    if not elsewhere:
        return
    # Un dossier ajouté ensuite par quelqu'un d'autre (cm_archive.add_folder) porte le même jeton, révoqué lui aussi.
    for link in (await db.execute(select(CmDriveLink).where(CmDriveLink.refresh_token_enc.in_(elsewhere)))).scalars():
        if not _in_tenant(link, user_id, org_ids):
            link.revoked_at, link.refresh_token_enc, link.error = now, "", cm_archive.REVOKED_MESSAGE


async def _revoke_twitch(db: AsyncSession, user_id: int) -> None:
    for acc in (await db.execute(select(TwitchAccount).where(TwitchAccount.owner_user_id == user_id)
                                 .order_by(TwitchAccount.id))).scalars().all():
        await _quietly("Twitch", user_id, tw.revoke_remote(acc))


async def _revoke_tiktok(acc: TikTokAccount, now: datetime) -> None:
    """Sans tt.valid_access_token, qui refuse un compte déconnecté : la fermeture les a tous déconnectés."""
    sandbox = bool(acc.sandbox)
    if not (tt.sandbox_enabled() if sandbox else tt.is_enabled()):
        return
    expires = acc.access_token_expires_at
    if acc.access_token_enc and expires and expires - tt.REFRESH_MARGIN > now:
        token = decrypt_secret(acc.access_token_enc)
    elif acc.refresh_token_enc:
        token = (await tt.refresh_tokens(decrypt_secret(acc.refresh_token_enc), sandbox))["access_token"]
    else:
        return
    await tt.revoke(token, sandbox)


async def _erase_network_accounts(db: AsyncSession, user_id: int, org_ids: list[int], now: datetime) -> None:
    for adapter in platforms.ALL:
        model = adapter.model
        ids = list((await db.execute(select(model.id).where(_tenant(model, user_id, org_ids)))).scalars())
        for acc_id in ids:
            acc = await db.get(model, acc_id)
            remote = _revoke_tiktok(acc, now) if adapter.name == "tiktok" else adapter.revoke_remote(db, acc)
            await _quietly(adapter.name, user_id, remote)
            await cm_account_data.rgpd_erase_account(db, adapter.name, acc, user_id)


async def _delete_rows(db: AsyncSession, user_id: int, email: str, org_ids: list[int]) -> None:
    """Lignes effacées avant la ligne `users`, qui sinon la bloqueraient ou resteraient : clés étrangères sans
    ON DELETE (bots, clés WebAuthn, adhésions, équipes et leurs invitations), journal d'événements (sans clé), copies
    masquées (clé SET NULL), invitations, partages et transferts en attente à son adresse (aucune clé vers le compte),
    publications (leurs fichiers supprimés avec elles), exécutions de Chain Maker (sans clé vers le compte, gardées sans
    leur règle sinon ; leurs étapes suivent par clé étrangère). Magasin des médias anonymisé (identifiants sans clé
    étrangère, qui resteraient sinon)."""
    await db.execute(delete(CmErasedData).where(_tenant(CmErasedData, user_id, org_ids)))
    await db.execute(delete(CmChainRun).where(_tenant(CmChainRun, user_id, org_ids)))
    await db.execute(delete(CmEvent).where(_tenant(CmEvent, user_id, org_ids)))
    for post in (await db.execute(select(CmPost).where(_tenant(CmPost, user_id, org_ids)))).scalars().all():
        cm.remove_media(post)
        await db.delete(post)
    await db.flush()
    await cm_media_store.forget_person(db, user_id, org_ids)
    await db.execute(delete(Bot).where(_tenant(Bot, user_id, org_ids)))
    await db.execute(delete(WebAuthnCredential).where(WebAuthnCredential.user_id == user_id))
    await db.execute(delete(Membership).where(Membership.user_id == user_id))
    address = email.lower()
    await db.execute(delete(Invitation).where(func.lower(Invitation.email) == address))
    await db.execute(delete(CmGroupShare).where(CmGroupShare.status == "pending",
                                                func.lower(CmGroupShare.email) == address))
    await db.execute(delete(CmTransfer).where(CmTransfer.status == "pending", func.lower(CmTransfer.to_email) == address))
    if org_ids:
        await db.execute(delete(Invitation).where(Invitation.organization_id.in_(org_ids)))
        await db.execute(delete(Organization).where(Organization.id.in_(org_ids)))
    await db.execute(delete(User).where(User.id == user_id))


def _local_upload(url: object) -> Optional[Path]:
    local = f"{settings.API_URL}/uploads/"
    if not isinstance(url, str) or not url.startswith(local):
        return None
    return Path(settings.UPLOAD_DIR) / url[len(local):].split("/")[-1]


def _remove_file(path: Optional[Path], what: str) -> None:
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError as e:
        logger.warning("Purge : %s pas supprimée (%s)", what, type(e).__name__)


async def _bot_images_left(db: AsyncSession, urls: set[str]) -> set[str]:
    """Images d'un bot supprimé encore montrées ailleurs : adresse recopiée dans l'apparence d'un autre bot ou
    photo de profil d'un autre compte."""
    if not urls:
        return set()
    bots = await db.execute(select(Bot.design_json["avatarImage"].as_string()).where(
        Bot.design_json["avatarImage"].as_string().in_(urls)))
    avatars = await db.execute(select(User.avatar_url).where(User.avatar_url.in_(urls)))
    return set(bots.scalars()) | set(avatars.scalars())


async def purge_user(db: AsyncSession, user_id: int, now: Optional[datetime] = None) -> Outcome:
    """Purge un compte fermé. « postponed » : accès Apple pas encore révoqué ; « busy » : un autre worker le purge.
    Lève en cas d'échec (rien validé de l'étape en cours)."""
    now = now or utcnow()
    async with _account_lock(db, user_id) as locked:
        if not locked:
            return "busy"
        return await _purge_locked(db, user_id, now)


async def _purge_locked(db: AsyncSession, user_id: int, now: datetime) -> Outcome:
    requested = (await db.execute(select(User.deletion_requested_at).where(User.id == user_id))).scalar_one_or_none()
    if requested is None:
        return "gone"
    await revoke_apple(db, user_id)
    apple_left = await _apple_pending(db, user_id)
    if apple_left and now - requested < APPLE_FORCE_AFTER:
        await db.commit()
        return "postponed"
    org_ids = await _owned_orgs(db, user_id)
    await _revoke_drive(db, user_id, org_ids, now)
    await _revoke_twitch(db, user_id)
    await _erase_network_accounts(db, user_id, org_ids, now)
    user = (await db.execute(select(User).where(User.id == user_id, User.deletion_requested_at.is_not(None))
                             .with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if user is None:
        await db.commit()
        return "gone"
    avatar = _local_upload(user.avatar_url)
    bots = (await db.execute(select(Bot.design_json).where(_tenant(Bot, user_id, org_ids)))).scalars().all()
    bot_images = {d.get("avatarImage") for d in bots if isinstance(d, dict) and _local_upload(d.get("avatarImage"))}
    groups = list((await db.execute(select(CmGroup.id).where(_tenant(CmGroup, user_id, org_ids)))).scalars())
    await _delete_rows(db, user_id, user.email, org_ids)
    await db.commit()
    _remove_file(avatar, "photo de profil")
    for url in bot_images - await _bot_images_left(db, bot_images):
        _remove_file(_local_upload(url), "image de bot")
    await db.commit()
    for group_id in groups:
        cm_group_avatars.remove(group_id)
    logger.info("Purge du compte %s faite", user_id)
    if apple_left and not await _alert(user_id, requested, "accès « Se connecter avec Apple » toujours pas révoqué "
                                                           "chez Apple ; purge faite quand même, jeton effacé avec "
                                                           "le compte"):
        logger.error("Purge du compte %s faite sans révocation Apple et e-mail à l'adresse RGPD pas envoyé : "
                     "à prévenir à la main", user_id)
    return "purged"


async def _alert(user_id: int, requested: datetime, reason: str) -> bool:
    body = (f"Compte fermé : suppression demandée par la personne ou compte jamais confirmé de la liste d'attente "
            f"de cm.\n\nCompte : {user_id}\n"
            f"Demande : {requested.isoformat(timespec='minutes')} UTC\nMotif : {reason}\n\n"
            f"La suppression doit être faite sous {DELETION_DAYS} jours après la demande.")
    return await send_email([PRIVACY_EMAIL], f"Suppression du compte {user_id} : à vérifier", body)


def _log_error(what: str, user_id: int, error: Exception) -> None:
    """Classe et pile d'appels, sans le message : celui d'une erreur SQL cite ses paramètres, dont l'adresse e-mail
    d'un compte supprimé."""
    logger.error("Purge du compte %s : %s (%s)\n%s", user_id, what, type(error).__name__,
                 "".join(traceback.format_tb(error.__traceback__)).rstrip())


async def _on_failure(db: AsyncSession, user_id: int, reason: str, now: datetime) -> None:
    """E-mail de repli, au plus un par ALERT_EVERY : la date est prise par un UPDATE conditionnel avant l'envoi (un
    seul worker la prend), rendue si l'envoi échoue."""
    row = (await db.execute(select(User.deletion_requested_at, User.deletion_alerted_at)
                            .where(User.id == user_id))).first()
    await db.commit()
    if row is None or row[0] is None:
        return
    claimed = await db.execute(update(User).where(
        User.id == user_id, User.deletion_requested_at <= now - FAILURE_ALERT_AFTER,
        or_(User.deletion_alerted_at.is_(None), User.deletion_alerted_at <= now - ALERT_EVERY),
    ).values(deletion_alerted_at=now))
    await db.commit()
    if claimed.rowcount != 1:
        return
    if not await _alert(user_id, row[0], f"purge en échec ({reason})"):
        logger.error("Purge du compte %s : e-mail à l'adresse RGPD pas envoyé, nouvel essai au passage suivant",
                     user_id)
        await db.execute(update(User).where(User.id == user_id, User.deletion_alerted_at == now)
                         .values(deletion_alerted_at=row[1]))
        await db.commit()


async def _purge_one(db: AsyncSession, user_id: int) -> bool:
    now = utcnow()
    try:
        return await purge_user(db, user_id, now) == "purged"
    except PurgeBlocked as e:
        await db.rollback()
        reason = str(e)
        logger.warning("Purge du compte %s bloquée : %s", user_id, reason)
    except Exception as e:  # noqa: BLE001 — repris au ménage suivant, les autres comptes continuent
        await db.rollback()
        reason = type(e).__name__
        _log_error("purge en échec", user_id, e)
    try:
        await _on_failure(db, user_id, reason, now)
    except Exception as e:  # noqa: BLE001 — les autres comptes continuent
        await db.rollback()
        _log_error("alerte de repli en échec", user_id, e)
    return False


async def _due(db: AsyncSession, after: int, upto: Optional[int], batch: int) -> list[int]:
    q = select(User.id).where(User.deletion_requested_at.is_not(None), User.id > after)
    if upto is not None:
        q = q.where(User.id <= upto)
    ids = list((await db.execute(q.order_by(User.id).limit(batch))).scalars())
    await db.commit()
    return ids


async def purge_due(db: AsyncSession, batch: int = BATCH, budget: float = PASS_BUDGET_SECONDS) -> int:
    """Étape du ménage horaire : tous les comptes fermés, par pages d'identifiants, dans la limite de `budget`
    secondes ; le passage suivant reprend où celui-ci s'est arrêté. Rend le nombre purgé."""
    global _resume_after
    deadline = time.monotonic() + budget
    start, done = _resume_after, 0
    for after, upto in ((start, None), (0, start)) if start else ((0, None),):
        while ids := await _due(db, after, upto, batch):
            for user_id in ids:
                if time.monotonic() >= deadline:
                    _resume_after = after
                    return done
                done += await _purge_one(db, user_id)
                after = user_id
    _resume_after = 0
    return done
