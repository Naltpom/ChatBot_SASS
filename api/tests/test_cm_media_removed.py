"""cm.chapote.fr : stockage Chapote par défaut et Drive facultatif. Nouveau tiroir : stockage `chapote` (jamais
`missing`), aucune option Drive (403 `drive_closed` pour relier un Drive ou un dossier, ou régler un Drive) ; tiroir
qui a déjà un Drive (lien même retiré, ou dossier de bibliothèque) : options gardées (sans lien actif, régler le
Drive demande de le reconnecter : 409 `drive_reconnect`). Média retiré par la rotation : `media_removed` dans la
publication et le calendrier, relance, ajout de plateformes, envoi immédiat et téléchargement refusés (409
`media_removed`, message selon la nature), redépôt de la vidéo qui rend tout possible (publication vidéo
seulement). Prochains médias de la rotation dans le stockage du tiroir, seulement presque plein ou plein. Vraie base
jetable, aucun réseau."""
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import POST_READY, T_FAILED, T_PUBLISHED, CmDriveLink, CmPost, CmSource, CmTarget
from src.models.cm_media import CmMediaObject, CmMediaUserQuota
from src.services import cm_media_quota
from src.services.crypto import encrypt_secret

from helpers.cm import _ig_routine, _send, cmenv  # noqa: F401  (fixture)
from helpers.cm_archive import _post, wdrive  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user, mp4_bytes

DRIVE_ROUTES = (("/api/cm/drive/oauth/start", {}), ("/api/cm/drive/storages", {"from_id": 1, "name": "Kiwi"}),
                ("/api/cm/sources", {"url": "https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUv"}))


