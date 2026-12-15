"""Proto Cut, relecture des clips rendus par l'IA (réglages choisis par l'IA) : images du clip.mp4 relues après chaque
rendu, résultat gardé sur le clip, une correction au plus puis une seconde relecture (compteur d'appels et de rendus,
reprise après une coupure), clip encore mauvais laissé « à revoir », coûts relevés sous l'outil « relecture » ; texte du
clip, affichage de la source et signal facecam envoyés, sujet hors de l'image corrigé sans montage IA, clip facecam
jamais corrigé vers un recadrage. Claude simulé, rendu simulé."""
import pytest

from helpers.clip_ai_settings import BASE, Claude, _auto_job, _client, pc  # noqa: F401  (fixture)

KEEP = {"style": "keep", "sub_bottom": -1, "hook_top": -1, "framing": "keep", "remove_layers": []}
OK = {"ok": True, "problems": [], "fix": KEEP}
ON_FACE = {"ok": False, "problems": [{"kind": "sub_on_face", "detail": "Sous-titres sur le menton."}],
           "fix": {**KEEP, "sub_bottom": 0.5}}
STILL_BAD = {"ok": False, "problems": [{"kind": "face_cut", "detail": "Visage coupé à gauche."}],
             "fix": {**KEEP, "framing": "blur"}}
TOPIC = {"ok": False, "problems": [{"kind": "topic_offscreen", "detail": "On parle du personnage qui danse, seule la "
                                                                 "facecam est à l'image."}], "fix": KEEP}
FACECAM = {"value": True, "reason": "Petit visage au même coin sur 3 images sur 3.", "boxes": [[0.82, 0.05, 0.08, 0.12]]}


@pytest.fixture
def media(pc, monkeypatch):
    """Rendu et images simulés : chaque rendu et chaque image lue sont comptés."""
    from src.cm.apps.clip import montage, render
    seen = {"renders": [], "frames": []}

    def fake_render(src, out_dir, clip, words, media, source, style, layout, progress=None):
        seen["renders"].append((clip["id"], clip.get("sub_bottom"), layout))
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "clip.mp4").write_bytes(b"mp4")
        return {"file": "clip.mp4", "size": 3}

    def fake_frames(video, start, end, n=5):
        seen["frames"].append(str(video))
        return [(start + (end - start) * (i + 0.5) / n, b"\xff\xd8img") for i in range(n)]
    monkeypatch.setattr(render, "render_clip", fake_render)
    monkeypatch.setattr(montage, "frames", fake_frames)
    return seen


def _with_clips(jid, *ids, status="todo", **extra):
    from src.cm.apps.clip import store
    clips = [{"id": cid, "start": 10.0 + i * 60, "end": 40.0 + i * 60, "title": cid, "hook": "", "status": status,
              "style": "karaoke", "layout": "auto", "sub_bottom": 0.71, **extra} for i, cid in enumerate(ids)]
    store.update_job(jid, lambda j: j.update(clips=clips))
    (store.job_dir(jid) / "source.mp4").write_bytes(b"x")


def test_full_run_reviews_each_rendered_clip(pc, monkeypatch, media):
    """Projet complet : après le rendu, chaque clip est relu sur des images de son clip.mp4 (modèle de la relecture) ;
    `ai_review` gardé sur le clip ; coût de chaque relecture rattaché au projet."""
    from src.cm.apps.clip import costs, pipeline, review, store
    jid = _auto_job()
    for name in ("step_source", "step_download", "step_transcribe", "step_montage"):
        monkeypatch.setattr(pipeline, name, lambda job: None)
    monkeypatch.setattr(pipeline, "step_analyze", lambda job: _with_clips(jid, "c1", "c2"))
    store.save_settings({"model_review": "claude-haiku-5-5", "review": False})
    store.update_job(jid, lambda j: j["options"].update(review=False))
    claude = Claude(monkeypatch, relecture=OK)
    pipeline.run(jid, "full")
    j = store.raw_job(jid)
    assert j["status"] == "done"
    for c in j["clips"]:
        assert c["status"] == "done"
        assert c["ai_review"] == {"ok": True, "problems": [], "fixed": False, "reviews": 1, "changes": {}}
    calls = claude.of("relecture")
    assert len(calls) == 2 and {kw["model"] for kw in calls} == {"claude-haiku-5-5"}
    assert [f.rsplit("/", 3)[-3:] for f in media["frames"]] == [["clips", "c1", "clip.mp4"], ["clips", "c2", "clip.mp4"]]
    assert sum(1 for b in calls[0]["messages"][0]["content"] if b["type"] == "image") == 4
    for word in ("Visage coupé", "visage", "texte affiché", "zones des applis", "zone vide", "n'est plus dans le cadre"):
        assert word.lower() in review.SYSTEM.lower()
    assert costs.of_job(jid)["by_tool"]["relecture"]["calls"] == 2


