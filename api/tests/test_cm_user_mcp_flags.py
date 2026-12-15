"""Porte des outils d'étiquettes du MCP utilisateur (cm_user_mcp_community) : `flags` fermée par les réglages mcp de
la personne qui appelle (exception ou réglage global) → outils refusés et journalisés, les autres outils et l'app
continuent ; son état app ne compte pas (la porte app est celle du propriétaire du tiroir), ni les réglages mcp du
propriétaire. Fixtures et aides de test_cm_user_mcp_community.py.

Vraie base jetable (real_db)."""
import pytest
from sqlalchemy import select

from src.models.cm import CmComment, CmCommentFlag
from src.models.emails import McpAuditLog
from src.cm.core import features as cm_features
from src.cm.apps.community.flags import service as cm_flags
from src.services import cm_user_mcp_community as community

from helpers.cm_user_mcp_community import _token, as_app, env, http, ok, sent, tool, twins, view, world  # noqa: F401

FLAG_TOOLS = ("community_set_flags", "community_remove_flag", "community_confirm_flag", "community_flags_batch")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flags_closed_to_the_caller_on_mcp_refuse_flag_tools(world, env, sent):
    w, toto = world, world["toto"]
    cid, other = await twins(env, w, "porte")
    await cm_features.set_user(env, toto.id, "flags", False, channel=cm_features.MCP)
    async with http() as c:
        at = await _token(env, toto)
        calls = {"community_set_flags": {"comment_id": cid, "flags": [{"key": "fan_club"}]},
                 "community_remove_flag": {"comment_id": cid, "key": "fan_club"},
                 "community_confirm_flag": {"comment_id": cid, "key": "fan_club"},
                 "community_flags_batch": {"items": [{"comment_id": cid, "flags": [{"key": "fan_club"}]}]}}
        assert set(calls) == set(FLAG_TOOLS)
        for name, args in calls.items():
            done, text = await tool(c, at, name, **args)
            assert not done and text.endswith(community.FLAGS_OFF_MCP), name
        assert (await ok(c, at, "community_reply", comment_id=cid, text="Merci"))["status"] == "replied"
        app_out = await as_app(c, toto, "POST", f"/api/cm/inbox/comments/{other}/flags",
                               json={"flags": [{"key": "fan_club"}]})
        assert [f["key"] for f in app_out["flags"]] == ["fan_club"]
    assert (await env.execute(select(CmCommentFlag).where(CmCommentFlag.comment_id == cid))).first() is None
    rows = (await env.execute(select(McpAuditLog.tool, McpAuditLog.status, McpAuditLog.error_code)
                              .where(McpAuditLog.app == "cm", McpAuditLog.tool.in_(FLAG_TOOLS)))).all()
    assert sorted(rows) == sorted((n, "denied", "feature_off") for n in FLAG_TOOLS)


async def _all_flag_tools(c, at: str, env, w) -> None:
    """Les quatre outils d'étiquettes réussissent sur des commentaires du tiroir de titi."""
    cid, ai = await twins(env, w, "outils")
    await cm_flags.set_flags(env, await env.get(CmComment, ai), [{"key": "fan_club", "confidence": 0.8}],
                             source="ai", client="routine", user_id=None)
    await env.commit()
    assert [f["key"] for f in (await ok(c, at, "community_set_flags", comment_id=cid,
                                        flags=[{"key": "fan_club"}]))["flags"]] == ["fan_club"]
    assert (await ok(c, at, "community_remove_flag", comment_id=cid, key="fan_club"))["flags"] == []
    assert view(await ok(c, at, "community_confirm_flag", comment_id=ai, key="fan_club"))["flags"] \
        == [("fan_club", "ai", True)]
    out = await ok(c, at, "community_flags_batch", items=[{"comment_id": cid, "flags": [{"key": "fan_club"}]}])
    assert [(r["comment_id"], r["ok"]) for r in out["results"]] == [(cid, True)]


async def _all_flag_tools_refused(c, at: str, cid: int) -> None:
    calls = {"community_set_flags": {"comment_id": cid, "flags": [{"key": "fan_club"}]},
             "community_remove_flag": {"comment_id": cid, "key": "fan_club"},
             "community_confirm_flag": {"comment_id": cid, "key": "fan_club"},
             "community_flags_batch": {"items": [{"comment_id": cid, "flags": [{"key": "fan_club"}]}]}}
    assert set(calls) == set(FLAG_TOOLS)
    for name, args in calls.items():
        done, text = await tool(c, at, name, **args)
        assert not done and text.endswith(community.FLAGS_OFF_MCP), name


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_guest_flags_closed_in_app_still_uses_the_owner_gate(world, env):
    """toto : étiquettes fermées dans l'app, aucun réglage mcp ; chez titi (ouvertes), les outils d'étiquettes
    passent."""
    w, toto = world, world["toto"]
    await cm_features.set_user(env, toto.id, "flags", False)
    assert not await cm_features.has(env, toto, "flags", channel=cm_features.APP)
    async with http() as c:
        await _all_flag_tools(c, await _token(env, toto), env, w)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flags_closed_by_the_global_mcp_setting_refuse_flag_tools(world, env, sent):
    w, toto = world, world["toto"]
    cid, = await twins(env, w, "global", n=1)
    await cm_features.set_default(env, "flags", False, None, channel=cm_features.MCP)
    async with http() as c:
        await _all_flag_tools_refused(c, await _token(env, toto), cid)
    assert (await env.execute(select(CmCommentFlag).where(CmCommentFlag.comment_id == cid))).first() is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_owner_mcp_settings_do_not_close_the_guest(world, env):
    """titi : étiquettes fermées pour ses propres assistants IA, ouvertes dans l'app ; toto chez titi garde les
    siennes."""
    w, toto = world, world["toto"]
    cid, = await twins(env, w, "chez", n=1)
    await cm_features.set_user(env, w["titi"].id, "flags", False, channel=cm_features.MCP)
    assert await cm_features.has(env, w["titi"], "flags", channel=cm_features.APP)
    async with http() as c:
        at = await _token(env, toto)
        out = await ok(c, at, "community_set_flags", comment_id=cid, flags=[{"key": "fan_club"}])
        assert [f["key"] for f in out["flags"]] == ["fan_club"]
        listed = await ok(c, at, "community_list_flags", account=w["account"])
        assert "fan_club" in {f["key"] for f in listed["flags"]}
