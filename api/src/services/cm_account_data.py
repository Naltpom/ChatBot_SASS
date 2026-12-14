"""cm.chapote.fr : vie d'un compte connecté (TikTok, YouTube, Instagram) après sa connexion.

États affichés (`status` dans GET /api/cm/accounts, docs/CM.md « Comptes ») :
  connected            connecté, tout va bien ;
  update_permissions   connecté, mais une permission nouvelle manque (reconnecter pour la donner) ;
  expired              autorisation expirée ou retirée chez la plateforme (reconnecter pour reprendre) ;
  disconnected         déconnecté depuis Chapote : jetons supprimés, le compte RESTE dans la liste et dans ses
                       groupes (reconnecter le reprend tel quel), jusqu'à « Supprimer les données ».

Déconnecter (`on_disconnect`) : seulement les jetons, plus les publications à venir annulées (remises en
programmation par `on_reconnect` si le compte revient dans le même espace). Les chiffres, vidéos relevées et
commentaires restent, masqués, et reviennent à la reconnexion, jusqu'à « Supprimer les données » ou la purge du compte
Chapote ; exceptions imposées par les plateformes : YouTube les efface au ménage horaire (`purges_data_on_disconnect`),
une demande de suppression des données de Meta tout de suite (`erase_collected`).

Supprimer les données (`preview` puis `erase`), propriétaire du compte seulement, compte déconnecté seulement :
  - `posts="future"` : publications pas encore parties (légende, réglages, couverture, vidéo sur le serveur) ;
    `posts="all"` : en plus tout l'historique de ce compte (publiées, échouées, annulées) ;
  - toujours : chiffres, vidéos relevées, commentaires, réglages (mots-clés, assistant), le compte lui-même et les
    fichiers que cm sert pour lui (émission de podcast : flux, épisodes, sons, écoutes) ;
    il quitte ses groupes, et un groupe qui n'a plus aucun compte est supprimé avec ses partages ; les liens suivis
    de music.chapote.fr que ses mots-clés ont déclarés perdent le pseudo de la personne (code et groupe A/B gardés) ;
  - une publication commune à plusieurs comptes ne perd que la part de ce compte ;
  - le Drive n'est JAMAIS touché, sauf case cochée (`drive=True`) : alors les fichiers que Chapote y a rangés
    pour les publications supprimées (vidéo, légende, couverture, infos.json) vont à la corbeille du Drive ;
  - toujours confirmé par un code à 6 chiffres envoyé par e-mail (`send_code` / `check_code`, 10 min, 5 essais,
    usage unique) : l'action est irréversible.
"""
import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import timedelta
from typing import Literal, Optional

from fastapi import HTTPException, status
import jwt
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security import _encode
from src.core.time import utcnow
from src.models.cm import (
    T_CANCELLED,
    T_DRAFT,
    T_EDITABLE,
    T_FINAL,
    T_SCHEDULED,
    CmAccountStat,
    CmComment,
    CmDriveLink,
    CmExportDay,
    CmGroup,
    CmGroupAccount,
    CmGroupShare,
    CmKeywordRule,
    CmKeywordSend,
    CmPost,
    CmTarget,
    CmTransfer,
    CmVideo,
)
from src.services import cm_access
from src.services import cm_events
from src.services import cm_service as cm
from src.services import platforms
from src.services.rate_limit import RateLimiter, SingleUseTokens

logger = logging.getLogger(__name__)

DISCONNECTED = "account_disconnected"   # fail_reason des cibles annulées par une déconnexion
DRAFT_BEFORE_DISCONNECT = "draft_before_disconnect"
STATUSES = ("connected", "update_permissions", "expired", "disconnected")
CODE_SCOPE = "cm_account_erase"
CODE_TTL = timedelta(minutes=10)
CODE_TRIES = 5
code_send_limiter = RateLimiter("rl:cmerasecode:", 5, 3600)
code_try_limiter = RateLimiter("rl:cmerasetry:", CODE_TRIES, int(CODE_TTL.total_seconds()))
code_store = SingleUseTokens("rl:cmerasejti:", int(CODE_TTL.total_seconds()))
DRIVE_KEYS = (("video_id", "Vidéo"), ("caption_id", "Légende"), ("cover_id", "Couverture"), ("infos_id", "infos.json"))


