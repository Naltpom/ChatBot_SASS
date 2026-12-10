"""Actions sur un commentaire de la boîte de réception (répondre, masquer, réponse privée, « Lu », « Contacté »,
« Remettre à traiter ») et leurs gardes communes, derrière la route POST /api/cm/comments/{id}/{action}.

`via` dit qui agit : None pour une personne (cookie), « service » pour le jeton de service, « rule:<id> » pour une
règle de mot-clé, « chain:<règle> » pour une automatisation de Chain Maker. Tout ce qui n'est pas une personne est
soumis à la garde « never » des étiquettes.

Une automatisation passe par `auto_perform` : gardes propres (`auto_guard`), une seule tentative vers la plateforme,
envoi réservé avant l'appel pour qu'il ne parte jamais deux fois. Répondre, répondre en privé et masquer demandés au
canal mcp (pont du MCP utilisateur) suivent le même chemin, au nom de la personne (`mcp_via`), sans moyen de passer
outre : un refus des gardes devient une erreur `{code, message}` (`MCP_REFUSALS`).
"""
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal, Optional

import httpx
from fastapi import HTTPException, status
from sqlalchemy import Text, and_, cast, exists, false, func, inspect, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql.util import ClauseAdapter

from src.core import request_context
from src.core.time import utcnow
from src.models.cm import CmComment
from src.services import cm_access
from src.services import cm_flags
from src.services import cm_inbox as inbox
from src.services import cm_keywords
from src.services import platforms
from src.services.cm_bricks import Reason as R
from src.services.cm_tenant import Tenant
from src.services.rate_limit import RateLimiter

logger = logging.getLogger(__name__)

reply_limiter = RateLimiter("rl:cmreply:", 300, 3600)

# Plus long texte accepté pour une réponse (limite des commentaires Instagram).
MAX_TEXT = 2200

Kind = Literal["reply", "hide", "private_reply", "ignore", "contacted", "reopen"]
STATUS_OF = {"ignore": "ignored", "contacted": "contacted", "reopen": "new"}
QUOTA_MESSAGE = "Beaucoup de réponses d'un coup : réessayez dans un moment."


