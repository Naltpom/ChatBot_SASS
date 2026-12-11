"""Administration de la plateforme Chapote CM (cm.chapote.fr/admin), réservée aux admins de cm (adhésion `user_apps`
de l'app « cm » au rôle `admin`, et le propriétaire de la plateforme : services/memberships.py). Être admin de
chapote.fr ne donne rien ici.

Toutes les routes passent par `require_cm_admin`, sauf celles des textes légaux (`require_legal_admin`) : en
production, second facteur obligatoire, et une session ouverte par un appareil de confiance seul répond 403
`twofa_session_required` (le site lance alors la re-vérification POST /api/auth/2fa/step-up puis réessaie). Les routes
des textes légaux acceptent la même session, ou la routine Claude : `Authorization: Bearer <CM_SERVICE_TOKEN>` quand
le compte du jeton (CM_SERVICE_USER_EMAIL) est superadmin ou admin de cm (jeton faux 401, compte non admin 403, jeton
non configuré 503), comme /api/cm/admin/vision et GET /api/cm/admin/analytics. Un Bearer présent est toujours lu
comme le jeton de service (jamais de repli sur le cookie) ; l'auteur noté d'un brouillon ou d'une publication est alors
le compte du jeton.

- `GET /api/cm/admin` : le tableau de bord (un état par rubrique).
- Diffusion (services/cm_diffusion.py) : `GET /api/cm/admin/diffusion` ; `PUT /api/cm/admin/diffusion/{platform}
  {scheduled}` (publication programmée active ou non pour cette plateforme, tous les utilisateurs). Rend la liste.
- Niveaux des notifications (services/cm_admin_levels.py) :
  `GET /api/cm/admin/notifications` ; `PUT /api/cm/admin/notifications/{key} {level}` ;
  `DELETE /api/cm/admin/notifications/{key}` (retour au niveau du catalogue). Rendent la liste à jour.
- Textes légaux (services/cm_legal.py) : `GET /api/cm/admin/legal` ; `PUT /api/cm/admin/legal/{kind}/draft`
  (crée ou modifie le brouillon) ; `DELETE /api/cm/admin/legal/{kind}/draft` ;
  `POST /api/cm/admin/legal/{kind}/publish`. Rendent la liste à jour. Session d'admin ou jeton de service (ci-dessus).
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
- « Notre vision », feuille de route des réseaux : routes à part, routers/cm_vision.py (le tableau de bord donne
  `vision {total, public}`).
- Utilisateurs et fonctionnalités (services/cm_features.py) : `GET /api/cm/admin/features` (registre avec l'app
  `app` et la nature `kind` (access : accès à l'app, feature : fonction), réglage global, nombre d'exceptions ;
  `bricks` : briques de Chain `brick.<clé>`, avec `group` = fournisseur) ;
  `PUT /api/cm/admin/features/{key} {default}` (vrai, faux, ou null = règle automatique ; `brick.<clé>` accepté) ;
  `GET /api/cm/admin/users[?q=&filter=all|superadmin|waitlist|beta|override&offset=]` (50 par page, état de chaque
  fonctionnalité de `features` et sa source ; `bricks` comme ci-dessus) ;
  `PUT /api/cm/admin/users/{id}/features/{key} {enabled, note}` (exception de la personne ; null = retour au défaut ;
  clés de `features` et `brick.<clé>`) ; filtre et compte « override » : exceptions des clés de `features` et règles
  de quota personnelles. L'accès bêta reste `POST /api/cm/launch/admin/{id}/access`.
- Canal mcp (MCP utilisateur, services/cm_features.py `decide_mcp`) : `?channel=mcp` sur
  `PUT /api/cm/admin/features/{key}` (réglage global mcp ; rend la fonctionnalité vue du canal mcp : `default`,
  `users_on`, `users_off` du canal mcp) et sur `PUT /api/cm/admin/users/{id}/features/{key}` (exception mcp ; rend la
  ligne) ; sans `channel` ou `channel=app` : canal de l'app, seul à mettre en pause les publications touchées.
  `GET /api/cm/admin/features` ajoute `mcp_default {<clé>: vrai|faux|null}` (briques comprises) ; chaque ligne de
  `GET /api/cm/admin/users` ajoute `mcp_enabled` ; le profil ajoute `mcp {enabled, set_by_id, updated_at}` et, par
  fonctionnalité de `apps`, `mcp {on, source (app|user|default), override, note, default}` ;
  `GET /api/cm/admin/users/{id}/platforms` ajoute `mcp` (réseau) et `mcp_kinds {<nature>: mcp | null}`.
  `PUT /api/cm/admin/users/{id}/mcp {enabled}` : interrupteur « MCP disponible » de la personne (rend le profil).
- Interrupteur global du MCP utilisateur (services/cm_ai_connections.py, sans réglage : coupé) :
  `GET /api/cm/admin/mcp` → `{enabled, note, set_by_id, updated_at}` ; `PUT /api/cm/admin/mcp {enabled, note?}`
  (note absente : effacée ; même forme en réponse ; allumer en production sans `CM_URL` en https : 409).
- Personnes et quotas (services/cm_admin_users.py, règles de services/cm_quotas.py) :
  `GET /api/cm/admin/users[?sort=joined|seen|name&app=content|community|clip|chain]` : en plus, par ligne,
  `accounts {count, platforms}` (comptes connectés) et `overrides` (nombre d'exceptions) ;
  `GET /api/cm/admin/users/{id}` (profil : la ligne, plus `apps` (accès et fonctionnalités de chaque app, briques de
  Chain comprises), `accounts` (comptes connectés, quota de chaque nature acceptée), `quota_rules`) ;
  `GET /api/cm/admin/users/{id}/platforms` (par réseau : `access {effective, source, user_override,
  global_default, note}`, `kinds [{kind, feature_key, effective, user_override}]`, `quotas [{kind, max_posts, scope,
  rule, global_max_posts}]` ; réglage par les routes des fonctionnalités `platform_<réseau>` et des quotas) ;
  `PUT /api/cm/admin/users/{id}/quotas {rules: [{platform, kind, max_posts}]}` (règles personnelles, `*` accepté,
  max_posts null efface ; rend le profil) ;
  `GET /api/cm/admin/quotas[?platform=&near=1&personal=1&q=&offset=]` (règles globales et personnelles,
  plateformes avec leurs natures et leur limite connue, comptes connectés de toutes les personnes, 50 par page,
  les plus proches de leur quota d'abord) ; `PUT /api/cm/admin/quotas {rules: […]}` (règles globales ; rend les
  réglages sans les comptes). Règle refusée : 422, rien n'est écrit.
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.i18n import lang_of
from src.models.cm_admin import CmChangelogEntry, CmUserStory
from src.models.user import User
from src.routers import cm as cm_router
from src.services import (cm_admin_levels, cm_admin_users, cm_ai_connections, cm_changelog, cm_diffusion, cm_features,
                          cm_launch, cm_legal, cm_platform_access, cm_quotas, cm_user_stories, cm_vision, memberships,
                          platforms)
from src.services.platforms import PlatformName
from src.services.cm_changelog import ChangelogError
from src.services.cm_legal import LegalError
from src.services.cm_user_stories import StoryError

router = APIRouter(prefix="/api/cm/admin", tags=["cm-admin"])

require_cm_admin = memberships.require_admin("cm")


async def require_legal_admin(who: tuple[User, bool] = Depends(cm_router.get_cm_admin_or_service)) -> User:
    return who[0]


def _lang(request: Request) -> Optional[str]:
    return "en" if lang_of(request.headers) == "en" else None


# --------------------------------------------------------------------------
# Tableau de bord
# --------------------------------------------------------------------------

@router.get("")
async def dashboard(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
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
            "diffusion": {"manual": sorted(await cm_diffusion.manual_platforms(db))},
            "users": await _users_counts(db),
            "vision": await cm_vision.counts(db)}


# --------------------------------------------------------------------------
# Diffusion : publication programmée par plateforme (services/cm_diffusion.py)
# --------------------------------------------------------------------------

class DiffusionIn(BaseModel):
    scheduled: bool


@router.get("/diffusion")
async def list_diffusion(db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await cm_diffusion.overview(db)


@router.put("/diffusion/{platform}")
async def set_diffusion(platform: str, body: DiffusionIn, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_cm_admin)):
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
async def list_levels(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await cm_admin_levels.overview(db, _lang(request))


@router.put("/notifications/{key}")
async def set_level(key: str, body: LevelIn, request: Request, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_cm_admin)):
    try:
        await cm_admin_levels.set_level(db, key, body.level, user.id)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Type de notification inconnu.")
    await db.commit()
    return await cm_admin_levels.overview(db, _lang(request))


@router.delete("/notifications/{key}")
async def reset_level(key: str, request: Request, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_cm_admin)):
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
async def list_legal(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require_legal_admin)):
    return await cm_legal.admin_out(db, _lang(request))


@router.put("/legal/{kind}/draft")
async def save_draft(kind: str, body: DraftIn, request: Request, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_legal_admin)):
    try:
        await cm_legal.save_draft(db, kind, body.model_dump(exclude_unset=True), user.id)
    except LegalError as e:
        raise _legal_error(e)
    await db.commit()
    return await cm_legal.admin_out(db, _lang(request))


@router.delete("/legal/{kind}/draft")
async def delete_draft(kind: str, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_legal_admin)):
    try:
        await cm_legal.delete_draft(db, kind)
    except LegalError as e:
        raise _legal_error(e)
    await db.commit()
    return await cm_legal.admin_out(db, _lang(request))


@router.post("/legal/{kind}/publish")
async def publish(kind: str, request: Request, db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_legal_admin)):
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
                       user: User = Depends(require_cm_admin)):
    now = utcnow()
    return [cm_changelog.admin_out(e, now) for e in await cm_changelog.admin_list(db, q)]


@router.post("/changelog", status_code=status.HTTP_201_CREATED)
async def create_entry(body: EntryIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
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
                       user: User = Depends(require_cm_admin)):
    e = await _entry(db, entry_id)
    try:
        cm_changelog.apply(e, body.model_dump(exclude_unset=True))
    except ChangelogError as err:
        raise HTTPException(err.status, str(err))
    await db.commit()
    await db.refresh(e)
    return cm_changelog.admin_out(e)


@router.delete("/changelog/{entry_id}")
async def delete_entry(entry_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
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
                       user: User = Depends(require_cm_admin)):
    return [cm_user_stories.out(s) for s in await cm_user_stories.all_stories(db, q)]


@router.get("/user-stories/history")
async def stories_history(since: Optional[str] = None, story_id: Optional[int] = None, after_id: Optional[int] = None,
                          before_id: Optional[int] = None, limit: int = Query(100, ge=1, le=cm_user_stories.HISTORY_LIMIT),
                          db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    """Fil des changements de toutes les stories (ou d'une seule), le plus récent d'abord (onglet « Historique »)."""
    try:
        return await cm_user_stories.history(db, since=cm_user_stories.parse_since(since), story_id=story_id,
                                             after_id=after_id, before_id=before_id, limit=limit)
    except StoryError as err:
        raise HTTPException(err.status, str(err))


@router.post("/user-stories", status_code=status.HTTP_201_CREATED)
async def create_story(body: StoryIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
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
async def story_detail(story_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await cm_user_stories.detail(db, await _story(db, story_id), STORIES_BASE)


@router.patch("/user-stories/{story_id}")
async def update_story(story_id: int, body: StoryIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_cm_admin)):
    s = await _story(db, story_id)
    try:
        await cm_user_stories.update_story(db, s, body.model_dump(exclude_unset=True), cm_user_stories.human(user))
    except StoryError as err:
        raise HTTPException(err.status, str(err))
    await db.commit()
    await db.refresh(s)
    return cm_user_stories.out(s)


@router.delete("/user-stories/{story_id}")
async def delete_story(story_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    keys = await cm_user_stories.delete_story(db, await _story(db, story_id), cm_user_stories.human(user))
    await db.commit()
    cm_user_stories.remove_files(keys, story_id)
    return {"ok": True}


class StoryCommentIn(BaseModel):
    body: str = Field(..., max_length=cm_user_stories.MAX_COMMENT)


@router.post("/user-stories/{story_id}/comments", status_code=status.HTTP_201_CREATED)
async def add_story_comment(story_id: int, body: StoryCommentIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_cm_admin)):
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
                          user: User = Depends(require_cm_admin)):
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
                          user: User = Depends(require_cm_admin)):
    s = await _story(db, story_id)
    try:
        m = await cm_user_stories.get_media(db, s, media_id)
    except StoryError as err:
        raise HTTPException(err.status, str(err))
    return cm_user_stories.media_response(m)


@router.delete("/user-stories/{story_id}/media/{media_id}")
async def delete_story_media(story_id: int, media_id: int, db: AsyncSession = Depends(get_db),
                             user: User = Depends(require_cm_admin)):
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
                      user: User = Depends(require_cm_admin)):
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
                             db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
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
                             user: User = Depends(require_cm_admin)):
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


# --------------------------------------------------------------------------
# Utilisateurs et fonctionnalités (services/cm_features.py)
# --------------------------------------------------------------------------

USERS_PAGE = 50


def _cm_rows(statuses: tuple[str, ...]):
    """Personnes qui ont une adhésion à cm dans ces états (le propriétaire de la plateforme compris)."""
    return memberships.member_filter("cm", statuses)


async def _users_counts(db: AsyncSession) -> dict:
    from src.models.user import UserApp
    total = await db.scalar(select(func.count()).select_from(User).where(_cm_rows((memberships.ACTIVE,)))) or 0
    waiting = await db.scalar(select(func.count()).select_from(UserApp).where(
        UserApp.app == "cm", UserApp.status == memberships.WAITLIST)) or 0
    overrides = await db.scalar(select(func.count()).select_from(User).where(cm_admin_users.override_filter())) or 0
    return {"total": int(total), "waitlist": int(waiting), "overrides": int(overrides)}


def _feature_or_404(key: str):
    try:
        return cm_features.get(key)
    except cm_features.UnknownFeature:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fonctionnalité inconnue.")


async def _user_rows(db: AsyncSession, users: list) -> list[dict]:
    from src.models.cm_launch import CmWaitlist
    ids = [u.id for u in users]
    listed = set((await db.execute(select(CmWaitlist.user_id).where(CmWaitlist.user_id.in_(ids)))).scalars()) if ids else set()
    for u in users:
        await memberships.load(db, u)
    states = await cm_features.states_for(db, users)
    extras = await cm_admin_users.row_extras(db, ids)
    mcp_on = await cm_features.mcp_enabled_ids(db, ids)
    out = []
    for u in users:
        admin = memberships.is_admin(u, "cm")
        role = memberships.ADMIN if admin else ((getattr(u, "_chapote_apps", {}) or {}).get("cm", (None, None))[1] or memberships.MEMBER)
        out.append({"id": u.id, "email": u.email, "name": u.name, "avatar_url": u.avatar_url,
                    "created_at": cm_changelog.iso(u.created_at), "last_login": cm_changelog.iso(u.last_login),
                    # `is_superadmin` : admin de CM (nom gardé pour le site) ; `owner` : propriétaire de la plateforme.
                    "is_active": bool(u.is_active), "is_superadmin": admin, "owner": memberships.is_owner(u),
                    "role": role, "status": memberships.status_of(u, "cm"),
                    "is_staff": cm_launch.is_staff(u), "cm_access": u.cm_access,
                    "access": await cm_launch.access_for(db, u), "waitlist": u.id in listed,
                    "features": states.get(u.id, {}), "mcp_enabled": u.id in mcp_on, **extras[u.id]})
    return out


@router.get("/features")
async def list_features(db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return {"features": await cm_features.feature_out(db),
            "bricks": await cm_features.feature_out(db, dynamic_only=True),
            "mcp_default": await cm_features.mcp_default_map(db)}


class FeatureDefaultIn(BaseModel):
    default: Optional[bool] = None


@router.put("/features/{key}")
async def set_feature_default(key: str, body: FeatureDefaultIn, channel: cm_features.Channel = cm_features.APP,
                              db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    _feature_or_404(key)
    await cm_features.set_default(db, key, body.default, user.id, channel)
    if channel == cm_features.APP:
        await cm_platform_access.on_feature_changed(db, key)
    return (await cm_features.feature_out(db, key, channel=channel))[0]


@router.get("/users")
async def list_users(q: Optional[str] = Query(None, max_length=100),
                     filter: Literal["all", "admin", "superadmin", "waitlist", "beta", "blocked", "override"] = "all",
                     sort: Literal["joined", "seen", "name"] = "joined",
                     app: Optional[Literal["content", "community", "clip", "chain"]] = None,
                     offset: int = Query(0, ge=0),
                     db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    """Les personnes de cm (pas les comptes chapote.fr ou music qui n'y sont jamais entrés) : membres, et avec les
    filtres liste d'attente ou refusés."""
    conds = []
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        conds.append(or_(func.lower(User.email).like(like), func.lower(User.name).like(like)))
    if filter in ("admin", "superadmin"):
        conds.append(memberships.admin_filter("cm"))
    elif filter == "waitlist":
        conds.append(_cm_rows((memberships.WAITLIST,)))
    elif filter == "blocked":
        conds.append(_cm_rows((memberships.BLOCKED,)))
    elif filter == "beta":
        conds.append(_cm_rows((memberships.ACTIVE,)))
        conds.append(User.cm_access == "beta")
    elif filter == "override":
        conds.append(cm_admin_users.override_filter())
    else:
        conds.append(_cm_rows((memberships.ACTIVE,)))
    if app is not None:
        conds.append(await cm_admin_users.app_filter(db, app))
    total = await db.scalar(select(func.count()).select_from(User).where(*conds)) or 0
    users = list((await db.execute(select(User).where(*conds).order_by(*cm_admin_users.order_by(sort))
                                   .offset(offset).limit(USERS_PAGE))).scalars())
    return {"total": int(total), "offset": offset, "limit": USERS_PAGE, "items": await _user_rows(db, users),
            "features": await cm_features.feature_out(db),
            "bricks": await cm_features.feature_out(db, dynamic_only=True), "counts": await _users_counts(db)}


async def _target(db: AsyncSession, user_id: int) -> User:
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    return target


async def _profile(db: AsyncSession, target: User) -> dict:
    return {**(await _user_rows(db, [target]))[0], **await cm_admin_users.profile(db, target)}


@router.get("/users/{user_id}")
async def user_profile(user_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await _profile(db, await _target(db, user_id))


@router.get("/users/{user_id}/platforms")
async def user_platforms(user_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await cm_admin_users.platforms_of(db, await _target(db, user_id))


class QuotaRuleIn(BaseModel):
    platform: str = Field(max_length=20)
    kind: str = Field(max_length=12)
    max_posts: Optional[int] = Field(None, ge=0, le=100000)


class QuotaRulesIn(BaseModel):
    rules: list[QuotaRuleIn] = Field(max_length=100)


async def _set_rules(db: AsyncSession, user_id: Optional[int], body: QuotaRulesIn, by_id: int) -> None:
    try:
        await cm_quotas.set_rules(db, user_id, [(r.platform, r.kind, r.max_posts) for r in body.rules], by_id)
    except cm_quotas.RuleError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))


@router.put("/users/{user_id}/quotas")
async def set_user_quotas(user_id: int, body: QuotaRulesIn, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_cm_admin)):
    target = await _target(db, user_id)
    await _set_rules(db, target.id, body, user.id)
    return await _profile(db, target)


@router.get("/quotas")
async def list_quotas(platform: Optional[PlatformName] = None, near: bool = False, personal: bool = False,
                      q: Optional[str] = Query(None, max_length=100), offset: int = Query(0, ge=0),
                      db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return {**await cm_admin_users.quotas_settings(db),
            "accounts": await cm_admin_users.accounts_page(db, platform=platform, q=q, near=near, personal=personal,
                                                           offset=offset)}


@router.put("/quotas")
async def set_global_quotas(body: QuotaRulesIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_cm_admin)):
    await _set_rules(db, None, body, user.id)
    return await cm_admin_users.quotas_settings(db)


class MembershipIn(BaseModel):
    status: Optional[Literal["active", "waitlist", "blocked"]] = None
    role: Optional[Literal["member", "admin"]] = None


@router.put("/users/{user_id}/membership")
async def set_user_membership(user_id: int, body: MembershipIn, db: AsyncSession = Depends(get_db),
                              user: User = Depends(require_cm_admin)):
    """Adhésion à cm d'une personne : membre (accès), liste d'attente, refusée ; rôle membre ou admin de cm.
    Le propriétaire de la plateforme ne se change pas ; on ne se retire pas soi-même le rôle admin."""
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    if memberships.is_owner(target):
        raise HTTPException(status.HTTP_409_CONFLICT, "Le propriétaire de la plateforme reste admin de chaque app.")
    if target.id == user.id and (body.role == memberships.MEMBER or (body.status and body.status != memberships.ACTIVE)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Vous ne pouvez pas vous retirer vous-même l'administration.")
    if body.status is not None:
        if body.status == memberships.ACTIVE:
            await cm_launch.grant(db, target, target.cm_access if target.cm_access in cm_launch.GRANTED else "beta")
        else:
            target.cm_access = None
            await memberships.set_membership(db, target, "cm", status=body.status)
    if body.role is not None:
        await memberships.set_membership(db, target, "cm", role=body.role)
    await db.commit()
    await db.refresh(target)
    await memberships.load(db, target, refresh=True)
    return (await _user_rows(db, [target]))[0]


class UserFeatureIn(BaseModel):
    enabled: Optional[bool] = None
    note: Optional[str] = Field(None, max_length=300)


@router.put("/users/{user_id}/features/{key}")
async def set_user_feature(user_id: int, key: str, body: UserFeatureIn, channel: cm_features.Channel = cm_features.APP,
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    _feature_or_404(key)
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    note = body.note if "note" in body.model_fields_set else cm_features._KEEP   # absente : note gardée
    await cm_features.set_user(db, user_id, key, body.enabled, note, user.id, channel)
    if channel == cm_features.APP:
        await cm_platform_access.on_feature_changed(db, key, [user_id])
    await db.refresh(target)
    return (await _user_rows(db, [target]))[0]


class McpAccessIn(BaseModel):
    enabled: bool


@router.put("/users/{user_id}/mcp")
async def set_user_mcp(user_id: int, body: McpAccessIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_cm_admin)):
    target = await _target(db, user_id)
    await cm_features.set_mcp_access(db, target.id, body.enabled, user.id)
    await db.refresh(target)
    return await _profile(db, target)


class McpGlobalIn(BaseModel):
    enabled: bool
    note: Optional[str] = Field(None, max_length=300)


@router.get("/mcp")
async def get_mcp_global(db: AsyncSession = Depends(get_db), user: User = Depends(require_cm_admin)):
    return await cm_ai_connections.global_settings(db)


@router.put("/mcp")
async def set_mcp_global(body: McpGlobalIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_cm_admin)):
    try:
        return await cm_ai_connections.set_global(db, body.enabled, body.note, user.id)
    except cm_ai_connections.GlobalSwitchError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e))
