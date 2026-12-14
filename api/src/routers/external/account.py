from typing import Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import (
    require_billing_owner,
    require_bot_access,
    require_oauth_token,
)
from src.core.time import utcnow
from src.models.billing import (
    BillingWordPressLink,
    BillingWordPressLinkOut,
    BotConfigPayload,
)
from src.models.bot import Bot, BotCreate, BotOut
from src.models.user import User
from src.routers.bots_helpers import FIELD_PERMS, _check_bot_perm, _mask_bot_out
from src.services import stripe_service
from src.services.billing_service import (
    DISABLED,
    billable_bots,
    catalog_payload,
    validate_config_modules,
)
from src.services.bot_service import (
    apply_appearance_update,
    billing_status_for_bots,
)
from src.services.entitlement_service import resolve, resolve_many
# DETTE PR-20 (documentée) : délégation à des ENDPOINTS PUBLICS du router billing
# (checkout/abonnement) + leurs schémas de requête, et à l'endpoint public de
# création de bot. À remplacer par des services dédiés au split de billing.py.
from src.routers.billing import (
    SubscriptionCancelPayload,
    SubscriptionUpdatePayload,
    open_checkout,
    subscription_cancel,
    subscription_update,
)
from src.routers.bots import create_personal_bot

router = APIRouter(prefix="/api/account", tags=["account-plugin"])


# --- Payloads --------------------------------------------------------------

class AppearancePayload(BaseModel):
    design_json: dict


class AccountCheckoutPayload(BaseModel):
    config: BotConfigPayload
    grouping: Optional[str] = None
    consent: Optional[bool] = False
    success_url: str
    cancel_url: str


class AccountLinkPayload(BaseModel):
    wordpress_site_url: str
    wordpress_post_id: Optional[int] = None


class AccountSubUpdatePayload(BaseModel):
    config: BotConfigPayload
    consent: Optional[bool] = False
    # P4 : redirections de retour si la modif relance un Checkout (bot pas encore
    # souscrit). Optionnelles ; validées + threadées par billing.subscription_update
    # (anti open-redirect, même hôte que le site WP lié — comme le Checkout plugin).
    success_url: Optional[str] = None
    cancel_url: Optional[str] = None


# --- Helpers (anti open-redirect du checkout) ------------------------------

def _redirect_host(raw: str) -> str:
    parsed = urlparse((raw or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "URL de redirection invalide (http(s) absolu requis)",
        )
    return parsed.netloc.lower()


async def _assert_checkout_urls(
    db: AsyncSession, bot: Bot, success_url: str, cancel_url: str
) -> None:
    s_host = _redirect_host(success_url)
    c_host = _redirect_host(cancel_url)
    if s_host != c_host:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "success_url et cancel_url doivent partager le même hôte",
        )
    link = (await db.execute(
        select(BillingWordPressLink).where(BillingWordPressLink.bot_id == bot.id)
    )).scalar_one_or_none()
    if link is not None:
        # Comparaison sur le NETLOC (host:port) — même critère que _redirect_host —
        # pour que le PORT du site lié soit pris en compte.
        link_host = urlparse(link.wordpress_site_url).netloc
        if link_host and link_host.lower() != s_host:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Les URLs de redirection doivent pointer vers le site WordPress lié",
            )


# --- Compte (identité / catalogue) -----------------------------------------

@router.get("/me")
async def account_me(user: User = Depends(require_oauth_token)):
    """Identité du détenteur du token plugin (couche MINIME) : {email, name}.
    Sert au plugin à afficher le compte connecté côté WordPress. Aucune lecture DB
    (require_oauth_token a déjà chargé le User)."""
    return {"email": user.email, "name": user.name}


@router.get("/catalog")
async def account_catalog(db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_oauth_token)):
    return await catalog_payload(db)


# --- Bots (lecture / création) ---------------------------------------------

@router.get("/bots")
async def list_account_bots(db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_oauth_token)):
    bots = await billable_bots(db, user)
    statuses = await billing_status_for_bots(db, [b.id for b in bots])
    # Résolution GROUPÉE des entitlements (1 select pour toute la liste) au lieu d'un
    # resolve() par bot (N+1). Sémantique identique à resolve() bot par bot.
    ents = await resolve_many(db, bots)
    out = []
    for b in bots:
        ent = ents[b.id]
        billing_status, _trial = statuses.get(b.id, (None, None))
        out.append({
            "id": b.id,
            "name": b.name,
            "public_key": b.public_key,
            "billing_status": billing_status,
            "modules": sorted(ent.modules),
        })
    return out


@router.post("/bots", response_model=BotOut)
async def create_account_bot(body: BotCreate, db: AsyncSession = Depends(get_db),
                             user: User = Depends(require_oauth_token)):
    """Crée un bot PERSO (owner = détenteur du token). RÉUTILISE EXACTEMENT le
    chemin dashboard bots.create_personal_bot (-> _seed_pending_entitlement)."""
    return await create_personal_bot(body, db, user)


