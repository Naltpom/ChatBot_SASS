"""Proto Cut, dérush des clips : silences (niveau mesuré par ffmpeg), hésitations, faux départs et hors sujet (Claude
simulé, sans clé : répétitions immédiates), table des rythmes, réponse de l'IA gardée, route de calcul, brouillon,
rendu avec coupes (image et son ensemble, cadrage et calques sur le temps de la source, sous-titres recalés,
HyperFrames), commande inchangée sans dérush, durée finale des indicateurs, option de lancement, reprise, coûts."""
import json
import shutil
import subprocess
import time
import zipfile
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from src.core.database import get_db
from src.core.security import get_current_user

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg absent")
BASE = "/api/cm/admin/proto-cut"
KEY = "sk-ant-test-0123456789"
USAGE = SimpleNamespace(input_tokens=800, output_tokens=60, cache_read_input_tokens=0, cache_creation_input_tokens=0)
FPS = 25
FRAME = 1 / FPS


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Proto Cut pointé sur un dossier jetable, sans processus de travail ni notification ni base."""
    from src.cm.apps.clip import config, notify, pipeline, publications
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(config, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "HEAVY_LOCK", tmp_path / ".heavy.lock")
    launched = []
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": launched.append((job_id, mode)))
    monkeypatch.setattr(pipeline, "launch_review", lambda job_id: launched.append((job_id, "review-render")))
    monkeypatch.setattr(notify, "send", lambda job, event, detail="", wait=False: None)

    async def no_publications(db, jobs):
        return None
    monkeypatch.setattr(publications, "attach", no_publications)
    return launched


@pytest.fixture
def small(monkeypatch):
    """Image de sortie réduite (216×384) : mêmes graphes, rendus bien plus rapides."""
    from src.cm.apps.clip import config
    monkeypatch.setattr(config, "OUT_W", 216)
    monkeypatch.setattr(config, "OUT_H", 384)


class Claude:
    """Claude simulé : garde chaque requête, répond `answer` (ou answer(requête))."""

    def __init__(self, monkeypatch, answer):
        import anthropic
        self.calls: list[dict] = []
        outer = self

        class Messages:
            def create(self, **kw):
                outer.calls.append(kw)
                data = answer(kw) if callable(answer) else answer
                return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(data))],
                                       model=kw["model"], usage=USAGE)

        class Client:
            def __init__(self, **kw):
                self.beta = SimpleNamespace(messages=Messages())
        monkeypatch.setattr(anthropic, "Anthropic", Client)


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


def W(text, s, e):
    return {"w": text, "s": s, "e": e}


def chain(texts, t0=0.0, length=0.3, gap=0.05):
    out, t = [], t0
    for text in texts:
        out.append(W(text, round(t, 3), round(t + length, 3)))
        t += length + gap
    return out


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def _source(path, dur, video="color=c=black:s=160x120:r=25", audio="0"):
    """Vidéo de test (H.264 + AAC) : `video` = source lavfi, `audio` = expression aevalsrc (amplitude en fonction de t)."""
    head, comma, rest = video.partition(",")
    _ffmpeg("-f", "lavfi", "-i", f"{head}:d={dur}{comma}{rest}", "-f", "lavfi", "-i", f"aevalsrc='{audio}':s=16000:d={dur}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "25", "-c:a", "aac", "-shortest", str(path))
    return path


def _duration(path, stream="v:0"):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "stream=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def _job(settings=None, **opts):
    from src.cm.apps.clip import store
    store.save_settings(settings or {})
    job = store.new_job({"kind": "url", "url": "https://x.test/v", "duration": 300, "title": "Podcast"},
                        {"clips": 3, "min_sec": 20, "max_sec": 60, "style": "karaoke", "layout": "auto", "review": True, **opts})
    store.update_job(job["id"], lambda j: j["steps"]["transcribe"].update(status="done"))
    return job["id"]


def _untouched(words, found):
    """Aucun mot gardé n'est entamé par une coupe active (les mots coupés sont ceux qu'une coupe couvre en entier)."""
    for w in words:
        hit = [c for c in found if c["active"] and c["start"] < w["e"] and c["end"] > w["s"]]
        covered = any(c["start"] <= w["s"] + 0.05 and c["end"] >= w["e"] - 0.05 for c in hit)
        assert not hit or covered, (w, hit)



def test_rhythm_table_and_custom():
    from src.cm.apps.clip import cuts
    assert cuts.RHYTHMS == {
        "light": {"silence_min": 1.0, "breath": 0.30, "fillers": True, "false_starts": False, "off_topic": False,
                  "keep_reactions": True},
        "normal": {"silence_min": 0.6, "breath": 0.20, "fillers": True, "false_starts": True, "off_topic": False,
                   "keep_reactions": True},
        "nervous": {"silence_min": 0.35, "breath": 0.10, "fillers": True, "false_starts": True, "off_topic": True,
                    "keep_reactions": False}}
    assert cuts.preset("nervous") == {"rhythm": "nervous", **cuts.RHYTHMS["nervous"]}
    assert cuts.settings({"rhythm": "nervous", "silence_min": 0.5})["rhythm"] == "custom"
    assert cuts.settings({"rhythm": "custom", **cuts.RHYTHMS["light"]})["rhythm"] == "light"
    assert cuts.settings({"rhythm": "normal", "silence_min": 9})["silence_min"] == 2.0        # seuil borné à 0,3-2 s
    assert cuts.settings(None) == {"rhythm": "none"} and cuts.settings({"rhythm": "none", "breath": 0.1}) == {"rhythm": "none"}



GAPS = [W("un", 0.0, 0.4), W("deux", 0.7, 1.1), W("trois", 1.8, 2.2), W("quatre", 3.7, 4.1), W("cinq", 4.4, 4.8)]


@needs_ffmpeg
def test_silences_reduced_to_breath(pc, tmp_path):
    """CA1 : trous de 0,3, 0,7 et 1,5 s sur un son muet, rythme Normal → 0,7 et 1,5 s ramenés à 0,20 s, 0,3 s gardé."""
    from src.cm.apps.clip import derush
    jid = _job()
    src = _source(tmp_path / "muet.mp4", 6)
    res = derush.compute(jid, {}, GAPS, src, 0.0, 5.0, {"rhythm": "normal"})
    sil = [c for c in res["cuts"] if c["kind"] == "silence"]
    assert len(sil) == 2 and all(c["active"] for c in sil)
    for c, (p, n) in zip(sil, [(1.1, 1.8), (2.2, 3.7)]):
        assert p < c["start"] < c["end"] < n
        assert (n - p) - (c["end"] - c["start"]) == pytest.approx(0.20, abs=1e-3)
        assert c["start"] - p == pytest.approx(0.10, abs=1e-3)       # moitié après le dernier mot, moitié avant le suivant
    _untouched(GAPS, res["cuts"])
    assert res["duration"] == pytest.approx(5.0 - 0.5 - 1.3, abs=1e-3) and res["ai"] == "local"


@needs_ffmpeg
def test_loud_gap_kept_with_reactions(pc, tmp_path):
    """CA2 : trou de 1,5 s rempli de bruit (généré par ffmpeg) → gardé avec « garder les rires et réactions », coupé sans."""
    from src.cm.apps.clip import derush
    jid = _job()
    src = _source(tmp_path / "bruit.mp4", 6, audio="0.6*(2*random(0)-1)*between(t,2.25,3.65)")
    keep = derush.compute(jid, {}, GAPS, src, 0.0, 5.0, {"rhythm": "normal"})["cuts"]
    assert [(c["start"], c["end"]) for c in keep if c["kind"] == "silence"] == [(1.2, 1.7)]
    cut = derush.compute(jid, {}, GAPS, src, 0.0, 5.0, {"rhythm": "normal", "keep_reactions": False})
    assert cut["derush"]["rhythm"] == "custom"
    loud = [c for c in cut["cuts"] if c["start"] == pytest.approx(2.3)]
    assert len(loud) == 1 and loud[0]["kind"] == "silence" and "sans parole" in loud[0]["reason"]



def test_fillers_and_isolated_bah():
    """CA3 : « euh », « hum », « heu », « um » coupés ; « ben oui » enchaîné gardé ; « bah » isolé par deux pauses coupé."""
    from src.cm.apps.clip import cuts, derush
    words = chain(["Alors", "euh,", "on", "hum", "va", "Heu", "voir", "um", "ça.", "ben", "oui", "eu"])
    words += [W("bah", 4.8, 5.0), W("voilà", 5.4, 5.8), W("fin", 5.85, 6.2)]
    found = derush.detect(words, 0.0, 6.2, cuts.preset("light"), None, None)
    assert [c["kind"] for c in found] == ["filler"] * 5
    cut_words = [w["w"] for w in words if any(c["start"] <= w["s"] and c["end"] >= w["e"] for c in found)]
    assert cut_words == ["euh,", "hum", "Heu", "um", "bah"]                  # « ben », « oui » et « eu » (avoir) gardés
    bah = found[-1]
    assert bah["start"] == pytest.approx(words[11]["e"] + 0.15) and bah["end"] == pytest.approx(5.4 - 0.15)
    assert "« bah »" in bah["reason"]
    _untouched(words, found)



TALK = chain(["Alors", "on", "a", "on", "a", "vu", "que", "je", "veux", "dire", "c'est", "bien", "et", "sinon", "mon",
              "chat", "dort", "bref", "voilà"], t0=10.0)


@needs_ffmpeg
def test_false_starts_from_claude_and_without_key(pc, monkeypatch, tmp_path):
    """CA4 : deux plages de faux départ rendues par Claude → deux coupes « faux départ » avec leur raison ; sans clé,
    « on va on va » → seule la première occurrence coupée, rien d'autre."""
    from src.cm.apps.clip import derush
    src = _source(tmp_path / "muet.mp4", 20)
    jid = _job({"anthropic_key": KEY, "model_montage": "claude-haiku-5-5"})
    claude = Claude(monkeypatch, {"cuts": [{"from": 1, "to": 2, "kind": "false_start", "reason": "Faux départ : « on a »"},
                                           {"from": 7, "to": 9, "kind": "false_start", "reason": "Reprise inutile"}]})
    res = derush.compute(jid, {"source": {"title": "Podcast"}}, TALK, src, 10.0, 17.0, {"rhythm": "normal"},
                         context={"title": "Le chat", "hook": "Il dort"})
    assert len(claude.calls) == 1 and claude.calls[0]["model"] == "claude-haiku-5-5"
    assert claude.calls[0]["system"] == derush.SYSTEM and "[1]on [2]a [3]on" in claude.calls[0]["messages"][0]["content"][0]["text"]
    fs = [c for c in res["cuts"] if c["kind"] == "false_start"]
    assert [c["reason"] for c in fs] == ["Faux départ : « on a »", "Reprise inutile"] and res["ai"] == "claude"
    assert fs[0]["start"] > TALK[0]["e"] and fs[0]["end"] < TALK[3]["s"]
    _untouched(TALK, res["cuts"])
    assert res["usage"]["model"] == "claude-haiku-5-5"

    jid2 = _job({"anthropic_key": ""})
    words = chain(["Alors", "on", "va", "on", "va", "voir", "nous", "nous", "sommes", "là"], t0=10.0)
    res = derush.compute(jid2, {}, words, src, 10.0, 14.0, {"rhythm": "normal"})
    assert [c["kind"] for c in res["cuts"]] == ["false_start"] and res["ai"] == "local"
    c = res["cuts"][0]
    assert c["start"] > words[0]["e"] and c["start"] <= words[1]["s"] and words[2]["e"] <= c["end"] < words[3]["s"]
    assert "« on va »" in c["reason"] and "répétitions immédiates" in res["notice"]


