import json
from types import SimpleNamespace
import httpx
import pytest
from fastapi import FastAPI
from src.core.database import get_db
from src.core.security import get_current_user


BASE = "/api/cm/admin/proto-cut"


KEY = "sk-ant-test-0123456789"


USAGE = SimpleNamespace(input_tokens=1000, output_tokens=100, cache_read_input_tokens=0, cache_creation_input_tokens=0)


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Proto Cut pointé sur un dossier jetable, sans processus de travail ni notification."""
    from src.cm.apps.clip import config, notify, pipeline, publications
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(config, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "HEAVY_LOCK", tmp_path / ".heavy.lock")
    launched = []
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": launched.append((job_id, mode)))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: None)

    async def no_publications(db, jobs):
        return None
    monkeypatch.setattr(publications, "attach", no_publications)
    return launched


class Claude:
    """Claude simulé : répond selon la consigne système (sélection, réglages, relecture, montage) et garde chaque requête.
    Une liste de réponses se lit dans l'ordre ; la dernière resservie ensuite."""

    def __init__(self, monkeypatch, **answers):
        import anthropic
        self.calls: list[tuple[str, dict]] = []
        claude = self

        class Messages:
            def create(self, **kw):
                kind = claude.kind(kw["system"])
                claude.calls.append((kind, kw))
                queue = answers[kind]
                data = queue.pop(0) if isinstance(queue, list) and len(queue) > 1 else (queue[0] if isinstance(queue, list) else queue)
                return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(data))],
                                       model=kw["model"], usage=USAGE)

        class Client:
            def __init__(self, **kw):
                self.beta = SimpleNamespace(messages=Messages())
        monkeypatch.setattr(anthropic, "Anthropic", Client)

    @staticmethod
    def kind(system: str) -> str:
        from src.cm.apps.clip import analyze, review
        if system == analyze.SYSTEM:
            return "selection"
        if system == analyze.SETTINGS_SYSTEM:
            return "reglages"
        if system == review.SYSTEM:
            return "relecture"
        return "montage"

    def of(self, kind: str) -> list[dict]:
        return [kw for k, kw in self.calls if k == kind]


class _User:
    id, email, is_superadmin, is_platform_owner = 1, "admin@test", True, True


def _client():
    from src.cm.apps.clip.router import router
    app = FastAPI()
    app.include_router(router)

    async def _db():
        yield None
    app.dependency_overrides[get_current_user] = lambda: _User()
    app.dependency_overrides[get_db] = _db
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


def _auto_job(media_size=(1920, 1080), instructions=""):
    from src.cm.apps.clip import store
    store.save_settings({"anthropic_key": KEY})
    opts = {"auto_settings": True, "montage": "ai", "clips": 0, "min_sec": 15, "max_sec": 90, "style": "karaoke",
            "layout": "auto", "instructions": instructions, "whisper_model": "base"}
    jid = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 300, "title": "Match commenté"}, opts)["id"]
    w, h = media_size
    segs = [{"s": i * 5.0, "e": i * 5.0 + 4.8, "t": f"Phrase {i}."} for i in range(60)]
    words = [{"w": f"Phrase{i}.", "s": i * 5.0, "e": i * 5.0 + 4.8} for i in range(60)]
    store.write_json(jid, "transcript.json", {"language": "fr", "segments": segs, "words": words, "duration": 300})
    store.update_job(jid, lambda j: j.update(media={"width": w, "height": h, "duration": 300},
                                             steps={**j["steps"], "transcribe": {"status": "done", "progress": 1.0}}))
    (store.job_dir(jid) / "proxy.mp4").write_bytes(b"x")
    return jid
