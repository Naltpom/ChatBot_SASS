"""Playlists et premier commentaire d'une vidéo YouTube de cm.

- `options.playlists` = [{id} | {title}] (5 au plus). Une playlist donnée par son titre est cherchée parmi celles de
  la chaîne (playlists.list mine, toutes les pages, une lecture par chaîne et par passage, seulement quand un titre
  n'a pas encore d'id), sinon créée publique ; son id est retenu dans l'avancement de la cible et partagé par les
  cibles de la même chaîne : deux vidéos qui demandent la même playlist absente n'en créent qu'une.
- `options.first_comment` : posté (commentThreads.insert) une fois la cible publiée, une seule fois. L'API ne permet
  pas d'épingler : notice qui le dit. Commentaires désactivés sur la vidéo (403) : notice, la cible reste publiée.
- `sync(db, now)` (planificateur, par youtube_sync) : vidéo ajoutée (playlistItems.insert) aux playlists voulues dès
  que YouTube a son id, envoi à l'avance compris, et retirée (playlistItems.delete) de celles qui ne le sont plus,
  avant comme après la sortie. Une autre vidéo pour la cible (remplacement, nouvel essai) a un autre YouTubePost, sans
  élément : elle est ajoutée de nouveau. L'appartenance n'est pas relue chez YouTube. YouTube n'est appelé que s'il
  y a quelque chose à faire. Refus de YouTube : état `failed` et son message, pas retenté tant que la playlist reste
  dans la liste ; erreur passagère : retentée après `RETRY_EVERY` ; chaîne sans youtube.force-ssl ou à
  reconnecter : rien d'envoyé, état `pending` et son message.
- `options.youtube_upload` : `playlists` = [{id?, title?, state, error?}], `state` : pending | added | failed ;
  `first_comment` = {state : pending | posted | refused, notice?, error?} ; `first_comment_id` ; écrit après les
  appels à YouTube par `youtube_target.keep_options`.
"""
import logging
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import youtube as yt_models
from src.models.cm import T_DISPATCHING, T_PUBLISHED, T_PUBLISHING, T_SCHEDULED, CmTarget
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_diffusion
from src.services import youtube_service as yt
from src.services import youtube_target

logger = logging.getLogger(__name__)

RETRY_EVERY = timedelta(minutes=30)
WINDOW = timedelta(days=30)
LIMIT = 200
PENDING, ADDED, FAILED = "pending", "added", "failed"
POSTED, REFUSED = "posted", "refused"
RECONNECT = "YouTube : reconnectez la chaîne pour ajouter la vidéo à une playlist ou poster un commentaire."
PIN = "Épinglez-le dans YouTube Studio : l'API ne permet pas d'épingler."
COMMENTS_OFF = "YouTube : commentaires désactivés sur la vidéo, le premier commentaire n'a pas été posté."
_SENDABLE = (T_SCHEDULED, T_DISPATCHING, T_PUBLISHING, T_PUBLISHED)
_TRANSIENT = ("quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded", "backendError")
_OWN_NOTICES = (PIN, COMMENTS_OFF)


class _Later(Exception):
    """Erreur passagère de YouTube : le reste attend `RETRY_EVERY`."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _transient(e: yt.YouTubeError) -> bool:
    return e.code in _TRANSIENT or (e.http_status or 0) >= 500


def _waiting(value: Optional[str], now: datetime) -> bool:
    return bool(value) and datetime.fromisoformat(value.rstrip("Z")) > now


def _key(ref: dict) -> tuple[str, str]:
    return ("id", ref["id"]) if ref.get("id") and not ref.get("title") else ("title", ref["title"].casefold())


def _upload(t: CmTarget) -> dict:
    return (t.options or {}).get(yt.UPLOAD_OPTION) or {}


def _entries(t: CmTarget, yp: YouTubePost) -> list[dict]:
    """Une ligne d'état par playlist voulue, reprise de l'avancement (id retenu, refus), état tiré des éléments de la
    vidéo `yp`."""
    previous = {_key(e): e for e in _upload(t).get("playlists") or []
                if isinstance(e, dict) and (e.get("id") or e.get("title"))}
    items = yp.playlist_items or {}
    out = []
    for ref in (t.options or {}).get("playlists") or []:
        entry = dict(ref)
        before = previous.get(_key(ref)) or {}
        if before.get("id"):
            entry["id"] = before["id"]
        if before.get("state") == FAILED:
            entry.update(state=FAILED, error=before.get("error"))
        elif entry.get("id") in items:
            entry["state"] = ADDED
        else:
            entry["state"] = PENDING
            if before.get("error"):
                entry["error"] = before["error"]
        out.append(entry)
    return out


def _comment_view(t: CmTarget, yp: YouTubePost) -> Optional[dict]:
    text = (t.options or {}).get("first_comment")
    current = _upload(t).get("first_comment") or {}
    if yp.first_comment_id:
        return {"state": POSTED, "notice": PIN}
    if current.get("state") == REFUSED:
        return current
    if not text:
        return None
    kept = ("error", "retry_at") if t.status == T_PUBLISHED else ()
    return {"state": PENDING, **{k: v for k, v in current.items() if k in kept}}


def _playlist_work(t: CmTarget, yp: YouTubePost, entries: list[dict], now: datetime) -> bool:
    if _waiting(_upload(t).get("playlists_retry_at"), now):
        return False
    wanted = {e.get("id") for e in entries}
    return any(e["state"] == PENDING for e in entries) or any(pid not in wanted for pid in yp.playlist_items or {})


def _comment_work(t: CmTarget, yp: YouTubePost, view: Optional[dict], now: datetime) -> bool:
    return (t.status == T_PUBLISHED and view is not None and view["state"] == PENDING
            and not _waiting(view.get("retry_at"), now))


def _show(t: CmTarget, yp: YouTubePost, entries: list[dict], comment: Optional[dict],
          retry_at: Optional[str]) -> None:
    """État dans `options.youtube_upload` ; les autres clés de l'avancement sont gardées."""
    upload = {k: v for k, v in _upload(t).items()
              if k not in ("playlists", "playlists_retry_at", "first_comment", "first_comment_id")}
    for key, value in (("playlists", entries), ("playlists_retry_at", retry_at), ("first_comment", comment),
                       ("first_comment_id", yp.first_comment_id)):
        if value:
            upload[key] = value
    options = {k: v for k, v in (t.options or {}).items() if k != yt.UPLOAD_OPTION}
    if upload:
        options[yt.UPLOAD_OPTION] = upload
    if options != (t.options or {}):
        t.options = options


