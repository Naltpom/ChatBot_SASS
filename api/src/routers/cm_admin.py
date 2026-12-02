"""Administration de la plateforme Chapote CM (cm.chapote.fr/admin), réservée aux superadmins.

Toutes les routes passent par `require_superadmin` : en production, second facteur obligatoire, et une session
ouverte par un appareil de confiance seul répond 403 `twofa_session_required` (le site lance alors la
re-vérification POST /api/auth/2fa/step-up puis réessaie).

- `GET /api/cm/admin` : le tableau de bord (un état par rubrique).
- Diffusion (services/cm_diffusion.py) : `GET /api/cm/admin/diffusion` ; `PUT /api/cm/admin/diffusion/{platform}
  {scheduled}` (publication programmée active ou non pour cette plateforme, tous les utilisateurs). Rend la liste.
- Niveaux des notifications (services/cm_admin_levels.py) :
  `GET /api/cm/admin/notifications` ; `PUT /api/cm/admin/notifications/{key} {level}` ;
  `DELETE /api/cm/admin/notifications/{key}` (retour au niveau du catalogue). Rendent la liste à jour.
- Textes légaux (services/cm_legal.py) : `GET /api/cm/admin/legal` ; `PUT /api/cm/admin/legal/{kind}/draft`
  (crée ou modifie le brouillon) ; `DELETE /api/cm/admin/legal/{kind}/draft` ;
  `POST /api/cm/admin/legal/{kind}/publish`. Rendent la liste à jour.
- « Quoi de neuf » (services/cm_changelog.py) : `GET /api/cm/admin/changelog[?q=]` ; `POST` ;
  `PATCH /api/cm/admin/changelog/{id}` ; `DELETE /api/cm/admin/changelog/{id}`.
- User stories (services/cm_user_stories.py) : `GET /api/cm/admin/user-stories[?q=]` ; `POST` ;
  `PATCH /api/cm/admin/user-stories/{id}` ; `DELETE /api/cm/admin/user-stories/{id}` ; tickets :
  `GET /api/cm/admin/user-stories/history[?since=&story_id=&after_id=&before_id=&limit=]` (fil des changements,
  rendu le plus récent d'abord ; avec after_id/since : les `limit` premiers après le curseur) ; `GET /api/cm/admin/user-stories/{id}` (story + commentaires + fichiers + historique) ;
  `POST /api/cm/admin/user-stories/{id}/comments {body}` ; `POST /api/cm/admin/user-stories/{id}/media` (multipart
  `file`, `caption?`, `comment_id?`) ; `GET|DELETE /api/cm/admin/user-stories/{id}/media/{media_id}`. Chaque
  changement est noté dans l'historique (auteur « human ») ; la routine a les mêmes routes sous
  /api/cm/routine/user-stories (routers/cm.py, auteur « service »).
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import require_superadmin
from src.core.time import utcnow
from src.i18n import lang_of
from src.models.cm_admin import CmChangelogEntry, CmUserStory
from src.models.user import User
from src.services import cm_admin_levels, cm_changelog, cm_diffusion, cm_legal, cm_user_stories, platforms
from src.services.platforms import PlatformName
from src.services.cm_changelog import ChangelogError
from src.services.cm_legal import LegalError
from src.services.cm_user_stories import StoryError

router = APIRouter(prefix="/api/cm/admin", tags=["cm-admin"])


def _lang(request: Request) -> Optional[str]:
    return "en" if lang_of(request.headers) == "en" else None


# --------------------------------------------------------------------------
# Tableau de bord
# --------------------------------------------------------------------------

@router.get("")
async def dashboard(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    """Un état en une ligne par rubrique : niveaux modifiés, textes publiés, nouveautés."""
    lv = await cm_admin_levels.overview(db, _lang(request))
    legal = []
    for kind in cm_legal.KINDS:
        cur = await cm_legal.current(db, kind)
        nxt = await cm_legal.upcoming(db, kind)
        draft = await cm_legal.draft_of(db, kind)
        legal.append({"kind": kind, "title": cm_legal.label(kind, _lang(request)),
                      "current": cur.version if cur else None, "upcoming": nxt.version if nxt else None,
                      "draft": draft is not None})
    now = utcnow()
    counts = dict((await db.execute(select(CmChangelogEntry.published, func.count()).group_by(CmChangelogEntry.published))).all())
    last = await db.scalar(select(func.max(CmChangelogEntry.published_at)).where(
        CmChangelogEntry.published.is_(True), CmChangelogEntry.published_at <= now))
    return {"notifications": {"types": len(lv["types"]), "overridden": sum(1 for t in lv["types"] if t["overridden"])},
            "legal": legal,
            "changelog": {"published": counts.get(True, 0), "drafts": counts.get(False, 0), "last": cm_changelog.iso(last)},
            "stories": await cm_user_stories.counts(db),
            "diffusion": {"manual": sorted(await cm_diffusion.manual_platforms(db))}}


# --------------------------------------------------------------------------
# Diffusion : publication programmée par plateforme (services/cm_diffusion.py)
# --------------------------------------------------------------------------

class DiffusionIn(BaseModel):
    scheduled: bool


@router.get("/diffusion")
async def list_diffusion(db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    return await cm_diffusion.overview(db)


@router.put("/diffusion/{platform}")
async def set_diffusion(platform: str, body: DiffusionIn, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_superadmin)):
    try:
        await cm_diffusion.set_scheduled(db, platform, body.scheduled, user.id)
    except cm_diffusion.UnknownPlatform:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plateforme inconnue.")
    await db.commit()
    return await cm_diffusion.overview(db)


# --------------------------------------------------------------------------
# Niveaux des notifications
# --------------------------------------------------------------------------

class LevelIn(BaseModel):
    level: Literal["critique", "important", "info"]


@router.get("/notifications")
async def list_levels(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    return await cm_admin_levels.overview(db, _lang(request))


@router.put("/notifications/{key}")
async def set_level(key: str, body: LevelIn, request: Request, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_superadmin)):
    try:
        await cm_admin_levels.set_level(db, key, body.level, user.id)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Type de notification inconnu.")
    await db.commit()
    return await cm_admin_levels.overview(db, _lang(request))


@router.delete("/notifications/{key}")
async def reset_level(key: str, request: Request, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_superadmin)):
    try:
        await cm_admin_levels.reset(db, key)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Type de notification inconnu.")
    await db.commit()
    return await cm_admin_levels.overview(db, _lang(request))


# --------------------------------------------------------------------------
# Textes légaux
# --------------------------------------------------------------------------

class DraftIn(BaseModel):
    content: Optional[str] = Field(None, max_length=cm_legal.MAX_CONTENT)
    content_en: Optional[str] = Field(None, max_length=cm_legal.MAX_CONTENT)
    summary: Optional[str] = Field(None, max_length=cm_legal.MAX_SUMMARY)
    summary_en: Optional[str] = Field(None, max_length=cm_legal.MAX_SUMMARY)
    effective_at: Optional[str] = Field(None, max_length=40)     # « 2027-01-01 » (jour, heure de Paris)
    requires_acceptance: Optional[bool] = None
    notify: Optional[bool] = None


def _legal_error(e: LegalError) -> HTTPException:
    return HTTPException(e.status, str(e))


@router.get("/legal")
async def list_legal(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    return await cm_legal.admin_out(db, _lang(request))


@router.put("/legal/{kind}/draft")
async def save_draft(kind: str, body: DraftIn, request: Request, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_superadmin)):
    try:
        await cm_legal.save_draft(db, kind, body.model_dump(exclude_unset=True), user.id)
    except LegalError as e:
        raise _legal_error(e)
    await db.commit()
    return await cm_legal.admin_out(db, _lang(request))


@router.delete("/legal/{kind}/draft")
async def delete_draft(kind: str, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_superadmin)):
    try:
        await cm_legal.delete_draft(db, kind)
    except LegalError as e:
        raise _legal_error(e)
    await db.commit()
    return await cm_legal.admin_out(db, _lang(request))


@router.post("/legal/{kind}/publish")
async def publish(kind: str, request: Request, db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_superadmin)):
    """Publie le brouillon. Les e-mails partent ensuite par lots (tâche planifiée), jamais deux fois."""
    try:
        await cm_legal.publish(db, kind, user.id)
    except LegalError as e:
        raise _legal_error(e)
    await db.commit()
    return await cm_legal.admin_out(db, _lang(request))


# --------------------------------------------------------------------------
# « Quoi de neuf »
# --------------------------------------------------------------------------

class EntryIn(BaseModel):
    title: Optional[str] = Field(None, max_length=cm_changelog.MAX_TITLE)
    title_en: Optional[str] = Field(None, max_length=cm_changelog.MAX_TITLE)
    body: Optional[str] = Field(None, max_length=cm_changelog.MAX_BODY)
    body_en: Optional[str] = Field(None, max_length=cm_changelog.MAX_BODY)
    platform: Optional[Literal["all", "web", "app"]] = None
    published: Optional[bool] = None
    date: Optional[str] = Field(None, max_length=40)            # ISO ; vide : maintenant


@router.get("/changelog")
async def list_entries(q: Optional[str] = None, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_superadmin)):
    now = utcnow()
    return [cm_changelog.admin_out(e, now) for e in await cm_changelog.admin_list(db, q)]


@router.post("/changelog", status_code=status.HTTP_201_CREATED)
async def create_entry(body: EntryIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    now = utcnow()
    e = CmChangelogEntry(created_by=user.id, created_at=now, published_at=now, platform="all", published=False)
    try:
        cm_changelog.apply(e, body.model_dump(exclude_unset=True))
    except ChangelogError as err:
        raise HTTPException(err.status, str(err))
    db.add(e)
    await db.commit()
    await db.refresh(e)
    return cm_changelog.admin_out(e)


async def _entry(db: AsyncSession, entry_id: int) -> CmChangelogEntry:
    e = await db.get(CmChangelogEntry, entry_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nouveauté introuvable.")
    return e


@router.patch("/changelog/{entry_id}")
async def update_entry(entry_id: int, body: EntryIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_superadmin)):
    e = await _entry(db, entry_id)
    try:
        cm_changelog.apply(e, body.model_dump(exclude_unset=True))
    except ChangelogError as err:
        raise HTTPException(err.status, str(err))
    await db.commit()
    await db.refresh(e)
    return cm_changelog.admin_out(e)


@router.delete("/changelog/{entry_id}")
async def delete_entry(entry_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    await db.delete(await _entry(db, entry_id))
    await db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------
# User stories (fonctionnalités imaginées, pas encore faites)
# --------------------------------------------------------------------------

class StoryIn(BaseModel):
    title: Optional[str] = Field(None, max_length=cm_user_stories.MAX_TITLE)
    story: Optional[str] = Field(None, max_length=cm_user_stories.MAX_STORY)
    details: Optional[str] = Field(None, max_length=cm_user_stories.MAX_DETAILS)
    area: Optional[str] = Field(None, max_length=cm_user_stories.MAX_AREA)
    status: Optional[Literal["idea", "planned", "in_progress", "done", "dropped"]] = None
    priority: Optional[Literal["high", "medium", "low"]] = None


@router.get("/user-stories")
async def list_stories(q: Optional[str] = None, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_superadmin)):
    return [cm_user_stories.out(s) for s in await cm_user_stories.all_stories(db, q)]


@router.get("/user-stories/history")
async def stories_history(since: Optional[str] = None, story_id: Optional[int] = None, after_id: Optional[int] = None,
                          before_id: Optional[int] = None, limit: int = Query(100, ge=1, le=cm_user_stories.HISTORY_LIMIT),
                          db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    """Fil des changements de toutes les stories (ou d'une seule), le plus récent d'abord (onglet « Historique »)."""
    try:
        return await cm_user_stories.history(db, since=cm_user_stories.parse_since(since), story_id=story_id,
                                             after_id=after_id, before_id=before_id, limit=limit)
    except StoryError as err:
        raise HTTPException(err.status, str(err))


@router.post("/user-stories", status_code=status.HTTP_201_CREATED)
async def create_story(body: StoryIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    try:
        s = await cm_user_stories.create_story(db, body.model_dump(exclude_unset=True), cm_user_stories.human(user))
    except StoryError as err:
        raise HTTPException(err.status, str(err))
    await db.commit()
    await db.refresh(s)
    return cm_user_stories.out(s)


async def _story(db: AsyncSession, story_id: int) -> CmUserStory:
    try:
        return await cm_user_stories.get_story(db, story_id)
    except StoryError as err:
        raise HTTPException(err.status, str(err))


STORIES_BASE = "/api/cm/admin/user-stories"


@router.get("/user-stories/{story_id}")
async def story_detail(story_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    return await cm_user_stories.detail(db, await _story(db, story_id), STORIES_BASE)


@router.patch("/user-stories/{story_id}")
async def update_story(story_id: int, body: StoryIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_superadmin)):
    s = await _story(db, story_id)
    try:
        await cm_user_stories.update_story(db, s, body.model_dump(exclude_unset=True), cm_user_stories.human(user))
    except StoryError as err:
        raise HTTPException(err.status, str(err))
    await db.commit()
    await db.refresh(s)
    return cm_user_stories.out(s)


@router.delete("/user-stories/{story_id}")
async def delete_story(story_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    keys = await cm_user_stories.delete_story(db, await _story(db, story_id), cm_user_stories.human(user))
    await db.commit()
    cm_user_stories.remove_files(keys, story_id)
    return {"ok": True}


class StoryCommentIn(BaseModel):
    body: str = Field(..., max_length=cm_user_stories.MAX_COMMENT)


@router.post("/user-stories/{story_id}/comments", status_code=status.HTTP_201_CREATED)
async def add_story_comment(story_id: int, body: StoryCommentIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_superadmin)):
    s = await _story(db, story_id)
    try:
        c = await cm_user_stories.add_comment(db, s, body.body, cm_user_stories.human(user))
    except StoryError as err:
        raise HTTPException(err.status, str(err))
    await db.commit()
    return await cm_user_stories.comment_out(db, c)


@router.post("/user-stories/{story_id}/media", status_code=status.HTTP_201_CREATED)
async def add_story_media(story_id: int, file: UploadFile = File(...), caption: Optional[str] = Form(None),
                          comment_id: Optional[int] = Form(None), db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_superadmin)):
    s = await _story(db, story_id)
    try:
        data = await cm_user_stories.read_upload(file)
        m = await cm_user_stories.add_media(db, s, file.filename, data, cm_user_stories.human(user),
                                            caption=caption, comment_id=comment_id)
    except StoryError as err:
        raise HTTPException(err.status, str(err))
    await cm_user_stories.commit_media(db, m)
    return await cm_user_stories.media_out(db, m, STORIES_BASE)


@router.get("/user-stories/{story_id}/media/{media_id}")
async def get_story_media(story_id: int, media_id: int, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_superadmin)):
    s = await _story(db, story_id)
    try:
        m = await cm_user_stories.get_media(db, s, media_id)
    except StoryError as err:
        raise HTTPException(err.status, str(err))
    return cm_user_stories.media_response(m)


@router.delete("/user-stories/{story_id}/media/{media_id}")
async def delete_story_media(story_id: int, media_id: int, db: AsyncSession = Depends(get_db),
                             user: User = Depends(require_superadmin)):
    s = await _story(db, story_id)
    try:
        keys = await cm_user_stories.delete_media(db, s, await cm_user_stories.get_media(db, s, media_id),
                                                  cm_user_stories.human(user))
    except StoryError as err:
        raise HTTPException(err.status, str(err))
    await db.commit()
    cm_user_stories.remove_files(keys)
    return {"ok": True}


# --------------------------------------------------------------------------
# RGPD (rgpd@chapote.fr) : effacer tout ce que Chapote garde sur un compte réseau
# --------------------------------------------------------------------------
# « Supprimer les données » (propriétaire) garde une copie masquée la durée légale (cm_erased_data). Sur demande
# RGPD, on efface ici tout ce que Chapote garde : le compte s'il est encore là (avec son historique), ses copies
# masquées, et l'historique laissé derrière par un « Supprimer les données » qui l'avait gardé. Jamais le Drive ni
# le compte chez la plateforme.

# Façade de compatibilité : colonnes cherchées par plateforme (adaptateur : name_cols), ordre du registre.
NAME_COLS = platforms.mapping("name_cols")


@router.get("/rgpd")
async def rgpd_search(q: str = Query(..., min_length=2, max_length=100), db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_superadmin)):
    """Comptes (connectés ou déconnectés) et copies masquées dont le nom, le pseudo ou l'identifiant contient `q`."""
    from sqlalchemy import or_
    from src.models.cm import CmErasedData, CmTarget
    from src.services import cm_account_data
    from src.services import cm_service as cm
    needle = f"%{q.strip().lstrip('@').lower()}%"
    accounts = []
    for adapter in platforms.ALL:
        platform, model = adapter.name, adapter.model
        cond = or_(*[func.lower(getattr(model, c)).like(needle) for c in adapter.name_cols])
        for a in (await db.execute(select(model).where(cond).order_by(model.id).limit(50))).scalars():
            posts = (await db.execute(select(func.count()).select_from(CmTarget).where(
                CmTarget.platform == platform, CmTarget.account_id == a.id))).scalar() or 0
            accounts.append({"platform": platform, "id": a.id, "name": cm.account_name(platform, a),
                             "slug": cm.account_slug(platform, a), "status": cm_account_data.account_status(platform, a),
                             "org_id": a.organization_id, "owner_user_id": a.owner_user_id,
                             "connected_at": cm.iso(a.created_at), "disconnected_at": cm.iso(a.revoked_at), "targets": posts})
    rows = (await db.execute(select(CmErasedData).where(or_(func.lower(CmErasedData.account_name).like(needle),
                                                            CmErasedData.external_id == q.strip()))
                             .order_by(CmErasedData.created_at.desc()).limit(50))).scalars().all()
    archives = [{"id": r.id, "platform": r.platform, "account_id": r.account_id, "name": r.account_name,
                 "org_id": r.organization_id, "owner_user_id": r.owner_user_id, "created_at": cm.iso(r.created_at),
                 "purge_after": cm.iso(r.purge_after), "posts": len((r.payload or {}).get("posts") or []),
                 "targets": len((r.payload or {}).get("targets") or [])} for r in rows]
    return {"accounts": accounts, "archives": archives, "retention_days": settings.CM_ERASED_RETENTION_DAYS}


class RgpdEraseIn(BaseModel):
    confirm: str = Field(max_length=40)     # « EFFACER » : action irréversible


def _confirm(body: RgpdEraseIn) -> None:
    if body.confirm.strip().upper() != "EFFACER":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Tapez EFFACER pour confirmer.")


@router.post("/rgpd/accounts/{platform}/{account_id}/erase")
async def rgpd_erase_account(platform: PlatformName, account_id: int, body: RgpdEraseIn,
                             db: AsyncSession = Depends(get_db), user: User = Depends(require_superadmin)):
    _confirm(body)
    from src.services import cm_account_data, cm_debug
    acc = await db.get(platforms.get(platform).model, account_id)
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    await cm_debug.record("account.rgpd_erase", user_id=user.id, platform=platform, account_id=acc.id,
                          org=acc.organization_id, owner=acc.owner_user_id)
    return await cm_account_data.rgpd_erase_account(db, platform, acc, user.id)


@router.post("/rgpd/archives/{archive_id}/erase")
async def rgpd_erase_archive(archive_id: int, body: RgpdEraseIn, db: AsyncSession = Depends(get_db),
                             user: User = Depends(require_superadmin)):
    """Copie masquée effacée tout de suite, avec l'historique que ce « Supprimer les données » avait laissé
    (publications passées d'un compte qui n'existe plus)."""
    _confirm(body)
    from src.models.cm import CmErasedData
    from src.services import cm_account_data, cm_debug
    row = await db.get(CmErasedData, archive_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Copie introuvable.")
    await cm_debug.record("account.rgpd_erase_archive", user_id=user.id, archive=row.id, platform=row.platform,
                          account_id=row.account_id)
    return await cm_account_data.rgpd_erase_archive(db, row)
