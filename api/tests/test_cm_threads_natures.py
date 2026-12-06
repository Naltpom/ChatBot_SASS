"""Natures propres à Threads : sondage (poll).

Sans base : contrôles du sondage (nombre, longueur et contenu des choix, texte), choix refusés sur une autre nature,
schéma des options, refus des autres plateformes, registre des natures, GET /config limité aux natures que POST /posts
accepte, brique « Publier » sans sondage, conteneur de sondage envoyé à Meta simulé. Vraie base (`real_db`, Meta
simulé par FakeMeta) : envoi d'un sondage à son heure jusqu'à « publié », sondage invalide en échec sans conteneur, et
GET /config.
"""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.core.time import utcnow
from src.models.cm import POST_READY, T_SCHEDULED, CmPost, CmTarget
from src.routers.cm import _post_kinds
from src.services import cm_bricks, cm_jobs, platforms
from src.services.bricks import _platform_made
from src.services import cm_service as cm
from src.services import threads_service as th

from test_cm import cmenv  # noqa: F401  (fixture)
from test_cm_meta import TH_USER, _follow_until_done, _threads_acc, metaenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user

TH = platforms.get("threads")
ACC = SimpleNamespace()


def _refusal(kind: str, **options) -> str | None:
    return TH.kind_refused(ACC, kind, TH.normalize_options(ACC, options, "Titre", ""))


def test_poll_constants():
    assert (th.POLL_CHOICES_MIN, th.POLL_CHOICES_MAX, th.POLL_CHOICE_MAX) == (2, 4, 25)


def test_poll_with_three_choices_is_accepted():
    o = TH.normalize_options(ACC, {"text": "Quel morceau ensuite ?", "poll_choices": ["Piano", " Guitare ", "Voix"]},
                             "Titre", "")
    assert o["poll_choices"] == ["Piano", "Guitare", "Voix"]
    assert TH.kind_refused(ACC, "poll", o) is None


@pytest.mark.parametrize("choices, words", [
    (["Piano"], "de 2 à 4 choix"),
    (["a", "b", "c", "d", "e"], "de 2 à 4 choix"),
    (None, "de 2 à 4 choix"),
    (["Piano", "x" * 26], "trop long (25 caractères maximum)"),
    (["Piano", "  "], "choix du sondage est vide"),
])
def test_poll_choices_refused_in_french(choices, words):
    options = {"text": "Question ?"} | ({"poll_choices": choices} if choices is not None else {})
    msg = _refusal("poll", **options)
    assert msg and msg.startswith("Threads : ") and words in msg


def test_poll_choice_length_counts_emoji_like_threads():
    assert _refusal("poll", text="Question ?", poll_choices=["a" * 25, "b"]) is None
    assert "trop long" in _refusal("poll", text="Question ?", poll_choices=["a" * 23 + "\U0001F3B9", "b"])


def test_poll_without_text_refused():
    assert _refusal("poll", text="", poll_choices=["Oui", "Non"]) == "Threads : écrivez la question du sondage."


def test_poll_with_link_or_alt_text_refused():
    assert "lien" in _refusal("poll", text="Q ?", poll_choices=["Oui", "Non"], link="https://chapote.fr")
    assert "texte alternatif" in _refusal("poll", text="Q ?", poll_choices=["Oui", "Non"], alt_text="Pochette")


def test_poll_choices_on_another_kind_refused():
    assert _refusal("text", text="Bonjour", poll_choices=["Oui", "Non"]) == \
        "Threads : les choix de sondage ne vont que sur un sondage."
    assert _refusal("text", text="Bonjour") is None


def test_poll_choices_must_be_a_list_of_texts():
    for bad in ("Oui, Non", ["Oui", 3]):
        with pytest.raises(HTTPException) as e:
            TH.normalize_options(ACC, {"text": "Q ?", "poll_choices": bad}, "Titre", "")
        assert e.value.status_code == 400


def test_options_without_poll_choices_keep_their_shape():
    assert "poll_choices" not in TH.normalize_options(ACC, {"text": "Bonjour"}, "Titre", "")


def test_options_schema_requires_poll_choices_on_poll_only():
    schema = TH.options_schema("poll")
    assert schema["required"] == ["poll_choices"]
    assert schema["properties"]["poll_choices"]["type"] == "array"
    assert schema["properties"]["poll_choices"]["items"]["maxLength"] == th.POLL_CHOICE_MAX
    assert "link" not in schema["properties"] and "alt_text" not in schema["properties"]
    for kind in ("text", "image", "video", "carousel"):
        assert "poll_choices" not in TH.options_schema(kind)["properties"]


@pytest.mark.parametrize("platform", ["instagram", "facebook"])
def test_poll_on_another_platform_refused(platform):
    msg = cm.check_kind(platform, "poll")
    assert msg == f"{platforms.get(platform).label} : impossible de publier un sondage."
    assert cm.check_kind("threads", "poll") is None


