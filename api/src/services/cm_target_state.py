"""Fin d'une cible de cm : en échec (`fail_target`) ou publiée (`record_published`), avec leurs événements.

Partagé par le planificateur (cm_jobs, qui les réexporte) et par les modules d'une plateforme appelés par son
adaptateur (youtube_ahead, youtube_sync) : ces modules n'importent pas cm_jobs. Pas de commit.
"""
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import POST_KIND_STORY, T_FAILED, T_PUBLISHED, CmPost, CmTarget
from src.services import cm_events
from src.services import cm_journeys
from src.services import cm_service as cm


def fail_target(t: CmTarget, code: str, message: str) -> None:
    if t.status != T_FAILED:
        cm_events.emit_target(t, "failed", fail_reason=code)
    t.status = T_FAILED
    t.fail_reason = code
    t.error_message = message


async def record_published(db: AsyncSession, t: CmTarget, post: Optional[CmPost]) -> None:
    t.status = T_PUBLISHED
    t.published_at = t.published_at or utcnow()
    cm_events.emit_target(t, "published", url=t.url, external_id=t.external_id)
    if post is not None and post.user_id:      # parcours d'inscription : « première publication partie »
        await cm_journeys.milestone(db, post.user_id, cm_journeys.FIRST_PUBLISHED, commit=False)
    # Story (24 h, sans chiffres relevés ni commentaires) : pas de carte de vidéo, la cible publiée suffit au planning.
    if t.external_id and not (post is not None and post.kind == POST_KIND_STORY):
        o = t.options or {}
        await cm.upsert_video(db, t.platform, t.account_id, t.external_id, target_id=t.id, url=t.url,
                              title=o.get("title") or o.get("caption") or o.get("text") or o.get("description")
                              or (post.title if post else None),
                              published_at=t.published_at, duration_sec=post.duration_sec if post else None)
