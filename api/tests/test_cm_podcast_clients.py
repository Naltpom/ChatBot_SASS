"""Clients qui ne connaissent pas le podcast : l'app mobile qui n'envoie pas X-Chapote-Platforms (ou l'envoie vide)
n'en voit rien (comptes, réglages, planning, publications et réponses de leurs actions, vidéos, chiffres, groupes,
notifications, droits, partage) et son téléphone n'en reçoit aucune notification ; avec l'en-tête, elle voit sa liste ;
le site et le jeton de service voient tout. Vraie base jetable, vrai ffmpeg."""
import hashlib
import secrets
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmGroupShare, CmTarget, CmVideo, InstagramAccount
from src.models.cm_mobile import CmMobileDevice
from src.models.cm_notifications import CmNotification
from src.models.cm_podcast import CmPodcastEpisode, CmPodcastShow
from src.models.user import User, UserApp
from src.services import cm_clients, cm_jobs
from src.cm.core import push as cm_push
from src.services import cm_podcast as pod
from src.services import cm_service as cm

SERVICE = "svc-podcast-clients-token"
APPLE_UA = "AppleCoreMedia/1.0.0.21E236 (iPhone; U; CPU OS 17_4 like Mac OS X; fr_fr)"
SHOW = {"title": "Contes d'automne", "description": "Les contes de Grimm, lus en entier.", "author": "Chapote",
        "owner_email": "podcast@chapote.test", "categories": [["Kids & Family", "Stories for Kids"]]}
SLUG = "podcast:@contes-d-automne"
ALL = "tiktok,youtube,instagram,threads,facebook,podcast,linkedin"
# Plateformes ajoutées après les premières versions de l'app.
LATER = {"podcast", "linkedin"}

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio,
              pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")]


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "owner@t.dev")
    monkeypatch.setattr(cm, "PART_SIZE", 256 * 1024)
    started: list[int] = []
    launched: list[int] = []
    monkeypatch.setattr(pod, "start_processing", lambda eid: started.append(eid))
    monkeypatch.setattr(cm_jobs, "launch", lambda tid: launched.append(tid))
    yield pg_session, started, launched
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email) -> int:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True)
    db.add(u)
    await db.flush()
    uid = u.id
    db.add(UserApp(user_id=uid, app="cm"))
    await db.commit()
    return uid


def _client(user: int | None = None, *, token: str | None = None, ua: str | None = None,
            app_name: str = "cm", platforms: str | None = None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": app_name}
    if platforms is not None:
        headers["X-Chapote-Platforms"] = platforms
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if ua:
        headers["User-Agent"] = ua
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user))
    return c


def _video(tmp: Path, name: str, *, sound=True, seconds=3) -> bytes:
    out = tmp / name
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=black:s=320x240:d={seconds}"]
    if sound:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac"]
    subprocess.run(cmd + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", "-movflags", "+faststart", str(out)],
                   check=True)
    return out.read_bytes()


async def _show(owner: int) -> dict:
    r = await _client(owner).post("/api/cm/podcasts", json=SHOW)
    assert r.status_code == 201, r.text
    return r.json()


def _podcast(**kw) -> dict:
    return {"platform": "podcast", "account": SLUG, **kw}


async def _post(c: httpx.AsyncClient, data: bytes, targets: list, **fields) -> dict:
    r = await c.post("/api/cm/posts", json={"title": "Le roi grenouille", "caption": "Un conte de Grimm.",
                                            "file_name": "v.mp4", "video_size": len(data), "targets": targets, **fields})
    assert r.status_code == 200, r.text
    pid = r.json()["post_id"]
    for i in range(r.json()["part_count"]):
        part = data[i * cm.PART_SIZE:(i + 1) * cm.PART_SIZE]
        assert (await c.put(f"/api/cm/posts/{pid}/parts/{i}", content=part)).status_code == 200
    r = await c.post(f"/api/cm/posts/{pid}/submit")
    assert r.status_code == 200, r.text
    return r.json()