@needs_ffmpeg
def test_off_topic_proposed_never_applied(pc, monkeypatch, tmp_path):
    """CA5 : proposition « hors sujet » → coupe inactive, absente des passages coupés tant qu'elle n'est pas acceptée ;
    projet en rendu direct → jamais appliquée. Sans clé : hors sujet indisponible, avec un message."""
    from src.cm.apps.clip import cuts, derush, pipeline, store
    src = _source(tmp_path / "muet.mp4", 20)
    jid = _job({"anthropic_key": KEY}, derush="nervous", review=False)
    Claude(monkeypatch, {"cuts": [{"from": 13, "to": 16, "kind": "off_topic", "reason": "Aparté sur le chat"}]})
    res = derush.compute(jid, {}, TALK, src, 10.0, 17.0, {"rhythm": "nervous"})
    off = [c for c in res["cuts"] if c["kind"] == "off_topic"]
    assert len(off) == 1 and off[0]["active"] is False and off[0]["reason"] == "Aparté sur le chat"
    clip = {"start": 10.0, "end": 17.0, "derush": res["derush"], "cuts": res["cuts"]}
    assert all(not (a <= off[0]["start"] and b >= off[0]["end"]) for a, b in cuts.active_spans(clip))
    accepted = {**clip, "cuts": [{**c, "active": True} if c["kind"] == "off_topic" else c for c in res["cuts"]]}
    assert cuts.final_duration(accepted) < cuts.final_duration(clip)

    store.write_json(jid, "transcript.json", {"words": TALK})
    shutil.copy(src, store.job_dir(jid) / "source.mp4")
    store.update_job(jid, lambda j: j.update(clips=[{"id": "c1", "start": 10.0, "end": 17.0, "title": "Chat", "status": "todo"}]))
    pipeline.step_derush(pipeline.Job(jid))
    c1 = store.raw_job(jid)["clips"][0]
    assert any(c["kind"] == "off_topic" and not c["active"] for c in c1["cuts"])
    assert not any(c["kind"] == "off_topic" and c["active"] for c in c1["cuts"])

    jid2 = _job({"anthropic_key": ""})
    res = derush.compute(jid2, {}, TALK, src, 10.0, 17.0, {"rhythm": "nervous"})
    assert "hors sujet indisponible" in res["notice"] and not any(c["kind"] == "off_topic" for c in res["cuts"])