def test_one_correction_at_most_then_to_review(pc, monkeypatch, media):
    """Problème signalé : une correction (réglages changés, nouveau rendu de ce clip seul), puis une seconde relecture ;
    encore mauvais : « à revoir » (ok faux, corrigé), jamais un deuxième nouveau rendu ; les autres clips sont bons.
    Une relance ensuite ne relit ni ne rend plus rien."""
    from src.cm.apps.clip import costs, pipeline, store
    jid = _auto_job()
    _with_clips(jid, "c1", "c2")
    claude = Claude(monkeypatch, relecture=[ON_FACE, STILL_BAD, OK])
    job = pipeline.Job(jid)
    pipeline.step_render(job)
    pipeline.step_review(job)
    c1, c2 = store.raw_job(jid)["clips"]
    assert media["renders"] == [("c1", 0.71, "auto"), ("c2", 0.71, "auto"), ("c1", 0.5, "auto")]
    assert len(claude.of("relecture")) == 3
    assert c1["ai_review"] == {"ok": False, "problems": STILL_BAD["problems"], "fixed": True, "reviews": 2,
                               "changes": {"sub_bottom": 0.5}}
    assert c1["sub_bottom"] == 0.5 and c1["layout"] == "auto" and c1["status"] == "done"
    assert c2["ai_review"]["ok"] is True and c2["ai_review"]["fixed"] is False
    assert costs.of_job(jid)["by_tool"]["relecture"]["calls"] == 3
    pipeline.step_review(job)
    store.update_job(jid, lambda j: j["steps"].update({s: {"status": "done", "progress": 1.0} for s in j["steps"]}))
    for name in ("step_source", "step_download", "step_transcribe", "step_montage"):
        monkeypatch.setattr(pipeline, name, lambda job: None)
    pipeline.run(jid, "full")
    assert len(media["renders"]) == 3 and len(claude.of("relecture")) == 3


def test_no_usable_fix_leaves_clip_to_review(pc, monkeypatch, media):
    """Problème sans correction utilisable (tout gardé, valeurs hors bornes, montage absent) : aucun nouveau rendu."""
    from src.cm.apps.clip import pipeline, store
    jid = _auto_job()
    _with_clips(jid, "c1", status="done")
    bad = {"ok": False, "problems": [{"kind": "empty_band", "detail": "Bande noire en bas."}],
           "fix": {**KEEP, "sub_bottom": 0.99, "framing": "compose"}}
    claude = Claude(monkeypatch, relecture=bad)
    pipeline.step_review(pipeline.Job(jid))
    c1 = store.raw_job(jid)["clips"][0]
    assert c1["ai_review"] == {"ok": False, "problems": bad["problems"], "fixed": False, "reviews": 1, "changes": {}}
    assert media["renders"] == [] and len(claude.of("relecture")) == 1


@pytest.mark.parametrize("status", ["running", "done"])
def test_review_resumes_after_cut_without_another_render(pc, monkeypatch, media, status):
    """Coupure pendant la correction (rendu en cours) ou juste après (rendu fini, seconde relecture pas faite) : la
    reprise ne refait que ce qui manque, jamais une seconde correction."""
    from src.cm.apps.clip import pipeline, store
    jid = _auto_job()
    pending = {"ok": False, "problems": ON_FACE["problems"], "fixed": True, "reviews": 1, "pending": True,
               "changes": {"sub_bottom": 0.5}}
    _with_clips(jid, "c1", status=status, ai_review=pending)
    store.update_job(jid, lambda j: j.update(status="running", heartbeat=store.now() - 600, mode="full"))
    store.update_job(jid, lambda j: j["steps"].update({s: {"status": "done", "progress": 1.0} for s in j["steps"]}))
    launched = []
    monkeypatch.setattr(pipeline, "launch", lambda job_id, mode="full", message="": launched.append(mode))
    assert pipeline.resume_stale() == [jid] and launched == ["full"]
    for name in ("step_source", "step_download", "step_transcribe", "step_montage"):
        monkeypatch.setattr(pipeline, name, lambda job: None)
    claude = Claude(monkeypatch, relecture=[STILL_BAD, OK])
    pipeline.run(jid, "full")
    c1 = store.raw_job(jid)["clips"][0]
    assert len(media["renders"]) == (1 if status == "running" else 0)
    assert len(claude.of("relecture")) == 1
    assert c1["ai_review"] == {"ok": False, "problems": STILL_BAD["problems"], "fixed": True, "reviews": 2,
                               "changes": {"sub_bottom": 0.5}}


