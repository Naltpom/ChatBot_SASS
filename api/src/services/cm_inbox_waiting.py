"""Commentaires restés sans réponse : événements « sans réponse depuis X h », scrutés par Chain Maker.

Un commentaire attend depuis sa publication ou depuis son arrivée dans cm, la plus tardive des deux : un commentaire
relu en retard n'est pas signalé aussitôt. Il compte s'il est encore `new`, publié moins de FRESH_DAYS avant l'instant
du palier, pas écrit par un compte de son tiroir, et sans réponse au sens de cm_inbox_actions.answered_sql.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import and_, func, not_, or_, select

from src.models.cm import CmComment
from src.services import cm_bricks as b
from src.services import cm_flags, platforms
from src.services import cm_service as cm
from src.services.cm_inbox import FRESH_DAYS
from src.services.cm_inbox_actions import answered_sql

KEY = "community.comment.unanswered"
UNANSWERED_HOURS = (1, 2, 6, 24, 72)
FRESH = timedelta(days=FRESH_DAYS)
# Tous les statuts d'un commentaire : nommés pour que la recherche des réponses suive l'index ix_cm_comments_inbox
# (plateforme, compte, statut, date) au lieu de lire tout l'historique du compte.
STATUSES = ("new", "replied", "hidden", "ignored", "contacted")

_COLUMNS = (CmComment.id, CmComment.organization_id, CmComment.owner_user_id, CmComment.platform,
            CmComment.account_id, CmComment.external_id, CmComment.author, CmComment.author_id,
            CmComment.published_at, CmComment.created_at)


def _since_publication(row) -> datetime:
    return row.published_at or row.created_at


def _reference(row) -> datetime:
    return max(_since_publication(row), row.created_at)


async def _accounts(db) -> dict[str, list[int]]:
    """{plateforme: ids} de tous les comptes à boîte de réception, révoqués compris (leurs commentaires restent)."""
    out = {}
    for a in platforms.INBOX:
        ids = sorted((await db.execute(select(a.model.id))).scalars())
        if ids:
            out[a.name] = ids
    return out


async def _candidates(db, platform: str, ids: list[int], since: datetime, until: datetime) -> list:
    """Commentaires `new` de ces comptes dont un palier tombe dans la fenêtre, sans réponse notée, ni action en file,
    ni « Traité MCP » fort. Leur date de publication borne la lecture de l'index ix_cm_comments_inbox ; les réponses
    dans le fil sont cherchées ensuite par `_answered_in_thread`, answered_sql les chercherait dans tout l'historique
    des comptes (pas d'index sur parent_external_id)."""
    ref = func.greatest(CmComment.published_at, CmComment.created_at)
    window = or_(*(and_(ref > since - timedelta(hours=h), ref <= until - timedelta(hours=h))
                   for h in UNANSWERED_HOURS))
    published = or_(CmComment.published_at.is_(None),
                    and_(CmComment.published_at > since - FRESH,
                         CmComment.published_at <= until - timedelta(hours=min(UNANSWERED_HOURS))))
    stmt = select(*_COLUMNS).where(CmComment.platform == platform, CmComment.account_id.in_(ids),
                                   CmComment.status == "new", published, window, not_(answered_sql({}, {})))
    return list((await db.execute(stmt)).all())


async def _answered_in_thread(db, platform: str, rows: list, idents: dict) -> set[tuple[int, str]]:
    """(compte, external_id) des commentaires de `rows` qui ont dans leur fil une réponse de l'un des comptes
    `idents`. Une réponse est publiée après le commentaire : la date borne la lecture de l'index."""
    if not rows or not idents.get(platform):
        return set()
    floor = min(r.published_at or r.created_at - FRESH for r in rows)
    stmt = select(CmComment.account_id, CmComment.parent_external_id).where(
        CmComment.platform == platform, CmComment.account_id.in_(sorted({r.account_id for r in rows})),
        CmComment.status.in_(STATUSES), or_(CmComment.published_at >= floor, CmComment.published_at.is_(None)),
        CmComment.parent_external_id.in_(sorted({r.external_id for r in rows})), cm_flags.own_sql(idents))
    return {(r.account_id, r.parent_external_id) for r in await db.execute(stmt)}


def _event(row, hours: int, at: datetime) -> b.Emitted:
    return b.Emitted(key=KEY, drawer=(row.organization_id, row.owner_user_id), subject=("comment", row.id),
                     data={"platform": row.platform, "account_id": row.account_id, "hours": hours, "at": cm.iso(at)},
                     dedup=f"comment:{row.id}:unanswered:{hours}")


def _due(row, since: datetime, until: datetime) -> list[tuple[int, datetime]]:
    """(palier, instant) des paliers du commentaire dans la fenêtre, publié moins de FRESH avant l'instant."""
    out = []
    for h in UNANSWERED_HOURS:
        at = _reference(row) + timedelta(hours=h)
        if since < at <= until and at - _since_publication(row) < FRESH:
            out.append((h, at))
    return out


async def unanswered_events(db, since: datetime, until: datetime) -> list[b.Emitted]:
    """Événements KEY des paliers UNANSWERED_HOURS atteints dans (since, until], du plus ancien au plus récent :
    source Poll et `history` du déclencheur."""
    by_drawer: dict[tuple, list] = defaultdict(list)
    for platform, ids in (await _accounts(db)).items():
        for row in await _candidates(db, platform, ids, since, until):
            by_drawer[cm_flags.row_drawer(row), platform].append(row)
    idents_of: dict[tuple, dict] = {}
    out = []
    for (drawer, platform), rows in by_drawer.items():
        if drawer not in idents_of:
            idents_of[drawer] = await cm_flags.own_identities(db, drawer)
        idents = idents_of[drawer]
        rows = [r for r in rows if not cm_flags.is_own(r.platform, r.author, r.author_id, idents)]
        answered = await _answered_in_thread(db, platform, rows, idents)
        out += [(at, _event(r, h, at)) for r in rows if (r.account_id, r.external_id) not in answered
                for h, at in _due(r, since, until)]
    return [e for _, e in sorted(out, key=lambda x: (x[0], x[1].subject[1]))]
