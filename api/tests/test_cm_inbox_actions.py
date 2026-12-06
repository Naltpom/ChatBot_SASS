"""cm.chapote.fr : gardes communes des actions sur un commentaire (services/cm_inbox_actions.perform), appelées sans
passer par la route. Vraie base jetable ; aucune API externe."""
import uuid
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from src.core.time import utcnow
from src.models.cm import CmComment, InstagramAccount
from src.models.cm_admin import CmFeatureDefault
from src.models.user import User
from src.services import cm_flags
from src.services import cm_inbox as inbox
from src.services import cm_inbox_actions as actions
from src.services import cm_tenant
from src.services.rate_limit import RateLimiter


@pytest.fixture
def limiter(monkeypatch):
    """Limiteur neuf à chaque test (préfixe propre : Redis partagé ou mémoire du processus)."""
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    return lim


async def _drawer(db, username="ghosthands.music"):
    u = User(email=f"{uuid.uuid4().hex[:8]}@t.dev", hashed_password="x", is_active=True, email_verified=True, name="a")
    db.add(u)
    await db.flush()
    acc = InstagramAccount(owner_user_id=u.id, mode="routine", username=username)
    db.add(acc)
    await db.flush()
    return u, acc


def _c(u, acc, ext, author="lea", platform="instagram", **kw):
    return CmComment(owner_user_id=u.id, platform=platform, account_id=acc.id if acc else 1, external_id=ext,
                     text="Bravo", author=author, author_id=kw.pop("author_id", f"id-{author}"),
                     status=kw.pop("status", "new"), published_at=utcnow() - timedelta(minutes=5),
                     media_id="m1", **kw)


async def _add(db, *rows):
    db.add_all(rows)
    await db.commit()
    return rows


