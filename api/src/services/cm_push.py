"""Notifications de Chapote CM, envoyées une fois par minute : téléphones (Expo Push), cloche du site,
navigateurs (Web Push) et e-mails des alertes importantes.

Lit ce qui vient de se passer (15 dernières minutes) sans toucher au code de publication :
- cible passée `PUBLISHED` → « Vidéo publiée » (podcast : « Épisode publié ») ; `FAILED` → « Échec de publication » ;
  `INBOX` → « À terminer dans TikTok » ;
- commentaires `new` arrivés → « N nouveaux commentaires » (un message par téléphone) ;
- brouillons préparés depuis le Drive → « Nouvelles vidéos à valider » ;
- stockage Drive à 90 % / 100 %, compte à reconnecter, nouvelles permissions à accorder.
Chaque événement est réservé dans `cm_push_events` (clé unique) avant l'envoi : jamais deux fois.
Clé de groupe (`group_key`, une par vidéo et par cause) : une seule ligne ouverte par personne et par groupe ;
`close_group` la ferme pour toutes les personnes (`resolved` ou `expired`).
Destinataires : les personnes qui voient le compte (son propriétaire, et les personnes à qui un groupe qui le
contient est partagé, selon leur périmètre cm). Un téléphone ne reçoit rien d'une plateforme que son app ne sait pas
afficher (CmMobileDevice.platforms, services/cm_clients.py).

Types et règles : services/cm_notif_catalog.py ; réglages de chaque personne (les mêmes sur tous ses
appareils, exceptions par compte) : services/cm_notif_prefs.py. La cloche reçoit tout (une ligne
`cm_notifications` par personne, gardée 30 jours) ; chaque téléphone et chaque navigateur dont « Recevoir ici »
est activé reçoit ce que la personne a gardé. Personne active sur le site depuis moins de 2 minutes : pas de
téléphone pour le même événement (elle le voit déjà ; sauf alerte de sécurité). E-mails :
services/cm_notif_email.py. Le navigateur et l'e-mail partent après le téléphone et ne peuvent jamais le
bloquer ni le faire échouer.
"""
import asyncio
import logging
import time
import zlib
from datetime import timedelta
from typing import Awaitable, Callable, Iterable, Optional

import httpx
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.i18n import tr
from src.models.cm import T_FAILED, T_INBOX, T_MANUAL, T_PUBLISHED, CmComment, CmDriveLink, CmPost, CmTarget
from src.models.cm_media import CmMediaStorage
from src.models.cm_mobile import CmMobileDevice, CmPushEvent
from src.models.cm_notifications import CmNotification, CmWebPushSubscription
from src.services import cm_notif_catalog as catalog
from src.services import cm_clients, cm_notif_email, cm_notif_prefs, platforms, web_push
from src.models.user import Membership, Organization, User
from src.services.rate_limit import SingleUseTokens

logger = logging.getLogger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
WINDOW = timedelta(minutes=15)
KEEP_NOTIFICATIONS = timedelta(days=30)
TICK_SECONDS = 60
# Façade de compatibilité : {nom: « TikTok »…} du registre (mêmes clés, même ordre). Le module lit le registre à
# l'appel (`_label`) : nom brut pour une plateforme inconnue, comme l'ancien PLATFORM_LABEL.get(p, p).
PLATFORM_LABEL = platforms.labels()


def _label(platform: str) -> str:
    a = platforms.find(platform)
    return a.label if a is not None else platform
# Statut de la cible → type du catalogue.
# MANUAL : publication programmée coupée pour la plateforme (services/cm_diffusion.py) : « C'est l'heure pour … ».
KIND_OF_STATUS = {T_PUBLISHED: "published", T_FAILED: "failed", T_INBOX: "tiktok_inbox", T_MANUAL: "manual_due"}

_tick_lock = SingleUseTokens("rl:cmpushtick:", TICK_SECONDS - 5)
_task: Optional[asyncio.Task] = None
# Transport httpx injectable (tests : httpx.MockTransport).
_transport: Optional[httpx.AsyncBaseTransport] = None


async def _account_name(db: AsyncSession, platform: str, account_id: Optional[int]) -> str:
    """Nom lisible du compte (« @kiwi.signal »), vide si introuvable."""
    a = platforms.find(platform)
    if a is None or not account_id:
        return ""
    acc = await db.get(a.model, account_id)
    if acc is None:
        return ""
    user = getattr(acc, "username", None)
    if user:
        return user if user.startswith("@") else f"@{user}"
    return getattr(acc, "display_name", None) or getattr(acc, "title", None) or getattr(acc, "name", None) or ""


