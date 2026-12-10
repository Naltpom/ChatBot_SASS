"""Assistant Chapote CM, mode « mes données » : jeton, accord IA, permissions, alias, outils.

Conception : docs/CM_MCP.md. Règle d'or : l'identité et le périmètre viennent du serveur, jamais
de l'IA. Aucun outil n'accepte d'identifiant d'utilisateur, d'espace ou de compte ; le seul filtre
« compte » est un alias (« Compte TikTok 1 ») résolu ici, dans le périmètre de l'utilisateur.

Ordre des contrôles, à CHAQUE appel d'outil, sans cache :
1. jeton assistant valide (signature, portée, audience, bot, domaine, expiration) -> user_id ;
2. accord IA actif, à la version courante de la politique et du prestataire, et `rev` du jeton ;
3. périmètre cm (cm_access : rôles, groupes) ;
4. permissions du compte, réglées par son possesseur (pas de ligne = rien) ;
5. choix de l'utilisateur (types de données, comptes exclus) et plateformes autorisées.

Jamais lus par les outils : nom, e-mail, téléphone, date de naissance, jetons et identifiants de
plateforme, pseudo, image, commentaires, liens des publications.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from jose import JWTError, jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.bot import Bot
from src.models.cm import (
    T_AWAITING_ROUTINE,
    T_DISPATCHING,
    T_FAILED,
    T_INBOX,
    T_MANUAL,
    T_PAUSED,
    T_PUBLISHED,
    T_PUBLISHING,
    T_ROUTINE_CLAIMED,
    T_SCHEDULED,
    CmAccountStat,
    CmGroup,
    CmGroupAccount,
    CmPost,
    CmTarget,
    CmVideo,
)
from src.models.cm_assistant import CmAccountAiPermission, CmAiConsent, CmAiConsentEvent, CmAssistantAudit  # noqa: F401
from src.models.user import User
from src.services import cm_access
from src.services import platforms as _registry   # alias : ce module a sa propre fonction platforms()

TOKEN_SCOPE = "cm_assistant:read"
TOKEN_TTL = timedelta(minutes=5)
TOKEN_ALG = "HS256"
KINDS = ("stats", "planning", "captions")
# Façade de compatibilité : {nom: « TikTok »…} du registre (le module lit `_registry` à l'appel).
PLATFORM_LABEL = _registry.labels()
PROVIDER_LABEL = {"anthropic": "Anthropic", "openai": "OpenAI", "gemini": "Google (Gemini)"}
PARIS = ZoneInfo("Europe/Paris")
MAX_ITEMS = 10
MAX_RESULT_CHARS = 2000

# Fabrique de sessions DB des outils (remplacée par les tests pour viser la base jetable). Les outils
# n'utilisent JAMAIS la session de la requête appelante (widget) : rien n'est validé à sa place.
SessionFactory = AsyncSessionLocal


class AssistantDenied(Exception):
    """Refus montrable (message FR) + code court pour le journal d'audit."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.message = message
        self.code = code


# --------------------------------------------------------------------------
# Réglages
# --------------------------------------------------------------------------

def enabled() -> bool:
    return bool(settings.CM_MCP_ENABLED and settings.CM_ASSISTANT_TOKEN_KEY and settings.CM_ASSISTANT_BOT_KEY)


def mcp_url() -> str:
    return f"{settings.CM_URL.rstrip('/')}/api/cm/mcp"


def cm_host() -> str:
    from urllib.parse import urlparse
    return urlparse(settings.CM_URL).hostname or ""


def platforms() -> set[str]:
    return {p.strip() for p in (settings.CM_MCP_PLATFORMS or "").split(",") if p.strip() in _registry.NAMES}


def is_assistant_server(bot, server: dict) -> bool:
    """Le serveur MCP configuré sur ce bot est-il le serveur cm « mes données » ? Seulement pour le
    bot assistant ET l'adresse exacte du serveur cm : aucun autre bot ne relaie ces jetons."""
    if not enabled() or getattr(bot, "public_key", None) != settings.CM_ASSISTANT_BOT_KEY:
        return False
    return str(server.get("url") or "").rstrip("/") == mcp_url()


def user_hash(user_id: int) -> str:
    """Empreinte stable de l'utilisateur pour chapote.fr (jamais son id)."""
    key = (settings.CM_ASSISTANT_TOKEN_KEY or "").encode()
    return hmac.new(key, f"cm-user:{user_id}".encode(), hashlib.sha256).hexdigest()[:32]


async def assistant_bot(db: AsyncSession) -> Optional[Bot]:
    if not settings.CM_ASSISTANT_BOT_KEY:
        return None
    return (await db.execute(select(Bot).where(Bot.public_key == settings.CM_ASSISTANT_BOT_KEY))).scalar_one_or_none()


async def provider(db: AsyncSession) -> Optional[str]:
    """Prestataire d'IA réellement configuré sur le bot assistant (chapote.fr), affiché à l'accord."""
    bot = await assistant_bot(db)
    if bot is None:
        return None
    return PROVIDER_LABEL.get(bot.ai_provider, bot.ai_provider)


# --------------------------------------------------------------------------
# Accord IA
# --------------------------------------------------------------------------

def consent_view(c: Optional[CmAiConsent]) -> dict:
    if c is None:
        return {"enabled": False, "stats": True, "planning": True, "captions": False, "excluded_accounts": [],
                "policy_version": None, "provider": None}
    return {"enabled": c.enabled, "stats": c.stats, "planning": c.planning, "captions": c.captions,
            "excluded_accounts": list(c.excluded_accounts or []), "policy_version": c.policy_version,
            "provider": c.provider}


def consent_active(c: Optional[CmAiConsent], current_provider: Optional[str]) -> bool:
    """Actif = activé, à la version courante de la politique IA ET pour le prestataire actuel
    (changer de prestataire sur le bot fait repasser l'accord « à revoir »)."""
    return bool(c and c.enabled and c.policy_version == settings.CM_AI_POLICY_VERSION
                and current_provider and c.provider == current_provider)


