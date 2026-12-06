"""Briques de Community tirées du registre des plateformes (services/bricks/community.py) : paramètres des actions
sur un commentaire, toutes exécutables, message privé encore sans `run`, et source de choix `community.flags`."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from chain_helpers import block, make_user
from src.services import cm_bricks, cm_chain, cm_flags, cm_tenant, platforms
from src.services.cm_bricks_check import check

cm_bricks.discover()

SENDING = ("community.comment.reply", "community.comment.private_reply", "community.comment.hide",
           "community.comment.unhide")
WRITING = ("community.comment.flag", "community.comment.unflag", "community.comment.mark")
COMMENT_KEYS = SENDING + WRITING


def _bricks() -> dict[str, cm_bricks.Brick]:
    return {b.key: b for b in cm_bricks.catalog() if b.key in COMMENT_KEYS}


def _only_on(key: str) -> list[str]:
    return _bricks()[key].params["properties"]["platforms"]["items"]["enum"]


def test_comment_actions_are_registered_and_valid():
    bricks = _bricks()
    assert set(bricks) == set(COMMENT_KEYS)
    for key, brick in bricks.items():
        assert check(brick) == [], key
        assert brick.needs == ("comment",), key
        assert "platform" not in brick.params["properties"], key


def test_comment_actions_run_dm_send_stays_unusable():
    bricks = _bricks()
    for key in COMMENT_KEYS:
        assert bricks[key].run is not None and bricks[key].dry_run is not None, key
        assert cm_bricks.usable(bricks[key]), key
    dm = next(b for b in cm_bricks.catalog() if b.key == "community.dm.send")
    assert dm.run is None and not cm_bricks.usable(dm)


def test_only_on_lists_platforms_offering_the_action():
    inbox = [a.name for a in platforms.ALL if a.has_inbox]
    assert set(inbox) == {"instagram", "youtube", "threads", "facebook"}
    for key in ("community.comment.reply", "community.comment.hide", "community.comment.unhide"):
        assert _only_on(key) == inbox, key
    assert sorted(_only_on("community.comment.private_reply")) == ["facebook", "instagram"]
    for key in SENDING:
        param = _bricks()[key].params
        assert "platforms" not in param.get("required", []), key
        assert "tiktok" not in _only_on(key), key
        labels = param["properties"]["platforms"]["items"]["x-labels"]
        assert labels == [platforms.get(n).label for n in _only_on(key)], key


def test_sending_actions_text_and_outputs():
    bricks = _bricks()
    for key in ("community.comment.reply", "community.comment.private_reply"):
        assert bricks[key].params["required"] == ["text"], key
        assert bricks[key].params["properties"]["text"]["maxLength"] == 2200, key
    for key in SENDING:
        assert bricks[key].outputs == {"comment.id": "comment", "queued": "bool"}, key
    assert "text" not in bricks["community.comment.hide"].params["properties"]


def test_flag_and_mark_params():
    bricks = _bricks()
    flag, unflag, mark = (bricks[k] for k in WRITING)
    assert flag.feature == "flags" and unflag.feature == "flags" and mark.feature is None
    assert flag.params["required"] == ["flags"] and unflag.params["required"] == ["flags"]
    assert flag.params["properties"]["flags"]["x-source"] == "community.flags"
    assert unflag.params["properties"]["flags"]["x-source"] == "community.flags"
    assert flag.params["properties"]["value"]["maxLength"] == 200
    status = mark.params["properties"]["status"]
    assert status["enum"] == ["ignored", "contacted"] and status["x-labels"] == ["Lu", "Contacté"]
    for brick in (flag, unflag, mark):
        assert brick.effect == "write" and brick.outputs == {"comment.id": "comment"}, brick.key


def test_dm_send_keeps_its_platform():
    dm = next(b for b in cm_bricks.catalog() if b.key == "community.dm.send")
    assert dm.params["properties"]["platform"]["enum"] == [a.name for a in platforms.ALL if a.supports_dm]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_rule_with_dm_send_is_refused_as_unavailable(pg_session):
    u = await make_user(pg_session, "community@example.test")
    tenant = await cm_tenant.tenant(pg_session, u, None)
    definition = {"trigger": block("content.target.published"),
                  "steps": [block("community.dm.send", platform="instagram", text="Merci")]}
    with pytest.raises(HTTPException) as e:
        await cm_chain.create_rule(pg_session, u, tenant, title="r", definition=definition)
    assert e.value.status_code == 422
    assert e.value.detail["code"] == "brick_unavailable" and e.value.detail["path"] == "steps.1"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flags_source_gives_system_flags(pg_session):
    u = await make_user(pg_session, "flags@example.test")
    tenant = await cm_tenant.tenant(pg_session, u, None)
    choices = await cm_bricks.choices_for("community.flags", pg_session, tenant)
    assert [c["value"] for c in choices] == [f["key"] for f in cm_flags.SYSTEM_FLAGS]
    assert choices[0] == {"value": "remerciement", "label": "Remerciement"}


@pytest.mark.asyncio
async def test_flags_source_gives_each_key_once(monkeypatch):
    """Vue combinée qui répète une clé : une seule fois, avec le premier libellé."""
    async def catalog(db, tenant):
        return [(SimpleNamespace(key="avis", label="Avis"), None), (SimpleNamespace(key="vip", label="VIP"), "t1"),
                (SimpleNamespace(key="avis", label="Avis client"), "t2")]
    monkeypatch.setattr(cm_flags, "catalog", catalog)
    choices = await cm_bricks.choices_for("community.flags", None, None)
    assert choices == [{"value": "avis", "label": "Avis"}, {"value": "vip", "label": "VIP"}]
