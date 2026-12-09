"""Outils communs aux API Graph de Meta pour Threads et les Pages Facebook (services/threads_service.py,
services/facebook_service.py) : appels HTTP, erreurs, signed_request, signature des webhooks.

Instagram garde son propre client (services/instagram_service.py), plus ancien, aux messages propres.

Contrats Meta :
- Erreurs : {"error": {message, type, code, error_subcode, error_user_msg, is_transient, fbtrace_id}} ;
  190 = jeton invalide (à reconnecter) ; 4, 17, 32, 613, 80001… = trop de requêtes ; 10 / 200-299 = permission
  manquante ; 1, 2 = erreur passagère du service.
- Désautorisation / suppression des données : `signed_request` = « signature.payload » en base64url, signature
  HMAC-SHA256 du payload avec la clé secrète de l'app (app Threads pour Threads, app Meta pour Facebook).
- Webhooks : en-tête X-Hub-Signature-256 = « sha256=<hmac du corps avec la clé secrète de l'app> ».

Aucun jeton n'est jamais loggé.
"""
import base64
import hashlib
import hmac
import json
import time
from typing import Optional

import httpx

TRANSIENT_CODES = (1, 2, 4, 17, 32, 341, 368, 613, 80001, 80002, 80005, 80006)
RATE_CODES = (4, 17, 32, 613, 80001, 80002, 80005, 80006)
# Threads : « The user has not accepted the invite to test the app » (app en phase de test).
NOT_TESTER_CODE = 1349245

# Remplacé dans les tests (httpx.MockTransport).
_transport: Optional[httpx.AsyncBaseTransport] = None


class MetaError(Exception):
    """Erreur d'une API Meta. `code` : nom court (invalid_token, rate_limited, scope_missing, no_access, not_tester,
    network, invalid_response, meta_<code>, http_<statut>)."""

    def __init__(self, code: str, message: str = "", http_status: int = 0, subcode: Optional[int] = None,
                 transient: bool = False, fbtrace_id: Optional[str] = None, raw_code: Optional[int] = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.http_status = http_status
        self.subcode = subcode
        self.transient = transient
        self.fbtrace_id = fbtrace_id
        self.raw_code = raw_code

    def log_ref(self) -> str:
        return f"{self.code}, fbtrace_id={self.fbtrace_id}" if self.fbtrace_id else self.code


def client(**kw) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=kw.pop("timeout", 30), transport=_transport, **kw)


def _json(resp: httpx.Response, err_cls) -> dict:
    if not resp.content.strip():
        return {}
    try:
        body = resp.json()
    except ValueError:
        raise err_cls("invalid_response", f"Réponse non JSON (HTTP {resp.status_code})", resp.status_code)
    if isinstance(body, bool):          # DELETE / POST simples : « true »
        return {"success": body}
    return body if isinstance(body, dict) else {"data": body}


def parse_error(resp: httpx.Response, body: dict, err_cls) -> MetaError:
    err = body.get("error")
    if isinstance(err, dict):
        code = err.get("code")
        sub = err.get("error_subcode")
        msg = err.get("error_user_msg") or err.get("message") or ""
        if code == 190 or (err.get("type") == "OAuthException" and resp.status_code == 401) or code == 102:
            name = "invalid_token"
        elif code in RATE_CODES:
            name = "rate_limited"
        elif code == 10 or (isinstance(code, int) and 200 <= code <= 299):
            name = "scope_missing"
        elif code == 100 and str(err.get("message") or "").lower().startswith("unsupported"):
            name = "no_access"
        elif NOT_TESTER_CODE in (code, sub):
            name = "not_tester"
        else:
            name = f"meta_{code}" if code else f"http_{resp.status_code}"
        transient = name != "invalid_token" and (
            bool(err.get("is_transient")) or code in TRANSIENT_CODES or resp.status_code >= 500)
        return err_cls(name, msg, resp.status_code, sub, transient=transient, fbtrace_id=err.get("fbtrace_id"),
                       raw_code=code if isinstance(code, int) else None)
    if isinstance(err, str):
        return err_cls("oauth_error", body.get("error_description") or body.get("error_message") or err, resp.status_code)
    if body.get("error_type"):   # OAuth Threads : {"error_type": "OAuthException", "code": 400, "error_message": "..."}
        name = "not_tester" if body.get("code") == NOT_TESTER_CODE else "oauth_error"
        return err_cls(name, body.get("error_message") or "", resp.status_code)
    return err_cls(f"http_{resp.status_code}", "", resp.status_code, transient=resp.status_code >= 500)


async def request(method: str, url: str, err_cls, *, token: Optional[str] = None, params: Optional[dict] = None,
                  data: Optional[dict] = None, headers: Optional[dict] = None, timeout: float = 30) -> dict:
    h = {"Authorization": f"Bearer {token}"} if token else {}
    h.update(headers or {})
    try:
        async with client(timeout=timeout) as c:
            resp = await c.request(method, url, params=params, data=data, headers=h)
    except httpx.TransportError as e:      # réseau coupé, délai dépassé : à réessayer
        raise err_cls("network", type(e).__name__, 0, transient=True)
    body = _json(resp, err_cls)
    if resp.status_code >= 400 or (body.get("error") and isinstance(body.get("error"), (dict, str))) \
            or body.get("error_type"):
        raise parse_error(resp, body, err_cls)
    return body


def _b64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# Tolérance d'horloge pour issued_at / expires.
CLOCK_SKEW = 300


def parse_signed_request(signed: str, secret: Optional[str], now: Optional[float] = None) -> Optional[dict]:
    """Payload d'un signed_request Meta si la signature est bonne et qu'il n'est pas expiré, sinon None.

    Format (doc Meta, data-deletion-callback) : « signature.payload », base64url ; signature = HMAC-SHA256 du payload
    ENCODÉ, clé = clé secrète de l'app ; payload {algorithm: "HMAC-SHA256", issued_at, expires?, user_id}.
    Refusés : signature fausse, algorithme autre que HMAC-SHA256, `expires` dépassé, `issued_at` dans le futur."""
    if not secret or not signed or "." not in signed:
        return None
    sig, payload = signed.split(".", 1)
    try:
        expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64(sig), expected):
            return None
        data = json.loads(_b64(payload))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if str(data.get("algorithm") or "HMAC-SHA256").upper() != "HMAC-SHA256":
        return None
    now = time.time() if now is None else now
    try:
        expires = float(data["expires"]) if data.get("expires") not in (None, "", 0) else None
        issued = float(data["issued_at"]) if data.get("issued_at") not in (None, "") else None
    except (TypeError, ValueError):
        return None
    if expires is not None and expires + CLOCK_SKEW < now:
        return None
    if issued is not None and issued - CLOCK_SKEW > now:
        return None
    return data


def signature_ok(body: bytes, header: Optional[str], secret: Optional[str]) -> bool:
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header[7:].strip().lower(), expected)


def split_scopes(value) -> list[str]:
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    return [x.strip() for x in str(value or "").replace(" ", ",").split(",") if x.strip()]