async def perform(db: AsyncSession, tenant: Tenant, c: CmComment, acc, kind: Kind, text: Optional[str], *,
                  actor: int, via: Optional[str] = None) -> CmComment:
    """Fait l'action `kind` sur le commentaire `c` (déjà résolu dans `tenant`) et valide. `actor` : id de la personne
    du cookie ou du jeton. Lève les HTTPException de la route : 403 (droits, permission en attente), 409
    reply_blocked_by_flag, 400, 429, et celles de cm_inbox.act ; au canal mcp, celles de `_mcp_error`."""
    cm_access.require(tenant, "edit")
    cm_access.require_account(tenant, c.platform, c.account_id, "edit")      # rôle par groupe partagé
    if kind in ("reply", "private_reply") and via is not None \
            and await cm_flags.drawer_open(db, cm_flags.row_drawer(c)) \
            and await cm_flags.reply_mode_of(db, c.id) == "never":
        # Une routine ne répond jamais à un commentaire dont une étiquette dit « personne ne répond » ; un humain peut.
        # Tiroir fermé (porte) : la routine ne voit ni ne retire les étiquettes, la garde ne s'applique pas.
        raise cm_flags.http_error(cm_flags.FlagError("reply_blocked_by_flag"), status.HTTP_409_CONFLICT)
    if kind == "ignore" and via == "service":
        # Jeton de service : rien n'est envoyé, le statut ne change pas ; « Traité MCP » (passé).
        inbox.mark_agent(c, "skipped")
        await db.commit()
        return c
    if kind in STATUS_OF:
        if kind == "reopen":
            await inbox.unhide(db, c, acc)      # masqué : de nouveau visible sur la plateforme
            if c.agent_action == "hidden":
                # Masqué par un agent (jeton de service) puis remis à traiter par une personne : plus « masqué » ; noté
                # « passé » par une personne pour que l'agent ne le masque pas de nouveau.
                inbox.mark_agent(c, "skipped", "human", note="unhidden", force=True)
        c.status = STATUS_OF[kind]
        if kind == "contacted" and (c.author_id or c.author):
            # La personne est contactée : ses autres commentaires sur ce compte aussi.
            who = CmComment.author_id == c.author_id if c.author_id else CmComment.author == c.author
            await db.execute(update(CmComment).where(CmComment.platform == c.platform, CmComment.account_id == c.account_id,
                                                     who, CmComment.status == "new").values(status="contacted"))
        await db.commit()
        return c
    if kind in ("reply", "private_reply") and not (text and text.strip()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Écrivez la réponse.")
    if acc is None:
        raise inbox.pending("tiktok")
    if via is None and request_context.CHANNEL.get() == request_context.MCP_CHANNEL:
        return await _mcp_perform(db, tenant, c, acc, kind, text, actor)
    if not await reply_limiter.check(tenant.key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, QUOTA_MESSAGE)
    return await inbox.act(db, c, acc, kind, text.strip() if text is not None else None, actor, via=via)


AutoKind = Literal["reply", "private_reply", "hide"]
AutoStatus = Literal["ok", "queued", "skipped", "failed"]

# Note « Traité MCP » de l'envoi réservé : effacée par cm_inbox.done quand l'action est faite.
RESERVED = "chain_sending"
# Note d'un envoi réservé dont l'issue est incertaine, posée au canal mcp : sans elle, une réservation récente se lit
# comme un envoi en cours ailleurs, et la personne n'apprendrait pas que l'envoi ne sera jamais refait.
UNCERTAIN = "send_uncertain"
# Une réservation plus récente est un envoi en cours ailleurs ; plus ancienne, son processus s'est arrêté pendant
# l'appel. Bien au-delà du délai d'un appel des adaptateurs (30 s).
RESERVATION_FRESH = timedelta(minutes=5)
# Erreurs des plateformes qui disent que l'action n'a pas été faite, quel que soit le statut HTTP.
REFUSED_CODES = inbox.RATE_LIMIT_CODES | inbox.ACCOUNT_ERROR_CODES
# États de cm_keywords.states où la règle de mot-clé envoie elle-même à ce commentaire.
KEYWORD_SENDS = frozenset({"will_send", "queued", "sent", "missing_reference"})


@dataclass(frozen=True)
class AutoResult:
    """Résultat de auto_perform. `status` : ok (fait sur la plateforme) | queued (en file pour la routine) | skipped |
    failed. `reason` : code de cm_bricks.Reason ; un refus de la plateforme vaut « platform_refused:<code de la
    plateforme> ». `message` : texte de cm ou de l'adaptateur. `called` : la plateforme a été appelée (une fois)."""
    status: AutoStatus
    reason: Optional[str] = None
    message: Optional[str] = None
    called: bool = False


def _queued():
    return func.coalesce(cast(CmComment.pending_action, Text), "null") != "null"


def answered_sql(idents: dict, account_ids: dict):
    """Condition SQL « déjà répondu » sur CmComment, jamais NULL (NOT(…) reste sûr) : réponse notée, action en file
    pour la routine, « Traité MCP » fort, ou réponse dans son fil écrite par l'un des comptes `idents`
    (cm_flags.own_identities du tiroir du commentaire, relue au relevé suivant). `account_ids` : {plateforme: ids}
    des comptes du tiroir (`drawer_accounts`), qui bornent la recherche des réponses."""
    reply = aliased(CmComment)
    own = ClauseAdapter(inspect(reply).selectable).traverse(cm_flags.own_sql(idents))
    bound = [and_(reply.platform == p, reply.account_id.in_(sorted(ids))) for p, ids in account_ids.items() if ids]
    in_thread = exists().where(or_(*bound) if bound else false(), reply.platform == CmComment.platform,
                               reply.account_id == CmComment.account_id,
                               reply.parent_external_id == CmComment.external_id, own)
    return or_(CmComment.replied_at.is_not(None), CmComment.reply_text.is_not(None), _queued(),
               func.coalesce(CmComment.agent_action, "").in_(inbox.AGENT_STRONG), in_thread)


async def drawer_accounts(db: AsyncSession, drawer: tuple) -> dict[str, set[int]]:
    """{plateforme: ids} de tous les comptes du tiroir à boîte de réception, révoqués compris (leurs commentaires
    restent)."""
    out: dict[str, set[int]] = {}
    for a in platforms.INBOX:
        ids = set((await db.execute(select(a.model.id).where(cm_flags.drawer_where(a.model, drawer)))).scalars())
        if ids:
            out[a.name] = ids
    return out


async def _own_reply(db: AsyncSession, c: CmComment, idents: dict) -> bool:
    stmt = select(CmComment.id).where(CmComment.platform == c.platform, CmComment.account_id == c.account_id,
                                      CmComment.parent_external_id == c.external_id, cm_flags.own_sql(idents))
    return (await db.execute(stmt.limit(1))).first() is not None


async def answered(db: AsyncSession, c: CmComment, idents: Optional[dict] = None) -> bool:
    """`answered_sql` pour un commentaire ; `idents` : identités de son tiroir, lues si absentes."""
    if c.replied_at is not None or c.reply_text is not None or c.pending_action is not None \
            or c.agent_action in inbox.AGENT_STRONG:
        return True
    if idents is None:
        idents = await cm_flags.own_identities(db, cm_flags.row_drawer(c))
    return await _own_reply(db, c, idents)


def _reserved(c: CmComment) -> bool:
    return c.agent_note in (RESERVED, UNCERTAIN) and inbox.is_named_agent(c.agent_processed_by) \
        and c.agent_action in inbox.AGENT_STRONG


async def auto_guard(db: AsyncSession, c: CmComment, kind: AutoKind) -> Optional[str]:
    """Raison (cm_bricks.Reason) pour laquelle une automatisation ne fait pas `kind` sur `c`, None sinon. N'écrit
    rien (sert aussi à l'essai) :
    - commentaire écrit par l'un des comptes du tiroir : own_comment ;
    - envoi réservé par une automatisation ou un assistant du MCP et pas conclu : already_replied si la réponse est
      là (réponse notée ou dans le fil) ; sinon, issue notée incertaine (UNCERTAIN) : send_uncertain ; réservation
      de moins de RESERVATION_FRESH (envoi en cours ailleurs) : already_replied, ou already_present pour masquer ;
      plus ancienne (processus arrêté pendant l'appel) : send_uncertain ;
    - masquer un commentaire déjà masqué, ou réaffiché par une personne (« Remettre à traiter ») : already_present ;
    - répondre à un commentaire déjà répondu (`answered`), réponse privée déjà envoyée, notée par un agent ou action
      en file : already_replied ;
    - étiquette au mode de réponse « never », tiroir ouvert : reply_blocked_by_flag ;
    - règle de mot-clé qui envoie elle-même à ce commentaire : keyword_rule. L'état « manual » ne bloque pas : une
      personne décide, et voit la réponse de l'automatisation dans le fil."""
    idents = await cm_flags.own_identities(db, cm_flags.row_drawer(c))
    if cm_flags.is_own(c.platform, c.author, c.author_id, idents):
        return R.OWN_COMMENT
    if _reserved(c):
        if kind == "reply" and (c.replied_at is not None or c.reply_text is not None
                                or await _own_reply(db, c, idents)):
            return R.ALREADY_REPLIED
        if c.agent_note == RESERVED and c.agent_processed_at is not None \
                and utcnow() - c.agent_processed_at < RESERVATION_FRESH:
            return R.ALREADY_PRESENT if kind == "hide" else R.ALREADY_REPLIED
        return R.SEND_UNCERTAIN
    if kind == "hide":
        unhidden = c.agent_processed_by == "human" and c.agent_note == "unhidden"
        return R.ALREADY_PRESENT if c.status == "hidden" or c.agent_action == "hidden" or unhidden else None
    if kind == "reply" and await answered(db, c, idents):
        return R.ALREADY_REPLIED
    if kind == "private_reply" and (c.private_replied_at or c.agent_action == "private_replied" or c.pending_action):
        return R.ALREADY_REPLIED
    if await cm_flags.drawer_open(db, cm_flags.row_drawer(c)) and await cm_flags.reply_mode_of(db, c.id) == "never":
        return R.REPLY_BLOCKED_BY_FLAG
    state = ((await cm_keywords.states(db, [c])).get(c.id) or {}).get("state") or ""
    return R.KEYWORD_RULE if state.partition(":")[0] in KEYWORD_SENDS else None


def send_refusal(c: CmComment, acc, kind: AutoKind, text: Optional[str]) -> Optional[AutoResult]:
    """Refus lus sur le commentaire et son compte, sans requête ni écriture (sert aussi à l'essai) : plateforme qui
    n'offre pas l'action, compte absent, texte vide ou trop long (pour cm ou pour la plateforme, `reply_max`),
    permission en attente, réponse privée hors délai."""
    known = platforms.find(c.platform)
    if known is None or not known.has_inbox or (kind == "private_reply" and not known.supports_private_reply):
        return AutoResult("skipped", R.NOT_SUPPORTED)
    if acc is None:
        return AutoResult("skipped", R.ACCESS_REMOVED)
    if kind != "hide" and not (text and text.strip()):
        return AutoResult("failed", R.INVALID, "Écrivez la réponse.")
    if kind != "hide" and len(text.strip()) > MAX_TEXT:
        return AutoResult("failed", R.INVALID, f"Réponse trop longue : {MAX_TEXT} caractères au plus.")
    if kind != "hide" and known.reply_max is not None and known.reply_len(text.strip()) > known.reply_max:
        return AutoResult("skipped", R.NOT_SUPPORTED,
                          f"Réponse trop longue pour {known.label} : {known.reply_max} caractères au plus.")
    if not inbox.effective_caps(c.platform, acc, kind)[kind]:
        # Rien n'est tenté : l'étape est sautée et ne compte pas dans les échecs de suite de la règle.
        code = known.inbox_pending_code(kind)
        return AutoResult("skipped", f"{R.PLATFORM_REFUSED}:permission_pending", inbox.PENDING[code])
    if kind == "private_reply" and c.published_at \
            and utcnow() - c.published_at > timedelta(days=inbox.PRIVATE_REPLY_DAYS):
        where = known.label
        return AutoResult("failed", R.PRIVATE_REPLY_EXPIRED,
                          f"{where} n'autorise la réponse privée que {inbox.PRIVATE_REPLY_DAYS} jours après le "
                          f"commentaire : écrivez-lui depuis {where}.")
    return None


async def _refusal(db: AsyncSession, tenant: Tenant, c: CmComment, acc, kind: AutoKind,
                   text: Optional[str]) -> Optional[AutoResult]:
    """Tout ce qui empêche l'action avant l'appel à la plateforme ou la mise en file ; n'écrit rien."""
    reason = await auto_guard(db, c, kind)
    if reason is not None:
        return AutoResult("skipped", reason)
    refused = send_refusal(c, acc, kind, text)
    if refused is not None:
        return refused
    if not await reply_limiter.check(tenant.key):
        return AutoResult("skipped", R.QUOTA)
    return None


def platform_error(e: Exception) -> tuple[bool, str, str]:
    """(issue incertaine, code, message) d'une erreur levée pendant l'appel à la plateforme. Incertaine (l'action a pu
    être faite) : HTTP 5xx, coupure réseau, délai, réponse illisible d'un appel réussi (2xx, ou sans statut : levée
    après la réponse), erreur inattendue. Refus : limite de requêtes, permission, compte à reconnecter, autre 4xx."""
    if isinstance(e, tuple(a.reconnect_class for a in platforms.INBOX)):
        return False, "reconnect_required", "Compte à reconnecter (page Comptes)."
    if isinstance(e, tuple(a.error_class for a in platforms.INBOX)):
        code = str(getattr(e, "code", "") or "error")
        message = e.describe() if hasattr(e, "describe") else str(e)
        http = int(getattr(e, "http_status", 0) or 0)
        if code in REFUSED_CODES:
            return False, code, message
        unreadable = code == "invalid_response" and (http == 0 or 200 <= http < 300)
        return http >= 500 or code == "network" or unreadable, code, message
    if isinstance(e, (httpx.TransportError, TimeoutError)):
        return True, "timeout", type(e).__name__
    logger.exception("auto_perform : erreur inattendue pendant l'appel à la plateforme")
    return True, "error", type(e).__name__


async def auto_perform(db: AsyncSession, tenant: Tenant, c: CmComment, acc, kind: AutoKind, text: Optional[str], *,
                       rule_id: int) -> AutoResult:
    """Fait `kind` (reply | private_reply | hide) sur `c` au nom de l'automatisation `rule_id` (via
    « chain:<règle> », action de la personne `tenant.user_id`), au plus une fois, et valide : `_perform_once`."""
    return (await _perform_once(db, tenant, c, acc, kind, text, via=f"chain:{rule_id}", actor=tenant.user_id))[0]


async def _perform_once(db: AsyncSession, tenant: Tenant, c: CmComment, acc, kind: AutoKind, text: Optional[str], *,
                        via: str, actor: Optional[int]) -> tuple[AutoResult, Optional[CmComment]]:
    """Fait `kind` sur `c` au nom de `via` (« chain:<règle> » ou « mcp:<personne> », `cm_inbox.is_named_agent`),
    action de la personne `actor`, au plus une fois, et valide. Rend le résultat et le commentaire relu (None s'il est
    introuvable).

    Le commentaire est verrouillé (FOR UPDATE) pendant les gardes. Compte dont l'action revient à la routine : action
    mise en file (queued). Sinon l'envoi est réservé et validé avant l'appel (« Traité MCP » fort à son nom, note
    RESERVED), puis une seule tentative : faite → ok ; refusée par la plateforme → failed
    « platform_refused:<code> », réservation rendue ; issue incertaine (`platform_error`) → failed send_uncertain,
    réservation gardée : aucune automatisation ni aucun assistant ne la refera (au canal mcp, note UNCERTAIN). Chaque
    sortie après la lecture du commentaire valide : aucune transaction ne reste ouverte. Si la validation qui suit un
    envoi incertain échoue, la session est annulée : ses objets sont expirés (l'appelant n'en relit rien), la
    réservation validée avant l'appel reste."""
    try:
        cm_access.require(tenant, "edit")
        cm_access.require_account(tenant, c.platform, c.account_id, "edit")
    except HTTPException:
        return AutoResult("skipped", R.ACCESS_REMOVED), c
    stmt = select(CmComment).where(CmComment.id == c.id, tenant.where(CmComment)).with_for_update()
    c = (await db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()
    if c is None:
        await db.commit()
        return AutoResult("skipped", R.NOT_FOUND), None
    refused = await _refusal(db, tenant, c, acc, kind, text)
    if refused is not None:
        await db.commit()
        return refused, c
    text = text.strip() if text is not None else None
    now = utcnow()
    if inbox.effective_caps(c.platform, acc, kind)["source"] == "routine":
        if c.pending_action:
            # Une seule action en file par commentaire : celle déjà demandée n'est pas remplacée.
            await db.commit()
            return AutoResult("skipped", R.ALREADY_PRESENT), c
        c.pending_action = {"type": kind, "text": text, "by": actor, "at": now.isoformat(), "via": via}
        c.action_error = None
        inbox.mark_agent(c, inbox.AGENT_OF_KIND[kind], by=via, when=now)
        await db.commit()
        return AutoResult("queued"), c
    before = (c.agent_processed_at, c.agent_processed_by, c.agent_action, c.agent_note)
    inbox.mark_agent(c, inbox.AGENT_OF_KIND[kind], by=via, when=now, note=RESERVED)
    await db.commit()
    try:
        await inbox.call_platform(db, c, acc, kind, text)
    except Exception as e:
        uncertain, code, message = platform_error(e)
        if uncertain:
            if via.startswith("mcp:"):
                c.agent_note = UNCERTAIN
            try:
                await db.commit()
            except Exception:  # noqa: BLE001 - la réservation validée avant l'appel reste : jamais de nouvel essai
                logger.exception("auto_perform : validation impossible après un envoi incertain")
                await db.rollback()
            return AutoResult("failed", R.SEND_UNCERTAIN, message, called=True), c
        # Rien n'est parti : la réservation est rendue, sauf si un autre agent a noté le commentaire entre-temps.
        await db.execute(update(CmComment).where(CmComment.id == c.id, CmComment.agent_processed_by == via[:48],
                                                 CmComment.agent_note == RESERVED)
                         .values(agent_processed_at=before[0], agent_processed_by=before[1], agent_action=before[2],
                                 agent_note=before[3]).execution_options(synchronize_session=False))
        await db.refresh(c)
        await db.commit()
        return AutoResult("failed", f"{R.PLATFORM_REFUSED}:{code}", message, called=True), c
    inbox.done(c, kind, text, actor, utcnow(), via=via)
    await db.commit()
    return AutoResult("ok", called=True), c


def mcp_via(actor: int) -> str:
    """`via` d'une action demandée par un assistant du MCP utilisateur au nom de la personne `actor`."""
    return f"mcp:{actor}"


# Refus des gardes au canal mcp, codes de cm_bricks.Reason : aucun paramètre ne les lève, l'exception se fait dans
# l'app (une personne en session n'y est pas soumise).
MCP_REFUSALS = {
    R.OWN_COMMENT: "Ce commentaire a été écrit par l'un de vos comptes : un assistant IA n'y touche pas.",
    R.ALREADY_REPLIED: "Ce commentaire a déjà une réponse (envoyée, en file, ou écrite par l'un de vos comptes dans "
                       "le fil) : rien n'est envoyé. Pour répondre quand même, passez par l'app.",
    R.ALREADY_PRESENT: "Ce commentaire est déjà masqué, en cours de masquage, ou a été réaffiché par une personne : "
                       "rien n'est fait.",
    R.REPLY_BLOCKED_BY_FLAG: "Une étiquette de ce commentaire dit que personne n'y répond (mode « jamais ») : un "
                             "assistant IA n'y répond pas. Pour répondre quand même, passez par l'app.",
    R.KEYWORD_RULE: "Une règle de mot-clé répond déjà à ce commentaire : rien n'est envoyé.",
    R.SEND_UNCERTAIN: "Envoi incertain : la plateforme n'a pas confirmé. Il ne sera jamais refait par un assistant "
                      "IA : vérifiez sur la plateforme, puis agissez depuis l'app si besoin.",
}


# Compte retiré du tiroir ou déconnecté entre la lecture de la route et l'action, quelle que soit sa plateforme.
ACCOUNT_GONE = ("Ce compte n'est plus accessible : vérifiez qu'il est toujours connecté (page Comptes) et votre "
                "niveau sur lui.")


def _access_error(tenant: Tenant, c: CmComment) -> HTTPException:
    """Refus de `cm_access` pour le compte du commentaire (403 de la route), sinon `ACCOUNT_GONE` en 403."""
    try:
        cm_access.require(tenant, "edit")
        cm_access.require_account(tenant, c.platform, c.account_id, "edit")
    except HTTPException as e:
        return e
    return HTTPException(status.HTTP_403_FORBIDDEN, ACCOUNT_GONE)


def _mcp_error(got: AutoResult, c: CmComment, kind: AutoKind, tenant: Tenant) -> HTTPException:
    """Erreur HTTP d'un résultat de `_perform_once` qui n'a rien fait, avec les statuts de la route pour une
    personne (403 droits ou permission en attente, 400, 429, 409 à reconnecter, 502 refus de la plateforme)."""
    reason = got.reason or ""
    if reason in MCP_REFUSALS:
        http = status.HTTP_502_BAD_GATEWAY if got.called else status.HTTP_409_CONFLICT
        return HTTPException(http, {"code": reason, "message": MCP_REFUSALS[reason]})
    base, _, platform_code = reason.partition(":")
    if base == R.PLATFORM_REFUSED and platform_code == "permission_pending":
        return HTTPException(status.HTTP_403_FORBIDDEN, {"code": "permission_pending", "message": got.message})
    if base == R.PLATFORM_REFUSED and platform_code == "reconnect_required":
        return HTTPException(status.HTTP_409_CONFLICT, "Compte à reconnecter (page Comptes).")
    if base == R.PLATFORM_REFUSED:
        return HTTPException(status.HTTP_502_BAD_GATEWAY, {"code": R.PLATFORM_REFUSED, "message": got.message})
    if reason == R.QUOTA:
        return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, QUOTA_MESSAGE)
    if reason == R.NOT_FOUND:
        return HTTPException(status.HTTP_404_NOT_FOUND, "Commentaire introuvable")
    known = platforms.find(c.platform)
    if reason == R.NOT_SUPPORTED and got.message is None:
        if kind == "private_reply" and known is not None and known.has_inbox:
            return HTTPException(status.HTTP_400_BAD_REQUEST, "Réponse privée : Instagram et Pages Facebook seulement.")
        return inbox.pending("tiktok")
    if reason == R.ACCESS_REMOVED:
        return _access_error(tenant, c)
    return HTTPException(status.HTTP_400_BAD_REQUEST, got.message or reason)


async def _mcp_perform(db: AsyncSession, tenant: Tenant, c: CmComment, acc, kind: AutoKind, text: Optional[str],
                       actor: int) -> CmComment:
    """Action d'un assistant du MCP utilisateur : gardes de `auto_guard`, une seule tentative, envoi réservé
    (`_perform_once`, via `mcp_via`). Fait ou mis en file pour la routine : le commentaire ; sinon `_mcp_error`."""
    got, row = await _perform_once(db, tenant, c, acc, kind, text, via=mcp_via(actor), actor=actor)
    if got.status in ("ok", "queued") and row is not None:
        return row
    raise _mcp_error(got, row or c, kind, tenant)
