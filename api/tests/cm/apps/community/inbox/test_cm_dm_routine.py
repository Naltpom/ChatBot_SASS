"""cm.chapote.fr : messages privés par id de la personne et commentaire d'appel (routine claude-cloud,
docs/CM_ROUTINES.md « Messages privés et commentaire d'appel (routine) »). API Graph Instagram simulée au niveau HTTP
(ig._transport) : on vérifie aussi ce qui part vers Instagram. Vraie base jetable."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import select

from src.models.cm import CmComment, FacebookPage
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services.crypto import encrypt_secret

from helpers.cm import IG_ID, _ig_api, _ig_routine, _service, cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user


def _ts(minutes_ago=5):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")


class FakeGraph:
    """API Graph Instagram : conversations par user_id, profil (is_user_follow_business), envoi de messages,
    commentaire sous une publication, épinglage."""

    def __init__(self):
        self.calls: list[tuple[str, str, dict, dict]] = []      # (méthode, chemin, params, formulaire)
        self.conversations: dict[str, dict] = {}                 # user_id -> {"id", "messages": [...] (récent d'abord)}
        self.follows: dict[str, object] = {}                     # user_id -> bool | "consent" (erreur 230)
        self.pin_ok = False
        self.send_error = None

    @staticmethod
    def _err(code, message, status_code=400):
        return httpx.Response(status_code, json={"error": {"message": message, "type": "OAuthException", "code": code,
                                                           "fbtrace_id": "TRACE"}})

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = dict(request.url.params)
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()} if request.content else {}
        self.calls.append((request.method, path, params, form))
        parts = [p for p in path.split("/") if p][1:]           # sans la version
        if request.method == "GET" and parts == [IG_ID, "conversations"]:
            cv = self.conversations.get(params.get("user_id"))
            if cv is None:
                return httpx.Response(200, json={"data": []})
            who = cv.get("participant", params.get("user_id"))
            return httpx.Response(200, json={"data": [{"id": cv["id"], "messages": {"data": cv["messages"]},
                                                       "participants": {"data": [{"id": who, "username": "x"},
                                                                                 {"id": IG_ID, "username": "ghosthands.music"}]}}]})
        if request.method == "GET" and len(parts) == 1 and params.get("fields") == "is_user_follow_business":
            v = self.follows.get(parts[0], "consent")
            if v == "consent":
                return self._err(230, "User consent is required to access user profile")
            return httpx.Response(200, json={"id": parts[0], "is_user_follow_business": v})
        if request.method == "POST" and parts == [IG_ID, "messages"]:
            if self.send_error:
                return self._err(*self.send_error)
            return httpx.Response(200, json={"recipient_id": json.loads(form["recipient"])["id"], "message_id": "mid.42"})
        if request.method == "POST" and len(parts) == 2 and parts[1] == "comments":
            return httpx.Response(200, json={"id": "cta-1"})
        if request.method == "POST" and parts == ["cta-1"] and "is_pinned" in form:
            if self.pin_ok:
                return httpx.Response(200, json={"success": True})
            return self._err(100, "(#100) Tried accessing nonexisting field (is_pinned)")
        return httpx.Response(404, json={"error": {"message": f"route simulée absente {path}", "code": 803}})

    def sent(self) -> list[dict]:
        return [{k: json.loads(v) for k, v in f.items()} for m, p, _q, f in self.calls if m == "POST" and p.endswith(f"/{IG_ID}/messages")]


@pytest.fixture
def graph(monkeypatch):
    fake = FakeGraph()
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(fake.handler))
    return fake


async def _acc(db, owner, *, comments=True, messages=True):
    acc = await _ig_api(db, owner)
    acc.scopes = ",".join([ig.SCOPES] + ([ig.SCOPE_COMMENTS] if comments else []) + ([ig.SCOPE_MESSAGES] if messages else []))
    await db.commit()
    return acc


def _msg(mid, frm, minutes_ago, text="", attachments=None):
    m = {"id": mid, "message": text, "from": {"id": frm, "username": "x"}, "created_time": _ts(minutes_ago)}
    if attachments is not None:
        m["attachments"] = {"data": attachments}
    return m


# --------------------------------------------------------------------------
# A. author_id sur les commentaires ; E. features.dm_routine
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_author_id_and_config_feature(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    await _ig_routine(pg_session, owner=u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        s = _service(c.http)
        assert (await s.get("/api/cm/config")).json()["features"]["dm_routine"] is True
        await s.post("/api/cm/routine/comments", json={"username": "ghosthands.music", "items": [
            {"id": "c1", "media_id": "m1", "username": "lea", "user_id": "9001", "text": "SHEET", "timestamp": _ts(3)},
            {"id": "c2", "media_id": "m1", "username": "tom", "text": "bravo", "timestamp": _ts(2)}]})
        rows = {x["external_id"]: x for x in (await s.get("/api/cm/inbox/comments")).json()}
        assert rows["c1"]["author_id"] == "9001" and rows["c2"]["author_id"] is None
        thread = (await s.get(f"/api/cm/inbox/comments/{rows['c1']['id']}/thread")).json()
        assert thread[0]["author_id"] == "9001"
        s.headers.pop("Authorization")
        assert (await c.as_(u).get("/api/cm/config")).json()["features"]["dm_routine"] is True


# --------------------------------------------------------------------------
# B. GET /inbox/dm/lookup
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_lookup_conversation_follows_and_window(pg_session, cmenv, graph):
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    graph.conversations["555"] = {"id": "conv-1", "messages": [      # Instagram : le plus récent d'abord
        _msg("m3", IG_ID, 1, "Voici la partition"),
        _msg("m2", "555", 10, "", attachments=[{"image_data": {"url": "https://cdn.ig/img.jpg"}},
                                               {"file_url": "https://cdn.ig/doc.pdf"}, {"type": "share"}]),
        _msg("m1", "555", 12, "SHEET stp")]}
    graph.follows["555"] = True
    async with Client(pg_session) as c:
        s = _service(c.http)                         # jeton de service (Bearer) au nom de a@t.dev
        r = await s.get(f"/api/cm/inbox/dm/lookup?platform=instagram&account_id={acc.id}&user_id=555")
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["conversation_id"] == "conv-1" and d["can_write"] is True and d["follows"] is True
        assert [m["id"] for m in d["messages"]] == ["m1", "m2", "m3"]                  # du plus ancien au plus récent
        assert d["messages"][0] == {"id": "m1", "text": "SHEET stp", "at": d["messages"][0]["at"], "from_id": "555",
                                    "mine": False, "attachments": []}
        assert d["messages"][1]["attachments"] == [{"type": "image", "url": "https://cdn.ig/img.jpg"},
                                                   {"type": "file", "url": "https://cdn.ig/doc.pdf"},
                                                   {"type": "share", "url": None}]
        assert d["messages"][2]["mine"] is True and d["messages"][2]["text"] == "Voici la partition"
        datetime.strptime(d["messages"][0]["at"], "%Y-%m-%dT%H:%M:%S%z")
        conv_call = next(q for m, p, q, _f in graph.calls if p.endswith(f"/{IG_ID}/conversations"))
        assert conv_call["user_id"] == "555" and conv_call["platform"] == "instagram" and "limit(50)" in conv_call["fields"]
        # Personne qui n'a jamais écrit : pas de conversation, fenêtre fermée ; abonnement inconnu (consentement, 230).
        r = await s.get(f"/api/cm/inbox/dm/lookup?platform=instagram&account_id={acc.id}&user_id=777")
        assert r.status_code == 200, r.text
        assert r.json() == {"conversation_id": None, "messages": [], "can_write": False, "follows": None}
        # Dernier message de la personne il y a plus de 24 h : fenêtre fermée ; elle ne suit pas le compte.
        graph.conversations["556"] = {"id": "conv-2", "messages": [_msg("n1", "556", 60 * 30, "SHEET")]}
        graph.follows["556"] = False
        d = (await s.get(f"/api/cm/inbox/dm/lookup?platform=instagram&account_id={acc.id}&user_id=556")).json()
        assert d["can_write"] is False and d["follows"] is False and d["conversation_id"] == "conv-2"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_lookup_errors(pg_session, cmenv, graph, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    other = await _user(pg_session, "b@t.dev")
    routine = await _ig_routine(pg_session, owner=u, username="routine.acc")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        base = f"/api/cm/inbox/dm/lookup?account_id={acc.id}&user_id=555"
        assert (await h.get(base + "&platform=facebook")).status_code == 400
        assert (await h.get(base + "&platform=facebook")).json()["detail"]["code"] == "platform_unsupported"
        assert (await h.get("/api/cm/inbox/dm/lookup?account_id=999999&user_id=555")).status_code == 404
        assert (await h.get(f"/api/cm/inbox/dm/lookup?account_id={acc.id}")).status_code == 422          # user_id manquant
        assert (await c.as_(other).get(base)).status_code == 404                                         # pas son compte
        r = await c.as_(u).get(f"/api/cm/inbox/dm/lookup?account_id={routine.id}&user_id=555")
        assert r.status_code == 403 and r.json()["detail"]["code"] == "permission_pending"
        # Instagram en panne : 502 platform_error (jamais 500).
        def broken(request):
            if request.url.path.endswith("/conversations"):
                return httpx.Response(500, json={"error": {"message": "boom", "code": 2}})
            return graph.handler(request)
        monkeypatch.setattr(ig, "_transport", httpx.MockTransport(broken))
        r = await c.as_(u).get(base)
        assert r.status_code == 502 and r.json()["detail"]["code"] == "platform_error"


# --------------------------------------------------------------------------
# C. POST /inbox/dm/send et pièce jointe sur POST /inbox/conversations/{id}/send
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_send_by_recipient_text_and_attachment(pg_session, cmenv, graph):
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    graph.conversations["555"] = {"id": "conv-1", "messages": [_msg("m1", "555", 30, "SHEET")]}
    async with Client(pg_session) as c:
        s = _service(c.http)
        url = f"/api/cm/inbox/dm/send?platform=instagram&account_id={acc.id}"
        r = await s.post(url, json={"recipient_id": "555", "text": "  Voici la partition !  "})
        assert r.status_code == 200, r.text
        assert r.json() == {"message_id": "mid.42"}
        r = await s.post(url, json={"recipient_id": "555", "attachment": {"type": "file", "url": "https://music.chapote.fr/p/1.pdf"}})
        assert r.status_code == 200, r.text
        r = await s.post(url, json={"recipient_id": "555", "attachment": {"type": "image", "url": "https://cdn.chapote.fr/c.jpg"}})
        assert r.status_code == 200, r.text
        assert graph.sent() == [
            {"recipient": {"id": "555"}, "message": {"text": "Voici la partition !"}},
            {"recipient": {"id": "555"}, "message": {"attachment": {"type": "file", "payload": {"url": "https://music.chapote.fr/p/1.pdf"}}}},
            {"recipient": {"id": "555"}, "message": {"attachment": {"type": "image", "payload": {"url": "https://cdn.chapote.fr/c.jpg"}}}}]
        # Validation : exactement l'un des deux, lien https, type connu, texte ≤ 1000.
        n = len(graph.calls)
        for bad in ({"recipient_id": "555"}, {"recipient_id": "555", "text": "   "},
                    {"recipient_id": "555", "text": "a", "attachment": {"type": "image", "url": "https://x.fr/a.jpg"}},
                    {"recipient_id": "555", "attachment": {"type": "image", "url": "http://x.fr/a.jpg"}},
                    {"recipient_id": "555", "attachment": {"type": "video", "url": "https://x.fr/a.mp4"}},
                    {"recipient_id": "555", "text": "x" * 1001}, {"text": "salut"}):
            r = await s.post(url, json=bad)
            assert r.status_code == 422, (bad, r.text)
        assert len(graph.calls) == n                    # rien n'est parti vers Instagram
        # Autre plateforme : 400 ; compte inconnu : 404.
        assert (await s.post(url.replace("platform=instagram", "platform=youtube"), json={"recipient_id": "555", "text": "a"})).status_code == 400
        assert (await s.post("/api/cm/inbox/dm/send?account_id=999999", json={"recipient_id": "555", "text": "a"})).status_code == 404
        # Instagram refuse l'envoi : 502 platform_error.
        graph.send_error = (551, "This person isn't available right now.", 400)
        r = await s.post(url, json={"recipient_id": "555", "text": "re"})
        assert r.status_code == 502 and r.json()["detail"]["code"] == "platform_error" and r.json()["detail"]["message"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dm_send_window_closed(pg_session, cmenv, graph):
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    graph.conversations["556"] = {"id": "conv-2", "messages": [_msg("n1", "556", 60 * 30, "SHEET")]}
    async with Client(pg_session) as c:
        h = c.as_(u)
        url = f"/api/cm/inbox/dm/send?platform=instagram&account_id={acc.id}"
        for who in ("556", "777"):               # dernier message il y a 30 h ; aucune conversation
            r = await h.post(url, json={"recipient_id": who, "text": "coucou"})
            assert r.status_code == 409, r.text
            assert r.json()["detail"]["code"] == "dm_window_closed" and "24 h" in r.json()["detail"]["message"]
        assert graph.sent() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_conversation_send_accepts_attachment(pg_session, cmenv, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    msgs = [{"id": "m1", "message": "SHEET", "from": {"id": "55"}, "created_time": _ts(30)}]
    sent = []

    async def conv(token, cid, limit=30):
        return msgs

    async def send_text(token, me, to, text):
        sent.append(("text", to, text))
        return "mt"

    async def send_att(token, me, to, kind, url):
        sent.append(("att", to, kind, url))
        return "ma"
    monkeypatch.setattr(ig, "conversation_messages", conv)
    monkeypatch.setattr(ig, "send_message", send_text)
    monkeypatch.setattr(ig, "send_attachment", send_att)
    async with Client(pg_session) as c:
        h = c.as_(u)
        url = f"/api/cm/inbox/conversations/cv1/send?account_id={acc.id}"
        r = await h.post(url, json={"recipient_id": "55", "attachment": {"type": "file", "url": "https://x.fr/p.pdf"}})
        assert r.status_code == 200 and r.json() == {"ok": True, "message_id": "ma"}
        r = await h.post(url, json={"recipient_id": "55", "text": "hey"})
        assert r.status_code == 200 and r.json()["message_id"] == "mt"
        assert sent == [("att", "55", "file", "https://x.fr/p.pdf"), ("text", "55", "hey")]
        assert (await h.get(f"/api/cm/inbox/conversations/..?account_id={acc.id}")).status_code == 404
        for bad in ("me%3Ffields%3Daccess_token", "a.b", "a%2520b", "a%5Cb", "x" * 201):
            assert (await h.get(f"/api/cm/inbox/conversations/{bad}?account_id={acc.id}")).status_code == 422, bad
            assert (await h.post(f"/api/cm/inbox/conversations/{bad}/send?account_id={acc.id}",
                                 json={"recipient_id": "55", "text": "hey"})).status_code == 422, bad
        assert (await h.get(f"/api/cm/inbox/conversations/aWdfZAG06MTpJR01lc3NhZA-_=?account_id={acc.id}")).status_code == 200
        assert (await h.post(url, json={"recipient_id": "55"})).status_code == 422
        assert (await h.post(url, json={"recipient_id": "55", "text": "a",
                                        "attachment": {"type": "file", "url": "https://x.fr/p.pdf"}})).status_code == 422
        # Fenêtre fermée : 409 dm_window_closed, message traduit en anglais.
        msgs[0]["created_time"] = _ts(60 * 30)
        r = await h.post(url, json={"recipient_id": "55", "text": "hey"}, headers={"X-Chapote-Lang": "en"})
        assert r.status_code == 409 and r.json()["detail"] == {
            "code": "dm_window_closed", "message": "Instagram only allows a reply within 24 h of the person's last message."}
        # Pièce jointe sur Messenger (vraie Page Facebook avec la permission « messages ») : 400 attachment_unsupported.
        page = FacebookPage(owner_user_id=u.id, page_id="100200300", fb_user_id="10000000000000001", name="Ghost Hands",
                            username="ghosthandsmusic", scopes=fb.SCOPES, tasks="CREATE_CONTENT,MODERATE,MANAGE",
                            access_token_enc=encrypt_secret("PAGEtokA"))
        pg_session.add(page)
        await pg_session.commit()
        r = await h.post(f"/api/cm/inbox/conversations/cv1/send?account_id={page.id}&platform=facebook",
                         json={"recipient_id": "55", "attachment": {"type": "file", "url": "https://x.fr/p.pdf"}})
        assert r.status_code == 400, r.text
        assert r.json()["detail"]["code"] == "attachment_unsupported"
        assert len(sent) == 2


# --------------------------------------------------------------------------
# D. POST /inbox/media/comment
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_media_comment_pin_and_own(pg_session, cmenv, graph, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    async with Client(pg_session) as c:
        s = _service(c.http)
        url = f"/api/cm/inbox/media/comment?platform=instagram&account_id={acc.id}"
        r = await s.post(url, json={"media_id": "17900000001", "text": "Comment SHEET to get the score!", "pin": True})
        assert r.status_code == 200, r.text
        assert r.json() == {"id": "cta-1", "pinned": False}               # épinglage refusé : pas une erreur
        posted = [(p, f) for m, p, _q, f in graph.calls if m == "POST" and p.endswith("/17900000001/comments")]
        assert len(posted) == 1 and posted[0][1] == {"message": "Comment SHEET to get the score!"}
        assert any(p.endswith("/cta-1") and f.get("is_pinned") == "true" for m, p, _q, f in graph.calls if m == "POST")
        # Enregistré comme écrit par le compte : pas à traiter, reconnu comme « own ».
        row = (await pg_session.execute(select(CmComment).where(CmComment.external_id == "cta-1"))).scalar_one()
        assert row.status == "ignored" and row.author == "ghosthands.music" and row.author_id == IG_ID and row.media_id == "17900000001"
        assert [x["external_id"] for x in (await s.get("/api/cm/inbox/comments")).json()] == []
        allc = (await s.get("/api/cm/inbox/comments?status=all")).json()
        assert [x["external_id"] for x in allc] == ["cta-1"] and allc[0]["own"] is True
        # Relu au relevé suivant (Instagram le rend sous la publication) : il reste « Lu », jamais à traiter.
        from src.cm.apps.community.inbox import service as cm_inbox
        await cm_inbox.upsert(pg_session, acc, "instagram", {"id": "cta-1", "text": "Comment SHEET to get the score!",
                                                             "username": "ghosthands.music", "from": {"id": IG_ID, "username": "ghosthands.music"},
                                                             "timestamp": _ts(1)}, media_id="17900000001", title=None, url=None)
        await pg_session.commit()
        assert (await s.get("/api/cm/inbox/comments")).json() == []
        # Épinglage accepté.
        graph.pin_ok = True
        r = await s.post(url, json={"media_id": "17900000001", "text": "Encore", "pin": True})
        assert r.status_code == 200 and r.json() == {"id": "cta-1", "pinned": True}
        # Sans pin : aucun essai d'épinglage.
        n = sum(1 for m, p, _q, f in graph.calls if "is_pinned" in f)
        assert (await s.post(url, json={"media_id": "17900000001", "text": "Sans épingle"})).json()["pinned"] is False
        assert sum(1 for m, p, _q, f in graph.calls if "is_pinned" in f) == n
        # Validation et erreurs.
        for bad in ({"media_id": "17900000001"}, {"media_id": "17900000001", "text": ""}, {"media_id": "17900000001", "text": "   "},
                    {"media_id": "17900000001", "text": "x" * 2201}, {"text": "a"}):
            assert (await s.post(url, json=bad)).status_code == 422, bad
        assert (await s.post(url.replace("platform=instagram", "platform=tiktok"), json={"media_id": "r", "text": "a"})).status_code == 400
        assert (await s.post("/api/cm/inbox/media/comment?account_id=999999", json={"media_id": "r", "text": "a"})).status_code == 404

        def broken(request):
            if request.url.path.endswith("/comments"):
                return httpx.Response(400, json={"error": {"message": "Media not found", "code": 100, "error_subcode": 33}})
            return graph.handler(request)
        monkeypatch.setattr(ig, "_transport", httpx.MockTransport(broken))
        r = await s.post(url, json={"media_id": "nope", "text": "a"})
        assert r.status_code == 502 and r.json()["detail"]["code"] == "platform_error"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_media_comment_needs_api_and_comment_permission(pg_session, cmenv, graph):
    u = await _user(pg_session, "a@t.dev")
    no_comments = await _acc(pg_session, u, comments=False)
    routine = await _ig_routine(pg_session, owner=u, username="routine.acc")
    await pg_session.commit()
    async with Client(pg_session) as c:
        s = _service(c.http)
        for acc in (no_comments, routine):
            r = await s.post(f"/api/cm/inbox/media/comment?account_id={acc.id}", json={"media_id": "r", "text": "a"})
            assert r.status_code == 403 and r.json()["detail"]["code"] == "permission_pending", r.text
        assert not [1 for m, *_ in graph.calls if m == "POST"]


# --------------------------------------------------------------------------
# Droits : partage en Lecture seule
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_viewer_share_reads_but_cannot_write(pg_session, cmenv, graph, monkeypatch):
    monkeypatch.setattr("src.services.cm_share.send_account_email", lambda *a, **k: None)
    toto = await _user(pg_session, "toto@t.dev")
    tata = await _user(pg_session, "tata@t.dev")
    acc = await _acc(pg_session, toto)
    graph.conversations["555"] = {"id": "conv-1", "messages": [_msg("m1", "555", 30, "SHEET")]}
    async with Client(pg_session) as c:
        r = await c.as_(toto).post("/api/cm/sharing/give", json={"email": "tata@t.dev", "role": "viewer",
                                                                 "accounts": [{"platform": "instagram", "account_id": acc.id}]})
        assert r.status_code == 200, r.text
        org, gid = -toto.id, r.json()["group"]["id"]
        inv = next(i for i in (await c.as_(tata).get("/api/cm/invitations")).json() if i["group_id"] == gid)
        assert (await c.as_(tata).post(f"/api/cm/invitations/{inv['id']}/accept")).status_code == 200
        t = c.as_(tata)
        r = await t.get(f"/api/cm/inbox/dm/lookup?account_id={acc.id}&user_id=555&org_id={org}")
        assert r.status_code == 200, r.text                         # lire = voir le compte
        assert r.json()["conversation_id"] == "conv-1"
        r = await t.post(f"/api/cm/inbox/dm/send?account_id={acc.id}&org_id={org}", json={"recipient_id": "555", "text": "a"})
        assert r.status_code == 403, r.text
        r = await t.post(f"/api/cm/inbox/media/comment?account_id={acc.id}&org_id={org}", json={"media_id": "r", "text": "a"})
        assert r.status_code == 403, r.text
        r = await t.post(f"/api/cm/inbox/conversations/conv-1/send?account_id={acc.id}&org_id={org}",
                         json={"recipient_id": "555", "attachment": {"type": "file", "url": "https://x.fr/p.pdf"}})
        assert r.status_code == 403, r.text
        assert graph.sent() == [] and not [1 for m, p, *_ in graph.calls if m == "POST"]


# --------------------------------------------------------------------------
# Corrections de revue : ids validés, bon participant, ids du compte, jeton refusé par Meta
# --------------------------------------------------------------------------

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_ids_validated_before_graph(pg_session, cmenv, graph):
    """user_id / recipient_id : chiffres seulement ; media_id : [0-9A-Za-z_] — rien ne part vers Instagram sinon
    (un « / », « ? » ou un vide choisirait un autre nœud Graph ou ferait ignorer le filtre de personne)."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    async with Client(pg_session) as c:
        s = _service(c.http)
        for bad in ("me/conversations?folder=x&x=", "   ", "555 ", "abc", "5%2F5"):
            r = await s.get(f"/api/cm/inbox/dm/lookup?account_id={acc.id}", params={"user_id": bad})
            assert r.status_code == 422, (bad, r.text)
        for bad in ("   ", "555/messages", "abc"):
            r = await s.post(f"/api/cm/inbox/dm/send?account_id={acc.id}", json={"recipient_id": bad, "text": "a"})
            assert r.status_code == 422, (bad, r.text)
        for bad in (f"{IG_ID}/messages?recipient=x&x=", "1/../2", "17900000001#", " 1"):
            r = await s.post(f"/api/cm/inbox/media/comment?account_id={acc.id}", json={"media_id": bad, "text": "a"})
            assert r.status_code == 422, (bad, r.text)
        assert graph.calls == []
    with pytest.raises(ig.InstagramError):                     # garde-fou du client aussi
        await ig.comment_media("tok", "1/messages", "a")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_lookup_ignores_conversation_without_the_person(pg_session, cmenv, graph):
    """Graph rend une conversation dont la personne n'est pas participante : ni ses messages, ni sa fenêtre."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    graph.conversations["555"] = {"id": "conv-other", "participant": "999", "messages": [_msg("o1", "999", 5, "done")]}
    async with Client(pg_session) as c:
        s = _service(c.http)
        r = await s.get(f"/api/cm/inbox/dm/lookup?account_id={acc.id}&user_id=555")
        assert r.status_code == 200, r.text
        assert r.json()["conversation_id"] is None and r.json()["messages"] == [] and r.json()["can_write"] is False
        conv_call = next(q for m, p, q, _f in graph.calls if p.endswith(f"/{IG_ID}/conversations"))
        assert "participants" in conv_call["fields"]
        r = await s.post(f"/api/cm/inbox/dm/send?account_id={acc.id}", json={"recipient_id": "555", "text": "PDF"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "dm_window_closed"
        assert graph.sent() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_window_ignores_account_app_scoped_messages(pg_session, cmenv, graph):
    """La personne a écrit il y a 30 h, le compte a répondu il y a 1 h sous son id app-scoped : fenêtre fermée."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    acc.ig_app_user_id = "26000000000000001"
    await pg_session.commit()
    graph.conversations["555"] = {"id": "conv-1", "messages": [_msg("m2", "26000000000000001", 60, "Voici"),
                                                               _msg("m1", "555", 60 * 30, "SHEET")]}
    async with Client(pg_session) as c:
        s = _service(c.http)
        d = (await s.get(f"/api/cm/inbox/dm/lookup?account_id={acc.id}&user_id=555")).json()
        assert d["can_write"] is False and d["messages"][-1]["mine"] is True
        r = await s.post(f"/api/cm/inbox/dm/send?account_id={acc.id}", json={"recipient_id": "555", "text": "re"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "dm_window_closed"
        assert graph.sent() == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_token_refused_by_meta_is_reconnect_required(pg_session, cmenv, graph, monkeypatch):
    """Jeton refusé par Meta (190, « session invalidée ») : 409 reconnect_required (pas 502), compte à reconnecter."""
    u = await _user(pg_session, "a@t.dev")
    acc = await _acc(pg_session, u)
    graph.conversations["555"] = {"id": "conv-1", "messages": [_msg("m1", "555", 30, "SHEET")]}
    async with Client(pg_session) as c:
        s = _service(c.http)
        # Envoi refusé (le jeton meurt entre la lecture et l'envoi).
        graph.send_error = (190, "Error validating access token: The session has been invalidated", 400)
        r = await s.post(f"/api/cm/inbox/dm/send?account_id={acc.id}", json={"recipient_id": "555", "text": "a"})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "reconnect_required", r.text
        await pg_session.refresh(acc)
        assert acc.needs_reconnect is True and acc.access_token_enc is None
        # Jeton effacé : les routes suivantes répondent 409 sans appeler Instagram.
        n = len(graph.calls)
        r = await s.get(f"/api/cm/inbox/dm/lookup?account_id={acc.id}&user_id=555")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "reconnect_required"
        assert len(graph.calls) == n
    # Lecture et commentaire d'appel : même conversion.
    for i, route in enumerate(("lookup", "comment")):
        owner = await _user(pg_session, f"{route}@t.dev")
        acc2 = await _acc(pg_session, owner)
        acc2.ig_user_id = f"1784140000000010{i}"
        await pg_session.commit()

        def dead(request):
            return FakeGraph._err(190, "Error validating access token: The session has been invalidated", 400)
        monkeypatch.setattr(ig, "_transport", httpx.MockTransport(dead))
        async with Client(pg_session) as c:
            h = c.as_(owner)
            if route == "lookup":
                r = await h.get(f"/api/cm/inbox/dm/lookup?account_id={acc2.id}&user_id=555")
            else:
                r = await h.post(f"/api/cm/inbox/media/comment?account_id={acc2.id}", json={"media_id": "1790", "text": "a"})
            assert r.status_code == 409 and r.json()["detail"]["code"] == "reconnect_required", (route, r.text)
        await pg_session.refresh(acc2)
        assert acc2.needs_reconnect is True
