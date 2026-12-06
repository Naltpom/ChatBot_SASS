"""Source `url` de `content.post.publish`, aiguillée par `content` : le fichier d'une vidéo, d'une image ou d'une
story est téléchargé en tâche de fond depuis `media_url` (`cm_post_download`) dans une publication en réception
(`cm_post_receive`), programmée à la reprise de l'étape, qui attend en `waiting` entre deux lectures.

- Premier passage : adresse jugée sans réseau (`url_refused:<raison>`), publication de l'étape retrouvée par sa
  référence, puis compte, cible et `cm_post_ready.plan` (Drive, refus de l'adaptateur) avant tout téléchargement,
  puis création et départ. Trop d'envois en cours : nouvel essai au tick suivant pendant `DOWNLOAD_MAX_MIN`, puis
  `quota`.
- Reprise toutes les `POLL` : fichier reçu, `finish` (objets produits notés dans sa transaction), sauf s'il ne
  reste aucune cible en brouillon (publication supprimée, `removed`) ; transfert en échec, publication supprimée et
  raison de la ligne ; signe de vie figé depuis `STALE`, un seul nouveau départ, si le premier départ date de moins
  de `DOWNLOAD_MAX_MIN` - `STALE` ; sinon, ou au-delà de `DOWNLOAD_MAX_MIN` + `STALE` depuis le premier départ,
  `download_failed:timeout`. Publication supprimée, ou annulée (personne, Composer, ménage des envois : fichier déjà
  effacé) pendant l'attente : `removed`, sans y toucher.
- Lectures dans la session du moteur ; création, fin, suppression et nouveau départ dans une session à part
  (`AsyncSessionLocal`) : ces écritures commitent ou annulent leur transaction, ce qui expirerait les objets du moteur.
- L'adresse n'est lue que dans les paramètres rendus de l'étape : ni `again`, ni les sorties ne la portent.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Awaitable, Callable, Optional

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm import (
    POST_CANCELLED, POST_KIND_IMAGE, POST_KIND_STORY, POST_KIND_VIDEO, POST_RECEIVING, T_DRAFT, CmPost, CmTarget,
)
from src.models.cm_chain import CmChainProduced
from src.models.cm_post_download import CmPostDownload
from src.services import cm_bricks as b
from src.services import cm_post_ready, cm_post_receive
from src.services.bricks import content_publish as publish
from src.services.cm_chain_vars import iso, parse_iso
from src.services.cm_post_create import CAPTION_MAX, TITLE_MAX, PostCreateError, TargetSpec
from src.services.cm_post_download import DOWNLOAD_MAX_MIN, STALE, accept_for, start
from src.services.safe_fetch import check_download_url

R = b.Reason
SOURCE = "url"
URL_MAX = 2000
KINDS = (POST_KIND_VIDEO, POST_KIND_IMAGE, POST_KIND_STORY)
POLL = timedelta(seconds=60)
MAX_WAIT = timedelta(minutes=DOWNLOAD_MAX_MIN)
TIMEOUT = "download_failed:timeout"
UNKNOWN_FAILURE = "download_failed:unreachable"
NOT_A_FILE = "Une adresse de fichier se publie en vidéo, en image ou en story."

PARAMS = {
    "media_url": {"type": "string", "maxLength": URL_MAX, "title": "Adresse du fichier", "title_en": "File URL",
                  "x-show-if": {"source": SOURCE}},
}
REQUIRED = ["media_url"]

Checked = tuple[TargetSpec, str, str]


def validate(params: dict) -> Optional[tuple[str, str]]:
    """Refus de `content_publish.validate`, puis une nature qui ne se télécharge pas (texte, carrousel)."""
    refused = publish.validate(params)
    if refused:
        return refused
    kind = params.get("kind")
    if params.get("source") == SOURCE and isinstance(kind, str) and kind not in KINDS:
        return "kind", NOT_A_FILE
    return None


def _platform(params: dict) -> dict:
    return {"target.platform": params.get("platform")}


def _url_refused(params: dict) -> Optional[b.Outcome]:
    reason = check_download_url(params.get("media_url"))
    return b.Outcome("failed", f"url_refused:{reason}", _platform(params)) if reason else None


async def _checked(ctx: b.RunContext, params: dict) -> tuple[Optional[Checked], Optional[b.Outcome]]:
    """Contrôles de la brique avant ceux de `cm_post_ready`, sans rien écrire : cible, titre et légende."""
    if params.get("kind") not in KINDS:
        return None, b.Outcome("failed", R.INVALID, {**_platform(params), "message": NOT_A_FILE})
    account_id, refused = await publish.editable_account(ctx, params.get("platform"), params.get("account"))
    if refused:
        return None, refused
    spec, refused = await publish.target_spec(ctx, params, account_id)
    if refused:
        return None, refused
    title, caption = str(params.get("title") or ""), str(params.get("caption") or "")
    if len(title) > TITLE_MAX or len(caption) > CAPTION_MAX:
        return None, b.Outcome("failed", R.INVALID, _platform(params))
    return (spec, title, caption), None


async def dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    """Adresse jugée sans résolution DNS, puis `cm_post_ready.verify` avec la nature du bloc : rien n'est créé ni
    téléchargé."""
    refused = _url_refused(params)
    if refused:
        return refused
    checked, refused = await _checked(ctx, params)
    if refused:
        return refused
    spec, title, caption = checked
    try:
        plan = await cm_post_ready.verify(ctx.db, ctx.tenant, ctx.owner, title=title, caption=caption, targets=[spec],
                                          kind=params["kind"])
    except HTTPException as e:
        return publish.refusal(e, params["platform"])
    t, options, at = plan.planned[0]
    return b.Outcome("ok", None, publish.output_of(None, None, None, t.platform, t.account_id, at, options))


def _waiting(params: dict, post_id: int, ref: Optional[str], first: datetime, attempts: int) -> b.Outcome:
    output = {"until": iso(utcnow() + POLL), **_platform(params), "post.id": post_id, "post.ref": ref}
    return b.Outcome("waiting", None, output, again={"post_id": post_id, "started_at": iso(first)},
                     attempts=attempts)


def _busy(params: dict, since: Optional[str]) -> b.Outcome:
    """Trop d'envois en cours dans l'espace : l'étape réessaie au tick suivant, `DOWNLOAD_MAX_MIN` au plus."""
    now = utcnow()
    first = parse_iso(since) if since else now
    if now - first >= MAX_WAIT:
        return b.Outcome("skipped", R.QUOTA, {**_platform(params), "message": cm_post_receive.RECEIVING_BUSY})
    return b.Outcome("waiting", None, {"until": iso(now + POLL), **_platform(params)},
                     again={"busy_since": iso(first)}, attempts=0)


