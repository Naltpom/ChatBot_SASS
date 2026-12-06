"""Actions sur un commentaire de la boîte de réception (répondre, masquer, réponse privée, « Lu », « Contacté »,
« Remettre à traiter ») et leurs gardes communes, derrière la route POST /api/cm/comments/{id}/{action}.

`via` dit qui agit : None pour une personne (cookie), « service » pour le jeton de service. Tout ce qui n'est pas une
personne est soumis à la garde « never » des étiquettes.
"""
from typing import Literal, Optional

from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.cm import CmComment
from src.services import cm_access
from src.services import cm_flags
from src.services import cm_inbox as inbox
from src.services.cm_tenant import Tenant
from src.services.rate_limit import RateLimiter

reply_limiter = RateLimiter("rl:cmreply:", 300, 3600)

# Plus long texte accepté pour une réponse (limite des commentaires Instagram).
MAX_TEXT = 2200

Kind = Literal["reply", "hide", "private_reply", "ignore", "contacted", "reopen"]
STATUS_OF = {"ignore": "ignored", "contacted": "contacted", "reopen": "new"}


async def perform(db: AsyncSession, tenant: Tenant, c: CmComment, acc, kind: Kind, text: Optional[str], *,
                  actor: int, via: Optional[str] = None) -> CmComment:
    """Fait l'action `kind` sur le commentaire `c` (déjà résolu dans `tenant`) et valide. `actor` : id de la personne
    du cookie ou du jeton. Lève les HTTPException de la route : 403 (droits, permission en attente), 409
    reply_blocked_by_flag, 400, 429, et celles de cm_inbox.act."""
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
    if not await reply_limiter.check(tenant.key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Beaucoup de réponses d'un coup : réessayez dans un moment.")
    return await inbox.act(db, c, acc, kind, text.strip() if text is not None else None, actor, via=via)
