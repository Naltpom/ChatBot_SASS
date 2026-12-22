"""Service Expo simulé : les notifications envoyées par l'app Ghost Hands s'ajoutent à la liste de la fixture."""
import json

import httpx
import pytest

from src.ghosthands.notify import service as notify

TOKEN_A, TOKEN_B = "ExponentPushToken[aaa]", "ExponentPushToken[bbb]"


@pytest.fixture
def expo(monkeypatch):
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        batch = json.loads(request.content)
        sent.extend(batch)
        return httpx.Response(200, json={"data": [{"status": "ok", "id": "x"} for _ in batch]})

    monkeypatch.setattr(notify, "_transport", httpx.MockTransport(handler))
    return sent
