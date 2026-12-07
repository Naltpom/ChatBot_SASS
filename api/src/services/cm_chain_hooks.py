"""Chain Maker, webhooks entrants : un webhook par automatisation (déclencheur `chain.hook.received`), sa gestion et la
réception `POST /api/cm/hooks/{public_id}`. Contrat : docs/CM_CHAIN_HOOKS.md, « Webhooks entrants ».

Le jeton n'est gardé que haché (sha256) et le secret de signature chiffré ; tous deux ne sont rendus qu'à la création
et à la régénération. Chaque appel d'un webhook connu est noté dans cm_chain_hook_calls (statut, taille, nonce,
exécution, empreinte de l'IP) : jamais le jeton, le secret, la signature ni le corps. Un appel accepté émet
`chain.hook.received` et réserve son exécution dans la même transaction (cm_chain_engine.admit), puis la joue en tâche
de fond dans une session neuve ; le tick saute l'exécution déjà réservée."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any, AsyncIterator, Mapping, Optional
from urllib.parse import urlsplit

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.cm_chain import CmChainHook, CmChainHookCall, CmChainRule
from src.models.cm_events import CmEvent
from src.services import auth_sessions, background, cm_bricks, cm_chain, cm_chain_engine, cm_events, crypto
from src.services.bricks import chain as chain_bricks
from src.services.cm_bricks import Emitted
from src.services.cm_chain_vars import invalid, iso
from src.services.rate_limit import RateLimiter

MODES = ("token", "signed")
BODY_MAX = 64 * 1024
TOLERANCE_S = 300
TEXT_MAX = 500
URL_MAX = 2000
NONCE_MAX = 100
PUBLIC_ID_MAX = 32
CALLS_PAGE = 50
# Le mode jeton (URL qui peut fuiter, sans anti-rejeu) a des plafonds plus bas que le mode signé.
TOKEN_PER_MINUTE, TOKEN_PER_DAY = 10, 500
SIGNED_PER_MINUTE, SIGNED_PER_DAY = 60, 5000
# Appels refusés notés au journal par minute et par webhook : un flot de mauvais appels ne remplit pas la table.
REFUSED_LOGGED_PER_MINUTE = 60
SIGNED_ONLY_KEYS = ("video_url",)
# Au-delà, un entier n'est plus exact une fois relu comme nombre JSON par les étapes.
NUMBER_MAX = 2 ** 53
# Contrainte d'un événement déjà reçu : le nonce de l'appel. L'événement en double est ignoré par cm_events.emit.
REPLAY_CONSTRAINTS = ("uq_cm_chain_hook_calls_hook_nonce",)
DEPTH_HEADER = "x-chapote-chain-depth"
EVENT_ID_HEADER = "x-chapote-event-id"
NOT_FOUND = "Webhook introuvable."
SIGNED_REQUIRED = "Cette automatisation n'accepte que le mode signé."
BODY_INVALID = "Corps invalide : un objet JSON est attendu."


def make_limiters() -> dict[str, tuple[RateLimiter, ...]]:
    return {
        "token": (RateLimiter("chain_hook:token:minute:", TOKEN_PER_MINUTE, 60),
                  RateLimiter("chain_hook:token:day:", TOKEN_PER_DAY, 86400)),
        "signed": (RateLimiter("chain_hook:signed:minute:", SIGNED_PER_MINUTE, 60),
                   RateLimiter("chain_hook:signed:day:", SIGNED_PER_DAY, 86400)),
        "refused": (RateLimiter("chain_hook:refused:", REFUSED_LOGGED_PER_MINUTE, 60),),
    }


LIMITERS = make_limiters()


def hook_not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, {"code": "hook_not_found", "message": NOT_FOUND})


class _Refused(Exception):
    def __init__(self, status_code: int, code: str, message: str, path: Optional[str] = None):
        super().__init__(code)
        self.status_code, self.code, self.message, self.path = status_code, code, message, path

    def http(self) -> HTTPException:
        detail = {"code": self.code, "message": self.message}
        if self.path is not None:
            detail["path"] = self.path
        return HTTPException(self.status_code, detail)


def _not_found() -> _Refused:
    return _Refused(status.HTTP_404_NOT_FOUND, "hook_not_found", NOT_FOUND)


def _unsigned() -> _Refused:
    return _Refused(status.HTTP_401_UNAUTHORIZED, "bad_signature", "Signature, horodatage ou identifiant d'événement "
                                                                   "manquant ou invalide.")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def publishes(definition: Any) -> bool:
    """Vrai si une étape de la définition (sous-étapes comprises) a l'effet `publish` ou lance un projet Clip Maker
    (coût `clip_job` : appels de Claude payants)."""
    catalog = {b.key: b for b in cm_bricks.catalog()}

    def walk(nodes: Any) -> bool:
        for node in nodes if isinstance(nodes, list) else ():
            if not isinstance(node, dict):
                continue
            brick = catalog.get(node.get("key"))
            if brick is not None and (brick.effect == "publish" or "clip_job" in brick.cost.units):
                return True
            if any(walk(node.get(name)) for name in cm_chain.CHILD_LISTS):
                return True
        return False

    return walk((definition or {}).get("steps") if isinstance(definition, dict) else None)


def _trigger(rule: CmChainRule) -> dict:
    trigger = (rule.definition or {}).get("trigger")
    return trigger if isinstance(trigger, dict) else {}


def _mode(mode: Any) -> str:
    if mode not in MODES:
        raise invalid("mode", "Mode inconnu : token ou signed.", "mode")
    return mode


def _signed_required() -> HTTPException:
    return invalid("signed_required", SIGNED_REQUIRED, "mode")


def _new_secrets(hook: CmChainHook) -> dict:
    token, secret = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    hook.token_hash, hook.secret_enc = _hash(token), crypto.encrypt_secret(secret)
    return {"token": token, "secret": secret}


async def _of_rule(db, rule_id: int) -> Optional[CmChainHook]:
    return (await db.execute(select(CmChainHook).where(CmChainHook.rule_id == rule_id))).scalar_one_or_none()


async def _pair(db, tenant, rule_id: int) -> tuple[CmChainRule, CmChainHook]:
    rule = await cm_chain.get_rule(db, tenant, rule_id)
    hook = await _of_rule(db, rule.id)
    if hook is None:
        raise hook_not_found()
    return rule, hook


async def get_hook(db, tenant, rule_id: int) -> CmChainHook:
    return (await _pair(db, tenant, rule_id))[1]


async def create(db, tenant, rule_id: int, mode: Any) -> tuple[CmChainHook, dict]:
    """Webhook neuf de l'automatisation, avec jeton et secret neufs (rendus ici seulement). Un secret est toujours
    tiré, même en mode jeton : passer en mode signé ne demande pas de régénérer."""
    cm_chain.writable(tenant)
    rule = await cm_chain.get_rule(db, tenant, rule_id)
    mode = _mode(mode)
    if _trigger(rule).get("key") != chain_bricks.HOOK_RECEIVED:
        raise invalid("hook_trigger", "Choisissez d'abord le déclencheur « Webhook reçu ».", "trigger")
    if mode == "token" and publishes(rule.definition):
        raise _signed_required()
    exists = HTTPException(status.HTTP_409_CONFLICT, {"code": "hook_exists",
                                                      "message": "Cette automatisation a déjà son webhook."})
    if await _of_rule(db, rule.id) is not None:
        raise exists
    hook = CmChainHook(rule_id=rule.id, public_id=secrets.token_urlsafe(16), mode=mode, enabled=True)
    shown = _new_secrets(hook)
    db.add(hook)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise exists
    return hook, shown


async def rotate(db, tenant, rule_id: int) -> tuple[CmChainHook, dict]:
    """Nouveaux jeton et secret ; l'ancien jeton est refusé dès le commit."""
    cm_chain.writable(tenant)
    hook = await get_hook(db, tenant, rule_id)
    shown = _new_secrets(hook)
    hook.rotated_at = utcnow()
    await db.commit()
    return hook, shown


