"""Client LinkedIn : activation, adresse d'autorisation, échange et rafraîchissement des jetons, profil OpenID, texte
« little text », publication (texte, image, plusieurs images, vidéo par morceaux, document), erreurs de LinkedIn,
hôtes d'envoi refusés, journaux sans secret ; jetons stockés (scopes, chiffrement, jeton valable, rafraîchissement,
« à reconnecter »). LinkedIn simulé par un httpx.MockTransport (aucun appel réseau)."""
import json
import logging
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import LinkedInAccount
from src.services import linkedin_service as li
from src.services.crypto import decrypt_secret, encrypt_secret

ACCESS, REFRESH, CODE, SECRET = "acc-tok-SECRET-1", "ref-tok-SECRET-1", "code-SECRET-xyz", "csecret-SECRET"
AUTHOR = "urn:li:person:abc123"
UPLOAD = "https://www.linkedin.com/dms-uploads/sp/upload-1"


class FakeLinkedIn:
    """Réponses programmées par (méthode, chemin, action) : la dernière se répète ; chaque requête est notée avec son
    corps lu."""

    def __init__(self):
        self.routes: dict = {}
        self.requests: list[tuple[httpx.Request, bytes]] = []

    def on(self, method: str, path: str, *responses, action: str = "") -> None:
        self.routes[(method, path, action)] = list(responses)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request, request.read()))
        action = request.url.params.get("action", "")
        queue = self.routes.get((request.method, request.url.path, action))
        if not queue:
            return httpx.Response(404, json={"message": "inconnu"})
        r = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(r, Exception):
            raise r
        status, body, *rest = r
        return httpx.Response(status, json=body, headers=rest[0] if rest else None)

    def calls(self, path: str) -> list[tuple[httpx.Request, bytes]]:
        return [(r, b) for r, b in self.requests if r.url.path == path]


@pytest.fixture
def fake(monkeypatch):
    f = FakeLinkedIn()
    monkeypatch.setattr(li, "_transport", httpx.MockTransport(f.handler))
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid-test")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", SECRET)
    monkeypatch.setattr(settings, "LINKEDIN_REDIRECT_URI", "https://cm.chapote.fr/linkedin/callback")
    monkeypatch.setattr(settings, "LINKEDIN_API_VERSION", "202611")
    return f


def form(body: bytes) -> dict:
    return {k: v[0] for k, v in parse_qs(body.decode()).items()}


def assert_versioned(request: httpx.Request) -> None:
    assert request.headers["Authorization"] == f"Bearer {ACCESS}"
    assert request.headers["Linkedin-Version"] == "202611"
    assert request.headers["X-Restli-Protocol-Version"] == "2.0.0"


# --------------------------------------------------------------------------- Configuration et OAuth

def test_enabled_only_with_id_and_secret(monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", None)
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", SECRET)
    assert li.is_enabled() is False
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "")
    assert li.is_enabled() is False
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", SECRET)
    assert li.is_enabled() is True


def test_authorize_url(fake):
    url = li.authorize_url("state-1")
    u = urlsplit(url)
    assert (u.scheme, u.hostname, u.path) == ("https", "www.linkedin.com", "/oauth/v2/authorization")
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    assert q == {"response_type": "code", "client_id": "cid-test", "state": "state-1",
                 "redirect_uri": "https://cm.chapote.fr/linkedin/callback",
                 "scope": "openid profile w_member_social"}
    assert "+" not in u.query and SECRET not in url


@pytest.mark.asyncio
async def test_exchange_code_sends_secret_in_body_only(fake):
    fake.on("POST", "/oauth/v2/accessToken", (200, {"access_token": ACCESS, "expires_in": 5184000,
                                                    "scope": "email,openid,profile,w_member_social"}))
    tok = await li.exchange_code(CODE)
    assert tok["access_token"] == ACCESS
    assert li.granted_scopes(tok) == ["email", "openid", "profile", "w_member_social"]
    (req, body), = fake.calls("/oauth/v2/accessToken")
    assert form(body) == {"grant_type": "authorization_code", "code": CODE, "client_id": "cid-test",
                          "client_secret": SECRET, "redirect_uri": "https://cm.chapote.fr/linkedin/callback"}
    assert CODE not in str(req.url) and SECRET not in str(req.url)