@needs_ffmpeg
def test_rhythm_change_does_not_call_claude_again(pc, monkeypatch, tmp_path):
    """CA7 : rythme, seuil ou bornes changés à l'intérieur d'une plage déjà analysée → aucun nouvel appel à Claude."""
    from src.cm.apps.clip import derush
    src = _source(tmp_path / "muet.mp4", 20)
    jid = _job({"anthropic_key": KEY})
    claude = Claude(monkeypatch, {"cuts": [{"from": 1, "to": 2, "kind": "false_start", "reason": "Faux départ"}]})
    first = derush.compute(jid, {}, TALK, src, 10.0, 17.0, {"rhythm": "normal"})
    assert len(claude.calls) == 1
    again = derush.compute(jid, {}, TALK, src, 10.0, 17.0, {"rhythm": "nervous"}, first["cuts"])
    tuned = derush.compute(jid, {}, TALK, src, 10.0, 17.0, {"rhythm": "normal", "silence_min": 1.2})
    narrower = derush.compute(jid, {}, TALK, src, 10.3, 16.0, {"rhythm": "normal"})
    assert len(claude.calls) == 1
    assert {r["ai"] for r in (again, tuned, narrower)} == {"cache"}
    assert any(c["kind"] == "false_start" for c in again["cuts"]) and tuned["derush"]["rhythm"] == "custom"



