"""Reconnecter un compte existant ne donne pas sa propriété (cm_access.set_connector) : un administrateur d'un
groupe partagé qui reconnecte le TikTok de la propriétaire ne peut pas ensuite le déplacer chez lui. DB réelle."""
from types import SimpleNamespace

import pytest

from src.cm.core import access as cm_access
from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.cm_rights import _shared
from helpers.tiktok import Client, _account, _state, _user, tiktok  # noqa: F401  (fixture)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_admin_reconnect_keeps_owner(pg_session, cmenv, tiktok):
    sophie = await _user(pg_session, "sophie@t.dev")
    karim = await _user(pg_session, "karim@t.dev")
    a1 = await _account(pg_session, owner=sophie, open_id="client-a")
    a1.connected_by_user_id = sophie.id
    await pg_session.commit()
    async with Client(pg_session) as c:
        ga = (await c.as_(sophie).post("/api/cm/groups", json={
            "name": "A", "accounts": [{"platform": "tiktok", "account_id": a1.id}]})).json()
        org = await _shared(c, sophie, karim, ga["id"], "admin")
        url = f"/api/cm/accounts/tiktok/{a1.id}/transfer"
        assert (await c.as_(karim).post(url, json={"org_id": org, "to_perso": True})).status_code == 403
        tiktok.open_id = "client-a"
        r = await c.as_(karim).post("/api/tiktok/oauth/exchange",
                                    json={"code": "ok", "state": _state(karim.id, org, grp=ga["id"])})
        assert r.status_code == 200, r.text
        await pg_session.refresh(a1)
        assert a1.connected_by_user_id == sophie.id
        assert (await c.as_(karim).post(url, json={"org_id": org, "to_perso": True})).status_code == 403


def test_set_connector_rules():
    me, other = SimpleNamespace(id=1), SimpleNamespace(id=2)
    editor = SimpleNamespace(cm_role="editor", role="member", account_ids=None)
    admin = SimpleNamespace(cm_role="admin", role="admin")
    acc = SimpleNamespace(id=5, connected_by_user_id=other.id)
    cm_access.set_connector(editor, "youtube", acc, me, is_new=False)
    assert acc.connected_by_user_id == other.id          # reconnexion : propriétaire gardé
    cm_access.set_connector(admin, "youtube", acc, me, is_new=False)
    assert acc.connected_by_user_id == me.id             # administratrice : devient la personne qui a connecté
    fresh = SimpleNamespace(id=6, connected_by_user_id=None)
    cm_access.set_connector(editor, "youtube", fresh, me, is_new=True)
    assert fresh.connected_by_user_id == me.id
    orphan = SimpleNamespace(id=7, connected_by_user_id=None)
    cm_access.set_connector(editor, "youtube", orphan, me, is_new=False)
    assert orphan.connected_by_user_id == me.id
