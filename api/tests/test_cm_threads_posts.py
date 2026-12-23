"""Sondage, texte long et fil Threads créés par POST /posts (jeton de service, comme la routine claude-cloud).

Meta est simulé (FakeMeta de test_cm_meta) : AUCUN appel réel. Vraie base jetable (`real_db`).

Couvre : GET /config → post_kinds (Threads seulement) ; refus d'Instagram et de Facebook ; sondage prêt tout de suite
puis publié à son heure avec poll_attachment, bornes des choix, PATCH qui casserait le sondage refusé ; texte long
publié avec text_attachment et sa limite ; fil publié suite après suite en réponse au post précédent et ses bornes ;
référence en double, cible ajoutée à un sondage, brouillon, relance d'un sondage ou d'un texte en échec, relance
d'une vidéo sans fichier refusée ; PATCH qui vide le texte d'une publication sans fichier refusé (Threads, Facebook
sans lien) et accepté sur une image, une vidéo ou un carrousel ; PATCH d'une cible Instagram revérifié (Reel d'essai
en photo, collaborateurs sur une story) sauf quand seule l'heure change.
"""
import json
from datetime import timedelta

import pytest
from sqlalchemy import update

from src.core.time import utcnow
from src.models.cm import CmPost, CmTarget
from src.services import cm_jobs

from helpers.cm import _ig_api, _service, cmenv  # noqa: F401  (fixture)
from helpers.cm_meta import _follow_until_done, _page, _threads_acc, metaenv  # noqa: F401  (fixture)
from helpers.cm_instagram_media import JPEG, _at, _ig, _upload, igenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user

PERMALINK = "https://www.threads.com/@ghosthands/post/X"
LONG = ("Une chronique écrite à la main, ligne après ligne, café, crème brûlée. " * 60)[:3000]


def _th(acc_id: int, **options) -> dict:
    return {"platform": "threads", "account_id": acc_id, "options": options}


def _poll(acc_id: int, choices=("Piano", "Guitare", "Voix"), **extra) -> dict:
    return {"title": "Sondage", "caption": "Quel morceau ensuite ?", "kind": "poll",
            "targets": [_th(acc_id, poll_choices=list(choices))], **extra}


async def _setup(pg_session):
    u = await _user(pg_session, "a@t.dev")         # personne du jeton de service (CM_SERVICE_USER_EMAIL)
    acc = await _threads_acc(pg_session, u)
    await pg_session.commit()
    return u, acc


async def _publish_due(pg_session, tid: int) -> CmTarget:
    await pg_session.execute(update(CmTarget).where(CmTarget.id == tid)
                             .values(scheduled_at=utcnow() - timedelta(minutes=1)))
    await pg_session.commit()
    await cm_jobs.dispatch_due(pg_session)
    return await _follow_until_done(pg_session, tid)