# --------------------------------------------------------------------------
# État d'un compte
# --------------------------------------------------------------------------

account_status = cm.account_status


async def disconnected_accounts(db: AsyncSession, tenant) -> list[tuple[str, object]]:
    """(plateforme, compte) déconnectés du tenant, encore gardés (pas de « Supprimer les données »)."""
    out = []
    allowed = _allowed_disconnected(tenant)
    for a in platforms.ALL:
        platform, model = a.name, a.model
        rows = (await db.execute(select(model).where(tenant.where(model), model.revoked_at.is_not(None))
                                 .order_by(model.revoked_at.desc()))).scalars().all()
        out += [(platform, r) for r in rows if allowed is None or (platform, r.id) in allowed]
    return out


def _allowed_disconnected(tenant) -> Optional[set]:
    """Comptes déconnectés permis (None = tous) : un périmètre combiné (?scope=) les liste à part, son `allowed` ne
    contient que les comptes connectés."""
    if getattr(tenant, "multi", False):
        return tenant.allowed_disconnected
    return getattr(tenant, "allowed", None)


async def get_disconnected(db: AsyncSession, tenant, platform: str, account_id: int):
    adapter = platforms.find(platform)
    acc = await db.get(adapter.model, account_id) if adapter is not None else None
    allowed = _allowed_disconnected(tenant)
    if acc is None or not tenant_has(tenant, acc) or (allowed is not None and (platform, acc.id) not in allowed):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    return acc


def tenant_has(tenant, row) -> bool:
    if getattr(tenant, "multi", False):
        return any(cm_access._same_tenant(row, t) for t in tenant.tenants)
    return cm_access._same_tenant(row, tenant)


# --------------------------------------------------------------------------
# Déconnexion / reconnexion
# --------------------------------------------------------------------------

async def on_disconnect(db: AsyncSession, platform: str, acc) -> int:
    """Publications à venir de ce compte : annulées (motif DISCONNECTED, remises en programmation à la reconnexion) ;
    un brouillon le note dans ses options (DRAFT_BEFORE_DISCONNECT) pour redevenir brouillon."""
    rows = (await db.execute(select(CmTarget).where(
        CmTarget.platform == platform, CmTarget.account_id == acc.id, CmTarget.status.in_(T_EDITABLE)))).scalars().all()
    for t in rows:
        if t.status == T_DRAFT:
            t.options = {**(t.options or {}), DRAFT_BEFORE_DISCONNECT: True}
        t.status, t.fail_reason = T_CANCELLED, DISCONNECTED
    return len(rows)


async def on_reconnect(db: AsyncSession, platform: str, acc) -> int:
    """Compte reconnecté dans son espace : ses publications annulées par la déconnexion, encore à venir, reprennent,
    en brouillon pour celles qui l'étaient."""
    if acc.id is None:
        return 0
    rows = (await db.execute(select(CmTarget).where(
        CmTarget.platform == platform, CmTarget.account_id == acc.id, CmTarget.status == T_CANCELLED,
        CmTarget.fail_reason == DISCONNECTED, CmTarget.scheduled_at > utcnow()))).scalars().all()
    for t in rows:
        options = dict(t.options or {})
        was_draft = options.pop(DRAFT_BEFORE_DISCONNECT, False)
        t.status, t.fail_reason = (T_DRAFT if was_draft else T_SCHEDULED), None
        if was_draft:
            t.options = options
    return len(rows)