@router.get("/bots/{bot_id}")
async def get_account_bot(bot_id: int, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_oauth_token)):
    bot = await db.get(Bot, bot_id)
    if bot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bot introuvable")
    await require_bot_access(bot, user, db)
    ent = await resolve(db, bot)
    statuses = await billing_status_for_bots(db, [bot.id])
    billing_status, _trial = statuses.get(bot.id, (None, None))
    return {
        "id": bot.id,
        "name": bot.name,
        "public_key": bot.public_key,
        "status": ent.status,
        "billing_status": billing_status,
        "modules": sorted(ent.modules),
        "design_json": bot.design_json,
        # tree_json : l'onboarding (loadBotTree) lit l'arbre ici à la reprise,
        # quand le job de génération éphémère n'est plus en mémoire. updated_at :
        # le plugin l'utilise pour détecter une sauvegarde (sync éditeur). Contenu
        # du propre bot du user (déjà exposé par /api/embed/bot), require_bot_access.
        "tree_json": bot.tree_json,
        "updated_at": bot.updated_at,
    }


# --- Apparence (design_json seulement) -------------------------------------

@router.patch("/bots/{bot_id}/appearance", response_model=BotOut)
async def update_account_appearance(
    bot_id: int, body: AppearancePayload,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_oauth_token),
):
    bot = await db.get(Bot, bot_id)
    if bot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bot introuvable")
    membership = await require_bot_access(bot, user, db)
    # Parité dashboard : design_json -> permission `appearance` (FIELD_PERMS).
    _check_bot_perm(user, membership, bot, FIELD_PERMS["design_json"])

    # Même pipeline que le PATCH dashboard, restreint à design_json.
    ent = await resolve(db, bot)
    await apply_appearance_update(bot, body.design_json, db, ent)

    out = _mask_bot_out(BotOut.from_bot(bot), user, membership, bot)
    statuses = await billing_status_for_bots(db, [bot.id])
    out.billing_status, out.trial_end = statuses.get(bot.id, (None, None))
    return out


# --- Facturation (checkout / lien WP / abonnement) -------------------------

@router.post("/bots/{bot_id}/checkout")
async def account_checkout(
    bot_id: int, body: AccountCheckoutPayload,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_oauth_token),
):
    if not stripe_service.billing_enabled():
        return DISABLED
    validate_config_modules(body.config)
    bot = await db.get(Bot, bot_id)
    if bot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bot introuvable")
    await require_billing_owner(bot, user, db)
    # Anti open-redirect : borne les hôtes des URLs de retour AVANT toute session.
    await _assert_checkout_urls(db, bot, body.success_url, body.cancel_url)

    grouping = body.grouping or user.billing_grouping
    result = await open_checkout(
        db, user, bot, grouping, body.config, consent=bool(body.consent),
        success_url=body.success_url, cancel_url=body.cancel_url,
    )
    await db.commit()
    return {"checkout_url": result.get("checkout_url")}


@router.post("/bots/{bot_id}/link", response_model=BillingWordPressLinkOut)
async def link_account_bot(
    bot_id: int, body: AccountLinkPayload,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_oauth_token),
):
    bot = await db.get(Bot, bot_id)
    if bot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bot introuvable")
    await require_billing_owner(bot, user, db)

    parsed = urlparse((body.wordpress_site_url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "wordpress_site_url invalide (http(s) absolu requis)",
        )
    site_url = f"{parsed.scheme}://{parsed.netloc}"

    link = (await db.execute(
        select(BillingWordPressLink).where(BillingWordPressLink.bot_id == bot.id)
    )).scalar_one_or_none()
    if link is None:
        link = BillingWordPressLink(bot_id=bot.id)
        db.add(link)
    link.wordpress_site_url = site_url
    link.wordpress_post_id = body.wordpress_post_id
    link.updated_at = utcnow()
    await db.commit()
    await db.refresh(link)
    return BillingWordPressLinkOut.model_validate(link)


@router.post("/bots/{bot_id}/subscription/update")
async def account_subscription_update(
    bot_id: int, body: AccountSubUpdatePayload,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_oauth_token),
):
    payload = SubscriptionUpdatePayload(
        bot_id=bot_id, config=body.config, consent=bool(body.consent),
        success_url=body.success_url, cancel_url=body.cancel_url)
    return await subscription_update(payload, db, user)


@router.post("/bots/{bot_id}/subscription/cancel")
async def account_subscription_cancel(
    bot_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_oauth_token),
):
    """Annule l'abonnement du bot en fin de période. DÉLÈGUE au chemin dashboard
    billing.subscription_cancel (require_billing_owner inclus ; renvoie
    {status:'cancel_scheduled', current_period_end} | billing OFF {billing:'disabled'})."""
    payload = SubscriptionCancelPayload(bot_id=bot_id)
    return await subscription_cancel(payload, db, user)