def _french_refusal(r, *words: str) -> None:
    assert r.status_code == 400, r.text
    detail = r.json()["detail"]
    assert isinstance(detail, str) and all(w in detail for w in words), detail


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_service_config_announces_threads_natures(pg_session, cmenv):
    await _setup(pg_session)
    async with Client(pg_session) as c:
        kinds = (await _service(c.http).get("/api/cm/config")).json()["post_kinds"]
    assert kinds["poll"] == ["threads", "linkedin"] and kinds["long_text"] == ["threads"] and kinds["thread"] == ["threads"]
    assert set(kinds) == {"video", "image", "text", "carousel", "story", "audio", "poll", "long_text", "thread",
                         "document"}


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("kind, options, what", [
    ("poll", {"poll_choices": ["Oui", "Non"]}, "un sondage"),
    ("long_text", {"long_text": "Chronique"}, "un texte long"),
])
@pytest.mark.parametrize("platform", ["instagram", "facebook"])
async def test_other_platforms_refused_in_french(pg_session, cmenv, metaenv, platform, kind, options, what):
    u = await _user(pg_session, "a@t.dev")
    acc = await (_ig_api if platform == "instagram" else _page)(pg_session, u)
    await pg_session.commit()
    label = {"instagram": "Instagram", "facebook": "Facebook"}[platform]
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/posts", json={
            "title": "x", "caption": "Question ?", "kind": kind,
            "targets": [{"platform": platform, "account_id": acc.id, "options": options}]})
    assert r.status_code == 400 and r.json()["detail"] == f"{label} : impossible de publier {what}."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_poll_ready_then_published_with_poll_attachment(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/posts", json=_poll(acc.id))
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) == {"post_id", "ready", "post"} and out["ready"] is True
    assert out["post"]["kind"] == "poll" and out["post"]["id"] == out["post_id"]
    target = out["post"]["targets"][0]
    assert target["status"] == "SCHEDULED"

    t = await _publish_due(pg_session, target["id"])

    assert t.status == "PUBLISHED", t.error_message
    assert t.external_id == "m-c1" and t.url == PERMALINK
    sent = metaenv.containers["c1"]
    assert sent["media_type"] == "TEXT" and sent["text"] == "Quel morceau ensuite ?"
    assert json.loads(sent["poll_attachment"]) == {"option_a": "Piano", "option_b": "Guitare", "option_c": "Voix"}
    assert "text_attachment" not in sent and "link_attachment" not in sent


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("choices, words", [
    (["Oui"], ("Threads : ", "de 2 à 4 choix")),
    (["a", "b", "c", "d", "e"], ("Threads : ", "de 2 à 4 choix")),
    (["Oui", "x" * 26], ("Threads : ", "25 octets")),
    (["Oui", "L\u2019homme au petit chapeau"], ("Threads : ", "25 octets")),
])
async def test_poll_bad_choices_refused_in_french(pg_session, cmenv, metaenv, choices, words):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/posts", json=_poll(acc.id, choices))
    _french_refusal(r, *words)
    assert not metaenv.calls


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_patch_breaking_the_poll_refused_and_target_unchanged(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        h = _service(c.http)
        tid = (await h.post("/api/cm/posts", json=_poll(acc.id))).json()["post"]["targets"][0]["id"]
        r = await h.patch(f"/api/cm/targets/{tid}", json={"options": {"poll_choices": ["Oui"]}})
        _french_refusal(r, "Threads : ", "de 2 à 4 choix")
        r = await h.patch(f"/api/cm/targets/{tid}",
                          json={"options": {"poll_choices": ["Oui", "L\u2019homme au petit chapeau"]}})
        _french_refusal(r, "Threads : ", "25 octets")
        pg_session.expire_all()
        t = await pg_session.get(CmTarget, tid)
        assert t.options["poll_choices"] == ["Piano", "Guitare", "Voix"] and t.status == "SCHEDULED"
        ok = await h.patch(f"/api/cm/targets/{tid}", json={"options": {"poll_choices": ["Oui", "Non"]}})
        assert ok.status_code == 200, ok.text
    pg_session.expire_all()
    t = await pg_session.get(CmTarget, tid)
    assert t.options["poll_choices"] == ["Oui", "Non"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_long_text_published_with_text_attachment(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/posts", json={
            "title": "Chronique", "caption": "Ma chronique de la semaine", "kind": "long_text",
            "targets": [_th(acc.id, long_text=LONG)]})
    assert r.status_code == 200, r.text
    assert r.json()["ready"] is True and "part_size" not in r.json()
    assert r.json()["post"]["kind"] == "long_text"

    t = await _publish_due(pg_session, r.json()["post"]["targets"][0]["id"])

    assert t.status == "PUBLISHED", t.error_message
    sent = metaenv.containers["c1"]
    assert sent["media_type"] == "TEXT" and sent["text"] == "Ma chronique de la semaine"
    assert json.loads(sent["text_attachment"]) == {"plaintext": LONG.strip()}
    assert "poll_attachment" not in sent and "link_attachment" not in sent


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_long_text_over_the_limit_refused(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/posts", json={
            "title": "Chronique", "caption": "Résumé", "kind": "long_text",
            "targets": [_th(acc.id, long_text="a" * 10_001)]})
    _french_refusal(r, "Threads : ", "10000")
    assert not metaenv.calls


