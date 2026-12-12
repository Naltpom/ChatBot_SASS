"""cm.chapote.fr — connexion d'une chaîne Twitch (lecture des clips et des streams par Clip Maker, aucune publication).

Accès : connecter une chaîne demande le réseau Twitch (fonctionnalité `platform_twitch`, fermée pour tous tant qu'on ne
l'ouvre pas à la main, services/cm_platform_access.py), sinon 403 `platform_off`. Lister et déconnecter ses chaînes
reste permis sans lui : une chaîne connectée reste visible ; sans lui et sans chaîne, la liste répond 403
`platform_off`. Chacun ne voit et ne déconnecte que ses chaînes (celle
d'un autre : 404 comme un id inexistant). Les chaînes figurent aussi dans GET /api/cm/accounts?twitch=1.

- `POST   /api/cm/twitch/oauth/start`         → `{authorize_url}` (id.twitch.tv, state signé 10 min, usage unique)
- `POST   /api/cm/twitch/oauth/exchange`      `{code, state}` → `{account, created}` (page /twitch/callback de cm)
- `GET    /api/cm/twitch/accounts`            → `{enabled, accounts: [...]}`
- `DELETE /api/cm/twitch/accounts/{id}`       → `{ok: true}` (jeton révoqué chez Twitch, chaîne supprimée)

Erreurs `{code, message}` dans `detail` : 403 `platform_off` (+ `platform`), 503 `twitch_disabled`, 429
`twitch_too_many` (trop de départs), 400 `twitch_bad_state`, `twitch_code_invalid`, `twitch_scope_missing`, 404
`twitch_not_found`, 409 `twitch_reconnect`, 429 `twitch_rate_limited`, 502 `twitch_unavailable`. Ni jeton, ni code,
ni state n'est journalisé ou renvoyé.
"""
import logging
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import _encode
from src.models.user import User
from src.services import cm_features, cm_launch, cm_platform_access
from src.services import twitch_service as tw
from src.services.rate_limit import RateLimiter, SingleUseTokens
from src.services.cm_deps import get_cm_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/cm/twitch", tags=["cm-twitch"], dependencies=[Depends(cm_launch.gate)])

STATE_SCOPE = "twitch_oauth"
STATE_TTL_SECONDS = 600
state_store = SingleUseTokens("rl:twitchstate:", STATE_TTL_SECONDS)
oauth_limiter = RateLimiter("rl:twitchoauth:", 20, 3600)

MESSAGES = {
    "twitch_disabled": "La connexion Twitch n'est pas encore disponible.",
    "twitch_too_many": "Trop de tentatives de connexion Twitch : réessayez dans une heure.",
    "twitch_bad_state": "Lien de connexion Twitch invalide ou expiré : relancez « Connecter Twitch ».",
    "twitch_code_invalid": "Twitch a refusé l'autorisation : relancez « Connecter Twitch ».",
    "twitch_scope_missing": "Twitch n'a pas donné l'accès aux clips de la chaîne : reconnectez-la en acceptant "
                            "toutes les autorisations.",
    "twitch_not_found": "Chaîne Twitch introuvable.",
    "twitch_reconnect": "L'autorisation Twitch a expiré ou a été retirée : reconnectez la chaîne.",
    "twitch_rate_limited": "Trop de requêtes vers Twitch. Réessayez dans quelques minutes.",
    "twitch_unavailable": "Twitch ne répond pas pour le moment. Réessayez dans quelques minutes.",
}


def refused(status: int, code: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": MESSAGES[code]})


def twitch_http(e: Exception) -> HTTPException:
    """Erreur du client Twitch -> réponse de cm ; jamais de 401 (le site y lirait une session expirée)."""
    if isinstance(e, tw.ReconnectRequired):
        return refused(409, "twitch_reconnect")
    code = getattr(e, "code", "")
    if code == "rate_limited":
        return refused(429, "twitch_rate_limited")
    if code == "scope_missing":
        return refused(400, "twitch_scope_missing")
    if code in ("refused", "unauthorized"):
        return refused(400, "twitch_code_invalid")
    return refused(502, "twitch_unavailable")


def _require_enabled() -> None:
    if not tw.is_enabled():
        raise refused(503, "twitch_disabled")


async def twitch_user(user: User = Depends(get_cm_user), db: AsyncSession = Depends(get_db)) -> User:
    await cm_platform_access.require(db, user, cm_features.TWITCH)
    return user


class ExchangeIn(BaseModel):
    code: str = Field(min_length=1, max_length=512)
    state: str = Field(min_length=1, max_length=2048)


@router.post("/oauth/start")
async def oauth_start(p: User = Depends(twitch_user)):
    _require_enabled()
    if not await oauth_limiter.check(str(p.id)):
        raise refused(429, "twitch_too_many")
    state = _encode({"sub": str(p.id), "scope": STATE_SCOPE, "jti": uuid.uuid4().hex},
                    timedelta(seconds=STATE_TTL_SECONDS))
    return {"authorize_url": tw.authorize_url(state)}


async def _check_state(state: str, user_id: int) -> None:
    """Signé, pas expiré, bon usage, lancé par la même personne, puis consommé une seule fois. Un state d'une autre
    personne est refusé sans être consommé."""
    try:
        claims = jwt.decode(state, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError as e:
        logger.info("twitch : state refusé pour la personne %s (%s)", user_id, type(e).__name__)
        raise refused(400, "twitch_bad_state") from None
    if claims.get("scope") != STATE_SCOPE or claims.get("sub") != str(user_id) or not claims.get("jti"):
        logger.info("twitch : state refusé pour la personne %s (autre usage ou autre personne)", user_id)
        raise refused(400, "twitch_bad_state")
    if not await state_store.claim(claims["jti"]):
        logger.info("twitch : state déjà utilisé (personne %s)", user_id)
        raise refused(400, "twitch_bad_state")


@router.post("/oauth/exchange")
async def oauth_exchange(body: ExchangeIn, p: User = Depends(twitch_user), db: AsyncSession = Depends(get_db)):
    _require_enabled()
    await _check_state(body.state, p.id)
    try:
        acc, created = await tw.connect(db, p.id, body.code)
    except (tw.TwitchError, tw.ReconnectRequired) as e:
        logger.info("twitch : connexion refusée pour la personne %s (%s)", p.id, getattr(e, "code", "reconnect"))
        raise twitch_http(e) from None
    return {"account": tw.account_out(acc), "created": created}


@router.get("/accounts")
async def list_accounts(p: User = Depends(get_cm_user), db: AsyncSession = Depends(get_db)):
    """Sans le réseau Twitch ni chaîne connectée : 403 `platform_off` (la rubrique se cache)."""
    accounts = await tw.list_accounts(db, p.id)
    if not accounts:
        await cm_platform_access.require(db, p, cm_features.TWITCH)
    return {"enabled": tw.is_enabled(), "accounts": [tw.account_out(a) for a in accounts]}


@router.delete("/accounts/{account_id}")
async def delete_account(account_id: int, p: User = Depends(get_cm_user), db: AsyncSession = Depends(get_db)):
    acc = await tw.get_account(db, p.id, account_id)
    if acc is None:
        raise refused(404, "twitch_not_found")
    await tw.disconnect(db, acc)
    return {"ok": True}
