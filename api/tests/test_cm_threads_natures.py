"""Natures propres à Threads : sondage (poll), texte long (long_text) et fil (thread).

Sans base : contrôles du sondage (nombre, longueur et contenu des choix, texte), du texte long (longueur, texte,
lien) et du fil (nombre, longueur, contenu et liens des suites, premier post), options refusées sur une autre nature,
schéma des options, refus des autres plateformes, registre des natures, sondage, texte long et fil annoncés pour
Threads seulement, brique « Publier » sans ces natures, conteneurs envoyés à Meta simulé. Vraie base (`real_db`, Meta
simulé par FakeMeta) : envoi à son heure jusqu'à « publié », fil publié suite après suite ou arrêté en cours de route,
reprise d'un fil (coupure après une publication, post publié sans identifiant, suites toutes publiées, attente dépassée, profil déconnecté), deux
suivis concurrents du même fil, nouvel essai et relance refusée, nature invalide en échec sans conteneur, et
GET /config.
"""
import json
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.time import utcnow
from src.models.cm import POST_READY, T_SCHEDULED, CmPost, CmTarget, ThreadsAccount
from src.models.user import User
from src.routers.cm import _post_kinds
from src.services import cm_bricks, cm_jobs
from src.cm import platforms
from src.services.bricks import _platform_made
from src.services import cm_service as cm
from src.services import threads_service as th
from src.services.crypto import encrypt_secret

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.cm_meta import TH_USER, _follow_until_done, _threads_acc, metaenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _user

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
    (["Piano", "x" * 26], "trop long (25 octets maximum : é, à comptent 2, ’ 3"),
    (["Piano", "  "], "choix du sondage est vide"),
])
def test_poll_choices_refused_in_french(choices, words):
    options = {"text": "Question ?"} | ({"poll_choices": choices} if choices is not None else {})
    msg = _refusal("poll", **options)
    assert msg and msg.startswith("Threads : ") and words in msg


def test_poll_choice_length_counts_emoji_like_threads():
    assert _refusal("poll", text="Question ?", poll_choices=["a" * 25, "b"]) is None
    assert "trop long" in _refusal("poll", text="Question ?", poll_choices=["a" * 23 + "\U0001F3B9", "b"])


@pytest.mark.parametrize("choice, refused", [
    ("L\u2019homme au petit chapeau", True),
    ("L'homme au petit chapeau", False),
    ("a" * 25, False),
    ("é" * 13, True),
])
def test_poll_choice_length_counts_utf8_bytes_like_threads(choice, refused):
    msg = _refusal("poll", text="Question ?", poll_choices=[choice, "b"])
    assert (msg is not None and "25 octets maximum" in msg) if refused else msg is None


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
    assert "25 octets UTF-8" in schema["properties"]["poll_choices"]["items"]["title"]
    assert "25 UTF-8 bytes" in schema["properties"]["poll_choices"]["items"]["title_en"]
    assert "link" not in schema["properties"] and "alt_text" not in schema["properties"]
    for kind in ("text", "image", "video", "carousel"):
        assert "poll_choices" not in TH.options_schema(kind)["properties"]


@pytest.mark.parametrize("platform", ["instagram", "facebook"])
def test_poll_on_another_platform_refused(platform):
    msg = cm.check_kind(platform, "poll")
    assert msg == f"{platforms.get(platform).label} : impossible de publier un sondage."
    assert cm.check_kind("threads", "poll") is None


