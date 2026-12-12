"""Capacités de réponse par mot-clé déclarées par les adaptateurs du registre (src/services/platforms).

Déclencheurs et canaux déduits des méthodes redéfinies, réponse à un message privé reçu (fenêtre contrôlée avant tout
appel à la plateforme), débits déclarés. Clients Instagram et Facebook simulés : aucun appel réel. Le test de
GET /config utilise la vraie base jetable (`real_db`).
"""
from __future__ import annotations

from datetime import timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.core.config import settings
from src.core.time import utcnow
from src.services import facebook_service as fb
from src.services import ig_live, platforms
from src.services import instagram_service as ig
from src.services.platforms import base

from test_cm import cmenv  # noqa: F401  (fixture)
from test_tiktok import Client, _user

EXPECTED_TRIGGERS = {
    "instagram": ("comment", "dm"),
    "facebook": ("comment", "dm"),
    "youtube": ("comment",),
    "threads": ("comment",),
    "tiktok": (),
    "podcast": (),
    "linkedin": (),
}


def test_expected_triggers_cover_registry():
    assert set(EXPECTED_TRIGGERS) == set(platforms.NAMES)


@pytest.mark.parametrize("name", list(EXPECTED_TRIGGERS))
def test_triggers_by_platform(name):
    assert platforms.get(name).keyword_triggers == EXPECTED_TRIGGERS[name]


def test_no_hand_set_keyword_flag():
    assert not any(hasattr(a, "supports_keywords") for a in platforms.ALL)


def test_reply_channels_by_platform():
    meta = {"comment": ("private_reply", "reply"), "dm": ("dm",)}
    assert platforms.get("instagram").keyword_replies == meta
    assert platforms.get("facebook").keyword_replies == meta
    assert platforms.get("youtube").keyword_replies == {"comment": ("reply",)}
    assert platforms.get("threads").keyword_replies == {"comment": ("reply",)}
    assert platforms.get("tiktok").keyword_replies == {}


def test_reply_windows():
    for name in ("instagram", "facebook"):
        a = platforms.get(name)
        assert a.dm_reply_window == timedelta(hours=24)
        assert a.private_reply_window == timedelta(days=7)
    for name in ("youtube", "threads", "tiktok", "podcast", "linkedin"):
        a = platforms.get(name)
        assert a.dm_reply_window is None and a.private_reply_window is None


def test_meta_windows_match_inbox():
    from src.services import cm_inbox
    assert base.META_DM_WINDOW == cm_inbox.DM_WINDOW
    assert base.META_PRIVATE_REPLY_WINDOW == timedelta(days=cm_inbox.PRIVATE_REPLY_DAYS)


# --------------------------------------------------------------------------
# Débits déclarés
# --------------------------------------------------------------------------

def test_sends_per_tick():
    assert platforms.get("instagram").keyword_sends_per_tick == 30
    for a in platforms.ALL:
        if a.name != "instagram":
            assert a.keyword_sends_per_tick is None, a.name


def test_daily_max_youtube_reads_setting(monkeypatch):
    yt = platforms.get("youtube")
    assert settings.YOUTUBE_KEYWORD_DAILY_REPLIES == 50
    assert yt.keyword_daily_max() == 50
    monkeypatch.setattr(settings, "YOUTUBE_KEYWORD_DAILY_REPLIES", 7)
    assert yt.keyword_daily_max() == 7


def test_daily_max_none_elsewhere():
    for a in platforms.ALL:
        if a.name != "youtube":
            assert a.keyword_daily_max() is None, a.name


# --------------------------------------------------------------------------
# Adaptateur factice : seules les méthodes redéfinies comptent
# --------------------------------------------------------------------------

class _Minimal(base.PlatformAdapter):
    name = "fakekw"
    label = "Fakekw"

    def account_name(self, acc): return None
    def slug_handle(self, acc): return ""
    def avatar(self, acc): return None
    def stats_available(self, acc): return False
    def can_publish(self, acc): return False
    def view_extras(self, acc): return {}
    def normalize_options(self, acc, options, post_title, post_caption): return {}
    def check_video(self, acc, mime, duration, size): return None
    async def dispatch(self, db, t, post): return None
    async def follow(self, db, t, post, now): return None
    async def sync_stats(self, db, acc, full=False): return None
    async def valid_token(self, db, acc): return "x"
    def inbox_capabilities(self, acc): return {}


class _ReplyOnly(_Minimal):
    inbox_rank = 9

    async def reply_comment(self, db, acc, c, text): return None


class _NoInbox(_Minimal):
    async def reply_comment(self, db, acc, c, text): return None


class _PrivateOnly(_Minimal):
    inbox_rank = 9

    async def private_reply(self, db, acc, c, text): return None


class _DmNoPush(_ReplyOnly):
    dm_reply_window = timedelta(hours=1)

    async def dm_reply(self, db, acc, sender_id, text, received_at): return "m"


class _DmPush(_DmNoPush):
    pushes_dm = True