def _notice(t: CmTarget, message: str) -> None:
    """Notice de ce module posée sans cacher une autre (vidéo gardée privée, miniature refusée…)."""
    if not t.notice or t.notice in _OWN_NOTICES:
        t.notice = message


class _Channel:
    """Une chaîne pendant un passage : jeton et titres de playlists connus (casefold → id)."""

    def __init__(self, db: AsyncSession, acc: YouTubeAccount, known: dict[str, str]):
        self.db, self.acc, self.titles, self.listed, self._token = db, acc, known, False, None

    async def token(self) -> str:
        if self._token is None:
            self._token = await yt.valid_access_token(self.db, self.acc)
        return self._token

    async def playlist_id(self, title: str, stale: Optional[str] = None) -> str:
        """Id de la playlist de ce titre : retenu, sinon lu dans la chaîne, sinon créée (publique). `stale` : id
        retenu que YouTube ne connaît plus, oublié."""
        key = title.casefold()
        if stale is not None and self.titles.get(key) == stale:
            del self.titles[key]
            self.listed = False
        if key not in self.titles and not self.listed:
            for p in await yt.playlists_mine(await self.token()):
                if p["id"] != stale:
                    self.titles.setdefault(p["title"].strip().casefold(), p["id"])
            self.listed = True
        if key not in self.titles:
            self.titles[key] = await yt.playlist_insert(await self.token(), title)
        return self.titles[key]


async def _add(ch: _Channel, yp: YouTubePost, items: dict, entry: dict) -> None:
    """Vidéo ajoutée à la playlist de la ligne, sauf si elle y est déjà (un titre et un id qui désignent la même) ;
    un id retenu pour un titre et inconnu de YouTube est cherché de nouveau une fois (playlist supprimée dans
    Studio)."""
    for attempt in range(2):
        if not entry.get("id"):
            entry["id"] = await ch.playlist_id(entry["title"])
        if entry["id"] in items:
            return
        try:
            items[entry["id"]] = await yt.playlist_item_insert(await ch.token(), entry["id"], yp.video_id)
            return
        except yt.YouTubeError as e:
            if e.http_status == 404 and entry.get("title") and attempt == 0:
                stale = entry.pop("id")
                entry["id"] = await ch.playlist_id(entry["title"], stale)
                continue
            raise


async def _sync_playlists(ch: _Channel, yp: YouTubePost, entries: list[dict]) -> None:
    """Retraits puis ajouts ; `yp.playlist_items` et les lignes suivent chaque appel réussi. _Later sur une erreur
    passagère (ce qui est fait est gardé)."""
    items = dict(yp.playlist_items or {})
    wanted = {e.get("id") for e in entries}
    try:
        for playlist_id in [p for p in items if p not in wanted]:
            try:
                await yt.playlist_item_delete(await ch.token(), items[playlist_id])
            except yt.YouTubeError as e:
                if _transient(e):
                    raise
                logger.warning("YouTube : vidéo %s pas retirée de la playlist %s (%s, HTTP %s)", yp.video_id,
                               playlist_id, e.code, e.http_status)
            del items[playlist_id]
        for entry in entries:
            if entry["state"] != PENDING:
                continue
            try:
                await _add(ch, yp, items, entry)
                entry["state"] = ADDED
                entry.pop("error", None)
            except yt.YouTubeError as e:
                if _transient(e):
                    entry["error"] = e.describe()
                    raise
                logger.warning("YouTube : vidéo %s pas ajoutée à une playlist (%s, HTTP %s)", yp.video_id, e.code,
                               e.http_status)
                entry.update(state=FAILED, error=e.describe())
    except yt.YouTubeError as e:
        raise _Later(e.describe()) from None
    finally:
        yp.playlist_items = items or None


