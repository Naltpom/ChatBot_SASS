"""Abonnements App Store de l'app Ghost Hands : transactions et notifications signées par Apple (JWS), vérifiées
hors ligne par la bibliothèque officielle d'Apple contre son certificat racine. Résumé au format de google_play, pour
que les droits se calculent de la même façon."""
from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from datetime import datetime, timezone
from functools import cache
from pathlib import Path
from typing import Optional

from appstoreserverlibrary.models.Environment import Environment
from appstoreserverlibrary.promotional_offer import PromotionalOfferSignatureCreator
from appstoreserverlibrary.signed_data_verifier import SignedDataVerifier, VerificationException

from src.core.config import settings
from src.core.time import utcnow

ROOT_CERT = Path(__file__).with_name("AppleRootCA-G3.cer")
ACTIVE, GRACE, EXPIRED = "SUBSCRIPTION_STATE_ACTIVE", "SUBSCRIPTION_STATE_IN_GRACE_PERIOD", "SUBSCRIPTION_STATE_EXPIRED"
CANCELED, REVOKED = "SUBSCRIPTION_STATE_CANCELED", "SUBSCRIPTION_STATE_REVOKED"


class StoreError(Exception):
    pass


@cache
def _verifier(env: Environment) -> SignedDataVerifier:
    app_id = settings.GHOSTHANDS_IOS_APP_ID if env == Environment.PRODUCTION else None
    return SignedDataVerifier([ROOT_CERT.read_bytes()], False, env, settings.GHOSTHANDS_IOS_BUNDLE, app_id)


def _decode(method: str, signed: str):
    """Production d'abord ; TestFlight, la vérification d'Apple et les comptes de test achètent en Sandbox. Le
    vérificateur de production refuse une donnée de Sandbox par son environnement ou, pour une notification, par
    l'Apple ID de l'app qu'elle ne porte pas."""
    for env in (Environment.PRODUCTION, Environment.SANDBOX):
        try:
            return getattr(_verifier(env), method)(signed)
        except VerificationException as exc:
            error = exc
    raise StoreError(error.status.name) from error


def _time(ms: Optional[int]) -> Optional[datetime]:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).replace(tzinfo=None) if ms else None


def summarize(tx, renewal=None) -> dict:
    """Transaction (et renouvellement s'il est connu) -> {key, state, expires_at, signed_at, product_id, order_id, linked}.
    `key` : identifiant d'origine, le même pour tous les renouvellements et changements de niveau de l'abonnement."""
    expires = _time(tx.expiresDate)
    grace = _time(getattr(renewal, "gracePeriodExpiresDate", None))
    if tx.revocationDate:
        state = REVOKED
    elif expires and expires > utcnow():
        state = CANCELED if renewal is not None and renewal.autoRenewStatus == 0 else ACTIVE
    elif grace and grace > utcnow():
        state, expires = GRACE, grace
    else:
        state = EXPIRED
    return {"key": f"apple:{tx.originalTransactionId}", "state": state, "expires_at": expires,
            "signed_at": _time(tx.signedDate),
            "product_id": tx.productId, "order_id": tx.transactionId, "acknowledged": True, "linked": None,
            "offer_id": getattr(tx, "offerIdentifier", None), "yearly": (tx.productId or "").endswith(".yearly"),
            "account_token": str(tx.appAccountToken).lower() if getattr(tx, "appAccountToken", None) else None}


def account_token(user_id: int) -> str:
    """UUID du compte passé à StoreKit (`appAccountToken`) à l'achat : Apple le signe dans la transaction, qui ne
    peut alors servir qu'à ce compte. Dérivé d'un secret, il ne révèle pas l'identifiant du compte."""
    digest = hmac.new(settings.JWT_SECRET_KEY.encode(), f"ghosthands-apple:{user_id}".encode(), hashlib.sha256).digest()
    return str(uuid.UUID(bytes=digest[:16], version=4))


def transaction(signed_transaction: str) -> dict:
    return summarize(_decode("verify_and_decode_signed_transaction", signed_transaction))


def notification(signed_payload: str) -> Optional[dict]:
    """Notification App Store Server (v2) -> résumé de l'abonnement concerné, ou None si elle n'en porte pas."""
    payload = _decode("verify_and_decode_notification", signed_payload)
    data = payload.data
    if data is None or not data.signedTransactionInfo or data.bundleId != settings.GHOSTHANDS_IOS_BUNDLE:
        return None
    tx = _decode("verify_and_decode_signed_transaction", data.signedTransactionInfo)
    renewal = _decode("verify_and_decode_renewal_info", data.signedRenewalInfo) if data.signedRenewalInfo else None
    return summarize(tx, renewal)


def offers_configured() -> bool:
    return bool(settings.GHOSTHANDS_IOS_OFFER_KEY_ID and settings.GHOSTHANDS_IOS_OFFER_PRIVATE_KEY)


def offer_signature(product_id: str, offer_id: str, user_id: Optional[int]) -> dict:
    """Signature d'une offre promotionnelle pour un achat (StoreKit la vérifie avec la clé enregistrée chez Apple). Le
    nom d'utilisateur signé est l'`appAccountToken` du compte que l'app passe au même achat, vide sans `user_id`."""
    raw = settings.GHOSTHANDS_IOS_OFFER_PRIVATE_KEY.strip()
    key = raw.encode() if raw.startswith("-----") else Path(raw).read_bytes()
    nonce, timestamp = uuid.uuid4(), int(time.time() * 1000)
    signer = PromotionalOfferSignatureCreator(key, settings.GHOSTHANDS_IOS_OFFER_KEY_ID, settings.GHOSTHANDS_IOS_BUNDLE)
    return {"identifier": offer_id, "keyIdentifier": settings.GHOSTHANDS_IOS_OFFER_KEY_ID, "nonce": str(nonce),
            "timestamp": timestamp, "signature": signer.create_signature(product_id, offer_id, account_token(user_id) if user_id else "", nonce, timestamp)}