def test_review_failure_keeps_other_clips_going(pc, monkeypatch, media):
    """Relecture impossible (API) : ce clip reste à revoir avec la raison, les autres sont relus."""
    from src.cm.apps.clip import analyze, pipeline, review, store
    jid = _auto_job()
    _with_clips(jid, "c1", "c2", status="done")
    real = review.ask

    def ask(key, model, clip, job, images, words=None):
        if clip["id"] == "c1":
            raise analyze.AnalyzeError("API Anthropic : erreur 529.")
        return real(key, model, clip, job, images, words)
    monkeypatch.setattr(review, "ask", ask)
    Claude(monkeypatch, relecture=OK)
    pipeline.step_review(pipeline.Job(jid))
    c1, c2 = store.raw_job(jid)["clips"]
    assert c1["ai_review"]["ok"] is False and c1["ai_review"]["error"] == "API Anthropic : erreur 529."
    assert c1["ai_review"]["problems"][-1]["kind"] == "other" and c2["ai_review"]["ok"] is True


def test_manual_render_drops_old_review_without_new_one(pc, monkeypatch, media):
    """Retouche à la main (« render:<id> ») : nouveau rendu sans relecture, l'ancienne relecture retirée ; sans
    l'option, aucune relecture."""
    from src.cm.apps.clip import pipeline, store
    jid = _auto_job()
    _with_clips(jid, "c1", status="todo", ai_review={"ok": True, "problems": [], "fixed": False, "reviews": 1})
    claude = Claude(monkeypatch, relecture=OK)
    pipeline.run(jid, "render:c1")
    c1 = store.raw_job(jid)["clips"][0]
    assert c1["status"] == "done" and "ai_review" not in c1 and claude.calls == []
    store.update_job(jid, lambda j: j["options"].pop("auto_settings"))
    pipeline.step_review(pipeline.Job(jid))
    assert claude.calls == []


def test_fix_patch_bounds_and_layers():
    from src.cm.apps.clip import review
    comp = {"layers": [{"id": "l1"}, {"id": "l2"}]}
    clip = {"style": "karaoke", "layout": "compose", "composition": comp, "sub_bottom": 0.7, "hook_top": 0.12}
    keep = dict(KEEP)
    assert review.fix_patch(clip, keep, []) == {}
    assert review.fix_patch(clip, {**keep, "sub_bottom": 0.705, "hook_top": 0.5, "style": "sobre"}, []) == {"style": "sobre"}
    assert review.fix_patch(clip, {**keep, "remove_layers": ["l2"]}, []) == {"composition": {"layers": [{"id": "l1"}]}}
    assert review.fix_patch(clip, {**keep, "remove_layers": ["l1", "l2"]}, []) == {"layout": "auto"}
    assert review.fix_patch(clip, {**keep, "framing": "blur"}, [{"layer": "l2"}]) == {"layout": "blur"}
    plain = {"layout": "auto"}
    assert review.fix_patch(plain, {**keep, "framing": "compose"}, []) == {}
    assert review.changes(clip, {"composition": {"layers": [{"id": "l1"}]}, "sub_bottom": 0.5}) == \
        {"sub_bottom": 0.5, "removed_layers": ["l2"]}


def test_fix_patch_on_a_facecam_clip():
    """Clip facecam : un recadrage demandé par Claude est ignoré ; dernier calque retiré → cadrage sûr donné (« blur »
    sans lui), jamais « auto », et aucun changement si le clip est déjà sur ce cadrage sûr."""
    from src.cm.apps.clip import framing, review
    comp = {"template": "incrustation", "layers": [{"id": "l1", "track": True}, {"id": "l2"}]}
    clip = {"layout": "compose", "composition": comp, "sub_bottom": 0.7, "ai_settings": {"facecam": FACECAM}}
    for crop in framing.GUARDED_FRAMINGS:
        assert review.fix_patch(clip, {**KEEP, "framing": crop}, []) == {}
        assert review.fix_patch({**clip, "layout": "blur"}, {**KEEP, "framing": crop}, []) == {}
    assert review.fix_patch(clip, {**KEEP, "framing": "blur"}, []) == {"layout": "blur"}
    safe = framing.safe_framing(FACECAM, 16 / 9)
    patch = review.fix_patch(clip, {**KEEP, "remove_layers": ["l2"]}, [{"layer": "l1"}], safe)
    assert patch == {"composition": safe["composition"]}
    assert review.changes(clip, patch) == {"template": "facecam_haut"}
    assert review.fix_patch(clip, {**KEEP, "remove_layers": ["l1", "l2"]}, []) == {"layout": "blur"}
    assert review.fix_patch(clip, {**KEEP, "framing": "auto", "remove_layers": ["l1", "l2"]}, []) == {"layout": "blur"}
    on_safe = {**clip, "composition": safe["composition"]}
    ids = [lay["id"] for lay in safe["composition"]["layers"]]
    assert review.fix_patch(on_safe, {**KEEP, "remove_layers": ids}, [], safe) == {}


