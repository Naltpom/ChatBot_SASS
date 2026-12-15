"""cm.chapote.fr : ce dont la page Comptes et la fiche compte ont besoin.

- `can_manage` sur chaque compte : droits réservés au propriétaire du compte (déconnecter, changer de propriétaire,
  réglages de publication) = la personne à qui est le tiroir (docs/CM_FUSION_SPEC.md, « Connexion d'un compte »). La fiche
  n'affiche « Changer de propriétaire » et « Déconnecter » que dans ce cas ; le serveur refuse de toute façon.
- `can_reconnect` : la fiche ne propose « Reconnecter » que si le serveur accepte de lancer la connexion dans
  le tiroir du compte (sinon « Demandez à X de le reconnecter »).
- l'e-mail d'une demande de reprise mène à la page Comptes (/comptes?demande=<id>), plus à /accounts.
"""
import pytest

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _shared_group, _state, _user, tiktok  # noqa: F401  (fixture)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_can_manage_is_the_account_owner(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    editor = await _user(pg_session, "editor@t.dev")
    viewer = await _user(pg_session, "viewer@t.dev")
    by_boss = await _account(pg_session, owner=boss, open_id="oid-boss")
    by_editor = await _account(pg_session, owner=boss, by=editor, open_id="oid-editor")   # connecté dans son groupe
    await _shared_group(pg_session, boss, editor, by_boss, by_editor, role="admin")
    await _shared_group(pg_session, boss, viewer, by_boss, by_editor, role="viewer")
    await pg_session.commit()
    async with Client(pg_session) as c:
        async def manage(user, scope=""):
            rows = (await c.as_(user).get(f"/api/cm/accounts?{scope}")).json()
            return {a["id"]: a["can_manage"] for a in rows}

        # Le propriétaire du tiroir : tous ; l'admin du groupe, même pour le compte qu'il y a connecté : aucun ; un
        # lecteur : aucun.
        assert await manage(boss) == {by_boss.id: True, by_editor.id: True}
        assert await manage(editor, f"org_id={-boss.id}") == {by_boss.id: False, by_editor.id: False}
        assert await manage(viewer, f"org_id={-boss.id}") == {by_boss.id: False, by_editor.id: False}
        # Même réponse dans la vue « Tous » (celle de la page Comptes).
        assert await manage(editor, "scope=all") == {by_boss.id: False, by_editor.id: False}
        # Le serveur applique la même règle.
        for acc in (by_boss, by_editor):
            r = await c.as_(editor).post(f"/api/cm/accounts/tiktok/{acc.id}/transfer", json={"org_id": -boss.id, "to_email": "x@t.dev"})
            assert r.status_code == 403
        r = await c.as_(boss).post(f"/api/cm/accounts/tiktok/{by_editor.id}/transfer", json={"to_email": "x@t.dev"})
        assert r.status_code == 200, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_can_reconnect_matches_oauth_start(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    editor = await _user(pg_session, "editor@t.dev")
    viewer = await _user(pg_session, "viewer@t.dev")
    acc = await _account(pg_session, owner=boss, by=editor, open_id="oid-editor")
    await _shared_group(pg_session, boss, editor, acc, role="admin")
    await _shared_group(pg_session, boss, viewer, acc, role="viewer")
    await pg_session.commit()
    tiktok.open_id = "oid-editor"
    async with Client(pg_session) as c:
        seen = {}
        for u in (editor, viewer, boss):
            row = next(a for a in (await c.as_(u).get("/api/cm/accounts?scope=all")).json() if a["id"] == acc.id)
            # Une connexion depuis cm arrive toujours dans le tiroir de la personne (sauf groupe visé) : seul le
            # propriétaire du tiroir du compte le retrouve ainsi ; les autres se voient répondre qu'il est déjà relié.
            assert (await c.as_(u).post("/api/tiktok/oauth/start", json={"org_id": row["org_id"], "app": "cm"})).status_code == 200
            r = await c.as_(u).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(u.id, app="cm")})
            assert row["can_reconnect"] == (r.status_code == 200 and r.json()["account"]["id"] == acc.id), (u.email, r.text)
            seen[u.email] = row["can_reconnect"]
        # L'admin du groupe qui l'a connecté n'en est pas propriétaire : la connexion reste à la propriétaire du tiroir.
        assert seen == {"boss@t.dev": True, "editor@t.dev": False, "viewer@t.dev": False}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_request_email_links_to_the_accounts_page(pg_session, cmenv, tiktok, monkeypatch):
    sent = []
    monkeypatch.setattr("src.cm.apps.espace.account_requests.router.send_account_email", lambda to, subject, text, **kw: sent.append(text))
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
