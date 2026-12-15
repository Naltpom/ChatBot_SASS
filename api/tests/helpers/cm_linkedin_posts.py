import json
from datetime import timedelta
import httpx
import pytest
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import LinkedInAccount
from src.services import linkedin_service as li
from src.services.crypto import encrypt_secret


ACCESS = "acc-tok-SECRET-1"


AUTHOR = "urn:li:person:abc123"


UPLOAD = "https://www.linkedin.com/dms-uploads/sp/up"


class FakeLinkedIn:
    """Réponses programmées par (méthode, chemin, action) ; chaque requête est notée avec son corps."""

    def __init__(self):
        self.routes: dict = {}
        self.requests: list[tuple[httpx.Request, bytes]] = []
        self.on("POST", "/rest/posts", (201, {}, {"x-restli-id": "urn:li:share:7001"}))

    def on(self, method: str, path: str, *responses, action: str = "") -> None:
        self.routes[(method, path, action)] = list(responses)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request, request.read()))
        queue = self.routes.get((request.method, request.url.path, request.url.params.get("action", "")))
        if not queue:
            return httpx.Response(404, json={"message": "inconnu"})
        status, body, *rest = queue.pop(0) if len(queue) > 1 else queue[0]
        return httpx.Response(status, json=body, headers=rest[0] if rest else None)

    def bodies(self, path: str) -> list[dict]:
        return [json.loads(b) for r, b in self.requests if r.url.path == path and b]

    def count(self, method: str, path_start: str) -> int:
        return sum(1 for r, _ in self.requests if r.method == method and r.url.path.startswith(path_start))


@pytest.fixture
def linkedin(monkeypatch):
    fake = FakeLinkedIn()
    monkeypatch.setattr(li, "_transport", httpx.MockTransport(fake.handler))
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid-test")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "csecret-SECRET")
    return fake


def _account(**kw) -> LinkedInAccount:
    values = dict(id=5, owner_user_id=1, author_type="person", author_urn=AUTHOR, member_sub="abc123",
                  name="Ada Lovelace", profile_picture_url="https://media.licdn.com/p.jpg",
                  scopes="openid,profile,email,w_member_social", access_token_enc=encrypt_secret(ACCESS),
                  access_token_expires_at=utcnow() + timedelta(days=30), needs_reconnect=False)
    values.update(kw)
    return LinkedInAccount(**values)
