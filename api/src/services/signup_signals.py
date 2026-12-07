"""Relevé anti-fraude d'un compte (table `signup_signals`, modèle src/models/signup_signal.py) et son score.

Un relevé par compte : à sa création par e-mail, Google ou Apple (`signup`), ou à son arrivée sur la liste d'attente de
cm s'il a été créé ailleurs ou plus tôt (`join`). Jamais l'adresse IP en clair : HMAC de l'adresse et de son
sous-réseau (/24 en IPv4, /48 en IPv6), préfixe tronqué affichable, pays et ville lus à l'instant du relevé
(services/geoip.py). Supprimé avec le compte (ON DELETE CASCADE) et au bout de SIGNUP_SIGNALS_RETENTION_DAYS (`purge`).

Score explicable, sans aucun blocage automatique (`score`) :

| code | points | condition |
|---|---|---|
| guard_would_reject | 3 | la garde en observe aurait refusé, ou jeton Turnstile envoyé et refusé |
| unprotected_client | 1 | client en observe sans champ piège ou sans chrono |
| no_captcha | 1 | pas de Turnstile vérifié (jeton absent, clés absentes) ; jamais avec unprotected_client |
| disposable_email | 3 | domaine d'adresse jetable |
| same_subnet | 1 / 2 | 2 comptes / 3 comptes ou plus créés sur le même sous-réseau en 24 h |
| burst | 1 | une autre création de compte dans les 2 minutes |

`same_subnet` et `burst` ne comptent que les relevés `signup` (créations de compte) et ne notent jamais un relevé
`join` : le compte a été créé plus tôt, ailleurs.
| geo_mismatch | 1 | pays de l'IP hors des pays du fuseau horaire de l'appareil (les deux connus) |
| automation_ua | 3 | user-agent absent ou d'automatisation |

Niveaux : 0–1 `low`, 2–3 `watch`, 4 et plus `suspect`. La langue est relevée, jamais notée.

Administration (routers/cm_launch.py) : `risk_out` rend le relevé d'une ligne de /admin/beta, `set_suspect` pose le
marquage d'un superadmin, qui prime sur le score (`is_suspect`) ; `notice_prefix` ouvre la notification « a rejoint la
bêta » (méthode, pays, risque ; jamais l'adresse ni la ville).
"""
import hashlib
import hmac
import ipaddress
import re
import zoneinfo
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any, Optional

from fastapi import Request
from sqlalchemy import ColumnElement, and_, delete, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.signup_signal import KIND_JOIN, KIND_SIGNUP, SignupSignal
from src.models.user import User
from src.services import auth_sessions, geoip
from src.services.signup_guard import CAPTCHA_ABSENT, CAPTCHA_FAILED_STATE, CAPTCHA_UNCONFIGURED, GuardResult
from src.services.user_apps import client_ip

GUARD_WOULD_REJECT = "guard_would_reject"
UNPROTECTED_CLIENT = "unprotected_client"
NO_CAPTCHA = "no_captcha"
DISPOSABLE_EMAIL = "disposable_email"
SAME_SUBNET = "same_subnet"
BURST = "burst"
GEO_MISMATCH = "geo_mismatch"
AUTOMATION_UA = "automation_ua"

LEVEL_LOW = "low"
LEVEL_WATCH = "watch"
LEVEL_SUSPECT = "suspect"
WATCH_FROM = 2
SUSPECT_FROM = 4

SUBNET_WINDOW = timedelta(hours=24)
BURST_WINDOW = timedelta(minutes=2)
IPV4_PREFIX = 24
IPV6_PREFIX = 48

APP_MAX = 40
USER_AGENT_MAX = 300
ACCEPT_LANGUAGE_MAX = 200
AZP_MAX = 255
TZ_MAX = 64
LANGS_MAX = 5
LANG_MAX = 35
SELECT_BY_MAX = 32
ORIGINS = ("register", "login", "mobile")