def test_poll_in_registry_but_not_announced():
    assert platforms.kind_platforms()["poll"] == ("threads",)
    assert set(_post_kinds()) == {"video", "image", "text", "carousel", "story", "audio"}


def test_publish_brick_has_no_poll():
    brick = next(b for b in cm_bricks.catalog() if b.key == "content.post.publish")
    props = brick.params["properties"]
    assert "poll" not in props["kind"]["enum"]
    assert "poll" not in props["platform"]["x-kinds"]["threads"]
    assert not any(name.endswith("poll_choices") for name in props)


def test_publish_brick_options_refuse_poll():
    with pytest.raises(ValueError):
        _platform_made.options_from_params("threads", {"kind": "poll", "threads_text": "Q ?",
                                                       "threads_poll_choices": ["Oui", "Non"]})


@pytest.mark.asyncio
async def test_create_container_sends_four_choices_with_accents(metaenv):
    cid = await th.create_container("THlong", TH_USER, media_type="TEXT", text="Quel style ?",
                                    poll_attachment=["Électro", "Café-concert", "Rock", "Musique à l'ancienne"])
    sent = metaenv.containers[cid]
    assert json.loads(sent["poll_attachment"]) == {"option_a": "Électro", "option_b": "Café-concert",
                                                   "option_c": "Rock", "option_d": "Musique à l'ancienne"}
    assert "Électro" in sent["poll_attachment"]
    assert "link_attachment" not in sent and "text_attachment" not in sent


@pytest.mark.asyncio
@pytest.mark.parametrize("media_type, choices", [
    ("IMAGE", ["Oui", "Non"]),
    ("TEXT", ["Oui"]),
    ("TEXT", ["a", "b", "c", "d", "e"]),
])
async def test_create_container_refuses_bad_poll(metaenv, media_type, choices):
    with pytest.raises(ValueError):
        await th.create_container("THlong", TH_USER, media_type=media_type, text="Q ?",
                                  image_url="https://chapote.fr/i.jpg" if media_type == "IMAGE" else None,
                                  poll_attachment=choices)
    assert not metaenv.calls


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_poll_published_with_poll_attachment(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, u)
    options = TH.normalize_options(acc, {"text": "Quel morceau ensuite ?", "poll_choices": ["Piano", "Guitare", "Voix"]},
                                   "Sondage", "")
    assert TH.kind_refused(acc, "poll", options) is None
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Sondage", kind="poll", video_size=0, status=POST_READY)
    pg_session.add(post)
    await pg_session.flush()
    target = CmTarget(post_id=post.id, platform="threads", account_id=acc.id, status=T_SCHEDULED,
                      scheduled_at=utcnow() - timedelta(minutes=1), options=options)
    pg_session.add(target)
    await pg_session.commit()
    tid = target.id

    await cm_jobs.dispatch_due(pg_session)
    t = await _follow_until_done(pg_session, tid)

    assert t.status == "PUBLISHED", t.error_message
    assert t.external_id == "m-c1" and t.url == "https://www.threads.com/@ghosthands/post/X"
    sent = metaenv.containers["c1"]
    assert sent["media_type"] == "TEXT" and sent["text"] == "Quel morceau ensuite ?"
    assert json.loads(sent["poll_attachment"]) == {"option_a": "Piano", "option_b": "Guitare", "option_c": "Voix"}
    assert "text_attachment" not in sent and "link_attachment" not in sent


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("extra, words", [
    ({}, "de 2 à 4 choix"),
    ({"poll_choices": ["Piano"]}, "de 2 à 4 choix"),
    ({"poll_choices": ["Piano", ""]}, "choix du sondage est vide"),
])
async def test_threads_poll_invalid_fails_without_container(pg_session, cmenv, metaenv, extra, words):
    u = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, u)
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Sondage", kind="poll", video_size=0, status=POST_READY)
    pg_session.add(post)
    await pg_session.flush()
    target = CmTarget(post_id=post.id, platform="threads", account_id=acc.id, status=T_SCHEDULED,
                      scheduled_at=utcnow() - timedelta(minutes=1), options={"text": "Question ?", **extra})
    pg_session.add(target)
    await pg_session.commit()
    tid = target.id

    await cm_jobs.dispatch_due(pg_session)
    pg_session.expire_all()
    t = await pg_session.get(CmTarget, tid)

    assert t.status == "FAILED"
    assert t.error_message.startswith("Threads : ") and words in t.error_message
    assert not metaenv.containers
    assert not [r for r in metaenv.calls if r.method == "POST" and r.url.path.endswith("/threads")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_config_hides_poll_and_announces_choices_max(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        cfg = (await c.as_(u).get("/api/cm/config")).json()
    assert "poll" not in cfg["post_kinds"]
    assert cfg["threads_poll_choices_max"] == 4
