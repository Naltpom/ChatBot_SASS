"""Signalements (publication, commentaire, message, profil) et blocages. Masquer un contenu signalé le retire pour
tout le monde ; l'admin ne lit un message privé que s'il a été signalé."""
from typing import Literal, Optional

from fastapi import BackgroundTasks, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.social.common import iso
from src.ghosthands.social.models import GhBlock, GhComment, GhFriendship, GhMessage, GhProfile, GhReport, GhThread
from src.ghosthands.social.moderation import sanctions
from src.ghosthands.social.posts import service as posts
from src.ghosthands.social.profiles import service as profiles
from src.models.music import SUBMISSION_DECLINED, SUBMISSION_PENDING, MusicCompositionSubmission as Sub, MusicCompositionVote as Vote, MusicSheet
from src.models.user import User

Kind = Literal["post", "image", "comment", "message", "profile"]
Motive = Literal["spam", "harassment", "hate", "sexual", "violence", "copyright", "impersonation", "other"]
STATUSES = ("open", "hidden", "dismissed")
MOTIVES_BY_KIND = {
    "post": ("spam", "sexual", "hate", "copyright", "other"),
    "image": ("sexual", "violence", "hate", "copyright", "impersonation", "other"),
    "comment": ("spam", "harassment", "hate", "sexual", "other"),
    "message": ("spam", "harassment", "hate", "sexual", "other"),
    "profile": ("impersonation", "spam", "hate", "other"),
}


class ReportIn(BaseModel):
    """Un profil se signale par son `handle`, les autres contenus par leur `target_id`."""
    kind: Kind
    target_id: Optional[int] = None
    handle: Optional[str] = Field(None, max_length=25)
    motive: Motive = "other"
    reason: str = Field("", max_length=300)


class ResolveIn(BaseModel):
    action: Literal["hide", "dismiss"]


async def target(db: AsyncSession, kind: str, target_id: int):
    model = {"post": Sub, "image": Sub, "comment": GhComment, "message": GhMessage, "profile": GhProfile}[kind]
    return await db.get(model, target_id)


def author_of(kind: str, t) -> int:
    return t.sender_id if kind == "message" else t.user_id


def preview(kind: str, t) -> dict:
    if t is None:
        return {"gone": True}
    if kind == "post":
        return {"title": t.snapshot.get("title"), "credit_name": t.credit_name, "status": t.status}
    if kind == "image":
        return {"title": t.snapshot.get("title"), "image": t.snapshot.get("image"),
                "background": t.snapshot.get("background")}
    if kind == "profile":
        return {"handle": t.handle, "display_name": t.display_name, "bio": t.bio}
    return {"body": t.body}


def hide(kind: str, t) -> None:
    """L'image et le fond d'une publication sont retirés du partage seulement : la composition de l'auteur les garde."""
    if kind == "post":
        t.status = SUBMISSION_DECLINED
    elif kind == "image":
        t.snapshot = {**t.snapshot, "image": None, "background": None}
    else:
        t.hidden_at = utcnow()


def is_hidden(kind: str, t) -> bool:
    if kind == "post":
        return t.status == SUBMISSION_DECLINED
    if kind == "image":
        return not t.snapshot.get("image") and not t.snapshot.get("background")
    return t.hidden_at is not None


def unhide(kind: str, t, shown: dict) -> None:
    if kind == "post":
        t.status = SUBMISSION_PENDING
    elif kind == "image":
        t.snapshot = {**t.snapshot, "image": shown.get("image"), "background": shown.get("background")}
    else:
        t.hidden_at = None


async def _within_reach(db: AsyncSession, kind: str, t, reporter: User) -> bool:
    """Un message privé se signale par un participant, un contenu réservé aux amis par qui le voit : sinon, deviner un
    numéro mettrait la conversation d'autrui sous les yeux de l'admin."""
    if kind == "message":
        thread = await db.get(GhThread, t.thread_id)
        return reporter.id in (thread.low_id, thread.high_id)
    post = t if kind in ("post", "image") else await db.get(Sub, t.submission_id) if kind == "comment" and t.submission_id else None
    return post is None or await posts.can_see(db, post, reporter)