async def _post_comment(ch: _Channel, t: CmTarget, yp: YouTubePost, now: datetime) -> dict:
    try:
        yp.first_comment_id = await yt.comment_thread_insert(await ch.token(), yp.video_id,
                                                             t.options["first_comment"])
    except yt.YouTubeError as e:
        if _transient(e):
            return {"state": PENDING, "error": e.describe(), "retry_at": cm_diffusion.iso(now + RETRY_EVERY)}
        logger.info("YouTube : premier commentaire de la cible %s refusé (%s, HTTP %s)", t.id, e.code,
                    e.http_status)
        message = COMMENTS_OFF if e.http_status == 403 else e.describe()
        _notice(t, message)
        return {"state": REFUSED, "notice": message}
    _notice(t, PIN)
    return {"state": POSTED, "notice": PIN}


async def _one(ch: Optional[_Channel], t: CmTarget, yp: YouTubePost, now: datetime) -> None:
    """Une cible (pas de commit). `ch` None : chaîne inutilisable, rien n'est envoyé."""
    entries = _entries(t, yp)
    comment = _comment_view(t, yp)
    retry_at = _upload(t).get("playlists_retry_at")
    retry_at = retry_at if _waiting(retry_at, now) else None
    lists, post = _playlist_work(t, yp, entries, now), _comment_work(t, yp, comment, now)
    try:
        if (lists or post) and ch is None:
            raise yt.ReconnectRequired()
        if lists:
            await _sync_playlists(ch, yp, entries)
        if post:
            comment = await _post_comment(ch, t, yp, now)
    except _Later as e:
        logger.warning("YouTube : playlists de la cible %s retentées plus tard (%s)", t.id, e.message)
        retry_at = cm_diffusion.iso(now + RETRY_EVERY)
    except yt.ReconnectRequired:
        for entry in entries:
            if entry["state"] == PENDING:
                entry["error"] = RECONNECT
        if post:
            comment = {"state": PENDING, "error": RECONNECT}
    _show(t, yp, entries, comment, retry_at)


def _usable(acc: Optional[YouTubeAccount]) -> bool:
    return (acc is not None and acc.revoked_at is None and not acc.needs_reconnect
            and yt.has_scope(acc, yt.SCOPE_FORCE_SSL))


async def sync(db: AsyncSession, now: datetime) -> None:
    wanted = CmTarget.options["playlists"].as_string()
    shown = CmTarget.options[("youtube_upload", "playlists")].as_string()
    comment = CmTarget.options["first_comment"].as_string()
    comment_shown = CmTarget.options[("youtube_upload", "first_comment")].as_string()
    rows = (await db.execute(
        select(CmTarget.id, YouTubePost.youtube_account_id)
        .join(YouTubePost, YouTubePost.id == CmTarget.youtube_post_id)
        .where(CmTarget.platform == "youtube", CmTarget.status.in_(_SENDABLE), YouTubePost.video_id.is_not(None),
               YouTubePost.status != yt_models.POST_FAILED,
               or_(YouTubePost.upload_status.is_(None), YouTubePost.upload_status != "deleted"),
               or_(and_(wanted.is_not(None), wanted != "[]"), shown.is_not(None),
                   YouTubePost.playlist_items.is_not(None), comment.is_not(None), comment_shown.is_not(None)),
               or_(CmTarget.status != T_PUBLISHED, CmTarget.published_at >= now - WINDOW,
                   CmTarget.updated_at >= now - WINDOW))
        .order_by(CmTarget.updated_at.desc()).limit(LIMIT)
    )).all()
    by_channel: dict[int, list[int]] = defaultdict(list)
    for target_id, account_id in rows:
        by_channel[account_id].append(target_id)
    for account_id, target_ids in by_channel.items():
        targets = [await db.get(CmTarget, i) for i in target_ids]
        known: dict[str, str] = {}
        for t in targets:
            for e in _upload(t).get("playlists") or []:
                if isinstance(e, dict) and e.get("title") and e.get("id"):
                    known.setdefault(e["title"].casefold(), e["id"])
        acc = await db.get(YouTubeAccount, account_id)
        ch = _Channel(db, acc, known) if _usable(acc) else None
        for target_id in target_ids:
            try:
                t = await db.get(CmTarget, target_id)
                await _one(ch, t, await db.get(YouTubePost, t.youtube_post_id), now)
                await youtube_target.keep_options(db, t)
                await db.commit()
            except Exception:
                logger.exception("YouTube : playlists ou premier commentaire de la cible %s en échec", target_id)
                await db.rollback()
                if ch is not None:
                    ch.acc = await db.get(YouTubeAccount, account_id)