async def _target(db, post_id: int, platform: str = "podcast") -> CmTarget:
    t = (await db.execute(select(CmTarget).where(CmTarget.post_id == post_id, CmTarget.platform == platform))
         ).scalar_one()
    await db.refresh(t)
    return t


async def _episodes(db) -> list[CmPodcastEpisode]:
    rows = (await db.execute(select(CmPodcastEpisode).order_by(CmPodcastEpisode.id))).scalars().all()
    for ep in rows:
        await db.refresh(ep)
    return list(rows)


async def _publish(db, started: list, t: CmTarget) -> CmPodcastEpisode:
    """À l'heure : envoi (épisode créé, son en préparation), préparation, puis suivi."""
    await cm_jobs.dispatch_target(db, t.id)
    await db.refresh(t)
    assert t.status == "PUBLISHING", (t.status, t.error_message)
    ep = (await _episodes(db))[-1]
    assert started[-1] == ep.id
    await pod.prepare_audio(db, ep.id)
    await cm_jobs.follow_target(db, t)
    await db.refresh(t)
    await db.refresh(ep)
    return ep


async def _setup(db, started, tmp_path) -> dict:
    """Une émission et un compte Instagram dans un même groupe, un épisode publié et écouté (ligne de vidéo, chiffres),
    une publication podcast de demain."""
    owner = await _user(db, "owner@t.dev")
    show = await _show(owner)
    ig = InstagramAccount(owner_user_id=owner, connected_by_user_id=owner, mode="routine", username="kiwi.signal")
    db.add(ig)
    await db.commit()
    gid = (await _client(owner).post("/api/cm/groups", json={"name": "Contes", "accounts": [
        {"platform": "podcast", "account_id": show["id"]}, {"platform": "instagram", "account_id": ig.id}]})).json()["id"]
    svc = _client(token=SERVICE)
    done = await _target(db, (await _post(svc, _video(tmp_path, "v.mp4"), [_podcast()]))["id"])
    ep = await _publish(db, started, done)
    await _client(ua=APPLE_UA).get(f"/podcast/contes-d-automne/{ep.guid}.mp3")
    await cm.sync_account(db, "podcast", await db.get(CmPodcastShow, show["id"]))
    later = (utcnow() + timedelta(days=1)).replace(microsecond=0).isoformat() + "Z"
    planned = await _post(svc, _video(tmp_path, "w.mp4"), [_podcast(scheduled_at=later)])
    return {"owner": owner, "show": show["id"], "ig": ig.id, "group": gid, "episode": ep,
            "posts": {done.post_id, planned["id"]}}


async def _seen(c: httpx.AsyncClient, s: dict) -> dict:
    """Ce que le client voit du podcast, route par route."""
    start = (utcnow() - timedelta(days=2)).date().isoformat()
    end = (utcnow() + timedelta(days=2)).date().isoformat()
    cfg = (await c.get("/api/cm/config")).json()
    stats = (await c.get("/api/cm/stats")).json()
    group = next(g for g in (await c.get("/api/cm/groups")).json() if g["id"] == s["group"])
    return {
        "accounts": sorted(a["platform"] for a in (await c.get("/api/cm/accounts")).json()),
        "config": ("podcast" in cfg, "audio" in cfg["post_kinds"], "podcast" in cfg["post_kinds"]["video"],
                   "podcast" in cfg["stats_metrics"]),
        "calendar": sorted({i["platform"] for i in (await c.get(f"/api/cm/calendar?start={start}&end={end}")).json()["items"]}),
        "posts": {p["id"] for p in (await c.get(f"/api/cm/posts?start={start}T00:00:00Z&end={end}T00:00:00Z")).json()},
        "videos": [v["platform"] for v in (await c.get("/api/cm/videos")).json()],
        "stats": ([p["platform"] for p in stats["platforms"]], "podcast" in stats["metrics"]),
        "group": sorted(a["platform"] for a in group["accounts"]),
        "spaces": next(sp["accounts"] for sp in (await c.get("/api/cm/spaces")).json() if sp["org_id"] is None),
    }