@needs_ffmpeg
@pytest.mark.asyncio
async def test_route_keeps_decisions_and_records_cost(pc, monkeypatch, tmp_path):
    """POST /jobs/{id}/derush sans clip créé : coupes, durée finale ; une coupe désactivée par la personne le reste
    après un changement de seuil ou de bornes ; un appel à Claude relevé sous l'outil « Dérush »."""
    from src.cm.apps.clip import costs, store
    jid = _job({"anthropic_key": KEY})
    words = chain(["Alors", "on", "a", "on", "a", "vu"], t0=10.0) + chain(["ça", "marche", "très", "bien", "voilà", "fin"], t0=13.0)
    store.write_json(jid, "transcript.json", {"words": words})
    _source(store.job_dir(jid) / "source.mp4", 20)
    claude = Claude(monkeypatch, {"cuts": [{"from": 1, "to": 2, "kind": "false_start", "reason": "Faux départ"}]})
    async with _client() as c:
        r = await c.post(f"{BASE}/jobs/{jid}/derush", json={"start": 10.0, "end": 15.5, "derush": {"rhythm": "normal"},
                                                              "title": "Ça marche"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert set(body) == {"derush", "cuts", "duration", "ai", "notice", "cost"}
        assert body["cost"]["usd"] > 0 and body["derush"]["rhythm"] == "normal"
        kinds = [x["kind"] for x in body["cuts"]]
        assert kinds.count("silence") == 1 and kinds.count("false_start") == 1
        assert body["duration"] == pytest.approx(5.5 - sum(x["end"] - x["start"] for x in body["cuts"]), abs=1e-3)
        mine = [{**x, "active": False} if x["kind"] == "silence" else x for x in body["cuts"]]
        r = await c.post(f"{BASE}/jobs/{jid}/derush", json={"start": 10.0, "end": 15.5, "cuts": mine,
                                                              "derush": {"rhythm": "normal", "silence_min": 0.8}})
        again = r.json()
        assert [x["active"] for x in again["cuts"] if x["kind"] == "silence"] == [False] and again["cost"] is None
        r = await c.post(f"{BASE}/jobs/{jid}/derush", json={"start": 10.2, "end": 15.0, "cuts": mine, "derush": {"rhythm": "normal"}})
        assert [x["active"] for x in r.json()["cuts"] if x["kind"] == "silence"] == [False]
        assert len(claude.calls) == 1
        bad = await c.post(f"{BASE}/jobs/{jid}/derush", json={"start": 10.0, "end": 15.5, "derush": {"rhythm": "normal", "silence_min": 0.1}})
        assert bad.status_code == 422
    assert costs.TOOLS["derush"] == "Dérush"
    assert costs.of_job(jid)["by_tool"]["derush"]["calls"] == len(claude.calls)



@pytest.mark.asyncio
async def test_draft_keeps_clears_and_revalidates(pc):
    """CA13 : brouillon sans `derush` ni `cuts` → gardés ; `cuts: []` → effacées ; dérush changé sur un clip créé →
    « à valider » puis nouveau rendu à la validation. CA14 : moins de 3 s après coupes → refus ; coupes hors bornes
    ignorées."""
    from src.cm.apps.clip import cuts, store
    jid = _job()
    cut_list = [{"start": 12.0, "end": 13.0, "kind": "silence", "reason": "Silence de 1,2 s", "active": True}]
    done = {"id": "c1", "start": 10.0, "end": 40.0, "title": "Un", "hook": "", "status": "done", "file": "clip.mp4",
            "style": "karaoke", "layout": "auto", "derush": cuts.preset("normal"), "cuts": cut_list}
    store.update_job(jid, lambda j: j.update(status="review", clips=[done]))
    async with _client() as c:
        old_app = {"clips": [{"id": "c1", "start": 10.0, "end": 40.0, "title": "Un", "style": "karaoke", "layout": "auto"}]}
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json=old_app)
        clip = r.json()["clips"][0]
        assert r.status_code == 200 and clip["cuts"] == cut_list and clip["derush"]["rhythm"] == "normal"
        assert clip["status"] == "done"                                          # rien de changé : le rendu reste
        changed = {"clips": [{**old_app["clips"][0], "derush": {"rhythm": "nervous"}}]}
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json=changed)
        assert r.json()["clips"][0]["status"] == "draft" and r.json()["clips"][0]["derush"]["rhythm"] == "nervous"
        r = await c.post(f"{BASE}/jobs/{jid}/clips/c1/validate", json={"clip": changed["clips"][0]})
        assert r.status_code == 200 and r.json()["clips"][0]["status"] == "todo" and pc[-1] == (jid, "review-render")
        store.update_job(jid, lambda j: j["clips"][0].update(status="draft"))
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{**old_app["clips"][0], "cuts": []}]})
        assert r.json()["clips"][0]["cuts"] == []
        far = [{"start": 50.0, "end": 55.0, "kind": "silence", "active": True},
               {"start": 8.0, "end": 11.0, "kind": "filler", "reason": "Hésitation", "active": True}]
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{**old_app["clips"][0], "cuts": far}]})
        assert [(x["start"], x["end"]) for x in r.json()["clips"][0]["cuts"]] == [(10.0, 11.0)]
        tight = [{"start": 10.5, "end": 38.0, "kind": "silence", "active": True}]
        r = await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{**old_app["clips"][0], "cuts": tight}]})
        assert r.status_code == 422 and "moins de 3 secondes" in r.json()["detail"]
        off = [{**tight[0], "active": False}]
        assert (await c.put(f"{BASE}/jobs/{jid}/draft", json={"clips": [{**old_app["clips"][0], "cuts": off}]})).status_code == 200



