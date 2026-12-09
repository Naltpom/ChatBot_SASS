"""Tâches de fond fire-and-forget (envoi d'email hors du cycle requête).

`asyncio.create_task` ne garde qu'une weakref sur la tâche : sans référence
forte, le GC peut la collecter avant la fin et ses exceptions seraient avalées
en silence. On retient donc chaque tâche dans un set (auto-retiré à la fin) et
on logge tout échec via `add_done_callback`. Helper PARTAGÉ (routers/auth +
services/action_executor) pour ne pas réimplémenter le pattern.

La tâche tourne dans une copie du contexte où la personne du pont du MCP utilisateur et le canal des fonctionnalités
sont remis à zéro : une tâche lancée pendant un appel ponté survit à cet appel et agit pour le serveur, pas pour la
personne ni avec ses réglages MCP.
"""
import asyncio
import contextvars
import logging

from src.services import cm_features, cm_user_mcp_bridge

logger = logging.getLogger(__name__)

_background_tasks: set[asyncio.Task] = set()


def spawn_background(coro, *, error_label: str = "Tâche de fond en échec") -> None:
    """Planifie une coroutine en tâche de fond (non bloquante). Ne lève jamais ;
    logge l'éventuelle exception résiduelle (sinon avalée par asyncio)."""
    ctx = contextvars.copy_context()
    ctx.run(cm_user_mcp_bridge.PRINCIPAL.set, None)
    ctx.run(cm_features.CHANNEL.set, cm_features.APP)
    task = asyncio.create_task(coro, context=ctx)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)

    def _log(t: "asyncio.Task") -> None:
        if not t.cancelled() and t.exception() is not None:
            logger.error("%s : %s", error_label, t.exception())

    task.add_done_callback(_log)
