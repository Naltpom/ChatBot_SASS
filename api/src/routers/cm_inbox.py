"""cm.chapote.fr — boîte de réception : commentaires de toutes les vidéos, réponses, masquage,
réponses privées, messages privés Instagram, et « mot-clé » (ex. les commentaires SHEET) pour
contacter les gens à la main quand l'API ne le permet pas.

  GET  /api/cm/inbox/accounts                 ce que cm peut faire pour chaque compte (permissions)
  GET  /api/cm/inbox/comments                 commentaires (q, status, sort, order, cursor, media ; périmètre ;
                                              étiquettes : flags, no_flags, unclassified, unconfirmed)
  POST /api/cm/inbox/comments/read            « Lu » en lot : {ids?, media?, before?, filtres d'étiquettes} → statut ignored
  GET  /api/cm/inbox/videos                   vidéos qui ont des commentaires à traiter (vue « Par vidéo » ; mêmes filtres)
  POST /api/cm/inbox/sync                     relire maintenant (comptes par API)
  POST /api/cm/comments/{id}/reply|hide|private-reply|ignore|contacted|reopen
                                              (jeton de service : 409 reply_blocked_by_flag sur un commentaire en « never »,
                                              tiroir aux étiquettes ouvertes ; reply|private-reply|hide|ignore avec le jeton
                                              de service ne changent pas le statut : « Traité MCP », agent_*)
  POST /api/cm/inbox/comments/{id}/agent-done {action?: "skipped", note?}   « Traité MCP » sans action
  POST /api/cm/inbox/comments/agent-done      {items: [{id, note?}]} (≤ 200) : ok | not_found | forbidden | own_comment
  Filtre agent=done|todo sur GET /inbox/comments, /inbox/videos et POST /inbox/comments/read.
  GET  /api/cm/inbox/keyword?word=SHEET       qui a écrit ce mot (une ligne par personne) ; ?rule_id= : les mots d'une règle
  GET|POST /api/cm/inbox/keyword-rules        réponses automatiques par mot-clé ; PATCH|DELETE …/{id} ; GET …/{id}/sends ;
                                              GET …/{id}/preview (ce qui partirait maintenant, et pourquoi pas le reste)
  GET  /api/cm/inbox/keyword-targets          comptes et groupes que je peux viser (permission « mots-clés » du partage)
  GET  /api/cm/inbox/conversations?platform=instagram|facebook&account_id=   messages privés (API, Messenger)
  GET  /api/cm/inbox/conversations/{id}?account_id=   ; POST …/send {text | attachment: {type, url}}
  GET  /api/cm/inbox/dm/lookup?platform=instagram&account_id=&user_id=   conversation avec une personne (routine)
  POST /api/cm/inbox/dm/send?platform=instagram&account_id=   {recipient_id, text | attachment}
  POST /api/cm/inbox/media/comment?platform=instagram&account_id=   {media_id, text, pin?} commentaire d'appel
Routine (jeton de service) : POST /api/cm/routine/comments, GET /api/cm/routine/actions,
POST /api/cm/routine/actions/{id}/done.
Chaque commentaire rendu porte ses étiquettes (flags, reply_mode, classified_at, own : services/cm_flags.with_flags) ;
les routes d'étiquettes sont dans routers/cm_flags.py (incluses avant celles-ci).
"""
import logging
import time
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.database import get_db
from src.core.time import utcnow
from src.models.cm import CmComment, CmKeywordRule, CmKeywordSend, InstagramAccount
from src.models.user import User
from src.routers.cm import _account_filter, _bearer, _capture_account_scope, _tenant_index, get_cm_user, get_routine_user
from src.routers.tiktok import Tenant, _tenant
from src.services import cm_access
from src.services import cm_service as cm
from src.services import cm_flags
from src.services import cm_inbox as inbox
from src.services import cm_keywords as kw
from src.services import cm_paging as paging
from src.services import platforms
from src.services.rate_limit import RateLimiter

logger = logging.getLogger("cm.inbox")
router = APIRouter(prefix="/api/cm", tags=["cm-inbox"], dependencies=[Depends(cm_launch_gate), Depends(_capture_account_scope)])
reply_limiter = RateLimiter("rl:cmreply:", 300, 3600)
sync_limiter = RateLimiter("rl:cminboxsync:", 12, 3600)
# Relecture complète (POST /inbox/sync?full=1) : rappelée tant qu'il reste des vidéos, d'où une limite à part.
full_sync_limiter = RateLimiter("rl:cminboxfull:", 30, 3600)


async def _with_videos(db: AsyncSession, items: list[dict]) -> list[dict]:
    """Ajoute à chaque commentaire l'id (fiche vidéo) et la miniature de sa vidéo."""
    from sqlalchemy import and_, or_
    from src.models.cm import CmVideo
    keys = {(c["platform"], c["account_id"], c["media_id"]) for c in items if c.get("media_id")}
    found = {}
    if keys:
        rows = (await db.execute(select(CmVideo.platform, CmVideo.account_id, CmVideo.external_id, CmVideo.id,
                                        CmVideo.thumbnail_url, CmVideo.title).where(or_(*[
            and_(CmVideo.platform == p, CmVideo.account_id == a, CmVideo.external_id == m) for p, a, m in keys])))).all()
        found = {(r[0], r[1], r[2]): r for r in rows}
    for c in items:
        r = found.get((c["platform"], c["account_id"], c.get("media_id")))
        c["video_id"], c["video_thumb"] = (r[3], r[4]) if r else (None, None)
        if r and not c.get("video_title"):
            c["video_title"] = r[5]
    return items


async def _with_flags(db: AsyncSession, items: list[dict]) -> list[dict]:
    """Étiquettes de chaque commentaire (flags, reply_mode, classified_at, own) : une requête par page."""
    return await cm_flags.with_flags(db, items)


async def _with_keyword(db: AsyncSession, items: list[dict], comments: list[CmComment]) -> list[dict]:
    """Références de la publication de chaque commentaire (video_refs) et état de la règle de mot-clé qui le concerne
    (keyword : {rule_id, state} | null ; services/cm_keywords.states)."""
    from src.services import cm_references as refs
    values = await refs.resolve(db, comments)
    states = await kw.states(db, comments)
    for c in items:
        c["video_refs"] = values.get(c["id"], {})
        c["keyword"] = states.get(c["id"])
    return items


def _agent_filter(agent: Optional[str]):
    """agent=todo : pas encore « Traité MCP » ; done : traité par un agent."""
    if agent == "todo":
        return CmComment.agent_processed_at.is_(None)
    if agent == "done":
        return CmComment.agent_processed_at.is_not(None)
    return None


def _media_filter(media: str, accounts):
    """« plateforme:id_du_compte:id_du_média » → condition SQL ; un compte hors du périmètre ne trouve rien."""
    from sqlalchemy import and_, false
    platform, _, rest = media.partition(":")
    raw, _, media_id = rest.partition(":")
    if not raw.isdigit() or not media_id or (platform, int(raw)) not in {(p, a.id) for p, a in accounts}:
        return false()
    return and_(CmComment.platform == platform, CmComment.account_id == int(raw), CmComment.media_id == media_id)


def _no_pending():
    """Pas de réponse / masquage en file pour la routine (colonne JSON : NULL SQL ou null JSON)."""
    from sqlalchemy import Text, cast
    return func.coalesce(cast(CmComment.pending_action, Text), "null") == "null"


def _actionable(tenant, accounts):
    """Comptes du périmètre où je peux agir (« Peut publier » ou Admin sur le compte). Vue combinée (?scope=) : on
    juge dans l'espace du compte, comme les autres écritures."""
    subs = tenant.tenants if getattr(tenant, "multi", False) else [tenant]
    out = []
    for p, a in accounts:
        sub = next((t for t in subs if cm_access._same_tenant(a, t)), None) if getattr(tenant, "multi", False) else tenant
        if sub is not None and cm_access.can_edit_account(sub, p, a.id):
            out.append((p, a))
    return out


