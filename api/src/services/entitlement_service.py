import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import CODE_TO_MODULE, MODULE_AI, MODULE_KEYS
from src.core.time import utcnow
from src.models.billing import (
    BillingProduct,
    BillingSubscription,
    BillingWebhookEvent,
    BotEntitlement,
    BotStatusHistory,
)
from src.services.stripe_service import billing_enabled, metering_enabled

logger = logging.getLogger("billing")


@dataclass
class Entitlement:
    bot_id: int
    modules: set[str] = field(default_factory=set)
    ai_monthly_quota: int | None = None   # None = illimité
    overage_mode: str = "block"           # block | meter
    overage_cap: int | None = None        # plafond dépassement IA (None = défaut 1000)
    status: str = "active"                # active | trialing | past_due | canceled | inactive
    byok: bool = False
    trial_end: datetime | None = None     # fin d'essai (NULL hors essai)
    trial_expired: bool = False           # essai dépassé (gate, comme inactive)


# Sentinelle « tout débloqué » (RÈGLE 1/2). bot_id=0 = non lié à un bot précis ;
# toujours copiée via `_unlocked_for(bot_id)` pour porter le bon id sans muter
# l'instance partagée.
ALL_UNLOCKED = Entitlement(
    bot_id=0,
    modules=set(MODULE_KEYS),
    ai_monthly_quota=None,   # illimité
    overage_mode="block",
    status="active",
    byok=False,
)
# Exposé aussi comme attribut de classe pour coller à la spec (`Entitlement.ALL_UNLOCKED`).
Entitlement.ALL_UNLOCKED = ALL_UNLOCKED  # type: ignore[attr-defined]


def _unlocked_for(bot_id: int) -> Entitlement:
    return replace(ALL_UNLOCKED, bot_id=bot_id, modules=set(MODULE_KEYS))


async def _load(db: AsyncSession, bot_id: int) -> BotEntitlement | None:
    return (
        await db.execute(
            select(BotEntitlement).where(BotEntitlement.bot_id == bot_id)
        )
    ).scalar_one_or_none()


def _trial_active(row: BotEntitlement) -> bool:
    if (row.status or "active") != "trialing":
        return False
    # getattr défensif : les helpers de test seedent des lignes PARTIELLES (Obj
    # sans `trial_end`) ; sur une vraie BotEntitlement la colonne existe toujours.
    trial_end = getattr(row, "trial_end", None)
    return trial_end is not None and utcnow() < trial_end


def _to_entitlement(row: BotEntitlement) -> Entitlement:
    status = row.status or "active"
    trial_expired = status == "trialing" and not _trial_active(row)
    return Entitlement(
        bot_id=row.bot_id,
        modules=set(row.modules or []),
        ai_monthly_quota=row.ai_monthly_quota,
        overage_mode=row.overage_mode or "block",
        # getattr défensif : tolère les lignes partielles des helpers de test
        # (Obj sans `overage_cap`/`trial_end`) ; colonnes déclarées sur le modèle.
        overage_cap=getattr(row, "overage_cap", None),
        status=status,
        byok=False,
        trial_end=getattr(row, "trial_end", None),
        trial_expired=trial_expired,
    )


async def resolve(db: AsyncSession, bot) -> Entitlement:
    # RÈGLE 1 — billing OFF : tout débloqué.
    if not billing_enabled():
        return _unlocked_for(bot.id)
    row = await _load(db, bot.id)
    # RÈGLE 2 — pas d'entitlement (bot legacy / dev) : tout débloqué (gratuit).
    if row is None:
        return _unlocked_for(bot.id)
    ent = _to_entitlement(row)
    # RÈGLE 3 — BYOK : module IA forfait, jamais métré (quota illimité).
    if getattr(bot, "api_key_mode", "managed") == "byok":
        ent.byok = True
    return ent


async def resolve_many(db: AsyncSession, bots) -> dict[int, Entitlement]:
    # RÈGLE 1 — billing OFF : tout débloqué.
    if not billing_enabled():
        return {b.id: _unlocked_for(b.id) for b in bots}
    if not bots:
        return {}
    rows = (await db.execute(
        select(BotEntitlement).where(
            BotEntitlement.bot_id.in_([b.id for b in bots]))
    )).scalars().all()
    by_id = {r.bot_id: r for r in rows}
    out: dict[int, Entitlement] = {}
    for bot in bots:
        row = by_id.get(bot.id)
        # RÈGLE 2 — pas d'entitlement (bot legacy / dev) : tout débloqué (gratuit).
        if row is None:
            out[bot.id] = _unlocked_for(bot.id)
            continue
        ent = _to_entitlement(row)
        # RÈGLE 3 — BYOK : module IA forfait, jamais métré (quota illimité).
        if getattr(bot, "api_key_mode", "managed") == "byok":
            ent.byok = True
        out[bot.id] = ent
    return out