async def set_consent(db: AsyncSession, user: User, change: dict, source: str) -> CmAiConsent:
    """Applique un changement d'accord (champs connus seulement), journalise avant / après, et
    augmente `rev` (les jetons déjà émis deviennent invalides). Activer enregistre la version de la
    politique IA et le prestataire affichés, et propose les permissions par défaut sur les comptes
    dont l'utilisateur est le possesseur (s'ils n'en ont pas encore)."""
    c = await db.get(CmAiConsent, user.id)
    before = consent_view(c)
    if c is None:
        c = CmAiConsent(user_id=user.id, enabled=False, rev=0, stats=True, planning=True, captions=False,
                        excluded_accounts=[])
        db.add(c)
    if "enabled" in change:
        c.enabled = bool(change["enabled"])
    for k in KINDS:
        if k in change:
            setattr(c, k, bool(change[k]))
    if "excluded_accounts" in change:
        keys = [str(x) for x in (change["excluded_accounts"] or []) if isinstance(x, str)][:500]
        c.excluded_accounts = sorted(set(keys))
    current = await provider(db)
    if c.enabled:
        c.policy_version = settings.CM_AI_POLICY_VERSION
        c.provider = current
    c.rev = (c.rev or 0) + 1
    db.add(CmAiConsentEvent(user_id=user.id, source=source[:20], policy_version=settings.CM_AI_POLICY_VERSION,
                            provider=current, change={"avant": before, "apres": consent_view(c)}))
    if c.enabled and not before["enabled"]:
        for ref in await account_scope(db, user):
            if ref.owner and ref.perm is None:
                db.add(CmAccountAiPermission(platform=ref.platform, account_id=ref.id, stats=True, planning=True,
                                             captions=False, updated_by=user.id))
    await db.flush()
    return c


# --------------------------------------------------------------------------
# Jeton assistant
# --------------------------------------------------------------------------

def issue_token(user_id: int, rev: int) -> tuple[str, int]:
    now = int(time.time())
    exp = now + int(TOKEN_TTL.total_seconds())
    claims = {"scope": TOKEN_SCOPE, "sub": str(user_id), "aud": mcp_url(), "bot": settings.CM_ASSISTANT_BOT_KEY,
              "origin": cm_host(), "crev": rev, "iat": now, "exp": exp, "jti": uuid.uuid4().hex}
    return jwt.encode(claims, settings.CM_ASSISTANT_TOKEN_KEY, algorithm=TOKEN_ALG), exp


def verify_token(token: str) -> dict:
    """Vérifie signature, portée, audience, bot, domaine et expiration. Lève AssistantDenied."""
    if not enabled() or not token or len(token) > 2000:
        raise AssistantDenied("Jeton assistant absent.", "no_token")
    try:
        claims = jwt.decode(token, settings.CM_ASSISTANT_TOKEN_KEY, algorithms=[TOKEN_ALG], audience=mcp_url())
    except JWTError:
        raise AssistantDenied("Jeton assistant invalide ou expiré.", "bad_token")
    if (claims.get("scope") != TOKEN_SCOPE or claims.get("bot") != settings.CM_ASSISTANT_BOT_KEY
            or claims.get("origin") != cm_host() or not str(claims.get("sub", "")).isdigit()):
        raise AssistantDenied("Jeton assistant invalide.", "bad_token")
    return claims


def jti_hash(claims: dict) -> str:
    return hashlib.sha256(str(claims.get("jti", "")).encode()).hexdigest()[:16]


async def authorize(db: AsyncSession, token: str) -> tuple[User, CmAiConsent, dict]:
    """Jeton + accord, vérifiés à chaque appel. Un accord retiré ou modifié après l'émission du jeton
    (rev différent) le rend inutilisable tout de suite."""
    claims = verify_token(token)
    user = await db.get(User, int(claims["sub"]))
    if user is None or not user.is_active:
        raise AssistantDenied("Compte introuvable.", "no_user")
    c = await db.get(CmAiConsent, user.id)
    if not consent_active(c, await provider(db)):
        raise AssistantDenied("Accord IA absent ou à revoir : activez l'assistant dans Réglages → IA & MCP → "
                              "Chatbot.", "no_consent")
    if claims.get("crev") != c.rev:
        raise AssistantDenied("Votre accord IA a changé : la page va redemander un jeton.", "stale_token")
    return user, c, claims


# --------------------------------------------------------------------------
# Périmètre : comptes visibles, possesseur, permissions, alias
# --------------------------------------------------------------------------

@dataclass
class AccountRef:
    platform: str
    id: int
    alias: str = ""
    name: Optional[str] = None          # vrai nom : JAMAIS envoyé vers l'IA (seulement à la page cm)
    owner: bool = False                 # possesseur = administrateur de l'espace qui contient le compte
    role: str = "viewer"
    perm: Optional[CmAccountAiPermission] = None
    groups: list[str] = field(default_factory=list)
    group_names: dict = field(default_factory=dict)   # alias de groupe -> vrai nom : JAMAIS envoyé vers l'IA

    @property
    def key(self) -> str:
        return f"{self.platform}:{self.id}"


async def account_scope(db: AsyncSession, user: User) -> list[AccountRef]:
    """Comptes visibles par l'utilisateur dans cm (mêmes règles que les routes /api/cm), avec rôle,
    possesseur, permissions IA et alias stables (numérotés par réseau, ordre de création)."""
    from src.services.cm_service import account_name
    refs: dict[tuple[str, int], AccountRef] = {}
    tenants = await cm_access._all_tenants(db, user)
    group_rows: list[tuple[CmGroup, Any]] = []
    for t in tenants:
        for p, a in await cm_access._visible(db, t):
            role = cm_access.role_for(t, p, a)
            prev = refs.get((p, a))
            if prev is None or cm_access.LEVEL.get(role, 0) > cm_access.LEVEL.get(prev.role, 0):
                refs[(p, a)] = AccountRef(platform=p, id=a, role=role, owner=role == "admin")
        for g in (await db.execute(select(CmGroup).where(t.where(CmGroup)).order_by(CmGroup.id))).scalars():
            if cm_access.group_allowed(t, g.id):
                group_rows.append((g, t))
    if not refs:
        return []
    # Vrais noms (pour la page cm seulement) et permissions.
    for adapter in _registry.ALL:
        p, model = adapter.name, adapter.model
        ids = [a for (pp, a) in refs if pp == p]
        if ids:
            for acc in (await db.execute(select(model).where(model.id.in_(ids)))).scalars():
                refs[(p, acc.id)].name = account_name(p, acc)
    for perm in (await db.execute(select(CmAccountAiPermission).where(
            _cond(CmAccountAiPermission, list(refs.values()))))).scalars():
        ref = refs.get((perm.platform, perm.account_id))
        if ref is not None:
            ref.perm = perm
    # Alias : « Compte TikTok 1 », « Compte YouTube 1 »… dans l'ordre des id (création).
    out = sorted(refs.values(), key=lambda r: (_registry.NAMES.index(r.platform), r.id))
    counters: dict[str, int] = {}
    for r in out:
        counters[r.platform] = counters.get(r.platform, 0) + 1
        r.alias = f"Compte {_registry.get(r.platform).label} {counters[r.platform]}"
    # Groupes : « Groupe 1 »… (seulement ceux qui contiennent au moins un compte visible).
    gnum = 0
    seen: set[int] = set()
    for g, _t in group_rows:
        if g.id in seen:
            continue
        seen.add(g.id)
        members = (await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                    .where(CmGroupAccount.group_id == g.id))).all()
        inside = [refs[(p, a)] for p, a in members if (p, a) in refs]
        if not inside:
            continue
        gnum += 1
        for r in inside:
            r.groups.append(f"Groupe {gnum}")
            r.group_names[f"Groupe {gnum}"] = g.name
    return out