def _short(text: Optional[str], n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _t(text: str, lang: Optional[str]) -> str:
    """Texte français, traduit en anglais si le destinataire a choisi « en »."""
    return tr(text, "en") if lang == "en" else text


def _colon(a: str, b: str, lang: Optional[str]) -> str:
    return f"{a}: {b}" if lang == "en" else f"{a} : {b}"


async def _reserve(db: AsyncSession, kind: str, ref_id: int) -> bool:
    res = await db.execute(pg_insert(CmPushEvent).values(kind=kind, ref_id=ref_id, created_at=utcnow())
                           .on_conflict_do_nothing(index_elements=["kind", "ref_id"]).returning(CmPushEvent.id))
    return res.scalar_one_or_none() is not None


def _crc(text: str) -> int:
    return zlib.crc32(text.encode()) & 0x7FFFFFFF


class _Audience:
    """Qui voit quel compte : calculé une fois par passage."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self._tenants: dict = {}
        self._members: dict = {}

    async def _tenant(self, user: User, org_id: Optional[int]):
        key = (user.id, org_id)
        if key not in self._tenants:
            from src.services.cm_tenant import tenant as _tenant
            try:
                self._tenants[key] = await _tenant(self.db, user, org_id)
            except Exception:
                self._tenants[key] = None
        return self._tenants[key]

    async def _people(self, row) -> list[User]:
        """Personnes actives qui peuvent voir le tiroir de `row` : son propriétaire et les personnes qui ont accepté un
        partage de l'un de ses groupes (compte TikTok / YouTube d'une équipe de l'Espace client chapote.fr : ses
        membres)."""
        if row.organization_id is None:
            key = ("user", row.owner_user_id)
            if key not in self._members:
                from src.models.cm import CmGroup, CmGroupShare
                guests = (await self.db.execute(select(CmGroupShare.user_id).join(CmGroup, CmGroup.id == CmGroupShare.group_id)
                                                .where(CmGroup.owner_user_id == row.owner_user_id,
                                                       CmGroup.organization_id.is_(None), CmGroupShare.status == "accepted",
                                                       CmGroupShare.user_id.is_not(None)).distinct())).scalars().all()
                self._members[key] = [row.owner_user_id] + sorted(set(guests) - {row.owner_user_id})
            candidates = self._members[key]
        else:
            if row.organization_id not in self._members:
                self._members[row.organization_id] = list((await self.db.execute(select(Membership.user_id).where(
                    Membership.organization_id == row.organization_id))).scalars())
            candidates = self._members[row.organization_id]
        out = []
        for uid in candidates:
            user = await self.db.get(User, uid)
            if user is not None and user.is_active:
                out.append(user)
        return out

    async def users(self, row, platform: str, account_id: int) -> list[int]:
        """Personnes qui voient ce compte."""
        from src.services import cm_access
        out = []
        for user in await self._people(row):
            tenant = await self._tenant(user, cm_access.space_of(row, user.id))
            if tenant is not None and cm_access.account_allowed(tenant, platform, account_id):
                out.append(user.id)
        return out

    async def reviewers(self, row, proposals: list, sources: dict) -> list[int]:
        """Personnes qui peuvent valider au moins un de ces brouillons (dossier visible, « Peut publier » sur un
        compte visé ; sans compte visé : rôle d'édition dans l'espace)."""
        from src.services import cm_access
        out = []
        for user in await self._people(row):
            tenant = await self._tenant(user, cm_access.space_of(row, user.id))
            if tenant is None:
                continue
            for p in proposals:
                src = sources.get(p.source_id)
                if src is None or not cm_access.group_allowed(tenant, src.group_id):
                    continue
                keys = [k.split(":", 1) for k in p.accounts or [] if ":" in k]
                roles = [cm_access.role_for(tenant, pl, int(a)) for pl, a in keys
                         if a.isdigit() and cm_access.account_allowed(tenant, pl, int(a))] if keys else [
                    getattr(tenant, "cm_role", "admin")]
                if any(cm_access.LEVEL.get(r, 0) >= 1 for r in roles):
                    out.append(user.id)
                    break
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
    people = await cm_notif_prefs.people(db, (d.user_id for d in rows), {})
    for d in rows:
        lang = people[d.user_id].lang(d.locale)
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
    """Messages du téléphone à envoyer (et événements réservés, lignes de la cloche écrites, e-mails partis).
    Aucun appel réseau vers Expo ni les navigateurs."""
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
    """Page du site ouverte au clic sur la notification (cloche ou navigateur). `kind` : celui de la cloche."""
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
        return "/reglages/stockage"
    if kind == "drafts_ready":
        return "/a-valider"
    if kind == "new_login":
        return "/reglages/securite#appareils"
    if kind == "beta_signup":
        return "/admin/beta"
    if kind == "chain":
        rule = str(data.get("rule_id") or "")
        return f"/chain/{int(rule)}" if rule.isdigit() and int(rule) > 0 else "/chain"
    if data.get("video_id"):
        return f"/videos/{data['video_id']}"
    return "/planning"


def _email_link(key: str, platform: Optional[str], account_id: Optional[int], link: Optional[str] = None) -> str:
    """Page ouverte depuis l'e-mail d'une alerte importante. `link` : celui de la cloche."""
    if key in ("reconnect", "permissions") and platform and account_id is not None:
        return f"/comptes?compte={platform}:{int(account_id)}"
    if key == "chain" and link:
        return link
    return {"failed": "/planning", "storage": "/reglages/stockage", "new_login": "/reglages/securite#appareils",
            "chain": "/chain"}.get(key, "/comptes")


def _comments_text(items: list, lang: Optional[str]) -> tuple[str, str]:
    n = len(items)
    first = items[0]
    title = _t("Nouveau commentaire" if n == 1 else f"{n} nouveaux commentaires", lang)
    body = _colon(first.author or _t("Quelqu’un", lang), _short(first.text, 110 if n == 1 else 70), lang)
    if n > 1:
        body += " " + _t(f"(et {n - 1} autre{'s' if n > 2 else ''})", lang)
    return title, body


class _Fanout:
    """Un événement → téléphones (Expo), cloche du site (une ligne par personne), navigateurs (Web Push) et
    e-mail, selon les réglages de chaque personne.

    Le téléphone et la cloche ont chacun leur réservation (`kind` et `n_kind` dans cm_push_events) : la cloche
    reçoit tout, même sans téléphone ; le téléphone garde son comportement (événement gardé tant qu'aucun
    appareil ne le reçoit). Le navigateur et l'e-mail suivent la cloche."""

    def __init__(self, db: AsyncSession, devices: list, subs: list, levels: dict[str, str]):
        self.db = db
        self.devices = devices
        self.levels = levels
        self.by_user: dict[int, list[CmMobileDevice]] = {}
        for d in devices:
            self.by_user.setdefault(d.user_id, []).append(d)
        self.subs_by_user: dict[int, list[CmWebPushSubscription]] = {}
        for s in subs:
            self.subs_by_user.setdefault(s.user_id, []).append(s)
        self.events: list[dict] = []
        self.phone_comments: dict[int, list] = {}      # personne → commentaires (téléphones)
        self.bell_comments: dict[int, list] = {}       # personne → commentaires (cloche, navigateurs)
        self.mobile: list[dict] = []
        self.web: list[dict] = []

    @classmethod
    async def load(cls, db: AsyncSession, user_ids: Optional[list[int]] = None) -> "_Fanout":
        """Téléphones et navigateurs qui reçoivent ici (« Recevoir ici » activé) ; `user_ids` : ceux-là seulement."""
        q = select(CmMobileDevice).where(CmMobileDevice.push_token.is_not(None), CmMobileDevice.revoked_at.is_(None),
                                         CmMobileDevice.enabled.is_(True))
        if user_ids is not None:
            q = q.where(CmMobileDevice.user_id.in_(user_ids))
        devices = (await db.execute(q)).scalars().all()
        subs = []
        if web_push.enabled():
            from sqlalchemy import or_
            from src.models.auth_session import UserSession
            # Abonnement d'une session fermée (révoquée, expirée) : plus rien n'y part, même avant son nettoyage.
            now = utcnow()
            q = (select(CmWebPushSubscription)
                 .outerjoin(UserSession, UserSession.id == CmWebPushSubscription.session_id)
                 .where(CmWebPushSubscription.enabled.is_(True),
                        or_(CmWebPushSubscription.session_id.is_(None),
                            (UserSession.revoked_at.is_(None)) & (UserSession.expires_at > now))))
            if user_ids is not None:
                q = q.where(CmWebPushSubscription.user_id.in_(user_ids))
            subs = (await db.execute(q)).scalars().all()
        return cls(db, list(devices), list(subs), await catalog.levels(db))

    async def reserve(self, key: str, ref_id: int) -> tuple[bool, bool]:
        """(téléphone, cloche) : chaque canal ne part qu'une fois par événement."""
        phone = bool(self.devices) and await _reserve(self.db, key, ref_id)
        bell = await _reserve(self.db, "n_" + key, ref_id)
        return phone, bell

    def add(self, uids: Iterable[int], *, key: str, title, body, data: dict, bell_data: dict,
            phone: bool, bell: bool, platform: Optional[str] = None, account_id: Optional[int] = None,
            tag: Optional[str] = None, group: Optional[str] = None, email: bool = True,
            group_key: Optional[str] = None) -> None:
        """`key` : type du catalogue ; `title` et `body` en français, ou fonctions de la langue (texte composé).
        `group` : ce qui distingue deux e-mails du même type (défaut : le compte). `email=False` : l'appelant
        envoie lui-même son e-mail (invitation : texte complet de services/cm_share.py). `bell_data.link` donné
        par l'appelant : page de la cloche, du navigateur et de l'e-mail ; sinon l'e-mail garde `_email_link`.
        `group_key` : rien de plus pour une personne qui a encore une ligne ouverte de ce groupe."""
        if phone or bell:
            kind = catalog.TYPES[key].bell_kind
            self.events.append({"uids": list(uids), "key": key, "kind": kind, "title": title, "body": body,
                                "data": data, "phone": phone, "bell": bell, "platform": platform,
                                "account_id": account_id, "tag": tag or kind,
                                "bell_data": {**bell_data, "pref": key, "link": bell_data.get("link") or _link(kind, bell_data)},
                                "email_link": bell_data.get("link"), "group_key": group_key,
                                "group": group or (f"{platform}:{account_id}" if platform else ""), "email": email})

    def comment(self, c, uids: Iterable[int], phone: bool, bell: bool) -> None:
        for uid in uids:
            if phone:
                self.phone_comments.setdefault(uid, []).append(c)
            if bell:
                self.bell_comments.setdefault(uid, []).append(c)

    def _web(self, sub: CmWebPushSubscription, title: str, body: str, data: dict, tag: str) -> None:
        self.web.append({"sub_id": sub.id, "endpoint": sub.endpoint, "p256dh": sub.p256dh, "auth": sub.auth,
                         "payload": {"title": title, "body": body, "url": data.get("link") or "/", "tag": tag,
                                     "kind": data.get("kind"), "pref": data.get("pref"),
                                     "platform": data.get("platform")}})

    def _bell(self, uid: int, kind: str, title: str, body: str, data: dict, group_key: Optional[str] = None) -> None:
        self.db.add(CmNotification(user_id=uid, kind=kind, title=_short(title, 200), body=body, data=data,
                                   created_at=utcnow(), group_key=group_key))

    async def _open_groups(self, uids: set[int]) -> set[tuple[int, str]]:
        """(personne, clé de groupe) qui ont déjà une ligne ouverte, pour les clés des événements à envoyer."""
        keys = {e["group_key"] for e in self.events if e["group_key"]}
        if not keys or not uids:
            return set()
        # Deux émissions simultanées d'une même clé ne créent qu'une ligne ouverte : la seconde attend la validation.
        for k in sorted(keys):
            await self.db.execute(select(func.pg_advisory_xact_lock(func.hashtext(k))))
        rows = (await self.db.execute(select(CmNotification.user_id, CmNotification.group_key).where(
            CmNotification.group_key.in_(keys), CmNotification.closed_at.is_(None),
            CmNotification.user_id.in_(uids)))).all()
        return {(uid, key) for uid, key in rows}

    async def finish(self) -> None:
        uids: set[int] = set(self.bell_comments) | set(self.phone_comments)
        for e in self.events:
            uids.update(e["uids"])
        people = await cm_notif_prefs.people(self.db, uids, self.levels)
        open_groups = await self._open_groups(uids)
        now = utcnow()
        alerts: list[cm_notif_email.Alert] = []
        cache: dict[tuple[int, Optional[str]], tuple[str, str]] = {}

        def text(i: int, e: dict, lang: Optional[str]) -> tuple[str, str]:
            if (i, lang) not in cache:
                cache[(i, lang)] = (e["title"](lang) if callable(e["title"]) else _t(e["title"], lang),
                                    e["body"](lang) if callable(e["body"]) else _t(e["body"], lang))
            return cache[(i, lang)]

        for i, e in enumerate(self.events):
            key, t = e["key"], catalog.TYPES[e["key"]]
            where = (e["platform"], e["account_id"])
            for uid in e["uids"]:
                if e["group_key"] and (uid, e["group_key"]) in open_groups:
                    continue
                person = people[uid]
                prefs = person.prefs
                if e["phone"] and not (t.quiet_when_on_site and person.on_site(now)) and prefs.wants(key, "phone", *where):
                    for d in self.by_user.get(uid, []):
                        if e["platform"] and not cm_clients.knows(d.platforms, e["platform"]):
                            continue           # app qui ne sait pas afficher cette plateforme : écran vide à l'ouverture
                        title, body = text(i, e, person.lang(d.locale))
                        self.mobile.append({"to": d.push_token, "title": title, "body": body, "data": e["data"],
                                            "sound": "default", "_device": d.id})
                if not e["bell"]:
                    continue
                title, body = text(i, e, person.lang())
                data = {**e["bell_data"], "kind": e["kind"]}
                self._bell(uid, e["kind"], title, body, data, e["group_key"])
                if e["group_key"]:
                    open_groups.add((uid, e["group_key"]))
                if prefs.wants(key, "web", *where):
                    for s in self.subs_by_user.get(uid, []):
                        self._web(s, *text(i, e, person.lang(s.locale)), data, e["tag"])
                if t.email and e["email"] and prefs.wants(key, "email", *where):
                    alerts.append(cm_notif_email.Alert(uid, key, e["group"], title, body,
                                                       e["email_link"] or _email_link(key, *where, e["bell_data"]["link"])))
        for uid, items in self.phone_comments.items():
            person = people[uid]
            mine = [c for c in items if person.prefs.wants("comments", "phone", c.platform, c.account_id)]
            if not mine or person.on_site(now):
                continue
            for d in self.by_user.get(uid, []):
                known = [c for c in mine if cm_clients.knows(d.platforms, c.platform)]
                if not known:
                    continue
                title, body = _comments_text(known, person.lang(d.locale))
                self.mobile.append({"to": d.push_token, "title": title, "body": body,
                                    "data": {"type": "comment", "comment_id": known[0].id}, "sound": "default",
                                    "_device": d.id})
        for uid, items in self.bell_comments.items():
            person = people[uid]
            first = items[0]
            data = {"type": "comment", "kind": "comments", "pref": "comments", "comment_id": first.id,
                    "platform": first.platform, "account_id": first.account_id, "count": len(items),
                    "link": _link("comments", {})}
            title, body = _comments_text(items, person.lang())
            self._bell(uid, "comments", title, body, data)
            mine = [c for c in items if person.prefs.wants("comments", "web", c.platform, c.account_id)]
            for s in self.subs_by_user.get(uid, []) if mine else []:
                t, b = _comments_text(mine, person.lang(s.locale))
                self._web(s, t, b, {**data, "platform": mine[0].platform}, "comments")
        if alerts:
            await self._email(alerts, people)

    async def _email(self, alerts: list, people: dict) -> None:
        """E-mails des alertes importantes ; une erreur ici ne bloque jamais le reste du passage."""
        try:
            # Point de sauvegarde : une erreur de base ici n'annule pas la cloche ni les téléphones du passage.
            async with self.db.begin_nested():
                users = {u.id: u for u in (await self.db.execute(select(User).where(
                    User.id.in_({a.user_id for a in alerts})))).scalars() if u.is_active and u.email}
                await cm_notif_email.send(self.db, alerts, {
                    uid: (u.email, u.name or u.email, people[uid].lang()) for uid, u in users.items()})
        except Exception:
            logger.exception("cm notifications : e-mails en échec")


