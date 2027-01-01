"""Avis des testeurs. Le temps d'utilisation se lit dans les événements de l'app : la somme des écarts entre deux
événements d'un compte. Un écart plus long que `GAP` est une absence, sauf le temps joué que donne `play_end` : l'app
n'envoie rien pendant qu'on joue."""
from datetime import timedelta
from io import BytesIO
from typing import Annotated, Literal, Optional

from fastapi import BackgroundTasks, HTTPException
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.ghosthands.feedback.models import GhFeedback, GhFeedbackAsk, GhFeedbackImage, GhFeedbackMessage
from src.ghosthands.insights.service import song_titles
from src.ghosthands.notify import service as notify
from src.ghosthands.social.common import iso
from src.ghosthands.social.models import GhProfile
from src.ghosthands.telemetry.models import GhEvent
from src.models.music import MusicAppDevice
from src.models.user import User
from src.services import memberships

ASK_AFTER = timedelta(hours=1)
GAP = timedelta(minutes=10)
PAGE = 50
MINE = 20
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 40_000_000
IMAGE_BOX = (1080, 2400)

Kind = Literal["bug", "idea", "other"]
Status = Literal["new", "doing", "done"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class Context(BaseModel):
    platform: Literal["android", "ios"]
    version: str = Field(..., min_length=1, max_length=32)
    device: str = Field("", max_length=80)


class FeedbackIn(Context):
    kind: Kind
    body: Text = Field(..., min_length=1)
    screen: Optional[str] = Field(None, max_length=48, pattern=r"^[A-Za-z0-9_/\[\]().-]*$")
    song: Optional[str] = Field(None, pattern=r"^[sp]\d{1,9}$")


class RatingIn(Context):
    overall: Optional[int] = Field(None, ge=1, le=5)
    ease: Optional[int] = Field(None, ge=1, le=5)
    sound: Optional[int] = Field(None, ge=1, le=5)
    body: Text = ""

    def scores(self) -> dict[str, int]:
        return self.model_dump(include={"overall", "ease", "sound"}, exclude_none=True)

    @model_validator(mode="after")
    def _one_score(self):
        if not self.scores():
            raise ValueError("une note au moins")
        return self


class MessageIn(BaseModel):
    body: Text = Field(..., min_length=1)


class ReplyIn(BaseModel):
    status: Optional[Status] = None
    reply: Optional[Text] = Field(None, min_length=1)


def to_jpeg(data: bytes) -> bytes:
    """Capture réduite et ré-encodée, sans ses métadonnées."""
    with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as im:
        if im.size[0] * im.size[1] > MAX_PIXELS:
            raise ValueError("image trop grande")
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail(IMAGE_BOX)
        out = BytesIO()
        im.save(out, "JPEG", quality=80)
        return out.getvalue()


async def used_seconds(db: AsyncSession, user_id: int) -> float:
    gap = func.extract("epoch", GhEvent.at - func.lag(GhEvent.at).over(order_by=GhEvent.at))
    e = select(GhEvent.name, GhEvent.value, gap.label("gap")).where(GhEvent.user_id == user_id).subquery()
    used = case((e.c.gap <= GAP.total_seconds(), e.c.gap),
                (e.c.name == "play_end", func.least(e.c.gap, func.coalesce(e.c.value, 0))), else_=0)
    return float(await db.scalar(select(func.sum(used))) or 0)


async def should_ask(db: AsyncSession, user_id: int) -> bool:
    if await db.get(GhFeedbackAsk, user_id) is not None:
        return False
    return await used_seconds(db, user_id) >= ASK_AFTER.total_seconds()


async def mark_asked(db: AsyncSession, user_id: int) -> None:
    await db.execute(insert(GhFeedbackAsk).values(user_id=user_id, at=utcnow()).on_conflict_do_nothing())


async def create(db: AsyncSession, background: BackgroundTasks, user: User, kind: str, ctx: Context, body: str,
                 **extra) -> GhFeedback:
    f = GhFeedback(user_id=user.id, kind=kind, body=body, platform=ctx.platform, app_version=ctx.version,
                   device=ctx.device, **extra)
    db.add(f)
    await db.flush()
    scores = " · ".join(f"{n}/5" for n in (f.ratings or {}).values())
    await _tell_admins(db, background, user, f"feedback_{kind}", " · ".join(filter(None, (scores, f.body))))
    return f


async def _tell_admins(db: AsyncSession, background: BackgroundTasks, user: User, kind: str, body: str) -> None:
    who = await notify.handle_of(db, user.id)
    values = {"who": f"@{who}" if who else user.name or "?", "body": body}
    for admin in await memberships.admins(db, "music"):
        await notify.notify(db, background, admin.id, kind, values, "/feedbacks", sender_id=user.id)


async def write_back(db: AsyncSession, background: BackgroundTasks, user: User, feedback_id: int, body: str) -> dict:
    """Message de l'auteur sous son avis, qui redevient « nouveau » : il attend l'équipe."""
    f = await db.get(GhFeedback, feedback_id)
    if f is None or f.user_id != user.id:
        raise HTTPException(404, "not_found")
    db.add(GhFeedbackMessage(feedback_id=f.id, team=False, body=body))
    f.status = "new"
    await _tell_admins(db, background, user, "feedback_message", body)
    await db.commit()
    return (await _out(db, [f]))[0]


async def _out(db: AsyncSession, rows: list[GhFeedback]) -> list[dict]:
    """`reply`, la dernière réponse de l'équipe, sert les versions de l'app qui ne lisent pas `messages`."""
    threads: dict[int, list[GhFeedbackMessage]] = {f.id: [] for f in rows}
    for m in (await db.execute(select(GhFeedbackMessage).where(GhFeedbackMessage.feedback_id.in_(threads))
                               .order_by(GhFeedbackMessage.id))).scalars():
        threads[m.feedback_id].append(m)
    return [{"id": f.id, "kind": f.kind, "status": f.status, "body": f.body, "ratings": f.ratings,
             "reply": next((m.body for m in reversed(threads[f.id]) if m.team), None),
             "messages": [{"id": m.id, "team": m.team, "body": m.body, "created_at": iso(m.created_at)} for m in threads[f.id]],
             "created_at": iso(f.created_at)} for f in rows]


async def mine(db: AsyncSession, user_id: int) -> list[dict]:
    rows = (await db.execute(select(GhFeedback).where(GhFeedback.user_id == user_id)
                             .order_by(GhFeedback.id.desc()).limit(MINE))).scalars()
    return await _out(db, list(rows))


async def _admin_out(db: AsyncSession, rows: list) -> list[dict]:
    titles = await song_titles(db, {f.song for f, *_ in rows if f.song})
    out = await _out(db, [f for f, *_ in rows])
    return [{**o, "user_id": f.user_id, "name": name or (email or "").split("@")[0], "handle": handle,
             "screen": f.screen, "song": titles.get(f.song or ""), "platform": f.platform, "version": f.app_version,
             "device": f.device, "image": image is not None, "last_seen_at": iso(seen) if seen else None}
            for o, (f, name, email, handle, image, seen) in zip(out, rows)]


def _with_author():
    seen = (select(func.max(MusicAppDevice.last_used_at)).where(MusicAppDevice.user_id == GhFeedback.user_id)
            .correlate(GhFeedback).scalar_subquery())
    return (select(GhFeedback, User.name, User.email, GhProfile.handle, GhFeedbackImage.feedback_id, seen)
            .join(User, User.id == GhFeedback.user_id).outerjoin(GhProfile, GhProfile.user_id == User.id)
            .outerjoin(GhFeedbackImage, GhFeedbackImage.feedback_id == GhFeedback.id))


async def page(db: AsyncSession, status: Status, offset: int) -> dict:
    rows = (await db.execute(_with_author().where(GhFeedback.status == status).order_by(GhFeedback.id.desc())
                             .offset(offset).limit(PAGE + 1))).all()
    return {"items": await _admin_out(db, rows[:PAGE]), "next_offset": offset + PAGE if len(rows) > PAGE else None}


async def averages(db: AsyncSession) -> dict:
    """Moyenne de chaque question sur toutes les notes reçues, une question laissée vide ne comptant pas."""
    rows = list((await db.execute(select(GhFeedback.ratings).where(GhFeedback.kind == "rating"))).scalars())
    out: dict = {"count": len(rows)}
    for key in ("overall", "ease", "sound"):
        scores = [r[key] for r in rows if key in (r or {})]
        out[key] = round(sum(scores) / len(scores), 1) if scores else None
    return out


async def answer(db: AsyncSession, background: BackgroundTasks, feedback_id: int, body: ReplyIn) -> dict:
    """Statut et réponse ; l'auteur reçoit une seule notification, pour une réponse ou un avis réglé. Un avis nouveau
    auquel l'équipe répond passe « en cours ». Une réponse identique au dernier message n'est pas répétée : des versions
    installées de l'app renvoient la précédente avec un changement de statut."""
    f = await db.get(GhFeedback, feedback_id)
    if f is None:
        raise HTTPException(404, "not_found")
    solved = body.status == "done" and f.status != "done"
    last = await db.scalar(select(GhFeedbackMessage).where(GhFeedbackMessage.feedback_id == f.id)
                           .order_by(GhFeedbackMessage.id.desc()).limit(1))
    if body.reply is not None and not (last and last.team and last.body == body.reply):
        db.add(GhFeedbackMessage(feedback_id=f.id, team=True, body=body.reply))
        await notify.notify(db, background, f.user_id, "feedback_reply", {"body": body.reply}, "/feedback")
    elif solved and f.kind == "bug":
        await notify.notify(db, background, f.user_id, "feedback_fixed", {"body": f.body}, "/feedback")
    if body.status is not None:
        f.status = body.status
    elif body.reply is not None and f.status == "new":
        f.status = "doing"
    await db.commit()
    return (await _admin_out(db, (await db.execute(_with_author().where(GhFeedback.id == feedback_id))).all()))[0]
