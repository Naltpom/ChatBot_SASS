"""cm.chapote.fr : déconnecter garde le compte, « Supprimer les données » l'efface (services/cm_account_data.py).

- Déconnecter : jetons supprimés, le compte reste (statut « disconnected », dans ses groupes), son planning à venir
  passe en attente et reprend à la reconnexion dans le même espace.
- Reconnexion depuis un autre espace de la personne alors que le compte y est gardé déconnecté : refus 409
  `account_disconnected_elsewhere` (plus de deuxième ligne, plus de groupe « fantôme »).
- Supprimer les données : publications à venir ou toutes, groupe vidé supprimé, Drive seulement sur case cochée
  avec un code reçu par e-mail.
"""
from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import T_CANCELLED, T_PUBLISHED, T_SCHEDULED, CmGroup, CmGroupAccount, CmPost, CmTarget
from src.models.tiktok import TikTokAccount
from src.services import cm_account_data
from test_cm import cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _account, _org, _state, _user, tiktok  # noqa: F401  (fixture)


async def _post(db, org, acc, *, when, status=T_SCHEDULED, other=None, archive=None):
    post = CmPost(organization_id=org.id, title=f"Vidéo {when.isoformat()}", caption="Légende", video_size=10,
                  status="READY", archive=archive, archive_state="ok" if archive else None)
    db.add(post)
    await db.flush()
    db.add(CmTarget(post_id=post.id, platform="tiktok", account_id=acc.id, scheduled_at=when, status=status, options={}))
    if other is not None:
        db.add(CmTarget(post_id=post.id, platform="tiktok", account_id=other.id, scheduled_at=when,
                        status=T_SCHEDULED, options={}))
    await db.flush()
    return post