async def _closed(h) -> list[int]:
    out = []
    for path, body in DRIVE_ROUTES:
        r = await h.post(path, json=body)
        out.append(r.status_code if r.status_code != 403 or r.json()["detail"]["code"] != "drive_closed" else 0)
    return out


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_new_drawer_has_chapote_storage_and_no_drive(pg_session, cmenv, wdrive):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        sp = (await h.get("/api/cm/spaces")).json()[0]["storage"]
        st = (await h.get("/api/cm/drive/storage")).json()
        for got in (sp, st):
            assert (got["provider"], got["state"], got["quota_bytes"], got["unlimited"], got["drive_available"]) == \
                ("chapote", "ok", None, True, False)
            assert got["used_bytes"] == 0 and got["rotation_next"] == []
        assert st["storages"] == [] and sp["count"] == 0
        assert await _closed(h) == [0, 0, 0]
        r = await h.put("/api/cm/drive/storage", json={"quota_gb": 1, "retention": "keep"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "drive_closed"


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["revoked_link", "source"])
async def test_drawer_that_had_a_drive_keeps_it(pg_session, cmenv, wdrive, kind):
    u = await _user(pg_session, "a@t.dev")
    if kind == "revoked_link":
        pg_session.add(CmDriveLink(owner_user_id=u.id, refresh_token_enc=encrypt_secret("1//refresh"),
                                   email="a@gmail.test", revoked_at=utcnow()))
    else:
        pg_session.add(CmSource(owner_user_id=u.id, folder_id="1AncienDossier", name="Ancien", role="reader"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        sp = (await h.get("/api/cm/spaces")).json()[0]["storage"]
        assert (sp["provider"], sp["state"], sp["drive_available"]) == ("chapote", "ok", True)
        assert (await h.get("/api/cm/drive/storages")).json()["storages"] == []
        assert 0 not in await _closed(h)
        r = await h.put("/api/cm/drive/storage", json={"quota_gb": 1, "retention": "keep"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "drive_reconnect"
        assert r.json()["detail"]["message"] == "Aucun Drive relié : reconnectez votre Drive pour régler son stockage."


async def _removed_post(pg_session, h, u):
    ig = await _ig_routine(pg_session, owner=u)
    other = await _ig_routine(pg_session, owner=u, username="kiwi.signal")
    await pg_session.commit()
    pid = await _post(h, ig, mp4_bytes(30_000), "kiwi/rotation")
    post = await pg_session.get(CmPost, pid)
    t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
    t.status, t.error_message = T_FAILED, "Refusée par Instagram."
    post.media_path, post.media_removed_at, post.media_removed_reason = None, utcnow(), "rotation"
    await pg_session.commit()
    return post, t, other


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_removed_media_blocks_actions_until_reuploaded(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        post, t, other = await _removed_post(pg_session, h, u)
        got = (await h.get(f"/api/cm/posts/{post.id}")).json()
        assert got["media_removed"]["reason"] == "rotation" and got["media_removed"]["at"]
        assert (got["can_retry"], got["can_add_targets"], got["can_download"], got["blocked_reason"]) == \
            (False, False, False, "media_removed")
        cal = (await h.get("/api/cm/calendar")).json()
        item = next(i for i in cal["items"] if i["kind"] == "target" and i.get("post_id") == post.id)
        assert item["media_removed"]["reason"] == "rotation"
        refused = [
            await h.post(f"/api/cm/targets/{t.id}/retry", json={}),
            await h.post(f"/api/cm/posts/{post.id}/targets",
                         json={"targets": [{"platform": "instagram", "account_id": other.id, "options": {}}]}),
            await h.post(f"/api/cm/posts/{post.id}/download-link?kind=video"),
        ]
        for r in refused:
            assert r.status_code == 409 and r.json()["detail"]["code"] == "media_removed", r.text
            assert r.json()["detail"]["message"] == "Média supprimé : redéposez la vidéo pour la réutiliser."
        h.headers["X-Chapote-Lang"] = "en"
        r = await h.post(f"/api/cm/targets/{t.id}/retry", json={})
        assert r.json()["detail"]["message"] == "Media removed: upload the video again to reuse it."
        del h.headers["X-Chapote-Lang"]
        t.status = "SCHEDULED"
        await pg_session.commit()
        r = await h.post(f"/api/cm/targets/{t.id}/publish-now")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "media_removed"
        t.status = T_FAILED
        await pg_session.commit()

        # Redépôt du fichier : plus rien n'est bloqué, la relance repart.
        data = mp4_bytes(30_000)
        r = await h.put(f"/api/cm/posts/{post.id}/video", json={"video_size": len(data)})
        assert r.status_code == 200, r.text
        for i in range(0, len(data), 1024):
            assert (await h.put(f"/api/cm/posts/{post.id}/video/parts/{i // 1024}",
                                content=data[i:i + 1024])).status_code == 200
        r = await h.post(f"/api/cm/posts/{post.id}/video/complete")
        assert r.status_code == 200, r.text
        got = r.json()
        assert got["media_removed"] is None and got["can_retry"] and got["blocked_reason"] is None
        await pg_session.refresh(post)
        assert post.media_removed_at is None and post.media_removed_reason is None
        assert (await h.post(f"/api/cm/targets/{t.id}/retry", json={})).status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_removed_story_asks_to_recreate_the_post_and_cannot_be_reuploaded(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        post, t, _ = await _removed_post(pg_session, h, u)
        post.kind = "story"
        await pg_session.commit()
        r = await h.post(f"/api/cm/targets/{t.id}/retry", json={})
        assert r.status_code == 409
        assert r.json()["detail"]["message"] == "Média supprimé : recréez la publication pour la réutiliser."
        r = await h.put(f"/api/cm/posts/{post.id}/video", json={"video_size": 1000})
        assert (r.status_code, r.json()["detail"]) == (409, "Média supprimé : recréez la publication pour la réutiliser.")
        h.headers["X-Chapote-Lang"] = "en"
        r = await h.post(f"/api/cm/targets/{t.id}/retry", json={})
        assert r.json()["detail"]["message"] == "Media removed: create the post again to reuse it."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rotation_next_with_a_quota(pg_session, cmenv, monkeypatch):
    monkeypatch.setattr(settings, "CM_MEDIA_STORE", "s3")
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    pg_session.add(CmMediaUserQuota(user_id=u.id, quota_bytes=1000))
    when = {"vieille": utcnow() - timedelta(days=10), "recente": utcnow() - timedelta(days=4),
            "du_jour": utcnow() - timedelta(hours=2)}
    for title, at in when.items():
        post = CmPost(owner_user_id=u.id, user_id=u.id, title=title, caption="", kind="video", status=POST_READY,
                      video_size=10, received_bytes=10, mime_type="video/mp4")
        pg_session.add(post)
        await pg_session.flush()
        pg_session.add_all([
            CmMediaObject(owner_user_id=u.id, post_id=post.id, role="main", key=f"media/u{u.id}/{post.id}/main.mp4",
                          bytes=300),
            CmMediaObject(owner_user_id=u.id, post_id=post.id, role="cover", key=f"media/u{u.id}/{post.id}/cover.jpg",
                          bytes=20),
            CmTarget(post_id=post.id, platform="instagram", account_id=ig.id, status=T_PUBLISHED, options={},
                     scheduled_at=at, published_at=at, updated_at=at)])
    await pg_session.commit()
    st = await cm_media_quota.drawer_storage(pg_session, None, u.id)
    assert (st["state"], st["used_bytes"], st["quota_bytes"], st["unlimited"]) == ("almost_full", 960, 1000, False)
    assert [(r["title"], r["bytes"]) for r in st["rotation_next"]] == [("vieille", 300), ("recente", 300)]
    assert st["rotation_next"][0]["at"].endswith("Z")
    async with Client(pg_session) as c:
        sp = (await c.as_(u).get("/api/cm/spaces")).json()[0]["storage"]
        assert sp["rotation_next"] == st["rotation_next"] and sp["unlimited"] is False
    await pg_session.execute(update(CmMediaUserQuota).where(CmMediaUserQuota.user_id == u.id)
                             .values(quota_bytes=2000))
    await pg_session.commit()
    st = await cm_media_quota.drawer_storage(pg_session, None, u.id)
    assert (st["state"], st["rotation_next"]) == ("ok", [])