async def erase_collected(db: AsyncSession, platform: str, account_ids: list[int]) -> None:
    """Ce que Chapote a relevé chez la plateforme pour ces comptes (chiffres, vidéos, commentaires, jours d'export,
    envois des mots-clés) ; sans commit. Les liens suivis de la boutique déclarés par ces envois perdent le pseudo de la
    personne, comme dans `erase`."""
    if not account_ids:
        return
    from src.models.music import MusicTrackLink
    from src.services.cm_keywords import TRACK_SOURCE
    codes = select(CmKeywordSend.tracking_code).where(CmKeywordSend.platform == platform,
                                                      CmKeywordSend.account_id.in_(account_ids),
                                                      CmKeywordSend.tracking_code.is_not(None))
    await db.execute(update(MusicTrackLink).where(MusicTrackLink.code.in_(codes), MusicTrackLink.source == TRACK_SOURCE)
                     .values(instagram_username=None))
    for model in (CmAccountStat, CmVideo, CmComment, CmExportDay, CmKeywordSend):
        await db.execute(delete(model).where(model.platform == platform, model.account_id.in_(account_ids)))


async def disconnected_elsewhere(db: AsyncSession, platform: str, ext_id: Optional[str], tenant, user,
                                 *, app_id: Optional[str] = None, username: Optional[str] = None):
    """Connexion d'un compte absent de cet espace mais gardé DÉCONNECTÉ ailleurs chez la personne (ses comptes, ceux
    d'un groupe partagé avec elle, ou ceux d'une équipe de l'Espace client chapote.fr dont elle est membre) : il
    retourne chez son propriétaire, avec ses groupes et son planning en attente, plutôt qu'une deuxième ligne seule
    dans ses groupes. Rend (compte, tenant de son espace) si la personne peut l'y reconnecter ; 409
    `account_disconnected_elsewhere` si elle n'en a pas le droit ; None si rien (nouvelle ligne)."""
    from sqlalchemy import or_
    from src.services.cm_tenant import tenant_of as _tenant_of
    adapter = platforms.get(platform)   # KeyError (UnknownPlatform) si inconnue, comme cm.MODELS[platform]
    model = adapter.model
    conds = []
    if ext_id:
        conds.append(getattr(model, adapter.ext_key) == ext_id)
    if adapter.app_user_attr and app_id:          # Instagram : id utilisateur de l'app (rappels Meta)
        conds.append(getattr(model, adapter.app_user_attr) == app_id)
    if adapter.match_by_username and username:    # Instagram : retrouvé par pseudo
        conds.append(func.lower(model.username) == username.lower())
    if not conds:
        return None
    rows = (await db.execute(select(model).where(or_(*conds), model.revoked_at.is_not(None))
                             .order_by(model.revoked_at.desc()))).scalars().all()
    if any(tenant_has(tenant, r) for r in rows):
        return None                           # il est déjà là : la connexion reprend cette ligne
    for row in rows:
        where = await cm_access._space_label(db, row, user)
        if not where:
            continue                          # chez quelqu'un d'autre : rien à dire, nouvelle ligne
        home = await _tenant_of(db, user, row)
        if home is not None:
            try:
                await cm_access.connect_group(db, home, None, explicit_only=True)
                return row, home
            except HTTPException:
                pass
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "code": "account_disconnected_elsewhere", "org_id": cm_access.space_of(row, user.id),
            "platform": platform, "account_id": row.id,
            "message": (f"{adapter.access_label} est déconnecté dans {where} : seul son administrateur peut le "
                        "reconnecter (il retrouvera alors ses groupes et son planning).")})
    return None


# --------------------------------------------------------------------------
# Supprimer les données d'un compte déconnecté
# --------------------------------------------------------------------------

async def _targets(db: AsyncSession, platform: str, acc, posts: str) -> list[CmTarget]:
    """Cibles du compte dans son tiroir actuel : après un déplacement, l'historique resté chez l'ancien propriétaire
    (publications, fichiers de son Drive) n'est pas à la main du nouveau."""
    drawer = (CmPost.owner_user_id == acc.owner_user_id if acc.owner_user_id is not None
              else CmPost.organization_id == acc.organization_id)
    stmt = select(CmTarget).join(CmPost, CmPost.id == CmTarget.post_id).where(
        CmTarget.platform == platform, CmTarget.account_id == acc.id, drawer)
    rows = (await db.execute(stmt.order_by(CmTarget.scheduled_at))).scalars().all()
    if posts == "all":
        return list(rows)
    now = utcnow()
    return [t for t in rows if t.status not in T_FINAL
            or (t.status == T_CANCELLED and t.fail_reason == DISCONNECTED and t.scheduled_at > now)]