def test_kpis_use_final_duration():
    """CA15 : indice de durée et notes par réseau calculés sur la durée finale."""
    from src.cm.apps.clip import cuts, kpis
    clip = {"start": 10.0, "end": 85.0, "score": 70, "derush": cuts.preset("normal"),
            "cuts": [{"start": 20.0, "end": 40.0, "kind": "silence", "reason": "", "active": True},
                     {"start": 50.0, "end": 55.0, "kind": "filler", "reason": "", "active": True},
                     {"start": 60.0, "end": 70.0, "kind": "off_topic", "reason": "", "active": False}]}
    assert cuts.final_duration(clip) == pytest.approx(50.0)
    k = kpis.for_clip(clip)
    assert k["duration_ok"]["reels"]["note"].startswith("50 s")
    plain = kpis.for_clip({**clip, "derush": {"rhythm": "none"}})
    assert plain["duration_ok"]["reels"]["note"].startswith("75 s")
    assert kpis.montage_score(clip, None, {})["details"]["duration"]["note"].startswith("50 s")



@pytest.mark.asyncio
async def test_launch_option_defaults_from_settings(pc):
    """CA18 (API) : « Dérush des clips » au lancement ; sans choix, le défaut des Réglages."""
    from src.cm.apps.clip import store
    async with _client() as c:
        assert (await c.get(f"{BASE}/settings")).json()["derush"] == "none"
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/v", "derush": "normal"})
        assert r.status_code == 200 and r.json()["options"]["derush"] == "normal"
        assert (await c.put(f"{BASE}/settings", json={"derush": "light"})).json()["derush"] == "light"
        r = await c.post(f"{BASE}/jobs", json={"url": "https://x.test/w"})
        assert r.json()["options"]["derush"] == "light"
        assert (await c.post(f"{BASE}/jobs", json={"url": "https://x.test/w", "derush": "fou"})).status_code == 422
    assert store.raw_settings()["derush"] == "light"


def _launch_job(monkeypatch, rhythm, review):
    from src.cm.apps.clip import pipeline, store
    jid = _job({"anthropic_key": KEY}, derush=rhythm, review=review)
    more = chain(["et", "encore", "un", "moment", "pour", "finir", "la", "journée", "tranquille", "voilà"], t0=40.0)
    store.write_json(jid, "transcript.json", {"words": TALK + more})
    (store.job_dir(jid) / "source.mp4").write_bytes(b"x")   # illisible : niveau sonore absent, trous jugés silencieux
    clips = [{"id": "c1", "start": 10.0, "end": 17.0, "title": "Un", "hook": "", "status": "todo"},
             {"id": "c2", "start": 39.5, "end": 44.0, "title": "Deux", "hook": "", "status": "todo"}]
    for name in ("step_source", "step_download", "step_transcribe", "step_montage"):
        monkeypatch.setattr(pipeline, name, lambda job: None)
    monkeypatch.setattr(pipeline, "step_analyze", lambda job: job.update(lambda j: j.update(clips=[dict(c) for c in clips])))
    return jid