async def _refused(coro) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        await coro
    return e.value


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_never_flag_blocks_non_humans_only(pg_session, limiter):
    await pg_session.execute(delete(CmFeatureDefault).where(CmFeatureDefault.key == "flags"))
    pg_session.add(CmFeatureDefault(key="flags", enabled=True, updated_at=utcnow()))
    await cm_flags.ensure_system_flags(pg_session)
    u, acc = await _drawer(pg_session)
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    await cm_flags.set_flags(pg_session, x, [{"key": "spam"}], source="human", client=None, user_id=u.id)
    await pg_session.commit()
    t = await cm_tenant.tenant(pg_session, u, None)
    for kind in ("reply", "private_reply"):
        e = await _refused(actions.perform(pg_session, t, x, acc, kind, "Merci", actor=u.id, via="service"))
        assert e.status_code == 409 and e.detail["code"] == "reply_blocked_by_flag"
    assert x.pending_action is None and x.agent_action is None
    # Masquer reste permis à la routine ; répondre reste permis à une personne.
    got = await actions.perform(pg_session, t, x, acc, "hide", None, actor=u.id, via="service")
    assert got.pending_action["type"] == "hide" and got.agent_action == "hidden"
    (y,) = await _add(pg_session, _c(u, acc, "c2"))
    await cm_flags.set_flags(pg_session, y, [{"key": "spam"}], source="human", client=None, user_id=u.id)
    await pg_session.commit()
    got = await actions.perform(pg_session, t, y, acc, "reply", "  Restons polis  ", actor=u.id)
    assert got.pending_action["type"] == "reply" and got.pending_action["text"] == "Restons polis"
    assert "via" not in got.pending_action and got.agent_action is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_edit_right_empty_text_and_platform_without_inbox(pg_session, limiter):
    u, acc = await _drawer(pg_session)
    x, tk = await _add(pg_session, _c(u, acc, "c1"), _c(u, None, "t1", platform="tiktok"))
    t = await cm_tenant.tenant(pg_session, u, None)
    for kind in ("reply", "private_reply"):
        for text in (None, "", "   "):
            e = await _refused(actions.perform(pg_session, t, x, acc, kind, text, actor=u.id))
            assert e.status_code == 400 and e.detail == "Écrivez la réponse."
    # Le texte est contrôlé avant la plateforme ; sans boîte de réception : permission en attente « tiktok ».
    e = await _refused(actions.perform(pg_session, t, tk, None, "reply", " ", actor=u.id))
    assert e.status_code == 400
    # Compte introuvable (déconnecté) : même refus, avant tout appel à la plateforme.
    for c, kind, text in ((tk, "reply", "Merci"), (tk, "hide", None), (x, "reply", "Merci"), (x, "hide", None)):
        e = await _refused(actions.perform(pg_session, t, c, None, kind, text, actor=u.id))
        assert e.status_code == 403 and e.detail == inbox.pending("tiktok").detail
    viewer = await cm_tenant.tenant(pg_session, u, None)
    viewer.cm_role = "viewer"
    for kind in ("reply", "ignore", "contacted", "reopen"):
        e = await _refused(actions.perform(pg_session, viewer, x, acc, kind, "Merci", actor=u.id))
        assert e.status_code == 403
    await pg_session.refresh(x)
    assert x.status == "new" and x.pending_action is None and tk.pending_action is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reply_limiter_429(pg_session, monkeypatch):
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600))
    u, acc = await _drawer(pg_session)
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"))
    t = await cm_tenant.tenant(pg_session, u, None)
    assert (await actions.perform(pg_session, t, x, acc, "reply", "Merci", actor=u.id)).pending_action["type"] == "reply"
    e = await _refused(actions.perform(pg_session, t, y, acc, "hide", None, actor=u.id))
    assert e.status_code == 429 and e.detail == "Beaucoup de réponses d'un coup : réessayez dans un moment."
    assert y.pending_action is None
    # Les changements de statut ne consomment pas le limiteur.
    assert (await actions.perform(pg_session, t, y, acc, "contacted", None, actor=u.id)).status == "contacted"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_contacted_spreads_to_author_new_comments_on_same_account(pg_session, limiter):
    u, acc = await _drawer(pg_session)
    other = InstagramAccount(owner_user_id=u.id, mode="routine", username="easy.neuron")
    pg_session.add(other)
    await pg_session.flush()
    rows = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"), _c(u, acc, "c3", status="ignored"),
                      _c(u, acc, "c4", author="tom"), _c(u, other, "c5"),
                      _c(u, acc, "c6", author="lea.piano", author_id=None), _c(u, acc, "c7", author="lea.piano", author_id=None))
    t = await cm_tenant.tenant(pg_session, u, None)
    await actions.perform(pg_session, t, rows[0], acc, "contacted", None, actor=u.id)
    await actions.perform(pg_session, t, rows[5], acc, "contacted", None, actor=u.id)
    got = dict((await pg_session.execute(select(CmComment.external_id, CmComment.status)
                                         .execution_options(populate_existing=True))).all())
    assert got == {"c1": "contacted", "c2": "contacted", "c3": "ignored", "c4": "new", "c5": "new",
                   "c6": "contacted", "c7": "contacted"}
    assert (await actions.perform(pg_session, t, rows[0], acc, "reopen", None, actor=u.id)).status == "new"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_ignore_by_service_is_agent_skip_by_person_is_status(pg_session, limiter):
    u, acc = await _drawer(pg_session)
    x, y = await _add(pg_session, _c(u, acc, "c1"), _c(u, acc, "c2"))
    t = await cm_tenant.tenant(pg_session, u, None)
    got = await actions.perform(pg_session, t, x, acc, "ignore", None, actor=u.id, via="service")
    assert got.status == "new" and got.agent_action == "skipped" and got.agent_processed_by == inbox.agent_client()
    got = await actions.perform(pg_session, t, y, acc, "ignore", None, actor=u.id)
    assert got.status == "ignored" and got.agent_action is None