async def update(db, tenant, rule_id: int, *, enabled: Optional[bool] = None, mode: Any = None) -> CmChainHook:
    cm_chain.writable(tenant)
    rule, hook = await _pair(db, tenant, rule_id)
    if mode is not None:
        mode = _mode(mode)
        if mode == "token" and publishes(rule.definition):
            raise _signed_required()
        hook.mode = mode
    if enabled is not None:
        hook.enabled = bool(enabled)
    await db.commit()
    return hook


async def delete(db, tenant, rule_id: int) -> None:
    cm_chain.writable(tenant)
    await db.delete(await get_hook(db, tenant, rule_id))
    await db.commit()


async def calls(db, tenant, rule_id: int, before: Optional[int] = None) -> list[CmChainHookCall]:
    """Appels reçus, des plus récents aux plus anciens, par pages de CALLS_PAGE ; `before` : id du dernier reçu."""
    hook = await get_hook(db, tenant, rule_id)
    query = select(CmChainHookCall).where(CmChainHookCall.hook_id == hook.id)
    if before is not None:
        query = query.where(CmChainHookCall.id < before)
    return list((await db.execute(query.order_by(CmChainHookCall.id.desc()).limit(CALLS_PAGE))).scalars())


def hook_out(hook: CmChainHook, shown: Optional[dict] = None) -> dict:
    out = {"public_id": hook.public_id, "url": f"{settings.CM_URL.rstrip('/')}/api/cm/hooks/{hook.public_id}",
           "mode": hook.mode, "enabled": hook.enabled, "rotated_at": iso(hook.rotated_at), "last_called_at": iso(hook.last_called_at)}
    return {**out, **shown} if shown else out