async def report(db: AsyncSession, reporter: User, body: ReportIn) -> None:
    reporter_id = reporter.id
    if body.kind == "profile" and body.handle:
        body.target_id = (await profiles.by_handle(db, body.handle)).user_id
    t = await target(db, body.kind, body.target_id) if body.target_id is not None else None
    if t is None or not await _within_reach(db, body.kind, t, reporter):
        raise HTTPException(404, "not_found")
    if author_of(body.kind, t) == reporter_id:
        raise HTTPException(409, "own_content")
    if body.motive not in MOTIVES_BY_KIND[body.kind]:
        raise HTTPException(422, "motive_not_allowed")
    exists = (await db.execute(select(GhReport.id).where(GhReport.reporter_id == reporter_id, GhReport.kind == body.kind,
                                                         GhReport.target_id == body.target_id))).scalar_one_or_none()
    if exists is None:
        db.add(GhReport(reporter_id=reporter_id, kind=body.kind, target_id=body.target_id, motive=body.motive,
                        reason=body.reason.strip()))


async def admin_out(db: AsyncSession, r: GhReport) -> dict:
    t = await target(db, r.kind, r.target_id)
    reporter = await db.get(GhProfile, r.reporter_id)
    author = await db.get(GhProfile, author_of(r.kind, t)) if t is not None else None
    return {"id": r.id, "kind": r.kind, "target_id": r.target_id, "motive": r.motive, "reason": r.reason, "status": r.status,
            "created_at": iso(r.created_at), "resolved_at": iso(r.resolved_at), "target": preview(r.kind, t),
            "reporter": reporter.handle if reporter else None, "author": author.handle if author else None}


async def hide_settled(db: AsyncSession, kind: str, target_id: int, t, motive: Optional[str] = None,
                       background: Optional[BackgroundTasks] = None) -> None:
    """Masque un contenu, règle ses signalements encore ouverts et prévient son auteur, qui peut contester. Sans
    motif donné, celui des signalements le plus cité."""
    now = utcnow()
    same = (await db.execute(select(GhReport).where(GhReport.kind == kind, GhReport.target_id == target_id,
                                                    GhReport.status == "open"))).scalars().all()
    for other in same:
        other.status, other.resolved_at = "hidden", now
    if t is None or is_hidden(kind, t):
        return
    if motive is None:
        cited = [r.motive for r in same]
        motive = max(set(cited), key=cited.count) if cited else "other"
    shown = preview(kind, t)
    hide(kind, t)
    await sanctions.create(db, author_of(kind, t), kind, target_id, motive, shown, background)


async def resolve(db: AsyncSession, r: GhReport, action: str, background: Optional[BackgroundTasks] = None) -> None:
    if action == "hide":
        await hide_settled(db, r.kind, r.target_id, await target(db, r.kind, r.target_id), r.motive, background)
    r.status, r.resolved_at = ("hidden" if action == "hide" else "dismissed"), utcnow()


def against(user_id: int):
    """Signalements visant un contenu de `user_id` ou son profil."""
    return or_((GhReport.kind == "profile") & (GhReport.target_id == user_id),
               GhReport.kind.in_(("post", "image")) & GhReport.target_id.in_(select(Sub.id).where(Sub.user_id == user_id)),
               (GhReport.kind == "comment") & GhReport.target_id.in_(select(GhComment.id).where(GhComment.user_id == user_id)),
               (GhReport.kind == "message") & GhReport.target_id.in_(select(GhMessage.id).where(GhMessage.sender_id == user_id)))


MEMBER_PAGE = 50