def test_launch_review_and_direct_render(pc, monkeypatch):
    """CA18 : rythme « Normal » au lancement → en « Je valide avant », chaque moment arrive avec ses coupes ; en rendu
    direct, chaque clip est rendu avec ses coupes actives (hors sujet jamais appliqué)."""
    from src.cm.apps.clip import costs, cuts, pipeline, render, store
    Claude(monkeypatch, {"cuts": [{"from": 1, "to": 2, "kind": "false_start", "reason": "Faux départ"}]})
    jid = _launch_job(monkeypatch, "normal", True)
    pipeline.run(jid, "full")
    j = store.raw_job(jid)
    assert j["status"] == "review"
    for c in j["clips"]:
        assert c["status"] == "draft" and c["derush"]["rhythm"] == "normal" and c["cuts"]
    assert costs.of_job(jid)["by_tool"]["derush"]["calls"] == 2

    rendered = []

    def fake_render(src, out_dir, clip, words, media, source, style, layout, progress=None):
        rendered.append((clip["id"], cuts.active_spans(clip)))
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "clip.mp4").write_bytes(b"mp4")
        return {"file": "clip.mp4", "size": 3}
    monkeypatch.setattr(render, "render_clip", fake_render)
    jid = _launch_job(monkeypatch, "normal", False)
    store.update_job(jid, lambda j: j.update(media={"width": 160, "height": 120, "duration": 60, "has_audio": True}))
    pipeline.run(jid, "full")
    assert store.raw_job(jid)["status"] == "done"
    assert [cid for cid, _ in rendered] == ["c1", "c2"] and all(spans for _, spans in rendered)


def test_restart_does_not_call_claude_again(pc, monkeypatch):
    """CA19 : reprise après une coupure pendant le dérush → aucun nouvel appel pour les clips déjà traités, ni pour
    celui dont la réponse était arrivée."""
    from src.cm.apps.clip import pipeline, store
    claude = Claude(monkeypatch, {"cuts": []})
    jid = _launch_job(monkeypatch, "normal", True)
    store.update_job(jid, lambda j: j.update(clips=[{"id": "c1", "start": 10.0, "end": 17.0, "title": "Un", "status": "draft"},
                                                    {"id": "c2", "start": 39.5, "end": 44.0, "title": "Deux", "status": "draft"}]))
    pipeline.step_derush(pipeline.Job(jid))
    assert len(claude.calls) == 2
    store.update_job(jid, lambda j: j["clips"][1].pop("derush"))   # coupé après la réponse de Claude, avant l'écriture
    pipeline.step_derush(pipeline.Job(jid))
    assert len(claude.calls) == 2 and "derush" in store.raw_job(jid)["clips"][1]



def _render(src, out_dir, clip, words=(), layout="center", media=None, hook=""):
    from src.cm.apps.clip import render
    media = media or render.probe_media(src)
    return render.render_clip(src, out_dir, {"hook": hook, **clip}, list(words), media, {}, "karaoke", layout)


def _gray_frames(path, w=27, h=48):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(float)


def _psnr(a, b):
    import math
    mse = float(((a - b) ** 2).mean())
    return 99.0 if mse == 0 else 10 * math.log10(255 ** 2 / mse)


def _cut(a, b, kind="silence"):
    return {"start": a, "end": b, "kind": kind, "reason": "", "active": True}


@needs_ffmpeg
def test_cuts_keep_image_and_sound_together(pc, small, tmp_path):
    """CA8 : source de 30 s (éclair et bip chaque seconde), 8 coupes → durée = somme des passages gardés ± 1 image ;
    écart éclair / bip ≤ 40 ms sur chaque seconde, la dernière comprise."""
    import numpy as np
    from src.cm.apps.clip import cuts
    src = _source(tmp_path / "eclairs.mp4", 30,
                  video="color=c=black:s=160x120:r=25,drawbox=c=white:t=fill:enable='lt(mod(t,1),0.02)'",
                  audio="0.8*sin(2*PI*1000*t)*lt(mod(t,1),0.06)")
    marks = [2, 5, 8, 11, 14, 17, 20, 23]
    clip = {"id": "c1", "start": 0.0, "end": 30.0, "derush": cuts.preset("normal"),
            "cuts": [_cut(n + 0.3, n + 0.71) for n in marks[:-1]] + [_cut(25.13, 26.87)]}
    out = tmp_path / "c1"
    _render(src, out, clip)
    kept = cuts.kept_ranges(clip, FPS)
    expected = sum(b - a for a, b in kept)
    assert _duration(out / "clip.mp4") == pytest.approx(expected, abs=FRAME + 1e-3)
    frames = _gray_frames(out / "clip.mp4", 8, 8).mean(axis=(1, 2))
    flashes = [i / FPS for i, v in enumerate(frames) if v > 128 and (i == 0 or frames[i - 1] <= 128)]
    pcm = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(out / "clip.mp4"), "-vn", "-ac", "1", "-ar", "8000",
                                        "-f", "f32le", "-"], capture_output=True, check=True).stdout, np.float32)
    loud = np.abs(pcm) > 0.3
    beeps, last = [], -1.0
    for i in np.flatnonzero(loud):
        t = i / 8000
        if t - last > 0.15:
            beeps.append(t)
        last = t
    assert len(flashes) == 29 and len(beeps) == 29                     # la seconde 26 est coupée avec son éclair et son bip
    assert max(abs(f - b) for f, b in zip(flashes, beeps)) <= 0.04
    assert flashes[-1] == pytest.approx(cuts.remap_words([W("x", 29.0, 29.02)], kept)[0]["s"], abs=FRAME)