def allowed(ref: AccountRef, consent: CmAiConsent, kind: str) -> bool:
    """Il faut TOUT : plateforme autorisée, permission du compte (possesseur), choix de l'utilisateur."""
    return bool(ref.platform in platforms() and ref.perm is not None and getattr(ref.perm, kind)
                and getattr(consent, kind) and ref.key not in (consent.excluded_accounts or []))


def _pick(refs: list[AccountRef], consent: CmAiConsent, kind: str,
          account: Optional[str], group: Optional[str]) -> list[AccountRef]:
    out = [r for r in refs if allowed(r, consent, kind)]
    if account:
        a = account.strip().lower()
        out = [r for r in out if r.alias.lower() == a]
        if not out:
            raise AssistantDenied("Aucun compte de ce nom dans votre périmètre autorisé. "
                                  "Appelez my_accounts pour connaître les alias.", "unknown_alias")
    if group:
        gname = group.strip().lower()
        out = [r for r in out if gname in (x.lower() for x in r.groups)]
        if not out:
            raise AssistantDenied("Aucun groupe de ce nom dans votre périmètre autorisé. "
                                  "Appelez my_accounts pour connaître les alias.", "unknown_alias")
    return out


def _cond(model, refs: list[AccountRef]):
    from sqlalchemy import and_, false, or_
    by: dict[str, list[int]] = {}
    for r in refs:
        by.setdefault(r.platform, []).append(r.id)
    conds = [and_(model.platform == p, model.account_id.in_(ids)) for p, ids in by.items()]
    return or_(*conds) if conds else false()


# --------------------------------------------------------------------------
# Outils (lecture seule). Retour : dict borné, alias seulement.
# --------------------------------------------------------------------------

PERIODS = {"7d": 7, "30d": 30, "90d": 90, "365d": 365}
UPCOMING = (T_SCHEDULED, T_AWAITING_ROUTINE, T_DISPATCHING, T_PUBLISHING, T_ROUTINE_CLAIMED)
STATUS_FR = {T_SCHEDULED: "programmée", T_AWAITING_ROUTINE: "programmée", T_DISPATCHING: "en cours d'envoi",
             T_PUBLISHING: "en cours d'envoi", T_ROUTINE_CLAIMED: "en cours d'envoi", T_PUBLISHED: "publiée",
             T_INBOX: "envoyée en brouillon", T_FAILED: "en échec", T_MANUAL: "à publier à la main",
             T_PAUSED: "en pause (droit retiré)"}


JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def _jour(dt: datetime) -> str:
    """« jeudi 26/11 » : le jour de la semaine est donné en toutes lettres (l'IA ne le calcule pas)."""
    return f"{JOURS[dt.weekday()]} {dt.strftime('%d/%m')}"