def _thread(acc_id: int, suites: list[str]) -> dict:
    return {"title": "Fil", "caption": "1/4 Comment ce morceau est né", "kind": "thread",
            "targets": [_th(acc_id, thread=suites)]}


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["instagram", "facebook"])
async def test_thread_on_other_platforms_refused(pg_session, cmenv, metaenv, platform):
    u = await _user(pg_session, "a@t.dev")
    acc = await (_ig_api if platform == "instagram" else _page)(pg_session, u)
    await pg_session.commit()
    label = {"instagram": "Instagram", "facebook": "Facebook"}[platform]
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/posts", json={
            "title": "x", "caption": "Premier post", "kind": "thread",
            "targets": [{"platform": platform, "account_id": acc.id, "options": {"thread": ["Suite"]}}]})
    assert r.status_code == 400 and r.json()["detail"] == f"{label} : impossible de publier un fil."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_thread_published_as_chained_replies(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    suites = ["2/4 La mélodie au piano", "3/4 La voix enregistrée au café", "4/4 Sortie vendredi"]
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/posts", json=_thread(acc.id, suites))
    assert r.status_code == 200, r.text
    assert r.json()["ready"] is True and r.json()["post"]["kind"] == "thread"
    target = r.json()["post"]["targets"][0]
    assert target["status"] == "SCHEDULED"

    t = await _publish_due(pg_session, target["id"])

    assert t.status == "PUBLISHED", t.error_message
    assert t.external_id == "m-c1" and t.url == PERMALINK
    first = metaenv.containers["c1"]
    assert first["media_type"] == "TEXT" and first["text"] == "1/4 Comment ce morceau est né"
    assert "reply_to_id" not in first
    for i, text in enumerate(suites, start=2):
        sent = metaenv.containers[f"c{i}"]
        assert sent["text"] == text and sent["reply_to_id"] == f"m-c{i - 1}" and sent["published"]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("count", [0, 11])
async def test_thread_suite_count_refused(pg_session, cmenv, metaenv, count):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/posts", json=_thread(acc.id, [f"Suite {i}" for i in range(count)]))
    _french_refusal(r, "Threads : ", "de 1 à 10 suites")
    assert not metaenv.calls


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_same_ref_twice_is_a_duplicate(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        h = _service(c.http)
        first = await h.post("/api/cm/posts", json=_poll(acc.id, ref="kiwi/sondage-1"))
        assert first.status_code == 200, first.text
        dup = await h.post("/api/cm/posts", json=_poll(acc.id, ref="kiwi/sondage-1"))
    assert dup.status_code == 409
    assert dup.json()["detail"]["code"] == "duplicate_ref" and dup.json()["detail"]["post_id"] == first.json()["post_id"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_target_added_to_a_poll(pg_session, cmenv, metaenv):
    u, acc = await _setup(pg_session)
    page = await _page(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _service(c.http)
        out = (await h.post("/api/cm/posts", json=_poll(acc.id))).json()
        pid, tid = out["post_id"], out["post"]["targets"][0]["id"]
        assert (await h.post(f"/api/cm/targets/{tid}/cancel")).status_code == 200
        r = await h.post(f"/api/cm/posts/{pid}/targets",
                         json={"targets": [_th(acc.id, poll_choices=["Piano", "Voix"])]})
        assert r.status_code == 200, r.text
        added = r.json()["added"]
        assert len(added) == 1 and added[0]["status"] == "SCHEDULED"
        fb = await h.post(f"/api/cm/posts/{pid}/targets",
                          json={"targets": [{"platform": "facebook", "account_id": page.id}]})
    assert fb.status_code == 400 and fb.json()["detail"] == "Facebook : impossible de publier un sondage."


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_poll_draft_keeps_its_target_draft(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        r = await _service(c.http).post("/api/cm/posts", json=_poll(acc.id, draft=True))
    assert r.status_code == 200, r.text
    assert r.json()["post"]["targets"][0]["status"] == "DRAFT"
    assert not cmenv


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_poll_can_be_retried(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        h = _service(c.http)
        tid = (await h.post("/api/cm/posts", json=_poll(acc.id))).json()["post"]["targets"][0]["id"]
        await pg_session.execute(update(CmTarget).where(CmTarget.id == tid)
                                 .values(status="FAILED", error_message="Threads : erreur passagère."))
        await pg_session.commit()
        r = await h.post(f"/api/cm/targets/{tid}/retry")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "SCHEDULED"
    assert cmenv.count(tid) == 2                  # lancée à la création, puis à la relance


async def _failed_text(pg_session, h, acc_id: int) -> tuple[int, int]:
    out = (await h.post("/api/cm/posts", json={"title": "Texte", "caption": "Bonjour Threads", "kind": "text",
                                               "targets": [_th(acc_id)]})).json()
    tid = out["post"]["targets"][0]["id"]
    await pg_session.execute(update(CmTarget).where(CmTarget.id == tid)
                             .values(status="FAILED", error_message="Threads : erreur passagère."))
    await pg_session.commit()
    return out["post_id"], tid


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_text_can_be_retried(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        h = _service(c.http)
        _, tid = await _failed_text(pg_session, h, acc.id)
        r = await h.post(f"/api/cm/targets/{tid}/retry")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "SCHEDULED"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_video_without_file_cannot_be_retried(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        h = _service(c.http)
        pid, tid = await _failed_text(pg_session, h, acc.id)
        await pg_session.execute(update(CmPost).where(CmPost.id == pid).values(
            kind="video", media_path=None, asset_id=None, archive=None, items=None))
        await pg_session.commit()
        r = await h.post(f"/api/cm/targets/{tid}/retry")
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "La vidéo n'est plus disponible : recréez la publication."
    pg_session.expire_all()
    assert (await pg_session.get(CmTarget, tid)).status == "FAILED"


async def _text_target(h, platform: str, acc_id: int, options: dict) -> int:
    r = await h.post("/api/cm/posts", json={"title": "Annonce", "kind": "text",
                                            "targets": [{"platform": platform, "account_id": acc_id,
                                                         "options": options}]})
    assert r.status_code == 200, r.text
    return r.json()["post"]["targets"][0]["id"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_patch_emptying_a_threads_text_refused(pg_session, cmenv, metaenv):
    _, acc = await _setup(pg_session)
    async with Client(pg_session) as c:
        h = _service(c.http)
        tid = await _text_target(h, "threads", acc.id, {"text": "Concert samedi"})
        r = await h.patch(f"/api/cm/targets/{tid}", json={"options": {"text": ""}})
        assert r.status_code == 400 and r.json()["detail"] == "Threads : écrivez le texte de la publication."
        pg_session.expire_all()
        assert (await pg_session.get(CmTarget, tid)).options["text"] == "Concert samedi"
        ok = await h.patch(f"/api/cm/targets/{tid}", json={"options": {"text": "Concert dimanche"}})
        assert ok.status_code == 200, ok.text
    pg_session.expire_all()
    assert (await pg_session.get(CmTarget, tid)).options["text"] == "Concert dimanche"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_patch_emptying_a_facebook_text_refused_unless_a_link(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    page = await _page(pg_session, u)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _service(c.http)
        tid = await _text_target(h, "facebook", page.id, {"description": "Concert samedi"})
        r = await h.patch(f"/api/cm/targets/{tid}", json={"options": {"description": "", "link": None}})
        assert r.status_code == 400 and r.json()["detail"] == "Facebook : écrivez un texte ou donnez un lien."
        pg_session.expire_all()
        assert (await pg_session.get(CmTarget, tid)).options["description"] == "Concert samedi"
        ok = await h.patch(f"/api/cm/targets/{tid}",
                           json={"options": {"description": "", "link": "https://chapote.fr"}})
        assert ok.status_code == 200, ok.text
    pg_session.expire_all()
    options = (await pg_session.get(CmTarget, tid)).options
    assert options["description"] == "" and options["link"] == "https://chapote.fr"


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("platform, options, emptied", [
    ("threads", {"text": "Légende"}, {"text": ""}),
    ("facebook", {"description": "Légende"}, {"description": "", "link": None}),
])
@pytest.mark.parametrize("kind", ["image", "video", "carousel"])
async def test_patch_emptying_the_text_of_a_post_with_a_file_accepted(pg_session, cmenv, metaenv, platform, options,
                                                                     emptied, kind):
    u, acc = await _setup(pg_session)
    acc_id = acc.id
    if platform == "facebook":
        acc_id = (await _page(pg_session, u)).id
        await pg_session.commit()
    async with Client(pg_session) as c:
        h = _service(c.http)
        tid = await _text_target(h, platform, acc_id, options)
        pid = (await pg_session.get(CmTarget, tid)).post_id
        await pg_session.execute(update(CmPost).where(CmPost.id == pid).values(kind=kind))
        await pg_session.commit()
        r = await h.patch(f"/api/cm/targets/{tid}", json={"options": emptied})
    assert r.status_code == 200, r.text


async def _ig_target(h, acc_id: int, kind: str) -> int:
    _, r = await _upload(h, {"title": "Photo", "kind": kind, "targets": [{**_ig(acc_id), "scheduled_at": _at()[1]}]},
                         JPEG)
    assert r.status_code == 200, r.text
    return r.json()["targets"][0]["id"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_patch_rechecks_the_kind_rules(pg_session, cmenv, igenv):
    u = await _user(pg_session, "a@t.dev")
    acc_id = (await _ig_api(pg_session, u)).id
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = _service(c.http)
        image = await _ig_target(h, acc_id, "image")
        pg_session.expire_all()
        before = dict((await pg_session.get(CmTarget, image)).options)
        r = await h.patch(f"/api/cm/targets/{image}", json={"options": {"trial": "auto"}})
        assert r.status_code == 400 and r.json()["detail"] == "Instagram : seul un Reel peut être un Reel d'essai."
        r = await h.patch(f"/api/cm/targets/{image}", json={"options": {"trial": True}})
        assert r.status_code == 400, r.text
        pg_session.expire_all()
        assert (await pg_session.get(CmTarget, image)).options == before

        story = await _ig_target(h, acc_id, "story")
        r = await h.patch(f"/api/cm/targets/{story}", json={"options": {"collaborators": ["chapote"]}})
        assert r.status_code == 400 and r.json()["detail"] == "Instagram : pas de collaborateurs sur une story."
        pg_session.expire_all()
        assert not (await pg_session.get(CmTarget, story)).options.get("collaborators")

        # Cible déjà en base hors règle : changer seulement l'heure ne la revérifie pas.
        await pg_session.execute(update(CmTarget).where(CmTarget.id == image).values(options={**before, "trial": "auto"}))
        await pg_session.commit()
        when = _at()[0] + timedelta(hours=1)
        at = when.isoformat() + "Z"
        r = await h.patch(f"/api/cm/targets/{image}", json={"scheduled_at": at})
    assert r.status_code == 200, r.text
    pg_session.expire_all()
    t = await pg_session.get(CmTarget, image)
    assert t.scheduled_at == when and t.options["trial"] == "auto"
