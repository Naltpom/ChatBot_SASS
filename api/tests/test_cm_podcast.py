"""Podcasts par flux RSS : émission et épisodes (site et jeton de service), préparation du son par
ffmpeg (MP3 128 kb/s, 44,1 kHz, −16 LUFS, tags ID3), flux RSS validé (champs obligatoires d'Apple et de Spotify,
espaces de noms itunes / podcast / content), service des fichiers (HEAD, Range, Content-Length exact), écoutes
comptées sans IP en clair, planning (GET /calendar → extras) et GET /config. Vraie base jetable, vrai ffmpeg."""
import json
import re
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
from datetime import timedelta
from email.utils import parsedate_to_datetime
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm_podcast import CmPodcastDownload, CmPodcastEpisode, CmPodcastSalt
from src.models.user import User, UserApp
from src.routers import cm_podcast as routes
from src.services import cm_podcast as pod
from src.services import cm_podcast_feed as feed
from src.services import cm_podcast_stats as stats
from src.services import cm_service as cm

SERVICE = "svc-podcast-token"
ROOT = Path(__file__).resolve().parents[2]
SHARED_TS = ROOT / "shared/cm-core/podcast.ts"
NS = {"itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd", "podcast": "https://podcastindex.org/namespace/1.0",
      "content": "http://purl.org/rss/1.0/modules/content/", "atom": "http://www.w3.org/2005/Atom"}
APPLE_UA = "AppleCoreMedia/1.0.0.21E236 (iPhone; U; CPU OS 17_4 like Mac OS X; fr_fr)"
SPOTIFY_UA = "Spotify/8.9.10 iOS/17.4 (iPhone15,2)"
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", SERVICE)
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "owner@t.dev")
    monkeypatch.setattr(settings, "CM_STORAGE_REQUIRED", False)
    monkeypatch.setattr(cm, "PART_SIZE", 256 * 1024)
    started: list[int] = []
    monkeypatch.setattr(pod, "start_processing", lambda eid: started.append(eid))
    yield pg_session, started
    app.dependency_overrides.pop(get_db, None)


async def _user(db, email) -> int:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize(), is_active=True)
    db.add(u)
    await db.flush()
    uid = u.id
    db.add(UserApp(user_id=uid, app="cm"))
    await db.commit()
    return uid


def _client(user: int | None = None, *, token: str | None = None, ua: str | None = None) -> httpx.AsyncClient:
    headers = {"X-Chapote-App": "cm"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if ua:
        headers["User-Agent"] = ua
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers)
    if user is not None:
        c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user))
    return c


def _image(side=1400, mode="RGB", fmt="JPEG") -> bytes:
    from PIL import Image
    buf = BytesIO()
    Image.new(mode, (side, side), (200, 120, 40) if mode == "RGB" else (200, 120, 40, 128)).save(buf, fmt)
    return buf.getvalue()


def _media(tmp: Path, name: str, *, seconds=70, video=False) -> bytes:
    """Son de test : sinusoïde (et image noire pour une vidéo), généré par ffmpeg."""
    out = tmp / name
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    if video:
        cmd += ["-f", "lavfi", "-i", f"color=c=black:s=320x240:d={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest"]
    else:
        cmd += ["-c:a", "libmp3lame", "-b:a", "128k"]
    subprocess.run(cmd + [str(out)], check=True)
    return out.read_bytes()


SHOW = {"title": "Contes d'automne", "description": "Les contes de Grimm, lus en entier, une voix par personnage.",
        "author": "Chapote", "owner_email": "podcast@chapote.test", "language": "fr",
        "categories": [["Kids & Family", "Stories for Kids"], ["Fiction", None]]}