async def _receiving(ctx: b.RunContext, ref: str) -> Optional[tuple[int, datetime]]:
    """Publication de l'étape en réception avec un téléchargement : un envoi du Composer portant la même référence
    n'est pas suivi."""
    row = (await ctx.db.execute(select(CmPost.id, CmPost.created_at)
        .join(CmPostDownload, CmPostDownload.post_id == CmPost.id).where(
        ctx.tenant.where(CmPost), CmPost.ref == ref, CmPost.status == POST_RECEIVING)
        .order_by(CmPost.id.desc()).limit(1))).first()
    return (row.id, row.created_at) if row else None


async def run(ctx: b.RunContext, params: dict) -> b.Outcome:
    again = ctx.again or {}
    if "post_id" in again:
        return await _follow(ctx, params, again["post_id"], parse_iso(again["started_at"]))
    refused = _url_refused(params)
    if refused:
        return refused
    platform, kind = params.get("platform"), params.get("kind")
    ref = publish.step_ref(ctx)
    if ref:
        receiving = await _receiving(ctx, ref)
        if receiving:
            return await _follow(ctx, params, *receiving)
        reused = await publish.reused_post(ctx, ref, platform)
        if reused:
            return reused
    checked, refused = await _checked(ctx, params)
    if refused:
        return refused
    spec, title, caption = checked
    try:
        plan = await cm_post_ready.plan(ctx.db, ctx.tenant, ctx.owner, title=title, caption=caption, targets=[spec],
                                        kind=kind, size=0, ref=ref)
    except HTTPException as e:
        return publish.refusal(e, platform)
    try:
        async with AsyncSessionLocal() as db:
            post = await cm_post_receive.create_receiving(
                db, ctx.tenant, ctx.owner, plan, kind, caption, draft=(params.get("when") or "draft") == "draft",
                ref=plan.ref, run_id=ctx.run_id)
            post_id, post_ref, created = post.id, post.ref, post.created_at
    except cm_post_receive.ReceivingBusy:
        return _busy(params, again.get("busy_since"))
    except PostCreateError as e:
        return publish.refusal(HTTPException(e.status, e.detail, e.headers), platform)
    start(post_id, params["media_url"], accept_for(kind), 1)
    return _waiting(params, post_id, post_ref, created, attempts=1)


async def _drop(post_id: int) -> None:
    async with AsyncSessionLocal() as db:
        post = await db.get(CmPost, post_id)
        if post is not None:
            await cm_post_receive.drop(db, post)
            await db.commit()


async def _failed(ctx: b.RunContext, params: dict, post_id: int, reason: str) -> b.Outcome:
    """Publication supprimée avec ses cibles et son fichier (`cm_post_receive.drop`), puis l'étape échoue."""
    await _drop(post_id)
    return b.Outcome("failed", reason, _platform(params), attempts=0)