@needs_ffmpeg
@pytest.mark.parametrize("layout", ["compose", "auto"])
def test_cut_frames_match_source_time(pc, small, monkeypatch, tmp_path, layout):
    """CA9 : en calques (un calque suivi, fenêtre 5-10 s) et en cadrage visage, l'image du clip dérushé à l'instant T
    est celle du clip non dérushé au même instant de la source (PSNR ≥ 35 dB, rendu sans texte)."""
    from src.cm.apps.clip import cuts, reframe
    src = _source(tmp_path / "mire.mp4", 24, video="testsrc2=s=320x180:r=25")
    monkeypatch.setattr(reframe, "face_centers", lambda video, start, end, step=0.5:
                        [(i * 0.5, 0.3 + 0.4 * (i % 20) / 20) for i in range(int((end - start) * 2))])
    clip = {"id": "c1", "start": 2.0, "end": 22.0, "layout": layout}
    if layout == "compose":
        clip["composition"] = {"background": {"type": "blur"}, "layers": [
            {"id": "l1", "name": "Fond", "src": {"x": 0, "y": 0, "w": 1, "h": 1}, "dst": {"x": 0, "y": 0, "w": 1, "h": 1}},
            {"id": "l2", "name": "Suivi", "src": {"x": 0.3, "y": 0.3, "w": 0.3, "h": 0.3},
             "dst": {"x": 0.1, "y": 0.55, "w": 0.6, "h": 0.25}, "shape": "round", "start": 5, "end": 10,
             "enter": "pop", "exit": "fade",
             "track": {"t": 8.0, "points": [[7.0 + k * 0.5, 0.3 + 0.03 * k, 0.4, 0.3, 0.3] for k in range(11)]}}]}
    plain, cut = tmp_path / "plain", tmp_path / "cut"
    _render(src, plain, clip, layout=layout)
    dclip = {**clip, "derush": cuts.preset("normal"),
             "cuts": [_cut(5.3, 6.1), _cut(8.52, 9.3), _cut(11.0, 11.5), _cut(15.2, 16.0)]}
    _render(src, cut, dclip, layout=layout)
    a, b = _gray_frames(plain / "clip.mp4"), _gray_frames(cut / "clip.mp4")
    kept = cuts.kept_ranges(dclip, FPS)
    assert len(b) == pytest.approx(round(sum(y - x for x, y in kept) * FPS), abs=1)
    worst = min(_psnr(b[k], a[round((cuts.to_source(k / FPS, kept) - 2.0) * FPS)]) for k in range(0, len(b) - 1))
    assert worst >= 35


@needs_ffmpeg
def test_subtitles_hook_and_hyperframes_on_final_time(pc, small, tmp_path):
    """CA10 : aucun mot coupé affiché, chaque mot à son temps recalé ± 0,04 s, accroche de 0,15 à 3,2 s du clip final.
    CA12 : HyperFrames → vidéo de base de même durée que clip.mp4 ± 1 image, mots aux temps recalés."""
    import re
    from src.cm.apps.clip import cuts, render
    src = _source(tmp_path / "parole.mp4", 12)
    words = chain(["Bonjour", "euh", "tout", "le", "monde", "on", "va", "on", "va", "commencer"], t0=1.0, length=0.36, gap=0.04)
    words += [W("ici", 6.0, 6.4), W("fin", 7.2, 7.6)]
    clip = {"id": "c1", "start": 0.8, "end": 8.0, "derush": cuts.preset("normal"),
            "cuts": [_cut(1.4, 1.8, "filler"), _cut(3.0, 3.8, "false_start"), _cut(5.08, 5.88)]}
    out = tmp_path / "c1"
    _render(src, out, clip, words, hook="Le secret")
    kept = cuts.kept_ranges(clip, FPS)
    assert kept == cuts.kept_ranges(clip)                                    # bornes déjà sur les images : rien ne bouge

    def final(t):
        return t - 0.8 - sum(min(c["end"], t) - c["start"] for c in clip["cuts"] if c["start"] < t)
    ass = (out / "sub.ass").read_text("utf-8")
    shown = {}
    for line in ass.splitlines():
        m = re.match(r"Dialogue: 0,(\d):(\d\d):(\d\d)\.(\d\d),.*\\fscy112\}([^{]+)\{", line)
        if m:
            shown[m.group(5)] = int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 100
    assert "EUH" not in ass
    assert set(shown) == {"BONJOUR", "TOUT", "LE", "MONDE", "ON", "VA", "COMMENCER", "ICI", "FIN"}
    for w in words:
        key = w["w"].upper()
        if key in shown and key not in ("ON", "VA"):
            assert shown[key] == pytest.approx(final(w["s"]), abs=0.04), key
    assert shown["ON"] == pytest.approx(final(words[7]["s"]), abs=0.04)     # seule la seconde occurrence reste
    hook = next(line for line in ass.splitlines() if ",Hook," in line)
    assert hook.startswith("Dialogue: 1,0:00:00.15,0:00:03.20,Hook")

    clip_len = _duration(out / "clip.mp4")
    z = render.hyperframes_project(src, out, {**clip, "hook": "Le secret"}, words, render.probe_media(src), {"title": "V"})
    with zipfile.ZipFile(z) as zf:
        zf.extract("assets/video.mp4", tmp_path / "hf")
        meta = json.loads(zf.read("clip.json"))
        html = zf.read("index.html").decode()
    assert _duration(tmp_path / "hf" / "assets" / "video.mp4") == pytest.approx(clip_len, abs=FRAME + 1e-3)
    assert [w["text"] for w in meta["words"]] == ["Bonjour", "tout", "le", "monde", "on", "va", "commencer", "ici", "fin"]
    for w in meta["words"][:4]:
        src_w = next(x for x in words if x["w"] == w["text"])
        assert w["start"] == pytest.approx(final(src_w["s"]), abs=0.04)
    total = round(sum(b - a for a, b in kept), 3)
    assert f'data-duration="{total}"' in html and meta["kept"] == [[round(a, 3), round(b, 3)] for a, b in kept]