_AUTOMATION_UA = re.compile(
    r"HeadlessChrome|PhantomJS|Puppeteer|Playwright|Selenium|WebDriver|Cypress|"
    r"\bcurl/|\bWget/|python-requests|python-urllib|python-httpx|aiohttp|Go-http-client|\bJava/|"
    r"Apache-HttpClient|libwww-perl|Scrapy|node-fetch|axios/|undici|PostmanRuntime|insomnia|HTTPie",
    re.IGNORECASE)


@dataclass(frozen=True)
class Score:
    points: int
    reasons: list[dict]
    level: str


def level(points: int) -> str:
    if points >= SUSPECT_FROM:
        return LEVEL_SUSPECT
    return LEVEL_WATCH if points >= WATCH_FROM else LEVEL_LOW


# ------------------------------------------------------------------ adresses ---

def _address(ip: Optional[str]) -> Optional[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def _network(ip: Optional[str]) -> Optional[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    addr = _address(ip)
    if addr is None:
        return None
    bits = IPV4_PREFIX if addr.version == 4 else IPV6_PREFIX
    return ipaddress.ip_network(f"{addr}/{bits}", strict=False)


def ip_prefix(ip: Optional[str]) -> Optional[str]:
    """Forme affichable sans l'adresse complète : « 203.0.113.x » en IPv4, « 2001:db8:abcd::/48 » en IPv6."""
    net = _network(ip)
    if net is None:
        return None
    if net.version == 4:
        return str(net.network_address).rsplit(".", 1)[0] + ".x"
    return str(net)


def _hmac(value: str) -> str:
    return hmac.new(settings.JWT_SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def subnet_hash(ip: Optional[str]) -> Optional[str]:
    """HMAC du sous-réseau (/24, /48) : compte les comptes voisins sans garder l'adresse."""
    net = _network(ip)
    return _hmac(f"subnet:{net}") if net is not None else None


def address_hash(ip: Optional[str]) -> Optional[str]:
    """HMAC de l'adresse telle que reçue, comme `user_sessions.ip_hash` (comparable), sans la normaliser ; None pour
    une adresse invalide."""
    return auth_sessions.ip_hash((ip or "").strip()) if _address(ip) is not None else None


# ---------------------------------------------------------------- référentiels ---

@lru_cache(maxsize=1)
def _disposable_domains() -> frozenset[str]:
    text = (Path(__file__).parent / "assets" / "disposable_email_domains.txt").read_text(encoding="utf-8")
    return frozenset(line.strip().lower() for line in text.splitlines() if line.strip() and not line.startswith("#"))


def disposable_email(email: Optional[str]) -> bool:
    """Adresse d'un domaine jetable, ou d'un sous-domaine d'un domaine jetable."""
    if "@" not in (email or ""):
        return False
    domain = (email or "").rsplit("@", 1)[1].strip().lower().rstrip(".")
    parts = domain.split(".")
    domains = _disposable_domains()
    return any(".".join(parts[i:]) in domains for i in range(len(parts) - 1))


def _tz_file(name: str) -> Optional[str]:
    """Table de la base des fuseaux (paquet tzdata, sinon dossier système), ou None."""
    try:
        return resources.files("tzdata").joinpath("zoneinfo", name).read_text(encoding="utf-8")
    except (ModuleNotFoundError, FileNotFoundError):
        pass
    for base in zoneinfo.TZPATH:
        path = Path(base) / name
        if path.is_file():
            return path.read_text(encoding="utf-8")
    return None


def _zone_tables() -> list[str]:
    return [text for name in ("zone.tab", "zone1970.tab") if (text := _tz_file(name)) is not None]


@lru_cache(maxsize=1)
def _zone_countries() -> dict[str, frozenset[str]]:
    found: dict[str, set[str]] = {}
    for text in _zone_tables():
        for line in text.splitlines():
            cols = line.split("\t")
            if line.startswith("#") or len(cols) < 3:
                continue
            found.setdefault(cols[2].strip(), set()).update(c.strip().upper() for c in cols[0].split(","))
    return {zone: frozenset(codes) for zone, codes in found.items()}


def tz_countries(tz: Optional[str]) -> frozenset[str]:
    """Pays où le fuseau IANA est en usage (zone.tab, zone1970.tab) ; vide s'il est inconnu (UTC, alias)."""
    return _zone_countries().get((tz or "").strip(), frozenset())


def automation_ua(user_agent: Optional[str]) -> bool:
    ua = (user_agent or "").strip()
    return not ua or bool(_AUTOMATION_UA.search(ua))


# --------------------------------------------------------------------- score ---

def score(*, captcha: Optional[str], guard: Optional[str], unprotected: bool, email: Optional[str],
          subnet_accounts: int, recent_signups: int, ip_country: Optional[str], tz: Optional[str],
          user_agent: Optional[str]) -> Score:
    """Points et raisons d'un relevé. `captcha` : état Turnstile (None : inconnu, relevé `join`) ; `guard` : refus
    qu'aurait fait la garde ; `unprotected` : client en observe sans champ piège ou sans chrono ; `subnet_accounts` :
    comptes du même sous-réseau en 24 h, celui-ci compris ; `recent_signups` : autres créations de compte dans les
    2 minutes."""
    reasons: list[dict] = []

    def add(code: str, points: int) -> None:
        reasons.append({"code": code, "points": points})

    if guard or captcha == CAPTCHA_FAILED_STATE:
        add(GUARD_WOULD_REJECT, 3)
    if unprotected:
        add(UNPROTECTED_CLIENT, 1)
    elif captcha in (CAPTCHA_ABSENT, CAPTCHA_UNCONFIGURED):
        add(NO_CAPTCHA, 1)
    if disposable_email(email):
        add(DISPOSABLE_EMAIL, 3)
    if subnet_accounts >= 3:
        add(SAME_SUBNET, 2)
    elif subnet_accounts == 2:
        add(SAME_SUBNET, 1)
    if recent_signups > 0:
        add(BURST, 1)
    countries = tz_countries(tz)
    if ip_country and countries and ip_country.upper() not in countries:
        add(GEO_MISMATCH, 1)
    if automation_ua(user_agent):
        add(AUTOMATION_UA, 3)
    points = sum(r["points"] for r in reasons)
    return Score(points, reasons, level(points))


# -------------------------------------------------------------------- relevé ---

def _context_value(context: Any, key: str) -> Any:
    if context is None:
        return None
    if isinstance(context, Mapping):
        return context.get(key)
    return getattr(context, key, None)


def _short(value: Any, limit: int) -> Optional[str]:
    text = value.strip() if isinstance(value, str) else ""
    return text if text and len(text) <= limit else None


def _langs(value: Any) -> Optional[list[str]]:
    langs: list[str] = []
    for raw in value if isinstance(value, (list, tuple)) else ():
        lang = _short(raw, LANG_MAX)
        if lang and lang not in langs:
            langs.append(lang)
            if len(langs) == LANGS_MAX:
                break
    return langs or None


# Les fenêtres sont refiltrées en Python : la session en mémoire des tests unitaires ignore les comparaisons `>=`.
async def _subnet_accounts(db: AsyncSession, subnet: Optional[str], user_id: int, now: datetime) -> int:
    if subnet is None:
        return 1
    cutoff = now - SUBNET_WINDOW
    rows = (await db.execute(select(SignupSignal).where(SignupSignal.subnet_hash == subnet,
                                                        SignupSignal.kind == KIND_SIGNUP,
                                                        SignupSignal.created_at >= cutoff))).scalars().all()
    return 1 + len({r.user_id for r in rows if r.user_id != user_id and r.created_at >= cutoff})


async def _recent_signups(db: AsyncSession, user_id: int, now: datetime) -> int:
    cutoff = now - BURST_WINDOW
    rows = (await db.execute(select(SignupSignal).where(SignupSignal.kind == KIND_SIGNUP,
                                                        SignupSignal.created_at >= cutoff))).scalars().all()
    return len([r for r in rows if r.user_id != user_id and r.created_at >= cutoff])


async def _build(db: AsyncSession, user: User, request: Optional[Request], kind: str, method: str,
                 guard: Optional[GuardResult], context: Any, claims: Optional[Mapping[str, Any]]) -> SignupSignal:
    now = utcnow()
    headers = request.headers if request is not None else {}
    ip = client_ip(request) if request is not None else None
    user_agent = (headers.get("user-agent") or "").strip()[:USER_AGENT_MAX] or None
    tz = _short(_context_value(context, "tz"), TZ_MAX)
    origin = _context_value(context, "origin")
    subnet = subnet_hash(ip)
    place = geoip.lookup(ip)
    azp = (claims or {}).get("azp")
    result = score(
        captcha=guard.captcha if guard else None,
        guard=guard.refusal if guard else None,
        unprotected=bool(guard and guard.missing),
        email=user.email,
        subnet_accounts=await _subnet_accounts(db, subnet, user.id, now) if kind == KIND_SIGNUP else 1,
        recent_signups=await _recent_signups(db, user.id, now) if kind == KIND_SIGNUP else 0,
        ip_country=place.country if place else None,
        tz=tz,
        user_agent=user_agent,
    )
    row = SignupSignal(
        user_id=user.id, kind=kind, method=method,
        app=(headers.get("x-chapote-app") or "").strip().lower()[:APP_MAX] or None,
        ip_hash=address_hash(ip), subnet_hash=subnet, ip_prefix=ip_prefix(ip),
        country=place.country if place else None, city=place.city if place else None,
        user_agent=user_agent, langs=_langs(_context_value(context, "langs")),
        accept_language=(headers.get("accept-language") or "").strip()[:ACCEPT_LANGUAGE_MAX] or None,
        tz=tz, origin=origin if origin in ORIGINS else None,
        select_by=_short(_context_value(context, "select_by"), SELECT_BY_MAX),
        azp=(azp.strip()[:AZP_MAX] or None) if isinstance(azp, str) else None,
        captcha=guard.captcha if guard else None, guard=guard.refusal if guard else None,
        elapsed_ms=guard.elapsed_ms if guard else None,
        score=result.points, reasons=result.reasons, created_at=now,
    )
    return row


async def record(db: AsyncSession, user: User, request: Optional[Request], kind: str, method: str,
                 guard: Optional[GuardResult] = None, context: Any = None,
                 claims: Optional[Mapping[str, Any]] = None) -> SignupSignal:
    """Ajoute le relevé du compte dans la transaction en cours (flush, sans commit). `guard` : résultat de la garde
    d'inscription ou de `signup_guard.check_sso` ; `context` : contexte d'inscription envoyé par le client (modèle ou
    dictionnaire `{tz, langs, origin, select_by}`) ; `claims` : jeton Google ou Apple vérifié (`azp`)."""
    row = await _build(db, user, request, kind, method, guard, context, claims)
    db.add(row)
    await db.flush()
    return row


def method_of(user: User) -> str:
    """Méthode d'inscription d'un compte d'après son fournisseur d'identité."""
    return user.auth_source if user.auth_source in ("google", "apple") else "email"


async def record_join(db: AsyncSession, user: User, request: Optional[Request]) -> None:
    """Relevé `join` d'un compte qui arrive sur la liste d'attente de cm sans relevé (créé ailleurs ou plus tôt), dans
    la transaction en cours, sans commit. Rien sans requête ; un relevé écrit entre-temps par une autre requête est
    gardé (insertion qui ignore le conflit sur `user_id`)."""
    if request is None:
        return
    if (await db.execute(select(SignupSignal.id).where(SignupSignal.user_id == user.id))).scalars().first() is not None:
        return
    row = await _build(db, user, request, KIND_JOIN, method_of(user), None, None, None)
    values = {c.name: getattr(row, c.name) for c in SignupSignal.__table__.columns if c.name != "id"}
    await db.execute(pg_insert(SignupSignal).values(**values).on_conflict_do_nothing(index_elements=["user_id"]))


async def purge(db: AsyncSession, now: Optional[datetime] = None) -> None:
    """Relevés plus vieux que SIGNUP_SIGNALS_RETENTION_DAYS (sans commit)."""
    cutoff = (now or utcnow()) - timedelta(days=settings.SIGNUP_SIGNALS_RETENTION_DAYS)
    await db.execute(delete(SignupSignal).where(SignupSignal.created_at < cutoff))


# ----------------------------------------------------------- administration ---

def is_suspect(sig: SignupSignal) -> bool:
    """Marquage d'un superadmin s'il y en a un, sinon le score (SUSPECT_FROM points et plus)."""
    if sig.suspect_admin is not None:
        return bool(sig.suspect_admin)
    return (sig.score or 0) >= SUSPECT_FROM


def suspect_source(sig: SignupSignal) -> Optional[str]:
    """« admin » (marquage manuel, suspect ou non), « score » (suspect par le score), sinon None."""
    if sig.suspect_admin is not None:
        return "admin"
    return "score" if (sig.score or 0) >= SUSPECT_FROM else None


def suspect_sql() -> ColumnElement[bool]:
    """`is_suspect` en SQL, pour une requête jointe à signup_signals."""
    return or_(SignupSignal.suspect_admin.is_(True),
               and_(SignupSignal.suspect_admin.is_(None), SignupSignal.score >= SUSPECT_FROM))


_APP_UA = re.compile(r"okhttp|Expo|CFNetwork")
_TABLET_UA = re.compile(r"iPad|Tablet")
_MOBILE_UA = re.compile(r"Mobi|iPhone|Android")


def device_kind(user_agent: Optional[str], app: Optional[str] = None) -> Optional[str]:
    """app (Chapote CM), tablet, mobile ou desktop d'après le user-agent ; None s'il n'est pas reconnu."""
    ua = user_agent or ""
    if app == "cm-mobile" or _APP_UA.search(ua):
        return "app"
    if _TABLET_UA.search(ua) or ("Android" in ua and "Mobile" not in ua):
        return "tablet"
    if _MOBILE_UA.search(ua):
        return "mobile"
    if auth_sessions.browser_name(ua) or auth_sessions.system_name(ua):
        return "desktop"
    return None


async def same_subnet_counts(db: AsyncSession, signals: list[SignupSignal]) -> dict[int, int]:
    """Par compte : autres comptes créés (relevés `signup`) sur le même sous-réseau dans les 24 h avant ou après son
    relevé."""
    subnets = {s.subnet_hash for s in signals if s.subnet_hash}
    if not subnets:
        return {}
    rows = (await db.execute(select(SignupSignal.user_id, SignupSignal.subnet_hash, SignupSignal.created_at)
                             .where(SignupSignal.subnet_hash.in_(subnets), SignupSignal.kind == KIND_SIGNUP))).all()
    by_subnet: dict[str, list[tuple[int, datetime]]] = {}
    for user_id, subnet, created_at in rows:
        by_subnet.setdefault(subnet, []).append((user_id, created_at))
    return {
        s.user_id: sum(1 for user_id, at in by_subnet.get(s.subnet_hash, ())
                       if user_id != s.user_id and abs(at - s.created_at) <= SUBNET_WINDOW)
        for s in signals if s.subnet_hash
    }


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() + "Z" if value else None


def risk_out(sig: Optional[SignupSignal], same_subnet_24h: int = 0) -> Optional[dict]:
    """Relevé d'un compte pour /admin/beta (sans l'adresse IP ni ses empreintes), ou None sans relevé."""
    if sig is None:
        return None
    return {
        "level": level(sig.score or 0), "score": sig.score or 0, "reasons": list(sig.reasons or []),
        "suspect": is_suspect(sig), "suspect_source": suspect_source(sig),
        "kind": sig.kind, "method": sig.method, "app": sig.app,
        "country": sig.country, "city": sig.city, "ip_prefix": sig.ip_prefix,
        "ua": {"browser": auth_sessions.browser_name(sig.user_agent), "os": auth_sessions.system_name(sig.user_agent),
               "device": device_kind(sig.user_agent, sig.app)},
        "langs": list(sig.langs or []), "tz": sig.tz, "origin": sig.origin, "select_by": sig.select_by, "azp": sig.azp,
        "captcha": sig.captcha, "elapsed_ms": sig.elapsed_ms, "same_subnet_24h": same_subnet_24h,
        "created_at": _iso(sig.created_at),
    }


async def set_suspect(db: AsyncSession, user_id: int, suspect: bool) -> Optional[SignupSignal]:
    """Marquage « Suspect » / « Pas suspect » d'un superadmin, qui prime sur le score (sans commit) ; None si le compte
    n'a pas de relevé."""
    sig = (await db.execute(select(SignupSignal).where(SignupSignal.user_id == user_id))).scalars().first()
    if sig is None:
        return None
    sig.suspect_admin = suspect
    sig.suspect_admin_at = utcnow()
    await db.flush()
    return sig


# ------------------------------------------------------------- notification ---

METHOD_LABEL = {"email": ("E-mail", "Email"), "google": ("Google", "Google"), "apple": ("Apple", "Apple")}
LEVEL_LABEL = {LEVEL_LOW: ("risque faible", "low risk"), LEVEL_WATCH: ("à surveiller", "worth a look"),
               LEVEL_SUSPECT: ("suspect", "suspect")}
REASON_LABEL = {
    GUARD_WOULD_REJECT: ("anti-robot échoué", "failed bot check"),
    UNPROTECTED_CLIENT: ("client sans anti-robot", "client without bot check"),
    NO_CAPTCHA: ("sans captcha", "no captcha"),
    DISPOSABLE_EMAIL: ("adresse jetable", "disposable address"),
    SAME_SUBNET: ("même réseau", "same network"),
    BURST: ("rafale d'inscriptions", "signup burst"),
    GEO_MISMATCH: ("pays et fuseau différents", "country and time zone differ"),
    AUTOMATION_UA: ("navigateur automatisé", "automated browser"),
}
UNKNOWN_COUNTRY = ("pays inconnu", "unknown country")

# Noms français et anglais des pays les plus fréquents ; les autres prennent le nom anglais de iso3166.tab.
_COUNTRIES = """
AE|Émirats arabes unis|United Arab Emirates
AR|Argentine|Argentina
AT|Autriche|Austria
AU|Australie|Australia
BD|Bangladesh|Bangladesh
BE|Belgique|Belgium
BF|Burkina Faso|Burkina Faso
BG|Bulgarie|Bulgaria
BJ|Bénin|Benin
BR|Brésil|Brazil
BY|Biélorussie|Belarus
CA|Canada|Canada
CD|République démocratique du Congo|Democratic Republic of the Congo
CG|Congo|Republic of the Congo
CH|Suisse|Switzerland
CI|Côte d'Ivoire|Côte d'Ivoire
CL|Chili|Chile
CM|Cameroun|Cameroon
CN|Chine|China
CO|Colombie|Colombia
CY|Chypre|Cyprus
CZ|Tchéquie|Czechia
DE|Allemagne|Germany
DK|Danemark|Denmark
DZ|Algérie|Algeria
EE|Estonie|Estonia
EG|Égypte|Egypt
ES|Espagne|Spain
FI|Finlande|Finland
FR|France|France
GA|Gabon|Gabon
GB|Royaume-Uni|United Kingdom
GF|Guyane|French Guiana
GN|Guinée|Guinea
GP|Guadeloupe|Guadeloupe
GR|Grèce|Greece
HK|Hong Kong|Hong Kong
HR|Croatie|Croatia
HT|Haïti|Haiti
HU|Hongrie|Hungary
ID|Indonésie|Indonesia
IE|Irlande|Ireland
IL|Israël|Israel
IN|Inde|India
IQ|Irak|Iraq
IR|Iran|Iran
IS|Islande|Iceland
IT|Italie|Italy
JP|Japon|Japan
KE|Kenya|Kenya
KR|Corée du Sud|South Korea
LB|Liban|Lebanon
LT|Lituanie|Lithuania
LU|Luxembourg|Luxembourg
LV|Lettonie|Latvia
MA|Maroc|Morocco
MC|Monaco|Monaco
MG|Madagascar|Madagascar
ML|Mali|Mali
MQ|Martinique|Martinique
MT|Malte|Malta
MU|Maurice|Mauritius
MX|Mexique|Mexico
MY|Malaisie|Malaysia
NC|Nouvelle-Calédonie|New Caledonia
NG|Nigeria|Nigeria
NL|Pays-Bas|Netherlands
NO|Norvège|Norway
NZ|Nouvelle-Zélande|New Zealand
PE|Pérou|Peru
PF|Polynésie française|French Polynesia
PH|Philippines|Philippines
PK|Pakistan|Pakistan
PL|Pologne|Poland
PT|Portugal|Portugal
RE|La Réunion|Réunion
RO|Roumanie|Romania
RS|Serbie|Serbia
RU|Russie|Russia
SA|Arabie saoudite|Saudi Arabia
SE|Suède|Sweden
SG|Singapour|Singapore
SI|Slovénie|Slovenia
SK|Slovaquie|Slovakia
SN|Sénégal|Senegal
TG|Togo|Togo
TH|Thaïlande|Thailand
TN|Tunisie|Tunisia
TR|Turquie|Türkiye
TW|Taïwan|Taiwan
UA|Ukraine|Ukraine
US|États-Unis|United States
VN|Viêt Nam|Vietnam
YT|Mayotte|Mayotte
ZA|Afrique du Sud|South Africa
"""


@lru_cache(maxsize=1)
def _country_names() -> dict[str, tuple[str, str]]:
    names: dict[str, tuple[str, str]] = {}
    for line in (_tz_file("iso3166.tab") or "").splitlines():
        cols = line.split("\t")
        if not line.startswith("#") and len(cols) >= 2:
            names[cols[0].strip().upper()] = (cols[1].strip(), cols[1].strip())
    for line in _COUNTRIES.strip().splitlines():
        code, fr, en = line.split("|")
        names[code] = (fr, en)
    return names


def country_name(code: Optional[str], lang: str = "fr") -> Optional[str]:
    """Nom du pays (code ISO à deux lettres) dans la langue demandée ; le code lui-même s'il est inconnu."""
    if not code:
        return None
    names = _country_names().get(code.strip().upper())
    return (names[1] if lang == "en" else names[0]) if names else code.strip().upper()


def notice_prefix(sig: Optional[SignupSignal], user: User, lang: str = "fr") -> str:
    """Début de la notification « a rejoint la bêta » : méthode · pays · risque, puis les deux premières raisons si le
    compte est suspect. Sans relevé : méthode d'après le fournisseur d'identité, pays inconnu, sans niveau. Jamais
    l'adresse IP ni la ville : la notification s'affiche sur l'écran verrouillé."""
    k = 1 if lang == "en" else 0
    method = METHOD_LABEL.get(sig.method if sig is not None else method_of(user), METHOD_LABEL["email"])[k]
    country = country_name(sig.country, lang) if sig is not None else None
    parts = [method, country or UNKNOWN_COUNTRY[k]]
    if sig is None:
        return " · ".join(parts)
    if is_suspect(sig):
        reasons = [REASON_LABEL[r["code"]][k] for r in (sig.reasons or []) if r.get("code") in REASON_LABEL][:2]
        label = LEVEL_LABEL[LEVEL_SUSPECT][k]
        parts.append(label + (": " if k else " : ") + ", ".join(reasons) if reasons else label)
    else:
        found = level(sig.score or 0)
        # Score de suspect mais marqué « Pas suspect » par un superadmin.
        parts.append(LEVEL_LABEL[LEVEL_WATCH if found == LEVEL_SUSPECT else found][k])
    return " · ".join(parts)