async def _target_events(db: AsyncSession, fan: _Fanout, audience: _Audience, where) -> None:
    """Publiée, échec, brouillon TikTok, à publier à la main : cibles arrivées dans un de ces états (`where`)."""
    from src.models.cm import CmVideo
    rows = (await db.execute(select(CmTarget, CmPost).join(CmPost, CmPost.id == CmTarget.post_id).where(
        CmTarget.status.in_(list(KIND_OF_STATUS)), where).order_by(CmTarget.id))).all()
    for t, post in rows:
        key = KIND_OF_STATUS[t.status]
        kind = catalog.TYPES[key].bell_kind           # « draft » pour TikTok : clés de réservation et données inchangées
        phone, bell = await fan.reserve(kind, t.id)
        if not (phone or bell):
            continue
        uids = await audience.users(post, t.platform, t.account_id)
        label = _label(t.platform)
        title = _short(post.title, 80)
        data = {"type": kind, "post_id": post.id, "target_id": t.id}
        bell_data = {**data, "platform": t.platform, "account_id": t.account_id}
        if key == "published":
            video_id = (await db.execute(select(CmVideo.id).where(CmVideo.target_id == t.id).limit(1))).scalar_one_or_none()
            if video_id:
                bell_data["video_id"] = video_id
        common = dict(key=key, phone=phone, bell=bell, platform=t.platform, account_id=t.account_id, tag=f"{kind}-{t.id}")
        if key == "published" and t.platform == "podcast":
            # Un épisode n'est pas une vidéo : il entre dans le flux, que les applis de podcast relèvent d'elles-mêmes.
            fan.add(uids, title="Épisode publié",
                    body=lambda lang, title=title: _colon(title, _t("dans le flux du podcast", lang), lang),
                    data={**data, "url": t.url}, bell_data={**bell_data, "url": t.url}, **common)
        elif key == "published" and post.rights in ("protected", "unknown"):
            # Œuvre protégée (ou droits inconnus) : publiée, mais à surveiller (réclamations de droits d'auteur).
            extra = {"url": t.url, "rights": post.rights}
            fan.add(uids, title="⚠️ Œuvre protégée publiée",
                    body=f"{title} · {label} : surveillez les réclamations de droits d'auteur (son coupé, vidéo bloquée).",
                    data={**data, **extra}, bell_data={**bell_data, **extra}, **common)
        elif key == "published":
            fan.add(uids, title="Vidéo publiée",
                    body=lambda lang, title=title, label=label: f"{title} · {label}",
                    data={**data, "url": t.url}, bell_data={**bell_data, "url": t.url}, **common)
        elif key == "failed":
            err = t.error_message
            fan.add(uids, title=f"Échec sur {label}",
                    body=lambda lang, err=err, title=title: _colon(
                        title, _short(_t(err or "", lang), 120) or _t("voir le planning", lang), lang),
                    data=data, bell_data=bell_data, **common)
        elif key == "manual_due":
            name = await _account_name(db, t.platform, t.account_id)
            fan.add(uids, title=f"C'est l'heure pour {label}",
                    body=lambda lang, title=title, where=name or label: _colon(title, _t(f"à publier sur {where}", lang), lang),
                    data=data, bell_data=bell_data, **common)
        else:
            fan.add(uids, title="À terminer dans TikTok",
                    body=f"{title} : copiez la légende et publiez dans TikTok.", data=data, bell_data=bell_data, **common)


