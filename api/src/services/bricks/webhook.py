"""Brique « appeler une URL » (`webhook.url.call`) : POST JSON signé vers une autre application, avec les secrets du
tiroir (cm_chain_secrets), et ses modèles. Contrat : docs/CM_CHAIN_HOOKS.md, « Appels sortants ».

Raisons d'un échec, en codes courts : `url_refused:<not_https|port|private_ip|hooks_path|redirect|unresolvable|
invalid>`, `http_failed:<statut|timeout|unreachable|too_large|invalid_body>`, `secret_missing:<sign_secret|
auth_secret>`."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import posixpath
import re
import time
import uuid
from datetime import timedelta
from typing import Any, Optional
from urllib.parse import unquote, urlsplit

from src.core.time import utcnow
from src.services import cm_bricks as b
from src.services import cm_chain_secrets, safe_fetch
from src.services.cm_chain_vars import iso

KEY = "webhook.url.call"
URL_MAX = 2000
RESPONSE_MAX = 2048
BODY_MAX = 64 * 1024
ATTEMPTS = 3
BACKOFF_S = (1, 2)
# Durée d'un essai, résolution DNS et réponse comprises : une étape ne dépasse l'échéance du tick que d'un essai.
ATTEMPT_S = 8.0
HOOKS_PATH = "/api/cm/hooks"
URL_REFUSED, HTTP_FAILED, SECRET_MISSING = "url_refused", "http_failed", "secret_missing"
SECRET_PARAMS = ("sign_secret", "auth_secret")
# Lu au-delà de RESPONSE_MAX : un secret à cheval sur la coupure est masqué en entier.
_READ_MARGIN = 2 * cm_chain_secrets.VALUE_MAX
_URL_CHARS = re.compile(r"[!-~]+")
_pause = asyncio.sleep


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


def _transient(e: safe_fetch.FetchError) -> Optional[str]:
    if isinstance(e, safe_fetch.FetchTimeout):
        return "timeout"
    if isinstance(e, safe_fetch.Unreachable):
        return "unreachable"
    return None


def _secret_forms(secrets: dict) -> list[str]:
    """Formes sous lesquelles un destinataire renverrait un secret : brute, et échappée en JSON (`\\/` compris)."""
    forms: set[str] = set()
    for secret in secrets.values():
        if secret:
            escaped = json.dumps(secret)[1:-1]
            forms |= {secret, escaped, escaped.replace("/", "\\/")}
    return sorted(forms, key=len, reverse=True)


def _tail(text: str, form: str) -> int:
    """Longueur du plus long début de `form` qui finit `text`."""
    for at in range(max(0, len(text) - len(form) + 1), len(text)):
        if text[at] == form[0] and form.startswith(text[at:]):
            return len(text) - at
    return 0


def _masked(text: str, forms: list[str], cut: bool) -> str:
    """Texte sans les secrets (chaque passage remplacé par `***`), puis coupé à RESPONSE_MAX ; `cut` : texte lu en
    partie, un début de secret à la fin est masqué aussi."""
    hidden = [False] * len(text)
    for form in forms:
        at = text.find(form)
        while at != -1:
            hidden[at:at + len(form)] = [True] * len(form)
            at = text.find(form, at + 1)
        tail = _tail(text, form) if cut else 0
        if tail:
            hidden[-tail:] = [True] * tail
    out: list[str] = []
    for i, char in enumerate(text):
        if not hidden[i]:
            out.append(char)
        elif i == 0 or not hidden[i - 1]:
            out.append("***")
    return "".join(out)[:RESPONSE_MAX]


async def _attempt(url: str, body: bytes, secrets: dict, headers: dict, delivery: str, deadline: float
                   ) -> tuple[Optional[safe_fetch.SignedResponse], Optional[str], bool]:
    """(réponse, raison d'un échec, échec à réessayer) d'un essai : résolution DNS et envoi avant `deadline`."""
    try:
        async with asyncio.timeout_at(deadline):
            try:
                ip = await safe_fetch.resolve_public_ip(url)
            except safe_fetch.FetchError as e:
                refused = ("unresolvable" if isinstance(e, safe_fetch.HostNotFound)
                           else "private_ip" if isinstance(e, safe_fetch.NotPublic) else "invalid")
                return None, f"{URL_REFUSED}:{refused}", False
            resp = await safe_fetch.signed_post(url, body, secrets["sign_secret"], delivery=delivery, ip=ip,
                                                max_chars=RESPONSE_MAX + _READ_MARGIN, headers=headers,
                                                max_bytes=4 * (RESPONSE_MAX + _READ_MARGIN))
    except TimeoutError:
        return None, f"{HTTP_FAILED}:timeout", True
    except safe_fetch.RedirectRefused:
        return None, f"{URL_REFUSED}:redirect", False
    except safe_fetch.FetchError as e:
        code = _transient(e)
        return None, f"{HTTP_FAILED}:{code}" if code else f"{URL_REFUSED}:invalid", code is not None
    if resp.status >= 500:
        return resp, f"{HTTP_FAILED}:{resp.status}", True
    return resp, None if 200 <= resp.status < 300 else f"{HTTP_FAILED}:{resp.status}", False


def _body(ctx: b.RunContext, delivery: str, data: Any) -> Optional[bytes]:
    """Corps JSON envoyé ; None s'il n'est pas sérialisable (NaN, infini, référence circulaire)."""
    try:
        return json.dumps({"rule_id": ctx.rule_id, "run_id": ctx.run_id, "delivery": delivery,
                           "data": {} if data is None else data}, default=str, separators=(",", ":"),
                          allow_nan=False).encode()
    except ValueError:
        return None


def _room(ctx: b.RunContext, pause: float) -> bool:
    """L'attente puis un essai entier tiennent avant l'échéance du tick ; sans échéance, ATTEMPTS borne les essais."""
    return ctx.deadline is None or time.monotonic() + pause + ATTEMPT_S <= ctx.deadline


async def _call(ctx: b.RunContext, params: dict) -> b.Outcome:
    """Jusqu'à ATTEMPTS essais sur place, chacun ATTEMPT_S au plus de son début à la réponse, séparés par BACKOFF_S :
    27 s au plus. Un nouvel essai qui ne tient pas avant `ctx.deadline` attend la reprise de l'exécution, avec le
    même `delivery` et le compte des essais (`ctx.again`)."""
    again = ctx.again or {}
    before = int(again.get("attempts") or 0)
    attempt = before + 1
    delivery = str(again.get("delivery") or uuid.uuid4())
    url = _url(params)
    refusal = url_refusal(url)
    if refusal:
        return b.Outcome("failed", f"{URL_REFUSED}:{refusal}")
    secrets, missing = await _secrets(ctx, params)
    if missing:
        return b.Outcome("failed", missing)
    output: dict = {"status": None, "response": None, "delivery": delivery}
    body = _body(ctx, delivery, params.get("fields"))
    if body is None or len(body) > BODY_MAX:
        return b.Outcome("failed", f"{HTTP_FAILED}:{'invalid_body' if body is None else 'too_large'}", output)
    headers = {"X-Chapote-Chain-Depth": str(ctx.depth + 1)}
    if secrets["auth_secret"]:
        headers["Authorization"] = f"Bearer {secrets['auth_secret']}"
    loop = asyncio.get_running_loop()
    while True:
        resp, reason, transient = await _attempt(url, body, secrets, headers, delivery, loop.time() + ATTEMPT_S)
        output.update(status=None, response=None)
        if resp is not None:
            cut = len(resp.text) >= RESPONSE_MAX + _READ_MARGIN
            output.update(status=resp.status, response=_masked(resp.text, _secret_forms(secrets), cut))
        if not transient or attempt >= ATTEMPTS:
            return b.Outcome("failed" if reason else "ok", reason, output, attempts=attempt - before)
        pause = BACKOFF_S[attempt - 1]
        if not _room(ctx, pause):
            until = utcnow() + timedelta(seconds=pause)
            return b.Outcome("waiting", reason, {**output, "until": iso(until)},
                             again={"delivery": delivery, "attempts": attempt}, attempts=attempt - before)
        await _pause(pause)
        attempt += 1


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

b.template(
    "webhook.publish_from_url", provider="webhook", jobs=("video_creator", "social_media_manager", "agency"),
    title="Vidéo reçue par webhook → Instagram, TikTok, YouTube",
    title_en="Video received by webhook → Instagram, TikTok, YouTube",
    description="Quand une autre application appelle le webhook signé avec l'adresse d'une vidéo, son titre et sa "
                "légende, télécharger la vidéo et préparer un Reel Instagram, un brouillon TikTok et un Short "
                "YouTube, en brouillon à valider au prochain créneau libre.",
    description_en="When another app calls the signed webhook with a video's address, title and caption, download "
                   "the video and prepare an Instagram Reel, a TikTok draft and a YouTube Short, as a draft to "
                   "approve at the next free slot.",
    gain="Une vidéo produite ailleurs arrive prête à valider sur trois réseaux.",
    gain_en="A video made elsewhere arrives ready to approve on three networks.",
    definition={
        "trigger": {"key": "chain.hook.received", "version": 1, "params": {
            "url_vars": ["video_url"], "text_vars": ["title", "caption"]}},
        "steps": [
            {"key": "content.post.publish", "version": 1, "params": {
                "platform": "instagram", "kind": "video", "account": b.to_fill(), "source": "url",
                "media_url": "{{hook.video_url}}", "title": "{{hook.title}}", "caption": "{{hook.caption}}",
                "when": "draft"}},
            {"key": "content.post.publish", "version": 1, "params": {
                "platform": "tiktok", "kind": "video", "account": b.to_fill(), "source": "post",
                "post": "{{steps.1.post.id}}", "when": "draft", "tiktok_mode": "draft"}},
            {"key": "content.post.publish", "version": 1, "params": {
                "platform": "youtube", "kind": "video", "account": b.to_fill(), "source": "post",
                "post": "{{steps.1.post.id}}", "when": "draft", "youtube_made_for_kids": b.to_fill()}},
        ],
    },
)