async def _plan(db: AsyncSession, platform: str, acc, posts: str):
    """Ce que la suppression toucherait : cibles du compte, publications supprimées en entier (plus aucune autre
    cible), publications gardées pour d'autres comptes, groupes quittés / supprimés."""
    targets = await _targets(db, platform, acc, posts)
    by_post: dict[int, list[CmTarget]] = {}
    for t in targets:
        by_post.setdefault(t.post_id, []).append(t)
    whole, shared = [], []
    for pid, ts in by_post.items():
        post = await db.get(CmPost, pid)
        if post is None:
            continue
        others = (await db.execute(select(func.count()).select_from(CmTarget).where(
            CmTarget.post_id == pid, CmTarget.id.not_in([t.id for t in ts])))).scalar() or 0
        (shared if others else whole).append(post)
    gids = list((await db.execute(select(CmGroupAccount.group_id).where(
        CmGroupAccount.platform == platform, CmGroupAccount.account_id == acc.id))).scalars())
    groups = []
    for g in ((await db.execute(select(CmGroup).where(CmGroup.id.in_(gids)).order_by(CmGroup.name))).scalars().all()
              if gids else []):
        left = (await db.execute(select(func.count()).select_from(CmGroupAccount).where(
            CmGroupAccount.group_id == g.id,
            ~((CmGroupAccount.platform == platform) & (CmGroupAccount.account_id == acc.id))))).scalar() or 0
        groups.append((g, left == 0))
    return targets, whole, shared, groups


def _drive_files(post: CmPost) -> list[dict]:
    """Fichiers rangés PAR CHAPOTE pour cette publication (jamais ceux de quelqu'un d'autre)."""
    a = post.archive or {}
    if a.get("purged_at") and not a.get("infos_id"):
        return []
    out = []
    for key, label in DRIVE_KEYS:
        if not a.get(key) or not a.get(key.replace("_id", "_ours")):
            continue
        if key == "infos_id" and a.get("conte"):
            continue                          # infos.json d'un conte : partagé par toutes ses parties
        out.append({"kind": key[:-3], "label": label, "id": a[key]})
    return out


async def preview(db: AsyncSession, platform: str, acc, posts: str) -> dict:
    targets, whole, shared, groups = await _plan(db, platform, acc, posts)
    future_n = len(await _targets(db, platform, acc, "future"))
    all_n = len(await _targets(db, platform, acc, "all")) if posts == "future" else len(targets)
    stats_n = (await db.execute(select(func.count()).select_from(CmAccountStat).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == acc.id))).scalar() or 0
    drive = []
    for p in whole:
        files = _drive_files(p)
        if files:
            a = p.archive or {}
            drive.append({"post_id": p.id, "title": p.title, "files": [{"kind": f["kind"], "label": f["label"]} for f in files],
                          "folder_url": f"https://drive.google.com/drive/folders/{a['folder_id']}" if a.get("folder_id") else None})
    return {
        "account": {"platform": platform, "id": acc.id, "name": cm.account_name(platform, acc)},
        "posts": posts,
        "counts": {"future": future_n, "all": all_n, "targets": len(targets), "posts_deleted": len(whole),
                   "posts_kept_for_others": len(shared), "stats_days": stats_n},
        "posts_list": [{"id": p.id, "title": p.title} for p in whole][:200],
        "groups": [{"id": g.id, "name": g.name, "deleted": empty} for g, empty in groups],
        "drive": drive,
        "drive_files": sum(len(d["files"]) for d in drive),
        "hosted": await platforms.get(platform).hosted_counts(db, acc),
    }