def _paris(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    from datetime import timezone
    return dt.replace(tzinfo=timezone.utc).astimezone(PARIS)


def _rate(likes, shares, saves, views) -> Optional[float]:
    v = int(views or 0)
    if v <= 0:
        return None
    return round(100 * (int(likes or 0) + int(shares or 0) + int(saves or 0)) / v, 1)


async def _followers(db: AsyncSession, refs: list[AccountRef], since) -> dict:
    out = {}
    for r in refs:
        last = (await db.execute(select(CmAccountStat.followers, CmAccountStat.day)
                                 .where(CmAccountStat.platform == r.platform, CmAccountStat.account_id == r.id,
                                        CmAccountStat.followers.isnot(None))
                                 .order_by(CmAccountStat.day.desc()).limit(1))).first()
        before = (await db.execute(select(CmAccountStat.followers)
                                   .where(CmAccountStat.platform == r.platform, CmAccountStat.account_id == r.id,
                                          CmAccountStat.followers.isnot(None), CmAccountStat.day <= since.date())
                                   .order_by(CmAccountStat.day.desc()).limit(1))).scalar_one_or_none()
        if last is not None:
            out[r.key] = (int(last[0]), (int(last[0]) - int(before)) if before is not None else None)
    return out


async def tool_stats_summary(db, refs, consent, period: str = "7d", account: Optional[str] = None,
                             group: Optional[str] = None) -> dict:
    days = PERIODS.get(period)
    if days is None:
        raise AssistantDenied("Période inconnue : 7d, 30d, 90d ou 365d.", "invalid")
    picked = _pick(refs, consent, "stats", account, group)
    if not picked:
        return {"periode_jours": days, "comptes": [], "note": "Aucun compte avec les statistiques autorisées."}
    since = utcnow() - timedelta(days=days)
    rows = (await db.execute(
        select(CmVideo.platform, CmVideo.account_id, func.count(CmVideo.id), func.sum(CmVideo.views),
               func.sum(CmVideo.likes), func.sum(CmVideo.shares), func.sum(CmVideo.saves))
        .where(_cond(CmVideo, picked), CmVideo.published_at >= since)
        .group_by(CmVideo.platform, CmVideo.account_id))).all()
    agg = {f"{r[0]}:{r[1]}": r[2:] for r in rows}
    fol = await _followers(db, picked, since)
    total = [0, 0, 0, 0, 0]
    comptes = []
    for r in picked[:MAX_ITEMS * 3]:
        n, views, likes, shares, saves = agg.get(r.key, (0, 0, 0, 0, 0))
        vals = [int(n or 0), int(views or 0), int(likes or 0), int(shares or 0), int(saves or 0)]
        total = [a + b for a, b in zip(total, vals)]
        f = fol.get(r.key)
        comptes.append({"compte": r.alias, "reseau": _registry.get(r.platform).label, "publications": vals[0],
                        "vues": vals[1], "jaime": vals[2], "partages": vals[3], "enregistrements": vals[4],
                        "engagement_pct": _rate(vals[2], vals[3], vals[4], vals[1]),
                        "abonnes": f[0] if f else None, "abonnes_evolution": f[1] if f else None})
    comptes.sort(key=lambda x: x["vues"], reverse=True)
    return {"periode_jours": days, "total": {"publications": total[0], "vues": total[1], "jaime": total[2],
                                             "partages": total[3], "enregistrements": total[4],
                                             "engagement_pct": _rate(total[2], total[3], total[4], total[1])},
            "comptes": comptes[:MAX_ITEMS]}


def _paris_midnight_utc(d) -> datetime:
    """Minuit (heure de Paris) du jour `d`, en UTC naïf (convention des colonnes)."""
    from datetime import timezone
    return datetime(d.year, d.month, d.day, tzinfo=PARIS).astimezone(timezone.utc).replace(tzinfo=None)


def _day_window(day: str) -> tuple[datetime, datetime]:
    """Jour calendaire (heure de Paris) : today, yesterday, tomorrow ou AAAA-MM-JJ -> [début, fin[ en UTC."""
    from datetime import date
    today = _paris(utcnow()).date()
    key = (day or "").strip().lower()
    named = {"today": 0, "aujourd'hui": 0, "aujourdhui": 0, "yesterday": -1, "hier": -1, "tomorrow": 1, "demain": 1}
    if key in named:
        d = today + timedelta(days=named[key])
    else:
        try:
            d = date.fromisoformat(key[:10])
        except ValueError:
            raise AssistantDenied("`day` : today, yesterday, tomorrow ou une date AAAA-MM-JJ.", "invalid")
    return _paris_midnight_utc(d), _paris_midnight_utc(d + timedelta(days=1))


async def tool_schedule(db, refs, consent, when: str = "upcoming", days: int = 7, account: Optional[str] = None,
                        group: Optional[str] = None, day: Optional[str] = None) -> dict:
    """Périodes en JOURS ENTIERS (heure de Paris), comme le planning de l'app :
    - `day` : un jour précis (hier, aujourd'hui, demain, une date) ;
    - sinon `days` : à venir = de maintenant à la fin du N-ième jour ; publiées / en échec = du début du
      jour il y a N-1 jours jusqu'à maintenant (days=1 : aujourd'hui seulement)."""
    if when not in ("upcoming", "published", "failed"):
        raise AssistantDenied("`when` : upcoming, published ou failed.", "invalid")
    days = max(1, min(31, int(days or 7)))
    picked = _pick(refs, consent, "planning", account, group)
    if not picked:
        return {"quand": when, "jours": days, "nombre": 0, "publications": [],
                "note": "Aucun compte avec le planning autorisé."}
    by_key = {r.key: r for r in picked}
    now = utcnow()
    today = _paris(now).date()
    if day:
        start, end = _day_window(day)
        if when == "upcoming":
            start = max(start, now)
    elif when == "upcoming":
        start, end = now, _paris_midnight_utc(today + timedelta(days=days))
    else:
        start, end = _paris_midnight_utc(today - timedelta(days=days - 1)), now
    q = select(CmTarget.platform, CmTarget.account_id, CmTarget.scheduled_at, CmTarget.published_at,
               CmTarget.status, CmTarget.fail_reason, CmPost.title).join(CmPost, CmPost.id == CmTarget.post_id) \
        .where(_cond(CmTarget, picked))
    if when == "upcoming":
        q = q.where(CmTarget.status.in_(UPCOMING), CmTarget.scheduled_at >= start,
                    CmTarget.scheduled_at < end).order_by(CmTarget.scheduled_at)
    elif when == "published":
        at = func.coalesce(CmTarget.published_at, CmTarget.scheduled_at)
        q = q.where(CmTarget.status.in_((T_PUBLISHED, T_INBOX)), at >= start, at < end).order_by(at.desc())
    else:
        # En échec : comptées au jour où elles étaient programmées (comme le planning).
        q = q.where(CmTarget.status == T_FAILED, CmTarget.scheduled_at >= start,
                    CmTarget.scheduled_at < end).order_by(CmTarget.scheduled_at.desc())
    rows = (await db.execute(q.limit(500))).all()
    per_day: dict[str, int] = {}
    items = []
    for p, a, sched, pub, st, reason, title in rows:
        ref = by_key.get(f"{p}:{a}")
        if ref is None:
            continue
        dt = _paris(pub if when == "published" and pub else sched)
        day = _jour(dt)
        per_day[day] = per_day.get(day, 0) + 1
        if len(items) < MAX_ITEMS:
            item = {"jour": day, "heure": dt.strftime("%H:%M"), "reseau": _registry.get(p).label, "compte": ref.alias,
                    "statut": STATUS_FR.get(st, "autre")}
            if st == T_FAILED:
                item["motif"] = _fail_label(reason)
            if allowed(ref, consent, "captions") and title:
                item["titre"] = str(title)[:80]
            items.append(item)
    periode = (f"du {_jour(_paris(start))} {_paris(start).strftime('%H:%M')} "
               f"au {_jour(_paris(end))} {_paris(end).strftime('%H:%M')} (heure de Paris)")
    return {"quand": when, "periode": periode, "nombre": sum(per_day.values()), "par_jour": per_day,
            "publications": items}


FAIL_FR = {"auth": "connexion au réseau à refaire", "quota": "limite d'envoi du réseau atteinte",
           "media": "vidéo refusée par le réseau", "timeout": "réseau trop lent", "internal_error": "erreur interne"}


def _fail_label(reason: Optional[str]) -> str:
    r = (reason or "").lower()
    for k, label in FAIL_FR.items():
        if k in r:
            return label
    return "échec de l'envoi (détail dans l'app)"


async def tool_top_videos(db, refs, consent, period: str = "30d", metric: str = "views", limit: int = 5,
                          account: Optional[str] = None) -> dict:
    days = PERIODS.get(period)
    if days is None:
        raise AssistantDenied("Période inconnue : 7d, 30d, 90d ou 365d.", "invalid")
    if metric not in ("views", "engagement", "shares"):
        raise AssistantDenied("`metric` : views, engagement ou shares.", "invalid")
    limit = max(1, min(MAX_ITEMS, int(limit or 5)))
    picked = _pick(refs, consent, "stats", account, None)
    if not picked:
        return {"periode_jours": days, "videos": [], "note": "Aucun compte avec les statistiques autorisées."}
    by_key = {r.key: r for r in picked}
    since = utcnow() - timedelta(days=days)
    order = {"views": func.coalesce(CmVideo.views, 0).desc(), "shares": func.coalesce(CmVideo.shares, 0).desc(),
             "engagement": ((func.coalesce(CmVideo.likes, 0) + func.coalesce(CmVideo.shares, 0)
                             + func.coalesce(CmVideo.saves, 0)) * 1.0 / func.greatest(func.coalesce(CmVideo.views, 0), 1)).desc()}[metric]
    rows = (await db.execute(
        select(CmVideo.platform, CmVideo.account_id, CmVideo.published_at, CmVideo.views, CmVideo.likes,
               CmVideo.shares, CmVideo.saves, CmVideo.title)
        .where(_cond(CmVideo, picked), CmVideo.published_at >= since).order_by(order).limit(limit))).all()
    videos = []
    for p, a, pub, views, likes, shares, saves, title in rows:
        ref = by_key[f"{p}:{a}"]
        v = {"date": _jour(_paris(pub)) if pub else None, "reseau": _registry.get(p).label,
             "compte": ref.alias, "vues": int(views or 0), "jaime": int(likes or 0), "partages": int(shares or 0),
             "enregistrements": int(saves or 0), "engagement_pct": _rate(likes, shares, saves, views)}
        if allowed(ref, consent, "captions") and title:
            v["titre"] = str(title)[:80]
        videos.append(v)
    return {"periode_jours": days, "classement": metric, "videos": videos}


async def tool_my_accounts(db, refs, consent) -> dict:
    out = []
    for r in refs:
        kinds = [k for k in KINDS if allowed(r, consent, k)]
        if not kinds:
            continue
        n = (await db.execute(select(func.count(CmVideo.id)).where(CmVideo.platform == r.platform,
                                                                   CmVideo.account_id == r.id))).scalar() or 0
        last = (await db.execute(select(func.max(CmAccountStat.day)).where(
            CmAccountStat.platform == r.platform, CmAccountStat.account_id == r.id))).scalar()
        out.append({"compte": r.alias, "reseau": _registry.get(r.platform).label, "groupes": r.groups[:5],
                    "donnees_autorisees": kinds, "videos_suivies": int(n),
                    "dernier_releve": last.isoformat() if last else None})
    groups: dict[str, list[str]] = {}
    for r in refs:
        if any(allowed(r, consent, k) for k in KINDS):
            for g in r.groups:
                groups.setdefault(g, []).append(r.alias)
    return {"comptes": out[:30], "groupes": [{"groupe": g, "comptes": m[:30]} for g, m in sorted(groups.items())],
            "note": "Les alias s'affichent chez la personne sous leurs vrais noms : listez-les tels quels."}


def _fold_txt(s: Optional[str]) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c if c.isalnum() else " " for c in s if not unicodedata.combining(c))