def test_review_request_has_clip_text_screen_and_facecam(pc, monkeypatch, media):
    """La relecture reçoit ce qui est dit dans le clip (mots gardés par les coupes, en temps du clip), ce qui est affiché
    dans la source et le signal facecam ; la consigne connaît topic_offscreen."""
    from src.cm.apps.clip import pipeline, review, store
    jid = _auto_job()
    cut = {"start": 20.0, "end": 25.0, "kind": "off_topic", "reason": "hors sujet", "active": True}
    _with_clips(jid, "c1", status="done", derush={"rhythm": "normal"}, cuts=[cut], ai_settings={"facecam": FACECAM})
    store.update_job(jid, lambda j: j.update(analysis={"screen": "Jeu en plein écran, facecam en haut à droite."}))
    claude = Claude(monkeypatch, relecture=OK)
    pipeline.step_review(pipeline.Job(jid))
    text = claude.of("relecture")[0]["messages"][0]["content"][-1]["text"]
    assert "[0.0 s] Phrase2." in text and "[5.0 s] Phrase3." in text and "[10.0 s] Phrase5." in text
    for gone in ("Phrase1.", "Phrase4.", "Phrase8."):
        assert gone not in text
    assert "Jeu en plein écran, facecam en haut à droite." in text
    assert "facecam (Petit visage au même coin sur 3 images sur 3.)" in text
    assert "topic_offscreen" in review.SYSTEM and "topic_offscreen" in review.KINDS


@pytest.mark.parametrize("extra, layout, changes", [
    ({}, "blur", {"layout": "blur"}),
    ({"composition": {"layers": [{"id": "l1"}]}}, "compose", {"layout": "compose"}),
    ({"ai_settings": {"facecam": FACECAM}}, "compose", {"layout": "compose", "template": "facecam_haut"}),
], ids=["cadrage-sur", "calques", "facecam"])
def test_topic_offscreen_on_a_crop_is_fixed_without_montage(pc, monkeypatch, media, extra, layout, changes):
    """topic_offscreen sur un clip « auto » : calques du clip s'il en a, sinon cadrage sûr ; nouveau rendu, seconde
    relecture, sans appel de montage ; encore mauvais → à revoir, jamais programmé."""
    from src.cm.apps.clip import montage, pipeline, store
    jid = _auto_job()
    _with_clips(jid, "c1", status="done", **extra)
    store.update_job(jid, lambda j: j["options"].update(auto_schedule={"tz": "Europe/Paris", "accounts": []}))
    monkeypatch.setattr(montage, "for_clip", lambda *a, **k: pytest.fail("montage IA appelé"))
    claude = Claude(monkeypatch, relecture=TOPIC)
    job = pipeline.Job(jid)
    pipeline.step_review(job)
    c1 = store.raw_job(jid)["clips"][0]
    assert media["renders"] == [("c1", 0.71, layout)]
    assert len(claude.of("relecture")) == 2 and claude.of("montage") == []
    assert c1["ai_review"] == {"ok": False, "problems": TOPIC["problems"], "fixed": True, "reviews": 2,
                               "changes": changes}
    assert c1["layout"] == layout
    pipeline.step_publish(job)
    assert store.raw_job(jid)["clips"][0]["auto_schedule"]["state"] == "review"


@pytest.mark.asyncio
async def test_costs_list_new_tools(pc):
    """Réglages → Dépenses IA : les outils « reglages » et « relecture » ont leur libellé et leurs appels."""
    from src.cm.apps.clip import costs
    usage = {"model": "claude-sonnet-5-5", "input_tokens": 1000, "output_tokens": 100, "cache_read": 0, "cache_write": 0,
             "usd": 0.003}
    costs.record("reglages", usage, "job1")
    costs.record("relecture", usage, "job1")
    costs.record("relecture", usage, "job1")
    async with _client() as c:
        body = (await c.get(f"{BASE}/costs")).json()
    assert body["tools"]["reglages"] and body["tools"]["relecture"]
    assert body["total"]["by_tool"]["reglages"]["calls"] == 1 and body["total"]["by_tool"]["relecture"]["calls"] == 2
    assert costs.of_job("job1")["calls"] == 3