@pytest.mark.asyncio
async def test_refresh(fake):
    fake.on("POST", "/oauth/v2/accessToken", (200, {"access_token": "acc-2", "expires_in": 5184000,
                                                    "refresh_token": "ref-2", "refresh_token_expires_in": 31536000}))
    tok = await li.refresh(REFRESH)
    assert tok["refresh_token"] == "ref-2"
    (_, body), = fake.calls("/oauth/v2/accessToken")
    assert form(body)["grant_type"] == "refresh_token" and form(body)["refresh_token"] == REFRESH


@pytest.mark.asyncio
async def test_token_refused_by_oauth(fake):
    fake.on("POST", "/oauth/v2/accessToken", (400, {"error": "invalid_request",
                                                    "error_description": "authorization code expired"}))
    with pytest.raises(li.LinkedInError) as e:
        await li.exchange_code(CODE)
    assert e.value.code == "refused" and e.value.describe().startswith("LinkedIn a refusé")


@pytest.mark.asyncio
async def test_invalid_client_is_a_config_error_and_logs_no_secret(fake, caplog):
    fake.on("POST", "/oauth/v2/accessToken", (401, {"error": "invalid_client", "error_description": SECRET}))
    with caplog.at_level(logging.DEBUG, logger=li.logger.name):
        with pytest.raises(li.LinkedInError) as e:
            await li.refresh(REFRESH)
    assert e.value.code == "network"
    assert "invalid_client" in caplog.text
    for secret in (SECRET, REFRESH, CODE, ACCESS):
        assert secret not in caplog.text


@pytest.mark.asyncio
async def test_token_without_access_token(fake):
    fake.on("POST", "/oauth/v2/accessToken", (200, {"expires_in": 10}))
    with pytest.raises(li.LinkedInError) as e:
        await li.exchange_code(CODE)
    assert e.value.code == "network"


@pytest.mark.asyncio
async def test_userinfo(fake):
    fake.on("GET", "/v2/userinfo", (200, {"sub": "abc123", "name": "Ada Lovelace",
                                          "picture": "https://media.licdn.com/p.jpg"}))
    me = await li.userinfo(ACCESS)
    assert me["sub"] == "abc123" and li.person_urn(me["sub"]) == AUTHOR
    (req, _), = fake.calls("/v2/userinfo")
    assert req.url.host == "api.linkedin.com" and req.headers["Authorization"] == f"Bearer {ACCESS}"


@pytest.mark.asyncio
async def test_userinfo_without_sub(fake):
    fake.on("GET", "/v2/userinfo", (200, {"name": "x"}))
    with pytest.raises(li.LinkedInError):
        await li.userinfo(ACCESS)


# --------------------------------------------------------------------------- Erreurs de l'API

@pytest.mark.asyncio
@pytest.mark.parametrize("status,body,code", [
    (401, {"message": "Invalid access token"}, "invalid_token"),
    (403, {"message": "Not enough permissions"}, "scope_missing"),
    (429, {"message": "Throttle"}, "rate_limited"),
    (503, {}, "network"),
    (400, {"message": "Video is still processing"}, "media_processing"),
    (422, {"message": "commentary too long"}, "bad_request"),
])
async def test_api_errors(fake, status, body, code):
    fake.on("GET", "/v2/userinfo", (status, body))
    with pytest.raises(li.LinkedInError) as e:
        await li.userinfo(ACCESS)
    assert e.value.code == code


@pytest.mark.asyncio
async def test_network_error(fake):
    fake.on("GET", "/v2/userinfo", httpx.ConnectError("boom"))
    with pytest.raises(li.LinkedInError) as e:
        await li.userinfo(ACCESS)
    assert e.value.code == "network"
    assert "LinkedIn ne répond pas" in e.value.describe()


def test_unknown_error_describes_message():
    assert li.LinkedInError("bad_request", 422, "commentary too long").describe() == \
        "Erreur LinkedIn : commentary too long"


# --------------------------------------------------------------------------- Texte et publication

def test_escape_little_text():
    assert li.escape_little_text("(test) @nom #tag * _") == r"\(test\) \@nom \#tag \* \_"
    assert li.escape_little_text("a|b{c}d[e]f<g>h\\i~j") == r"a\|b\{c\}d\[e\]f\<g\>h\\i\~j"
    assert li.escape_little_text("Bonjour, ça va ? 👋") == "Bonjour, ça va ? 👋"


