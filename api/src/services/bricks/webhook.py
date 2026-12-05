"""Brique « appeler une URL » (`webhook.url.call`) : POST JSON signé vers une autre application, avec les secrets du
tiroir (cm_chain_secrets), et son modèle. Contrat : docs/CM_CHAIN_HOOKS.md, « Appels sortants ».

Raisons d'un échec, en codes courts : `url_refused:<not_https|port|private_ip|hooks_path|redirect|unresolvable|
invalid>`, `http_failed:<statut|timeout|unreachable|too_large>`, `secret_missing:<sign_secret|auth_secret>`."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import posixpath
import re
import uuid
from typing import Any, Optional
from urllib.parse import unquote, urlsplit

from src.services import cm_bricks as b
from src.services import cm_chain_secrets, safe_fetch

KEY = "webhook.url.call"
URL_MAX = 2000
RESPONSE_MAX = 2048
BODY_MAX = 64 * 1024
ATTEMPTS = 3
BACKOFF_S = (1, 2)
# Délai d'un essai et budget de tout l'appel, pauses comprises : 3 × 8 s + 1 s + 2 s reste sous 30 s.
ATTEMPT_S = 8.0
TOTAL_S = 29.0
HOOKS_PATH = "/api/cm/hooks"
URL_REFUSED, HTTP_FAILED, SECRET_MISSING = "url_refused", "http_failed", "secret_missing"
SECRET_PARAMS = ("sign_secret", "auth_secret")
_URL_CHARS = re.compile(r"[!-~]+")


def _hooks_path(path: str) -> bool:
    """Chemin d'un webhook entrant de cm, une fois décodé et normalisé (`/x/../api//cm/%68ooks/…`)."""
    decoded = path
    for _ in range(3):
        decoded = unquote(decoded)
    decoded = decoded.replace("\\", "/").lower()
    norm = posixpath.normpath("/" + decoded.lstrip("/"))
    return norm == HOOKS_PATH or norm.startswith(HOOKS_PATH + "/")


def url_refusal(url: Any) -> Optional[str]:
    """Code du refus d'une adresse avant toute résolution DNS, sinon None. Une IP écrite dans l'adresse est jugée
    ici ; un nom d'hôte l'est à la résolution."""
    if not isinstance(url, str) or len(url) > URL_MAX or not _URL_CHARS.fullmatch(url):
        return "invalid"
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return "invalid"
    if parts.scheme != "https":
        return "not_https"
    host = (parts.hostname or "").rstrip(".")
    if not host or parts.username is not None or parts.password is not None:
        return "invalid"
    if port not in (None, 443):
        return "port"
    if _hooks_path(parts.path):
        return "hooks_path"
    if host == "localhost" or host.endswith(".localhost"):
        return "private_ip"
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        return None
    return None if literal.is_global else "private_ip"


async def _secrets(ctx: b.RunContext, params: dict) -> tuple[dict[str, Optional[str]], Optional[str]]:
    """(valeurs des secrets choisis, raison d'un refus). Le secret d'accès part dans un en-tête : une valeur qui n'y
    tient pas (hors ASCII imprimable) est refusée comme un secret absent."""
    found: dict[str, Optional[str]] = {}
    for param in SECRET_PARAMS:
        name = params.get(param)
        found[param] = await cm_chain_secrets.value(ctx.db, ctx.tenant, name) if name else None
        if name and found[param] is None:
            return {}, f"{SECRET_MISSING}:{param}"
    auth = found["auth_secret"]
    if auth is not None and not (auth.isascii() and auth.isprintable()):
        return {}, f"{SECRET_MISSING}:auth_secret"
    return found, None


def _url(params: dict) -> Any:
    url = params.get("url")
    return url.strip() if isinstance(url, str) else url


async def _resolve(url: str) -> tuple[Optional[str], Optional[str]]:
    """(IP publique, raison d'un refus) : une seule résolution, l'IP sert aux trois essais."""
    try:
        return await safe_fetch.resolve_public_ip(url), None
    except safe_fetch.FetchError as e:
        return None, "unresolvable" if isinstance(e, safe_fetch.HostNotFound) else "private_ip"


def _transient(e: safe_fetch.FetchError) -> Optional[str]:
    if isinstance(e, safe_fetch.FetchTimeout):
        return "timeout"
    if isinstance(e, safe_fetch.Unreachable):
        return "unreachable"
    return None