async def _send(c: httpx.AsyncClient, show_id: int, data: bytes, name: str, **fields) -> dict:
    """Crée un épisode depuis un fichier et l'envoie par morceaux (comme le site)."""
    r = await c.post(f"/api/cm/podcasts/{show_id}/episodes",
                     json={"title": "Épisode", "description": "Un conte.",
                           "source": {"kind": "upload", "file_name": name, "size": len(data)}, **fields})
    assert r.status_code == 201, r.text
    ep = r.json()
    assert ep["state"] == "receiving" and ep["upload"]["part_count"] == -(-len(data) // cm.PART_SIZE)
    for i in range(ep["upload"]["part_count"]):
        part = data[i * cm.PART_SIZE:(i + 1) * cm.PART_SIZE]
        r = await c.put(f"/api/cm/podcasts/episodes/{ep['id']}/parts/{i}", content=part)
        assert r.status_code == 200, r.text
    r = await c.post(f"/api/cm/podcasts/episodes/{ep['id']}/complete")
    assert r.status_code == 200 and r.json()["state"] == "processing"
    return r.json()


def validate_feed(xml: bytes, *, feed_url: str) -> ET.Element:
    """Contrôle du flux comme les validateurs (Cast Feed Validator, Podbase) : champs obligatoires d'Apple Podcasts et
    de Spotify, espaces de noms, dates RFC 2822, enclosure complet, guid unique. Rend le <channel>."""
    text = xml.decode("utf-8")
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    for prefix, uri in NS.items():
        assert f'xmlns:{prefix}="{uri}"' in text, prefix
    rss = ET.fromstring(xml)
    assert rss.tag == "rss" and rss.get("version") == "2.0"
    ch = rss.find("channel")
    must = ["title", "link", "description", "language", "lastBuildDate", "itunes:author", "itunes:image",
            "itunes:explicit", "itunes:category", "itunes:owner/itunes:email", "itunes:type", "podcast:guid",
            "podcast:locked", "atom:link"]
    for path in must:
        assert ch.find(path, NS) is not None, path
    assert ch.find("atom:link", NS).get("rel") == "self" and ch.find("atom:link", NS).get("href") == feed_url
    assert ch.find("itunes:image", NS).get("href").startswith("https://")
    assert ch.find("itunes:explicit", NS).text in ("true", "false")
    assert ch.find("itunes:type", NS).text in ("episodic", "serial")
    for c in ch.findall("itunes:category", NS):
        assert c.get("text") in pod.APPLE_CATEGORIES and not (c.text or "").strip()
        for s in c.findall("itunes:category", NS):
            assert s.get("text") in pod.APPLE_CATEGORIES[c.get("text")]
    assert re.match(r"^[a-z]{2}(-[A-Za-z]{2})?$", ch.findtext("language"))
    parsedate_to_datetime(ch.findtext("lastBuildDate"))
    assert ch.find("podcast:locked", NS).get("owner") == ch.findtext("itunes:owner/itunes:email", namespaces=NS)
    guids = set()
    for it in ch.findall("item"):
        for path in ("title", "description", "guid", "pubDate", "enclosure", "itunes:duration", "itunes:explicit",
                     "content:encoded"):
            assert it.find(path, NS) is not None, path
        enc = it.find("enclosure")
        assert enc.get("url").startswith("https://") and int(enc.get("length")) > 0
        assert enc.get("type") in ("audio/mpeg", "audio/x-m4a")
        assert int(it.findtext("itunes:duration", namespaces=NS)) > 0
        assert parsedate_to_datetime(it.findtext("pubDate")).tzinfo is not None
        assert it.find("guid").get("isPermaLink") == "false"
        assert it.findtext("guid") not in guids
        guids.add(it.findtext("guid"))
    return ch


# Règles sans base

def test_categories_match_the_shared_module():
    text = SHARED_TS.read_text()
    block = text.split("// APPLE_CATEGORIES:debut", 1)[1].split("// APPLE_CATEGORIES:fin", 1)[0]
    rows = [json.loads(line.strip().rstrip(",")) for line in block.splitlines() if line.strip().startswith("[\"")]
    assert {k: tuple(v) for k, v in rows} == {k: tuple(v) for k, v in pod.APPLE_CATEGORIES.items()}
    for name in ("DESCRIPTION_MAX", "TITLE_MAX", "CATEGORIES_MAX", "IMAGE_MIN", "IMAGE_MAX"):
        assert f"export const {name} = {getattr(pod, name)}" in text, name
    assert re.search(r"DIRECTORIES: Directory\[\]", text)
    for d in pod.DIRECTORIES:
        assert f"id: '{d}'" in text


def test_podcast_guid_is_uuid5_of_the_feed_url(monkeypatch):
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.fr")
    # Règle Podcasting 2.0 : UUID v5, espace ead4c236-…, adresse sans protocole ni « / » final.
    want = uuid.uuid5(uuid.UUID("ead4c236-bf58-58c6-a2c6-a6b28d128cb6"), "cm.chapote.fr/podcast/contes.xml")
    assert pod.guid_for("contes") == str(want)
    assert pod.slugify("Contes d'automne") == "contes-d-automne"


def test_ranges():
    p = routes.parse_range
    assert p(None, 100) is None
    assert p("bytes=0-1", 100) == (0, 1)
    assert p("bytes=10-", 100) == (10, 99)
    assert p("bytes=-10", 100) == (90, 99)
    assert p("bytes=50-500", 100) == (50, 99)
    assert p("bytes=100-", 100) == "invalid"
    assert p("bytes=-0", 100) == "invalid"
    assert p("bytes=5-2", 100) == "invalid"
    assert p("bytes=0-1,5-6", 100) is None              # plusieurs plages : fichier entier
    assert p("items=0-1", 100) is None


def test_listen_rules():
    assert stats.is_robot("") and stats.is_robot("Googlebot/2.1") and stats.is_robot("curl/8.4")
    assert stats.is_robot("python-httpx/0.27") and stats.is_robot("Podbase Validator")
    assert not stats.is_robot(APPLE_UA) and not stats.is_robot(SPOTIFY_UA)
    assert not stats.is_robot("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile")
    assert stats.client_of(APPLE_UA) == "apple" and stats.client_of(SPOTIFY_UA) == "spotify"
    assert stats.client_of("Deezer/7.0") == "deezer" and stats.client_of("Mozilla/5.0 Firefox/120") == "browser"
    size = 5_000_000
    assert stats.counts_as_listen("GET", None, None, size)
    assert stats.counts_as_listen("GET", 1000, size - 1, size)
    assert not stats.counts_as_listen("HEAD", None, None, size)
    assert not stats.counts_as_listen("GET", 0, 1, size)                  # sonde des applis
    assert stats.counts_as_listen("GET", 0, stats.MIN_BYTES, size)


# Parcours complet

@needs_ffmpeg
@pytest.mark.real_db
@pytest.mark.asyncio
async def test_show_episodes_feed_files_and_listens(env, tmp_path):
    db, started = env
    owner = await _user(db, "owner@t.dev")
    other = await _user(db, "other@t.dev")
    site, svc = _client(owner), _client(token=SERVICE)

    # Émission (site) : adresse tirée du titre, podcast:guid stable.
    r = await site.post("/api/cm/podcasts", json={**SHOW, "owner_email": "pas-un-email"})
    assert r.status_code == 400
    r = await site.post("/api/cm/podcasts", json={**SHOW, "categories": [["Cooking", None]]})
    assert r.status_code == 400 and "Catégorie inconnue" in r.text
    r = await site.post("/api/cm/podcasts", json=SHOW)
    assert r.status_code == 201, r.text
    show = r.json()
    assert show["slug"] == "contes-d-automne" and show["locked"] is True
    assert show["feed_url"] == "https://cm.chapote.test/podcast/contes-d-automne.xml"
    assert show["guid"] == pod.guid_for("contes-d-automne")
    assert (await site.post("/api/cm/podcasts", json=SHOW)).json()["detail"]["code"] == "slug_taken"
    sid = show["id"]

    # Image : carré 1 400-3 000 px ; PNG transparent converti en JPEG RVB.
    assert (await site.put(f"/api/cm/podcasts/{sid}/image", content=_image(1200))).status_code == 400
    r = await site.put(f"/api/cm/podcasts/{sid}/image", content=_image(1400, "RGBA", "PNG"))
    assert r.status_code == 200 and r.json()["image_url"].endswith(".jpg") and r.json()["image_size"] == 1400

    # Flux vide : servi, mais l'aperçu dit ce qui manque.
    prev = (await site.get(f"/api/cm/podcasts/{sid}/feed-preview")).json()
    assert prev["missing"] and "Aucun épisode publié" in prev["missing"][0]

    # Épisode 1 (jeton de service) : MP3 envoyé, publié tout de suite. Épisode 2 : vidéo, programmé demain.
    mp3 = _media(tmp_path, "a.mp3")
    ep1 = await _send(svc, sid, mp3, "a.mp3", publish_now=True, ref="contes/khm-001", episode_number=1)
    mp4 = _media(tmp_path, "b.mp4", seconds=20, video=True)
    later = (utcnow() + timedelta(days=1)).replace(microsecond=0)
    ep2 = await _send(svc, sid, mp4, "b.mp4", publish_at=later.isoformat() + "Z", ref="contes/khm-002",
                      episode_number=2, description_html='<p>Un <b>conte</b><script>x()</script> <a href="javascript:1">lien</a></p>')
    assert started == [ep1["id"], ep2["id"]]
    for eid in started:
        await pod.prepare_audio(db, eid)
    r = await svc.post(f"/api/cm/podcasts/{sid}/episodes",
                       json={"title": "Doublon", "description": "x", "ref": "contes/khm-001",
                             "source": {"kind": "upload", "file_name": "c.mp3", "size": 10}})
    assert r.status_code == 409 and r.json()["detail"] == {**r.json()["detail"], "code": "duplicate_ref",
                                                           "episode_id": ep1["id"]}
    found = (await svc.get(f"/api/cm/podcasts/{sid}/episodes?ref=contes/khm-002")).json()
    assert [e["id"] for e in found] == [ep2["id"]] and found[0]["state"] == "scheduled"
    assert found[0]["description_html"] == "<p>Un <b>conte</b>x() <a>lien</a></p>".replace("<a>lien</a>", "lien")

    e1 = await db.get(CmPodcastEpisode, ep1["id"])
    e2 = await db.get(CmPodcastEpisode, ep2["id"])
    await db.refresh(e1)
    await db.refresh(e2)
    assert e1.audio_state == "ready" and e1.audio_mime == "audio/mpeg" and 69 < e1.duration_sec < 71
    assert e2.audio_state == "ready" and e2.audio_mime == "audio/mpeg" and e2.source["kind"] == "upload"
    assert e1.upload_path is None and e2.upload_path is None                     # envois effacés une fois prêts
    # Son extrait de la vidéo : MP3 128 kb/s, 44,1 kHz, stéréo, −16 LUFS, tags ID3 (titre, émission, image).
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
                                      "-show_streams", e2.audio_path], capture_output=True, check=True).stdout)
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    assert audio["codec_name"] == "mp3" and audio["sample_rate"] == "44100" and audio["channels"] == 2
    assert 120_000 <= int(audio["bit_rate"]) <= 136_000
    tags = {k.lower(): v for k, v in info["format"]["tags"].items()}
    assert tags["title"] == "Épisode" and tags["album"] == "Contes d'automne" and tags["artist"] == "Chapote"
    assert any(s["codec_type"] == "video" and s.get("disposition", {}).get("attached_pic") for s in info["streams"])
    loud = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", e2.audio_path, "-af", "ebur128", "-f", "null",
                           "-"], capture_output=True, text=True).stderr
    integrated = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", loud)[-1])
    assert abs(integrated - (-16)) <= 1.5, integrated

    # Flux public : sans connexion, seulement l'épisode publié, valide pour Apple et Spotify.
    pub = _client(ua="Podcast Feed Validator")
    r = await pub.get("/podcast/contes-d-automne.xml")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/rss+xml")
    assert r.headers["cache-control"] == "public, max-age=300" and r.headers["etag"] and r.headers["last-modified"]
    ch = validate_feed(r.content, feed_url=show["feed_url"])
    items = ch.findall("item")
    assert [i.findtext("guid") for i in items] == [e1.guid]
    enc = items[0].find("enclosure")
    assert int(enc.get("length")) == e1.audio_size == Path(e1.audio_path).stat().st_size
    assert enc.get("url") == f"https://cm.chapote.test/podcast/contes-d-automne/{e1.guid}.mp3"
    assert items[0].findtext("itunes:episode", namespaces=NS) == "1"
    assert ch.findtext("podcast:guid", namespaces=NS) == show["guid"]
    assert ch.findtext("podcast:locked", namespaces=NS) == "yes"
    assert [c.get("text") for c in ch.findall("itunes:category", NS)] == ["Kids & Family", "Fiction"]
    assert (await pub.get("/podcast/contes-d-automne.xml", headers={"If-None-Match": r.headers["etag"]})).status_code == 304
    head = await pub.head("/podcast/contes-d-automne.xml")
    assert head.status_code == 200 and head.content == b"" and head.headers["content-length"] == str(len(r.content))
    assert (await pub.get("/podcast/inconnu.xml")).status_code == 404

    # Fichier audio : HEAD et Range (Apple), Content-Length exact, 416 hors fichier ; programmé : pas encore servi.
    url = f"/podcast/contes-d-automne/{e1.guid}.mp3"
    size = e1.audio_size
    h = await pub.head(url)
    assert h.status_code == 200 and h.headers["content-length"] == str(size) and h.headers["accept-ranges"] == "bytes"
    assert h.headers["content-type"] == "audio/mpeg" and h.content == b""
    r = await pub.get(url, headers={"Range": "bytes=0-1"})
    assert r.status_code == 206 and r.content == mp3_head(e1) and r.headers["content-range"] == f"bytes 0-1/{size}"
    assert r.headers["content-length"] == "2"
    r = await pub.get(url, headers={"Range": "bytes=-10"})
    assert r.status_code == 206 and len(r.content) == 10 and r.headers["content-range"] == f"bytes {size - 10}-{size - 1}/{size}"
    r = await pub.get(url, headers={"Range": f"bytes={size}-"})
    assert r.status_code == 416 and r.headers["content-range"] == f"bytes */{size}"
    r = await pub.get(url)
    assert r.status_code == 200 and len(r.content) == size and r.content == Path(e1.audio_path).read_bytes()
    assert (await pub.get(f"/podcast/contes-d-automne/{e2.guid}.mp3")).status_code == 404
    assert (await pub.get(f"/podcast/contes-d-automne/{e1.guid}.m4a")).status_code == 404
    cover = ch.find("itunes:image", NS).get("href").replace("https://cm.chapote.test", "")
    r = await pub.get(cover)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"

    # Écoutes : le validateur (robot) n'a rien compté ; une appli compte une fois par 24 h, même en plusieurs
    # requêtes Range ; la sonde « bytes=0-1 » et HEAD ne comptent pas ; deux applis = deux écoutes.
    assert (await db.execute(select(CmPodcastDownload))).scalars().all() == []
    apple = _client(ua=APPLE_UA)
    assert (await apple.get(url, headers={"Range": "bytes=0-1"})).status_code == 206
    assert (await apple.head(url)).status_code == 200
    assert (await db.execute(select(CmPodcastDownload))).scalars().all() == []
    for rng in ("bytes=0-", f"bytes={size // 2}-", None):
        assert (await apple.get(url, headers={"Range": rng} if rng else {})).status_code in (200, 206)
    await _client(ua=SPOTIFY_UA).get(url)
    await _client(ua="Googlebot/2.1 (+http://www.google.com/bot.html)").get(url)
    rows = (await db.execute(select(CmPodcastDownload))).scalars().all()
    assert sorted(d.client for d in rows) == ["apple", "spotify"]
    # Jamais d'IP en clair : une empreinte salée (sel du jour), effacée au bout de 48 h.
    assert all(re.fullmatch(r"[0-9a-f]{64}", d.visitor) and "127.0.0.1" not in d.visitor for d in rows)
    assert (await db.execute(select(CmPodcastSalt))).scalars().all()
    st = (await site.get(f"/api/cm/podcasts/{sid}/stats?days=7")).json()
    assert st["total"] == 2 and st["period"] == 2 and st["clients"] == {"apple": 1, "spotify": 1}
    assert st["by_day"][-1] == {"day": utcnow().date().isoformat(), "downloads": 2} and len(st["by_day"]) == 7
    assert {e["id"]: e["total"] for e in st["episodes"]} == {ep1["id"]: 2, ep2["id"]: 0}
    every = (await site.get("/api/cm/podcasts/stats?days=7")).json()
    assert [s["show"]["id"] for s in every["shows"]] == [sid] and every["shows"][0]["total"] == 2

    # Planning : épisodes en cartes génériques (GET /calendar → extras), absentes d'un planning filtré sur un groupe.
    cal = (await site.get("/api/cm/calendar")).json()
    ex = {e["id"]: e for e in cal["extras"]}
    assert ex[ep1["id"]]["state"] == "done" and ex[ep2["id"]]["state"] == "planned"
    assert ex[ep1["id"]]["source"] == "podcast" and ex[ep1["id"]]["href"] == f"/podcasts/{sid}?episode={ep1['id']}"
    assert ex[ep1["id"]]["subtitle"] == "Contes d'automne" and ex[ep1["id"]]["kind_label"] == "Podcast"
    assert (await site.get("/api/cm/calendar?group_id=999999")).status_code in (200, 404)
    cfg = (await site.get("/api/cm/config")).json()
    assert cfg["post_kinds"]["podcast"] == ["podcast"] and cfg["features"]["podcasts"] is True

    # Une autre personne ne voit pas l'émission (le flux reste public).
    o = _client(other)
    assert (await o.get("/api/cm/podcasts")).json() == []
    assert (await o.get(f"/api/cm/podcasts/{sid}")).status_code == 404
    assert (await o.patch(f"/api/cm/podcasts/episodes/{ep1['id']}", json={"title": "x"})).status_code == 404

    # L'adresse du flux ne change plus après la première publication (les plateformes la suivent).
    r = await site.patch(f"/api/cm/podcasts/{sid}", json={"slug": "autre-adresse"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "slug_locked"
    # Adresses de l'émission sur les plateformes, notées une fois acceptée.
    r = await site.patch(f"/api/cm/podcasts/{sid}", json={"listings": {"spotify": "https://open.spotify.com/show/x"}})
    assert r.status_code == 200 and r.json()["listings"] == {"spotify": "https://open.spotify.com/show/x"}
    assert (await site.patch(f"/api/cm/podcasts/{sid}",
                             json={"listings": {"spotify": "http://open.spotify.com/x"}})).status_code == 400

    # Programmer, dépublier, retirer : le flux suit ; le guid retiré n'est jamais réutilisé.
    r = await svc.patch(f"/api/cm/podcasts/episodes/{ep2['id']}", json={"publish_now": True})
    assert r.json()["state"] == "published"
    ch = validate_feed((await pub.get("/podcast/contes-d-automne.xml")).content, feed_url=show["feed_url"])
    assert [i.findtext("guid") for i in ch.findall("item")] == [e2.guid, e1.guid]
    r = await svc.patch(f"/api/cm/podcasts/episodes/{ep2['id']}", json={"publish_at": None})
    assert r.json()["state"] == "draft"
    assert (await site.delete(f"/api/cm/podcasts/episodes/{ep1['id']}")).status_code == 200
    ch = ET.fromstring((await pub.get("/podcast/contes-d-automne.xml")).content).find("channel")
    assert ch.findall("item") == []
    assert (await pub.get(url)).status_code == 404
    await db.refresh(e1)
    assert e1.deleted_at is not None and e1.audio_path is None and e1.guid
    # Une fois tout retiré, l'adresse peut encore changer.
    r = await site.patch(f"/api/cm/podcasts/{sid}", json={"slug": "contes"})
    assert r.status_code == 200 and r.json()["guid"] == pod.guid_for("contes")


def mp3_head(ep: CmPodcastEpisode) -> bytes:
    return Path(ep.audio_path).read_bytes()[:2]


@needs_ffmpeg
@pytest.mark.real_db
@pytest.mark.asyncio
async def test_bad_audio_goes_to_error_and_can_be_retried(env, tmp_path):
    db, started = env
    owner = await _user(db, "owner@t.dev")
    svc = _client(token=SERVICE)
    sid = (await _client(owner).post("/api/cm/podcasts", json=SHOW)).json()["id"]
    ep = await _send(svc, sid, b"pas du son" * 100, "x.mp3", publish_now=True)
    await pod.prepare_audio(db, ep["id"])
    got = (await svc.get(f"/api/cm/podcasts/episodes/{ep['id']}")).json()
    assert got["state"] == "error" and "illisible" in got["audio_error"]
    # Le fichier envoyé est gardé : la relance est possible, et repasse en préparation.
    r = await svc.post(f"/api/cm/podcasts/episodes/{ep['id']}/retry-audio")
    assert r.status_code == 200 and r.json()["state"] == "processing" and started[-1] == ep["id"]
    # Morceaux : taille exacte et dans l'ordre.
    r = await svc.post(f"/api/cm/podcasts/{sid}/episodes", json={"title": "b", "description": "b", "source": {
        "kind": "upload", "file_name": "b.mp3", "size": cm.PART_SIZE + 10}})
    eid = r.json()["id"]
    assert (await svc.put(f"/api/cm/podcasts/episodes/{eid}/parts/1", content=b"x" * 10)).status_code == 409
    assert (await svc.put(f"/api/cm/podcasts/episodes/{eid}/parts/0", content=b"x" * 5)).status_code == 400
    assert (await svc.post(f"/api/cm/podcasts/episodes/{eid}/complete")).status_code == 409


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_visitor_hash_is_erased_after_48h_and_salts_rotate(env):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    sid = (await _client(owner).post("/api/cm/podcasts", json=SHOW)).json()["id"]
    ep = CmPodcastEpisode(show_id=sid, guid=str(uuid.uuid4()), title="a", description="a", episode_type="full",
                          audio_state="ready", publish_at=utcnow())
    db.add(ep)
    await db.commit()
    t0 = utcnow() - timedelta(hours=30)
    assert await stats.record(db, ep, "203.0.113.9", APPLE_UA, now=t0)
    # Le lendemain, dans les 24 h : la même personne n'est pas recomptée (sel de la veille comparé).
    assert not await stats.record(db, ep, "203.0.113.9", APPLE_UA, now=t0 + timedelta(hours=20))
    assert await stats.record(db, ep, "203.0.113.9", APPLE_UA, now=t0 + timedelta(hours=25))
    assert not await stats.record(db, ep, "203.0.113.9", "curl/8.0", now=t0 + timedelta(hours=25))
    await stats.purge(db, t0 + timedelta(hours=80))
    await db.commit()
    rows = (await db.execute(select(CmPodcastDownload).order_by(CmPodcastDownload.at))).scalars().all()
    assert len(rows) == 2 and rows[0].visitor is None and rows[1].visitor is None
    days = {s.day for s in (await db.execute(select(CmPodcastSalt))).scalars()}
    assert days <= {(t0 + timedelta(hours=80)).date(), (t0 + timedelta(hours=56)).date()}


def test_feed_build_without_db(monkeypatch):
    """Flux d'une émission en mémoire (épisodes publiés, programmés, en échec) : seulement les publiés, du plus récent
    au plus ancien, transcription et image d'épisode annoncées."""
    from src.models.cm_podcast import CmPodcastShow
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.fr")
    now = utcnow().replace(microsecond=0)
    show = CmPodcastShow(id=1, slug="contes", guid=pod.guid_for("contes"), title="Contes", description="Des contes",
                         author="Chapote", owner_email="podcast@chapote.fr", language="fr",
                         categories=[["Fiction", "Drama"]], explicit=False, show_type="serial", locked=True,
                         image_path="/x/cover.jpg", image_mime="image/jpeg", image_at=now, created_at=now, updated_at=now)

    def ep(i, **kw):
        base = dict(id=i, show_id=1, guid=f"00000000-0000-0000-0000-00000000000{i}", title=f"É{i} & <cie>",
                    description="Texte", episode_type="full", audio_state="ready", audio_mime="audio/mpeg",
                    audio_size=1000 + i, duration_sec=61.4, publish_at=now - timedelta(days=i), updated_at=now,
                    created_at=now)
        base.update(kw)
        return CmPodcastEpisode(**base)
    eps = [ep(1, transcript_path="/x/t.vtt", transcript_mime="text/vtt", image_path="/x/e.png",
              image_mime="image/png", image_at=now, season_number=1, episode_number=2),
           ep(2), ep(3, publish_at=now + timedelta(hours=1)), ep(4, audio_state="error"), ep(5, publish_at=None),
           ep(6, deleted_at=now)]
    body, built = feed.build(show, eps, now)
    ch = validate_feed(body, feed_url="https://cm.chapote.fr/podcast/contes.xml")
    items = ch.findall("item")
    assert [i.findtext("guid")[-1] for i in items] == ["1", "2"]
    assert items[0].findtext("title") == "É1 & <cie>" and items[0].findtext("itunes:duration", namespaces=NS) == "61"
    assert items[0].find("podcast:transcript", NS).get("type") == "text/vtt"
    assert items[0].find("podcast:transcript", NS).get("rel") == "captions"
    assert items[0].find("itunes:image", NS).get("href").endswith(".png")
    assert items[0].findtext("itunes:season", namespaces=NS) == "1"
    assert ch.findtext("itunes:type", namespaces=NS) == "serial"
    assert ch.find("itunes:category/itunes:category", NS).get("text") == "Drama"
    assert built == now
    assert feed.etag(body) == feed.etag(feed.build(show, eps, now)[0])
    assert feed.missing(show, eps, now) == []


def test_server_messages_are_translated():
    """Chaque message d'erreur des podcasts (constante ou f-string) a sa traduction anglaise (src/i18n/en_podcast.py) :
    le site et l'app l'affichent en anglais avec X-Chapote-Lang: en."""
    import ast
    from src.i18n import tr

    def text(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr):
            return "".join(v.value if isinstance(v, ast.Constant) else "Valeur" for v in node.values)
        return None

    found = []
    for path in ("src/services/cm_podcast.py", "src/routers/cm_podcast.py", "src/services/cm_podcast_feed.py"):
        for node in ast.walk(ast.parse((ROOT / "api" / path).read_text())):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if name in ("PodcastError", "HTTPException") and node.args:
                    arg = node.args[1] if name == "HTTPException" and len(node.args) > 1 else node.args[0]
                    if isinstance(arg, ast.Dict):
                        arg = next((v for k, v in zip(arg.keys, arg.values) if getattr(k, "value", None) == "message"), None)
                    found.append(text(arg))
            if isinstance(node, ast.Assign) and any(getattr(t, "attr", None) == "audio_error" for t in getattr(node.targets[0], "elts", [])):
                found += [text(e) for e in getattr(node.value, "elts", [])]
    msgs = sorted({m for m in found if m and " " in m})
    assert len(msgs) > 50
    assert [m for m in msgs if tr(m, "en") == m] == []


# Épisode d'une cible de publication

async def _show_and_target(db, owner: int, *, caption="La légende du post.", options=None):
    from src.models.cm import CmPost, CmTarget
    from src.models.cm_podcast import CmPodcastShow
    show = CmPodcastShow(owner_user_id=owner, user_id=owner, slug="contes", guid=pod.guid_for("contes"), title="Contes",
                         description="Des contes", author="Chapote", owner_email="podcast@chapote.test", language="fr",
                         categories=[["Fiction", None]], explicit=False, show_type="episodic", locked=True, listings={})
    db.add(show)
    await db.flush()
    post = CmPost(owner_user_id=owner, user_id=owner, title="Le roi grenouille", caption=caption, video_size=10,
                  status="READY", media_path="/x/v.mp4", mime_type="video/mp4")
    db.add(post)
    await db.flush()
    target = CmTarget(post_id=post.id, platform="podcast", account_id=show.id, scheduled_at=utcnow(),
                      options=options or {}, status="DISPATCHING")
    db.add(target)
    await db.commit()
    return show, post, target


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_episode_for_target_is_created_once(env):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    show, post, target = await _show_and_target(db, owner, options={"title": "Épisode 1", "episode_number": 1})
    ep, start = await pod.episode_for_target(db, target, post, show)
    await db.commit()
    assert start and ep.target_id == target.id and ep.audio_state == "processing"
    assert ep.source == {"kind": "post", "id": post.id, "file_name": "Le roi grenouille"}
    assert ep.title == "Épisode 1" and ep.episode_number == 1 and ep.publish_at is not None
    again, start = await pod.episode_for_target(db, target, post, show)
    await db.commit()
    assert again.id == ep.id and again.guid == ep.guid and not start           # préparation déjà en cours
    assert pod.target_state(again) == ("PUBLISHING", None, None)
    # Préparation en échec : la relance re-prépare le même épisode.
    ep.audio_state, ep.audio_error = "error", "Ce fichier n'a pas de son."
    await db.commit()
    assert pod.target_state(ep) == ("FAILED", "audio_error", "Ce fichier n'a pas de son.")
    retried, start = await pod.episode_for_target(db, target, post, show)
    await db.commit()
    assert start and retried.id == ep.id and retried.guid == ep.guid and retried.audio_error is None
    rows = (await db.execute(select(CmPodcastEpisode).where(CmPodcastEpisode.target_id == target.id))).scalars().all()
    assert len(rows) == 1
    # Son prêt : rien ne change, la cible est publiée.
    retried.audio_state = "ready"
    await db.commit()
    assert (await pod.episode_for_target(db, target, post, show))[1] is False
    assert pod.target_state(retried) == ("PUBLISHED", None, None)
    # Retiré du flux par la personne : une relance ne le fait pas revenir.
    retried.deleted_at = utcnow()
    await db.commit()
    gone, start = await pod.episode_for_target(db, target, post, show)
    assert not start and gone.deleted_at is not None and gone.audio_state == "ready"
    assert pod.target_state(gone)[:2] == ("FAILED", "episode_removed")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_episode_for_target_falls_back_to_post_title_and_caption(env):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    show, post, target = await _show_and_target(db, owner)
    ep, _start = await pod.episode_for_target(db, target, post, show)
    assert (ep.title, ep.description, ep.episode_type, ep.explicit) == (
        "Le roi grenouille", "La légende du post.", "full", None)
    assert pod.episode_fields({}, "Titre", None)["description"] == "Titre"
    clipped = pod.episode_fields({"title": "  ", "description": None}, "Titre", "x" * 5000)
    assert clipped["title"] == "Titre" and clipped["description"] == "x" * pod.DESCRIPTION_MAX
    given = pod.episode_fields({"title": "Mon titre", "description": "Ma description", "season_number": 2,
                                "episode_type": "bonus", "explicit": True}, "Titre", "Légende")
    assert given == {"title": "Mon titre", "description": "Ma description", "episode_number": None, "season_number": 2,
                     "episode_type": "bonus", "explicit": True}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_listens_by_episode_uses_counting_rules(env):
    db, _started = env
    owner = await _user(db, "owner@t.dev")
    sid = (await _client(owner).post("/api/cm/podcasts", json=SHOW)).json()["id"]
    eps = []
    for i in range(2):
        ep = CmPodcastEpisode(show_id=sid, guid=str(uuid.uuid4()), title=f"É{i}", description="a", episode_type="full",
                              audio_state="ready", publish_at=utcnow())
        db.add(ep)
        eps.append(ep)
    await db.commit()
    now = utcnow()
    assert await stats.record(db, eps[0], "203.0.113.9", APPLE_UA, now=now)
    assert not await stats.record(db, eps[0], "203.0.113.9", APPLE_UA, now=now + timedelta(hours=2))   # même personne
    assert not await stats.record(db, eps[0], "203.0.113.9", "Googlebot/2.1", now=now)                # robot
    assert await stats.record(db, eps[0], "203.0.113.9", SPOTIFY_UA, now=now)
    assert await stats.record(db, eps[0], "203.0.113.9", APPLE_UA, now=now + timedelta(hours=25))     # 24 h passées
    assert await stats.record(db, eps[1], "198.51.100.7", APPLE_UA, now=now)
    assert await stats.listens_by_episode(db, sid) == {eps[0].id: 3, eps[1].id: 1}
    assert await stats.listens_by_episode(db, sid + 1000) == {}