async def _trash_drive(db: AsyncSession, post: CmPost) -> int:
    from src.services import cm_archive
    from src.services import gdrive_service as gd
    a = dict(post.archive or {})
    files = _drive_files(post)
    if not files:
        return 0
    if a.get("via") == "robot":
        token = await gd.access_token()
    else:
        link = await db.get(CmDriveLink, a.get("link_id")) if a.get("link_id") else None
        if link is None or link.revoked_at is not None:
            links = await cm_archive.links_of(db, post.organization_id, post.owner_user_id)
            link = links[0] if links else None
        if link is None:
            raise HTTPException(status.HTTP_409_CONFLICT, {"code": "drive_unavailable", "message":
                                "Le Google Drive de ces publications n'est plus relié : reliez-le (Stockage) pour "
                                "supprimer ses fichiers, ou décochez la suppression dans le Drive."})
        token = await cm_archive.user_token(link)
    n = 0
    for f in files:
        try:
            await gd.trash(token, f["id"])
            n += 1
        except gd.DriveError as e:
            if e.code != "not_shared":     # déjà supprimé à la main : on continue
                raise
    return n


async def _drop_group(db: AsyncSession, g: CmGroup) -> None:
    """Groupe vidé : supprimé, avec ce qui le cite (partages et liens par clé étrangère ; JSON à la main)."""
    for rule in (await db.execute(select(CmKeywordRule).where(
            CmKeywordRule.organization_id == g.organization_id if g.organization_id
            else CmKeywordRule.owner_user_id == g.owner_user_id))).scalars().all():
        if rule.groups and g.id in rule.groups:
            rule.groups = [x for x in rule.groups if x != g.id]
    for link in (await db.execute(select(CmDriveLink).where(
            CmDriveLink.organization_id == g.organization_id if g.organization_id
            else CmDriveLink.owner_user_id == g.owner_user_id))).scalars():
        asg = dict(link.assign or {})
        if g.id in (asg.get("groups") or []):
            asg["groups"] = [x for x in asg["groups"] if x != g.id]
            link.assign = asg
    from src.services import cm_flags
    await cm_flags.drop_group(db, g)
    await db.execute(delete(CmGroupShare).where(CmGroupShare.group_id == g.id))
    await db.delete(g)


def _iso(dt) -> Optional[str]:
    return dt.isoformat() + "Z" if dt is not None else None


def _snapshot(platform: str, acc, targets: list, whole: list, groups: list, posts: str, drive: bool) -> dict:
    """Ce que Chapote retire de l'interface (ses propres données seulement : jamais chiffres ni commentaires relevés
    chez la plateforme). Gardé masqué la durée légale (CmErasedData)."""
    by_post = {p.id: p for p in whole}
    return {
        "posts_choice": posts, "drive_trashed": drive,
        "account": {"platform": platform, "id": acc.id, "name": cm.account_name(platform, acc),
                    "slug": cm.account_slug(platform, acc),
                    "external_id": getattr(acc, platforms.get(platform).ext_key, None),
                    "organization_id": acc.organization_id, "owner_user_id": acc.owner_user_id,
                    "connected_by_user_id": getattr(acc, "connected_by_user_id", None),
                    "connected_at": _iso(acc.created_at), "disconnected_at": _iso(acc.revoked_at)},
        "posts": [{"id": p.id, "title": p.title, "caption": p.caption, "ref": p.ref, "rights": p.rights,
                   "rights_note": p.rights_note, "file_name": p.file_name, "video_size": p.video_size,
                   "created_at": _iso(p.created_at), "archive": p.archive} for p in whole],
        "targets": [{"id": t.id, "post_id": t.post_id, "whole_post": t.post_id in by_post, "scheduled_at": _iso(t.scheduled_at),
                     "status": t.status, "published_at": _iso(t.published_at), "url": t.url,
                     "external_id": t.external_id, "options": t.options} for t in targets],
        "groups": [{"id": g.id, "name": g.name, "deleted": empty} for g, empty in groups],
    }