def call_out(call: CmChainHookCall) -> dict:
    return {"id": call.id, "at": iso(call.at), "status": call.status, "bytes": call.bytes, "run_id": call.run_id}


@dataclass
class _Call:
    hook_id: int
    ip_hash: str
    bytes: int = 0


def _event_id(headers: Mapping[str, str]) -> Optional[str]:
    raw = headers.get(EVENT_ID_HEADER)
    if raw is None:
        return None
    value = raw.strip()
    if not value or len(value) > NONCE_MAX:
        raise _unsigned()
    return value


def _check_token(hook: CmChainHook, headers: Mapping[str, str], token: Optional[str]) -> None:
    auth = headers.get("authorization") or ""
    given = auth[7:].strip() if auth[:7].lower() == "bearer " else token or ""
    if not given or not hmac.compare_digest(_hash(given), hook.token_hash):
        raise _not_found()


def _check_signature(hook: CmChainHook, headers: Mapping[str, str], body: bytes) -> str:
    """Identifiant d'événement d'un appel signé : `X-Chapote-Signature: sha256=HMAC(secret, ts + "." + corps)`,
    `X-Chapote-Timestamp` à TOLERANCE_S près ; un secret indéchiffrable (ENCRYPTION_KEY perdue) refuse tout."""
    ts = (headers.get("x-chapote-timestamp") or "").strip()
    given = (headers.get("x-chapote-signature") or "").strip()
    nonce = _event_id(headers)
    if not (ts.isascii() and ts.isdigit() and len(ts) <= 12) or abs(time.time() - int(ts)) > TOLERANCE_S or not nonce:
        raise _unsigned()
    secret = crypto.decrypt_secret(hook.secret_enc)
    if not secret:
        raise _unsigned()
    expected = "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise _unsigned()
    return nonce


def _too_large() -> _Refused:
    return _Refused(status.HTTP_413_CONTENT_TOO_LARGE, "body_too_large", "Corps trop gros : 64 Ko au plus.")


def _unprocessable(code: str, message: str, path: Optional[str] = None) -> _Refused:
    return _Refused(status.HTTP_422_UNPROCESSABLE_CONTENT, code, message, path)


async def _read(headers: Mapping[str, str], stream: AsyncIterator[bytes], call: _Call) -> bytes:
    declared = (headers.get("content-length") or "").strip()
    if declared.isascii() and declared.isdigit() and int(declared) > BODY_MAX:
        call.bytes = min(int(declared), BODY_MAX + 1)
        raise _too_large()
    chunks = []
    async for chunk in stream:
        call.bytes += len(chunk)
        if call.bytes > BODY_MAX:
            call.bytes = BODY_MAX + 1
            raise _too_large()
        chunks.append(chunk)
    return b"".join(chunks)


def _values(body: bytes) -> dict:
    if not body.strip():
        return {}
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise _unprocessable("hook_body", BODY_INVALID)
    return data


def _https(value: str) -> bool:
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme == "https" and bool(parts.hostname)


def _number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return abs(value) <= NUMBER_MAX
    return isinstance(value, float) and math.isfinite(value)


def _checked(values: dict, declared: dict[str, str]) -> dict:
    """Valeurs reçues contrôlées contre les variables déclarées par le déclencheur ; 422 au premier écart."""
    for name, value in values.items():
        label = str(name)[:100]
        vtype = declared.get(name)
        if vtype is None:
            raise _unprocessable("unknown_variable", f"Variable non déclarée : {label}.", label)
        if not (_number(value) if vtype == "number" else isinstance(value, str)):
            raise _unprocessable("variable_type", f"Type attendu pour {label} : {vtype}.", label)
        if vtype == "text" and len(value) > TEXT_MAX:
            raise _unprocessable("too_long", f"{label} : {TEXT_MAX} caractères au plus.", label)
        if vtype == "url" and (len(value) > URL_MAX or not _https(value)):
            raise _unprocessable("url_https", f"{label} : adresse https:// attendue.", label)
    return values


def _depth(headers: Mapping[str, str]) -> int:
    raw = (headers.get(DEPTH_HEADER) or "").strip()
    if not (raw.isascii() and raw.isdigit() and len(raw) <= 6):
        return 0
    return min(int(raw), cm_chain_engine.MAX_DEPTH)