def _sees_podcast(s: dict) -> dict:
    return {"accounts": ["instagram", "podcast"], "config": (True, True, True, True), "calendar": ["podcast"],
            "posts": s["posts"], "videos": ["podcast"], "stats": (["instagram", "podcast"], True),
            "group": ["instagram", "podcast"], "spaces": 2}


async def test_old_mobile_sees_no_podcast(env, tmp_path):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    old = _client(s["owner"], app_name="cm-mobile")
    assert await _seen(old, s) == {
        "accounts": ["instagram"], "config": (False, False, False, False), "calendar": [], "posts": set(),
        "videos": [], "stats": (["instagram"], False), "group": ["instagram"], "spaces": 1}
    assert (await old.get(f"/api/cm/accounts?account=podcast:{s['show']}")).status_code == 404
    vid = (await db.execute(select(CmVideo.id).where(CmVideo.platform == "podcast"))).scalar_one()
    assert (await old.get(f"/api/cm/videos/{vid}/sheet")).status_code == 404
    assert (await _client(s["owner"]).get(f"/api/cm/videos/{vid}/sheet")).status_code == 200


async def test_mobile_with_platforms_header_sees_podcast(env, tmp_path):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    assert await _seen(_client(s["owner"], app_name="cm-mobile", platforms=ALL), s) == _sees_podcast(s)
    assert await _seen(_client(s["owner"], app_name="cm-mobile", platforms=" Instagram , podcast "), s) == _sees_podcast(s)
    without = _client(s["owner"], app_name="cm-mobile", platforms="tiktok,youtube,instagram,threads,facebook")
    assert (await _seen(without, s))["accounts"] == ["instagram"]


async def test_site_and_service_token_see_podcast(env, tmp_path):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    assert await _seen(_client(s["owner"]), s) == _sees_podcast(s)
    assert await _seen(_client(token=SERVICE, app_name="cm-mobile"), s) == _sees_podcast(s)


async def test_old_mobile_podcast_only_post_is_404(env, tmp_path):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    old = _client(s["owner"], app_name="cm-mobile")
    for pid in s["posts"]:
        r = await old.get(f"/api/cm/posts/{pid}")
        assert r.status_code == 404 and r.json()["detail"] == "Publication introuvable"
        assert (await _client(s["owner"]).get(f"/api/cm/posts/{pid}")).status_code == 200
    mixed = await _post(_client(token=SERVICE), _video(tmp_path, "x.mp4"),
                        [_podcast(), {"platform": "instagram", "account_id": s["ig"]}])
    r = await old.get(f"/api/cm/posts/{mixed['id']}")
    assert r.status_code == 200 and [t["platform"] for t in r.json()["targets"]] == ["instagram"]


async def test_empty_platforms_header_is_like_no_header():
    old = {"x-chapote-app": "cm-mobile"}
    assert cm_clients.hidden_for({**old, "x-chapote-platforms": ""}) == cm_clients.hidden_for(old) == LATER
    assert cm_clients.hidden_for({**old, "x-chapote-platforms": "  "}) == LATER
    assert cm_clients.hidden_for({**old, "x-chapote-platforms": ALL}) == frozenset()
    assert cm_clients.announced({"x-chapote-platforms": " "}) is None
    assert cm_clients.announced({"x-chapote-platforms": "inconnu, autre"}) is None
    assert cm_clients.hidden_for({**old, "x-chapote-platforms": "inconnu"}) == LATER
    assert cm_clients.announced({"x-chapote-platforms": "Podcast, instagram, inconnu"}) == "instagram,podcast"