def is_usable(ent: Entitlement) -> bool:
    if ent.status == "active":
        return True
    if ent.status == "trialing":
        return not ent.trial_expired
    return False


def has_module(ent: Entitlement, module: str) -> bool:
    return is_usable(ent) and module in ent.modules


TRIAL_AI_CAP = 50  # plafond de réponses IA managées pendant l'essai (anti-abus coût provider)


def ai_quota_for(ent: Entitlement) -> int | None:
    if ent.byok:
        return None
    if ent.status == "trialing" and not ent.trial_expired:
        q = ent.ai_monthly_quota
        return TRIAL_AI_CAP if q is None else min(q, TRIAL_AI_CAP)
    return ent.ai_monthly_quota


def overage_active(ent: Entitlement) -> bool:
    return (
        metering_enabled()
        and ent.overage_mode == "meter"
        and not ent.byok
        and ent.ai_monthly_quota is not None
        and MODULE_AI in ent.modules
        and ent.status == "active"
    )


def gate(ent: Entitlement, capability: str) -> None:
    if has_module(ent, capability):
        return
    if not getattr(settings, "BILLING_ENFORCE", False):
        logger.info("billing.observe: module '%s' manquant (non bloqué)", capability)
        return
    raise HTTPException(
        status_code=402,
        detail={"error": "module_required", "module": capability},
    )


# --- Projection webhook : subscriptions Stripe -> entitlements -------------

# Statuts de subscription Stripe considérés « actifs » pour le calcul NET.
_ACTIVE_SUB_STATUSES = {"active", "trialing", "past_due"}


def _epoch_to_naive_utc(epoch: object) -> datetime | None:
    """Convertit un epoch Stripe (secondes, ex. `subscription.trial_end`) en
    datetime NAÏF UTC (convention des colonnes DateTime du projet, cf. core/time).
    None / valeur non entière -> None (pas d'essai borné)."""
    if not isinstance(epoch, (int, float)):
        return None
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).replace(tzinfo=None)


async def _product_index(db: AsyncSession) -> dict[str, BillingProduct]:
    """Index stripe_price_id -> BillingProduct (mapping prix Stripe → code)."""
    rows = (await db.execute(select(BillingProduct))).scalars().all()
    return {r.stripe_price_id: r for r in rows if r.stripe_price_id}


def _items_of(sub: BillingSubscription) -> list[dict]:
    """Items normalisés d'une sub (raw_items est [{si_id, price_id, code, bot_id, qty}])."""
    return list(sub.raw_items or [])


def _net_modules_quota(
    bot_id: int,
    subs: list[BillingSubscription],
    products: dict[str, BillingProduct],
) -> tuple[set[str], int | None, str]:
    modules: set[str] = set()
    ai_quota: int | None = 0           # 0 = module IA absent par défaut
    ai_unlimited = False
    has_active = False     # sub VRAIMENT active couvrant le bot
    has_trialing = False   # sub en essai (Stripe trialing) couvrant le bot
    has_past_due = False   # sub en impayé couvrant le bot

    for sub in subs:
        if sub.status not in _ACTIVE_SUB_STATUSES:
            continue
        for item in _items_of(sub):
            if item.get("bot_id") != bot_id:
                continue
            if sub.status == "past_due":
                has_past_due = True
            elif sub.status == "trialing":
                has_trialing = True
            else:
                has_active = True
            code = item.get("code")
            product = products.get(item.get("price_id")) if item.get("price_id") else None
            kind = product.kind if product is not None else None

            module = CODE_TO_MODULE.get(code or "")
            if module:
                modules.add(module)

            # Plan IA (ai_tier) : pose le quota inclus ; mod_ai_byok (module) =
            # IA illimitée forfait.
            if kind == "ai_tier" or code == "mod_ai_byok":
                modules.add(MODULE_AI)
                included = product.included_replies if product is not None else None
                if code == "mod_ai_byok" or included is None:
                    ai_unlimited = True
                elif not ai_unlimited:
                    # Quota = max des plans IA actifs (cas de chevauchement transitoire).
                    ai_quota = max(ai_quota or 0, included)

    final_quota: int | None = None if ai_unlimited else ai_quota
    # Priorité : une sub vraiment active prime sur un essai, qui prime sur un
    # impayé (dégradation) ; sinon plus rien -> inactive. L'essai
    # (trialing) débloque les modules mais plafonne l'IA (ai_quota_for).
    if has_active:
        status = "active"
    elif has_trialing:
        status = "trialing"
    elif has_past_due:
        status = "past_due"
    else:
        status = "inactive"
    return modules, final_quota, status