async def tool_find_accounts(db, refs, consent, text: str = "") -> dict:
    """La personne nomme un compte ou un groupe par son vrai nom (« naltpom », « mes comptes piano ») : la
    correspondance se fait ICI, sur le serveur ; l'IA ne reçoit que les alias trouvés, jamais les noms."""
    words = [w for w in _fold_txt(text).split() if len(w) >= 3]
    if not words:
        raise AssistantDenied("`text` : le nom (ou un morceau du nom) du compte ou du groupe.", "invalid")
    visible = [r for r in refs if any(allowed(r, consent, k) for k in KINDS)]

    def hit(name: Optional[str]) -> bool:
        n = _fold_txt(name)
        return bool(n) and any(w in n for w in words)

    comptes = [{"compte": r.alias, "reseau": _registry.get(r.platform).label} for r in visible if hit(r.name)]
    groupes = {}
    for r in visible:
        for alias, gname in r.group_names.items():
            if hit(gname):
                groupes.setdefault(alias, []).append(r.alias)
    out = {"recherche": text[:80], "comptes": comptes[:30],
           "groupes": [{"groupe": a, "comptes": m[:30]} for a, m in sorted(groupes.items())]}
    if not comptes and not groupes:
        out["note"] = "Aucun compte ni groupe dont le nom contient ces mots. Proposez la liste de my_accounts."
    return out