async def test_old_mobile_post_actions_hide_podcast_targets(env, tmp_path):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    later = (utcnow() + timedelta(days=2)).replace(microsecond=0).isoformat() + "Z"
    mixed = await _post(_client(token=SERVICE), _video(tmp_path, "x.mp4"),
                        [_podcast(scheduled_at=later), {"platform": "instagram", "account_id": s["ig"],
                                                         "scheduled_at": later}])
    pid = mixed["id"]
    old = _client(s["owner"], app_name="cm-mobile")

    def shown(post: dict) -> list:
        return [t["platform"] for t in post["targets"]]

    r = await old.patch(f"/api/cm/posts/{pid}", json={"ref": "contes/khm-001"})
    assert r.status_code == 200 and shown(r.json()) == ["instagram"]
    r = await old.post(f"/api/cm/posts/{pid}/targets", json={"targets": [{"platform": "instagram",
                                                                           "account_id": s["ig"]}]})
    assert r.status_code == 200 and shown(r.json()["post"]) == ["instagram"], r.text
    r = await old.post(f"/api/cm/posts/{pid}/hold")
    assert r.status_code == 200 and shown(r.json()) == ["instagram"], r.text
    r = await old.post(f"/api/cm/posts/{pid}/schedule", json={"scheduled_at": later})
    assert r.status_code == 200 and shown(r.json()) == ["instagram"], r.text
    r = await _client(s["owner"]).post(f"/api/cm/posts/{pid}/hold")
    assert sorted(shown(r.json())) == ["instagram", "podcast"]


async def test_old_mobile_notifications_capabilities_and_sharing_hide_podcast(env, tmp_path):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    for platform, account in (("podcast", s["show"]), ("instagram", s["ig"]), (None, None)):
        data = {"type": "published", "pref": "published"}
        if platform:
            data.update(platform=platform, account_id=account)
        db.add(CmNotification(user_id=s["owner"], kind="published", title=f"Publié {platform}", data=data))
    await db.commit()
    member = await _user(db, "member@t.dev")
    db.add(CmGroupShare(group_id=s["group"], email="member@t.dev", user_id=member, role="editor", status="accepted"))
    await db.commit()

    async def seen(owner_client: httpx.AsyncClient, member_client: httpx.AsyncClient) -> dict:
        notifs = (await owner_client.get("/api/cm/notifications")).json()
        settings_ = (await owner_client.get("/api/cm/notifications/settings")).json()
        caps = (await owner_client.get("/api/cm/me/capabilities")).json()
        people = (await owner_client.get("/api/cm/sharing/people")).json()
        shared = (await member_client.get("/api/cm/sharing/shared-with-me")).json()
        return {"bell": sorted(n["title"] for n in notifs["items"]), "unread": notifs["unread"],
                "settings": sorted(a["platform"] for a in settings_["accounts"]),
                "capabilities": sorted(a["platform"] for a in caps["accounts"]),
                "people": [(p["accounts"], [g["accounts"] for g in p["groups"]]) for p in people],
                "shared": [(sh["accounts"], [g["accounts"] for g in sh["groups"]]) for sh in shared]}

    old = await seen(_client(s["owner"], app_name="cm-mobile"), _client(member, app_name="cm-mobile"))
    assert old == {"bell": ["Publié None", "Publié instagram"], "unread": 2, "settings": ["instagram"],
                   "capabilities": ["instagram"], "people": [(1, [1])], "shared": [(1, [1])]}
    site = await seen(_client(s["owner"]), _client(member))
    assert site == {"bell": ["Publié None", "Publié instagram", "Publié podcast"], "unread": 3,
                    "settings": ["instagram", "podcast"], "capabilities": ["instagram", "podcast"],
                    "people": [(2, [2])], "shared": [(2, [2])]}
    r = await _client(s["owner"], app_name="cm-mobile").post("/api/cm/sharing/give", json={
        "email": "member@t.dev", "role": "editor", "group_id": s["group"], "accounts": []})
    assert r.status_code == 200 and [a["platform"] for a in r.json()["group"]["accounts"]] == ["instagram"]