async def _bots_covered(subs: list[BillingSubscription]) -> set[int]:
    bot_ids: set[int] = set()
    for sub in subs:
        for item in _items_of(sub):
            bid = item.get("bot_id")
            if isinstance(bid, int):
                bot_ids.add(bid)
    return bot_ids


# --- Point d'écriture UNIQUE du statut d'éligibilité (D-unified) -----------

# Valeur de statut COLLANTE : un bot 'suspended' (blocage admin) ne peut être
# levé QUE par un acteur 'staff'. Aucun event Stripe (même un paiement réussi le
# mois suivant) ne le déverrouille — Stripe continue d'encaisser, le bot reste
# inutilisable tant qu'un admin ne débloque pas.
STICKY_STATUSES = {"suspended"}
_STAFF = "staff"


def _source_for(actor_kind: str) -> str:
    return _STAFF if actor_kind == _STAFF else "stripe"


@dataclass
class PlanState:
    modules: list[str]
    ai_monthly_quota: int | None
    trial_end: datetime | None = None


async def set_bot_status(
    db: AsyncSession,
    bot_id: int,
    *,
    new_status: str,
    actor_kind: str,
    actor_user_id: int | None = None,
    reason: str | None = None,
    stripe_event_id: str | None = None,
    plan: PlanState | None = None,
) -> BotEntitlement:
    row = (
        await db.execute(
            select(BotEntitlement)
            .where(BotEntitlement.bot_id == bot_id)
            .with_for_update()
        )
    ).scalar_one_or_none()

    created = row is None
    old_status = None if created else (row.status or "active")

    # Garde sticky : un statut collant ne se lève que par 'staff'.
    target_status = new_status
    if (
        not created
        and old_status in STICKY_STATUSES
        and actor_kind != _STAFF
        and new_status != old_status
    ):
        logger.warning(
            "billing: transition '%s' -> '%s' ignorée pour bot %s "
            "(statut collant, acteur=%s)",
            old_status, new_status, bot_id, actor_kind,
        )
        target_status = old_status

    if created:
        row = BotEntitlement(bot_id=bot_id)
        db.add(row)

    # MOTEUR (optionnel) — jamais de vidage implicite sur transition de statut.
    if plan is not None:
        row.modules = sorted(plan.modules)
        row.ai_monthly_quota = plan.ai_monthly_quota
        row.trial_end = plan.trial_end
    # overage_mode / overage_cap : JAMAIS touchés ici (choix owner).

    # JOURNAL — uniquement si le statut effectif change (genèse incluse).
    if created or target_status != old_status:
        db.add(
            BotStatusHistory(
                bot_id=bot_id,
                old_status=old_status,
                new_status=target_status,
                actor_kind=actor_kind,
                actor_user_id=actor_user_id,
                reason=reason,
                stripe_event_id=stripe_event_id,
            )
        )

    row.status = target_status
    row.source = _source_for(actor_kind)
    row.synced_at = utcnow()
    return row


async def grace(db: AsyncSession, bot_id: int, *, reason: str) -> BotEntitlement:
    return await set_bot_status(
        db, bot_id,
        new_status="past_due", actor_kind="system", reason=reason,
        plan=PlanState(modules=[], ai_monthly_quota=0),
    )


async def baseline(db: AsyncSession, bot_id: int, *, actor_kind: str,
                   actor_user_id: int | None = None, reason: str | None = None) -> BotEntitlement:
    """Repasse un bot au socle GATÉ (`inactive`, modules=[], quota=0) — jamais
    ALL_UNLOCKED (on garde une ligne). Utilisé au seed (system) et au reset
    d'override staff avant reprojection Stripe."""
    return await set_bot_status(
        db, bot_id,
        new_status="inactive", actor_kind=actor_kind,
        actor_user_id=actor_user_id, reason=reason,
        plan=PlanState(modules=[], ai_monthly_quota=0, trial_end=None),
    )


