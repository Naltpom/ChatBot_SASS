"""cm.chapote.fr : archivage des publications de l'outil (ref « compte/id ») dans le Drive de l'espace, fichiers de
chaque nature (image, story, diapos, son, vidéo), rattrapage sans doublon, infos.json tenu à jour, contes (parties),
essai d'écriture du robot, relecture pour une nouvelle tentative, recherche des publications par référence,
connexion Google Drive (drive.file)."""
import json
from datetime import timedelta
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.time import utcnow


# Dates relatives (les heures figées « 2026-12-02T17:30Z » / « 2026-12-03 » étaient passées dès le soir du 02/12/2026 :
# check_schedule refusait alors la publication). J1 = après-demain 17 h 30 UTC, J2 = le lendemain ; les noms de dossier du
# Drive sont à l'heure de Paris, comme cm_archive les écrit.
from datetime import timezone as _tz
from zoneinfo import ZoneInfo as _Zone


def _paris(d):
    return d.replace(tzinfo=_tz.utc).astimezone(_Zone("Europe/Paris"))


from helpers.cm_archive import (  # noqa: F401  (fixture)
    J2_ISO,
    JPG,
    MP3,
    PNG,
    ROBOT,
    _J1,
    _J2,
    _file_post,
    _linked,
    _post,
    _z,
    wdrive,
)

MOIS1, MOIS2 = _paris(_J1).strftime("%Y-%m"), _paris(_J2).strftime("%Y-%m")
JOUR1, JOUR2 = _paris(_J1).strftime("%Y-%m-%d %Hh%M"), _paris(_J2).strftime("%Y-%m-%d %Hh%M")
HEURE1 = _paris(_J1).strftime("%Y-%m-%dT%H:%M")
from src.models.cm import CmDriveLink, CmPost, CmSource, CmTarget
from src.cm.apps.content.archive import service as cm_archive
from src.services import cm_jobs
from src.services import gdrive_service as gd

from helpers.cm import _ig_routine, _send, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user, mp4_bytes, tiktok  # noqa: F401  (fixture)