async def _gone(ctx: b.RunContext, params: dict, post_id: int) -> b.Outcome:
    """Publication qui n'est plus en réception : programmée par un passage de l'étape interrompu avant son journal,
    elle est reprise comme une étape rejouée ; supprimée, ou annulée par une personne, le Composer ou le ménage des
    envois (qui effacent son fichier), `removed` sans y toucher ; encore en réception avec sa ligne de
    téléchargement, supprimée, `removed` ; en réception sans elle (envoi du Composer), `removed` sans y toucher."""
    post = await ctx.db.get(CmPost, post_id, populate_existing=True)
    if post is None or post.status == POST_CANCELLED:
        return b.Outcome("failed", R.REMOVED, _platform(params), attempts=0)
    if post.status == POST_RECEIVING:
        if await ctx.db.get(CmPostDownload, post_id, populate_existing=True) is None:
            return b.Outcome("failed", R.REMOVED, _platform(params), attempts=0)
        return await _failed(ctx, params, post_id, R.REMOVED)
    ref = publish.step_ref(ctx)
    reused = await publish.reused_post(ctx, ref, params.get("platform")) if ref and ref == post.ref else None
    return reused or b.Outcome("failed", R.NO_TARGET, {**_platform(params), "post.id": post_id}, attempts=0)


async def _restarted(post_id: int, now: datetime) -> bool:
    """2ᵉ départ réservé : de deux reprises simultanées, une seule passe la condition de l'UPDATE, jugée sur la ligne
    commitée et non sur la lecture de `_follow`."""
    async with AsyncSessionLocal() as db:
        row = (await db.execute(update(CmPostDownload).where(
            CmPostDownload.post_id == post_id, CmPostDownload.state == "running", CmPostDownload.attempts == 1,
            CmPostDownload.heartbeat_at < now - STALE).values(attempts=2, heartbeat_at=now, started_at=now)
            .returning(CmPostDownload.post_id))).first()
        await db.commit()
    return row is not None


async def _has_draft(ctx: b.RunContext, post_id: int) -> bool:
    return (await ctx.db.execute(select(CmTarget.id).where(CmTarget.post_id == post_id, CmTarget.status == T_DRAFT)
                                 .limit(1))).first() is not None


async def _follow(ctx: b.RunContext, params: dict, post_id: int, first: datetime) -> b.Outcome:
    """Reprise : publication et état du téléchargement relus, avec ce que les sessions à part ont commité."""
    post = await ctx.db.get(CmPost, post_id, populate_existing=True)
    row = await ctx.db.get(CmPostDownload, post_id, populate_existing=True) if post is not None else None
    if post is None or post.status != POST_RECEIVING or row is None:
        return await _gone(ctx, params, post_id)
    if row.state == "done":
        if not await _has_draft(ctx, post_id):
            return await _failed(ctx, params, post_id, R.REMOVED)
        return await _finish(ctx, params, post)
    if row.state == "failed":
        return await _failed(ctx, params, post_id, row.reason_code or UNKNOWN_FAILURE)
    now = utcnow()
    if now - first >= MAX_WAIT + STALE:
        return await _failed(ctx, params, post_id, TIMEOUT)
    if now - row.heartbeat_at < STALE:
        return _waiting(params, post_id, post.ref, first, attempts=0)
    if row.attempts != 1 or now - first + STALE >= MAX_WAIT:
        return await _failed(ctx, params, post_id, TIMEOUT)
    kind, ref = post.kind, post.ref
    if await _restarted(post_id, now):
        start(post_id, params.get("media_url"), accept_for(kind), 2, (MAX_WAIT + STALE - (now - first)).total_seconds())
        return _waiting(params, post_id, ref, first, attempts=1)
    return _waiting(params, post_id, ref, first, attempts=0)


def _note(ctx: b.RunContext) -> Optional[Callable[[AsyncSession, CmPost], Awaitable[None]]]:
    """Publication et cibles notées dans les objets produits de l'exécution, dans la transaction de `finish` : la
    publication programmée ne redéclenche pas sa règle, même si l'exécution s'arrête avant son journal."""
    if not publish.noting(ctx):
        return None

    async def note(db: AsyncSession, post: CmPost) -> None:
        targets = (await db.execute(select(CmTarget.id).where(CmTarget.post_id == post.id))).scalars().all()
        db.add_all([CmChainProduced(object_kind=kind, object_id=object_id, run_id=ctx.run_id, rule_id=ctx.rule_id)
                    for kind, object_id in [("post", post.id), *(("target", t) for t in targets)]])
    return note


async def _finish(ctx: b.RunContext, params: dict, post: CmPost) -> b.Outcome:
    platform, post_id = params.get("platform"), post.id
    try:
        async with AsyncSessionLocal() as db:
            post, targets = await cm_post_receive.finish(db, ctx.tenant, ctx.owner, post, on_done=_note(ctx))
    except cm_post_receive.FileRefused as e:
        return b.Outcome("failed", e.message, {**_platform(params), "post.id": post_id, "message": e.message},
                         attempts=0)
    except cm_post_receive.NotReceiving:
        return await _gone(ctx, params, post_id)
    if not targets:
        return await _failed(ctx, params, post_id, R.REMOVED)
    # Copie du moteur relue : une brique suivante qui lit la publication dans cette session la verrait en réception.
    await ctx.db.get(CmPost, post_id, populate_existing=True)
    t = next((t for t in targets if t.platform == platform), targets[0])
    produced = () if publish.noting(ctx) else (("post", post.id), ("target", t.id))
    return b.Outcome("ok", None, publish.output_of(post, post.ref, t, t.platform, t.account_id, t.scheduled_at,
                                                   t.options), produced=produced, attempts=0)