async def erase(db: AsyncSession, platform: str, acc, posts: Literal["future", "all"], drive: bool, *,
                by_user_id: Optional[int] = None, keep: bool = True) -> dict:
    """Supprime les données du compte (voir l'en-tête). Le compte doit être déconnecté. Valide (commit).
    `keep` : une copie masquée est gardée la durée légale (CmErasedData) ; False = effacement RGPD (rien gardé)."""
    if acc.revoked_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Déconnectez d'abord ce compte.")
    targets, whole, shared, groups = await _plan(db, platform, acc, posts)
    key = f"{platform}:{acc.id}"
    if keep:
        from src.models.cm import CmErasedData
        snap = _snapshot(platform, acc, targets, whole, groups, posts, drive)
        db.add(CmErasedData(platform=platform, account_id=acc.id, account_name=(snap["account"]["name"] or "")[:200] or None,
                            external_id=(str(snap["account"]["external_id"]) if snap["account"]["external_id"] else None),
                            organization_id=acc.organization_id, owner_user_id=acc.owner_user_id,
                            erased_by_user_id=by_user_id, payload=snap,
                            purge_after=utcnow() + timedelta(days=settings.CM_ERASED_RETENTION_DAYS)))
    trashed = 0
    if drive:
        for p in whole:
            trashed += await _trash_drive(db, p)
    # Publications : la part de ce compte ; une publication sans autre compte part en entier (vidéo, couverture).
    ids = [t.id for t in targets]
    if ids:
        await db.execute(delete(CmTarget).where(CmTarget.id.in_(ids)))
    for p in whole:
        cm.remove_media(p)
        await db.delete(p)
    # Liens suivis de la boutique déclarés par les mots-clés de ce compte (pseudo des personnes) : anonymisés avant que
    # leurs envois (seul lien vers le compte) partent ; le code et son groupe A/B restent pour les statistiques.
    from src.models.music import MusicTrackLink
    from src.services.cm_keywords import TRACK_SOURCE
    codes = select(CmKeywordSend.tracking_code).where(CmKeywordSend.platform == platform, CmKeywordSend.account_id == acc.id,
                                                      CmKeywordSend.tracking_code.is_not(None))
    await db.execute(update(MusicTrackLink).where(MusicTrackLink.code.in_(codes), MusicTrackLink.source == TRACK_SOURCE)
                     .values(instagram_username=None))
    # Ce que Chapote a relevé ou réglé pour ce compte.
    for model in (CmAccountStat, CmVideo, CmComment, CmExportDay, CmKeywordSend):
        await db.execute(delete(model).where(model.platform == platform, model.account_id == acc.id))
    # Valeurs de références posées sur ses médias sans publication cm (celles des publications partent avec elles).
    from src.models.cm import CmRefValue
    await db.execute(delete(CmRefValue).where(CmRefValue.platform == platform, CmRefValue.account_id == acc.id,
                                              CmRefValue.media_id.is_not(None)))
    from src.models.cm_assistant import CmAccountAiPermission
    from src.models.cm_mobile import CmAccountRequest
    from src.services import cm_flags
    await cm_flags.erase_for_account(db, platform, acc)      # réglages de classement ; poses : CASCADE avec les commentaires
    await db.execute(delete(CmAccountAiPermission).where(CmAccountAiPermission.platform == platform,
                                                         CmAccountAiPermission.account_id == acc.id))
    await db.execute(update(CmAccountRequest).where(CmAccountRequest.platform == platform, CmAccountRequest.account_id == acc.id,
                                                    CmAccountRequest.status == "pending")
                     .values(status="cancelled", resolved_at=utcnow()))
    await db.execute(update(CmTransfer).where(CmTransfer.platform == platform, CmTransfer.account_id == acc.id,
                                              CmTransfer.status == "pending").values(status="cancelled", resolved_at=utcnow()))
    for rule in (await db.execute(select(CmKeywordRule).where(
            CmKeywordRule.organization_id == acc.organization_id if acc.organization_id
            else CmKeywordRule.owner_user_id == acc.owner_user_id))).scalars().all():
        if rule.accounts and key in rule.accounts:
            rule.accounts = [x for x in rule.accounts if x != key]
    for link in (await db.execute(select(CmDriveLink).where(
            CmDriveLink.organization_id == acc.organization_id if acc.organization_id
            else CmDriveLink.owner_user_id == acc.owner_user_id))).scalars():
        asg = dict(link.assign or {})
        accs = asg.get("accounts") or []
        keep = [x for x in accs if not (isinstance(x, (list, tuple)) and len(x) == 2 and x[0] == platform and x[1] == acc.id)]
        if len(keep) != len(accs):
            asg["accounts"] = keep
            link.assign = asg
    # Groupes : le compte en sort ; un groupe vide est supprimé.
    await db.execute(delete(CmGroupAccount).where(CmGroupAccount.platform == platform, CmGroupAccount.account_id == acc.id))
    dropped = []
    for g, empty in groups:
        if empty:
            dropped.append(g.name)
            await _drop_group(db, g)
    from src.services import cm_assistant
    await cm_assistant.erase_for_account(db, acc)
    await cm_events.erase_for_account(db, platform, acc.id)
    name = cm.account_name(platform, acc)
    adapter, acc_id = platforms.get(platform), acc.id
    hosted = await adapter.hosted_files(db, acc)
    await db.delete(acc)                      # historique TikTok / YouTube du module : supprimé avec (clé étrangère)
    await db.commit()
    adapter.remove_hosted(acc_id, hosted)
    logger.info("cm : données du compte %s supprimées (%s cibles, %s publications, %s fichiers Drive, %s groupes)",
                key, len(ids), len(whole), trashed, len(dropped))
    return {"ok": True, "account": name, "kept_days": settings.CM_ERASED_RETENTION_DAYS if keep else 0,
            "targets_deleted": len(ids), "posts_deleted": len(whole),
            "posts_kept_for_others": len(shared), "groups_left": len(groups), "groups_deleted": dropped,
            "drive_files_trashed": trashed}


