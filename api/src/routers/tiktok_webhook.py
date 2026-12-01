"""Webhooks TikTok (chapote.fr) : TikTok prévient l'app d'un évènement au lieu d'attendre le prochain relevé.

POST /api/tiktok/webhook : PUBLIC (appelé par TikTok), hors de la garde du lancement de cm. URL à déclarer dans le
portail TikTok (app > Webhooks) : https://chapote.fr/api/tiktok/webhook.

- Signature (https://developers.tiktok.com/docs/en/webhooks-verification) : en-tête `TikTok-Signature: t=<ts>,s=<hex>`,
  HMAC-SHA256 de « {t}.{corps brut} » avec le client_secret de l'app qui envoie (production ou Sandbox, d'après
  `client_key`). Signature fausse ou absente : 401, rien n'est traité.
- Réponse 200 tout de suite ; le traitement part en tâche de fond. Livraison « au moins une fois » (rejeux jusqu'à
  72 h) : chaque traitement est idempotent et ne croit pas le contenu sur parole, il redemande l'état à TikTok.
  - post.publish.* (complete, failed, inbox_delivered, publicly_available, no_longer_publicaly_available) : statut
    de la publication relu tout de suite (status/fetch), ce qui met aussi à jour la cible cm qui en dépend ;
  - authorization.removed : rafraîchissement forcé du jeton ; si TikTok le refuse, le compte passe « à reconnecter »
    et ses jetons sont effacés (même chemin qu'un refresh refusé). Un vieil évènement rejoué n'a donc aucun effet sur
    un compte reconnecté depuis.
  - autres évènements : ignorés.
"""
import hashlib
import hmac
import json
import logging
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.models.tiktok import TikTokAccount, TikTokPost
from src.services import tiktok_jobs
from src.services import tiktok_service as tt
from src.services.background import spawn_background

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/tiktok", tags=["tiktok"])

# Rejeux possibles pendant 72 h (doc TikTok) : au-delà, l'évènement est refusé.
MAX_AGE_SECONDS = 73 * 3600
POST_EVENTS = {"post.publish.complete", "post.publish.failed", "post.publish.inbox_delivered",
               "post.publish.publicly_available", "post.publish.no_longer_publicaly_available"}

# Fabrique de sessions (remplacée dans les tests).
_session_factory = AsyncSessionLocal


def _secret_for(client_key: str) -> Optional[str]:
    if settings.TIKTOK_CLIENT_KEY and client_key == settings.TIKTOK_CLIENT_KEY:
        return settings.TIKTOK_CLIENT_SECRET
    if settings.TIKTOK_SANDBOX_CLIENT_KEY and client_key == settings.TIKTOK_SANDBOX_CLIENT_KEY:
        return settings.TIKTOK_SANDBOX_CLIENT_SECRET
    return None


def verify_signature(header: str, body: bytes, secret: str, now: Optional[float] = None) -> bool:
    parts = dict(p.split("=", 1) for p in (header or "").split(",") if "=" in p)
    ts, sig = parts.get("t", ""), parts.get("s", "")
    if not ts.isdigit() or not sig or not secret:
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return False
    return abs((now or time.time()) - int(ts)) <= MAX_AGE_SECONDS


async def handle_event(event: str, open_id: str, content: dict) -> None:
    async with _session_factory() as db:
        if event in POST_EVENTS:
            publish_id = str(content.get("publish_id") or "")
            if not publish_id:
                return
            post = (await db.execute(select(TikTokPost).where(TikTokPost.publish_id == publish_id))).scalar_one_or_none()
            if post is not None:
                # Statut relu chez TikTok (le contenu du webhook n'est qu'un signal) ; sans effet sur un statut final.
                await tiktok_jobs.poll_post(db, post)
        elif event == "authorization.removed":
            accounts = (await db.execute(select(TikTokAccount).where(
                TikTokAccount.open_id == open_id, TikTokAccount.revoked_at.is_(None)))).scalars().all()
            for acc in accounts:
                if not acc.refresh_token_enc:
                    continue
                try:
                    await tt.valid_access_token(db, acc, force_refresh=True)   # refusé => « à reconnecter »
                except tt.ReconnectRequired:
                    logger.info("TikTok : accès retiré pour le compte %s (webhook)", acc.id)
                except tt.TikTokError as e:
                    logger.warning("TikTok : vérification après authorization.removed en échec (%s)", e.code)


@router.post("/webhook")
async def tiktok_webhook(request: Request):
    body = await request.body()
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        raise HTTPException(400, "Corps invalide.")
    if not isinstance(data, dict):
        raise HTTPException(400, "Corps invalide.")
    secret = _secret_for(str(data.get("client_key") or ""))
    if not secret or not verify_signature(request.headers.get("TikTok-Signature", ""), body, secret):
        raise HTTPException(401, "Signature invalide.")
    event = str(data.get("event") or "")
    raw = data.get("content") or "{}"
    try:
        content = json.loads(raw) if isinstance(raw, str) else (raw if isinstance(raw, dict) else {})
    except ValueError:
        content = {}
    if event in POST_EVENTS or event == "authorization.removed":
        spawn_background(handle_event(event, str(data.get("user_openid") or ""), content),
                         error_label=f"TikTok : webhook {event} en échec")
    return {"ok": True}