async def _project_bot(
    db: AsyncSession,
    bot_id: int,
    subs: list[BillingSubscription],
    products: dict[str, BillingProduct],
    trial_end: datetime | None = None,
    *,
    stripe_event_id: str | None = None,
    reason: str | None = None,
) -> None:
    modules, ai_quota, status = _net_modules_quota(bot_id, subs, products)

    if not modules and status == "inactive":
        # Plus aucune sub couvrante : on ne dégrade QUE si une ligne existe déjà
        # (sinon on flipperait un bot legacy gratuit vers 'inactive' gaté).
        if await _load(db, bot_id) is None:
            return

    te = trial_end if status == "trialing" else None
    await set_bot_status(
        db,
        bot_id,
        new_status=status,
        actor_kind="stripe",
        stripe_event_id=stripe_event_id,
        reason=reason,
        plan=PlanState(modules=sorted(modules), ai_monthly_quota=ai_quota, trial_end=te),
    )


async def apply_subscription_event(db: AsyncSession, event: dict) -> None:
    event_id = event.get("id")
    if not event_id:
        logger.warning("billing: subscription event sans id, ignoré")
        return

    # Idempotence : event déjà traité ?
    already = (
        await db.execute(
            select(BillingWebhookEvent.id).where(
                BillingWebhookEvent.stripe_event_id == event_id
            )
        )
    ).scalar_one_or_none()
    if already is not None:
        logger.info("billing: event %s déjà traité (idempotent), ignoré", event_id)
        return

    sub_obj = (event.get("data") or {}).get("object") or {}
    stripe_sub_id = sub_obj.get("id")
    # Essai avec carte : `subscription.trial_end` (epoch s) -> datetime naïf UTC.
    # Source de vérité de la fin d'essai (le miroir billing_subscriptions ne porte
    # pas trial_end) ; n'est appliqué par _project_bot que si l'état NET reste
    # 'trialing'. Un .deleted (trial_end absent) -> None -> trial_end effacé.
    trial_end = _epoch_to_naive_utc(sub_obj.get("trial_end"))

    # Anti-race regrouping↔webhook (D1) : si une fenêtre de regrouping est ouverte
    # sur le payeur, un subscription.deleted ne doit pas révoquer (l'état NET est
    # recalculé sur le miroir, qui peut encore porter les subs cibles). On loggue
    # mais on poursuit le recalcul NET (jamais de révocation aveugle).
    if event.get("type") == "customer.subscription.deleted":
        logger.info(
            "billing: subscription.deleted %s -> recalcul NET (pas de révocation aveugle)",
            stripe_sub_id,
        )

    # Bots impactés = ceux couverts par la sub de l'event, plus (par sécurité)
    # ceux que le miroir associe encore à cette sub.
    products = await _product_index(db)

    # Toutes les subs actives du payeur concerné, pour le calcul NET.
    target_sub = None
    if stripe_sub_id:
        target_sub = (
            await db.execute(
                select(BillingSubscription).where(
                    BillingSubscription.stripe_subscription_id == stripe_sub_id
                )
            )
        ).scalar_one_or_none()

    affected_bot_ids: set[int] = set()
    user_subs: list[BillingSubscription] = []
    if target_sub is not None:
        user_subs = (
            await db.execute(
                select(BillingSubscription).where(
                    BillingSubscription.user_id == target_sub.user_id
                )
            )
        ).scalars().all()
        affected_bot_ids |= await _bots_covered([target_sub])
        affected_bot_ids |= await _bots_covered(user_subs)

    # Payeur non résolu : si le miroir local ne connaît pas encore
    # la sub de l'event (target_sub is None), on n'a AUCUN bot à projeter et le
    # `user_id` du payeur est inconnu. Marquer l'event comme traité (idempotence)
    # ici perdrait l'activation : au replay (une fois le customer/sub lié), on
    # zapperait l'event sans jamais reprojeter. On NE marque donc PAS, et on lève
    # pour que Stripe retente le webhook (back-off) jusqu'à résolution du payeur.
    if target_sub is None:
        logger.warning(
            "billing: event %s (sub %s) sans payeur résolu (miroir absent) -> "
            "pas de marqueur d'idempotence, retry attendu",
            event_id,
            stripe_sub_id,
        )
        raise HTTPException(
            status_code=409,
            detail={"error": "subscription_not_yet_mirrored", "event": event_id},
        )

    for bot_id in affected_bot_ids:
        await _project_bot(
            db, bot_id, user_subs, products, trial_end=trial_end,
            stripe_event_id=event_id, reason=event.get("type") or "subscription.event",
        )

    # Marque l'event traité (idempotence). On stocke un payload léger.
    db.add(
        BillingWebhookEvent(
            stripe_event_id=event_id,
            type=event.get("type") or "unknown",
            payload={"subscription": stripe_sub_id} if stripe_sub_id else None,
        )
    )
    await db.flush()