def _replayed(error: IntegrityError) -> bool:
    """Vrai si la contrainte violée est celle d'un événement déjà reçu (REPLAY_CONSTRAINTS)."""
    orig = error.orig
    name = getattr(orig, "constraint_name", None) or getattr(getattr(orig, "__cause__", None), "constraint_name", None)
    return name in REPLAY_CONSTRAINTS


async def _accept(db, hook: CmChainHook, call: _Call, headers: Mapping[str, str], token: Optional[str],
                  stream: AsyncIterator[bytes]) -> dict:
    rule = await db.get(CmChainRule, hook.rule_id)
    trigger = _trigger(rule) if rule is not None else {}
    if (not hook.enabled or rule is None or not rule.enabled or rule.status != "active"
            or trigger.get("key") != chain_bricks.HOOK_RECEIVED):
        raise _not_found()
    if hook.mode == "signed":
        body = await _read(headers, stream, call)
        nonce = _check_signature(hook, headers, body)
    else:
        _check_token(hook, headers, token)
        body = await _read(headers, stream, call)
        nonce = _event_id(headers)
    for limiter in LIMITERS.get(hook.mode, LIMITERS["token"]):
        if not await limiter.check(str(hook.id)):
            raise _Refused(status.HTTP_429_TOO_MANY_REQUESTS, "rate_limited", "Trop d'appels : réessayez plus tard.")
    values = _values(body)
    if hook.mode != "signed" and (any(k in values for k in SIGNED_ONLY_KEYS) or publishes(rule.definition)):
        raise _unprocessable("signed_required", SIGNED_REQUIRED)
    received = _checked(values, chain_bricks.hook_vars(trigger.get("params") or {}))
    # Un appel à la fois par webhook jusqu'au commit : le compte de HOURLY_CAP d'admit voit les appels précédents.
    await db.execute(select(CmChainHook.id).where(CmChainHook.id == hook.id).with_for_update(key_share=True))
    now, dedup = utcnow(), f"hook:{hook.id}:{nonce or uuid.uuid4().hex}"
    await cm_events.emit(db, chain_bricks.HOOK_RECEIVED, drawer=(rule.organization_id, rule.owner_user_id),
                         subject=("chain_hook", hook.id),
                         data={"rule_id": rule.id, "hook_id": hook.id, "vars": received, "at": iso(now)}, dedup=dedup)
    logged = CmChainHookCall(hook_id=hook.id, at=now, ip_hash=call.ip_hash, status=202, bytes=call.bytes, nonce=nonce)
    db.add(logged)
    try:
        await db.flush()
    except IntegrityError as error:
        if not _replayed(error):
            raise
        raise _Refused(status.HTTP_409_CONFLICT, "replayed", "Événement déjà reçu.") from None
    events = CmEvent.__table__
    row = (await db.execute(select(events).where(events.c.dedup == dedup))).one()
    run_id, error = await cm_chain_engine.admit(db, rule, row, _depth(headers))
    logged.run_id, hook.last_called_at = run_id, now
    await db.commit()
    if run_id is not None and error is None:
        background.spawn_background(_play(run_id, Emitted.from_row(row)), error_label="Chain : webhook non joué")
    return {"run_id": run_id}


async def _play(run_id: int, event: Emitted) -> None:
    async with AsyncSessionLocal() as db:
        await cm_chain_engine.play(db, run_id, event)


async def receive(db, public_id: str, *, headers: Mapping[str, str], token: Optional[str], body: AsyncIterator[bytes],
                  ip: str) -> dict:
    """Appel d'un webhook : 202 `{run_id}` (None si l'événement ne déclenche rien tout de suite) ; webhook inconnu,
    coupé, automatisation inactive ou mauvais jeton : même 404 ; 401, 409, 413, 422, 429 (docs/CM_CHAIN_HOOKS.md).
    `headers` : en-têtes de la requête (clés en minuscules), `token` : paramètre `?token=` de l'URL, `body` : flux du
    corps."""
    hook = None
    if len(public_id) <= PUBLIC_ID_MAX:
        hook = (await db.execute(select(CmChainHook).where(CmChainHook.public_id == public_id))).scalar_one_or_none()
    if hook is None:
        raise hook_not_found()
    call = _Call(hook.id, auth_sessions.ip_hash(ip))
    try:
        return await _accept(db, hook, call, headers, token, body)
    except _Refused as refused:
        await db.rollback()
        if await LIMITERS["refused"][0].check(str(call.hook_id)):
            db.add(CmChainHookCall(hook_id=call.hook_id, at=utcnow(), ip_hash=call.ip_hash,
                                   status=refused.status_code, bytes=call.bytes))
            await db.commit()
        raise refused.http() from None