@needs_ffmpeg
def test_no_derush_same_ffmpeg_command(pc, monkeypatch, tmp_path):
    """CA11 : clip sans dérush (job.json sans les champs, rythme « none », coupes vides ou toutes inactives) →
    arguments ffmpeg et sous-titres identiques à ceux d'un rendu sans dérush."""
    from src.cm.apps.clip import config, cuts, render, subtitles
    from src.cm.apps.clip.transcribe import words_between
    src = _source(tmp_path / "v.mp4", 12)
    media = render.probe_media(src)
    words = chain(["Un", "deux", "trois", "quatre"], t0=2.5)
    seen = []

    def fake(args, duration, progress=None, cwd=None):
        seen.append((args, duration))
        (cwd / "clip.mp4").write_bytes(b"mp4")
    monkeypatch.setattr(render, "run_ffmpeg", fake)
    base = {"id": "c1", "start": 2.0, "end": 10.0}
    vf, _ = render.video_filter("center", src, 2.0, 10.0, media["width"], media["height"], base)
    expected = ["-ss", "2.000", "-t", "8.000", "-i", str(src), "-filter_complex",
                f"{vf};[v0]subtitles=filename=sub.ass:fontsdir={config.FONTS_DIR}[vs]", "-map", "[vs]",
                "-map", "0:a:0", "-c:a", "aac", "-b:a", "160k", *render.ENC, "-movflags", "+faststart", "clip.mp4"]
    variants = [base, {**base, "derush": {"rhythm": "none"}, "cuts": [_cut(3.0, 4.0)]},
                {**base, "derush": cuts.preset("normal"), "cuts": []},
                {**base, "derush": cuts.preset("normal"), "cuts": [{**_cut(3.0, 4.0), "active": False}]}]
    ass = subtitles.build_ass(words_between(words, 2.0, 10.0), 2.0, 10.0, "karaoke", "", render.placement(base))
    for n, clip in enumerate(variants):
        _render(src, tmp_path / f"c{n}", clip, words, media=media)
        assert seen[-1] == (expected, 8.0)
        assert (tmp_path / f"c{n}" / "sub.ass").read_text("utf-8") == ass


@needs_ffmpeg
def test_speed(pc, small, tmp_path):
    """CA22 : calcul sans IA d'un moment de 60 s ≤ 2 s ; rendu de 60 s avec 20 coupes ≤ 1,5 × le rendu sans coupe."""
    from src.cm.apps.clip import cuts, derush
    jid = _job({"anthropic_key": ""})
    src = _source(tmp_path / "long.mp4", 62, video="testsrc2=s=320x180:r=25", audio="0.3*sin(2*PI*220*t)*lt(mod(t,3),2)")
    words = [W(f"mot{i}", 0.5 + i * 0.5, 0.85 + i * 0.5) for i in range(116)]
    began = time.monotonic()
    res = derush.compute(jid, {}, words, src, 0.0, 60.0, {"rhythm": "nervous"})
    assert time.monotonic() - began <= 2.0 and res["ai"] == "local"
    clip = {"id": "c1", "start": 0.0, "end": 60.0}
    began = time.monotonic()
    _render(src, tmp_path / "plain", clip)
    plain = time.monotonic() - began
    dclip = {**clip, "derush": cuts.preset("normal"), "cuts": [_cut(1.0 + 2.9 * k, 1.5 + 2.9 * k) for k in range(20)]}
    began = time.monotonic()
    _render(src, tmp_path / "cut", dclip)
    assert time.monotonic() - began <= 1.5 * plain + 0.5