@pytest.mark.asyncio
async def test_create_text_post(fake):
    fake.on("POST", "/rest/posts", (201, {}, {"x-restli-id": "urn:li:share:7001"}))
    urn = await li.create_post(ACCESS, AUTHOR, "(test) @nom #tag * _")
    assert urn == "urn:li:share:7001"
    assert li.post_url(urn) == "https://www.linkedin.com/feed/update/urn:li:share:7001"
    (req, body), = fake.calls("/rest/posts")
    assert_versioned(req)
    sent = json.loads(body)
    assert sent == {"author": AUTHOR, "commentary": r"\(test\) \@nom \#tag \* \_", "visibility": "PUBLIC",
                    "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                                     "thirdPartyDistributionChannels": []},
                    "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}


@pytest.mark.asyncio
async def test_create_post_limits(fake):
    with pytest.raises(ValueError):
        await li.create_post(ACCESS, AUTHOR, "x" * (li.TEXT_MAX + 1))
    with pytest.raises(ValueError):
        await li.create_post(ACCESS, AUTHOR, "x", visibility="LOGGED_IN")
    assert fake.requests == []


@pytest.mark.asyncio
async def test_create_post_connections_with_content(fake):
    fake.on("POST", "/rest/posts", (201, {}, {"x-restli-id": "urn:li:ugcPost:9"}))
    content = li.media_content("urn:li:image:1", alt_text="Une image")
    await li.create_post(ACCESS, AUTHOR, "x" * li.TEXT_MAX, visibility="CONNECTIONS", content=content)
    sent = json.loads(fake.calls("/rest/posts")[0][1])
    assert sent["visibility"] == "CONNECTIONS"
    assert sent["content"] == {"media": {"id": "urn:li:image:1", "altText": "Une image"}}


@pytest.mark.asyncio
async def test_create_post_without_restli_id(fake):
    fake.on("POST", "/rest/posts", (201, {}))
    with pytest.raises(li.LinkedInError) as e:
        await li.create_post(ACCESS, AUTHOR, "x")
    assert e.value.code == "network"


def test_contents():
    assert li.media_content("urn:li:document:1", title="Rapport") == \
        {"media": {"id": "urn:li:document:1", "title": "Rapport"}}
    assert li.multi_image_content(["urn:li:image:1", "urn:li:image:2"], ["Alt 1", None]) == \
        {"multiImage": {"images": [{"id": "urn:li:image:1", "altText": "Alt 1"}, {"id": "urn:li:image:2"}]}}
    for n in (1, li.CAROUSEL_MAX + 1):
        with pytest.raises(ValueError):
            li.multi_image_content([f"urn:li:image:{i}" for i in range(n)])


# --------------------------------------------------------------------------- Envoi des fichiers

@pytest.mark.asyncio
async def test_upload_image(fake, tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b"\x89PNG-data")
    fake.on("POST", "/rest/images", (200, {"value": {"uploadUrl": UPLOAD, "image": "urn:li:image:1"}}),
            action="initializeUpload")
    fake.on("PUT", "/dms-uploads/sp/upload-1", (201, {}))
    assert await li.upload_image(ACCESS, AUTHOR, str(f)) == "urn:li:image:1"
    (init, body), = fake.calls("/rest/images")
    assert_versioned(init)
    assert json.loads(body) == {"initializeUploadRequest": {"owner": AUTHOR}}
    (put, data), = fake.calls("/dms-uploads/sp/upload-1")
    assert data == b"\x89PNG-data" and put.headers["Content-Length"] == str(len(data))


@pytest.mark.asyncio
async def test_upload_document(fake, tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.7 data")
    fake.on("POST", "/rest/documents", (200, {"value": {"uploadUrl": UPLOAD, "document": "urn:li:document:1"}}),
            action="initializeUpload")
    fake.on("PUT", "/dms-uploads/sp/upload-1", (201, {}))
    assert await li.upload_document(ACCESS, AUTHOR, str(f)) == "urn:li:document:1"
    assert fake.calls("/dms-uploads/sp/upload-1")[0][1] == b"%PDF-1.7 data"


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://evil.example/upload", "http://www.linkedin.com/up",
                                 "https://linkedin.com.evil.example/up", "https://www.linkedin.com:8443/up"])
async def test_upload_url_outside_linkedin_is_refused(fake, tmp_path, url):
    f = tmp_path / "a.png"
    f.write_bytes(b"x")
    fake.on("POST", "/rest/images", (200, {"value": {"uploadUrl": url, "image": "urn:li:image:1"}}),
            action="initializeUpload")
    with pytest.raises(ValueError):
        await li.upload_image(ACCESS, AUTHOR, str(f))
    assert all(r.method != "PUT" for r, _ in fake.requests)