async def test_push_of_podcast_target_only_to_apps_that_know_podcast(env, tmp_path):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    tokens = {"old": "ExponentPushToken[oldoldoldold]", "new": "ExponentPushToken[newnewnewnew]"}
    refresh = {}
    for name, push in tokens.items():
        refresh[name] = secrets.token_urlsafe(32)
        db.add(CmMobileDevice(user_id=s["owner"], token_hash=hashlib.sha256(refresh[name].encode()).hexdigest(),
                              last_used_at=utcnow()))
    await db.commit()
    plain = _client(app_name="cm-mobile")
    r = await plain.put("/api/cm/mobile/push", json={"refresh_token": refresh["old"], "push_token": tokens["old"]})
    assert r.status_code == 200, r.text
    r = await _client(app_name="cm-mobile", platforms=ALL).put(
        "/api/cm/mobile/push", json={"refresh_token": refresh["new"], "push_token": tokens["new"]})
    assert r.status_code == 200, r.text
    devices = {d.push_token: d.platforms for d in (await db.execute(select(CmMobileDevice))).scalars()}
    assert devices == {tokens["old"]: None, tokens["new"]: ALL}

    msgs = [m for m in await cm_push.collect(db) if m["data"].get("type") == "published"]
    assert [(m["to"], m["title"]) for m in msgs] == [(tokens["new"], "Épisode publié")]
    assert msgs[0]["body"] == "Le roi grenouille : dans le flux du podcast"
    bell = (await db.execute(select(CmNotification).where(CmNotification.kind == "published"))).scalars().all()
    assert [n.title for n in bell] == ["Épisode publié"]


async def test_old_mobile_cannot_write_a_podcast_only_post(env, tmp_path):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    old = _client(s["owner"], app_name="cm-mobile")
    for pid in s["posts"]:
        r = await old.patch(f"/api/cm/posts/{pid}", json={"ref": f"contes/khm-{pid}"})
        assert r.status_code == 404 and r.json()["detail"] == "Publication introuvable", r.text
        r = await old.post(f"/api/cm/posts/{pid}/targets", json={"targets": [{"platform": "instagram",
                                                                               "account_id": s["ig"]}]})
        assert r.status_code == 404 and r.json()["detail"] == "Publication introuvable", r.text
        targets = (await db.execute(select(CmTarget.platform).where(CmTarget.post_id == pid))).scalars().all()
        assert targets == ["podcast"]
        r = await _client(s["owner"]).patch(f"/api/cm/posts/{pid}", json={"ref": f"contes/khm-{pid}"})
        assert r.status_code == 200, r.text


async def test_old_mobile_invitation_counts_known_accounts_only(env, tmp_path):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    member = await _user(db, "member@t.dev")
    r = await _client(s["owner"]).post(f"/api/cm/groups/{s['group']}/shares",
                                       json={"email": "member@t.dev", "role": "editor"})
    assert r.status_code in (200, 201), r.text
    old = (await _client(member, app_name="cm-mobile").get("/api/cm/invitations")).json()
    site = (await _client(member).get("/api/cm/invitations")).json()
    assert [i["accounts"] for i in old] == [1] and [i["accounts"] for i in site] == [2]


async def test_old_mobile_assistant_status_hides_podcast(env, tmp_path, monkeypatch):
    db, started, _launched = env
    s = await _setup(db, started, tmp_path)
    monkeypatch.setattr(settings, "CM_MCP_ENABLED", True)
    monkeypatch.setattr(settings, "CM_ASSISTANT_TOKEN_KEY", "k" * 48)
    monkeypatch.setattr(settings, "CM_ASSISTANT_BOT_KEY", "pk_assistant_podcast_000000000")
    old = _client(s["owner"], app_name="cm-mobile")
    r = await old.get("/api/cm/assistant/status")
    assert r.status_code == 200 and [a["platform"] for a in r.json()["accounts"]] == ["instagram"], r.text
    site = (await _client(s["owner"]).get("/api/cm/assistant/status")).json()
    assert [a["platform"] for a in site["accounts"]] == ["instagram", "podcast"]
    r = await old.put(f"/api/cm/assistant/accounts/podcast/{s['show']}/permissions",
                      json={"stats": True, "planning": True, "captions": True})
    assert r.status_code == 404
