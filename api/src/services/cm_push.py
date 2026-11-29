"""Notifications de l'application mobile (Expo Push), envoyées une fois par minute.

Lit ce qui vient de se passer (15 dernières minutes) sans toucher au code de publication :
- cible passée `PUBLISHED` → « Vidéo publiée » ; `FAILED` → « Échec de publication » ;
  `INBOX` → « Brouillon TikTok à publier » ;
- commentaires `new` arrivés → « N nouveaux commentaires » (un message par téléphone).
Chaque événement est réservé dans `cm_push_events` (clé unique) avant l'envoi : jamais deux fois.
Destinataires : les personnes qui voient le compte (espace perso : son propriétaire ; équipe : ses
membres, selon leur périmètre cm), sur chaque téléphone qui a accepté ce type de notification.

Le même événement va aussi dans la cloche du site (une ligne `cm_notifications` par personne, gardée 30 jours)
et, si le navigateur l'a accepté, en notification du navigateur (Web Push, services/web_push.py). Le navigateur
est envoyé après le téléphone et ne peut jamais le bloquer ni le faire échouer.
"""
import asyncio
import logging
import time
from datetime import timedelta
from typing import Callable, Iterable, Optional

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.i18n import tr
from src.models.cm import T_FAILED, T_INBOX, T_PUBLISHED, CmComment, CmDriveLink, CmPost, CmProfile, CmTarget
from src.models.cm_mobile import CmMobileDevice, CmPushEvent
from src.models.cm_notifications import CmNotification, CmWebPushSubscription
from src.services import web_push
from src.models.user import Membership, User
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
WINDOW = timedelta(minutes=15)
KEEP_NOTIFICATIONS = timedelta(days=30)
TICK_SECONDS = 60
PLATFORM_LABEL = {"tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram"}
KIND_OF_STATUS = {T_PUBLISHED: "published", T_FAILED: "failed", T_INBOX: "draft"}

_tick_lock = SingleUseTokens("rl:cmpushtick:", TICK_SECONDS - 5)
_task: Optional[asyncio.Task] = None
# Transport httpx injectable (tests : httpx.MockTransport).
_transport: Optional[httpx.AsyncBaseTransport] = None


