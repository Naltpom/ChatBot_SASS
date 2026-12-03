"""Réglages de notifications d'une PERSONNE (les mêmes sur tous ses appareils) et leur application.

Rangés sur `cm_profiles` (une ligne par personne) :
- `notif_prefs`    : {type: {canal: booléen}}, seulement ce qui diffère du réglage par défaut du niveau du type
  (services/cm_notif_catalog.py) : un changement de niveau par l'admin vaut donc pour qui n'a rien touché ;
- `notif_accounts` : exceptions par compte {"instagram:9": {"mode": …, "off": [types]}} ; mode « default »
  (comme le réglage général, jamais stocké), « important » (l'important seulement), « none » (muet) ou
  « custom » (les types de `off` coupés). Pas de canal par compte : on règle QUOI, pas PAR OÙ ;
- `locale` / `web_seen_at` : langue que l'appareil ou le navigateur a signalée en dernier (langue
  « Automatique ») et dernière activité sur le site (pas de téléphone pendant qu'on est sur le site).
Chaque téléphone (`cm_mobile_devices.enabled`) et chaque navigateur (`cm_web_push_subscriptions.enabled`) a
seulement « Recevoir ici : oui / non ».

Anciennes versions de l'app et du site : elles lisent et écrivent encore un réglage PAR APPAREIL
(`{published, failed, draft, comments, storage, messages, "instagram:9:comments": false}`). `legacy_view()`
le leur présente à partir des réglages de la personne (canal du client qui demande), `apply_legacy()` traduit
ce qu'elles écrivent : « failed » ne coupe plus jamais « compte à reconnecter ».
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import CmProfile
from src.services import platforms
from src.services.cm_notif_catalog import CHANNELS, LEGACY_KEYS, TYPES, defaults, email_offered, important, levels

MODES = ("default", "important", "none", "custom")
# Alternance des plateformes du registre (mêmes 5 noms ; l'ordre de l'alternance est sans effet : noms distincts
# suivis de « : »). Figée à l'import.
_PLATFORM_ALT = "|".join(re.escape(n) for n in platforms.NAMES)
ACCOUNT_KEY_RE = re.compile(r"^(" + _PLATFORM_ALT + r"):(\d{1,10})$")
# Ancien réglage par compte : « instagram:9:messages » ; tous les types liés à un compte (et l'ancien « draft »).
ACCOUNT_PREF_RE = re.compile(r"^(" + _PLATFORM_ALT + r"):(\d{1,10}):("
                             + "|".join(sorted({k for k, t in TYPES.items() if t.account} | set(LEGACY_KEYS))) + r")$")
MAX_ACCOUNTS = 500
# Actif sur le site depuis moins de 2 minutes (la cloche est relue toutes les 60 s) : pas de téléphone.
ON_SITE = timedelta(minutes=2)
SEEN_EVERY = timedelta(seconds=30)

# Pourquoi un canal « toujours actif » ne se coupe pas (réponse 400 du PATCH).
ALWAYS_WHY = {
    "reconnect": "Ce réglage ne peut pas être coupé : sans lui, les publications du compte restent en pause.",
    "new_login": ("Ce réglage ne peut pas être coupé : c’est votre alerte si quelqu’un d’autre se connecte "
                  "à votre compte."),
}


class PrefsError(ValueError):
    """Réglage refusé (type ou canal inconnu, canal impossible à couper) : message pour l'utilisateur."""


def account_types(platform: str, ig_mode: Optional[str] = None) -> list[str]:
    """Types qu'un compte de cette plateforme peut produire (ceux qu'on règle par compte)."""
    return [k for k, t in TYPES.items() if t.account and t.applies(platform, ig_mode)]


