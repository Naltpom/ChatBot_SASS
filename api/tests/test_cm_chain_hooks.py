"""Chain Maker, webhooks entrants et secrets du tiroir : tables cm_chain_hooks, cm_chain_hook_calls et
cm_chain_secrets. Vraie base jetable."""
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from src.models.cm_chain import CmChainHook, CmChainHookCall, CmChainRule, CmChainRun, CmChainSecret
from src.models.user import Organization, User

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


async def _user(db, email: str) -> User:
    u = User(email=email, hashed_password="x", name="Test", is_active=True)
    db.add(u)
    await db.flush()
    return u


async def _rule(db, owner: User) -> CmChainRule:
    rule = CmChainRule(owner_user_id=owner.id, title="Bouton du Stream Deck", definition={})
    db.add(rule)
    await db.flush()
    return rule


async def _hook(db, rule: CmChainRule, public_id: str = "pub-1") -> CmChainHook:
    hook = CmChainHook(rule_id=rule.id, public_id=public_id, token_hash="0" * 64, secret_enc="chiffré")
    db.add(hook)
    await db.flush()
    return hook


async def _count(db, model) -> int:
    return await db.scalar(select(func.count()).select_from(model))


async def test_hook_defaults(pg_session):
    hook = await _hook(pg_session, await _rule(pg_session, await _user(pg_session, "a@example.test")))
    await pg_session.refresh(hook)
    assert hook.mode == "token" and hook.enabled is True and hook.created_at is not None
    assert hook.rotated_at is None and hook.last_called_at is None


async def test_deleting_the_rule_deletes_its_hook_and_calls(pg_session):
    rule = await _rule(pg_session, await _user(pg_session, "a@example.test"))
    hook = await _hook(pg_session, rule)
    pg_session.add_all([CmChainHookCall(hook_id=hook.id, status=202, bytes=12, nonce="evt-1"),
                        CmChainHookCall(hook_id=hook.id, status=404)])
    await pg_session.commit()

    await pg_session.execute(delete(CmChainRule).where(CmChainRule.id == rule.id))
    await pg_session.commit()

    assert await _count(pg_session, CmChainHook) == 0
    assert await _count(pg_session, CmChainHookCall) == 0


async def test_deleting_the_run_keeps_the_call(pg_session):
    rule = await _rule(pg_session, await _user(pg_session, "a@example.test"))
    hook = await _hook(pg_session, rule)
    run = CmChainRun(rule_id=rule.id, rule_version=1, owner_user_id=rule.owner_user_id,
                     trigger_key="chain.hook.received", source_key="event:1")
    pg_session.add(run)
    await pg_session.flush()
    call = CmChainHookCall(hook_id=hook.id, status=202, run_id=run.id)
    pg_session.add(call)
    await pg_session.commit()

    await pg_session.execute(delete(CmChainRun).where(CmChainRun.id == run.id))
    await pg_session.commit()
    await pg_session.refresh(call)
    assert call.run_id is None


async def test_one_hook_per_rule(pg_session):
    rule = await _rule(pg_session, await _user(pg_session, "a@example.test"))
    await _hook(pg_session, rule)
    with pytest.raises(IntegrityError):
        async with pg_session.begin_nested():
            await _hook(pg_session, rule, public_id="pub-2")


async def test_public_id_is_unique(pg_session):
    owner = await _user(pg_session, "a@example.test")
    await _hook(pg_session, await _rule(pg_session, owner))
    other = await _rule(pg_session, owner)
    with pytest.raises(IntegrityError):
        async with pg_session.begin_nested():
            await _hook(pg_session, other)


async def test_same_nonce_twice_on_a_hook_is_refused(pg_session):
    owner = await _user(pg_session, "a@example.test")
    hook = await _hook(pg_session, await _rule(pg_session, owner))
    other = await _hook(pg_session, await _rule(pg_session, owner), public_id="pub-2")
    pg_session.add(CmChainHookCall(hook_id=hook.id, status=202, nonce="evt-1"))
    await pg_session.flush()

    with pytest.raises(IntegrityError):
        async with pg_session.begin_nested():
            pg_session.add(CmChainHookCall(hook_id=hook.id, status=202, nonce="evt-1"))
            await pg_session.flush()

    pg_session.add_all([CmChainHookCall(hook_id=other.id, status=202, nonce="evt-1"),
                        CmChainHookCall(hook_id=hook.id, status=401),
                        CmChainHookCall(hook_id=hook.id, status=401)])
    await pg_session.flush()
    assert await _count(pg_session, CmChainHookCall) == 4


async def test_secret_name_is_unique_per_drawer(pg_session):
    alice = await _user(pg_session, "alice@example.test")
    bob = await _user(pg_session, "bob@example.test")
    org = Organization(name="Org", owner_user_id=alice.id)
    other_org = Organization(name="Autre", owner_user_id=bob.id)
    pg_session.add_all([org, other_org])
    await pg_session.flush()
    pg_session.add_all([CmChainSecret(owner_user_id=alice.id, name="discord", value_enc="a"),
                        CmChainSecret(owner_user_id=bob.id, name="discord", value_enc="b"),
                        CmChainSecret(organization_id=org.id, name="discord", value_enc="c"),
                        CmChainSecret(organization_id=other_org.id, name="discord", value_enc="d")])
    await pg_session.flush()

    for duplicate in (CmChainSecret(owner_user_id=alice.id, name="discord", value_enc="e"),
                      CmChainSecret(organization_id=org.id, name="discord", value_enc="f")):
        with pytest.raises(IntegrityError):
            async with pg_session.begin_nested():
                pg_session.add(duplicate)
                await pg_session.flush()
    assert await _count(pg_session, CmChainSecret) == 4


async def test_secret_needs_exactly_one_drawer(pg_session):
    alice = await _user(pg_session, "alice@example.test")
    org = Organization(name="Org", owner_user_id=alice.id)
    pg_session.add(org)
    await pg_session.flush()
    for bad in (CmChainSecret(name="discord", value_enc="a"),
                CmChainSecret(owner_user_id=alice.id, organization_id=org.id, name="discord", value_enc="a")):
        with pytest.raises(IntegrityError):
            async with pg_session.begin_nested():
                pg_session.add(bad)
                await pg_session.flush()
