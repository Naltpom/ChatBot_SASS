"""Administration du stockage des médias de cm (cm/apps/admin/storage/service.py) : routes réservées aux admins de cm ;
quota par défaut et exceptions par personne (note, auteur, liste paginée) ; état global (espace, objets, plafond,
tiroirs presque pleins et pleins) ; courbes du journal par jour de Paris (ajouté, retiré, net, espace occupé en fin
de jour), globales ou pour une personne (avec les tiroirs des équipes dont elle est propriétaire) ; moyenne
mensuelle des dépôts par personne et par type de média ; aperçu de l'effet d'une baisse de quota. Vraie base
jetable."""
from datetime import datetime, time, timedelta, timezone

import pytest

from src.core.config import settings
from src.models.cm_media import CmMediaEvent, CmMediaObject, CmMediaStorage, CmMediaUserQuota
from src.cm.apps.admin.storage import service as adm

from helpers.cm_admin import _client, _user, db_app  # noqa: F401  (fixture)
from helpers.tiktok import _org

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

GB = 1024 ** 3
ROUTES = [("GET", "/api/cm/admin/storage", None),
          ("PUT", "/api/cm/admin/storage/default-quota", {"quota_bytes": GB}),
          ("GET", "/api/cm/admin/storage/quotas", None),
          ("GET", "/api/cm/admin/storage/quota-impact?quota_bytes=1", None),
          ("PUT", "/api/cm/admin/storage/quotas/1", {"quota_bytes": GB}),
          ("DELETE", "/api/cm/admin/storage/quotas/1", None),
          ("GET", "/api/cm/admin/storage/series", None),
          ("GET", "/api/cm/admin/storage/monthly", None)]


def _at(day, hour, minute=0):
    """Heure de Paris → UTC sans fuseau, comme les colonnes."""
    return datetime.combine(day, time(hour, minute), adm.PARIS).astimezone(timezone.utc).replace(tzinfo=None)


def _event(at, size, *, owner=None, org=None, kind=None, media="video"):
    return CmMediaEvent(owner_user_id=owner.id if owner else None, organization_id=org.id if org else None,
                        kind=kind or ("upload" if size > 0 else "delete"), bytes=size, media_type=media,
                        created_at=at)


async def test_storage_admin_is_for_cm_admins_only(db_app):
    member = await _user(db_app, "member@t.dev")
    await db_app.commit()
    async with _client(member) as c:
        for method, path, body in ROUTES:
            r = await c.request(method, path, json=body)
            assert r.status_code == 403 and r.json()["detail"] == "Réservé aux administrateurs", path