def _short(text: Optional[str], n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


async def _languages(db: AsyncSession, user_ids: Iterable[int]) -> dict[int, str]:
    """Langue choisie par chaque destinataire (cm_profiles.language) : une requête pour tout le lot."""
    ids = set(user_ids)
    if not ids:
        return {}
    rows = await db.execute(select(CmProfile.user_id, CmProfile.language).where(CmProfile.user_id.in_(ids)))
    return {uid: lang for uid, lang in rows if lang}


def _t(text: str, lang: Optional[str]) -> str:
    """Texte français, traduit en anglais si le destinataire a choisi « en »."""
    return tr(text, "en") if lang == "en" else text


def _colon(a: str, b: str, lang: Optional[str]) -> str:
    return f"{a}: {b}" if lang == "en" else f"{a} : {b}"


def wants(device: CmMobileDevice, kind: str, platform: Optional[str] = None, account_id: Optional[int] = None) -> bool:
    """Réglage de l'appareil pour ce type de notification, et pour ce compte (coupé ou non)."""
    return _wants(device.push_prefs, kind, platform, account_id)


def _wants(prefs: Optional[dict], kind: str, platform: Optional[str] = None, account_id: Optional[int] = None) -> bool:
    """Même règle pour un téléphone (push_prefs) et un navigateur (prefs de l'abonnement Web Push)."""
    prefs = prefs or {}
    if prefs.get(kind, True) is False:
        return False
    return not (platform and account_id is not None and prefs.get(f"{platform}:{account_id}:{kind}", True) is False)


async def _reserve(db: AsyncSession, kind: str, ref_id: int) -> bool:
    res = await db.execute(pg_insert(CmPushEvent).values(kind=kind, ref_id=ref_id, created_at=utcnow())
                           .on_conflict_do_nothing(index_elements=["kind", "ref_id"]).returning(CmPushEvent.id))
    return res.scalar_one_or_none() is not None


class _Audience:
    """Qui voit quel compte : calculé une fois par passage."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self._tenants: dict = {}
        self._members: dict = {}

    async def _tenant(self, user: User, org_id: Optional[int]):
        key = (user.id, org_id)
        if key not in self._tenants:
            from src.routers.tiktok import _tenant
            try:
                self._tenants[key] = await _tenant(self.db, user, org_id)
            except Exception:
                self._tenants[key] = None
        return self._tenants[key]

    async def users(self, row, platform: str, account_id: int, devices_by_user: Optional[dict] = None) -> list[int]:
        """Personnes qui voient ce compte ; `devices_by_user` donné : seulement celles qui y figurent."""
        from src.services import cm_access
        if row.organization_id is None:
            candidates = [row.owner_user_id]
        else:
            if row.organization_id not in self._members:
                self._members[row.organization_id] = list((await self.db.execute(select(Membership.user_id).where(
                    Membership.organization_id == row.organization_id))).scalars())
            candidates = self._members[row.organization_id]
        out = []
        for uid in candidates:
            if devices_by_user is not None and uid not in devices_by_user:
                continue
            user = await self.db.get(User, uid)
            if user is None or not user.is_active:
                continue
            tenant = await self._tenant(user, row.organization_id)
            if tenant is not None and cm_access.account_allowed(tenant, platform, account_id):
                out.append(uid)
        return out


IDLE_WARN = timedelta(days=6)
IDLE_LIMIT = timedelta(days=7)


async def idle_messages(db: AsyncSession) -> list[dict]:
    """Appareils non ouverts depuis 6 jours : prévenus une fois ; depuis 7 jours : déconnectés (jeton de
    notifications retiré) avec un dernier message."""
    now = utcnow()
    out: list[dict] = []
    rows = (await db.execute(select(CmMobileDevice).where(
        CmMobileDevice.push_token.is_not(None), CmMobileDevice.revoked_at.is_(None),
        CmMobileDevice.last_used_at.is_not(None), CmMobileDevice.last_used_at <= now - IDLE_WARN))).scalars().all()
    langs = await _languages(db, (d.user_id for d in rows))
    for d in rows:
        lang = langs.get(d.user_id)
        if now - d.last_used_at > IDLE_LIMIT:
            out.append({"to": d.push_token, "title": _t("Déconnecté de Chapote CM", lang),
                        "body": _t("7 jours sans ouvrir l’app : reconnectez-vous pour recevoir à nouveau les notifications.", lang),
                        "data": {"type": "idle_logout"}, "sound": "default", "_device": d.id})
            d.revoked_at, d.push_token = now, None
        elif await _reserve(db, "idle", d.id):
            out.append({"to": d.push_token, "title": _t("Ouvrez Chapote CM", lang),
                        "body": _t("Sans ouverture d’ici demain, cet appareil sera déconnecté et ne recevra plus de notifications.", lang),
                        "data": {"type": "idle_warning"}, "sound": "default", "_device": d.id})
    await db.commit()
    return out


async def collect(db: AsyncSession) -> list[dict]:
    """Messages du téléphone à envoyer (et événements réservés, lignes de la cloche écrites). Aucun appel réseau."""
    return (await gather(db)).mobile


class Outbox:
    """Ce qu'un passage produit : messages Expo (téléphones) et messages Web Push (navigateurs)."""

    def __init__(self, mobile: list[dict], web: list[dict]):
        self.mobile, self.web = mobile, web


async def gather(db: AsyncSession) -> Outbox:
    idle = await idle_messages(db)
    fan = await _Fanout.load(db)
    await _collect_events(db, fan)
    await fan.finish()
    await db.commit()
    return Outbox(idle + fan.mobile, fan.web)


def _link(kind: str, data: dict) -> str:
    """Page du site ouverte au clic sur la notification (cloche ou navigateur)."""
    if kind == "comments":
        return "/commentaires"
    if kind == "messages":
        return "/commentaires?vue=messages"
    if kind == "reconnect":
        # La page Comptes ouvre alors la fenêtre « Reconnecter / Activer » de ce compte.
        if data.get("platform") and data.get("account_id"):
            return f"/comptes?reconnect={data['platform']}:{int(data['account_id'])}#{data['platform']}"
        return "/comptes"
    if kind == "storage":
        return "/bibliotheque"
    if data.get("video_id"):
        return f"/videos/{data['video_id']}"
    return "/planning"


def _comments_text(items: list, lang: Optional[str]) -> tuple[str, str]:
    n = len(items)
    first = items[0]
    title = _t("Nouveau commentaire" if n == 1 else f"{n} nouveaux commentaires", lang)
    body = _colon(first.author or _t("Quelqu’un", lang), _short(first.text, 110 if n == 1 else 70), lang)
    if n > 1:
        body += " " + _t(f"(et {n - 1} autre{'s' if n > 2 else ''})", lang)
    return title, body


class _Fanout:
    """Un événement → téléphones (Expo), cloche du site (une ligne par personne) et navigateurs (Web Push).

    Le téléphone et la cloche ont chacun leur réservation (`kind` et `n_kind` dans cm_push_events) : la cloche
    reçoit tout, même sans téléphone ; le téléphone garde son comportement (événement gardé tant qu'aucun
    appareil n'existe). Le navigateur suit la cloche et les réglages de chaque abonnement."""

    def __init__(self, db: AsyncSession, devices: list, subs: list):
        self.db = db
        self.devices = devices
        self.by_user: dict[int, list[CmMobileDevice]] = {}
        for d in devices:
            self.by_user.setdefault(d.user_id, []).append(d)
        self.subs_by_user: dict[int, list[CmWebPushSubscription]] = {}
        for s in subs:
            self.subs_by_user.setdefault(s.user_id, []).append(s)
        self.events: list[dict] = []
        self.phone_comments: dict[int, list] = {}      # appareil → commentaires
        self.bell_comments: dict[int, list] = {}       # personne → commentaires
        self.mobile: list[dict] = []
        self.web: list[dict] = []

    @classmethod
    async def load(cls, db: AsyncSession) -> "_Fanout":
        devices = (await db.execute(select(CmMobileDevice).where(
            CmMobileDevice.push_token.is_not(None), CmMobileDevice.revoked_at.is_(None)))).scalars().all()
        subs = []
        if web_push.enabled():
            subs = (await db.execute(select(CmWebPushSubscription))).scalars().all()
        return cls(db, list(devices), list(subs))

    async def reserve(self, key: str, ref_id: int) -> tuple[bool, bool]:
        """(téléphone, cloche) : chaque canal ne part qu'une fois par événement."""
        phone = bool(self.devices) and await _reserve(self.db, key, ref_id)
        bell = await _reserve(self.db, "n_" + key, ref_id)
        return phone, bell

    def add(self, uids: Iterable[int], *, kind: str, pref: str, title, body, data: dict, bell_data: dict,
            phone: bool, bell: bool, platform: Optional[str] = None, account_id: Optional[int] = None,
            tag: Optional[str] = None) -> None:
        """`title` et `body` en français, ou fonctions de la langue (texte composé)."""
        if phone or bell:
            self.events.append({"uids": list(uids), "kind": kind, "pref": pref, "title": title, "body": body,
                                "data": data, "bell_data": {**bell_data, "link": _link(kind, bell_data)},
                                "phone": phone, "bell": bell, "platform": platform, "account_id": account_id,
                                "tag": tag or kind})

    def comment(self, c, uids: Iterable[int], phone: bool, bell: bool) -> None:
        for uid in uids:
            if phone:
                for d in self.by_user.get(uid, []):
                    if wants(d, "comments", c.platform, c.account_id):
                        self.phone_comments.setdefault(d.id, []).append(c)
            if bell:
                self.bell_comments.setdefault(uid, []).append(c)

    def _web(self, sub: CmWebPushSubscription, title: str, body: str, data: dict, tag: str) -> None:
        self.web.append({"sub_id": sub.id, "endpoint": sub.endpoint, "p256dh": sub.p256dh, "auth": sub.auth,
                         "payload": {"title": title, "body": body, "url": data.get("link") or "/", "tag": tag,
                                     "kind": data.get("kind"), "platform": data.get("platform")}})

    def _bell(self, uid: int, kind: str, title: str, body: str, data: dict) -> None:
        self.db.add(CmNotification(user_id=uid, kind=kind, title=_short(title, 200), body=body, data=data,
                                   created_at=utcnow()))

    async def finish(self) -> None:
        uids: set[int] = set(self.bell_comments)
        for e in self.events:
            uids.update(e["uids"])
        uids.update(d.user_id for d in self.devices if d.id in self.phone_comments)
        langs = await _languages(self.db, uids)
        for e in self.events:
            for uid in e["uids"]:
                lang = langs.get(uid)
                title = e["title"](lang) if callable(e["title"]) else _t(e["title"], lang)
                body = e["body"](lang) if callable(e["body"]) else _t(e["body"], lang)
                if e["phone"]:
                    for d in self.by_user.get(uid, []):
                        if wants(d, e["pref"], e["platform"], e["account_id"]):
                            self.mobile.append({"to": d.push_token, "title": title, "body": body, "data": e["data"],
                                                "sound": "default", "_device": d.id})
                if e["bell"]:
                    data = {**e["bell_data"], "kind": e["kind"]}
                    self._bell(uid, e["kind"], title, body, data)
                    for s in self.subs_by_user.get(uid, []):
                        if _wants(s.prefs, e["pref"], e["platform"], e["account_id"]):
                            self._web(s, title, body, data, e["tag"])
        dev_by_id = {d.id: d for d in self.devices}
        for dev_id, items in self.phone_comments.items():
            title, body = _comments_text(items, langs.get(dev_by_id[dev_id].user_id))
            self.mobile.append({"to": dev_by_id[dev_id].push_token, "title": title, "body": body,
                                "data": {"type": "comment", "comment_id": items[0].id}, "sound": "default",
                                "_device": dev_id})
        for uid, items in self.bell_comments.items():
            lang = langs.get(uid)
            first = items[0]
            data = {"type": "comment", "kind": "comments", "comment_id": first.id, "platform": first.platform,
                    "account_id": first.account_id, "count": len(items), "link": _link("comments", {})}
            title, body = _comments_text(items, lang)
            self._bell(uid, "comments", title, body, data)
            for s in self.subs_by_user.get(uid, []):
                mine = [c for c in items if _wants(s.prefs, "comments", c.platform, c.account_id)]
                if mine:
                    t, b = _comments_text(mine, lang)
                    self._web(s, t, b, {**data, "platform": mine[0].platform}, "comments")


async def _collect_events(db: AsyncSession, fan: _Fanout) -> None:
    from src.models.cm import CmVideo
    audience = _Audience(db)
    since = utcnow() - WINDOW

    rows = (await db.execute(select(CmTarget, CmPost).join(CmPost, CmPost.id == CmTarget.post_id).where(
        CmTarget.status.in_(list(KIND_OF_STATUS)), CmTarget.updated_at >= since).order_by(CmTarget.id))).all()
    for t, post in rows:
        kind = KIND_OF_STATUS[t.status]
        phone, bell = await fan.reserve(kind, t.id)
        if not (phone or bell):
            continue
        uids = await audience.users(post, t.platform, t.account_id)
        label = PLATFORM_LABEL.get(t.platform, t.platform)
        title = _short(post.title, 80)
        data = {"type": kind, "post_id": post.id, "target_id": t.id}
        bell_data = {**data, "platform": t.platform, "account_id": t.account_id}
        if kind == "published":
            video_id = (await db.execute(select(CmVideo.id).where(CmVideo.target_id == t.id).limit(1))).scalar_one_or_none()
            if video_id:
                bell_data["video_id"] = video_id
        common = dict(phone=phone, bell=bell, platform=t.platform, account_id=t.account_id, tag=f"{kind}-{t.id}")
        if kind == "published" and post.rights in ("protected", "unknown"):
            # Œuvre protégée (ou droits inconnus) : publiée, mais à surveiller (réclamations de droits d'auteur).
            extra = {"url": t.url, "rights": post.rights}
            fan.add(uids, kind=kind, pref="published", title="⚠️ Œuvre protégée publiée",
                    body=f"{title} · {label} : surveillez les réclamations de droits d'auteur (son coupé, vidéo bloquée).",
                    data={**data, **extra}, bell_data={**bell_data, **extra}, **common)
        elif kind == "published":
            fan.add(uids, kind=kind, pref="published", title="Vidéo publiée",
                    body=lambda lang, title=title, label=label: f"{title} · {label}",
                    data={**data, "url": t.url}, bell_data={**bell_data, "url": t.url}, **common)
        elif kind == "failed":
            err = t.error_message
            fan.add(uids, kind=kind, pref="failed", title=f"Échec sur {label}",
                    body=lambda lang, err=err, title=title: _colon(
                        title, _short(_t(err or "", lang), 120) or _t("voir le planning", lang), lang),
                    data=data, bell_data=bell_data, **common)
        else:
            fan.add(uids, kind=kind, pref="draft", title="Brouillon TikTok à publier",
                    body=f"{title} : copiez la légende et publiez dans TikTok.", data=data, bell_data=bell_data, **common)

    # Stockage Drive de l'espace : passage à 90 % puis à 100 % (une fois par passage, noté par cm_storage.alerts).
    links = (await db.execute(select(CmDriveLink).where(CmDriveLink.revoked_at.is_(None),
                                                        CmDriveLink.storage_alert.is_not(None),
                                                        CmDriveLink.storage_alert_at >= since))).scalars().all()
    for link in links:
        phone, bell = await fan.reserve(f"storage_{link.storage_alert}",
                                        link.id * 10000 + (link.storage_alert_seq or 0) % 10000)
        if not (phone or bell):
            continue
        if link.organization_id is None:
            uids = [link.owner_user_id]
        else:
            uids = list((await db.execute(select(Membership.user_id).where(
                Membership.organization_id == link.organization_id))).scalars())
        data = {"type": "storage", "state": link.storage_alert, "org_id": link.organization_id}
        common = dict(kind="storage", pref="storage", data=data, bell_data=data, phone=phone, bell=bell, tag="storage")
        if link.storage_alert == "full":
            fan.add(uids, title="Stockage Drive plein",
                    body="Les nouvelles publications sont bloquées : libérez de la place ou changez la conservation.", **common)
        else:
            fan.add(uids, title="Stockage Drive presque plein",
                    body="Plus de 90 % utilisés : pensez à libérer de la place ou à changer la conservation.", **common)

    # Comptes passés « à reconnecter » (jeton expiré ou retiré) : une fois par compte et par jour au plus.
    from src.services.cm_service import MODELS
    for platform, model in MODELS.items():
        accounts = (await db.execute(select(model).where(
            model.needs_reconnect.is_(True), model.revoked_at.is_(None), model.updated_at >= since))).scalars().all()
        for acc in accounts:
            day = int(acc.updated_at.timestamp() // 86400) % 100000
            phone, bell = await fan.reserve(f"reconnect_{platform}", acc.id * 100000 + day)
            if not (phone or bell):
                continue
            label = PLATFORM_LABEL.get(platform, platform)
            name = getattr(acc, "username", None) or getattr(acc, "display_name", None) or getattr(acc, "title", None) or ""
            data = {"type": "reconnect", "platform": platform, "account_id": acc.id}
            fan.add(await audience.users(acc, platform, acc.id), kind="reconnect", pref="failed",
                    title=f"{label} à reconnecter",
                    body=lambda lang, name=name, label=label: _colon(
                        name or label, _t("les publications sur ce compte sont en pause", lang), lang),
                    data=data, bell_data=data, phone=phone, bell=bell, platform=platform, account_id=acc.id,
                    tag=f"reconnect-{platform}-{acc.id}")

    # Nouvelles permissions Instagram disponibles (commentaires, messages) pour un compte connecté avant :
    # une notification par compte et par ensemble de permissions manquantes (une reconnexion suffit).
    import zlib
    from src.models.cm import IG_MODE_API, InstagramAccount
    from src.services import instagram_service as ig
    igs = (await db.execute(select(InstagramAccount).where(
        InstagramAccount.mode == IG_MODE_API, InstagramAccount.revoked_at.is_(None),
        InstagramAccount.needs_reconnect.is_(False)))).scalars().all()
    for acc in igs:
        missing = ig.missing_scopes(acc)
        if not missing:
            continue
        phone, bell = await fan.reserve("perm_instagram", zlib.crc32(f"{acc.id}:{','.join(sorted(missing))}".encode()) & 0x7FFFFFFF)
        if not (phone or bell):
            continue
        data = {"type": "reconnect", "platform": "instagram", "account_id": acc.id}
        fan.add(await audience.users(acc, "instagram", acc.id), kind="reconnect", pref="failed",
                title="Instagram : nouvelles permissions",
                body=lambda lang, name=acc.username or "Instagram": _colon(
                    f"@{name}", _t("activez les commentaires et messages (page Comptes)", lang), lang),
                data=data, bell_data=data, phone=phone, bell=bell, platform="instagram", account_id=acc.id,
                tag=f"perm-instagram-{acc.id}")

    from src.models.youtube import YouTubeAccount
    from src.services import youtube_service as yt
    if settings.YOUTUBE_SCOPE_MODE == "force_ssl":
        yts = (await db.execute(select(YouTubeAccount).where(
            YouTubeAccount.revoked_at.is_(None), YouTubeAccount.needs_reconnect.is_(False)))).scalars().all()
        for acc in yts:
            missing = yt.missing_scopes(acc)
            if not missing:
                continue
            phone, bell = await fan.reserve("perm_youtube", zlib.crc32(f"{acc.id}:{','.join(sorted(missing))}".encode()) & 0x7FFFFFFF)
            if not (phone or bell):
                continue
            data = {"type": "reconnect", "platform": "youtube", "account_id": acc.id}
            fan.add(await audience.users(acc, "youtube", acc.id), kind="reconnect", pref="failed",
                    title="YouTube : nouvelle permission",
                    body=lambda lang, name=(acc.title or "YouTube"): _colon(name, _t("activez les commentaires (page Comptes)", lang), lang),
                    data=data, bell_data=data, phone=phone, bell=bell, platform="youtube", account_id=acc.id,
                    tag=f"perm-youtube-{acc.id}")

    comments = (await db.execute(select(CmComment).where(
        CmComment.status == "new", CmComment.created_at >= since).order_by(CmComment.id))).scalars().all()
    for c in comments:
        phone, bell = await fan.reserve("comment", c.id)
        if phone or bell:
            fan.comment(c, await audience.users(c, c.platform, c.account_id), phone, bell)


async def send(db: AsyncSession, messages: list[dict]) -> int:
    """Envoie par paquets de 100 ; un téléphone désinstallé (DeviceNotRegistered) perd son jeton."""
    sent = 0
    dead: set[int] = set()
    async with httpx.AsyncClient(timeout=20, transport=_transport) as client:
        for i in range(0, len(messages), 100):
            chunk = messages[i:i + 100]
            payload = [{k: v for k, v in m.items() if not k.startswith("_")} for m in chunk]
            try:
                r = await client.post(EXPO_PUSH_URL, json=payload, headers={"Accept": "application/json"})
                tickets = (r.json() or {}).get("data") or []
            except Exception as exc:
                logger.warning("cm push : envoi en échec (%s)", type(exc).__name__)
                continue
            for m, ticket in zip(chunk, tickets):
                if ticket.get("status") == "ok":
                    sent += 1
                elif (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
                    dead.add(m["_device"])
    if dead:
        for d in (await db.execute(select(CmMobileDevice).where(CmMobileDevice.id.in_(dead)))).scalars():
            d.push_token = None
        await db.commit()
    return sent


async def send_web(db: AsyncSession, messages: list[dict]) -> int:
    """Notifications du navigateur ; un abonnement mort (404/410) est supprimé. Ne lève jamais."""
    if not messages:
        return 0
    try:
        ok, dead = await web_push.send_all(messages)
        if ok:
            for s in (await db.execute(select(CmWebPushSubscription).where(CmWebPushSubscription.id.in_(ok)))).scalars():
                s.last_used_at = utcnow()
        if dead:
            await db.execute(delete(CmWebPushSubscription).where(CmWebPushSubscription.id.in_(dead)))
        await db.commit()
        return len(ok)
    except Exception:
        logger.exception("web push : passage en échec")
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return 0


async def purge(db: AsyncSession) -> None:
    """Cloche : notifications de plus de 30 jours effacées."""
    await db.execute(delete(CmNotification).where(CmNotification.created_at < utcnow() - KEEP_NOTIFICATIONS))
    await db.commit()


async def direct_messages(events: list[dict], session_factory: Optional[Callable] = None) -> int:
    """Notification immédiate d'un message privé Instagram reçu (webhook Meta).
    events : [{ig_id, mid, text}] ; un même message (renvoyé par Meta) n'est notifié qu'une fois."""
    if not events:
        return 0
    import zlib
    from sqlalchemy import or_
    from src.models.cm import IG_MODE_API, InstagramAccount
    async with (session_factory or AsyncSessionLocal)() as db:
        fan = await _Fanout.load(db)
        audience = _Audience(db)
        for ev in events:
            accs = (await db.execute(select(InstagramAccount).where(
                InstagramAccount.revoked_at.is_(None), InstagramAccount.mode == IG_MODE_API,
                or_(InstagramAccount.ig_user_id == ev["ig_id"], InstagramAccount.ig_app_user_id == ev["ig_id"])))).scalars().all()
            for acc in accs:
                phone, bell = await fan.reserve("dm", zlib.crc32(f"{acc.id}:{ev['mid']}".encode()) & 0x7FFFFFFF)
                if not (phone or bell):
                    continue
                text = ev.get("text")
                data = {"type": "dm", "account_id": acc.id}
                fan.add(await audience.users(acc, "instagram", acc.id), kind="messages", pref="messages",
                        title=lambda lang, u=acc.username: _t("Message privé", lang) + f" · @{u}",
                        body=lambda lang, text=text: _short(text, 140) or _t("Nouveau message", lang),
                        data=data, bell_data={**data, "platform": "instagram"}, phone=phone, bell=bell,
                        platform="instagram", account_id=acc.id, tag=f"dm-{acc.id}")
        await fan.finish()
        await db.commit()
        sent = await send(db, fan.mobile) if fan.mobile else 0
        await send_web(db, fan.web)
        return sent


async def tick(db: AsyncSession) -> int:
    try:
        await purge(db)
    except Exception:
        logger.exception("cm notifications : purge en échec")
        await db.rollback()
    box = await gather(db)
    sent = await send(db, box.mobile) if box.mobile else 0
    await send_web(db, box.web)
    return sent


async def _loop(session_factory: Callable = AsyncSessionLocal) -> None:
    while True:
        try:
            if await _tick_lock.claim(str(int(time.time() // TICK_SECONDS))):
                async with session_factory() as db:
                    await tick(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("cm push : passage en échec")
        await asyncio.sleep(TICK_SECONDS)


def start_scheduler() -> None:
    global _task
    if _task is None:
        _task = asyncio.create_task(_loop())


async def stop_scheduler() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