def test_statut_mapping():
    def t(s):
        return CmTarget(status=s)
    assert cm_archive.post_status([t("SCHEDULED"), t("PUBLISHED")]) == "prete"
    assert cm_archive.post_status([t("PUBLISHED"), t("CANCELLED")]) == "publiee"
    assert cm_archive.post_status([t("FAILED"), t("PUBLISHED")]) == "ratee"
    assert cm_archive.post_status([t("CANCELLED")]) == "annulee"
    assert cm_archive.clean_name("A/B: c?") == "A B c"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_archive_in_connected_drive_and_infos_follow_status(pg_session, cmenv, wdrive, tiktok):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    await _linked(pg_session, u, wdrive)
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid = await _post(h, ig, data, "kiwi/k1", title="Le phare : épisode 2")
        post = await pg_session.get(CmPost, pid)
        assert post.archive_state == "pending" and cm_archive.keep_media(post)
        await cm_archive.sync_due(pg_session)
        base = f"{settings.GDRIVE_ARCHIVE_ROOT_NAME}/kiwi/{MOIS1}/{JOUR1} — Le phare épisode 2"
        tree = wdrive.tree()
        for f in ("Le phare épisode 2.mp4", "Le phare épisode 2.txt", "infos.json"):
            assert f"{base}/{f}" in tree, tree
        assert wdrive.items[wdrive.find(f"{base}/Le phare épisode 2.mp4")]["content"] == data
        infos = wdrive.json_at(f"{base}/infos.json")
        assert infos["compte"] == "kiwi" and infos["id"] == "k1" and infos["statut"] == "prete"
        assert infos["heure"].startswith(HEURE1) and infos["plateformes"]["instagram"]["statut"] == "prete"
        await pg_session.refresh(post)
        assert post.archive_state == "ok" and not cm_archive.keep_media(post)
        out = (await h.get(f"/api/cm/posts/{pid}")).json()["archive"]
        assert out["state"] == "ok" and out["folder_url"].startswith("https://drive.google.com/drive/folders/")
        # Publication : infos.json réécrit avec le lien.
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        t.status, t.url, t.published_at = "PUBLISHED", "https://www.instagram.com/reel/XYZ/", utcnow()
        t.updated_at = utcnow() + timedelta(seconds=5)
        await pg_session.commit()
        await cm_archive.sync_due(pg_session)
        infos = wdrive.json_at(f"{base}/infos.json")
        assert infos["statut"] == "publiee" and infos["plateformes"]["instagram"]["url"] == "https://www.instagram.com/reel/XYZ/"
        assert [x for x in wdrive.tree() if x.endswith("infos.json")] == [f"{base}/infos.json"]
        # Toutes les cibles terminées et vidéo archivée : le ménage peut effacer le fichier du serveur.
        await cm_jobs.cleanup(pg_session)
        await pg_session.refresh(post)
        assert post.media_path is None
        # Nouvelle tentative : la vidéo est relue depuis l'archive.
        t.status = "FAILED"
        await pg_session.commit()
        r = await h.post(f"/api/cm/targets/{t.id}/retry")
        assert r.status_code == 200, r.text
        v = await h.get(f"/api/cm/posts/{pid}/video")
        assert v.status_code == 200 and v.content == data


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_published_without_ref_is_archived_before_media_removal(pg_session, cmenv, wdrive, tiktok):
    """Vidéo envoyée sans `ref` (Vol du bourdon, post 277, 01/12/2026) : avant, effacée après publication (404 au
    téléchargement, plus de couverture). Elle est maintenant archivée dans le dossier du compte de ses publications
    à référence, gardée sur le serveur d'ici là, puis relue depuis le Drive."""
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    await _linked(pg_session, u, wdrive)
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        await _post(h, ig, mp4_bytes(41_000), "ghost-hands/2026-12-01_09h00", title="Avant")
        pid = await _post(h, ig, data, None, title="Flight of the Bumblebee")
        post = await pg_session.get(CmPost, pid)
        assert post.ref is None and post.archive_state is None
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        t.status, t.url, t.published_at = "PUBLISHED", "https://www.instagram.com/reel/BEE/", utcnow()
        await pg_session.commit()
        # Ménage : pas effacée, mise en attente d'archivage.
        await cm_jobs.cleanup(pg_session)
        await pg_session.refresh(post)
        assert post.media_path and post.archive_state == "pending" and post.ref is None
        assert post.archive["compte"] == "ghost-hands" and cm_archive.keep_media(post)
        assert cm_archive.archive_ref(post) == f"ghost-hands/post-{pid}"
        for _ in range(3):
            await cm_archive.sync_due(pg_session)
        await pg_session.refresh(post)
        assert post.archive_state == "ok", post.archive
        base = f"{settings.GDRIVE_ARCHIVE_ROOT_NAME}/ghost-hands/{MOIS1}/{JOUR1} — Flight of the Bumblebee"
        assert f"{base}/Flight of the Bumblebee.mp4" in wdrive.tree(), wdrive.tree()
        infos = wdrive.json_at(f"{base}/infos.json")
        assert infos["compte"] == "ghost-hands" and infos["id"] == f"post-{pid}" and infos["statut"] == "publiee"
        # Archivée : le ménage efface le fichier du serveur, le téléchargement le relit depuis le Drive.
        await cm_jobs.cleanup(pg_session)
        await pg_session.refresh(post)
        assert post.media_path is None and post.ref is None
        v = await h.get(f"/api/cm/posts/{pid}/video")
        assert v.status_code == 200 and v.content == data


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_published_without_ref_and_without_drive_is_unchanged(pg_session, cmenv, wdrive, tiktok):
    """Sans Drive d'archivage : comportement d'avant (rien à garder 7 jours)."""
    u = await _user(pg_session, "b@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        pid = await _post(c.as_(u), ig, mp4_bytes(30_000), None, title="Sans drive")
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        t.status, t.published_at = "PUBLISHED", utcnow()
        await pg_session.commit()
        await cm_jobs.cleanup(pg_session)
        post = await pg_session.get(CmPost, pid)
        await pg_session.refresh(post)
        assert post.archive_state is None and post.media_path is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_contes_parts_share_one_infos(pg_session, cmenv, wdrive, tiktok):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    await _linked(pg_session, u, wdrive)
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        conte = {"dossier": "KHM-040 — Le Voleur", "id": "khm-040", "titre": "Le Voleur"}
        await _post(h, ig, data, "contes/khm-040-p1", archive={**conte, "partie": "1"})
        await _post(h, ig, data, "contes/khm-040-p2", archive={**conte, "partie": "2"}, when=_z(_J2, 11))
        await cm_archive.sync_due(pg_session)
        base = f"{settings.GDRIVE_ARCHIVE_ROOT_NAME}/contes/KHM-040 — Le Voleur"
        tree = wdrive.tree()
        assert f"{base}/Le Voleur — partie 1.mp4" in tree and f"{base}/Le Voleur — partie 2.mp4" in tree
        infos = wdrive.json_at(f"{base}/infos.json")
        assert infos["compte"] == "contes" and infos["id"] == "khm-040" and set(infos["parties"]) == {"1", "2"}
        assert infos["parties"]["2"]["id"] == "khm-040-p2" and infos["parties"]["2"]["statut"] == "prete"
        assert len([x for x in tree if x.endswith("infos.json")]) == 1
        # Recherche des publications par référence (sans fenêtre de dates).
        rows = (await h.get("/api/cm/posts?ref_prefix=contes/")).json()
        assert {p["ref"] for p in rows} == {"contes/khm-040-p1", "contes/khm-040-p2"}
        assert [p["ref"] for p in (await h.get("/api/cm/posts?ref=contes/khm-040-p2")).json()] == ["contes/khm-040-p2"]
        assert (await h.get("/api/cm/posts?ref_prefix=kiwi/")).json() == []
        assert (await h.get("/api/cm/posts?ref_prefix=contes/&status=published")).json() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_robot_probe_and_direct_archive(pg_session, cmenv, wdrive, tiktok):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    kiwi = wdrive._id()
    wdrive.items[kiwi] = {"name": "kiwi", "parent": "root", "folder": True}
    src = CmSource(owner_user_id=u.id, folder_id=kiwi, name="kiwi", role="writer", verified=True)
    pg_session.add(src)
    await pg_session.commit()
    # Google refuse au robot de créer un fichier : noté, l'archivage attend une connexion Drive.
    await cm_archive.probe_sources(pg_session)
    await pg_session.refresh(src)
    assert src.can_upload is False
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid = await _post(h, ig, data, "kiwi/k7")
        await cm_archive.sync_due(pg_session)
        post = await pg_session.get(CmPost, pid)
        assert post.archive_state == "pending" and "connectez Google Drive" in post.archive["error"]
        assert cm_archive.keep_media(post)
        # Drive partagé (le robot peut déposer) : archivé directement dans le dossier du compte.
        wdrive.robot_quota = True
        src.can_upload = None
        cm_archive._probed.clear()
        await pg_session.commit()
        await cm_archive.probe_sources(pg_session)
        await pg_session.refresh(src)
        assert src.can_upload is True and "kiwi/cm-essai-ecriture.txt" not in wdrive.tree()
        post.archive_synced_at = utcnow() - timedelta(hours=1)
        await pg_session.commit()
        await cm_archive.sync_due(pg_session)
        await pg_session.refresh(post)
        assert post.archive_state == "ok" and post.archive["via"] == "robot"
        assert f"kiwi/{MOIS1}/{JOUR1} — Clair de lune/Clair de lune.mp4" in wdrive.tree()


def _had_drive(db, u):
    """Un tiroir qui a déjà relié un dossier Drive peut encore connecter son Drive ; un nouveau, non."""
    db.add(CmSource(owner_user_id=u.id, folder_id="1AncienDossier", name="Ancien", role="reader"))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_connect_drive(pg_session, cmenv, wdrive, tiktok, monkeypatch):
    from src.cm.apps.content.library import router as r
    u = await _user(pg_session, "a@t.dev")
    _had_drive(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await pg_session.execute(select(CmDriveLink))).scalars().all() == []
        start = (await h.post("/api/cm/drive/oauth/start", json={})).json()["authorize_url"]
        assert "drive.file" in start and "drive-client" in start
        state = parse_qs(start.split("?", 1)[1])["state"][0]
        r = await h.post("/api/cm/drive/oauth/exchange", json={"code": "4/abc", "state": state})
        assert r.status_code == 200, r.text
        assert r.json()["connected"] is True and r.json()["email"] == "nathan@gmail.test"
        assert f"{settings.GDRIVE_ARCHIVE_ROOT_NAME}/" in wdrive.tree()
        assert wdrive.perms and wdrive.perms[0]["emailAddress"] == ROBOT and wdrive.perms[0]["role"] == "reader"
        link = (await pg_session.execute(select(CmDriveLink))).scalar_one()
        assert link.source_id is not None and "1//refresh" not in link.refresh_token_enc
        # State déjà utilisé, ou faux : refusé.
        assert (await h.post("/api/cm/drive/oauth/exchange", json={"code": "4/abc", "state": state})).status_code == 400
        assert (await h.post("/api/cm/drive/oauth/exchange", json={"code": "4/abc", "state": "faux"})).status_code == 400
        # Code refusé par Google (accès refusé, code expiré) : 400, rien n'est relié de plus.
        start2 = (await h.post("/api/cm/drive/oauth/start", json={})).json()["authorize_url"]
        state2 = parse_qs(start2.split("?", 1)[1])["state"][0]
        assert (await h.post("/api/cm/drive/oauth/exchange", json={"code": "bad", "state": state2})).status_code == 400
        # Déconnexion : révocation chez Google et jeton supprimé de la base.
        assert (await h.delete(f"/api/cm/drive/storages/{link.id}")).status_code == 200
        assert wdrive.revoked == ["1//refresh"]
        assert (await pg_session.execute(select(CmDriveLink))).scalars().all() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drive_token_refresh_and_revoked_access(pg_session, cmenv, wdrive, tiktok):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    link = await _linked(pg_session, u, wdrive)
    # Jeton d'accès expiré : rafraîchi tout seul avec le jeton d'actualisation.
    assert await cm_archive.user_token(link) == "ya29.user" and wdrive.refreshes == 1
    cm_archive._user_tokens[link.id] = ("ya29.vieux", 0)
    assert await cm_archive.user_token(link) == "ya29.user" and wdrive.refreshes == 2
    # Accès retiré depuis le compte Google (invalid_grant) : Drive marqué déconnecté, jeton effacé.
    cm_archive._user_tokens.clear()
    wdrive.grant_ok = False
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid = await _post(h, ig, mp4_bytes(42_000), "kiwi/k9")
        await cm_archive.sync_due(pg_session)
        post = await pg_session.get(CmPost, pid)
        assert post.archive_state == "error" and "reconnectez" in post.archive["error"]
        await pg_session.refresh(link)
        assert link.revoked_at is not None and link.refresh_token_enc == ""


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_existing_account_folders_are_used(pg_session, cmenv, wdrive, tiktok):
    """Dossiers des comptes rangés par l'utilisateur dans le dossier d'archives : cm écrit dedans (pas de 2e
    « kiwi »), dépose avec la connexion Drive, le robot range ; ce que le PC avait déjà rangé est réutilisé."""
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    link = await _linked(pg_session, u, wdrive)
    kiwi = wdrive._id()
    wdrive.items[kiwi] = {"name": "kiwi", "parent": link.root_folder_id, "folder": True}
    month = wdrive._id()
    wdrive.items[month] = {"name": MOIS2, "parent": kiwi, "folder": True}
    day = wdrive._id()
    wdrive.items[day] = {"name": f"{JOUR2} — Ancienne", "parent": month, "folder": True}
    old_video = wdrive._id()
    wdrive.items[old_video] = {"name": "Ancienne.mp4", "parent": day, "content": b"pc"}
    old_infos = wdrive._id()
    wdrive.items[old_infos] = {"name": "infos.json", "parent": day, "content": b'{"compte": "kiwi", "id": "k2", "statut": "prete"}'}
    pg_session.add(CmSource(owner_user_id=u.id, folder_id=kiwi, name="kiwi", role="writer", verified=True, can_upload=False))
    await pg_session.commit()
    data = mp4_bytes(42_000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        await _post(h, ig, data, "kiwi/k1")
        await _post(h, ig, data, "kiwi/k2", title="Ancienne", when=J2_ISO)
        await cm_archive.sync_due(pg_session)
    root = settings.GDRIVE_ARCHIVE_ROOT_NAME
    tree = wdrive.tree()
    assert [x for x in tree if x.endswith("kiwi/")] == [f"{root}/kiwi/"]
    new = f"{root}/kiwi/{MOIS1}/{JOUR1} — Clair de lune"
    assert f"{new}/Clair de lune.mp4" in tree and f"{new}/infos.json" in tree
    assert wdrive.items[wdrive.find(f"{new}/Clair de lune.mp4")]["by"] == "ya29.user"
    assert not [x for x in tree if "envoi en cours" in x and not x.endswith("/")]   # tout a été rangé
    # Vidéo déjà rangée par le PC : ni renvoyée ni doublée ; son infos.json est mis à jour par le robot.
    old = f"{root}/kiwi/{MOIS2}/{JOUR2} — Ancienne"
    files = sorted(x for x in tree if x.startswith(old + "/") and not x.endswith("/"))
    assert files == sorted([f"{old}/Ancienne.mp4", f"{old}/infos.json", f"{old}/Ancienne.txt"])
    assert wdrive.items[old_video]["content"] == b"pc"
    infos = json.loads(wdrive.items[old_infos]["content"])
    assert infos["id"] == "k2" and infos["plateformes"]["instagram"]["statut"] == "prete"
    # Le robot n'est Éditeur que du dossier d'envoi, jamais de la racine (droit drive.file : un changement de partage
    # sur la racine toucherait aussi les dossiers créés par une autre application).
    writer = [p for p in wdrive.perms if p["role"] == "writer" and p["emailAddress"] == ROBOT]
    assert writer and all(wdrive.items[p["file"]]["name"] == "envoi en cours (cm)" for p in writer)
    assert not [p for p in wdrive.perms if p["file"] == link.root_folder_id and p["role"] == "writer"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_connect_drive_when_folder_cannot_be_reshared(pg_session, cmenv, wdrive, tiktok, monkeypatch):
    """Reconnexion : le dossier « cm.chapote.fr » existe déjà et contient des fichiers que cm n'a pas créés (robot,
    PC) ; Google refuse de le repartager (appNotAuthorizedToChild). La connexion du Drive passe quand même."""
    async def refuse(*a, **k):
        raise gd.DriveError("appNotAuthorizedToChild", "The user has not granted the app write access to the child file", 403)
    monkeypatch.setattr(gd, "share_with", refuse)
    u = await _user(pg_session, "a@t.dev")
    _had_drive(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        start = (await h.post("/api/cm/drive/oauth/start", json={})).json()["authorize_url"]
        state = parse_qs(start.split("?", 1)[1])["state"][0]
        r = await h.post("/api/cm/drive/oauth/exchange", json={"code": "4/abc", "state": state})
        assert r.status_code == 200, r.text
        assert r.json()["connected"] is True


def _drive_files(fake, base):
    return sorted(x[len(base) + 1:] for x in fake.tree() if x.startswith(base + "/") and not x.endswith("/"))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_every_kind_is_archived_with_its_files(pg_session, cmenv, wdrive, tiktok):
    """Image, story, carrousel de 3, son et vidéo : chaque fichier avec sa vraie extension, diapos numérotées, octets
    comptés ; état « ok » seulement quand tout est rangé. Texte : jamais archivé comme fichier."""
    from src.cm.core import storage as cm_storage
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    video = mp4_bytes(30_000)
    image = await _file_post(pg_session, u, ig, "Pochette", "image", [(JPG, "image/jpeg")], "kiwi/i1")
    story = await _file_post(pg_session, u, ig, "Coulisses", "story", [(PNG, "image/png")], "kiwi/s1")
    album = await _file_post(pg_session, u, ig, "Album", "carousel",
                             [(JPG, "image/jpeg"), (PNG, "image/png"), (video, "video/mp4")], "kiwi/c1")
    son = await _file_post(pg_session, u, ig, "Conte", "audio", [(MP3, "audio/mpeg")], "contes-audio/a1")
    clip = await _file_post(pg_session, u, ig, "Clip", "video", [(video, "video/mp4")], "kiwi/v1")
    texte = await _file_post(pg_session, u, ig, "Annonce", "text", [], "kiwi/t1")
    vide = await _file_post(pg_session, u, ig, "Effacé", "carousel", [(JPG, "image/jpeg"), (JPG, "image/jpeg")],
                            "kiwi/c0")
    vide.items = [{**it, "path": None} for it in vide.items]
    await pg_session.commit()
    # Sans Drive d'archivage : rien n'est mis en attente.
    await cm_archive.sync_due(pg_session)
    await pg_session.refresh(image)
    assert image.archive_state is None
    link = await _linked(pg_session, u, wdrive)
    await pg_session.refresh(clip)
    cm_archive.retry_now(clip)              # essayée sans Drive : reprise sans attendre 30 min
    await pg_session.commit()
    await cm_archive.sync_due(pg_session)
    root = settings.GDRIVE_ARCHIVE_ROOT_NAME
    expected = {image: ("kiwi", "Pochette", ["Pochette.jpg"], len(JPG)),
                story: ("kiwi", "Coulisses", ["Coulisses.png"], len(PNG)),
                album: ("kiwi", "Album", ["Album — 01.jpg", "Album — 02.png", "Album — 03.mp4"],
                        len(JPG) + len(PNG) + len(video)),
                son: ("contes-audio", "Conte", ["Conte.mp3"], len(MP3)),
                clip: ("kiwi", "Clip", ["Clip.mp4"], len(video))}
    for post, (compte, title, media, size) in expected.items():
        await pg_session.refresh(post)
        base = f"{root}/{compte}/{MOIS1}/{JOUR1} — {title}"
        assert _drive_files(wdrive, base) == sorted(media + [f"{title}.txt", "infos.json"]), wdrive.tree()
        assert post.archive_state == "ok" and not cm_archive.keep_media(post), post.archive
        assert post.archive["bytes"] == size + len(f"{title} #essai".encode())
        assert wdrive.json_at(f"{base}/infos.json")["id"] == post.ref.split("/")[1]
    assert wdrive.items[wdrive.find(f"{root}/kiwi/{MOIS1}/{JOUR1} — Pochette/Pochette.jpg")]["content"] == JPG
    contents = [wdrive.items[wdrive.find(f"{root}/kiwi/{MOIS1}/{JOUR1} — Album/{n}")]["content"]
                for n in ("Album — 01.jpg", "Album — 02.png", "Album — 03.mp4")]
    assert contents == [JPG, PNG, video]
    assert "video_id" not in album.archive
    assert [(it["ours"], it["bytes"]) for it in album.archive["items"]] == [(True, len(JPG)), (True, len(PNG)),
                                                                            (True, len(video))]
    assert "items" not in clip.archive and clip.archive["video_ours"]
    for post in (texte, vide):
        await pg_session.refresh(post)
        assert post.archive_state is None and post.archive is None
    # Stockage de l'espace : les diapos comptent.
    total = sum(p.archive["bytes"] for p in expected)
    assert await cm_storage.link_used(pg_session, link, link.id) == total
    assert (await cm_storage.status_of(pg_session, None, u.id))["drive_used_bytes"] == total


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_catch_up_twice_keeps_the_same_drive_files(pg_session, cmenv, wdrive, tiktok):
    """Rattrapage relancé : mêmes ids Drive, aucun doublon, y compris quand l'archive a perdu ses ids (fichiers
    retrouvés par leur nom)."""
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    await _linked(pg_session, u, wdrive)
    album = await _file_post(pg_session, u, ig, "Album", "carousel",
                             [(JPG, "image/jpeg"), (PNG, "image/png"), (JPG, "image/jpeg")], "kiwi/c2")
    image = await _file_post(pg_session, u, ig, "Pochette", "image", [(PNG, "image/png")], "kiwi/i2")
    await cm_archive.sync_due(pg_session)
    for p in (album, image):
        await pg_session.refresh(p)
    def ids(p):
        return p.archive.get("video_id"), [it["id"] for it in p.archive.get("items") or []]
    first = {p.id: ids(p) for p in (album, image)}
    assert len(first[album.id][1]) == 3 and first[image.id][0]
    n = len(wdrive.items)
    # Nouveau passage après un changement de cible : rien n'est renvoyé.
    t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == album.id))).scalar_one()
    t.updated_at = utcnow() + timedelta(seconds=5)
    await pg_session.commit()
    await cm_archive.sync_due(pg_session)
    # Archive sans ses ids (passage interrompu) : fichiers retrouvés par leur nom.
    for p in (album, image):
        await pg_session.refresh(p)
        p.archive = {k: v for k, v in p.archive.items() if k not in ("video_id", "video_ours", "items")}
        cm_archive.retry_now(p)
    await pg_session.commit()
    await cm_archive.sync_due(pg_session)
    for p in (album, image):
        await pg_session.refresh(p)
        assert p.archive_state == "ok"
        assert ids(p) == first[p.id]
    assert len(wdrive.items) == n


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_cleanup_keeps_slides_until_archived(pg_session, cmenv, wdrive, tiktok, monkeypatch):
    """Carrousel publié sans référence : adopté par le ménage, diapos gardées sur le serveur tant qu'une n'est pas
    rangée (7 jours au plus) ; une erreur au milieu garde les diapos déjà rangées, sans doublon ensuite."""
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    await _linked(pg_session, u, wdrive)
    album = await _file_post(pg_session, u, ig, "Album", "carousel",
                             [(JPG, "image/jpeg"), (PNG, "image/png"), (JPG, "image/jpeg")], None,
                             status="PUBLISHED")
    paths = [it["path"] for it in album.items]
    await cm_jobs.cleanup(pg_session)
    await pg_session.refresh(album)
    assert album.archive_state == "pending" and album.archive["compte"] == "@ghosthands.music"
    assert [it["path"] for it in album.items] == paths
    put_file, calls = gd.put_file, []

    async def second_fails(*args, **kwargs):
        calls.append(args[2])
        if len(calls) == 2:
            raise httpx.ConnectError("réseau coupé")
        return await put_file(*args, **kwargs)
    monkeypatch.setattr(gd, "put_file", second_fails)
    await cm_archive.sync_due(pg_session)
    await pg_session.refresh(album)
    assert album.archive_state == "error"
    assert [bool(it.get("id")) for it in album.archive["items"]] == [True, False, False]
    kept = album.archive["items"][0]["id"]
    await cm_jobs.cleanup(pg_session)
    await pg_session.refresh(album)
    assert [it["path"] for it in album.items] == paths and cm_archive.keep_media(album)
    # Au-delà de 7 jours, plus rien n'est gardé.
    since = album.archive["kept_since"]
    album.archive = {**album.archive, "kept_since": (utcnow() - timedelta(days=8)).isoformat() + "Z"}
    album.created_at = utcnow() - timedelta(days=8)
    assert not cm_archive.keep_media(album)
    album.archive, album.created_at = {**album.archive, "kept_since": since}, utcnow()
    album.archive_synced_at = utcnow() - timedelta(hours=1)
    await pg_session.commit()
    await cm_archive.sync_due(pg_session)
    await pg_session.refresh(album)
    assert album.archive_state == "ok" and album.archive["items"][0]["id"] == kept
    base = f"{settings.GDRIVE_ARCHIVE_ROOT_NAME}/@ghosthands.music/{MOIS1}/{JOUR1} — Album"
    assert _drive_files(wdrive, base) == ["Album — 01.jpg", "Album — 02.png", "Album — 03.jpg", "Album.txt",
                                          "infos.json"]
    await cm_jobs.cleanup(pg_session)
    await pg_session.refresh(album)
    assert [it["path"] for it in album.items] == [None, None, None]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_slide_gone_between_passes_stays_missing(pg_session, cmenv, wdrive, tiktok):
    """Diapo effacée du serveur alors que la base garde son chemin : les autres sont rangées, elle reste dans les
    manquantes et l'erreur dit qu'elle n'est plus sur le serveur (pas « Drive injoignable »)."""
    import os
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    await _linked(pg_session, u, wdrive)
    album = await _file_post(pg_session, u, ig, "Album", "carousel",
                             [(JPG, "image/jpeg"), (PNG, "image/png"), (JPG, "image/jpeg")], "kiwi/c3")
    os.unlink(album.items[1]["path"])
    await cm_archive.sync_due(pg_session)
    await pg_session.refresh(album)
    assert [bool(it.get("id")) for it in album.archive["items"]] == [True, False, True]
    assert album.archive_state == "error"
    assert "n'est plus sur le serveur" in album.archive["error"] and "injoignable" not in album.archive["error"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_adopt_due_reads_only_what_adopt_takes(pg_session, cmenv, wdrive, tiktok, monkeypatch):
    """La requête de `_adopt_due` et `adopt` disent la même chose : chaque publication lue est mise en attente, un
    passage suivant ne relit rien, et aucune publication écartée par la requête n'aurait été prise par `adopt`
    (sinon une candidate refusée reviendrait à chaque passage et prendrait la place des autres)."""
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    await _linked(pg_session, u, wdrive)
    monkeypatch.setattr(cm_archive, "ADOPT_BATCH", 1)
    taken = [await _file_post(pg_session, u, ig, "Pochette", "image", [(JPG, "image/jpeg")], "kiwi/i9"),
             await _file_post(pg_session, u, ig, "Publiée", "video", [(mp4_bytes(3000), "video/mp4")], None,
                              status="PUBLISHED"),
             await _file_post(pg_session, u, ig, "Album", "carousel", [(JPG, "image/jpeg")], "kiwi/c9")]
    left = [await _file_post(pg_session, u, ig, "À venir", "video", [(mp4_bytes(3000), "video/mp4")], None),
            await _file_post(pg_session, u, ig, "Annonce", "text", [], "kiwi/t9"),
            await _file_post(pg_session, u, ig, "Annulée", "image", [(PNG, "image/png")], "kiwi/i8",
                             status="CANCELLED")]
    effaces = await _file_post(pg_session, u, ig, "Effacé", "carousel", [(JPG, "image/jpeg")] * 2, "kiwi/c8")
    effaces.items = [{**effaces.items[0], "path": None}, {**effaces.items[1], "path": ""}]
    vide = await _file_post(pg_session, u, ig, "Vide", "image", [(JPG, "image/jpeg")], "kiwi/i7")
    vide.media_path = ""
    arrete = await _file_post(pg_session, u, ig, "Arrêtée", "image", [(JPG, "image/jpeg")], "kiwi/i6")
    arrete.status = "CANCELLED"
    await pg_session.commit()
    left += [effaces, vide, arrete]
    adopt, seen = cm_archive.adopt, []

    async def recording(db, post, targets):
        took = await adopt(db, post, targets)
        seen.append((post.id, took))
        return took
    monkeypatch.setattr(cm_archive, "adopt", recording)
    for _ in range(len(taken) + 2):
        await cm_archive._adopt_due(pg_session)
    assert seen == [(p.id, True) for p in taken]
    for post in left:
        await pg_session.refresh(post)
        targets = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
        assert post.archive_state is None and await adopt(pg_session, post, targets) is False, post.title
    await pg_session.rollback()


async def _replace_video(h, pid: int, data: bytes) -> None:
    r = await h.put(f"/api/cm/posts/{pid}/video", json={"video_size": len(data), "replace": True})
    assert r.status_code == 200, r.text
    for i in range(0, len(data), 1024):
        assert (await h.put(f"/api/cm/posts/{pid}/video/parts/{i // 1024}", content=data[i:i + 1024])).status_code == 200
    r = await h.post(f"/api/cm/posts/{pid}/video/complete")
    assert r.status_code == 200, r.text


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("ours", [True, False])
async def test_replaced_video_of_an_archived_post(pg_session, cmenv, wdrive, tiktok, ours):
    """Vidéo remplacée après son rangement : le fichier de cm reçoit le nouveau contenu (même id, envoi « resumable »
    PATCH) ; un fichier rangé par quelqu'un d'autre reste intact, la nouvelle vidéo est rangée à côté."""
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    await _linked(pg_session, u, wdrive)
    old, new = mp4_bytes(42_000), mp4_bytes(43_000, mdat=4000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid = await _post(h, ig, old, "kiwi/k9", title="Phare")
        await cm_archive.sync_due(pg_session)
        post = await pg_session.get(CmPost, pid)
        await pg_session.refresh(post)
        fid = post.archive["video_id"]
        if not ours:
            post.archive = {**post.archive, "video_ours": False}
            await pg_session.commit()
        await _replace_video(h, pid, new)
    await pg_session.refresh(post)
    assert post.archive["video_stale"] is True and post.archive_state == "pending"
    n = len(wdrive.items)
    await cm_archive.sync_due(pg_session)
    await pg_session.refresh(post)
    assert "video_stale" not in post.archive and post.archive_state == "ok" and post.archive["video_ours"] is True
    base = f"{settings.GDRIVE_ARCHIVE_ROOT_NAME}/kiwi/{MOIS1}/{JOUR1} — Phare"
    if ours:
        assert wdrive.replaced == [fid] and post.archive["video_id"] == fid and len(wdrive.items) == n
        assert wdrive.items[fid]["content"] == new and wdrive.items[fid]["name"] == "Phare.mp4"
    else:
        assert wdrive.replaced == [] and wdrive.items[fid]["content"] == old
        assert post.archive["video_id"] == wdrive.find(f"{base}/Phare{cm_archive.REPLACEMENT_SUFFIX}.mp4")
        assert wdrive.items[post.archive["video_id"]]["content"] == new


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_replaced_video_of_a_post_not_yet_archived(pg_session, cmenv, wdrive, tiktok):
    u = await _user(pg_session, "a@t.dev")
    ig = await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    await _linked(pg_session, u, wdrive)
    new = mp4_bytes(43_000, mdat=4000)
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid = await _post(h, ig, mp4_bytes(42_000), "kiwi/k10", title="Phare")
        await _replace_video(h, pid, new)
    post = await pg_session.get(CmPost, pid)
    await pg_session.refresh(post)
    assert "video_stale" not in post.archive and post.archive_state == "pending"
    await cm_archive.sync_due(pg_session)
    base = f"{settings.GDRIVE_ARCHIVE_ROOT_NAME}/kiwi/{MOIS1}/{JOUR1} — Phare"
    assert wdrive.replaced == [] and wdrive.items[wdrive.find(f"{base}/Phare.mp4")]["content"] == new
    assert [x for x in wdrive.tree() if x.endswith(".mp4")] == [f"{base}/Phare.mp4"]