async def test_default_quota_exceptions_and_overview(db_app, monkeypatch):
    db = db_app
    monkeypatch.setattr(settings, "CM_MEDIA_GLOBAL_MAX_GB", 10)
    boss = await _user(db, "boss@t.dev", superadmin=True)
    lea = await _user(db, "lea@t.dev")
    others = [await _user(db, f"u{i:02d}@t.dev") for i in range(51)]
    db.add_all([CmMediaObject(owner_user_id=lea.id, role="main", key="media/lea/1", bytes=3 * GB),
                CmMediaObject(owner_user_id=lea.id, role="main", key="media/lea/2", bytes=GB,
                              deleted_at=datetime(2026, 1, 1)),
                CmMediaObject(owner_user_id=boss.id, role="main", key="media/boss/1", bytes=GB),
                CmMediaStorage(owner_user_id=lea.id, state="almost_full"),
                CmMediaStorage(owner_user_id=boss.id, state="full")])
    await db.commit()
    async with _client(boss) as c:
        st = (await c.get("/api/cm/admin/storage")).json()
        assert (st["store"], st["default_quota_bytes"], st["default_updated_by"]) == ("local", None, None)
        assert (st["used_bytes"], st["objects"], st["ceiling_bytes"], st["percent"]) == (4 * GB, 2, 10 * GB, 40.0)
        assert (st["drawers_almost_full"], st["drawers_full"], st["exceptions"]) == (1, 1, 0)
        # Quota par défaut : posé, puis 0 = sans limite ; négatif refusé.
        st = (await c.put("/api/cm/admin/storage/default-quota", json={"quota_bytes": 20 * GB})).json()
        assert st["default_quota_bytes"] == 20 * GB and st["default_updated_by"]["id"] == boss.id
        assert st["default_updated_at"].endswith("Z")
        assert (await c.put("/api/cm/admin/storage/default-quota", json={"quota_bytes": 0})).json()[
            "default_quota_bytes"] is None
        assert (await c.put("/api/cm/admin/storage/default-quota", json={"quota_bytes": -1})).status_code == 422
        # Exception d'une personne : note, auteur, octets de son tiroir.
        r = await c.put(f"/api/cm/admin/storage/quotas/{lea.id}", json={"quota_bytes": 50 * GB, "note": " Studio "})
        assert r.status_code == 200, r.text
        got = r.json()
        assert (got["user_id"], got["quota_bytes"], got["unlimited"], got["note"], got["used_bytes"]) == \
            (lea.id, 50 * GB, False, "Studio", 3 * GB)
        assert got["set_by"]["email"] == "boss@t.dev" and got["updated_at"].endswith("Z")
        assert (await c.put(f"/api/cm/admin/storage/quotas/{lea.id}", json={"quota_bytes": 0})).json()["unlimited"]
        assert (await c.put("/api/cm/admin/storage/quotas/999999", json={"quota_bytes": GB})).status_code == 404
        for u in others:
            assert (await c.put(f"/api/cm/admin/storage/quotas/{u.id}", json={"quota_bytes": GB})).status_code == 200
        # Liste : 50 par page, triée par adresse, recherche.
        page = (await c.get("/api/cm/admin/storage/quotas")).json()
        assert (page["total"], page["limit"], len(page["items"])) == (52, 50, 50)
        assert page["items"][0]["email"] == "lea@t.dev"
        rest = (await c.get("/api/cm/admin/storage/quotas?offset=50")).json()
        assert [i["email"] for i in rest["items"]] == ["u49@t.dev", "u50@t.dev"]
        assert [i["user_id"] for i in (await c.get("/api/cm/admin/storage/quotas?q=LEA")).json()["items"]] == [lea.id]
        assert (await c.get("/api/cm/admin/storage")).json()["exceptions"] == 52
        # Retrait : la personne revient au défaut.
        assert (await c.delete(f"/api/cm/admin/storage/quotas/{lea.id}")).json() == {"deleted": True}
        assert (await c.delete(f"/api/cm/admin/storage/quotas/{lea.id}")).status_code == 404
    assert await db.get(CmMediaUserQuota, lea.id) is None


