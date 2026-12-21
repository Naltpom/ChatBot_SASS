"""Abonnements Google Play de l'app Ghost Hands : lecture et acquittement par l'API Android Publisher, avec le compte
de service de settings.GOOGLE_PLAY_SERVICE_ACCOUNT_JSON."""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import httpx
import jwt

from src.core.config import settings
from src.core.time import utcnow

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"
SCOPE = "https://www.googleapis.com/auth/androidpublisher"
# CANCELED : résilié mais payé jusqu'à l'échéance.
ENTITLED_STATES = ("SUBSCRIPTION_STATE_ACTIVE", "SUBSCRIPTION_STATE_IN_GRACE_PERIOD", "SUBSCRIPTION_STATE_CANCELED")
MOCK_PREFIX = "mock-"

_token: dict[str, dict] = {}


class PlayError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def configured() -> bool:
    return bool(settings.GOOGLE_PLAY_SERVICE_ACCOUNT_JSON) or settings.MOCK_BILLING


def _service_account() -> dict:
    raw = (settings.GOOGLE_PLAY_SERVICE_ACCOUNT_JSON or "").strip()
    if not raw:
        raise PlayError(503, "Google Play n'est pas configuré")
    if not raw.startswith("{"):
        raw = Path(raw).read_text(encoding="utf-8")
    return json.loads(raw)


async def token_for(client: httpx.AsyncClient, scope: str) -> str:
    """Jeton d'accès du compte de service pour `scope`, gardé jusqu'à une minute avant son expiration."""
    cached = _token.get(scope)
    if cached and cached["exp"] > time.time() + 60:
        return cached["value"]
    sa = _service_account()
    now = int(time.time())
    assertion = jwt.encode({"iss": sa["client_email"], "scope": scope, "aud": TOKEN_URL, "iat": now, "exp": now + 3600},
                           sa["private_key"], algorithm="RS256")
    r = await client.post(TOKEN_URL, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                           "assertion": assertion})
    if r.status_code != 200:
        raise PlayError(502, "Connexion à Google refusée")
    data = r.json()
    _token[scope] = {"value": data["access_token"], "exp": now + int(data.get("expires_in", 3600))}
    return data["access_token"]


async def _access_token(client: httpx.AsyncClient) -> str:
    return await token_for(client, SCOPE)


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def summarize(data: dict) -> dict:
    """Réponse de purchases.subscriptionsv2.get -> {state, expires_at, product_id, order_id, acknowledged, linked}."""
    items = data.get("lineItems") or []
    expiries = [e for e in (_parse_time(i.get("expiryTime")) for i in items) if e]
    offer = (items[0].get("offerDetails") or {}) if items else {}
    return {
        "state": data.get("subscriptionState") or "SUBSCRIPTION_STATE_UNSPECIFIED",
        "expires_at": max(expiries) if expiries else None,
        "product_id": items[0].get("productId") if items else None,
        "offer_id": offer.get("offerId"),
        "yearly": offer.get("basePlanId") == "yearly",
        "order_id": data.get("latestOrderId"),
        "acknowledged": data.get("acknowledgementState") == "ACKNOWLEDGEMENT_STATE_ACKNOWLEDGED",
        "linked": data.get("linkedPurchaseToken"),
    }


def entitled(state: str, expires_at: Optional[datetime]) -> bool:
    return state in ENTITLED_STATES and expires_at is not None and expires_at > utcnow()


def _mock(purchase_token: str) -> dict:
    return {"state": "SUBSCRIPTION_STATE_ACTIVE", "expires_at": utcnow() + timedelta(days=30), "product_id": "pro_monthly",
            "order_id": "GPA.mock", "acknowledged": True, "linked": None, "offer_id": None, "yearly": False}


async def get_subscription(purchase_token: str) -> dict:
    if settings.MOCK_BILLING and purchase_token.startswith(MOCK_PREFIX):
        return _mock(purchase_token)
    url = f"{API}/{settings.GHOSTHANDS_ANDROID_PACKAGE}/purchases/subscriptionsv2/tokens/{quote(purchase_token, safe='')}"
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(url, headers={"Authorization": f"Bearer {await _access_token(client)}"})
    if r.status_code in (400, 404, 410):
        raise PlayError(400, "Achat inconnu de Google Play")
    if r.status_code != 200:
        raise PlayError(502, "Google Play ne répond pas")
    return summarize(r.json())


async def acknowledge(product_id: str, purchase_token: str) -> None:
    """Sans acquittement sous 3 jours, Google rembourse et annule l'abonnement."""
    if settings.MOCK_BILLING and purchase_token.startswith(MOCK_PREFIX):
        return
    url = (f"{API}/{settings.GHOSTHANDS_ANDROID_PACKAGE}/purchases/subscriptions/{quote(product_id, safe='')}"
           f"/tokens/{quote(purchase_token, safe='')}:acknowledge")
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(url, headers={"Authorization": f"Bearer {await _access_token(client)}"}, json={})
    if r.status_code not in (200, 204):
        raise PlayError(502, "Acquittement refusé par Google Play")