# --------------------------------------------------------------------------
# Vérification par e-mail (suppression dans le Drive)
# --------------------------------------------------------------------------

def _digest(code: str, jti: str) -> str:
    return hmac.new(settings.JWT_SECRET_KEY.encode(), f"{jti}:{code}".encode(), hashlib.sha256).hexdigest()


async def send_code(db: AsyncSession, user, platform: str, acc) -> dict:
    """Code à 6 chiffres envoyé à l'adresse du compte Chapote ; rend un ticket signé (10 min) à renvoyer avec."""
    if not await code_send_limiter.check(f"u:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de codes demandés : réessayez dans une heure.")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    jti = uuid.uuid4().hex
    ticket = _encode({"sub": str(user.id), "scope": CODE_SCOPE, "p": platform, "a": acc.id, "jti": jti,
                      "h": _digest(code, jti)}, CODE_TTL)
    from src.services.email_service import email_languages, send_account_email
    name = cm.account_name(platform, acc) or platforms.get(platform).account_label
    en = (await email_languages(db, [user.email])).get((user.email or "").lower()) == "en"
    if en:
        subject = f"Your code to delete data: {code}"
        text = (f"Hello,\n\nYou asked to permanently delete the data of {name} on Chapote."
                f"\n\nYour code: {code}\n\nIt is valid for 10 minutes. If you did not ask for this, ignore this "
                "email and change your password.")
    else:
        subject = f"Votre code pour supprimer des données : {code}"
        text = (f"Bonjour,\n\nVous avez demandé à supprimer définitivement les données de {name} sur Chapote."
                f"\n\nVotre code : {code}\n\nIl est valable 10 minutes. Si ce n'est pas vous, "
                "ignorez cet e-mail et changez votre mot de passe.")
    send_account_email([user.email], subject, text, error_label="cm : code de suppression des données",
                       kind="cm_alert", lang="en" if en else None)
    return {"ticket": ticket, "email": _mask(user.email), "expires_in": int(CODE_TTL.total_seconds())}


def _mask(email: str) -> str:
    local, _, domain = (email or "").partition("@")
    return f"{local[:2]}{'•' * max(1, len(local) - 2)}@{domain}" if domain else email