@pytest.mark.asyncio
async def test_upload_video_in_parts(fake, tmp_path):
    data = bytes(range(256)) * 40
    f = tmp_path / "v.mp4"
    f.write_bytes(data)
    cut = 4000
    fake.on("POST", "/rest/videos", (200, {"value": {
        "video": "urn:li:video:1", "uploadToken": "upl-tok",
        "uploadInstructions": [
            {"uploadUrl": "https://www.linkedin.com/dms-uploads/v/part-1", "firstByte": 0, "lastByte": cut - 1},
            {"uploadUrl": "https://www.linkedin.com/dms-uploads/v/part-2", "firstByte": cut,
             "lastByte": len(data) - 1}]}}), action="initializeUpload")
    fake.on("PUT", "/dms-uploads/v/part-1", (200, {}, {"ETag": "etag-1"}))
    fake.on("PUT", "/dms-uploads/v/part-2", (200, {}, {"ETag": "etag-2"}))
    fake.on("POST", "/rest/videos", (200, {}), action="finalizeUpload")

    assert await li.upload_video(ACCESS, AUTHOR, str(f)) == "urn:li:video:1"
    init, fin = [b for r, b in fake.calls("/rest/videos")]
    assert json.loads(init) == {"initializeUploadRequest": {"owner": AUTHOR, "fileSizeBytes": len(data),
                                                            "uploadCaptions": False, "uploadThumbnail": False}}
    assert fake.calls("/dms-uploads/v/part-1")[0][1] == data[:cut]
    assert fake.calls("/dms-uploads/v/part-2")[0][1] == data[cut:]
    assert json.loads(fin) == {"finalizeUploadRequest": {"video": "urn:li:video:1", "uploadToken": "upl-tok",
                                                         "uploadedPartIds": ["etag-1", "etag-2"]}}


@pytest.mark.asyncio
async def test_upload_video_part_without_etag(fake, tmp_path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 10)
    fake.on("POST", "/rest/videos", (200, {"value": {
        "video": "urn:li:video:1", "uploadToken": "",
        "uploadInstructions": [{"uploadUrl": UPLOAD, "firstByte": 0, "lastByte": 9}]}}), action="initializeUpload")
    fake.on("PUT", "/dms-uploads/sp/upload-1", (200, {}))
    with pytest.raises(li.LinkedInError) as e:
        await li.upload_video(ACCESS, AUTHOR, str(f))
    assert e.value.code == "network"
    assert [b for r, b in fake.calls("/rest/videos") if r.url.params.get("action") == "finalizeUpload"] == []


@pytest.mark.asyncio
async def test_upload_rejected_by_linkedin(fake, tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b"x")
    fake.on("POST", "/rest/images", (403, {"message": "Not enough permissions"}), action="initializeUpload")
    with pytest.raises(li.LinkedInError) as e:
        await li.upload_image(ACCESS, AUTHOR, str(f))
    assert e.value.code == "scope_missing"


# --------------------------------------------------------------------------- Jetons stockés

class FakeDb:
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1


def account(*, expires_in=timedelta(days=30), refresh=None, refresh_expires_in=None,
            scopes="openid,profile,email,w_member_social") -> LinkedInAccount:
    now = utcnow()
    return LinkedInAccount(
        id=7, owner_user_id=1, author_urn=AUTHOR, member_sub="abc123", name="Ada", scopes=scopes,
        access_token_enc=encrypt_secret(ACCESS), access_token_expires_at=now + expires_in if expires_in else None,
        refresh_token_enc=encrypt_secret(refresh) if refresh else None,
        refresh_token_expires_at=now + refresh_expires_in if refresh_expires_in else None, needs_reconnect=False)


def test_transient_codes():
    assert {c for c in ("network", "rate_limited", "media_processing", "invalid_token", "scope_missing", "refused",
                        "bad_request") if li.LinkedInError(c).transient} == {"network", "rate_limited",
                                                                             "media_processing"}


def test_scopes_and_publish_right():
    acc = account()
    assert li.can_publish(acc) and li.missing_scopes(acc) == []
    acc.scopes = "openid,profile,w_member_social"
    assert li.can_publish(acc) and li.missing_scopes(acc) == []
    acc.scopes = "openid,profile"
    assert not li.can_publish(acc) and li.missing_scopes(acc) == ["w_member_social"]
    acc.scopes = None
    assert li.missing_scopes(acc) == list(li.SCOPES)