@router.get("/inbox/accounts")
async def inbox_accounts(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    accounts, names = await _tenant_index(db, tenant, group_id)
    out = []
    gates: dict = {}
    for p, a in accounts:
        caps = inbox.capabilities(p, a)
        # Étiquettes ouvertes pour le tiroir de ce compte (fonction en bêta, docs/CM_FLAGS.md) : le tri s'en sert.
        caps["flags_open"] = await cm_flags.drawer_open(db, cm_flags.row_drawer(a), gates)
        n = (await db.execute(select(func.count()).select_from(CmComment).where(
            CmComment.platform == p, CmComment.account_id == a.id, CmComment.status == "new"))).scalar() or 0
        out.append({"platform": p, "id": a.id, "name": names.get((p, a.id)), "new": n, **caps})
    return out


@router.get("/inbox/comments")
async def list_comments(response: Response, org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                        q: Optional[str] = Query(None, max_length=100),
                        status_: Literal["todo", "new", "replied", "hidden", "ignored", "contacted", "all"] = Query("todo", alias="status"),
                        sort: Literal["recent", "likes"] = "recent", order: Literal["asc", "desc"] = "desc",
                        videos: Optional[str] = Query(None, max_length=200),
                        media: Optional[str] = Query(None, max_length=200),
                        limit: int = Query(30, ge=1, le=100), cursor: Optional[str] = Query(None, max_length=300),
                        flags: Optional[str] = Query(None, max_length=500), no_flags: Optional[str] = Query(None, max_length=500),
                        unclassified: bool = False, unconfirmed: bool = False,
                        agent: Optional[Literal["done", "todo"]] = Query(None),
                        flags_open: Optional[bool] = Query(None),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """« todo » = nouveaux + réponses en attente (routine) ; le reste par statut. En SQL, pages keyset.
    `agent` : todo = pas encore « Traité MCP » (agent_processed_at vide), done = traité par un agent ; indépendant du
    statut (« Traité interface »). Chaque commentaire porte `agent`, `video_refs` et `keyword`.
    `videos` : ids de vidéos (fiche vidéo) séparés par des virgules. `media` : une vidéo de la boîte de réception,
    « plateforme:id_du_compte:id_du_média » (vue « Par vidéo », même relevée hors cm_videos).
    Étiquettes : `flags=a,b` (au moins une), `no_flags=c` (aucune), `unclassified=1` (« À classer » : pas classé, pas
    écrit par l'un de mes comptes, après classify_since), `unconfirmed=1` (une pose IA à confirmer).
    `flags_open` : 1 = seulement les comptes dont les étiquettes sont ouvertes (tri « Trier »), 0 = seulement les autres."""
    tenant = await _tenant(db, user, org_id)
    accounts, names = await _tenant_index(db, tenant, group_id)
    conds = [_account_filter(CmComment, accounts)]
    if flags_open is not None:
        opened = await cm_flags.open_accounts(db, accounts)
        if flags_open:
            conds.append(cm_flags.accounts_sql(opened))
        else:
            conds.append(not_(cm_flags.accounts_sql(opened)))
    conds += await cm_flags.filters(db, accounts, flags=flags, no_flags=no_flags, unclassified_=unclassified,
                                    unconfirmed_=unconfirmed)
    if media:
        conds.append(_media_filter(media, accounts))
    if videos:
        from sqlalchemy import and_, false, or_
        from src.models.cm import CmVideo
        ids = [int(x) for x in videos.split(",") if x.strip().isdigit()][:10]
        vids = (await db.execute(select(CmVideo).where(CmVideo.id.in_(ids or [-1])))).scalars().all()
        conds.append(or_(*[and_(CmComment.platform == x.platform, CmComment.account_id == x.account_id,
                                CmComment.media_id == x.external_id) for x in vids]) if vids else false())
    if status_ == "todo":
        conds.append(CmComment.status == "new")
    elif status_ != "all":
        conds.append(CmComment.status == status_)
    if _agent_filter(agent) is not None:
        conds.append(_agent_filter(agent))
    pattern = paging.like(q)
    if pattern:
        from sqlalchemy import or_
        conds.append(or_(CmComment.text.ilike(pattern, escape="\\"), CmComment.author.ilike(pattern, escape="\\"),
                         CmComment.video_title.ilike(pattern, escape="\\")))
    kind = "dt" if sort == "recent" else "int"
    col = CmComment.published_at if sort == "recent" else CmComment.like_count
    key = paging.nulls_last(col, kind, order).label("_k")
    stmt = paging.apply(select(CmComment, key).where(*conds), key, kind, CmComment.id, order, cursor, limit)
    rows = paging.page(response, list((await db.execute(stmt)).all()), limit, lambda r: r[1], lambda r: r[0].id, cursor)
    comments = [c for c, _ in rows]
    items = await _with_flags(db, await _with_videos(db, [inbox.comment_out(c, names) for c in comments]))
    return await _with_keyword(db, items, comments)


class ReadIn(BaseModel):
    ids: Optional[list[int]] = Field(None, max_length=500)
    media: Optional[str] = Field(None, max_length=200)
    before: Optional[datetime] = None
    # Filtres d'étiquettes (mêmes sens que GET /inbox/comments) : « Tout marquer comme lu » sur un filtre.
    flags: Optional[str] = Field(None, max_length=500)
    no_flags: Optional[str] = Field(None, max_length=500)
    unclassified: bool = False
    unconfirmed: bool = False
    agent: Optional[Literal["done", "todo"]] = None


@router.post("/inbox/comments/read")
async def read_comments(request: Request, body: Optional[ReadIn] = None, org_id: Optional[int] = Query(None),
                        group_id: Optional[int] = Query(None),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """« Lu » : les commentaires « à traiter » du périmètre (barre de comptes) passent en `ignored` (affiché « Lu »),
    sur les seuls comptes où je peux agir. `ids` : ceux-là seulement ; `media` : une vidéo ; `before` : heure du
    chargement de la liste, un commentaire arrivé depuis reste à traiter. Une réponse en file pour la routine
    (`pending_action`) n'est jamais touchée. Jeton de service : le statut ne change pas, les commentaires pas encore
    « Traité MCP » le deviennent (agent_action skipped)."""
    from sqlalchemy import update
    body = body or ReadIn()
    service = _bearer(request) is not None
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await _tenant_index(db, tenant, group_id)
    editable = _actionable(tenant, accounts)
    if not editable:
        if accounts:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Votre niveau (Lecture seule) ne permet pas de marquer ces commentaires comme lus.")
        return {"count": 0}
    conds = [_account_filter(CmComment, editable), CmComment.status == "new", _no_pending()]
    if body.ids is not None:
        conds.append(CmComment.id.in_(body.ids or [-1]))
    if body.media:
        conds.append(_media_filter(body.media, editable))
    if body.before is not None:
        b = body.before
        if b.tzinfo is not None:
            b = b.astimezone(timezone.utc).replace(tzinfo=None)
        conds.append(CmComment.created_at <= b)
    conds += await cm_flags.filters(db, editable, flags=body.flags, no_flags=body.no_flags,
                                    unclassified_=body.unclassified, unconfirmed_=body.unconfirmed)
    if _agent_filter(body.agent) is not None:
        conds.append(_agent_filter(body.agent))
    now = utcnow()
    if service:
        values = dict(agent_processed_at=now, agent_processed_by=inbox.agent_client(), agent_action="skipped",
                      agent_note=None, updated_at=now)
        conds.append(CmComment.agent_processed_at.is_(None))
    else:
        values = dict(status="ignored", updated_at=now)
    res = await db.execute(update(CmComment).where(*conds).values(**values).execution_options(synchronize_session=False))
    await db.commit()
    return {"count": res.rowcount or 0}


@router.get("/inbox/videos")
async def inbox_videos(org_id: Optional[int] = Query(None), group_id: Optional[int] = Query(None),
                       limit: int = Query(50, ge=1, le=100),
                       flags: Optional[str] = Query(None, max_length=500), no_flags: Optional[str] = Query(None, max_length=500),
                       unclassified: bool = False, unconfirmed: bool = False,
                       agent: Optional[Literal["done", "todo"]] = Query(None),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Vue « Par vidéo » et tri « Un par un » : les vidéos du périmètre qui ont des commentaires à traiter, celle au
    commentaire le plus récent d'abord. `media` = clé à repasser à /inbox/comments et /inbox/comments/read.
    Filtres d'étiquettes : comme GET /inbox/comments (les compteurs ne comptent que les commentaires filtrés)."""
    from sqlalchemy import and_, or_
    from src.models.cm import CmVideo
    tenant = await _tenant(db, user, org_id)
    accounts, names = await _tenant_index(db, tenant, group_id)
    last = func.max(func.coalesce(CmComment.published_at, CmComment.created_at)).label("last")
    extra = await cm_flags.filters(db, accounts, flags=flags, no_flags=no_flags, unclassified_=unclassified,
                                   unconfirmed_=unconfirmed)
    if _agent_filter(agent) is not None:
        extra.append(_agent_filter(agent))
    rows = (await db.execute(
        select(CmComment.platform, CmComment.account_id, CmComment.media_id, func.count().label("n"), last,
               func.max(CmComment.video_title), func.max(CmComment.video_url))
        .where(_account_filter(CmComment, accounts), CmComment.status == "new", CmComment.media_id.is_not(None), *extra)
        .group_by(CmComment.platform, CmComment.account_id, CmComment.media_id)
        .order_by(last.desc(), CmComment.media_id).limit(limit))).all()
    found = {}
    if rows:
        vids = (await db.execute(select(CmVideo).where(or_(*[
            and_(CmVideo.platform == r[0], CmVideo.account_id == r[1], CmVideo.external_id == r[2]) for r in rows])))).scalars().all()
        found = {(v.platform, v.account_id, v.external_id): v for v in vids}
    out = []
    for p, a, m, n, at, title, url in rows:
        v = found.get((p, a, m))
        out.append({"media": f"{p}:{a}:{m}", "platform": p, "account_id": a, "account_name": names.get((p, a)),
                    "media_id": m, "new": n, "last_at": cm.iso(at), "video_id": v.id if v else None,
                    "title": (v.title if v and v.title else title), "thumbnail_url": v.thumbnail_url if v else None,
                    "url": (v.url if v and v.url else url), "published_at": cm.iso(v.published_at) if v else None})
    return out


@router.post("/inbox/sync")
async def sync_now(org_id: Optional[int] = Query(None), full: bool = Query(False),
                   db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Bouton « Relire » : relit tout de suite les vidéos récentes de chaque compte, et les vidéos en retard (nombre de
    commentaires de la plateforme au-dessus de celui de cm, quel que soit leur âge ; inbox.GAP_VIDEOS_PER_PASS au plus
    par compte). `full=1` (relecture complète, une fois, par une personne ou la routine) : relit entièrement les vidéos
    jamais relues de tous les comptes, inbox.FULL_VIDEOS_PER_CALL au plus par appel ; rappeler tant que `remaining` > 0
    (forme de la réponse : inbox.backfill). L'échec d'un compte n'arrête jamais les autres (`errors` : « plateforme:id »
    des comptes en échec)."""
    tenant = await _tenant(db, user, org_id)
    limiter, uid = (full_sync_limiter if full else sync_limiter), str(user.id)
    if not await limiter.check(uid):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Relecture déjà demandée récemment : réessayez dans quelques minutes.")
    accounts, _ = await _tenant_index(db, tenant)
    # Un compte en échec fait un rollback, qui expire tous les objets de la session : les comptes sont relus par leur
    # id, un par un (comme inbox.sync_due), et rien de ce qui précède n'est relu après.
    refs = []
    for p, a in accounts:
        known = platforms.find(p)
        if known is not None:
            refs.append((p, known.model, a.id))
    if full:
        return await inbox.backfill(db, [r for r in refs if platforms.get(r[0]).has_inbox])
    # Vidéos en retard : même durée au plus que la relecture complète, tous comptes (le reste au passage suivant de la
    # tâche planifiée) ; les vidéos récentes sont toujours relues (première page, 1 appel chacune).
    import time
    deadline = time.monotonic() + inbox.FULL_TIME_BUDGET
    total, notices, errors = 0, set(), []
    for p, model, acc_id in refs:
        try:
            a = await db.get(model, acc_id)
            if a is None:
                continue
            caps = inbox.capabilities(p, a)
            if caps["notice"] and not caps["read"]:
                notices.add(caps["notice"])
            if caps["read"] and caps["source"] == "api":
                total += await inbox.sync_account(db, p, a, force=True, gaps=True, deadline=deadline)
        except Exception as e:  # noqa: BLE001  (un compte en échec n'arrête pas les autres)
            await db.rollback()
            logger.info("cm : relecture des commentaires %s %s impossible (%s)", p, acc_id, type(e).__name__)
            errors.append(f"{p}:{acc_id}")
    return {"comments": total, "notices": sorted(notices), "errors": errors}


async def _comment(db: AsyncSession, user: User, comment_id: int, org_id: Optional[int]) -> tuple[CmComment, Tenant, object]:
    tenant = await _tenant(db, user, org_id)
    c = await db.get(CmComment, comment_id)
    same = c is not None and ((tenant.org_id and c.organization_id == tenant.org_id)
                              or (not tenant.org_id and c.owner_user_id == tenant.owner_user_id))
    if not same or not cm_access.account_allowed(tenant, c.platform, c.account_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commentaire introuvable")
    acc = await inbox.account_of(db, c.platform, c.account_id)
    return c, tenant, acc


@router.get("/inbox/comments/{comment_id}/thread")
async def comment_thread(comment_id: int, org_id: Optional[int] = Query(None),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Le fil d'un commentaire : le commentaire de départ puis toutes ses réponses, dans l'ordre."""
    c, tenant, _acc = await _comment(db, user, comment_id, org_id)
    root_ext = c.parent_external_id or c.external_id
    rows = (await db.execute(select(CmComment).where(
        CmComment.platform == c.platform, CmComment.account_id == c.account_id,
        (CmComment.external_id == root_ext) | (CmComment.parent_external_id == root_ext))
        .order_by(CmComment.published_at.asc().nulls_last(), CmComment.id))).scalars().all()
    names = (await _tenant_index(db, tenant))[1]
    return await _with_flags(db, await _with_videos(db, [inbox.comment_out(x, names) for x in rows]))


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=2200)


@router.post("/comments/{comment_id}/{action}")
async def comment_action(comment_id: int, action: Literal["reply", "hide", "private-reply", "ignore", "contacted", "reopen"],
                         request: Request, body: Optional[TextIn] = None, org_id: Optional[int] = Query(None),
                         db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    c, tenant, acc = await _comment(db, user, comment_id, org_id)
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, c.platform, c.account_id, "edit")      # rôle par groupe partagé
    service = _bearer(request) is not None
    if action in ("reply", "private-reply") and service \
            and await cm_flags.drawer_open(db, cm_flags.row_drawer(c)) \
            and await cm_flags.reply_mode_of(db, c.id) == "never":
        # Une routine ne répond jamais à un commentaire dont une étiquette dit « personne ne répond » ; un humain peut.
        # Tiroir fermé (porte) : la routine ne voit ni ne retire les étiquettes, la garde ne s'applique pas.
        raise cm_flags.http_error(cm_flags.FlagError("reply_blocked_by_flag"), status.HTTP_409_CONFLICT)
    names = (await _tenant_index(db, tenant))[1]
    if action == "ignore" and service:
        # Jeton de service : rien n'est envoyé, le statut ne change pas ; « Traité MCP » (passé).
        inbox.mark_agent(c, "skipped")
        await db.commit()
        return (await _with_flags(db, [inbox.comment_out(c, names)]))[0]
    if action in ("ignore", "contacted", "reopen"):
        if action == "reopen":
            await inbox.unhide(db, c, acc)      # masqué : de nouveau visible sur la plateforme
            if c.agent_action == "hidden":
                # Masqué par un agent (jeton de service) puis remis à traiter par une personne : plus « masqué » ; noté
                # « passé » par une personne pour que l'agent ne le masque pas de nouveau.
                inbox.mark_agent(c, "skipped", "human", note="unhidden", force=True)
        c.status = {"ignore": "ignored", "contacted": "contacted", "reopen": "new"}[action]
        if action == "contacted" and (c.author_id or c.author):
            # La personne est contactée : ses autres commentaires sur ce compte aussi.
            from sqlalchemy import update
            who = CmComment.author_id == c.author_id if c.author_id else CmComment.author == c.author
            await db.execute(update(CmComment).where(CmComment.platform == c.platform, CmComment.account_id == c.account_id,
                                                     who, CmComment.status == "new").values(status="contacted"))
        await db.commit()
        return (await _with_flags(db, [inbox.comment_out(c, names)]))[0]
    if action in ("reply", "private-reply") and not (body and body.text.strip()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Écrivez la réponse.")
    if acc is None:
        raise inbox.pending("tiktok")
    if not await reply_limiter.check(tenant.key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Beaucoup de réponses d'un coup : réessayez dans un moment.")
    kind = {"reply": "reply", "hide": "hide", "private-reply": "private_reply"}[action]
    c = await inbox.act(db, c, acc, kind, body.text.strip() if body else None, user.id, via="service" if service else None)
    return (await _with_flags(db, [inbox.comment_out(c, names)]))[0]


# --------------------------------------------------------------------------
# « Traité MCP » sans action (jeton de service, MCP, ou une personne)
# --------------------------------------------------------------------------

class AgentDoneIn(BaseModel):
    action: Literal["skipped"] = "skipped"
    note: Optional[str] = Field(None, max_length=200)


class AgentDoneItem(BaseModel):
    id: int
    note: Optional[str] = Field(None, max_length=200)


class AgentDoneBatch(BaseModel):
    items: list[AgentDoneItem] = Field(min_length=1, max_length=200)


def _agent_by(service: bool) -> str:
    return inbox.agent_client() if service else "human"


async def _home_tenant(db: AsyncSession, user: User, c: CmComment, cache: dict) -> Optional[Tenant]:
    """Tiroir ACTUEL du compte du commentaire (sinon le commentaire), résolu pour cette personne ; None : invisible."""
    from src.routers.tiktok import _tenant_of
    acc = await inbox.account_of(db, c.platform, c.account_id)
    home = c if acc is None else (acc if cm_flags.row_drawer(acc) == cm_flags.row_drawer(c) else None)
    if home is None:
        return None
    d = cm_flags.row_drawer(home)
    if d not in cache:
        cache[d] = await _tenant_of(db, user, home)
    t = cache[d]
    return t if t is not None and cm_access.account_allowed(t, c.platform, c.account_id) else None


@router.post("/inbox/comments/{comment_id}/agent-done")
async def agent_done(comment_id: int, request: Request, body: Optional[AgentDoneIn] = None,
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """« Traité MCP » sans action (rien n'est envoyé ; le statut ne change pas) : agent_action skipped, note libre.
    Jeton de service ou cookie (une personne qui dit à l'agent de ne pas y toucher). 409 own_comment."""
    body = body or AgentDoneIn()
    service = _bearer(request) is not None
    c = await db.get(CmComment, comment_id, populate_existing=True)
    tenant = await _home_tenant(db, user, c, {}) if c is not None else None
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commentaire introuvable")
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, c.platform, c.account_id, "edit")
    if cm_flags.is_own(c.platform, c.author, c.author_id, await cm_flags.own_identities(db, cm_flags.row_drawer(c))):
        raise cm_flags.http_error(cm_flags.FlagError("own_comment"), status.HTTP_409_CONFLICT)
    inbox.mark_agent(c, body.action, _agent_by(service), note=body.note)
    await db.commit()
    names = {(p, a.id): cm.account_name(p, a) for p, a in await cm.tenant_accounts(db, tenant)}
    return (await _with_flags(db, [inbox.comment_out(c, names)]))[0]


@router.post("/inbox/comments/agent-done")
async def agent_done_batch(body: AgentDoneBatch, request: Request, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_cm_user)):
    """« Traité MCP » en lot : chaque commentaire est résolu dans son tiroir et jugé à part. Résultat par commentaire :
    ok | not_found | forbidden | own_comment. Rejouable."""
    service = _bearer(request) is not None
    by = _agent_by(service)
    tenants: dict = {}
    idents: dict = {}
    out = []
    now = utcnow()
    for it in body.items:
        c = await db.get(CmComment, it.id, populate_existing=True)
        tenant = await _home_tenant(db, user, c, tenants) if c is not None else None
        if tenant is None:
            out.append({"id": it.id, "ok": False, "error": "not_found"})
            continue
        if not (cm_access.LEVEL.get(tenant.cm_role, 0) >= 1 and cm_access.can_edit_account(tenant, c.platform, c.account_id)):
            out.append({"id": it.id, "ok": False, "error": "forbidden"})
            continue
        d = cm_flags.row_drawer(c)
        if d not in idents:
            idents[d] = await cm_flags.own_identities(db, d)
        if cm_flags.is_own(c.platform, c.author, c.author_id, idents[d]):
            out.append({"id": it.id, "ok": False, "error": "own_comment"})
            continue
        inbox.mark_agent(c, "skipped", by, now, it.note)
        out.append({"id": it.id, "ok": True})
    await db.commit()
    return out


@router.get("/inbox/keyword")
async def keyword(word: Optional[str] = Query(None, min_length=2, max_length=40), rule_id: Optional[int] = Query(None),
                  org_id: Optional[int] = Query(None),
                  group_id: Optional[int] = Query(None), include_done: bool = False,
                  limit: int = Query(200, ge=1, le=500),
                  db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Une ligne par personne qui a écrit ce mot (ou l'un des mots de la règle `rule_id`), le plus récent d'abord,
    pour la contacter : réponse privée si possible, sinon lien vers son profil et message prêt à copier.
    Mot entier, sans tenir compte des majuscules ni des accents (BETA trouve « bêta »)."""
    tenant = await _tenant(db, user, org_id)
    accounts, names = await _tenant_index(db, tenant, group_id)
    r = None
    if rule_id is not None:
        r = await _rule(db, tenant, rule_id)
        words = r.words or []
        aimed = {_kw_key(x) for x in await kw.rule_accounts(db, r)}
        accounts = [(p, a) for p, a in accounts if (p, a.id) in aimed]
        trigger = kw.sql_trigger(r)
    else:
        words = kw.clean_words([word or "SHEET"])
        trigger = kw.sql_prefilter(words)
    if trigger is None or not accounts:
        return []
    conds = [_account_filter(CmComment, accounts), trigger, CmComment.parent_external_id.is_(None)]
    if not include_done:
        conds.append(CmComment.status.not_in(("contacted", "ignored", "hidden")))
        conds.append(CmComment.private_replied_at.is_(None))
        # Masqué par un agent (jeton de service : le statut reste « new ») : comme un masqué.
        conds.append(or_(CmComment.agent_action.is_(None), CmComment.agent_action != "hidden"))
    rows = (await db.execute(select(CmComment).where(*conds).order_by(CmComment.published_at.desc().nulls_last())
                             .limit(limit * 3))).scalars().all()
    flagged = await cm_flags.flagged_with(db, [c.id for c in rows], r.flags or []) if r is not None else set()
    keys = kw.rule_keys(r) if r is not None else []
    from src.services import cm_references as refs
    values = await refs.resolve(db, rows, keys) if keys else {}
    own = {(p, a.id): (getattr(a, "username", None) or "").lstrip("@").lower() for p, a in accounts}
    people: dict = {}
    for c in rows:
        hit = (c.id in flagged or kw.matches_rule(c.text, r)) if r is not None else kw.matches(c.text, words)
        if not hit or (c.author or "").lstrip("@").lower() == own.get((c.platform, c.account_id)):
            continue                                   # pas le mot (en mot entier), ou le compte lui-même
        k = (c.platform, c.author_id or c.author)
        if k in people:
            people[k]["count"] += 1
            continue
        caps = inbox.capabilities(c.platform, await inbox.account_of(db, c.platform, c.account_id)) if _has_inbox(c.platform) else {}
        within = c.published_at is not None and (utcnow() - c.published_at).days < inbox.PRIVATE_REPLY_DAYS
        people[k] = {**inbox.comment_out(c, names), "count": 1,
                     "can_private_reply": bool(caps.get("private_reply")) and within and not c.private_replied_at}
        if r is not None:
            # Message prêt à envoyer, rendu ici (pseudo sans @, références de la publication) ; missing_refs : rien
            # ne peut partir tant que ces références n'ont pas de valeur.
            vals = values.get(c.id, {})
            msgs = kw.usable(r.messages, c.author, vals, kw.DM_MAX)
            people[k]["message"] = msgs[0] if msgs else None
            people[k]["missing_refs"] = [] if msgs else kw.missing_refs(r.messages, vals)
        if len(people) >= limit:
            break
    return await _with_flags(db, await _with_videos(db, list(people.values())))


# --------------------------------------------------------------------------
# Réponses automatiques par mot-clé (services/cm_keywords.py)
# --------------------------------------------------------------------------

class RuleIn(BaseModel):
    words: list[str] = Field(default_factory=list, max_length=kw.MAX_WORDS)   # mots et/ou étiquettes (au moins un)
    match: Literal["word", "exact"] = "word"
    flags: list[str] = Field(default_factory=list, max_length=20)          # étiquettes qui déclenchent aussi la règle
    per_post: bool = False                                                  # une fois par personne ET par publication
    messages: list[str] = Field(min_length=1, max_length=kw.MAX_VARIANTS)      # variantes, une tirée au hasard
    public_replies: list[str] = Field(default_factory=list, max_length=kw.MAX_VARIANTS)
    public_replies_new: list[str] = Field(default_factory=list, max_length=kw.MAX_VARIANTS)   # premier contact
    accounts: list[str] = Field(default_factory=list, max_length=200)      # comptes cochés
    groups: list[int] = Field(default_factory=list, max_length=100)        # groupes de comptes (au moins un des deux)
    auto: bool = False


class RulePatch(BaseModel):
    words: Optional[list[str]] = Field(None, max_length=kw.MAX_WORDS)
    match: Optional[Literal["word", "exact"]] = None
    flags: Optional[list[str]] = Field(None, max_length=20)
    per_post: Optional[bool] = None
    messages: Optional[list[str]] = Field(None, min_length=1, max_length=kw.MAX_VARIANTS)
    public_replies: Optional[list[str]] = Field(None, max_length=kw.MAX_VARIANTS)
    public_replies_new: Optional[list[str]] = Field(None, max_length=kw.MAX_VARIANTS)
    accounts: Optional[list[str]] = Field(None, max_length=200)
    groups: Optional[list[int]] = Field(None, max_length=100)
    auto: Optional[bool] = None


def _has_inbox(platform: str) -> bool:
    """Plateforme à boîte de réception (tout sauf TikTok) ; inconnue : oui (comme l'ancien test `!= "tiktok"`)."""
    a = platforms.find(platform)
    return a is None or a.has_inbox


def _supports_keywords(platform: str) -> bool:
    """Mots-clés (réponses automatiques) : Instagram seulement (`supports_keywords`)."""
    a = platforms.find(platform)
    return a is not None and a.supports_keywords


def _kw_key(acc) -> tuple:
    """(plateforme, id) d'un compte visé par une règle (cm_keywords.rule_accounts : comptes Instagram)."""
    return platforms.by_model(type(acc)).name, acc.id


def _key(k: str) -> tuple:
    p, _, a = str(k).partition(":")
    return (p, int(a)) if a.isdigit() else (p, -1)


async def _targets(db: AsyncSession, r: CmKeywordRule) -> set:
    return {_kw_key(a) for a in await kw.rule_accounts(db, r)}


async def _visible(db: AsyncSession, tenant: Tenant, r: CmKeywordRule) -> bool:
    """Accès à tout l'espace : toutes ses règles. Accès partagé (groupes, comptes) : les règles qui visent au moins
    un de ses comptes ou de ses groupes (une règle sur d'autres comptes ne le regarde pas)."""
    if tenant.allowed is None:
        return True
    if set(r.groups or []) & set(tenant.group_ids or []):
        return True
    return bool(await _targets(db, r) & set(tenant.allowed))


async def _editable(db: AsyncSession, tenant: Tenant, r: CmKeywordRule) -> bool:
    """Modifier (ou couper, supprimer) une règle : la permission « mots-clés » sur tout ce qu'elle vise."""
    if not all(cm_access.can_keywords_group(tenant, int(g)) for g in r.groups or []):
        return False
    return all(cm_access.can_keywords(tenant, p, a) for p, a in await _targets(db, r))


async def _out(db: AsyncSession, tenant: Tenant, r: CmKeywordRule, stats: Optional[dict] = None) -> dict:
    out = kw.rule_out(r, stats)
    if tenant.allowed is not None:              # accès partagé : seulement ce qui lui est partagé
        out["accounts"] = [k for k in out["accounts"] if _key(k) in tenant.allowed]
        out["groups"] = [g for g in out["groups"] if g in (tenant.group_ids or [])]
    out["can_edit"] = await _editable(db, tenant, r)
    return out


async def _rule(db: AsyncSession, tenant: Tenant, rule_id: int, *, edit: bool = False) -> CmKeywordRule:
    r = await db.get(CmKeywordRule, rule_id)
    if r is None or (r.organization_id != tenant.org_id if tenant.org_id else r.owner_user_id != tenant.owner_user_id) \
            or not await _visible(db, tenant, r):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mot-clé introuvable")
    if edit and not await _editable(db, tenant, r):
        raise HTTPException(status.HTTP_403_FORBIDDEN, NO_KEYWORDS)
    return r


NO_KEYWORDS = ("Vous n'avez pas la permission de modifier les mots-clés de ces comptes : demandez-la à leur propriétaire "
               "(Partage, « Peut modifier les mots-clés »).")


async def _rule_accounts(db: AsyncSession, tenant: Tenant, keys: list[str]) -> list[str]:
    """Comptes Instagram cochés : de l'espace, et que je peux modifier."""
    accounts, _ = await _tenant_index(db, tenant)
    known = {f"{p}:{a.id}": (p, a.id) for p, a in accounts if _supports_keywords(p)}
    out = []
    for k in dict.fromkeys(str(x) for x in keys or []):
        if k not in known:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Compte inconnu pour ce mot-clé (Instagram seulement).")
        if not cm_access.can_keywords(tenant, *known[k]):
            raise HTTPException(status.HTTP_403_FORBIDDEN, NO_KEYWORDS)
        out.append(k)
    return out


async def _rule_groups(db: AsyncSession, tenant: Tenant, ids: list[int]) -> list[int]:
    """Groupes de comptes de l'espace ; accès partagé : seulement les groupes partagés avec moi."""
    from src.models.cm import CmGroup
    out = []
    for gid in dict.fromkeys(int(x) for x in ids or []):
        g = await db.get(CmGroup, gid)
        if g is None or (g.organization_id != tenant.org_id if tenant.org_id else g.owner_user_id != tenant.owner_user_id):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Groupe inconnu pour ce mot-clé.")
        if tenant.group_ids is not None and gid not in tenant.group_ids:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Ce groupe ne vous est pas partagé.")
        if not cm_access.can_keywords_group(tenant, gid):
            raise HTTPException(status.HTTP_403_FORBIDDEN, NO_KEYWORDS)
        out.append(gid)
    return out


def _check_target(r: CmKeywordRule) -> None:
    if not (r.accounts or r.groups):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Choisissez les comptes ou les groupes de comptes où ce mot-clé s'applique.")


def _check_messages(items: list[str]) -> list[str]:
    out = kw.clean_variants(items, 1000)
    if not out:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Écrivez le message privé.")
    return out


def _check_words(words: list[str]) -> list[str]:
    return kw.clean_words(words)


def _check_trigger(r: CmKeywordRule) -> None:
    if not (r.words or r.flags):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Écrivez au moins un mot (2 lettres ou plus) ou choisissez une étiquette.")


async def _check_flags(db: AsyncSession, tenant: Tenant, keys: list[str]) -> list[str]:
    """Étiquettes qui déclenchent la règle : du catalogue de l'espace (système ou du tiroir, actives ou proposées)."""
    out = [k for k in dict.fromkeys(str(x or "").strip().lower() for x in keys or []) if k]
    if not out:
        return []
    await cm_flags.ensure_system_flags(db)
    known = {f.key for f, _t in await cm_flags.catalog(db, tenant, statuses=cm_flags.LIVE)}
    for k in out:
        if k not in known:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "unknown_flag", "key": k[:40],
                                                              "message": f"Étiquette inconnue pour ce mot-clé : {k[:40]}."})
    return out


async def _check_references(db: AsyncSession, tenant: Tenant, r: CmKeywordRule) -> None:
    """Chaque {cle} des messages : « pseudo » ou une référence de l'espace (400 unknown_reference)."""
    from src.services import cm_references as refs
    try:
        await refs.check_templates(db, refs.drawer_of(tenant),
                                   [*(r.messages or []), *(r.public_replies or []), *(r.public_replies_new or [])])
    except refs.RefError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": e.code, "key": e.key, "message": e.message})


@router.get("/inbox/keyword-rules")
async def list_rules(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    rules = [r for r in (await db.execute(select(CmKeywordRule).where(tenant.where(CmKeywordRule)).order_by(CmKeywordRule.id))).scalars().all()
             if await _visible(db, tenant, r)]
    st = await kw.stats(db, [r.id for r in rules])
    return [await _out(db, tenant, r, st.get(r.id)) for r in rules]


@router.get("/inbox/keyword-targets")
async def keyword_targets(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ce que je peux viser dans un mot-clé de cet espace : comptes Instagram et groupes (permission « mots-clés »)."""
    from src.models.cm import CmGroup
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await _tenant_index(db, tenant)
    groups = (await db.execute(select(CmGroup.id).where(tenant.where(CmGroup)))).scalars().all()
    return {"accounts": [f"{p}:{a.id}" for p, a in accounts if _supports_keywords(p) and cm_access.can_keywords(tenant, p, a.id)],
            "groups": [g for g in groups if cm_access.group_allowed(tenant, g) and cm_access.can_keywords_group(tenant, g)]}


@router.post("/inbox/keyword-rules", status_code=201)
async def create_rule(body: RuleIn, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "edit")
    n = (await db.execute(select(func.count()).select_from(CmKeywordRule).where(tenant.where(CmKeywordRule)))).scalar_one()
    if n >= kw.MAX_RULES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{kw.MAX_RULES} mots-clés au plus.")
    r = CmKeywordRule(organization_id=tenant.org_id, owner_user_id=None if tenant.org_id else tenant.owner_user_id,
                      words=_check_words(body.words), match=body.match, flags=await _check_flags(db, tenant, body.flags),
                      per_post=body.per_post, messages=_check_messages(body.messages),
                      public_replies=kw.clean_variants(body.public_replies, 300),
                      public_replies_new=kw.clean_variants(body.public_replies_new, 300),
                      accounts=await _rule_accounts(db, tenant, body.accounts), groups=await _rule_groups(db, tenant, body.groups),
                      auto=body.auto, created_by_user_id=user.id)
    _check_trigger(r)
    _check_target(r)
    await _check_references(db, tenant, r)
    db.add(r)
    await db.commit()
    return await _out(db, tenant, r)


@router.patch("/inbox/keyword-rules/{rule_id}")
async def update_rule(rule_id: int, body: RulePatch, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    r = await _rule(db, tenant, rule_id, edit=True)
    if body.words is not None:
        r.words = _check_words(body.words)
    if body.match is not None:
        r.match = body.match
    if body.flags is not None:
        r.flags = await _check_flags(db, tenant, body.flags)
    if body.per_post is not None:
        r.per_post = body.per_post
    if body.messages is not None:
        r.messages = _check_messages(body.messages)
    if body.public_replies is not None:
        r.public_replies = kw.clean_variants(body.public_replies, 300)
    if body.public_replies_new is not None:
        r.public_replies_new = kw.clean_variants(body.public_replies_new, 300)
    if body.accounts is not None:
        r.accounts = await _rule_accounts(db, tenant, body.accounts)
    if body.groups is not None:
        r.groups = await _rule_groups(db, tenant, body.groups)
    _check_trigger(r)
    _check_target(r)
    if body.messages is not None or body.public_replies is not None or body.public_replies_new is not None:
        # Seulement quand les messages changent : une règle d'avant les références dont un message cite un {mot}
        # inconnu se coupe (« Auto ») ou change de mots sans qu'on doive d'abord corriger ce message.
        await _check_references(db, tenant, r)
    if body.auto is not None:
        r.auto = body.auto
    r.created_by_user_id = r.created_by_user_id or user.id
    await db.commit()
    return await _out(db, tenant, r, (await kw.stats(db, [r.id])).get(r.id))


@router.delete("/inbox/keyword-rules/{rule_id}")
async def delete_rule(rule_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    await db.delete(await _rule(db, tenant, rule_id, edit=True))
    await db.commit()
    return {"ok": True}


@router.get("/inbox/keyword-rules/{rule_id}/sends")
async def rule_sends(rule_id: int, org_id: Optional[int] = Query(None), limit: int = Query(100, ge=1, le=500),
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Historique des envois automatiques de ce mot-clé (le plus récent d'abord)."""
    tenant = await _tenant(db, user, org_id)
    r = await _rule(db, tenant, rule_id)
    rows = (await db.execute(select(CmKeywordSend, CmComment.text).outerjoin(CmComment, CmComment.id == CmKeywordSend.comment_id)
                             .where(CmKeywordSend.rule_id == r.id).order_by(CmKeywordSend.sent_at.desc()).limit(limit))).all()
    if tenant.allowed is not None:              # accès partagé : les envois de ses comptes seulement
        rows = [(x, text) for x, text in rows if (x.platform, x.account_id) in tenant.allowed]
    return [{"id": x.id, "author": x.author, "comment_id": x.comment_id, "comment": text, "account": f"{x.platform}:{x.account_id}",
             "sent_at": cm.iso(x.sent_at), "error": x.error, "first_contact": x.first_contact, "scope": x.scope_key or None,
             "tracking_code": x.tracking_code}
            for x, text in rows]


@router.get("/inbox/keyword-rules/{rule_id}/preview")
async def rule_preview(rule_id: int, org_id: Optional[int] = Query(None), limit: int = Query(100, ge=1, le=500),
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Ce que la règle enverrait MAINTENANT (même calcul que l'envoi automatique, qu'elle soit « Auto » ou non) :
    `will_send` [{commentaire, message rendu}], et `skipped` [{commentaire, reason}] : missing_reference:<clé> (la
    publication n'a pas cette référence), reply_never (étiquette « personne ne répond »), already_sent (déjà envoyé à
    cette personne, pour cette publication si per_post). Rien n'est envoyé."""
    tenant = await _tenant(db, user, org_id)
    r = await _rule(db, tenant, rule_id)
    res = await kw.scan(db, r, limit)
    names = (await _tenant_index(db, tenant))[1]
    allowed = tenant.allowed

    def keep(c) -> bool:
        return allowed is None or (c.platform, c.account_id) in allowed
    send = [{**inbox.comment_out(c, names), "message": msg} for c, _a, _v, msg in res.ok if keep(c)]
    skipped = [{**inbox.comment_out(c, names), "reason": why} for c, why in res.skipped if keep(c)]
    return {"rule_id": r.id, "auto": bool(r.auto), "will_send": send, "skipped": skipped}


# --------------------------------------------------------------------------
# Messages privés : Instagram (instagram_business_manage_messages) et Messenger des Pages Facebook (pages_messaging).
# `platform` : instagram (défaut, anciens clients) | facebook.
# --------------------------------------------------------------------------

# Plateformes à messages privés (`supports_dm`), ordre du registre : instagram, facebook. Literal["instagram",
# "facebook"] construit depuis le registre : mêmes valeurs, même ordre, même schéma OpenAPI et mêmes 422.
_DM = tuple(a for a in platforms.ALL if a.supports_dm)
DmPlatform = Literal[tuple(a.name for a in _DM)]  # type: ignore[valid-type]


def _dm_errors() -> tuple:
    """Erreurs des clients des plateformes à messages (InstagramError, FacebookError), relues à l'appel."""
    return tuple(a.error_class for a in _DM)


async def _dm_account(db: AsyncSession, tenant: Tenant, account_id: int, platform: str = "instagram"):
    adapter = platforms.get(platform)
    acc = await db.get(adapter.model, account_id)
    if acc is None or acc.revoked_at is not None or not cm_access._same_tenant(acc, tenant) \
            or not cm_access.account_allowed(tenant, platform, acc.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    adapter.dm_check(acc)     # permission « messages » (et mode routine pour Instagram) : sinon inbox.pending(…)
    return acc


async def _ig_account(db: AsyncSession, tenant: Tenant, account_id: int) -> InstagramAccount:
    return await _dm_account(db, tenant, account_id, "instagram")


def _me(platform: str, acc) -> str:
    return platforms.get(platform).dm_self_id(acc)


def _live_ids(platform: str, acc) -> list[str]:
    return platforms.get(platform).dm_live_ids(acc)


async def _dm_token(db: AsyncSession, platform: str, acc) -> str:
    """Jeton des LECTURES de messages (l'envoi prend le sien dans dm_send)."""
    try:
        return await platforms.get(platform).valid_token(db, acc)
    except tuple(a.reconnect_class for a in _DM):
        raise HTTPException(status.HTTP_409_CONFLICT, "Compte à reconnecter (page Comptes).")


@router.get("/inbox/conversations")
async def conversations(account_id: int, org_id: Optional[int] = Query(None), platform: DmPlatform = "instagram",
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    acc = await _dm_account(db, tenant, account_id, platform)
    token = await _dm_token(db, platform, acc)
    me = _me(platform, acc)
    adapter = platforms.get(platform)
    try:
        convs = await adapter.dm_conversations(token, me)
    except _dm_errors() as e:
        if e.code == "scope_missing":
            raise inbox.pending(adapter.dm_pending_code)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, e.describe())
    out = []
    for cv in convs:
        others = [p for p in ((cv.get("participants") or {}).get("data") or []) if str(p.get("id")) != me]
        other = others[0] if others else {}
        last = ((cv.get("messages") or {}).get("data") or [{}])[0]
        out.append({"id": cv.get("id"), "with": other.get("username") or other.get("name"),
                    "with_id": other.get("id"), "updated_at": cv.get("updated_time"),
                    "last": last.get("message"), "last_from_me": str((last.get("from") or {}).get("id")) == me})
    return out


@router.get("/inbox/conversations/{conversation_id}")
async def conversation(conversation_id: str, account_id: int, org_id: Optional[int] = Query(None),
                       platform: DmPlatform = "instagram",
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    acc = await _dm_account(db, tenant, account_id, platform)
    token = await _dm_token(db, platform, acc)
    me = _me(platform, acc)
    adapter = platforms.get(platform)
    try:
        msgs = await adapter.dm_messages(token, conversation_id)
    except _dm_errors() as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, e.describe())
    from src.services import ig_live
    other = next((str((m.get("from") or {}).get("id")) for m in msgs
                  if (m.get("from") or {}).get("id") and str((m.get("from") or {}).get("id")) != me), None)
    seen = await ig_live.seen_at(_live_ids(platform, acc), other) if adapter.dm_read_receipts else None
    return {"seen_at": seen or None, "messages": [{"id": m.get("id"), "text": m.get("message"), "at": m.get("created_time"),
                          "from_me": str((m.get("from") or {}).get("id")) == me,
                          "from": (m.get("from") or {}).get("username") or (m.get("from") or {}).get("name")} for m in msgs],
            "can_write": inbox.dm_window_open(msgs, me)}


def _supports_dm(platform: str) -> bool:
    a = platforms.find(platform)
    return a is not None and a.supports_dm


@router.get("/inbox/unread")
async def unread(off: Optional[str] = Query(None, max_length=4000), org_id: Optional[int] = Query(None),
                 db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Compteur de l'onglet Commentaires : commentaires « à traiter » + messages privés non lus.
    `off` : réglages de notifications coupés sur cet appareil (« comments », « messages », ou par compte
    « instagram:9:messages »), séparés par des virgules : ces comptes ne comptent pas."""
    from src.models.cm_notifications import CmNotification
    muted = {x.strip() for x in (off or "").split(",") if x.strip()}
    tenant = await _tenant(db, user, org_id)
    accounts, _ = await _tenant_index(db, tenant)
    keep = [(p, a) for p, a in accounts if f"{p}:{a.id}:comments" not in muted]
    comments = 0
    if "comments" not in muted and keep:
        comments = (await db.execute(select(func.count()).select_from(CmComment).where(
            _account_filter(CmComment, keep), CmComment.status == "new"))).scalar_one()
    messages = 0
    if "messages" not in muted:
        rows = (await db.execute(select(CmNotification.data).where(
            CmNotification.user_id == user.id, CmNotification.kind == "messages",
            CmNotification.read_at.is_(None)).limit(500))).scalars().all()
        allowed = {(p, a.id) for p, a in accounts if _supports_dm(p)}
        # Notification sans plateforme (anciennes, d'avant Messenger) : Instagram.
        messages = sum(1 for d in rows if ((d or {}).get("platform") or "instagram", (d or {}).get("account_id")) in allowed
                       and f"{(d or {}).get('platform') or 'instagram'}:{(d or {}).get('account_id')}:messages" not in muted)
    return {"comments": comments, "messages": messages, "total": comments + messages}


@router.post("/inbox/messages/seen")
async def messages_seen(account_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                        user: User = Depends(get_cm_user)):
    """Onglet Messages ouvert : les notifications de messages privés (de ce compte) passent en lues."""
    from sqlalchemy import update
    from src.models.cm_notifications import CmNotification
    rows = (await db.execute(select(CmNotification).where(
        CmNotification.user_id == user.id, CmNotification.kind == "messages", CmNotification.read_at.is_(None)))).scalars().all()
    for n in rows:
        if account_id is None or (n.data or {}).get("account_id") == account_id:
            n.read_at = utcnow()
    await db.commit()
    return {"ok": True}


_subscribed: set[tuple] = set()


@router.get("/inbox/wait")
async def wait_messages(account_id: int, since: float = 0.0, org_id: Optional[int] = Query(None),
                        platform: DmPlatform = "instagram",
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Attente longue (25 s au plus) : rend dès qu'un message privé arrive sur ce compte (webhook Meta).
    `since` = valeur `at` de la réponse précédente (0 au début : rend tout de suite l'heure actuelle)."""
    from src.services import ig_live
    tenant = await _tenant(db, user, org_id)
    acc = await _dm_account(db, tenant, account_id, platform)
    ids = _live_ids(platform, acc)
    if (platform, acc.id) not in _subscribed:    # abonnement de l'app aux webhooks du compte, une fois par process
        _subscribed.add((platform, acc.id))
        try:
            await platforms.get(platform).dm_subscribe(db, acc)
        except Exception as e:  # noqa: BLE001 - le direct est un plus : l'attente marche quand même
            logger.info("Instagram : abonnement webhook messages impossible (compte %s) : %s", acc.id, getattr(e, "code", type(e).__name__))
    await db.close()   # ne garde pas de connexion pendant l'attente
    if since <= 0:
        return {"at": max(await ig_live.last(ids), time.time()), "changed": False}
    at = await ig_live.wait(ids, since)
    return {"at": max(at, since), "changed": at > since}


class AttachmentIn(BaseModel):
    """Pièce jointe par lien (Instagram la télécharge) : image, ou fichier (PDF)."""
    type: Literal["image", "file"]
    url: str = Field(min_length=9, max_length=2000, pattern=r"^https://\S+$")


class SendIn(BaseModel):
    """Exactement l'un des deux : `text` ou `attachment` (422 sinon)."""
    text: Optional[str] = Field(None, max_length=1000)
    attachment: Optional[AttachmentIn] = None
    recipient_id: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _one_of(self):
        has_text = bool(self.text and self.text.strip())
        if has_text == (self.attachment is not None):
            raise ValueError("Exactement l'un des deux : text ou attachment.")
        if not has_text:
            self.text = None
        return self


async def _send(db: AsyncSession, tenant: Tenant, platform: str, acc, conversation_id: str, body: SendIn) -> dict:
    """Limite de débit, puis `dm_send` de la plateforme : jeton, fenêtre de 24 h (409 ; Messenger : messaging_type
    RESPONSE), envoi (502), signal ig_live aux autres onglets / appareils ouverts. Pièce jointe : Instagram seulement."""
    if body.attachment is not None and platform != "instagram":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "attachment_unsupported",
                                                          "message": "Pièce jointe : Instagram seulement."})
    if not await reply_limiter.check(tenant.key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Beaucoup de messages d'un coup : réessayez dans un moment.")
    extra = {"attachment": body.attachment.model_dump()} if body.attachment is not None else {}
    mid = await platforms.get(platform).dm_send(db, acc, conversation_id, body.recipient_id, body.text or "", **extra)
    return {"ok": True, "message_id": mid}


@router.post("/inbox/conversations/{conversation_id}/send")
async def send(conversation_id: str, body: SendIn, account_id: int, org_id: Optional[int] = Query(None),
               platform: DmPlatform = "instagram",
               db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "edit")
    acc = await _dm_account(db, tenant, account_id, platform)
    cm_access.require_account(tenant, platform, acc.id, "edit")
    return await _send(db, tenant, platform, acc, conversation_id, body)


# --------------------------------------------------------------------------
# Routine : messages privés par id de la personne et commentaire d'appel sous ses propres publications
# (docs/CM_ROUTINES.md, « Messages privés et commentaire d'appel (routine) »). Instagram seulement.
# --------------------------------------------------------------------------

def _instagram_only(platform: str) -> None:
    if platform != "instagram":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "platform_unsupported",
                                                          "message": "Instagram seulement."})


# Ids placés dans le chemin des appels Graph (ou dans leur filtre de personne) : jamais d'espace, de « / » ou de « ? »
# (sinon autre nœud / autres paramètres avec le jeton du compte ; vide après strip = filtre ignoré). Instagram : chiffres.
IG_USER_ID = r"^[0-9]+$"
IG_MEDIA_ID = r"^[0-9A-Za-z_]+$"


class SendToIn(SendIn):
    recipient_id: str = Field(min_length=1, max_length=100, pattern=IG_USER_ID)


@router.get("/inbox/dm/lookup")
async def dm_lookup(account_id: int, user_id: str = Query(min_length=1, max_length=100, pattern=IG_USER_ID),
                    platform: str = Query("instagram", max_length=30), org_id: Optional[int] = Query(None),
                    db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Conversation du compte avec la personne `user_id` (id Instagram, `author_id` d'un commentaire) :
    {conversation_id, messages (du plus ancien au plus récent, 50 au plus), can_write (24 h), follows}."""
    _instagram_only(platform)
    tenant = await _tenant(db, user, org_id)
    acc = await _ig_account(db, tenant, account_id)       # 404 hors périmètre ; voir = voir le compte
    return await platforms.get("instagram").dm_lookup(db, acc, user_id)


@router.post("/inbox/dm/send")
async def dm_send_to(body: SendToIn, account_id: int, platform: str = Query("instagram", max_length=30),
                     org_id: Optional[int] = Query(None),
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Message privé par id de la personne (sans id de conversation) : mêmes limite de débit, fenêtre de 24 h et
    erreurs que POST /inbox/conversations/{id}/send → {message_id}."""
    _instagram_only(platform)
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "edit")
    acc = await _ig_account(db, tenant, account_id)
    cm_access.require_account(tenant, "instagram", acc.id, "edit")
    if not await reply_limiter.check(tenant.key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Beaucoup de messages d'un coup : réessayez dans un moment.")
    mid = await platforms.get("instagram").dm_send_to(
        db, acc, body.recipient_id, body.text, body.attachment.model_dump() if body.attachment else None)
    return {"message_id": mid}


class MediaCommentIn(BaseModel):
    media_id: str = Field(min_length=1, max_length=100, pattern=IG_MEDIA_ID)
    text: str = Field(min_length=1, max_length=2200)
    pin: bool = False


@router.post("/inbox/media/comment")
async def media_comment(body: MediaCommentIn, account_id: int, platform: str = Query("instagram", max_length=30),
                        org_id: Optional[int] = Query(None),
                        db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    """Commentaire de premier niveau du compte sous sa propre publication (commentaire d'appel), épinglé si `pin` et
    si Instagram l'accepte → {id, pinned}. Enregistré comme écrit par le compte : jamais à traiter."""
    _instagram_only(platform)
    if not body.text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"code": "empty_text", "message": "Écrivez le commentaire."})
    tenant = await _tenant(db, user, org_id)
    cm_access.require(tenant, "edit")
    acc = await db.get(InstagramAccount, account_id)
    if acc is None or acc.revoked_at is not None or not cm_access._same_tenant(acc, tenant) \
            or not cm_access.account_allowed(tenant, "instagram", acc.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    cm_access.require_account(tenant, "instagram", acc.id, "edit")
    caps = inbox.capabilities("instagram", acc)
    if caps["source"] != "api":
        raise inbox.pending("routine_api")
    if not caps["reply"]:
        raise inbox.pending("reconnect_ig" if caps.get("reconnect") else "comments_ig")
    if not await reply_limiter.check(tenant.key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Beaucoup de réponses d'un coup : réessayez dans un moment.")
    return await platforms.get("instagram").comment_own_media(db, acc, body.media_id, body.text.strip(), body.pin)


# --------------------------------------------------------------------------
# Routine : remonter les commentaires, exécuter les actions demandées dans cm
# --------------------------------------------------------------------------

class RoutineComments(BaseModel):
    org_id: Optional[int] = None
    username: str = Field(min_length=1, max_length=60)
    items: list[dict] = Field(default_factory=list, max_length=1000)


@router.post("/routine/comments")
async def routine_comments(body: RoutineComments, db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    """Commentaires lus par la routine (un compte Instagram, n'importe quel mode) :
    [{id, media_id, parent_id?, username, user_id?, text, like_count, timestamp, video_title?, video_url?}]."""
    tenant = await _tenant(db, user, body.org_id)
    acc = (await db.execute(select(InstagramAccount).where(
        tenant.where(InstagramAccount), InstagramAccount.revoked_at.is_(None),
        func.lower(InstagramAccount.username) == body.username.strip().lstrip("@").lower()))).scalars().first()
    # Tiroir partagé (jeton de service d'une personne invitée) : seulement les comptes de ses groupes partagés.
    if acc is None or not cm_access.account_allowed(tenant, "instagram", acc.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte Instagram inconnu parmi vos comptes.")
    cm_access.require_account(tenant, "instagram", acc.id, "edit")
    return {"saved": await inbox.ingest_routine(db, acc, body.items)}


@router.get("/routine/actions")
async def routine_actions(org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_routine_user)):
    """Réponses / masquages / réponses privées demandés dans cm pour les comptes gérés par la routine."""
    tenant = await _tenant(db, user, org_id)
    # Routine : Instagram seul.
    stmt = select(CmComment, InstagramAccount).join(InstagramAccount, InstagramAccount.id == CmComment.account_id).where(
        CmComment.platform == "instagram", tenant.where(CmComment), not_(_no_pending()))
    allowed = getattr(tenant, "allowed", None)
    if allowed is not None:            # tiroir partagé : seulement les comptes des groupes partagés
        stmt = stmt.where(CmComment.account_id.in_([a for p, a in allowed if p == "instagram"] or [-1]))
    rows = (await db.execute(stmt.order_by(CmComment.updated_at).limit(100))).all()
    # Réponse demandée par le jeton de service sur un commentaire passé depuis en « never » (étiquette posée ou
    # étiquette passée en « never ») : annulée, jamais livrée (services/cm_flags.block_service_reply).
    gates: dict = {}
    blocked = set()
    for c, _a in rows:
        if cm_flags.service_reply(c) and await cm_flags.drawer_open(db, cm_flags.row_drawer(c), gates) \
                and await cm_flags.reply_mode_of(db, c.id) == "never":
            await cm_flags.block_queued_reply(db, c)
            blocked.add(c.id)
    if blocked:
        await db.commit()
        rows = [(c, a) for c, a in rows if c.id not in blocked]
    return [{"id": c.id, "username": a.username, "account": cm.account_slug("instagram", a), "comment_id": c.external_id, "media_id": c.media_id,
             "author": c.author, "type": (c.pending_action or {}).get("type"), "text": (c.pending_action or {}).get("text"),
             "via": (c.pending_action or {}).get("via")}
            for c, a in rows]


class ActionDone(BaseModel):
    ok: bool = True
    error: Optional[str] = Field(None, max_length=500)


@router.post("/routine/actions/{comment_id}/done")
async def routine_action_done(comment_id: int, body: ActionDone, org_id: Optional[int] = Query(None),
                              db: AsyncSession = Depends(get_db), user: User = Depends(get_routine_user)):
    tenant = await _tenant(db, user, org_id)
    c = await db.get(CmComment, comment_id)
    if c is None or not ((tenant.org_id and c.organization_id == tenant.org_id)
                         or (not tenant.org_id and c.owner_user_id == tenant.owner_user_id)) \
            or not cm_access.account_allowed(tenant, c.platform, c.account_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commentaire introuvable")
    cm_access.require_account(tenant, c.platform, c.account_id, "edit")
    act = c.pending_action or {}
    if not act:
        return {"ok": True}
    if body.ok:
        inbox.done(c, act.get("type"), act.get("text"), act.get("by"), utcnow(), via=act.get("via"))
    else:
        # Rien n'est parti : « Traité MCP » de l'agent retiré (le commentaire revient dans agent=todo), envoi d'une
        # règle de mot-clé noté en échec (état « failed », pas « sent »).
        await inbox.cancel_queued(db, c, body.error or "Échec côté routine")
    await db.commit()
    return {"ok": True}