TOOLS: dict[str, dict] = {
    "find_accounts": {
        "fn": tool_find_accounts, "kind": "accounts",
        "description": ("Retrouve MES comptes et groupes à partir de leur vrai nom ou d'un morceau (« naltpom », "
                        "« piano »), tel que je l'écris. La correspondance est faite par Chapote : renvoie leurs alias. "
                        "À appeler dès que je nomme un compte, un artiste, une chaîne ou un groupe."),
        "schema": {"type": "object", "properties": {
            "text": {"type": "string", "description": "Le nom tel que la personne l'a écrit."}},
            "required": ["text"], "additionalProperties": False},
    },
    "stats_summary": {
        "fn": tool_stats_summary, "kind": "stats",
        "description": ("Bilan des statistiques de MES comptes sur une période (vues, j'aime, partages, "
                        "enregistrements, engagement, abonnés). Comptes désignés par leur alias."),
        "schema": {"type": "object", "properties": {
            "period": {"type": "string", "enum": list(PERIODS), "description": "7d, 30d, 90d ou 365d."},
            "account": {"type": "string", "description": "Alias d'un compte (ex. « Compte YouTube 1 »), facultatif."},
            "group": {"type": "string", "description": "Alias d'un groupe (ex. « Groupe 1 »), facultatif."}},
            "additionalProperties": False},
    },
    "schedule": {
        "fn": tool_schedule, "kind": "planning",
        "description": "Planning de MES publications : à venir, publiées ou en échec, par jour.",
        "schema": {"type": "object", "properties": {
            "when": {"type": "string", "enum": ["upcoming", "published", "failed"]},
            "days": {"type": "integer", "minimum": 1, "maximum": 31,
                     "description": "Nombre de jours entiers (1 = aujourd'hui seulement)."},
            "day": {"type": "string", "description": ("Un jour précis, heure de Paris : today, yesterday, tomorrow "
                                                      "ou AAAA-MM-JJ. Prioritaire sur days.")},
            "account": {"type": "string"}, "group": {"type": "string"}}, "additionalProperties": False},
    },
    "top_videos": {
        "fn": tool_top_videos, "kind": "stats",
        "description": "Meilleures vidéos de MES comptes sur une période (vues, engagement ou partages).",
        "schema": {"type": "object", "properties": {
            "period": {"type": "string", "enum": list(PERIODS)},
            "metric": {"type": "string", "enum": ["views", "engagement", "shares"]},
            "limit": {"type": "integer", "minimum": 1, "maximum": MAX_ITEMS},
            "account": {"type": "string"}}, "additionalProperties": False},
    },
    "my_accounts": {
        "fn": tool_my_accounts, "kind": "accounts",
        "description": ("MES comptes (réseau, groupes) et MES groupes (avec leurs comptes) autorisés pour l'assistant, "
                        "sous leurs alias. Pour « mes groupes », « mes comptes », « quels comptes ai-je »."),
        "schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
}


# Préparer une publication (brouillon « à valider », jamais de publication directe) : cm_assistant_drafts.
from src.services import cm_assistant_drafts as drafts  # noqa: E402

_ALIASES = {"type": "array", "items": {"type": "string"}, "maxItems": 10,
            "description": "Alias des comptes (« Compte TikTok 1 »…), voir my_accounts."}
TOOLS.update({
    "library_search": {
        "fn": drafts.library_search, "kind": "captions", "user": True,
        "tags": "vidéo fichier bibliothèque drive chercher trouver nom dossier video file library search find",
        "description": ("Cherche une vidéo dans MA bibliothèque (dossiers Google Drive reliés à Chapote) par mots du "
                        "nom, du dossier ou de la légende, fautes de frappe tolérées. Renvoie video_id, le VRAI titre, "
                        "le dossier, la durée, déjà programmée ou non. Vous POUVEZ voir ma bibliothèque avec cet outil."),
        "schema": {"type": "object", "properties": {
            "query": {"type": "string", "description": ("Mots à chercher, tels que la personne les écrit, fautes comprises (ex. « paul dream piano », « wondefall ») ; "
                                                   "vide : les dernières vidéos ajoutées (« qu'est-ce que j'ai ? »).")},
            "limit": {"type": "integer", "minimum": 1, "maximum": 10}}, "additionalProperties": False},
    },
    "suggest_slots": {
        "fn": drafts.suggest_slots, "kind": "planning", "user": True,
        "tags": "créneau heure date quand planifier programmer horaire meilleur moment slot time when schedule best",
        "description": ("Propose des créneaux libres (heure de Paris) pour publier sur des comptes : sans autre vidéo à "
                        "moins d'une heure, 15 minutes d'avance au minimum, meilleures heures du compte d'abord."),
        "schema": {"type": "object", "properties": {
            "accounts": _ALIASES,
            "start": {"type": "string", "description": "Premier jour, AAAA-MM-JJ (défaut : aujourd'hui)."},
            "days": {"type": "integer", "minimum": 1, "maximum": 14},
            "count": {"type": "integer", "minimum": 1, "maximum": 10}}, "required": ["accounts"],
            "additionalProperties": False},
    },
    "account_style": {
        "fn": drafts.account_style, "kind": "captions", "user": True,
        "tags": "style légende hashtags habitude réglages ton caption hashtag style settings usual",
        "description": ("Style des dernières publications d'un compte : longueur des légendes, hashtags fréquents, "
                        "exemples, réglages habituels (visibilité TikTok, catégorie YouTube…), pour préparer la suivante."),
        "schema": {"type": "object", "properties": {"account": {"type": "string", "description": "Alias du compte."}},
                   "required": ["account"], "additionalProperties": False},
    },
    "create_draft": {
        "fn": drafts.create_draft, "kind": "planning", "user": True,
        "tags": "brouillon préparer publication programmer créer poster publier draft prepare post create schedule",
        "description": ("Prépare un brouillon de publication (jamais publié directement) pour une vidéo de la "
                        "bibliothèque : comptes, date et heure, titre, légende, réglages par compte. Renvoie deux "
                        "liens à montrer tels quels : « Lancer la programmation » et « Ouvrir le brouillon ». "
                        "TikTok : privacy_level obligatoire (demandez à l'utilisateur). YouTube : made_for_kids obligatoire."),
        "schema": {"type": "object", "properties": {
            "video_id": {"type": "integer", "description": "video_id renvoyé par library_search."},
            "accounts": _ALIASES,
            "when": {"type": "string", "description": ("Date et heure de Paris : « AAAA-MM-JJ HH:MM », ou tel que la "
                                                       "personne le dit : « demain 18:23 », « aujourd'hui 20:30 ».")},
            "title": {"type": "string", "description": "Titre, facultatif (défaut : celui de la vidéo). Ne pas le demander."},
            "caption": {"type": "string", "description": "Légende avec hashtags, facultative (défaut : celle de la vidéo). Ne pas la demander."},
            "per_account": {"type": "object", "description": (
                "Réglages propres à un compte, par alias. TikTok : privacy_level (PUBLIC_TO_EVERYONE, "
                "MUTUAL_FOLLOW_FRIENDS, SELF_ONLY), allow_comment, allow_duet, allow_stitch, caption. YouTube : "
                "title, description, tags, privacy_status (public, unlisted, private), category_id. Instagram : "
                "caption, share_to_feed. Threads : text, reply_control (everyone, accounts_you_follow, "
                "mentioned_only), topic_tag. Facebook : description, title, format (reel, video).")},
            "made_for_kids": {"type": "boolean", "description": "YouTube : vidéo conçue pour les enfants."},
            "ai_generated": {"type": "boolean", "description": "Contenu réaliste généré ou modifié par IA."}},
            "required": ["video_id", "accounts", "when"], "additionalProperties": False},
    },
})


# KPI prédictifs (services/cm_predictions.py, docs/CM_ROUTINES.md §12) : lire les prévisions d'un jour, en ajouter une.
# Une prévision n'est jamais réécrite ni effacée : chaque appel en AJOUTE une (la plus récente fait foi).
METRIC_FR = {"views": "vues", "likes": "j'aime", "comments": "commentaires", "shares": "partages",
             "saves": "enregistrements", "reach": "comptes touchés", "followers": "abonnés du compte"}


def _kpi_out(k: dict) -> dict:
    out = {"horizon": f"{k['horizon_h']} h", "mesure": METRIC_FR.get(k["metric"], k["metric"]),
           "bas": round(k["low"]), "mediane": round(k["mid"]), "haut": round(k["high"])}
    if k.get("revised"):
        out["revisee"] = {"bas": round(k["revised"]["low"]), "mediane": round(k["revised"]["mid"]),
                          "haut": round(k["revised"]["high"])}
    if k.get("actual"):
        out["reel"] = round(k["actual"]["value"])
        out["dans_la_fourchette"] = k.get("hit")
    return out


async def tool_predictions(db, refs, consent, day: str = "today", account: Optional[str] = None) -> dict:
    """Publications d'un jour (heure de Paris) de MES comptes, avec leur prévision et le réel quand il est connu."""
    from src.services import cm_predictions as pred
    picked = _pick(refs, consent, "stats", account, None)
    if not picked:
        return {"jour": day, "publications": [], "note": "Aucun compte avec les statistiques autorisées."}
    by_key = {r.key: r for r in picked}
    start, end = _day_window(day)
    at = func.coalesce(CmTarget.published_at, CmTarget.scheduled_at)
    rows = (await db.execute(select(CmTarget, CmPost.title).join(CmPost, CmPost.id == CmTarget.post_id)
                             .where(_cond(CmTarget, picked), at >= start, at < end,
                                    CmTarget.status.in_(UPCOMING + (T_PUBLISHED, T_INBOX, T_MANUAL, T_PAUSED)))
                             .order_by(at).limit(200))).all()
    targets = [t for t, _ in rows]
    fc = await pred.forecasts(db, await pred.subjects_for_targets(db, targets))
    items = []
    for t, title in rows:
        ref = by_key.get(f"{t.platform}:{t.account_id}")
        if ref is None or len(items) >= MAX_ITEMS:
            continue
        dt = _paris(t.published_at or t.scheduled_at)
        item = {"publication": t.id, "heure": dt.strftime("%H:%M"), "reseau": _registry.get(t.platform).label,
                "compte": ref.alias, "statut": STATUS_FR.get(t.status, "autre")}
        if allowed(ref, consent, "captions") and title:
            item["titre"] = str(title)[:80]
        f = fc.get(f"t{t.id}")
        item["prevision"] = ({"etape": f["stage"], "source": f["source"], "kpis": [_kpi_out(k) for k in f["kpis"]][:9]}
                             if f else None)
        items.append(item)
    return {"jour": _jour(_paris(start)), "publications": items,
            "note": "publication = identifiant à donner à add_prediction."}


async def tool_add_prediction(db, user, refs, consent, publication: int = 0, stage: str = "pre",
                              kpis: Optional[list] = None, note: Optional[str] = None) -> dict:
    """Ajoute une prévision à une publication de MES comptes (il faut « Peut publier » sur le compte)."""
    from src.services import cm_predictions as pred
    t = await db.get(CmTarget, int(publication or 0))
    ref = next((r for r in refs if t is not None and r.platform == t.platform and r.id == t.account_id), None)
    if t is None or ref is None or not allowed(ref, consent, "stats"):
        raise AssistantDenied("Publication introuvable dans votre périmètre autorisé (voir l'action predictions).",
                              "not_found")
    if cm_access.LEVEL.get(ref.role, 0) < 1:
        raise AssistantDenied("Il faut le droit « Peut publier » sur ce compte pour y ajouter une prévision.", "forbidden")
    if stage not in ("pre", "early"):
        raise AssistantDenied("`stage` : pre (avant la sortie) ou early (après).", "invalid")
    video = (await db.execute(select(CmVideo).where(CmVideo.target_id == t.id).limit(1))).scalar_one_or_none()
    prov = await provider(db)
    try:
        rows = await pred.add(db, target=t, video=video, stage=stage, as_of=None, source=f"mcp:{prov or 'ia'}",
                              model="assistant", note=note, basis=None, kpis=kpis or [])
    except pred.PredictionError as e:
        raise AssistantDenied(e.message, e.code)
    await db.commit()
    return {"ajoutee": True, "publication": t.id, "mesures": len(rows),
            "note": "Prévision ajoutée (lecture seule dans l'app ; une nouvelle prévision remplacera l'affichage)."}


_KPI_SCHEMA = {"type": "array", "maxItems": 21, "description": (
    "Mesures : [{horizon_h: 24|72|168, metric: views|likes|comments|shares|saves|reach|followers, low, mid, high}] "
    "(bas ≤ médiane ≤ haut ; followers = abonnés gagnés par le compte)."),
    "items": {"type": "object", "properties": {
        "horizon_h": {"type": "integer", "enum": [24, 72, 168]},
        "metric": {"type": "string", "enum": ["views", "likes", "comments", "shares", "saves", "reach", "followers"]},
        "low": {"type": "number"}, "mid": {"type": "number"}, "high": {"type": "number"}},
        "required": ["horizon_h", "metric", "low", "mid", "high"]}}

TOOLS.update({
    "predictions": {
        "fn": tool_predictions, "kind": "stats",
        "tags": "prévision prédiction kpi estimer combien vues abonnés futur forecast prediction estimate expected",
        "description": ("Prévisions (KPI prédictifs) des publications d'un jour de MES comptes : vues, j'aime, "
                        "abonnés à 24 h, 72 h et 7 jours en fourchette (bas, médiane, haut), révision après la "
                        "sortie et chiffre réel quand il est connu. Donne l'identifiant `publication`."),
        "schema": {"type": "object", "properties": {
            "day": {"type": "string", "description": "today, yesterday, tomorrow ou AAAA-MM-JJ (heure de Paris)."},
            "account": {"type": "string", "description": "Alias d'un compte, facultatif."}},
            "additionalProperties": False},
    },
    "add_prediction": {
        "fn": tool_add_prediction, "kind": "stats", "user": True,
        "tags": "ajouter prévision prédiction kpi estimer poser add prediction forecast estimate",
        "description": ("Ajoute une prévision à une publication (identifiant `publication` de l'action predictions) : "
                        "mesures en fourchette par horizon. Jamais de réécriture : une nouvelle prévision s'ajoute et "
                        "devient celle affichée. stage pre avant la sortie, early après."),
        "schema": {"type": "object", "properties": {
            "publication": {"type": "integer", "description": "Identifiant donné par l'action predictions."},
            "stage": {"type": "string", "enum": ["pre", "early"]},
            "kpis": _KPI_SCHEMA,
            "note": {"type": "string", "description": "Explication courte (300 caractères au plus)."}},
            "required": ["publication", "kpis"], "additionalProperties": False},
    },
})


# Deux niveaux d'outils : le modèle ne voit au départ que search_actions et execute_action (et les outils
# de lecture courants) ; il cherche l'action utile, lit son schéma, puis l'exécute. Le catalogue peut grandir
# sans alourdir chaque conversation (recherche par mots, sans accents, sur le nom, les mots-clés et la description).
def search_actions(query: str, limit: int = 5) -> list[dict]:
    words = [w for w in drafts._fold(query).split() if len(w) > 2]
    scored = []
    for name, spec in TOOLS.items():
        hay = drafts._fold(" ".join((name.replace("_", " "), spec.get("tags", ""), spec["description"])))
        score = sum(2 if f" {w} " in f" {hay} " else 1 if w in hay else 0 for w in words)
        if score or not words:
            scored.append((score, name, spec))
    scored.sort(key=lambda x: -x[0])
    return [{"action": n, "description": sp["description"], "arguments": sp["schema"]}
            for _, n, sp in scored[:max(1, min(limit, 8))]]


CORE = ("my_accounts", "find_accounts", "library_search", "create_draft", "schedule", "stats_summary", "top_videos")   # montrés d'office (lecture, courants)
META: dict[str, dict] = {
    "search_actions": {
        "description": ("Cherche les actions Chapote CM utiles pour une demande (ex. « trouver une vidéo », « proposer "
                        "un créneau », « préparer une publication »). Renvoie leur nom, description et arguments ; "
                        "puis appelez execute_action."),
        "schema": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Ce que vous voulez faire, en quelques mots."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 8}}, "required": ["query"], "additionalProperties": False},
    },
    "execute_action": {
        "description": ("Exécute une action trouvée avec search_actions. Mêmes contrôles (accord IA, permissions, "
                        "comptes autorisés). Un brouillon n'est jamais publié directement."),
        "schema": {"type": "object", "properties": {
            "action": {"type": "string", "description": "Nom de l'action (donné par search_actions)."},
            "arguments": {"type": "object", "description": "Arguments de l'action."}},
            "required": ["action"], "additionalProperties": False},
    },
}


def exposed_tools() -> list[tuple[str, str, dict]]:
    """Ce que voit le modèle au départ : les outils courants + search_actions / execute_action."""
    return ([(n, TOOLS[n]["description"], TOOLS[n]["schema"]) for n in CORE]
            + [(n, m["description"], m["schema"]) for n, m in META.items()])


def _categories(name: str, result: dict) -> list[str]:
    cats = {"stats_summary": ["stats", "accounts"], "schedule": ["planning", "accounts"],
            "top_videos": ["stats", "accounts"], "my_accounts": ["accounts"], "library_search": ["captions"],
            "suggest_slots": ["planning", "accounts"], "account_style": ["captions", "accounts"],
            "create_draft": ["planning", "accounts"], "predictions": ["stats", "planning", "accounts"],
            "add_prediction": ["stats", "accounts"]}.get(name, ["accounts"])
    text = json.dumps(result, ensure_ascii=False)
    if '"titre"' in text:
        cats = cats + ["captions"]
    return cats


def _count(result: dict) -> int:
    for k in ("comptes", "publications", "videos", "creneaux"):
        if isinstance(result.get(k), list):
            return len(result[k])
    return 1


async def run_tool(token: str, name: str, args: Optional[dict]) -> tuple[str, bool]:
    """Point d'entrée unique des outils (serveur MCP HTTP et appel interne depuis chapote.fr).
    Retour (texte JSON borné, is_error). Journalise chaque appel, sans contenu."""
    args = args if isinstance(args, dict) else {}
    if name == "search_actions":
        try:
            verify_token(token)
        except AssistantDenied as e:
            return e.message, True
        limit = args.get("limit") if isinstance(args.get("limit"), int) and not isinstance(args.get("limit"), bool) else 5
        return json.dumps({"actions": search_actions(str(args.get("query") or ""), limit)},
                          ensure_ascii=False, separators=(",", ":")), False
    if name == "execute_action":
        name = str(args.get("action") or "")
        args = args.get("arguments") if isinstance(args.get("arguments"), dict) else {}
        if name in META:
            return "Action inconnue.", True
    async with SessionFactory() as db:
        return await _run_tool(db, token, name, args)


async def _run_tool(db: AsyncSession, token: str, name: str, args: Optional[dict]) -> tuple[str, bool]:
    started = time.monotonic()
    user_id, claims, status, code, items, cats = None, {}, "ok", None, None, None
    try:
        spec = TOOLS.get(name)
        if spec is None:
            raise AssistantDenied("Outil inconnu.", "unknown_tool")
        user, consent, claims = await authorize(db, token)
        user_id = user.id
        from src.services.rate_limit import cm_assistant_day_limiter, cm_assistant_limiter
        if not (await cm_assistant_limiter.check(str(user.id)) and await cm_assistant_day_limiter.check(str(user.id))):
            raise AssistantDenied("Trop de questions sur vos données pour le moment. Réessayez un peu plus tard.",
                                  "rate_limited")
        args = args if isinstance(args, dict) else {}
        props = spec["schema"]["properties"]
        kinds = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict}
        clean = {k: v for k, v in args.items() if k in props and isinstance(v, kinds.get(props[k].get("type"), str))
                 and (props[k].get("type") == "boolean" or not isinstance(v, bool))}
        refs = await account_scope(db, user)
        try:
            result = await (spec["fn"](db, user, refs, consent, **clean) if spec.get("user")
                            else spec["fn"](db, refs, consent, **clean))
        except drafts.DraftError as e:
            raise AssistantDenied(e.message, e.code)
        # Repère pour « aujourd'hui », « demain » : l'IA ne connaît pas la date.
        now = _paris(utcnow())
        result = {"maintenant": f"{_jour(now)}/{now.year} {now.strftime('%H:%M')} (heure de Paris)",
                  "note": "Une publication = un envoi sur un compte (une vidéo sur 3 comptes compte 3 fois).",
                  **result} if name == "schedule" else {
                  "maintenant": f"{_jour(now)}/{now.year} {now.strftime('%H:%M')} (heure de Paris)", **result}
        items, cats = _count(result), _categories(name, result)
        text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS - 20] + "…(tronqué)"
        return text, False
    except AssistantDenied as e:
        status, code = ("denied" if e.code in ("no_token", "bad_token", "no_user", "no_consent", "stale_token")
                        else "error"), e.code
        return e.message, True
    except Exception as e:  # jamais de trace ni de donnée vers l'IA
        status, code = "error", "internal"
        import logging
        logging.getLogger(__name__).error("cm assistant : erreur dans %s (%s)", name, type(e).__name__)
        return "Erreur interne de l'assistant. Réessayez plus tard.", True
    finally:
        try:
            db.add(CmAssistantAudit(user_id=user_id, tool=(name or "?")[:40], status=status, error_code=code,
                                    duration_ms=int((time.monotonic() - started) * 1000), items=items,
                                    categories=cats, jti_hash=jti_hash(claims) if claims else None))
            await db.commit()
        except Exception:
            await db.rollback()
            import logging
            logging.getLogger(__name__).error("cm assistant : journal d'audit indisponible")