def test_apply_and_clear_tokens():
    acc = account(expires_in=None)
    acc.needs_reconnect = True
    li.apply_tokens(acc, {"access_token": "acc-new", "expires_in": 100, "refresh_token": "ref-new",
                          "refresh_token_expires_in": 1000})
    assert decrypt_secret(acc.access_token_enc) == "acc-new" and decrypt_secret(acc.refresh_token_enc) == "ref-new"
    assert acc.refresh_token_expires_at > acc.access_token_expires_at and acc.needs_reconnect is False
    li.apply_tokens(acc, {"access_token": "acc-3"})
    assert decrypt_secret(acc.refresh_token_enc) == "ref-new"
    assert acc.access_token_expires_at - utcnow() > timedelta(days=59)
    li.clear_tokens(acc)
    assert (acc.access_token_enc, acc.access_token_expires_at, acc.refresh_token_enc,
            acc.refresh_token_expires_at) == (None, None, None, None)


@pytest.mark.asyncio
async def test_valid_token_still_valid(fake):
    db = FakeDb()
    assert await li.valid_token(db, account()) == ACCESS
    assert fake.requests == [] and db.commits == 0


@pytest.mark.asyncio
async def test_valid_token_expired_without_refresh_needs_reconnect(fake):
    db, acc = FakeDb(), account(expires_in=-timedelta(minutes=1))
    with pytest.raises(li.ReconnectRequired):
        await li.valid_token(db, acc)
    assert acc.needs_reconnect is True and db.commits == 1 and fake.requests == []


@pytest.mark.asyncio
async def test_valid_token_close_to_expiry_without_refresh_is_kept(fake):
    acc = account(expires_in=timedelta(hours=2))
    assert await li.valid_token(FakeDb(), acc) == ACCESS
    assert acc.needs_reconnect is False


@pytest.mark.asyncio
async def test_valid_token_refreshed(fake):
    fake.on("POST", "/oauth/v2/accessToken", (200, {"access_token": "acc-2", "expires_in": 5184000}))
    db, acc = FakeDb(), account(expires_in=timedelta(hours=2), refresh=REFRESH)
    assert await li.valid_token(db, acc) == "acc-2"
    assert decrypt_secret(acc.access_token_enc) == "acc-2" and decrypt_secret(acc.refresh_token_enc) == REFRESH
    assert db.commits == 1
    (_, body), = fake.calls("/oauth/v2/accessToken")
    assert form(body)["refresh_token"] == REFRESH


@pytest.mark.asyncio
async def test_valid_token_refresh_refused_needs_reconnect(fake):
    fake.on("POST", "/oauth/v2/accessToken", (400, {"error": "invalid_grant"}))
    db, acc = FakeDb(), account(expires_in=timedelta(hours=2), refresh=REFRESH)
    with pytest.raises(li.ReconnectRequired):
        await li.valid_token(db, acc)
    assert acc.needs_reconnect is True


@pytest.mark.asyncio
async def test_valid_token_refresh_outage(fake):
    fake.on("POST", "/oauth/v2/accessToken", (503, {}))
    assert await li.valid_token(FakeDb(), account(expires_in=timedelta(hours=2), refresh=REFRESH)) == ACCESS
    with pytest.raises(li.LinkedInError) as e:
        await li.valid_token(FakeDb(), account(expires_in=-timedelta(minutes=1), refresh=REFRESH))
    assert e.value.transient


@pytest.mark.asyncio
async def test_valid_token_expired_refresh_token_needs_reconnect(fake):
    acc = account(expires_in=-timedelta(minutes=1), refresh=REFRESH, refresh_expires_in=-timedelta(days=1))
    with pytest.raises(li.ReconnectRequired):
        await li.valid_token(FakeDb(), acc)
    assert fake.requests == []


@pytest.mark.asyncio
async def test_valid_token_revoked_or_unreadable(fake):
    acc = account()
    acc.revoked_at = utcnow()
    with pytest.raises(li.ReconnectRequired):
        await li.valid_token(FakeDb(), acc)
    acc = account()
    acc.access_token_enc = None
    with pytest.raises(li.ReconnectRequired):
        await li.valid_token(FakeDb(), acc)
    assert acc.needs_reconnect is True
