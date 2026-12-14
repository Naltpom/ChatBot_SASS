import asyncio
import contextvars
import logging

from src.core import request_context

logger = logging.getLogger(__name__)

_background_tasks: set[asyncio.Task] = set()


def spawn_background(coro, *, error_label: str = "Tâche de fond en échec") -> None:
    """Planifie une coroutine en tâche de fond (non bloquante). Ne lève jamais ;
    logge l'éventuelle exception résiduelle (sinon avalée par asyncio)."""
    ctx = contextvars.copy_context()
    ctx.run(request_context.clear)
    task = asyncio.create_task(coro, context=ctx)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)

    def _log(t: "asyncio.Task") -> None:
        if not t.cancelled() and t.exception() is not None:
            logger.error("%s : %s", error_label, t.exception())

    task.add_done_callback(_log)
