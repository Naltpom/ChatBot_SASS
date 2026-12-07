"""Tests des messages Instagram par id de la personne et du commentaire d'appel : personne, compte Instagram connecté
officiellement, API Graph simulée au niveau HTTP (ig._transport)."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs

import httpx

from src.core.time import utcnow
from src.models.cm import InstagramAccount
from src.models.user import User
from src.services import instagram_service as ig
from src.services.crypto import encrypt_secret

IG_ID = "17841400000000001"


async def make_user(db, email: str) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0], is_active=True, email_verified=True)
    db.add(u)
    await db.flush()
    return u


async def ig_account(db, owner: User, *, messages: bool = True) -> InstagramAccount:
    """Compte en mode api, jeton valable 50 jours, permission commentaires ; messages si `messages`."""
    scopes = [ig.SCOPES, ig.SCOPE_COMMENTS] + ([ig.SCOPE_MESSAGES] if messages else [])
    acc = InstagramAccount(owner_user_id=owner.id, mode="api", ig_user_id=IG_ID, username="ghosthands.music",
                           scopes=",".join(scopes), access_token_enc=encrypt_secret("IGlong"),
                           access_token_expires_at=utcnow() + timedelta(days=50))
    db.add(acc)
    await db.commit()
    return acc


def message(mid: str, frm: str, minutes_ago: int, text: str = "") -> dict:
    at = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")
    return {"id": mid, "message": text, "from": {"id": frm, "username": "x"}, "created_time": at}


def graph_error(status_code: int, code: int, message: str = "refus") -> httpx.Response:
    return httpx.Response(status_code, json={"error": {"message": message, "type": "OAuthException", "code": code,
                                                       "fbtrace_id": "TRACE"}})


class FakeGraph:
    """Conversations par user_id, envoi de messages, commentaire sous une publication (id « cta-1 »), épinglage
    (refusé tant que `pin_ok` est faux)."""

    def __init__(self):
        self.calls: list[tuple[str, str, dict, dict]] = []      # (méthode, chemin, params, formulaire)
        self.conversations: dict[str, dict] = {}                 # user_id -> {"id", "messages": [...] (récent d'abord)}
        self.pin_ok = False

    @classmethod
    def install(cls, monkeypatch) -> "FakeGraph":
        fake = cls()
        monkeypatch.setattr(ig, "_transport", httpx.MockTransport(fake.handler))
        return fake

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = dict(request.url.params)
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()} if request.content else {}
        self.calls.append((request.method, path, params, form))
        parts = [p for p in path.split("/") if p][1:]           # sans la version
        if request.method == "GET" and parts == [IG_ID, "conversations"]:
            who = params.get("user_id")
            cv = self.conversations.get(who)
            if cv is None:
                return httpx.Response(200, json={"data": []})
            return httpx.Response(200, json={"data": [{"id": cv["id"], "messages": {"data": cv["messages"]},
                                                       "participants": {"data": [{"id": who}, {"id": IG_ID}]}}]})
        if request.method == "POST" and parts == [IG_ID, "messages"]:
            return httpx.Response(200, json={"recipient_id": json.loads(form["recipient"])["id"], "message_id": "mid.42"})
        if request.method == "POST" and len(parts) == 2 and parts[1] == "comments":
            return httpx.Response(200, json={"id": "cta-1"})
        if request.method == "POST" and parts == ["cta-1"] and "is_pinned" in form:
            if self.pin_ok:
                return httpx.Response(200, json={"success": True})
            return graph_error(400, 100, "(#100) Tried accessing nonexisting field (is_pinned)")
        return httpx.Response(404, json={"error": {"message": f"route simulée absente {path}", "code": 803}})

    def sent(self) -> list[dict]:
        return [{k: json.loads(v) for k, v in f.items()} for m, p, _q, f in self.calls
                if m == "POST" and p.endswith(f"/{IG_ID}/messages")]

    def pins(self) -> int:
        return sum(1 for _m, _p, _q, f in self.calls if "is_pinned" in f)