def test_poll_announced_for_threads_and_linkedin():
    assert platforms.kind_platforms()["poll"] == ("threads", "linkedin")
    assert set(_post_kinds()) == {"video", "image", "text", "carousel", "story", "audio", "poll", "long_text",
                                  "thread", "document"}
    assert _post_kinds()["poll"] == ["threads", "linkedin"]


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
async def test_threads_poll_choice_over_25_bytes_fails_before_meta(pg_session, cmenv, metaenv):
    u = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, u)
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Sondage", kind="poll", video_size=0, status=POST_READY)
    pg_session.add(post)
    await pg_session.flush()
    # Options posées directement en base : seul le contrôle avant l'envoi peut encore les refuser.
    target = CmTarget(post_id=post.id, platform="threads", account_id=acc.id, status=T_SCHEDULED,
                      scheduled_at=utcnow() - timedelta(minutes=1),
                      options={"text": "Qui est-ce ?", "poll_choices": ["Oui", "L\u2019homme au petit chapeau"]})
    pg_session.add(target)
    await pg_session.commit()
    tid = target.id

    await cm_jobs.dispatch_due(pg_session)
    pg_session.expire_all()
    t = await pg_session.get(CmTarget, tid)

    assert t.status == "FAILED" and t.fail_reason == "poll_invalid"
    assert t.error_message.startswith("Threads : choix du sondage trop long (25 octets maximum")
    assert not metaenv.containers
    assert not [r for r in metaenv.calls if r.method == "POST" and r.url.path.endswith("/threads")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_config_announces_poll_and_its_choices_max(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        cfg = (await c.as_(u).get("/api/cm/config")).json()
    assert cfg["post_kinds"]["poll"] == ["threads", "linkedin"]
    assert cfg["threads_poll_choices_max"] == 4


# --------------------------------------------------------------------------
# Texte long
# --------------------------------------------------------------------------

LONG = "Une chronique écrite à la main, ligne après ligne. " * 60


def test_long_text_constant():
    assert th.LONG_TEXT_MAX == 10_000


def test_long_text_is_accepted_and_stripped():
    o = TH.normalize_options(ACC, {"text": "Ma chronique", "long_text": "  " + LONG[:3000] + "  "}, "Titre", "")
    assert o["long_text"] == LONG[:3000].strip()
    assert TH.kind_refused(ACC, "long_text", o) is None


@pytest.mark.parametrize("options, words", [
    ({"text": "Résumé", "long_text": "a" * 10_001}, "texte long trop long (10000 caractères maximum"),
    ({"text": "Résumé", "long_text": "   "}, "écrivez le texte long"),
    ({"text": "Résumé"}, "écrivez le texte long"),
    ({"text": "", "long_text": "Chronique"}, "écrivez le texte affiché au-dessus du texte long"),
    ({"text": "Résumé", "long_text": "Chronique", "link": "https://chapote.fr"}, "pas de lien"),
    ({"text": "Résumé", "long_text": "Chronique", "alt_text": "Pochette"}, "pas de texte alternatif"),
    ({"text": "Résumé", "long_text": "Chronique", "poll_choices": ["Oui", "Non"]},
     "les choix de sondage ne vont que sur un sondage"),
])
def test_long_text_refused_in_french(options, words):
    msg = _refusal("long_text", **options)
    assert msg and msg.startswith("Threads : ") and words in msg


def test_long_text_length_counts_emoji_like_threads():
    assert _refusal("long_text", text="Résumé", long_text="a" * 10_000) is None
    assert "trop long" in _refusal("long_text", text="Résumé", long_text="a" * 9_998 + "\U0001F3B9")


def test_long_text_on_another_kind_refused():
    for kind in ("text", "poll"):
        options = {"text": "Bonjour", "long_text": "Chronique"}
        if kind == "poll":
            options["poll_choices"] = ["Oui", "Non"]
        assert _refusal(kind, **options) == "Threads : le texte long ne va que sur une publication « texte long »."


def test_long_text_on_media_kinds_refused():
    for kind in ("image", "video", "carousel"):
        assert TH.kind_refused(ACC, kind, {"text": "Bonjour", "long_text": "Chronique"}) == \
            "Threads : le texte long ne va que sur une publication « texte long »."


def test_long_text_links_count_with_text_links():
    text = "Voir https://a.fr https://b.fr"
    five = "https://c.fr https://d.fr https://e.fr"
    o = TH.normalize_options(ACC, {"text": text, "long_text": five}, "Titre", "")
    assert TH.kind_refused(ACC, "long_text", o) is None
    with pytest.raises(HTTPException) as e:
        TH.normalize_options(ACC, {"text": text, "long_text": five + " https://f.fr"}, "Titre", "")
    assert e.value.status_code == 400
    assert e.value.detail == "Threads : 5 liens au plus par publication."


def test_long_text_must_be_a_text():
    with pytest.raises(HTTPException) as e:
        TH.normalize_options(ACC, {"text": "Résumé", "long_text": ["Chronique"]}, "Titre", "")
    assert e.value.status_code == 400


def test_options_without_long_text_keep_their_shape():
    assert "long_text" not in TH.normalize_options(ACC, {"text": "Bonjour"}, "Titre", "")


def test_options_schema_requires_long_text_on_long_text_only():
    schema = TH.options_schema("long_text")
    assert schema["required"] == ["long_text"]
    assert schema["properties"]["long_text"] == {"type": "string", "title": "Texte long", "title_en": "Long text",
                                                 "maxLength": th.LONG_TEXT_MAX}
    assert "link" not in schema["properties"] and "alt_text" not in schema["properties"]
    assert "poll_choices" not in schema["properties"]
    for kind in ("text", "image", "video", "carousel", "poll"):
        assert "long_text" not in TH.options_schema(kind)["properties"]


@pytest.mark.parametrize("platform", ["instagram", "facebook"])
def test_long_text_on_another_platform_refused(platform):
    assert cm.check_kind(platform, "long_text") == \
        f"{platforms.get(platform).label} : impossible de publier un texte long."
    assert cm.check_kind("threads", "long_text") is None


def test_long_text_announced_for_threads_only():
    assert platforms.kind_platforms()["long_text"] == ("threads",)
    assert _post_kinds()["long_text"] == ["threads"]


def test_publish_brick_has_no_long_text():
    brick = next(b for b in cm_bricks.catalog() if b.key == "content.post.publish")
    props = brick.params["properties"]
    assert "long_text" not in props["kind"]["enum"]
    assert "long_text" not in props["platform"]["x-kinds"]["threads"]
    assert not any(name.endswith("long_text") for name in props)
    with pytest.raises(ValueError):
        _platform_made.options_from_params("threads", {"kind": "long_text", "threads_text": "Résumé",
                                                       "threads_long_text": "Chronique"})


@pytest.mark.asyncio
async def test_create_container_sends_long_text_with_accents(metaenv):
    body = ("Été, café, crème brûlée. " * 200)[:3000]
    cid = await th.create_container("THlong", TH_USER, media_type="TEXT", text="Ma chronique", text_attachment=body)
    sent = metaenv.containers[cid]
    assert sent["media_type"] == "TEXT" and sent["text"] == "Ma chronique"
    assert json.loads(sent["text_attachment"]) == {"plaintext": body}
    assert "crème brûlée" in sent["text_attachment"]
    assert "poll_attachment" not in sent and "link_attachment" not in sent


@pytest.mark.asyncio
@pytest.mark.parametrize("media_type, body, poll", [
    ("IMAGE", "Chronique", None),
    ("TEXT", "", None),
    ("TEXT", "a" * 10_001, None),
    ("TEXT", "Chronique", ["Oui", "Non"]),
])
async def test_create_container_refuses_bad_long_text(metaenv, media_type, body, poll):
    with pytest.raises(ValueError):
        await th.create_container("THlong", TH_USER, media_type=media_type, text="Résumé",
                                  image_url="https://chapote.fr/i.jpg" if media_type == "IMAGE" else None,
                                  text_attachment=body, poll_attachment=poll)
    assert not metaenv.calls


async def _scheduled_long_text(pg_session, options: dict, *, normalize: bool) -> int:
    u = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, u)
    if normalize:
        options = TH.normalize_options(acc, options, "Chronique", "")
        assert TH.kind_refused(acc, "long_text", options) is None
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Chronique", kind="long_text", video_size=0,
                  status=POST_READY)
    pg_session.add(post)
    await pg_session.flush()
    target = CmTarget(post_id=post.id, platform="threads", account_id=acc.id, status=T_SCHEDULED,
                      scheduled_at=utcnow() - timedelta(minutes=1), options=options)
    pg_session.add(target)
    await pg_session.commit()
    return target.id


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_long_text_published_with_text_attachment(pg_session, cmenv, metaenv):
    tid = await _scheduled_long_text(pg_session, {"text": "Ma chronique", "long_text": LONG[:3000]}, normalize=True)

    await cm_jobs.dispatch_due(pg_session)
    t = await _follow_until_done(pg_session, tid)

    assert t.status == "PUBLISHED", t.error_message
    assert t.external_id == "m-c1" and t.url == "https://www.threads.com/@ghosthands/post/X"
    sent = metaenv.containers["c1"]
    assert sent["media_type"] == "TEXT" and sent["text"] == "Ma chronique"
    assert json.loads(sent["text_attachment"]) == {"plaintext": LONG[:3000].strip()}
    assert "poll_attachment" not in sent and "link_attachment" not in sent


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("options, words", [
    ({"text": "Résumé"}, "écrivez le texte long"),
    ({"text": "Résumé", "long_text": "a" * 10_001}, "texte long trop long"),
    ({"text": "", "long_text": "Chronique"}, "écrivez le texte affiché au-dessus du texte long"),
])
async def test_threads_long_text_invalid_fails_without_container(pg_session, cmenv, metaenv, options, words):
    tid = await _scheduled_long_text(pg_session, options, normalize=False)

    await cm_jobs.dispatch_due(pg_session)
    pg_session.expire_all()
    t = await pg_session.get(CmTarget, tid)

    assert t.status == "FAILED"
    assert t.error_message.startswith("Threads : ") and words in t.error_message
    assert not metaenv.containers
    assert not [r for r in metaenv.calls if r.method == "POST" and r.url.path.endswith("/threads")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_config_announces_long_text_and_its_max(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        cfg = (await c.as_(u).get("/api/cm/config")).json()
    assert cfg["post_kinds"]["long_text"] == ["threads"]
    assert cfg["threads_long_text_max"] == 10000


# --------------------------------------------------------------------------
# Fil
# --------------------------------------------------------------------------

def test_thread_constant():
    assert th.THREAD_MAX == 10


def test_thread_is_accepted_and_stripped():
    o = TH.normalize_options(ACC, {"text": "Premier post", "thread": ["  Deuxième ", "Troisième"]}, "Titre", "")
    assert o["thread"] == ["Deuxième", "Troisième"]
    assert TH.kind_refused(ACC, "thread", o) is None
    assert TH.kind_refused(ACC, "thread", {**o, "thread": ["Suite"] * 10}) is None


@pytest.mark.parametrize("options, words", [
    ({"text": "Premier post", "thread": []}, "un fil compte de 1 à 10 suites"),
    ({"text": "Premier post"}, "un fil compte de 1 à 10 suites"),
    ({"text": "Premier post", "thread": ["Suite"] * 11}, "un fil compte de 1 à 10 suites"),
    ({"text": "Premier post", "thread": ["Suite", "a" * 501]}, "suite du fil trop longue (500 caractères maximum"),
    ({"text": "Premier post", "thread": ["Suite", "   "]}, "une suite du fil est vide"),
    ({"text": "", "thread": ["Suite"]}, "écrivez le premier post du fil"),
    ({"text": "Premier post", "thread": ["Suite"], "link": "https://chapote.fr"}, "pas de lien joint à un fil"),
    ({"text": "Premier post", "thread": ["Suite"], "alt_text": "Pochette"}, "pas de texte alternatif sur un fil"),
    ({"text": "Premier post", "thread": ["Suite"], "poll_choices": ["Oui", "Non"]},
     "les choix de sondage ne vont que sur un sondage"),
    ({"text": "Premier post", "thread": ["Suite"], "long_text": "Chronique"},
     "le texte long ne va que sur une publication « texte long »"),
])
def test_thread_refused_in_french(options, words):
    msg = _refusal("thread", **options)
    assert msg and msg.startswith("Threads : ") and words in msg


def test_thread_suite_length_counts_emoji_like_threads():
    assert _refusal("thread", text="Premier post", thread=["a" * 500]) is None
    assert "trop longue" in _refusal("thread", text="Premier post", thread=["a" * 498 + "\U0001F3B9"])


def test_thread_links_counted_per_suite():
    five = " ".join(f"https://{c}.fr" for c in "abcde")
    o = TH.normalize_options(ACC, {"text": five, "thread": [five, five]}, "Titre", "")
    assert TH.kind_refused(ACC, "thread", o) is None
    with pytest.raises(HTTPException) as e:
        TH.normalize_options(ACC, {"text": "Premier post", "thread": ["Suite", five + " https://f.fr"]}, "Titre", "")
    assert e.value.status_code == 400
    assert e.value.detail == "Threads : 5 liens au plus dans chaque suite du fil."
    assert TH.kind_refused(ACC, "thread", {"text": "Premier post", "thread": [five + " https://f.fr"]}) == \
        "Threads : 5 liens au plus dans chaque suite du fil."


def test_thread_must_be_a_list_of_texts():
    for bad in ("Deuxième", ["Deuxième", 3]):
        with pytest.raises(HTTPException) as e:
            TH.normalize_options(ACC, {"text": "Premier post", "thread": bad}, "Titre", "")
        assert e.value.status_code == 400


def test_thread_on_another_kind_refused():
    for kind in ("text", "image", "video", "carousel", "long_text"):
        options = {"text": "Bonjour", "thread": ["Suite"]} | ({"long_text": "Chronique"} if kind == "long_text" else {})
        assert TH.kind_refused(ACC, kind, options) == "Threads : les suites ne vont que sur un fil."


def test_options_without_thread_keep_their_shape():
    assert "thread" not in TH.normalize_options(ACC, {"text": "Bonjour"}, "Titre", "")


def test_options_schema_requires_thread_on_thread_only():
    schema = TH.options_schema("thread")
    assert schema["required"] == ["thread"]
    assert schema["properties"]["thread"] == {"type": "array", "title": "Suites du fil", "title_en": "Thread replies",
                                              "items": {"type": "string", "maxLength": th.TEXT_MAX}}
    assert "link" not in schema["properties"] and "alt_text" not in schema["properties"]
    assert "poll_choices" not in schema["properties"] and "long_text" not in schema["properties"]
    for kind in ("text", "image", "video", "carousel", "poll", "long_text"):
        assert "thread" not in TH.options_schema(kind)["properties"]


@pytest.mark.parametrize("platform", ["instagram", "facebook"])
def test_thread_on_another_platform_refused(platform):
    assert cm.check_kind(platform, "thread") == f"{platforms.get(platform).label} : impossible de publier un fil."
    assert cm.check_kind("threads", "thread") is None


def test_thread_announced_for_threads_only():
    assert platforms.kind_platforms()["thread"] == ("threads",)
    assert _post_kinds()["thread"] == ["threads"]


def test_publish_brick_has_no_thread():
    brick = next(b for b in cm_bricks.catalog() if b.key == "content.post.publish")
    props = brick.params["properties"]
    assert "thread" not in props["kind"]["enum"]
    assert "thread" not in props["platform"]["x-kinds"]["threads"]
    assert not any(name.endswith("_thread") for name in props)
    with pytest.raises(ValueError):
        _platform_made.options_from_params("threads", {"kind": "thread", "threads_text": "Premier post",
                                                       "threads_thread": ["Suite"]})


SUITES = ["Deuxième post", "Troisième post", "Quatrième post"]


async def _scheduled_thread(pg_session, options: dict, *, normalize: bool = True) -> int:
    u = await _user(pg_session, "a@t.dev")
    acc = await _threads_acc(pg_session, u)
    if normalize:
        options = TH.normalize_options(acc, options, "Fil", "")
        assert TH.kind_refused(acc, "thread", options) is None
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Fil", kind="thread", video_size=0, status=POST_READY)
    pg_session.add(post)
    await pg_session.flush()
    target = CmTarget(post_id=post.id, platform="threads", account_id=acc.id, status=T_SCHEDULED,
                      scheduled_at=utcnow() - timedelta(minutes=1), options=options)
    pg_session.add(target)
    await pg_session.commit()
    return target.id


def _creations(metaenv) -> list[dict]:
    return [{k: v[0] for k, v in parse_qs(r.content.decode()).items()} for r in metaenv.calls
            if r.method == "POST" and r.url.path.endswith(f"/{TH_USER}/threads")]


def _published(metaenv) -> list[str]:
    return [parse_qs(r.content.decode())["creation_id"][0] for r in metaenv.calls
            if r.method == "POST" and r.url.path.endswith("/threads_publish")]


async def _tick(pg_session, tid: int) -> CmTarget:
    await cm_jobs.follow_pending(pg_session)
    pg_session.expire_all()
    return await pg_session.get(CmTarget, tid)


def _refuse_replies(monkeypatch, metaenv, *, status: int, times: int = 99) -> None:
    """Création des suites (POST /threads avec reply_to_id) refusée `times` fois par Meta simulé."""
    real = metaenv._threads
    left = [times]

    def threads(req, path, form, q):
        if req.method == "POST" and path.endswith("/threads") and "reply_to_id" in form and left[0] > 0:
            left[0] -= 1
            return httpx.Response(status, json={"error": {"message": "Refus simulé", "type": "OAuthException",
                                                          "code": 100 if status < 500 else 2}})
        return real(req, path, form, q)

    monkeypatch.setattr(metaenv, "_threads", threads)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_thread_published_suite_after_suite(pg_session, cmenv, metaenv):
    tid = await _scheduled_thread(pg_session, {"text": "Premier post", "thread": SUITES})

    await cm_jobs.dispatch_due(pg_session)
    pg_session.expire_all()
    t = await pg_session.get(CmTarget, tid)
    assert t.status == "PUBLISHING" and t.ig_container_id == "c1"
    assert _creations(metaenv) == [{"media_type": "TEXT", "text": "Premier post"}]

    t = await _tick(pg_session, tid)
    assert t.status == "PUBLISHING"
    assert t.external_id == "m-c1" and t.url == "https://www.threads.com/@ghosthands/post/X"
    assert t.options["thread_published"] == ["m-c1"] and t.ig_container_id == "c2"

    for n in (2, 3):
        t = await _tick(pg_session, tid)
        assert t.status == "PUBLISHING", t.error_message
        assert t.options["thread_published"] == [f"m-c{i}" for i in range(1, n + 1)]

    t = await _tick(pg_session, tid)
    assert t.status == "PUBLISHED", t.error_message
    assert t.external_id == "m-c1" and t.url == "https://www.threads.com/@ghosthands/post/X"
    assert t.notice is None
    assert _published(metaenv) == ["c1", "c2", "c3", "c4"]
    replies = _creations(metaenv)[1:]
    assert [(r["text"], r["reply_to_id"]) for r in replies] == [
        ("Deuxième post", "m-c1"), ("Troisième post", "m-c2"), ("Quatrième post", "m-c3")]
    assert all(r["media_type"] == "TEXT" for r in replies)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_thread_waits_after_transient_error(pg_session, cmenv, metaenv, monkeypatch):
    tid = await _scheduled_thread(pg_session, {"text": "Premier post", "thread": SUITES[:1]})
    _refuse_replies(monkeypatch, metaenv, status=500, times=1)

    await cm_jobs.dispatch_due(pg_session)
    t = await _tick(pg_session, tid)
    assert t.status == "PUBLISHING" and t.ig_container_id is None
    assert t.options["thread_published"] == ["m-c1"]

    t = await _follow_until_done(pg_session, tid)
    assert t.status == "PUBLISHED" and t.notice is None
    assert _published(metaenv) == ["c1", "c2"]
    assert [r.get("reply_to_id") for r in _creations(metaenv)] == [None, "m-c1", "m-c1"]


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["creation_refused", "container_error"])
async def test_threads_thread_incomplete_is_published_with_notice(pg_session, cmenv, metaenv, monkeypatch, failure):
    tid = await _scheduled_thread(pg_session, {"text": "Premier post", "thread": SUITES[:2]})
    if failure == "creation_refused":
        _refuse_replies(monkeypatch, metaenv, status=400)
    else:
        metaenv.status_seq["c2"] = ["ERROR"]

    await cm_jobs.dispatch_due(pg_session)
    t = await _follow_until_done(pg_session, tid)
    for _ in range(3):
        t = await _tick(pg_session, tid)

    assert t.status == "PUBLISHED", t.error_message
    assert t.fail_reason is None and t.error_message is None
    assert "fil incomplet (1 sur 3)" in t.notice and t.notice.startswith("Threads : ")
    assert t.external_id == "m-c1" and t.url == "https://www.threads.com/@ghosthands/post/X"
    assert _published(metaenv) == ["c1"]
    assert len([r for r in _creations(metaenv) if "reply_to_id" not in r]) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_thread_first_post_refused_fails(pg_session, cmenv, metaenv):
    tid = await _scheduled_thread(pg_session, {"text": "Premier post", "thread": SUITES})
    metaenv.status_seq["c1"] = ["ERROR"]

    await cm_jobs.dispatch_due(pg_session)
    t = await _follow_until_done(pg_session, tid)

    assert t.status == "FAILED" and t.fail_reason == "container_error"
    assert not _published(metaenv)
    assert len(_creations(metaenv)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("options, words", [
    ({"text": "Premier post"}, "un fil compte de 1 à 10 suites"),
    ({"text": "Premier post", "thread": ["Suite"] * 11}, "un fil compte de 1 à 10 suites"),
    ({"text": "Premier post", "thread": ["Suite", ""]}, "une suite du fil est vide"),
    ({"text": "", "thread": ["Suite"]}, "écrivez le premier post du fil"),
])
async def test_threads_thread_invalid_fails_without_container(pg_session, cmenv, metaenv, options, words):
    tid = await _scheduled_thread(pg_session, options, normalize=False)

    await cm_jobs.dispatch_due(pg_session)
    pg_session.expire_all()
    t = await pg_session.get(CmTarget, tid)

    assert t.status == "FAILED"
    assert t.error_message.startswith("Threads : ") and words in t.error_message
    assert not metaenv.containers and not _creations(metaenv)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_config_announces_thread_and_its_max(pg_session, cmenv):
    u = await _user(pg_session, "a@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        cfg = (await c.as_(u).get("/api/cm/config")).json()
    assert cfg["post_kinds"]["thread"] == ["threads"]
    assert cfg["threads_thread_max"] == 10


async def _thread_in_progress(pg_session, metaenv, done: list, container: str | None, *,
                              age: timedelta | None = None, **acc_changes) -> int:
    """Fil déjà en cours : posts `done` en ligne, conteneur `container` en attente chez Meta simulé."""
    tid = await _scheduled_thread(pg_session, {"text": "Premier post", "thread": SUITES})
    t = await pg_session.get(CmTarget, tid)
    t.options = {**t.options, **({"thread_published": done} if done else {})}
    t.status, t.ig_container_id, t.external_id = "PUBLISHING", container, done[0] if done else None
    acc = await pg_session.get(ThreadsAccount, t.account_id)
    for k, v in acc_changes.items():
        setattr(acc, k, v)
    await pg_session.commit()
    if age is not None:
        await pg_session.execute(update(CmTarget).where(CmTarget.id == tid).values(updated_at=utcnow() - age))
        await pg_session.commit()
    if container:
        metaenv.containers[container] = {"media_type": "TEXT"}
    return tid


def _crash_after_publish(monkeypatch, metaenv, container: str) -> None:
    """Publication de `container` faite chez Meta simulé, puis coupure avant que Chapote ne l'enregistre."""
    real = th.publish

    async def publish(token, user_id, creation_id):
        res = await real(token, user_id, creation_id)
        if creation_id == container:
            metaenv.status_seq[creation_id] = ["PUBLISHED"]
            raise RuntimeError("coupure simulée")
        return res

    monkeypatch.setattr(th, "publish", publish)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("done, notice", [
    ([], "fil incomplet (1 sur 4)"),
    (["m-a"], "fil incomplet (2 sur 4)"),
    (["m-a", "m-b", "m-c"], None),
])
async def test_threads_thread_published_without_id_stops_there(pg_session, cmenv, metaenv, monkeypatch, done,
                                                               notice):
    tid = await _thread_in_progress(pg_session, metaenv, done, "x9")
    _crash_after_publish(monkeypatch, metaenv, "x9")

    t = await _tick(pg_session, tid)
    assert t.status == "PUBLISHING" and t.ig_container_id == "x9"
    assert (t.options.get("thread_published") or []) == done
    t = await _tick(pg_session, tid)

    assert t.status == "PUBLISHED" and t.fail_reason is None
    if notice:
        assert notice in t.notice and "identifiant du dernier post" in t.notice and t.ig_container_id is None
    else:
        assert t.notice is None
    assert _published(metaenv) == ["x9"] and not _creations(metaenv)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("crashed, notice", [("c1", "fil incomplet (1 sur 3)"), ("c2", "fil incomplet (2 sur 3)")])
async def test_threads_thread_crash_after_publish_never_republishes(pg_session, cmenv, metaenv, monkeypatch,
                                                                    crashed, notice):
    tid = await _scheduled_thread(pg_session, {"text": "Premier post", "thread": SUITES[:2]})
    _crash_after_publish(monkeypatch, metaenv, crashed)

    await cm_jobs.dispatch_due(pg_session)
    for _ in range(4):
        t = await _tick(pg_session, tid)
        if t.ig_container_id == crashed and crashed in _published(metaenv):
            break
    assert t.status == "PUBLISHING" and t.ig_container_id == crashed
    creations = len(_creations(metaenv))
    await pg_session.execute(update(CmTarget).where(CmTarget.id == tid).values(
        updated_at=utcnow() - max(cm_jobs.CONTAINER_TIMEOUT, cm_jobs.DISPATCHING_TIMEOUT) - timedelta(minutes=1)))
    await pg_session.commit()
    for _ in range(3):
        t = await _tick(pg_session, tid)

    assert t.status == "PUBLISHED" and t.fail_reason is None and t.error_message is None
    assert notice in t.notice and t.ig_container_id is None
    assert _published(metaenv).count(crashed) == 1 and _published(metaenv)[-1] == crashed
    assert len(_creations(metaenv)) == creations


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_thread_all_suites_done_published_without_meta(pg_session, cmenv, metaenv):
    tid = await _thread_in_progress(pg_session, metaenv, ["m-a", "m-b", "m-c", "m-d"], None)

    t = await _tick(pg_session, tid)

    assert t.status == "PUBLISHED" and t.notice is None
    assert not metaenv.calls


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_thread_transient_errors_past_timeout_publish_with_notice(pg_session, cmenv, metaenv,
                                                                                 monkeypatch):
    tid = await _thread_in_progress(pg_session, metaenv, ["m-a"], None)
    _refuse_replies(monkeypatch, metaenv, status=500)

    t = await _tick(pg_session, tid)
    assert t.status == "PUBLISHING" and t.ig_container_id is None
    await pg_session.execute(update(CmTarget).where(CmTarget.id == tid)
                             .values(updated_at=utcnow() - cm_jobs.CONTAINER_TIMEOUT - timedelta(minutes=1)))
    await pg_session.commit()
    calls = len(metaenv.calls)
    t = await _tick(pg_session, tid)

    assert t.status == "PUBLISHED" and t.fail_reason is None and t.error_message is None
    assert "fil incomplet (1 sur 4)" in t.notice and "dans l'heure" in t.notice
    assert len(metaenv.calls) == calls and not _published(metaenv)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["revoked", "expired", "invalid_token"])
async def test_threads_thread_disconnected_after_first_post_publishes_with_notice(pg_session, cmenv, metaenv,
                                                                                    failure):
    changes = {"revoked": {"revoked_at": utcnow()},
               "expired": {"access_token_expires_at": utcnow() - timedelta(minutes=1)},
               "invalid_token": {"access_token_enc": encrypt_secret("bad")}}[failure]
    tid = await _thread_in_progress(pg_session, metaenv, ["m-a"], "x2", **changes)

    t = await _tick(pg_session, tid)

    assert t.status == "PUBLISHED" and t.fail_reason is None and t.error_message is None
    assert "fil incomplet (1 sur 4)" in t.notice and t.ig_container_id is None
    assert not _published(metaenv) and not _creations(metaenv)
    acc = await pg_session.get(ThreadsAccount, t.account_id)
    await pg_session.refresh(acc)
    if failure != "revoked":
        assert acc.needs_reconnect


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("stale_sees", ["FINISHED", "PUBLISHED"])
async def test_threads_thread_concurrent_follows_publish_each_suite_once(pg_engine, pg_session, cmenv, metaenv,
                                                                         stale_sees):
    tid = await _thread_in_progress(pg_session, metaenv, ["m-a"], "x2")
    metaenv.status_seq["x2"] = ["FINISHED", stale_sees]
    Session = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as other:
        stale = await other.get(CmTarget, tid)

        await cm_jobs.follow_target(pg_session, await pg_session.get(CmTarget, tid))
        await cm_jobs.follow_target(other, stale)

    pg_session.expire_all()
    t = await pg_session.get(CmTarget, tid)
    assert t.status == "PUBLISHING" and t.notice is None
    assert t.options["thread_published"] == ["m-a", "m-x2"] and t.ig_container_id == "c1"
    assert _published(metaenv) == ["x2"]
    assert [r["reply_to_id"] for r in _creations(metaenv)] == ["m-x2"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_thread_stale_follow_does_not_attach_a_duplicate_suite(pg_engine, pg_session, cmenv, metaenv,
                                                                             monkeypatch):
    tid = await _thread_in_progress(pg_session, metaenv, ["m-a"], None)
    Session = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as other:
        stale = await other.get(CmTarget, tid)

        t = await _tick(pg_session, tid)
        assert t.ig_container_id == "c1"
        _refuse_replies(monkeypatch, metaenv, status=500, times=1)
        t = await _tick(pg_session, tid)
        assert t.options["thread_published"] == ["m-a", "m-c1"] and t.ig_container_id is None
        await cm_jobs.follow_target(other, stale)

    pg_session.expire_all()
    t = await pg_session.get(CmTarget, tid)
    assert t.ig_container_id is None
    assert metaenv.containers["c2"]["reply_to_id"] == "m-a"
    t = await _follow_until_done(pg_session, tid)
    assert t.status == "PUBLISHED" and t.notice is None
    assert _published(metaenv) == ["c1", "c3", "c4"]
    assert t.options["thread_published"] == ["m-a", "m-c1", "m-c3", "m-c4"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_thread_suites_keep_reply_control(pg_session, cmenv, metaenv):
    tid = await _scheduled_thread(pg_session, {"text": "Premier post", "thread": SUITES[:1],
                                               "reply_control": "mentioned_only"})

    await cm_jobs.dispatch_due(pg_session)
    t = await _follow_until_done(pg_session, tid)

    assert t.status == "PUBLISHED", t.error_message
    assert [r.get("reply_control") for r in _creations(metaenv)] == ["mentioned_only", "mentioned_only"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_thread_new_attempt_before_first_post_starts_clean(pg_session, cmenv, metaenv):
    tid = await _scheduled_thread(pg_session, {"text": "Premier post", "thread": SUITES[:1]})
    t = await pg_session.get(CmTarget, tid)
    t.options = {**t.options, "thread_published": ["m-old"]}
    await pg_session.commit()

    await cm_jobs.dispatch_due(pg_session)
    pg_session.expire_all()
    t = await pg_session.get(CmTarget, tid)
    assert "thread_published" not in t.options and t.ig_container_id == "c1"
    t = await _follow_until_done(pg_session, tid)

    assert t.status == "PUBLISHED" and t.notice is None
    assert t.options["thread_published"] == ["m-c1", "m-c2"] and t.external_id == "m-c1"
    assert [r.get("reply_to_id") for r in _creations(metaenv)] == [None, "m-c1"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_threads_thread_incomplete_cannot_be_retried(pg_session, cmenv, metaenv):
    tid = await _thread_in_progress(pg_session, metaenv, ["m-a"], "x2", revoked_at=utcnow())
    t = await _tick(pg_session, tid)
    assert t.status == "PUBLISHED" and "fil incomplet" in t.notice
    post = await pg_session.get(CmPost, t.post_id)
    owner = await pg_session.get(User, post.owner_user_id)

    async with Client(pg_session) as c:
        r = await c.as_(owner).post(f"/api/cm/targets/{tid}/retry", json={})

    assert r.status_code == 409 and r.json()["detail"] == "Seule une publication en échec peut être relancée."
    pg_session.expire_all()
    assert (await pg_session.get(CmTarget, tid)).status == "PUBLISHED"