async def check_code(user, platform: str, acc, ticket: Optional[str], code: Optional[str]) -> None:
    bad = HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "verification_failed",
                                                      "message": "Code incorrect ou expiré : demandez-en un nouveau."})
    if not ticket or not code:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "verification_required", "message":
                            "Vérification nécessaire : saisissez le code reçu par e-mail."})
    try:
        c = jwt.decode(ticket, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise bad
    if c.get("scope") != CODE_SCOPE or c.get("sub") != str(user.id) or c.get("p") != platform \
            or c.get("a") != acc.id or not c.get("jti"):
        raise bad
    if not await code_try_limiter.check(c["jti"]):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, {"code": "verification_failed",
                            "message": "Trop d'essais : demandez un nouveau code."})
    if not hmac.compare_digest(_digest(code.strip(), c["jti"]), c.get("h") or ""):
        raise bad
    if not await code_store.claim(c["jti"]):
        raise bad


# --------------------------------------------------------------------------
# Durée légale et demandes RGPD (rgpd@chapote.fr)
# --------------------------------------------------------------------------

async def purge_expired(db: AsyncSession) -> int:
    """Ménage horaire : copies masquées arrivées au bout de la durée légale."""
    from src.models.cm import CmErasedData
    n = (await db.execute(delete(CmErasedData).where(CmErasedData.purge_after <= utcnow()))).rowcount or 0
    await db.commit()
    return n


async def rgpd_erase_account(db: AsyncSession, platform: str, acc, by_user_id: int) -> dict:
    """Demande RGPD : tout ce que Chapote garde sur ce compte est effacé TOUT DE SUITE (compte, publications et
    historique, chiffres, réglages, copies masquées). Hors de Chapote, seul ce que la plateforme a reçu de cm et pas
    encore publié est retiré (vidéo YouTube envoyée à l'avance) ; ni le Drive ni le compte chez la plateforme ne sont
    touchés (pas de révocation chez elle : seulement nos jetons effacés)."""
    from src.models.cm import CmErasedData
    if acc.revoked_at is None:
        # Après l'effacement des jetons, cm ne pourrait plus retirer une vidéo envoyée à l'avance : elle sortirait.
        await platforms.get(platform).before_disconnect(db, acc)
        _clear_tokens(platform, acc)
        acc.revoked_at = utcnow()
        acc.needs_reconnect = False
        await on_disconnect(db, platform, acc)
    ext = getattr(acc, platforms.get(platform).ext_key, None)
    out = await erase(db, platform, acc, "all", False, by_user_id=by_user_id, keep=False)
    conds = [(CmErasedData.platform == platform) & (CmErasedData.account_id == acc.id)]
    if ext:
        conds.append((CmErasedData.platform == platform) & (CmErasedData.external_id == str(ext)))
    from sqlalchemy import or_
    out["archives_deleted"] = (await db.execute(delete(CmErasedData).where(or_(*conds)))).rowcount or 0
    await db.commit()
    return out


async def rgpd_erase_archive(db: AsyncSession, row) -> dict:
    """Copie masquée effacée, et l'historique laissé en place pour ce compte s'il n'existe plus (« Supprimer les
    données » avec « seulement les publications à venir »)."""
    platform, account_id = row.platform, row.account_id
    gone = await db.get(platforms.get(platform).model, account_id) is None
    targets = posts = 0
    if gone:
        rows = (await db.execute(select(CmTarget).where(CmTarget.platform == platform,
                                                        CmTarget.account_id == account_id))).scalars().all()
        pids = {t.post_id for t in rows}
        targets = len(rows)
        if rows:
            await db.execute(delete(CmTarget).where(CmTarget.id.in_([t.id for t in rows])))
        for pid in pids:
            left = (await db.execute(select(func.count()).select_from(CmTarget).where(CmTarget.post_id == pid))).scalar() or 0
            post = await db.get(CmPost, pid)
            if post is not None and not left:
                cm.remove_media(post)
                await db.delete(post)
                posts += 1
    await db.delete(row)
    await db.commit()
    return {"ok": True, "targets_deleted": targets, "posts_deleted": posts}


def _clear_tokens(platform: str, acc) -> None:
    platforms.get(platform).clear_tokens(acc)