class PersonPrefs:
    """Réglages effectifs d'une personne. `levels` : niveaux effectifs (cm_notif_catalog.levels)."""

    def __init__(self, levels: dict[str, str], prefs: Optional[dict] = None, accounts: Optional[dict] = None):
        self.levels = levels
        self.prefs: dict[str, dict[str, bool]] = {}
        for key, chans in (prefs or {}).items():
            if key in TYPES and isinstance(chans, dict):
                ok = {c: v for c, v in chans.items() if c in CHANNELS and isinstance(v, bool)}
                if ok:
                    self.prefs[key] = ok
        self.accounts: dict[str, dict] = {}
        for acc, exc in list((accounts or {}).items())[:MAX_ACCOUNTS]:
            m = ACCOUNT_KEY_RE.match(str(acc))
            if m and isinstance(exc, dict) and exc.get("mode") in MODES and exc.get("mode") != "default":
                off = sorted({k for k in exc.get("off") or [] if k in account_types(m.group(1))})
                if exc["mode"] != "custom" or off:
                    self.accounts[acc] = {"mode": exc["mode"], "off": off if exc["mode"] == "custom" else []}

    def level(self, key: str) -> str:
        return self.levels.get(key) or TYPES[key].level

    # ---- Lecture

    def channel_on(self, key: str, channel: str) -> bool:
        """Réglage général d'un canal pour un type (sans exception de compte)."""
        t = TYPES[key]
        if channel in t.always:
            return True
        if channel == "email" and not email_offered(t, self.level(key)):
            return False
        v = self.prefs.get(key, {}).get(channel)
        return v if isinstance(v, bool) else defaults(t, self.level(key))[channel]

    def account_mode(self, platform: str, account_id: int) -> dict:
        return self.accounts.get(f"{platform}:{account_id}") or {"mode": "default", "off": []}

    def account_allows(self, key: str, platform: str, account_id: int) -> bool:
        exc = self.account_mode(platform, account_id)
        mode = exc["mode"]
        if mode == "none":
            return False
        if mode == "important":
            return important(self.level(key))
        return key not in exc["off"]

    def wants(self, key: str, channel: str, platform: Optional[str] = None, account_id: Optional[int] = None) -> bool:
        """Ce canal doit-il recevoir cet événement ? (type, plateforme, réglage général, exception du compte)."""
        t = TYPES.get(key)
        if t is None:
            return channel != "email"
        if not t.applies(platform):
            return False
        if channel in t.always:
            return True
        if not self.channel_on(key, channel):
            return False
        if t.account and platform and account_id is not None:
            return self.account_allows(key, platform, account_id)
        return True

    def wanted(self, key: str, platform: Optional[str] = None, account_id: Optional[int] = None) -> bool:
        """Compté dans la pastille de la cloche : au moins un canal actif (ou « cloche toujours »)."""
        t = TYPES.get(key)
        if t is None or "bell" in t.always:
            return True
        return any(self.wants(key, c, platform, account_id) for c in CHANNELS)

    def mutes_anything(self) -> bool:
        return bool(self.accounts) or any(v is False for chans in self.prefs.values() for v in chans.values())

    # ---- Écriture

    def set_channel(self, key: str, channel: str, on: bool) -> None:
        t = TYPES.get(key)
        if t is None or channel not in CHANNELS:
            raise PrefsError("Type de notification inconnu.")
        if channel in t.always:
            if not on:
                raise PrefsError(ALWAYS_WHY.get(key, ALWAYS_WHY["reconnect"]))
            return
        if channel == "email" and not email_offered(t, self.level(key)):
            if on:
                raise PrefsError("Pas d’e-mail pour ce type de notification.")
            return
        chans = self.prefs.setdefault(key, {})
        if on == defaults(t, self.level(key))[channel]:
            chans.pop(channel, None)
        else:
            chans[channel] = on
        if not chans:
            self.prefs.pop(key, None)

    def set_account(self, acc: str, mode: str, off: Iterable[str] = ()) -> None:
        m = ACCOUNT_KEY_RE.match(acc or "")
        if not m or mode not in MODES:
            raise PrefsError("Réglage de compte invalide.")
        allowed = account_types(m.group(1))
        off = sorted(set(off or []))
        if any(k not in allowed for k in off):
            raise PrefsError("Type de notification inconnu pour ce compte.")
        if mode == "default" or (mode == "custom" and not off):
            self.accounts.pop(acc, None)
            return
        if acc not in self.accounts and len(self.accounts) >= MAX_ACCOUNTS:
            raise PrefsError("Trop de comptes réglés à part.")
        self.accounts[acc] = {"mode": mode, "off": off if mode == "custom" else []}

    def set_account_type(self, acc: str, key: str, on: bool) -> None:
        """Un type pour un compte (ancien réglage « instagram:9:comments ») : l'exception devient « custom »."""
        m = ACCOUNT_KEY_RE.match(acc)
        if not m or key not in account_types(m.group(1)):
            return
        platform, account_id = m.group(1), int(m.group(2))
        off = {k for k in account_types(platform) if not self.account_allows(k, platform, account_id)}
        (off.discard if on else off.add)(key)
        self.set_account(acc, "custom", off)

    def stored(self) -> tuple[Optional[dict], Optional[dict]]:
        """(notif_prefs, notif_accounts) à ranger sur le profil (None quand tout est par défaut)."""
        return ({k: dict(v) for k, v in self.prefs.items()} or None,
                {k: dict(v) for k, v in self.accounts.items()} or None)

    # ---- Anciens clients (réglage par appareil)

    def legacy_view(self, channel: str) -> dict:
        out = {legacy: self.channel_on(key, channel) for legacy, key in LEGACY_KEYS.items()}
        for acc in self.accounts:
            platform, _, rid = acc.partition(":")
            for key in ("comments", "messages"):
                if TYPES[key].applies(platform) and not self.account_allows(key, platform, int(rid)):
                    out[f"{acc}:{key}"] = False
        return out

    def apply_legacy(self, channel: str, raw: dict) -> None:
        """Ce qu'un ancien client écrit pour SON appareil vaut pour ce canal sur tous les appareils de la personne.
        Clés inconnues ignorées, jamais d'erreur."""
        for k, v in (raw or {}).items():
            if not isinstance(v, bool):
                continue
            if k in LEGACY_KEYS:
                self.set_channel(LEGACY_KEYS[k], channel, v)
                continue
            m = ACCOUNT_PREF_RE.match(str(k))
            if m:
                self.set_account_type(f"{m.group(1)}:{m.group(2)}", LEGACY_KEYS.get(m.group(3), m.group(3)), v)