def test_fake_with_inbox_and_reply_only():
    a = _ReplyOnly()
    assert a.supports_comment_reply and not a.supports_dm_reply
    assert a.keyword_triggers == ("comment",)
    assert a.keyword_replies == {"comment": ("reply",)}
    assert a.keyword_daily_max() is None and a.keyword_sends_per_tick is None


def test_fake_without_inbox_has_no_trigger():
    a = _NoInbox()
    assert a.supports_comment_reply
    assert a.keyword_triggers == ()
    assert _Minimal().keyword_triggers == ()


def test_fake_private_reply_only():
    a = _PrivateOnly()
    assert not a.supports_comment_reply
    assert a.keyword_triggers == ("comment",)
    assert a.keyword_replies == {"comment": ("private_reply",)}


def test_fake_dm_needs_push():
    assert _DmNoPush().supports_dm_reply
    assert _DmNoPush().keyword_triggers == ("comment",)
    assert _DmPush().keyword_triggers == ("comment", "dm")
    assert _DmPush().keyword_replies == {"comment": ("reply",), "dm": ("dm",)}


def test_dm_window_open():
    a = _DmPush()
    now = utcnow()
    assert a.dm_window_open(now - timedelta(minutes=59), now)
    assert not a.dm_window_open(now - timedelta(hours=1), now)
    assert not a.dm_window_open(None, now)
    assert a.dm_window_open((now - timedelta(minutes=5)).replace(tzinfo=timezone.utc), now)
    assert not _ReplyOnly().dm_window_open(now, now)


# --------------------------------------------------------------------------
# Réponse à un message privé reçu : Instagram et Facebook (clients simulés)
# --------------------------------------------------------------------------

@pytest.fixture
def calls(monkeypatch):
    log: list[tuple] = []

    async def ig_token(db, acc):
        log.append(("ig.valid_token", acc.id))
        return "jeton-ig"

    async def ig_send(token, me, recipient, text):
        log.append(("ig.send_message", token, me, recipient, text))
        return "mid-ig"

    async def fb_token(db, acc):
        log.append(("fb.valid_token", acc.id))
        return "jeton-fb"

    async def fb_send(token, page_id, recipient, text):
        log.append(("fb.send_message", token, page_id, recipient, text))
        return "mid-fb"

    async def mark(ids):
        log.append(("mark", list(ids)))

    monkeypatch.setattr(ig, "valid_token", ig_token)
    monkeypatch.setattr(ig, "send_message", ig_send)
    monkeypatch.setattr(fb, "valid_token", fb_token)
    monkeypatch.setattr(fb, "send_message", fb_send)
    monkeypatch.setattr(ig_live, "mark", mark)
    return log


def _ig_acc():
    return SimpleNamespace(id=1, ig_user_id="17841", ig_app_user_id="9001", mode="api")


def _fb_acc():
    return SimpleNamespace(id=2, page_id="5550")


@pytest.mark.asyncio
async def test_instagram_dm_reply_in_window(calls):
    mid = await platforms.get("instagram").dm_reply(None, _ig_acc(), "4242", "  Voici le lien  ",
                                                    utcnow() - timedelta(hours=23))
    assert mid == "mid-ig"
    assert ("ig.send_message", "jeton-ig", "17841", "4242", "Voici le lien") in calls
    assert ("mark", ["17841", "9001"]) in calls


@pytest.mark.asyncio
async def test_facebook_dm_reply_in_window(calls):
    mid = await platforms.get("facebook").dm_reply(None, _fb_acc(), "4242", " Voici le lien ",
                                                   utcnow() - timedelta(minutes=3))
    assert mid == "mid-fb"
    assert calls == [("fb.valid_token", 2), ("fb.send_message", "jeton-fb", "5550", "4242", "Voici le lien"),
                     ("mark", ["5550"])]


@pytest.mark.asyncio
@pytest.mark.parametrize("name,acc", [("instagram", _ig_acc), ("facebook", _fb_acc)])
@pytest.mark.parametrize("received_at", [lambda: utcnow() - timedelta(hours=24, seconds=1), lambda: None])
async def test_dm_reply_out_of_window_calls_nothing(calls, name, acc, received_at):
    with pytest.raises(HTTPException) as e:
        await platforms.get(name).dm_reply(None, acc(), "4242", "Voici le lien", received_at())
    assert e.value.status_code == 409
    assert e.value.detail["code"] == "dm_window_closed"
    assert calls == []


# --------------------------------------------------------------------------
# GET /config : plafond quotidien annoncé au site et à l'app
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_config_announces_youtube_keyword_daily_replies(pg_session, cmenv, monkeypatch):
    monkeypatch.setattr(settings, "YOUTUBE_KEYWORD_DAILY_REPLIES", 12)
    u = await _user(pg_session, "kw@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        cfg = (await c.as_(u).get("/api/cm/config")).json()
    assert cfg["youtube_keyword_daily_replies"] == 12
    keys = list(cfg)
    assert keys.index("youtube_keyword_daily_replies") == keys.index("youtube_daily_posts") + 1