# --------------------------------------------------------------------------
# Conservation des conversations « mes données » (chapote.fr)
# --------------------------------------------------------------------------

async def erase_for_account(db: AsyncSession, acc) -> int:
    """Compte déconnecté (YouTube : suppression sous 7 jours exigée par Google ; idem Meta, TikTok) :
    supprime TOUT DE SUITE les conversations « mes données » des personnes qui voyaient le compte : son
    propriétaire et chaque personne qui a accepté le partage d'un groupe qui le contient (compte TikTok / YouTube d'une
    équipe de l'Espace client chapote.fr : ses membres). Ne valide pas : l'appelant commit."""
    from sqlalchemy import delete as sa_delete
    from src.models.cm import CmGroup, CmGroupAccount, CmGroupShare
    from src.models.conversation import Conversation
    from src.models.user import Membership
    if not settings.CM_ASSISTANT_TOKEN_KEY:
        return 0
    if getattr(acc, "organization_id", None):
        ids = list((await db.execute(select(Membership.user_id)
                                     .where(Membership.organization_id == acc.organization_id))).scalars())
    else:
        ids = [acc.owner_user_id] if getattr(acc, "owner_user_id", None) else []
    platform = next((a.name for a in _registry.ALL if isinstance(acc, a.model)), None)
    if platform is not None and getattr(acc, "id", None) is not None:
        # Personnes à qui un groupe contenant ce compte est partagé (acceptés) : elles interrogent l'assistant sur lui.
        ids += list((await db.execute(select(CmGroupShare.user_id).join(CmGroup, CmGroup.id == CmGroupShare.group_id)
                                      .join(CmGroupAccount, CmGroupAccount.group_id == CmGroup.id)
                                      .where(CmGroupAccount.platform == platform, CmGroupAccount.account_id == acc.id,
                                             CmGroupShare.status == "accepted", CmGroupShare.user_id.is_not(None))
                                      .distinct())).scalars())
    hashes = [user_hash(i) for i in ids if i]
    if not hashes:
        return 0
    res = await db.execute(sa_delete(Conversation).where(Conversation.data_mode.is_(True),
                                                         Conversation.user_hash.in_(hashes)))
    return res.rowcount or 0


async def purge_expired(db: AsyncSession) -> int:
    """Conversations « mes données » inactives depuis CM_ASSISTANT_RETENTION_DAYS : supprimées."""
    from sqlalchemy import delete as sa_delete
    from src.models.conversation import Conversation
    limit = utcnow() - timedelta(days=settings.CM_ASSISTANT_RETENTION_DAYS)
    res = await db.execute(sa_delete(Conversation).where(Conversation.data_mode.is_(True),
                                                         Conversation.last_activity_at < limit))
    return res.rowcount or 0
