"""Lecture du commentaire du déclencheur et droit d'agir sur son compte, communs aux actions de Community."""
from __future__ import annotations

from typing import Awaitable, Callable, Optional

from fastapi import HTTPException
from sqlalchemy import select

from src.models.cm import CmComment
from src.cm.core import access as cm_access
from src.services import cm_bricks as b

Run = Callable[[b.RunContext, dict], Awaitable[b.Outcome]]


async def trigger_comment(ctx: b.RunContext) -> Optional[CmComment]:
    """Commentaire du déclencheur dans le tiroir de l'exécution ; None si l'id manque ou n'est pas visible."""
    comment_id = (ctx.vars.get("trigger") or {}).get("comment.id")
    if not isinstance(comment_id, int) or isinstance(comment_id, bool):
        return None
    stmt = select(CmComment).where(CmComment.id == comment_id, ctx.tenant.where(CmComment))
    # La session du moteur peut garder une copie périmée du commentaire : les gardes lisent la ligne en base.
    return (await ctx.db.execute(stmt.execution_options(populate_existing=True))).scalar_one_or_none()


def can_edit(ctx: b.RunContext, c: CmComment) -> bool:
    """Droit « edit » du tiroir et du compte du commentaire."""
    try:
        cm_access.require(ctx.tenant, "edit")
        cm_access.require_account(ctx.tenant, c.platform, c.account_id, "edit")
    except HTTPException:
        return False
    return True
