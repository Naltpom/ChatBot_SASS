"""cm.chapote.fr : ce dont la page Comptes et la fiche compte ont besoin.

- `can_manage` sur chaque compte : droits réservés au propriétaire du compte (déconnecter, changer de propriétaire,
  réglages de publication) = l'administrateur de l'espace, ou la personne qui l'a connecté (spec §1.7). La fiche
  n'affiche « Changer de propriétaire » et « Déconnecter » que dans ce cas ; le serveur refuse de toute façon.
- `can_reconnect` : la fiche ne propose « Reconnecter » que si le serveur accepte de lancer la connexion dans
  l'espace du compte (sinon « Demandez à X de le reconnecter »).
- l'e-mail d'une demande de reprise mène à la page Comptes (/comptes?demande=<id>), plus à /accounts.
"""
import pytest

from test_cm import cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _org, _state, _user, tiktok  # noqa: F401  (fixture)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_can_manage_is_the_account_owner(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    editor = await _user(pg_session, "editor@t.dev")
    viewer = await _user(pg_session, "viewer@t.dev")
    org = await _org(pg_session, boss, (editor, "member"), (viewer, "member"))
    by_boss = await _account(pg_session, org=org, by=boss, open_id="oid-boss")
    by_editor = await _account(pg_session, org=org, by=editor, open_id="oid-editor")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(boss).patch(f"/api/cm/team/{org.id}/members/viewer@t.dev", json={"role": "viewer", "group_ids": None})
        assert r.status_code == 200, r.text

        async def manage(user, scope=f"org_id={org.id}"):
            rows = (await c.as_(user).get(f"/api/cm/accounts?{scope}")).json()
            return {a["id"]: a["can_manage"] for a in rows}

        # L'administrateur de l'espace : tous ; celui qui a connecté le compte : le sien seulement ; un lecteur : aucun.
        assert await manage(boss) == {by_boss.id: True, by_editor.id: True}
        assert await manage(editor) == {by_boss.id: False, by_editor.id: True}
        assert await manage(viewer) == {by_boss.id: False, by_editor.id: False}
        # Même réponse dans la vue « Tous » (celle de la page Comptes).
        assert await manage(editor, "scope=all") == {by_boss.id: False, by_editor.id: True}
        # Le serveur applique la même règle.
        r = await c.as_(editor).post(f"/api/cm/accounts/tiktok/{by_boss.id}/transfer", json={"org_id": org.id, "to_email": "x@t.dev"})
        assert r.status_code == 403
        r = await c.as_(editor).post(f"/api/cm/accounts/tiktok/{by_editor.id}/transfer", json={"org_id": org.id, "to_email": "x@t.dev"})
        assert r.status_code == 200, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_can_reconnect_matches_oauth_start(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    editor = await _user(pg_session, "editor@t.dev")
    viewer = await _user(pg_session, "viewer@t.dev")
    org = await _org(pg_session, boss, (editor, "member"), (viewer, "member"))
    acc = await _account(pg_session, org=org, by=editor, open_id="oid-editor")
    await pg_session.commit()
    async with Client(pg_session) as c:
        for email, role in (("editor@t.dev", "editor"), ("viewer@t.dev", "viewer")):
            r = await c.as_(boss).patch(f"/api/cm/team/{org.id}/members/{email}", json={"role": role, "group_ids": None})
            assert r.status_code == 200, r.text
        seen = {}
        for u in (boss, editor, viewer):
            row = next(a for a in (await c.as_(u).get("/api/cm/accounts?scope=all")).json() if a["id"] == acc.id)
            start = await c.as_(u).post("/api/tiktok/oauth/start", json={"org_id": org.id, "app": "cm"})
            assert row["can_reconnect"] == (start.status_code == 200), (u.email, start.text)
            seen[u.email] = row["can_reconnect"]
        # L'éditeur qui l'a connecté en est propriétaire, mais la connexion dans l'espace reste à l'administrateur.
        assert seen == {"boss@t.dev": True, "editor@t.dev": False, "viewer@t.dev": False}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_request_email_links_to_the_accounts_page(pg_session, cmenv, tiktok, monkeypatch):
    sent = []
    monkeypatch.setattr("src.routers.cm_account_requests.send_account_email", lambda to, subject, text, **kw: sent.append(text))
    owner = await _user(pg_session, "owner@t.dev")
    me = await _user(pg_session, "me@t.dev")
    await _account(pg_session, owner=owner, open_id="oid-1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(me).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(me.id)})
        token = r.json()["detail"]["claim_token"]
        r = await c.as_(me).post("/api/cm/account-requests", json={"claim_token": token})
        assert r.status_code == 200, r.text
        rid = r.json()["request"]["id"]
        assert "espace" not in r.json()["message"]
    assert f"/comptes?demande={rid}\n" in sent[-1]
    assert "/accounts" not in sent[-1] and "espace" not in sent[-1]