async def _send(url: str, ip: str, body: bytes, secret: Optional[str], headers: dict, delivery: str
                ) -> tuple[Optional[safe_fetch.SignedResponse], Optional[str]]:
    """(dernière réponse, raison d'un échec) : ATTEMPTS essais au plus sur 5xx, délai ou hôte injoignable, espacés de
    BACKOFF_S, le tout dans TOTAL_S ; 3xx et 4xx sans nouvel essai."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + TOTAL_S
    last: tuple[Optional[safe_fetch.SignedResponse], str] = (None, f"{HTTP_FAILED}:timeout")
    for attempt in range(ATTEMPTS):
        if attempt:
            pause = BACKOFF_S[attempt - 1]
            if deadline - loop.time() <= pause:
                break
            await asyncio.sleep(pause)
        try:
            async with asyncio.timeout(min(ATTEMPT_S, deadline - loop.time())):
                resp = await safe_fetch.signed_post(url, body, secret, delivery=delivery, ip=ip,
                                                    max_chars=RESPONSE_MAX, headers=headers)
        except TimeoutError:
            last = (None, f"{HTTP_FAILED}:timeout")
            continue
        except safe_fetch.RedirectRefused:
            return None, f"{URL_REFUSED}:redirect"
        except safe_fetch.FetchError as e:
            code = _transient(e)
            if code is None:
                return None, f"{URL_REFUSED}:invalid"
            last = (None, f"{HTTP_FAILED}:{code}")
            continue
        if resp.status >= 500:
            last = (resp, f"{HTTP_FAILED}:{resp.status}")
            continue
        return resp, None if 200 <= resp.status < 300 else f"{HTTP_FAILED}:{resp.status}"
    return last


def _response(resp: Optional[safe_fetch.SignedResponse], secrets: dict) -> Optional[str]:
    """Texte de la réponse, sans les secrets envoyés qu'un destinataire renverrait."""
    if resp is None:
        return None
    text = resp.text
    for secret in secrets.values():
        if secret:
            text = text.replace(secret, "***")
    return text


async def _call(ctx: b.RunContext, params: dict) -> b.Outcome:
    url = _url(params)
    refusal = url_refusal(url)
    if refusal:
        return b.Outcome("failed", f"{URL_REFUSED}:{refusal}")
    secrets, missing = await _secrets(ctx, params)
    if missing:
        return b.Outcome("failed", missing)
    ip, refusal = await _resolve(url)
    if refusal:
        return b.Outcome("failed", f"{URL_REFUSED}:{refusal}")
    delivery = str(uuid.uuid4())
    data = params.get("fields")
    body = json.dumps({"rule_id": ctx.rule_id, "run_id": ctx.run_id, "delivery": delivery,
                       "data": {} if data is None else data}, default=str, separators=(",", ":")).encode()
    if len(body) > BODY_MAX:
        return b.Outcome("failed", f"{HTTP_FAILED}:too_large", {"status": None, "response": None,
                                                                 "delivery": delivery})
    headers = {"X-Chapote-Chain-Depth": str(ctx.depth + 1)}
    if secrets["auth_secret"]:
        headers["Authorization"] = f"Bearer {secrets['auth_secret']}"
    resp, reason = await _send(url, ip, body, secrets["sign_secret"], headers, delivery)
    output = {"status": resp.status if resp else None, "response": _response(resp, secrets), "delivery": delivery}
    return b.Outcome("failed" if reason else "ok", reason, output)


async def _describe(ctx: b.RunContext, params: dict) -> b.Outcome:
    """Contrôles faits sans réseau (ni résolution DNS, ni envoi)."""
    refusal = url_refusal(_url(params))
    if refusal:
        return b.Outcome("failed", f"{URL_REFUSED}:{refusal}")
    _, missing = await _secrets(ctx, params)
    if missing:
        return b.Outcome("failed", missing)
    return b.Outcome("ok", output={"status": None, "response": None, "delivery": None})


b.source("chain.secrets", cm_chain_secrets.choices)
_SECRET = {"type": "string", "x-source": "chain.secrets"}

b.action(
    KEY, version=1, provider="webhook", label="Appeler une URL", label_en="Call a URL",
    summary="appeler {url}", summary_en="call {url}",
    params={"type": "object", "required": ["url"], "properties": {
        "url": {"type": "string", "maxLength": URL_MAX, "title": "Adresse (https)", "title_en": "Address (https)"},
        "fields": {"type": "object", "title": "Données envoyées", "title_en": "Data sent"},
        "sign_secret": {**_SECRET, "title": "Secret de signature", "title_en": "Signing secret"},
        "auth_secret": {**_SECRET, "title": "Jeton d'accès (Bearer)", "title_en": "Access token (Bearer)"}}},
    outputs={"status": "integer", "response": "text", "delivery": "text"}, effect="external",
    cost=b.Cost({"http_out": 1}), run=_call, dry_run=_describe,
)

b.template(
    "webhook.notify_on_publish", provider="webhook", jobs=("video_creator", "streamer", "social_media_manager"),
    title="Prévenir une autre application", title_en="Notify another app",
    description="Quand une publication est en ligne, envoyer son titre, sa plateforme, son compte et son lien à "
                "l'adresse d'une autre application (Zapier, Make, n8n…).",
    description_en="When a post goes live, send its title, platform, account and link to another app's address "
                   "(Zapier, Make, n8n…).",
    gain="Vos autres outils apprennent chaque publication dès qu'elle sort.",
    gain_en="Your other tools hear about every post as soon as it goes live.",
    definition={
        "trigger": {"key": "content.target.published", "version": 1, "params": {}},
        "steps": [{"key": KEY, "version": 1, "params": {"url": b.to_fill(), "fields": {
            "title": "{{trigger.post.title}}", "platform": "{{trigger.target.platform}}",
            "account": "{{trigger.target.account}}", "url": "{{trigger.target.url}}"}}}],
    },
)