async def notify_targets(db: AsyncSession, target_ids: list[int]) -> int:
    """Notifications des cibles qu'un passage d'envoi vient de traiter (services/cm_jobs.dispatch_pass), envoyées
    tout de suite ; le passage suivant de `tick` ne les renvoie pas (réservations). Comme `notify_person`."""
    async def emit() -> _Fanout:
        fan = await _Fanout.load(db)
        await _target_events(db, fan, _Audience(db), CmTarget.id.in_(target_ids))
        return fan
    return await _deliver(db, "cibles envoyées", emit)


async def _collect_events(db: AsyncSession, fan: _Fanout) -> None:
    audience = _Audience(db)
    since = utcnow() - WINDOW

    await _target_events(db, fan, audience, CmTarget.updated_at >= since)

    # Stockage Drive de l'espace : passage à 90 % puis à 100 % (une fois par passage, noté par cm_storage.alerts).
    links = (await db.execute(select(CmDriveLink).where(CmDriveLink.revoked_at.is_(None),
                                                        CmDriveLink.storage_alert.is_not(None),
                                                        CmDriveLink.storage_alert_at >= since))).scalars().all()
    for link in links:
        phone, bell = await fan.reserve(f"storage_{link.storage_alert}",
                                        link.id * 10000 + (link.storage_alert_seq or 0) % 10000)
        if not (phone or bell):
            continue
        # Un Drive ne prévient que son propriétaire ; identifiant de tiroir relatif à lui (null, le sien).
        uids = [link.owner_user_id]
        data = {"type": "storage", "state": link.storage_alert, "org_id": None}
        common = dict(key="storage", data=data, bell_data=data, phone=phone, bell=bell, tag="storage",
                      group=f"drive:{link.id}:{link.storage_alert}")      # « plein » part même après « presque plein »
        if link.storage_alert == "full":
            fan.add(uids, title="Stockage Drive plein",
                    body="Les nouvelles publications sont bloquées : libérez de la place ou changez la conservation.", **common)
        else:
            fan.add(uids, title="Stockage Drive presque plein",
                    body="Plus de 90 % utilisés : pensez à libérer de la place ou à changer la conservation.", **common)

    # Espace de stockage chapote d'un tiroir (services/cm_media_quota.py) : passage à 90 % puis au quota, une fois par
    # passage ; prévient la personne qui détient le tiroir (propriétaire pour une équipe).
    rows = (await db.execute(select(CmMediaStorage, Organization.owner_user_id)
                             .outerjoin(Organization, Organization.id == CmMediaStorage.organization_id)
                             .where(CmMediaStorage.alerted_state.is_not(None),
                                    CmMediaStorage.alerted_at >= since))).all()
    for row, org_owner in rows:
        person = row.owner_user_id or org_owner
        if person is None:
            continue
        state = row.alerted_state
        phone, bell = await fan.reserve(f"storage_media_{state}", _crc(f"{row.id}:{state}:{row.alerted_at.isoformat()}"))
        if not (phone or bell):
            continue
        data = {"type": "storage", "state": state, "store": "media", "org_id": row.organization_id}
        common = dict(key="storage", data=data, bell_data=data, phone=phone, bell=bell, tag="storage",
                      group=f"media:{row.id}:{state}")
        if state == "full":
            fan.add([person], title="Stockage Chapote plein",
                    body="Un nouvel envoi retire les médias publiés les plus anciens, ou il est refusé. Au-delà "
                         "du quota, ces médias sont retirés au bout de 30 jours.", **common)
        else:
            fan.add([person], title="Stockage Chapote presque plein",
                    body="Plus de 90 % utilisés : les médias publiés les plus anciens seront retirés pour faire "
                         "de la place.", **common)

    # Comptes passés « à reconnecter » (jeton expiré ou retiré) : une fois par compte et par jour au plus.
    for adapter in platforms.ALL:
        platform, model = adapter.name, adapter.model
        accounts = (await db.execute(select(model).where(
            model.needs_reconnect.is_(True), model.revoked_at.is_(None), model.updated_at >= since))).scalars().all()
        for acc in accounts:
            day = int(acc.updated_at.timestamp() // 86400) % 100000
            phone, bell = await fan.reserve(f"reconnect_{platform}", acc.id * 100000 + day)
            if not (phone or bell):
                continue
            label = _label(platform)
            name = getattr(acc, "username", None) or getattr(acc, "display_name", None) or getattr(acc, "title", None) \
                or getattr(acc, "name", None) or ""
            data = {"type": "reconnect", "platform": platform, "account_id": acc.id}
            fan.add(await audience.users(acc, platform, acc.id), key="reconnect",
                    title=f"{label} à reconnecter",
                    body=lambda lang, name=name, label=label: _colon(
                        name or label, _t("les publications sur ce compte sont en pause", lang), lang),
                    data=data, bell_data=data, phone=phone, bell=bell, platform=platform, account_id=acc.id,
                    tag=f"reconnect-{platform}-{acc.id}")

    # Blocs « permissions » Instagram puis YouTube gardés littéraux (contrat du registre, cm_push:494/514) : textes,
    # clés de réservation et conditions propres à chaque plateforme, dans cet ordre.
    # Nouvelles permissions Instagram disponibles (commentaires, messages) pour un compte connecté avant :
    # une notification par compte et par ensemble de permissions manquantes (une reconnexion suffit).
    from src.models.cm import IG_MODE_API, InstagramAccount
    from src.services import instagram_service as ig
    igs = (await db.execute(select(InstagramAccount).where(
        InstagramAccount.mode == IG_MODE_API, InstagramAccount.revoked_at.is_(None),
        InstagramAccount.needs_reconnect.is_(False)))).scalars().all()
    for acc in igs:
        missing = ig.missing_scopes(acc)
        if not missing:
            continue
        phone, bell = await fan.reserve("perm_instagram", _crc(f"{acc.id}:{','.join(sorted(missing))}"))
        if not (phone or bell):
            continue
        data = {"type": "reconnect", "platform": "instagram", "account_id": acc.id}
        fan.add(await audience.users(acc, "instagram", acc.id), key="permissions",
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
            phone, bell = await fan.reserve("perm_youtube", _crc(f"{acc.id}:{','.join(sorted(missing))}"))
            if not (phone or bell):
                continue
            data = {"type": "reconnect", "platform": "youtube", "account_id": acc.id}
            fan.add(await audience.users(acc, "youtube", acc.id), key="permissions",
                    title="YouTube : nouvelle permission",
                    body=lambda lang, name=(acc.title or "YouTube"): _colon(name, _t("activez les commentaires (page Comptes)", lang), lang),
                    data=data, bell_data=data, phone=phone, bell=bell, platform="youtube", account_id=acc.id,
                    tag=f"perm-youtube-{acc.id}")

    await _drafts_ready(db, fan, audience, since)

    # Commentaire ancien retrouvé par un rattrapage de la boîte de réception (cm_inbox : vidéos en retard, relecture
    # complète) : rangé « à traiter » sans notification (date de publication au-delà de cm_inbox.FRESH_DAYS).
    from src.services.cm_inbox import FRESH_DAYS
    fresh = utcnow() - timedelta(days=FRESH_DAYS)
    comments = (await db.execute(select(CmComment).where(
        CmComment.status == "new", CmComment.created_at >= since,
        or_(CmComment.published_at.is_(None), CmComment.published_at >= fresh)).order_by(CmComment.id))).scalars().all()
    for c in comments:
        phone, bell = await fan.reserve("comment", c.id)
        if phone or bell:
            fan.comment(c, await audience.users(c, c.platform, c.account_id), phone, bell)


async def _drafts_ready(db: AsyncSession, fan: _Fanout, audience: _Audience, since) -> None:
    """Brouillons préparés automatiquement depuis le Drive (cm_recipe) : une notification par espace et par
    passage (« 3 nouvelles vidéos à valider »), pour qui peut les valider. Ceux de l'Assistant (préparés en
    discutant) ne sont pas annoncés : la personne vient de les demander."""
    from sqlalchemy import or_
    from src.models.cm import CmProposal, CmSource
    rows = (await db.execute(select(CmProposal).where(
        CmProposal.status == "open", CmProposal.created_at >= since,
        or_(CmProposal.origin.is_(None), CmProposal.origin == "auto")).order_by(CmProposal.id))).scalars().all()
    by_space: dict[tuple, list] = {}
    for p in rows:
        phone, bell = await fan.reserve("drafts", p.id)
        if phone or bell:
            by_space.setdefault((p.organization_id, p.owner_user_id), []).append((p, phone, bell))
    if not by_space:
        return
    sources = {s.id: s for s in (await db.execute(select(CmSource).where(
        CmSource.id.in_({p.source_id for items in by_space.values() for p, _, _ in items})))).scalars()}
    for items in by_space.values():
        proposals = [p for p, _, _ in items]
        n = len(proposals)
        first = _short(proposals[0].title, 80) or None
        data = {"type": "drafts_ready", "count": n}
        fan.add(await audience.reviewers(proposals[0], proposals, sources), key="drafts_ready",
                title="Nouvelles vidéos à valider",
                body=lambda lang, n=n, first=first: (
                    _t(f"{n} vidéos préparées depuis votre Drive", lang) if n > 1 or not first
                    else _colon(first, _t("préparée depuis votre Drive, à valider", lang), lang)),
                data=data, bell_data=data, phone=any(ph for _, ph, _ in items), bell=any(b for _, _, b in items),
                tag="drafts_ready")


async def notify_person(db: AsyncSession, user_id: int, key: str, *, title, body, data: Optional[dict] = None,
                        link: Optional[str] = None, ref: Optional[str] = None, ref_id: Optional[int] = None,
                        group: Optional[str] = None, email: bool = True, group_key: Optional[str] = None) -> int:
    """Événement propre à une personne (« Nouvelle connexion »…), envoyé tout de suite selon ses réglages :
    cloche, téléphones, navigateurs et e-mail (si le type en a un). `title` / `body` : français (traduits par
    src/i18n) ou fonctions de la langue. `ref` : identifiant de l'événement (jamais envoyé deux fois). `group` :
    un seul e-mail par `group` (à défaut par `ref`) dans la fenêtre du type, « chain:<règle> » pour une
    automatisation. `ref_id` : identifiant entier unique de l'événement pour ce type (id de la session pour
    `new_login`), réservé tel quel au lieu d'un CRC de `ref` : deux personnes ne se
    volent jamais leur alerte par collision. `email=False` : pas d'e-mail d'alerte (l'appelant envoie le
    sien selon `wants(key, "email")`). `link` (ou `data.link`) : page ouverte depuis la cloche, le navigateur et
    l'e-mail ; `link` part aussi aux téléphones, sans remplacer un `data.link`. `group_key` : rien de plus tant
    que la personne a une ligne ouverte de ce groupe. Rend le nombre de téléphones servis. Ne lève jamais.
    Valide (commit) la session `db` : ce que l'appelant y a ajouté part avec ; en cas d'erreur, seul ce que cette
    fonction a écrit est annulé (point de sauvegarde), jamais les changements de l'appelant. Appels réseau (Expo,
    navigateurs) faits ici : depuis une requête, préférer une tâche de fond si la latence compte."""
    async def emit() -> _Fanout:
        fan = await _Fanout.load(db, user_ids=[user_id])
        rid = ref_id if ref_id is not None else (_crc(f"{user_id}:{ref}") if ref else None)
        phone, bell = (await fan.reserve(key, rid)) if rid is not None else (bool(fan.devices), True)
        payload = {"type": key, **(data or {})}
        fan.add([user_id], key=key, title=title, body=body, data={"link": link, **payload} if link else payload,
                bell_data={**payload, **({"link": link} if link else {})}, phone=phone, bell=bell, group=group or ref or "",
                email=email, group_key=group_key)
        return fan
    return await _deliver(db, key, emit)


async def notify_account(db: AsyncSession, platform: str, account, key: str, *, title, body,
                         data: Optional[dict] = None, link: Optional[str] = None,
                         group_key: Optional[str] = None) -> int:
    """Événement d'un compte (`account` : ligne du modèle de `platform`), envoyé tout de suite aux personnes qui
    le voient, selon les réglages de chacune (type, canal, exception du compte) : cloche, téléphones, navigateurs
    et e-mail (si le type en a un). Rien si le type ne vient pas de ce compte (plateforme, mode Instagram).
    `title`, `body`, `link`, `group_key`, valeur rendue et validation de la session : comme `notify_person`."""
    t, adapter = catalog.TYPES.get(key), platforms.find(platform)
    if t is None or adapter is None or not t.applies(platform, adapter.notif_mode(account)):
        return 0

    async def emit() -> _Fanout:
        uids = await _Audience(db).users(account, platform, account.id)
        fan = await _Fanout.load(db, user_ids=uids)
        payload = {"type": key, **(data or {})}
        fan.add(uids, key=key, title=title, body=body, data={"link": link, **payload} if link else payload,
                bell_data={**payload, "platform": platform, "account_id": account.id, **({"link": link} if link else {})},
                phone=bool(fan.devices), bell=True, platform=platform, account_id=account.id, tag=group_key,
                group_key=group_key)
        return fan
    return await _deliver(db, key, emit)


async def _deliver(db: AsyncSession, key: str, emit: Callable[[], Awaitable[_Fanout]]) -> int:
    try:
        async with db.begin_nested():
            fan = await emit()
            await fan.finish()
    except Exception:
        logger.exception("cm notifications : %s en échec", key)
        return 0
    try:
        await db.commit()
    except Exception:
        logger.exception("cm notifications : %s non enregistré", key)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return 0
    try:
        sent = await send(db, fan.mobile) if fan.mobile else 0
        await send_web(db, fan.web)
        return sent
    except Exception:
        logger.exception("cm notifications : envoi de %s en échec", key)
        return 0


CLOSED_STATES = ("resolved", "expired")


async def close_group(db: AsyncSession, group_key: str, state: str) -> int:
    """Ferme (`resolved` ou `expired`) les lignes encore ouvertes de ce groupe, pour toutes les personnes ; une ligne
    déjà fermée garde sa date. Rend le nombre de lignes fermées. Ne valide pas la session : à l'appelant."""
    if state not in CLOSED_STATES:
        raise ValueError(f"état de fermeture inconnu : {state}")
    if not group_key:
        raise ValueError("clé de groupe vide")
    res = await db.execute(update(CmNotification).where(
        CmNotification.group_key == group_key, CmNotification.closed_at.is_(None))
        .values(closed_at=utcnow(), closed_state=state))
    return res.rowcount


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


# Types propres à une personne réservés par notify_person avec un `ref` (une ligne par événement, jamais réutilisée).
PERSON_KINDS = ("new_login",)


async def purge(db: AsyncSession) -> None:
    """Cloche : notifications de plus de 30 jours effacées, avec les réservations des alertes propres à une
    personne (une par connexion) et les fenêtres d'e-mail (`e_*`, 1 jour au plus) dépassées."""
    now = utcnow()
    await db.execute(delete(CmNotification).where(CmNotification.created_at < now - KEEP_NOTIFICATIONS))
    kinds = [k for p in PERSON_KINDS for k in (p, "n_" + p)]
    await db.execute(delete(CmPushEvent).where(CmPushEvent.kind.in_(kinds),
                                               CmPushEvent.created_at < now - KEEP_NOTIFICATIONS))
    await db.execute(delete(CmPushEvent).where(CmPushEvent.kind.like("e\\_%", escape="\\"),
                                               CmPushEvent.created_at < now - timedelta(days=2)))
    await db.commit()


async def direct_messages(events: list[dict], session_factory: Optional[Callable] = None) -> int:
    """Notification immédiate d'un message privé Instagram reçu (webhook Meta).
    events : [{ig_id, mid, text}] ; un même message (renvoyé par Meta) n'est notifié qu'une fois."""
    if not events:
        return 0
    from sqlalchemy import or_
    from src.models.cm import IG_MODE_API, InstagramAccount
    # Instagram seulement (webhook Meta) : « instagram » reste littéral (contrat du registre, cm_push:684).
    async with (session_factory or AsyncSessionLocal)() as db:
        fan = await _Fanout.load(db)
        audience = _Audience(db)
        for ev in events:
            accs = (await db.execute(select(InstagramAccount).where(
                InstagramAccount.revoked_at.is_(None), InstagramAccount.mode == IG_MODE_API,
                or_(InstagramAccount.ig_user_id == ev["ig_id"], InstagramAccount.ig_app_user_id == ev["ig_id"])))).scalars().all()
            for acc in accs:
                phone, bell = await fan.reserve("dm", _crc(f"{acc.id}:{ev['mid']}"))
                if not (phone or bell):
                    continue
                text = ev.get("text")
                data = {"type": "dm", "account_id": acc.id}
                fan.add(await audience.users(acc, "instagram", acc.id), key="messages",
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
        await asyncio.sleep(TICK_SECONDS - time.time() % TICK_SECONDS + 0.2)
        try:
            if await _tick_lock.claim(str(int(time.time() // TICK_SECONDS))):
                async with session_factory() as db:
                    await tick(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("cm push : passage en échec")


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