async def member(db: AsyncSession, user_id: int) -> dict:
    """Ce qu'un compte a publié dans l'app (publications, commentaires) et ceux de ses messages privés qui ont été
    signalés : les autres messages privés restent illisibles pour l'admin."""
    p = await db.get(GhProfile, user_id)
    votes = select(func.count(Vote.id)).where(Vote.submission_id == Sub.id).scalar_subquery()
    comments_n = select(func.count(GhComment.id)).where(GhComment.submission_id == Sub.id).scalar_subquery()
    posts = (await db.execute(select(Sub, votes, comments_n).where(Sub.user_id == user_id)
                              .order_by(Sub.id.desc()).limit(MEMBER_PAGE))).all()
    comments = (await db.execute(select(GhComment, Sub, MusicSheet).outerjoin(Sub, Sub.id == GhComment.submission_id)
                                 .outerjoin(MusicSheet, MusicSheet.id == GhComment.sheet_id)
                                 .where(GhComment.user_id == user_id)
                                 .order_by(GhComment.id.desc()).limit(MEMBER_PAGE))).all()
    reported = select(GhReport.target_id, func.count(GhReport.id).label("n"),
                      func.count(GhReport.id).filter(GhReport.status == "open").label("open")) \
        .where(GhReport.kind == "message").group_by(GhReport.target_id).subquery()
    messages = (await db.execute(select(GhMessage, GhThread, reported.c.n, reported.c.open)
                                 .join(reported, reported.c.target_id == GhMessage.id)
                                 .join(GhThread, GhThread.id == GhMessage.thread_id)
                                 .where(GhMessage.sender_id == user_id)
                                 .order_by(GhMessage.id.desc()).limit(MEMBER_PAGE))).all()
    to_ids = {t.high_id if t.low_id == user_id else t.low_id for _, t, _, _ in messages}
    handles = dict((await db.execute(select(GhProfile.user_id, GhProfile.handle)
                                     .where(GhProfile.user_id.in_(to_ids)))).all()) if to_ids else {}

    async def count(stmt) -> int:
        return int(await db.scalar(stmt) or 0)

    rep = dict((await db.execute(select(GhReport.status, func.count(GhReport.id)).where(against(user_id))
                                 .group_by(GhReport.status))).all())
    return {
        "profile": p and {"handle": p.handle, "display_name": p.display_name, "bio": p.bio,
                          "hidden": p.hidden_at is not None, "created_at": iso(p.created_at)},
        "counts": {
            "posts": await count(select(func.count(Sub.id)).where(Sub.user_id == user_id)),
            "comments": await count(select(func.count(GhComment.id)).where(GhComment.user_id == user_id)),
            "messages": await count(select(func.count(GhMessage.id)).where(GhMessage.sender_id == user_id)),
            "friends": await count(select(func.count(GhFriendship.id)).where(
                or_(GhFriendship.low_id == user_id, GhFriendship.high_id == user_id), GhFriendship.status == "accepted")),
            "blocked_by": await count(select(func.count()).select_from(GhBlock).where(GhBlock.blocked_id == user_id)),
            "reports_open": int(rep.get("open", 0)), "reports": int(sum(rep.values())),
            "reports_made": await count(select(func.count(GhReport.id)).where(GhReport.reporter_id == user_id)),
        },
        "posts": [{"id": s.id, "title": s.snapshot.get("title"), "credit_name": s.credit_name, "image": s.snapshot.get("image"),
                   "hidden": s.status == SUBMISSION_DECLINED, "votes": int(v or 0), "comments": int(c or 0),
                   "created_at": iso(s.created_at)} for s, v, c in posts],
        "comments": [{"id": c.id, "body": c.body, "hidden": c.hidden_at is not None, "created_at": iso(c.created_at),
                      "post": {"id": s.id, "title": s.snapshot.get("title")} if s is not None
                      else {"id": None, "sheet_id": sh and sh.id, "title": sh and sh.piece_title}}
                     for c, s, sh in comments],
        "messages": [{"id": m.id, "body": m.body, "hidden": m.hidden_at is not None, "created_at": iso(m.created_at),
                      "to": handles.get(t.high_id if t.low_id == user_id else t.low_id), "reports": int(n),
                      "reports_open": int(o)} for m, t, n, o in messages],
    }


class HideIn(BaseModel):
    kind: Kind
    target_id: int
    motive: Motive = "other"


async def hide_of(db: AsyncSession, user_id: int, body: HideIn, background: Optional[BackgroundTasks] = None) -> None:
    """Masque un contenu du compte depuis sa page ; un message privé seulement s'il a été signalé."""
    t = await target(db, body.kind, body.target_id)
    if t is None or author_of(body.kind, t) != user_id:
        raise HTTPException(404, "not_found")
    if body.kind == "message" and await db.scalar(select(GhReport.id).where(
            GhReport.kind == "message", GhReport.target_id == t.id).limit(1)) is None:
        raise HTTPException(404, "not_found")
    await hide_settled(db, body.kind, body.target_id, t, body.motive, background)


def status_filter(status: Optional[str]) -> str:
    return status if status in STATUSES else "open"


async def decide_appeal(db: AsyncSession, sanction, action: str) -> None:
    """Contestation acceptée : le contenu revient tel qu'il était ; refusée : la sanction reste."""
    if action == "reverse":
        t = await target(db, sanction.kind, sanction.target_id)
        if t is not None and is_hidden(sanction.kind, t):
            unhide(sanction.kind, t, sanction.preview or {})
    sanctions.decide(sanction, action)