async def _status(c, user, org, acc_id):
    rows = (await c.as_(user).get(f"/api/cm/accounts?org_id={org.id}&disconnected=1")).json()
    return next((a["status"] for a in rows if a["id"] == acc_id), None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_disconnect_keeps_account_groups_and_planning(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss)
    group = CmGroup(organization_id=org.id, name="Musique")
    pg_session.add(group)
    await pg_session.flush()
    pg_session.add(CmGroupAccount(group_id=group.id, platform="tiktok", account_id=acc.id))
    post = await _post(pg_session, org, acc, when=utcnow() + timedelta(days=1))
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert await _status(c, boss, org, acc.id) == "connected"
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc.id}")).status_code == 200
        # Anciens clients (sans disconnected=1) : le compte n'apparaît plus, comme avant.
        old = (await c.as_(boss).get(f"/api/cm/accounts?org_id={org.id}")).json()
        assert all(a["id"] != acc.id for a in old)
        assert await _status(c, boss, org, acc.id) == "disconnected"
        groups = (await c.as_(boss).get(f"/api/cm/groups?org_id={org.id}")).json()
        assert groups[0]["accounts"] == []          # rien ne publie dessus
        assert groups[0]["disconnected_accounts"] == [{"platform": "tiktok", "id": acc.id}]
        # Modifier le groupe sans lui (il n'est pas proposé) ne l'en retire pas.
        r = await c.as_(boss).patch(f"/api/cm/groups/{group.id}?org_id={org.id}", json={"accounts": []})
        assert r.status_code == 200, r.text
        assert (await pg_session.execute(select(CmGroupAccount).where(CmGroupAccount.group_id == group.id))).scalar_one()
        target = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalar_one()
        await pg_session.refresh(target)
        assert target.status == T_CANCELLED and target.fail_reason == cm_account_data.DISCONNECTED
        # Reconnexion dans le même espace : même ligne, planning repris.
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id, org.id)})
        assert r.status_code == 200, r.text
        assert r.json()["account"]["id"] == acc.id
        await pg_session.refresh(target)
        assert target.status == T_SCHEDULED and target.fail_reason is None
        assert await _status(c, boss, org, acc.id) == "connected"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_status_expired_and_reconnect_elsewhere_refused(pg_session, cmenv, tiktok):
    boss = await _user(pg_session, "boss@t.dev")
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss, needs_reconnect=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert await _status(c, boss, org, acc.id) == "expired"
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc.id}")).status_code == 200
        # Depuis l'espace perso : refus, avec l'espace où le reprendre.
        r = await c.as_(boss).post("/api/tiktok/oauth/exchange", json={"code": "ok", "state": _state(boss.id)})
        assert r.status_code == 409, r.text
        detail = r.json()["detail"]
        assert detail["code"] == "account_disconnected_elsewhere" and detail["org_id"] == org.id
    rows = (await pg_session.execute(select(TikTokAccount))).scalars().all()
    assert [r.id for r in rows] == [acc.id]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erase_future_only_keeps_history_and_drops_empty_group(pg_session, cmenv, tiktok, monkeypatch):
    sent = []
    monkeypatch.setattr("src.services.email_service.send_account_email", lambda to, subject, text, **kw: sent.append(subject))
    boss = await _user(pg_session, "boss@t.dev")
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss)
    other = await _account(pg_session, org=org, by=boss, open_id="oid-other")
    solo, shared = CmGroup(organization_id=org.id, name="Solo"), CmGroup(organization_id=org.id, name="Deux")
    pg_session.add_all([solo, shared])
    await pg_session.flush()
    pg_session.add_all([CmGroupAccount(group_id=solo.id, platform="tiktok", account_id=acc.id),
                        CmGroupAccount(group_id=shared.id, platform="tiktok", account_id=acc.id),
                        CmGroupAccount(group_id=shared.id, platform="tiktok", account_id=other.id)])
    future = await _post(pg_session, org, acc, when=utcnow() + timedelta(days=2))
    common = await _post(pg_session, org, acc, when=utcnow() + timedelta(days=3), other=other)
    past = await _post(pg_session, org, acc, when=utcnow() - timedelta(days=3), status=T_PUBLISHED)
    await pg_session.commit()
    ids = (acc.id, future.id, common.id, past.id, solo.id, shared.id)
    other_id = other.id
    async with Client(pg_session) as c:
        # Compte encore connecté : refusé.
        r = await c.as_(boss).post(f"/api/cm/accounts/tiktok/{ids[0]}/erase?org_id={org.id}", json={"posts": "future"})
        assert r.status_code == 409
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{ids[0]}")).status_code == 200
        r = await c.as_(boss).get(f"/api/cm/accounts/tiktok/{ids[0]}/erase?org_id={org.id}&posts=future")
        assert r.status_code == 200, r.text
        p = r.json()
        assert p["counts"]["future"] == 2 and p["counts"]["all"] == 3
        assert p["counts"]["posts_deleted"] == 1 and p["counts"]["posts_kept_for_others"] == 1
        assert {g["name"]: g["deleted"] for g in p["groups"]} == {"Solo": True, "Deux": False}
        url = f"/api/cm/accounts/tiktok/{ids[0]}/erase?org_id={org.id}"
        # Irréversible : jamais sans le code reçu par e-mail.
        r = await c.as_(boss).post(url, json={"posts": "future"})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "verification_required"
        ticket = (await c.as_(boss).post(url.replace("/erase?", "/erase/code?"))).json()["ticket"]
        r = await c.as_(boss).post(url, json={"posts": "future", "ticket": ticket, "code": sent[-1].rsplit(" ", 1)[-1]})
        assert r.status_code == 200, r.text
        assert r.json()["groups_deleted"] == ["Solo"]
    pg_session.expire_all()
    assert await pg_session.get(TikTokAccount, ids[0]) is None
    assert await pg_session.get(CmPost, ids[1]) is None                 # à venir, seul compte : supprimée
    kept = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == ids[2]))).scalars().all()
    assert [t.account_id for t in kept] == [other_id]                    # commune : l'autre compte la garde
    assert await pg_session.get(CmPost, ids[3]) is not None              # historique gardé
    assert await pg_session.get(CmGroup, ids[4]) is None                 # groupe vidé : supprimé
    assert await pg_session.get(CmGroup, ids[5]) is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_erase_drive_needs_email_code(pg_session, cmenv, tiktok, monkeypatch):
    sent, trashed = [], []
    monkeypatch.setattr("src.services.email_service.send_account_email", lambda to, subject, text, **kw: sent.append(subject))

    async def fake_token():
        return "robot-token"

    async def fake_trash(token, fid):
        trashed.append(fid)
    monkeypatch.setattr("src.services.gdrive_service.access_token", fake_token)
    monkeypatch.setattr("src.services.gdrive_service.trash", fake_trash)
    boss = await _user(pg_session, "boss@t.dev")
    intruder = await _user(pg_session, "intruder@t.dev")
    org = await _org(pg_session, boss)
    acc = await _account(pg_session, org=org, by=boss)
    archive = {"via": "robot", "folder_id": "F", "video_id": "V", "video_ours": True, "cover_id": "C",
               "cover_ours": True, "caption_id": "T", "caption_ours": False}
    await _post(pg_session, org, acc, when=utcnow() - timedelta(days=1), status=T_PUBLISHED, archive=archive)
    await pg_session.commit()
    acc_id = acc.id
    async with Client(pg_session) as c:
        assert (await c.as_(boss).delete(f"/api/tiktok/accounts/{acc_id}")).status_code == 200
        base = f"/api/cm/accounts/tiktok/{acc_id}/erase?org_id={org.id}"
        p = (await c.as_(boss).get(base.replace("?", "?posts=all&"))).json()
        # Seuls les fichiers rangés par Chapote (la légende ne l'est pas ici).
        assert p["drive"][0]["files"] == [{"kind": "video", "label": "Vidéo"}, {"kind": "cover", "label": "Couverture"}]
        assert (await c.as_(intruder).get(base)).status_code in (403, 404)
        r = await c.as_(boss).post(base, json={"posts": "all", "drive": True})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "verification_required"
        r = await c.as_(boss).post(base.replace("/erase?", "/erase/code?"))
        assert r.status_code == 200, r.text
        ticket = r.json()["ticket"]
        code = sent[-1].rsplit(" ", 1)[-1]
        r = await c.as_(boss).post(base, json={"posts": "all", "drive": True, "ticket": ticket, "code": "000000" if code != "000000" else "111111"})
        assert r.status_code == 400
        assert trashed == []
        r = await c.as_(boss).post(base, json={"posts": "all", "drive": True, "ticket": ticket, "code": code})
        assert r.status_code == 200, r.text
        assert r.json()["drive_files_trashed"] == 2 and sorted(trashed) == ["C", "V"]