async def prefs_of(db: AsyncSession, user_id: int) -> PersonPrefs:
    """Réglages effectifs d'une personne (niveaux de l'admin compris)."""
    p = await db.get(CmProfile, user_id)
    return PersonPrefs(await levels(db), p.notif_prefs if p else None, p.notif_accounts if p else None)


async def save_prefs(db: AsyncSession, user_id: int, prefs: PersonPrefs) -> None:
    """Range les réglages sur le profil (créé au besoin) ; le commit reste à l'appelant."""
    p = await profile_for_update(db, user_id)
    p.notif_prefs, p.notif_accounts = prefs.stored()


def resolve_lang(explicit: Optional[str], *locales: Optional[str]) -> Optional[str]:
    """Langue d'un message : celle choisie dans le profil, sinon (« Automatique ») la première langue signalée
    par l'appareil, le navigateur ou la personne. « en » pour l'anglais, None pour le français."""
    for v in (explicit if explicit in ("fr", "en") else None, *locales):
        if v in ("fr", "en"):
            return "en" if v == "en" else None
    return None


class Person:
    """Ce que le moteur d'envoi sait d'une destinataire : réglages, langue, activité sur le site."""

    def __init__(self, prefs: PersonPrefs, language: Optional[str] = None, locale: Optional[str] = None,
                 web_seen_at=None):
        self.prefs, self.language, self.locale, self.web_seen_at = prefs, language, locale, web_seen_at

    def lang(self, device_locale: Optional[str] = None) -> Optional[str]:
        return resolve_lang(self.language, device_locale, self.locale)

    def on_site(self, now=None) -> bool:
        return self.web_seen_at is not None and (now or utcnow()) - self.web_seen_at < ON_SITE


def person_of(profile: Optional[CmProfile], levels: dict[str, str]) -> Person:
    if profile is None:
        return Person(PersonPrefs(levels))
    return Person(PersonPrefs(levels, profile.notif_prefs, profile.notif_accounts), profile.language,
                  profile.locale, profile.web_seen_at)


async def people(db: AsyncSession, user_ids: Iterable[int], levels: dict[str, str]) -> dict[int, Person]:
    """Réglages de tout un lot de destinataires, en une requête (personne sans profil : réglages par défaut)."""
    ids = set(user_ids)
    rows = {p.user_id: p for p in (await db.execute(select(CmProfile).where(CmProfile.user_id.in_(ids)))).scalars()} if ids else {}
    return {uid: person_of(rows.get(uid), levels) for uid in ids}


async def profile_for_update(db: AsyncSession, user_id: int) -> CmProfile:
    """Profil de la personne, créé s'il n'existe pas (sans conflit si deux requêtes arrivent ensemble)."""
    p = await db.get(CmProfile, user_id)
    if p is None:
        await db.execute(pg_insert(CmProfile).values(user_id=user_id, prefs_rev=0, updated_at=utcnow())
                         .on_conflict_do_nothing(index_elements=["user_id"]))
        p = await db.get(CmProfile, user_id)
    return p


def locale_of(value: Optional[str]) -> Optional[str]:
    """« en-GB », « fr », « EN » … → « en » | « fr » ; autre chose ou rien : None."""
    v = (value or "").strip().lower()
    return "en" if v.startswith("en") else "fr" if v.startswith("fr") else None


def client_locale(headers) -> Optional[str]:
    """Langue réellement affichée par le client cm (en-tête X-Chapote-Lang), ou None s'il ne la donne pas."""
    return locale_of(headers.get("x-chapote-lang"))


async def note_client(db: AsyncSession, user_id: int, headers) -> None:
    """La cloche vient d'être relue : langue du client (« Automatique ») et, depuis le site, activité récente.
    Écrit au plus toutes les 30 s ; la relecture de l'app ne compte pas comme une visite du site."""
    locale = client_locale(headers)
    on_site = (headers.get("x-chapote-app") or "").strip().lower() == "cm"
    if not locale and not on_site:
        return
    now = utcnow()
    p = await db.get(CmProfile, user_id)
    if p is not None and (not locale or p.locale == locale) and (
            not on_site or (p.web_seen_at is not None and now - p.web_seen_at < SEEN_EVERY)):
        return
    p = p or await profile_for_update(db, user_id)
    if locale:
        p.locale = locale
    if on_site:
        p.web_seen_at = now
    await db.commit()
