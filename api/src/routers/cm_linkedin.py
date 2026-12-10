"""cm.chapote.fr — connexion d'un profil LinkedIn (publication sur le profil de la personne connectée).

Mêmes règles que les autres plateformes (services/cm_oauth.py) : réseau ouvert pour la personne (403 `platform_off`),
state signé à usage unique, un profil n'est connecté que dans UN espace, ligne déconnectée réactivée à la reconnexion
(historique, groupes et publications à venir repris), propriétaire = la personne qui a connecté.

- `POST   /api/cm/linkedin/oauth/start`      `{org_id?, group_id?}` → `{authorize_url}` (www.linkedin.com)
- `POST   /api/cm/linkedin/oauth/exchange`   `{code, state}` (page /linkedin/callback de cm) → `{account, org_id}` :
  code → jetons (accès de 60 jours, refresh token si LinkedIn l'accorde, chiffrés) → profil OpenID ; auteur
  `urn:li:person:<sub>`. L'e-mail du profil n'est jamais gardé.
- `DELETE /api/cm/linkedin/accounts/{id}`    → `{ok, warning}` : jetons effacés, profil gardé « déconnecté ».

Erreurs : 503 sans LINKEDIN_CLIENT_ID / LINKEDIN_CLIENT_SECRET, 429 trop de départs ou LinkedIn saturé, 400 state
invalide ou autorisation refusée par LinkedIn, 502 LinkedIn injoignable ou réponse incomplète ; jamais 401 (le site y
lirait une session expirée). Ni jeton, ni code, ni state n'est journalisé ou renvoyé.
"""
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import get_current_user
from src.models.cm import LINKEDIN_AUTHOR_PERSON
from src.models.user import User
from src.routers.cm import _capture_account_scope
from src.services import cm_debug
from src.services import cm_journeys
from src.services import cm_oauth
from src.services import cm_service as cm
from src.services import linkedin_service as li
from src.services import platforms
from src.services.cm_launch import gate as cm_launch_gate
from src.services.rate_limit import RateLimiter, SingleUseTokens

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/cm/linkedin", tags=["cm-linkedin"],
                   dependencies=[Depends(cm_launch_gate), Depends(_capture_account_scope)])

STATE_TTL_SECONDS = 600
state_store = SingleUseTokens("rl:linkedinstate:", STATE_TTL_SECONDS)
oauth_limiter = RateLimiter("rl:linkedinoauth:", 20, 3600)


def _adapter():
    return platforms.get("linkedin")


class StartIn(BaseModel):
    org_id: Optional[int] = None
    group_id: Optional[int] = None


class ExchangeIn(BaseModel):
    code: str = Field(min_length=1, max_length=4096)
    state: str = Field(min_length=1, max_length=2048)


def linkedin_http(e: li.LinkedInError) -> HTTPException:
    if e.code == "rate_limited":
        return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, e.describe())
    if e.code in ("refused", "invalid_token", "scope_missing", "bad_request"):
        return HTTPException(status.HTTP_400_BAD_REQUEST, e.describe())
    return HTTPException(status.HTTP_502_BAD_GATEWAY, e.describe())


@router.post("/oauth/start")
async def linkedin_start(body: StartIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    adapter = _adapter()
    cm_oauth.require_enabled(adapter)
    state = await cm_oauth.start(adapter, db, user, body, limiter=oauth_limiter, limiter_key=f"linkedin:{user.id}",
                                 ttl=STATE_TTL_SECONDS, debug=True)
    return {"authorize_url": li.authorize_url(state)}


@router.post("/oauth/exchange")
async def linkedin_exchange(body: ExchangeIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_current_user)):
    adapter = _adapter()
    cm_oauth.require_enabled(adapter)
    claims: dict = {}
    try:
        return await _exchange(adapter, body, db, user, claims)
    except HTTPException as e:
        await cm_debug.record("linkedin.exchange.failed", user_id=user.id, http=e.status_code, why=claims.get("_why"),
                              state=cm_debug.state_info(claims))
        raise


async def _exchange(adapter, body: ExchangeIn, db: AsyncSession, user: User, claims: dict) -> dict:
    tenant, grp = await cm_oauth.verify_state(adapter, body, db, user, claims, store=state_store,
                                              used_why="lien déjà utilisé")
    try:
        tok = await li.exchange_code(body.code)
        me = await li.userinfo(tok["access_token"])
    except li.LinkedInError as e:
        logger.info("LinkedIn : connexion refusée (%s)", e.code)
        claims["_why"] = f"LinkedIn a refusé : {e.code}"
        raise linkedin_http(e)
    urn = li.person_urn(me["sub"])
    acc, tenant, grp, is_new, restored = await cm_oauth.attach_account(db, adapter, tenant, user, grp, urn)
    acc.author_type = LINKEDIN_AUTHOR_PERSON
    acc.author_urn = urn
    acc.member_sub = me["sub"]
    acc.name = me.get("name") or acc.name or adapter.label
    acc.profile_picture_url = me.get("picture") or acc.profile_picture_url
    acc.scopes = ",".join(li.granted_scopes(tok)) or ",".join(li.SCOPES)
    li.apply_tokens(acc, tok)
    await cm_oauth.finish_connect(db, adapter, acc, grp, restored)
    await db.commit()
    await cm_debug.record("linkedin.exchange.ok", user_id=user.id, account_id=acc.id, org=acc.organization_id,
                          owner=acc.owner_user_id, restored=restored, new=is_new)
    await cm_journeys.milestone(db, user, cm_journeys.ACCOUNT_CONNECTED)
    return {"account": cm.account_view("linkedin", acc), "org_id": tenant.space_id}


@router.delete("/accounts/{account_id}")
async def remove_linkedin(account_id: int, org_id: Optional[int] = Query(None), db: AsyncSession = Depends(get_db),
                          user: User = Depends(get_current_user)):
    adapter = _adapter()
    acc = await cm_oauth.disconnect(db, adapter, account_id, org_id, user)
    return {"ok": True, "warning": adapter.disconnect_warning(acc)}
