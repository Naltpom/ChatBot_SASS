"""Garde des envois : aucune connexion Postgres tenue pendant un appel HTTP à une plateforme.

La fixture `conn_guard`, active dans toute la suite (conftest), suit la session de chaque envoi
(cm_jobs.dispatch_target, tiktok_jobs et youtube_jobs : process_post, poll_post) et note toute requête httpx partie
pendant que cette session tient une connexion : le test échoue à la fin si la liste n'est pas vide.
"""
from contextvars import ContextVar
from typing import Optional

import httpx
import pytest

from src.services import cm_jobs, tiktok_jobs, youtube_jobs

_session: ContextVar[Optional[object]] = ContextVar("dispatch_session", default=None)


def holds_connection(db) -> bool:
    sync = getattr(db, "sync_session", None)
    tx = sync.get_transaction() if sync is not None else None
    while tx is not None:
        if tx._connections:
            return True
        tx = tx._parent
    return False


def _tracked(fn):
    async def run(db, *args, **kw):
        token = _session.set(db)
        try:
            return await fn(db, *args, **kw)
        finally:
            _session.reset(token)
    return run


@pytest.fixture(autouse=True)
def conn_guard(monkeypatch):
    held: list[str] = []
    send = httpx.AsyncClient.send

    async def guarded(self, request, **kw):
        db = _session.get()
        if db is not None and holds_connection(db):
            held.append(f"{request.method} {request.url.host}{request.url.path}")
        return await send(self, request, **kw)

    monkeypatch.setattr(httpx.AsyncClient, "send", guarded)
    monkeypatch.setattr(cm_jobs, "dispatch_target", _tracked(cm_jobs.dispatch_target))
    for module in (tiktok_jobs, youtube_jobs):
        monkeypatch.setattr(module, "process_post", _tracked(module.process_post))
        monkeypatch.setattr(module, "poll_post", _tracked(module.poll_post))
    yield held
    assert held == [], f"connexion tenue pendant ces appels : {held}"