async def test_daily_series_global_and_for_a_person(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    lea = await _user(db, "lea@t.dev")
    max_ = await _user(db, "max@t.dev")
    team = await _org(db, lea)
    today = adm.today_paris()
    d0, d1, d2 = today - timedelta(days=2), today - timedelta(days=1), today
    db.add_all([
        _event(_at(today - timedelta(days=30), 12), 1000, owner=lea),          # avant la période : cumul de départ
        _event(_at(d0, 0, 10), 500, owner=lea),                                # juste après minuit de Paris
        _event(_at(d0 - timedelta(days=1), 23, 50), 7, owner=lea),             # veille, juste avant minuit
        _event(_at(d1, 9), -200, owner=lea, kind="rotate"),
        _event(_at(d1, 10), 300, org=team),                                    # équipe de Léa : comptée chez elle
        _event(_at(d1, 11), 4000, owner=max_),
        _event(_at(d2, 8), -4000, owner=max_),
    ])
    await db.commit()
    async with _client(boss) as c:
        r = await c.get(f"/api/cm/admin/storage/series?start={d0}&end={d2}&user_id={lea.id}")
        assert r.status_code == 200, r.text
        got = r.json()
        assert (got["start"], got["end"], got["user_id"], got["start_total_bytes"]) == \
            (d0.isoformat(), d2.isoformat(), lea.id, 1007)
        assert [(x["day"], x["added_bytes"], x["removed_bytes"], x["net_bytes"], x["total_bytes"]) for x in got["days"]] \
            == [(d0.isoformat(), 500, 0, 500, 1507), (d1.isoformat(), 300, 200, 100, 1607),
                (d2.isoformat(), 0, 0, 0, 1607)]
        everyone = (await c.get(f"/api/cm/admin/storage/series?start={d0}&end={d2}")).json()["days"]
        assert [(x["added_bytes"], x["removed_bytes"], x["total_bytes"]) for x in everyone] == \
            [(500, 0, 1507), (4300, 200, 5607), (0, 4000, 1607)]
        default = (await c.get("/api/cm/admin/storage/series")).json()
        assert len(default["days"]) == adm.SERIES_DEFAULT_DAYS and default["end"] == today.isoformat()
        assert default["days"][-1]["total_bytes"] == 1607
        assert len((await c.get("/api/cm/admin/storage/series?days=7")).json()["days"]) == 7
        for query in (f"start={d2}&end={d0}", f"end={today + timedelta(days=1)}",
                      f"start={today - timedelta(days=adm.SERIES_MAX_DAYS)}&end={today}"):
            assert (await c.get(f"/api/cm/admin/storage/series?{query}")).status_code == 400, query
        assert (await c.get("/api/cm/admin/storage/series?days=0")).status_code == 422


async def test_monthly_deposits_per_person_and_media_type(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    lea = await _user(db, "lea@t.dev")
    max_ = await _user(db, "max@t.dev")
    team = await _org(db, lea)
    today = adm.today_paris()
    month = today.replace(day=1)
    db.add_all([
        _event(_at(month, 9), 600, owner=lea),
        _event(_at(month, 10), 400, org=team),
        _event(_at(month, 11), 1000, owner=max_),
        _event(_at(month, 12), 50, owner=max_, media="image"),
        _event(_at(month, 13), -1000, owner=max_),                             # retrait : pas un dépôt
        _event(_at(month, 14), 999, owner=max_, kind="migrate"),               # migration : pas un dépôt
    ])
    await db.commit()
    key = today.strftime("%Y-%m")
    async with _client(boss) as c:
        got = (await c.get("/api/cm/admin/storage/monthly")).json()
        assert got["end"] == key and len(got["items"]) == 2
        assert [(i["month"], i["media_type"], i["bytes"], i["persons"], i["average_bytes"]) for i in got["items"]] == \
            [(key, "image", 50, 1, 50), (key, "video", 2000, 2, 1000)]
        mine = (await c.get(f"/api/cm/admin/storage/monthly?months=1&user_id={lea.id}")).json()
        assert (mine["start"], mine["user_id"]) == (key, lea.id)
        assert [(i["media_type"], i["bytes"], i["persons"]) for i in mine["items"]] == [("video", 1000, 1)]
        assert (await c.get("/api/cm/admin/storage/monthly?months=37")).status_code == 422


async def test_quota_impact_counts_drawers_over_and_bytes_beyond(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    lea, max_, vip = await _user(db, "lea@t.dev"), await _user(db, "max@t.dev"), await _user(db, "vip@t.dev")
    team = await _org(db, lea)
    db.add_all([CmMediaObject(owner_user_id=lea.id, role="main", key="media/lea/1", bytes=3 * GB),
                CmMediaObject(organization_id=team.id, role="main", key="media/team/1", bytes=5 * GB),
                CmMediaObject(owner_user_id=max_.id, role="main", key="media/max/1", bytes=GB),
                CmMediaObject(owner_user_id=max_.id, role="main", key="media/max/2", bytes=4 * GB,
                              deleted_at=datetime(2026, 1, 1)),
                CmMediaObject(owner_user_id=vip.id, role="main", key="media/vip/1", bytes=9 * GB),
                CmMediaObject(role="main", key="media/anonyme/1", bytes=9 * GB),
                CmMediaUserQuota(user_id=vip.id, quota_bytes=50 * GB)])
    await db.commit()
    async with _client(boss) as c:
        got = (await c.get("/api/cm/admin/storage/quota-impact", params={"quota_bytes": 2 * GB})).json()
        assert got == {"quota_bytes": 2 * GB, "user_id": None, "drawers": 3, "drawers_over": 2,
                       "bytes_over": 4 * GB, "notice_days": 30}
        got = (await c.get("/api/cm/admin/storage/quota-impact",
                           params={"quota_bytes": 4 * GB, "user_id": lea.id})).json()
        assert (got["user_id"], got["drawers"], got["drawers_over"], got["bytes_over"]) == (lea.id, 2, 1, GB)
        got = (await c.get("/api/cm/admin/storage/quota-impact", params={"quota_bytes": 0})).json()
        assert (got["quota_bytes"], got["drawers_over"], got["bytes_over"]) == (None, 0, 0)
        assert (await c.get("/api/cm/admin/storage/quota-impact")).status_code == 422
