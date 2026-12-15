"""Outils d'écriture Community du MCP utilisateur (cm_user_mcp_community) : chaque action a le même effet que la route
de l'app pour la même personne (commentaire jumeau traité par sa session), étiquettes comprises ; invité « Lecture
seule » refusé ; étiquette « never » qui bloque les réponses au canal mcp, pas dans l'app ; consentement lecture seule.
Porte des outils d'étiquettes : test_cm_user_mcp_flags.py ; autres gardes du canal mcp : test_cm_inbox_mcp_guard.py.
Plateformes simulées, aucun appel réseau.

Vraie base jetable (real_db)."""
import json

import pytest
from sqlalchemy import select

from src.models.cm import CmComment, CmCommentFlag, CmKeywordRule
from src.models.cm_notifications import CmNotification
from src.models.emails import McpAuditLog
from src.models.youtube import YouTubeAccount
from src.services import cm_user_mcp
from src.cm.apps.community.flags import service as cm_flags
from src.cm.apps.community.inbox import service as cm_inbox
from src.cm.apps.community.inbox import actions
from src.services import instagram_service as ig
from src.cm import platforms
from src.services import youtube_service as yt

from messages_helpers import FakeGraph, message
from helpers.cm_user_mcp_community import (  # noqa: F401  (fixture)
    _token,
    as_app,
    env,
    http,
    ok,
    rpc,
    sent,
    tool,
    twins,
    view,
    world,
)


ACTIONS = (("community_reply", "reply", "Merci !", "new"),
           ("community_private_reply", "private-reply", "Voici le lien", "new"),
           ("community_hide", "hide", None, "new"),
           ("community_reopen", "reopen", None, "hidden"),
           ("community_ignore", "ignore", None, "new"),
           ("community_mark_contacted", "contacted", None, "new"))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_actions_match_app(world, env, sent):
    w, toto = world, world["toto"]
    async with http() as c:
        at = await _token(env, toto)
        for name, action, text, start in ACTIONS:
            mine, theirs = await twins(env, w, action.replace("-", ""), start)
            sent.clear()
            out = await ok(c, at, name, comment_id=mine, **({"text": text} if text else {}))
            by_mcp = list(sent)
            sent.clear()
            app_out = await as_app(c, toto, "POST", f"/api/cm/comments/{theirs}/{action}",
                                   params={"org_id": w["drawer"]}, json={"text": text} if text else None)
            # Le MCP réserve l'envoi au nom de l'assistant : « Traité MCP » noté pour les actions envoyées.
            agent = cm_inbox.AGENT_OF_KIND.get(action.replace("-", "_"))
            assert out["id"] == mine and app_out["agent"] is None, action
            assert (out["agent"] or {}).get("action") == agent, action
            assert {**view(out), "agent": None} == view(app_out), action
            assert by_mcp == sent, action
        reopened = next(r for r in (await env.execute(select(CmComment).where(CmComment.external_id == "reopen-0")))
                        .scalars())
        await env.refresh(reopened)
        assert reopened.status == "new"

        mine, theirs = await twins(env, w, "lu")
        assert (await ok(c, at, "community_mark_read", comment_ids=[mine])) == {"count": 1}
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/comments/read", params={"scope": "all"},
                               json={"ids": [theirs]})
        assert app_out == {"count": 1}
        rows = (await env.execute(select(CmComment.status).where(CmComment.id.in_([mine, theirs])))).scalars().all()
        assert rows == ["ignored", "ignored"]

    logged = (await env.execute(select(McpAuditLog).where(McpAuditLog.app == "cm", McpAuditLog.tool == "community_reply")
                                )).scalars().one()
    first = (await env.execute(select(CmComment.id).where(CmComment.external_id == "reply-0"))).scalar_one()
    assert logged.status == "ok" and logged.object_ref == f"comment:{first}" and logged.user_id == toto.id


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_viewer_is_refused_with_the_app_message(world, env, sent):
    w, vivi = world, world["vivi"]
    cid, = await twins(env, w, "vue", n=1)
    async with http() as c:
        at = await _token(env, vivi)
        done, text = await tool(c, at, "community_reply", comment_id=cid, text="Coucou")
        app_err = await as_app(c, vivi, "POST", f"/api/cm/comments/{cid}/reply", expect=403,
                               params={"org_id": w["drawer"]}, json={"text": "Coucou"})
        assert not done and text.endswith(app_err["detail"]) and "Lecture seule" in text
        done, text = await tool(c, at, "community_set_flags", comment_id=cid, flags=[{"key": "fan_club"}])
        assert not done and "Lecture seule" in text
    assert sent == []
    row = await env.get(CmComment, cid)
    await env.refresh(row)
    assert row.status == "new" and row.reply_text is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_flag_tools_match_app_and_pose_as_a_person(world, env):
    w, toto = world, world["toto"]
    a, b, c_ai, d_ai, e, f = await twins(env, w, "flag", n=6)
    for cid in (c_ai, d_ai):
        await cm_flags.set_flags(env, await env.get(CmComment, cid), [{"key": "fan_club", "confidence": 0.8}],
                                 source="ai", client="routine", user_id=None)
    await env.commit()
    async with http() as c:
        at = await _token(env, toto)
        out = await ok(c, at, "community_set_flags", comment_id=a, flags=[{"key": "fan_club"}])
        app_out = await as_app(c, toto, "POST", f"/api/cm/inbox/comments/{b}/flags",
                               json={"flags": [{"key": "fan_club"}]})
        assert view(out) == view(app_out) and view(out)["flags"] == [("fan_club", "human", True)]

        out = await ok(c, at, "community_remove_flag", comment_id=a, key="fan_club")
        app_out = await as_app(c, toto, "DELETE", f"/api/cm/inbox/comments/{b}/flags/fan_club")
        assert view(out) == view(app_out) and out["flags"] == []

        out = await ok(c, at, "community_confirm_flag", comment_id=c_ai, key="fan_club")
        app_out = await as_app(c, toto, "POST", f"/api/cm/inbox/comments/{d_ai}/flags/fan_club/confirm")
        assert view(out) == view(app_out) and view(out)["flags"] == [("fan_club", "ai", True)]

        out = await ok(c, at, "community_flags_batch", items=[{"comment_id": e, "flags": [{"key": "fan_club"}]},
                                                              {"comment_id": 99_999_999}])
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/comments/flags/batch",
                               json={"items": [{"id": f, "flags": [{"key": "fan_club"}]}]})
        assert [(r["comment_id"], r["ok"], r["error"]) for r in out["results"]] == [(e, True, None),
                                                                                     (99_999_999, False, "not_found")]
        assert [(x["key"], x["source"]) for x in out["results"][0]["flags"]] \
            == [(x["key"], x["source"]) for x in app_out[0]["flags"]] == [("fan_club", "human")]
    sources = (await env.execute(select(CmCommentFlag.source).where(CmCommentFlag.comment_id == e))).scalars().all()
    assert sources == ["human"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_never_flag_blocks_the_assistant_not_the_app(world, env, sent):
    """Étiquette « never » : un assistant ne répond pas, sans moyen de passer outre ; la personne peut répondre dans
    l'app."""
    w, toto = world, world["toto"]
    mine, theirs = await twins(env, w, "jamais")
    async with http() as c:
        await as_app(c, w["titi"], "POST", "/api/cm/flags", expect=201,
                     json={"label": "Ne pas répondre", "reply_mode": "never"})
        at = await _token(env, toto)
        for cid in (mine, theirs):
            await as_app(c, toto, "POST", f"/api/cm/inbox/comments/{cid}/flags",
                         json={"flags": [{"key": "ne_pas_repondre"}]})
        for name in ("community_reply", "community_private_reply"):
            done, text = await tool(c, at, name, comment_id=mine, text="Merci")
            assert not done and text.endswith(actions.MCP_REFUSALS["reply_blocked_by_flag"]), name
        assert sent == []
        app_out = await as_app(c, toto, "POST", f"/api/cm/comments/{theirs}/reply", params={"org_id": w["drawer"]},
                               json={"text": "Merci"})
        assert app_out["reply_mode"] == "never" and app_out["status"] == "replied"
    assert sent == [("reply", "Merci")]
    row = await env.get(CmComment, mine)
    await env.refresh(row)
    assert (row.status, row.reply_text, row.private_replied_at, row.agent_action) == ("new", None, None, None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_keyword_rules_in_the_drawer_of_their_accounts(world, env):
    w, toto = world, world["toto"]
    async with http() as c:
        at = await _token(env, toto)
        rule = await ok(c, at, "community_create_keyword_rule", words=["sheet"], messages=["Voici {pseudo}"],
                        accounts=[w["account"]])
        assert rule["owner"] == "titi" and rule["mine"] is False and rule["can_edit"] is True
        app_rules = await as_app(c, toto, "GET", "/api/cm/inbox/keyword-rules", params={"org_id": w["drawer"]})
        assert [{k: v for k, v in rule.items() if k not in ("owner", "mine")}] == app_rules

        by_group = await ok(c, at, "community_create_keyword_rule", words=["merci"], messages=["Avec plaisir"],
                            groups=[w["group"].id])
        row = await env.get(CmKeywordRule, by_group["id"])
        assert row.owner_user_id == w["titi"].id and row.groups == [w["group"].id]

        updated = await ok(c, at, "community_update_keyword_rule", rule_id=rule["id"], auto=True, match="exact")
        app_rule = next(r for r in await as_app(c, toto, "GET", "/api/cm/inbox/keyword-rules",
                                                params={"org_id": w["drawer"]}) if r["id"] == rule["id"])
        assert updated["auto"] is app_rule["auto"] is True and app_rule["match"] == "exact"

        assert await ok(c, at, "community_delete_keyword_rule", rule_id=rule["id"]) == {"ok": True}
        assert [r["id"] for r in await as_app(c, toto, "GET", "/api/cm/inbox/keyword-rules",
                                              params={"org_id": w["drawer"]})] == [by_group["id"]]
        done, text = await tool(c, at, "community_delete_keyword_rule", rule_id=rule["id"])
        assert not done and "introuvable" in text

        listed = {t["name"]: t for t in (await rpc(c, at, "tools/list")).json()["result"]["tools"]}
        for name in ("community_hide", "community_delete_keyword_rule"):
            assert listed[name]["annotations"]["destructiveHint"] is True
            assert listed[name]["annotations"]["readOnlyHint"] is False
        assert listed["community_reply"]["annotations"]["destructiveHint"] is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_keyword_rule_on_a_public_reply_only_platform(world, env):
    """Compte d'une plateforme à réponse publique seule : règle sans message privé enregistrée ; déclencheur `dm`
    refusé par la route, comme dans l'app ; aucun nom de réseau dans les outils des règles."""
    toto = world["toto"]
    channel = YouTubeAccount(owner_user_id=toto.id, channel_id="UC-toto", title="Toto", scopes=yt.SCOPE_FORCE_SSL)
    env.add(channel)
    await env.commit()
    account = f"youtube:{channel.id}"
    async with http() as c:
        at = await _token(env, toto)
        rule = await ok(c, at, "community_create_keyword_rule", words=["partition"], accounts=[account],
                        public_replies=["@{pseudo} le lien est en bio"], auto=True)
        assert (rule["accounts"], rule["messages"], rule["triggers"]) == ([account], [], ["comment"])
        assert rule["owner"] == "toto" and rule["mine"] is True
        app_rules = await as_app(c, toto, "GET", "/api/cm/inbox/keyword-rules")
        assert [{k: v for k, v in rule.items() if k not in ("owner", "mine")}] == app_rules

        body = {"words": ["merci"], "public_replies": ["Merci"], "accounts": [account], "triggers": ["dm"], "auto": True}
        app_err = await as_app(c, toto, "POST", "/api/cm/inbox/keyword-rules", expect=400, json=body)
        done, text = await tool(c, at, "community_create_keyword_rule", **body)
        assert not done and text.endswith(app_err["detail"]["message"])
        done, text = await tool(c, at, "community_update_keyword_rule", rule_id=rule["id"], triggers=["comment", "dm"])
        assert not done and text.endswith(app_err["detail"]["message"])
        done, text = await tool(c, at, "community_create_keyword_rule", words=["merci"], messages=["Le lien"],
                                accounts=[account])
        assert not done and text.endswith("Écrivez la réponse publique.")
        async with cm_user_mcp.SessionFactory() as fresh:
            assert (await fresh.get(CmKeywordRule, rule["id"])).triggers == ["comment"]

        listed = {t["name"]: t for t in (await rpc(c, at, "tools/list")).json()["result"]["tools"]}
    for name in ("community_create_keyword_rule", "community_update_keyword_rule", "community_list_keyword_rules"):
        text = json.dumps({k: listed[name][k] for k in ("description", "inputSchema")}, ensure_ascii=False).lower()
        assert not [p for p in platforms.NAMES if p in text], name
    codes = (await env.execute(select(McpAuditLog.error_code).where(
        McpAuditLog.tool.in_(["community_create_keyword_rule", "community_update_keyword_rule"]),
        McpAuditLog.status != "ok").order_by(McpAuditLog.id))).scalars().all()
    assert codes == ["unsupported_trigger", "unsupported_trigger", "public_missing"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_messages_call_comment_seen_and_sync(world, env, monkeypatch):
    w, toto = world, world["toto"]
    graph = FakeGraph.install(monkeypatch)
    graph.conversations["555"] = {"id": "conv-1", "messages": [message("m1", "555", 30, "SHEET")]}

    async def conversation_messages(token, conversation_id, limit=30):
        return [message("m1", "555", 30, "SHEET")]
    monkeypatch.setattr(ig, "conversation_messages", conversation_messages)
    synced: list = []

    async def sync_account(db, platform, acc, force=False, *, gaps=False, deadline=None):
        synced.append((platform, acc.id))
        return 2
    monkeypatch.setattr(cm_inbox, "sync_account", sync_account)
    account, query = w["account"], {"platform": "instagram", "account_id": w["insta"].id, "org_id": w["drawer"]}
    async with http() as c:
        at = await _token(env, toto)
        out = await ok(c, at, "community_send_dm", account=account, recipient_id="555", text="Voici")
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/dm/send", params=query,
                               json={"recipient_id": "555", "text": "Voici"})
        assert out == app_out == {"message_id": "mid.42"}

        out = await ok(c, at, "community_send_message", account=account, conversation_id="conv-1",
                       recipient_id="555", text="Salut")
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/conversations/conv-1/send", params=query,
                               json={"recipient_id": "555", "text": "Salut"})
        assert out == app_out == {"ok": True, "message_id": "mid.42"}
        assert [m["message"] for m in graph.sent()] == [{"text": "Voici"}] * 2 + [{"text": "Salut"}] * 2

        out = await ok(c, at, "community_comment_media", account=account, media_id="m1", text="Écrivez SHEET")
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/media/comment", params=query,
                               json={"media_id": "m1", "text": "Écrivez SHEET"})
        assert out == app_out and out["id"] == "cta-1"

        env.add_all([CmNotification(user_id=toto.id, kind="messages", title="Message", data={"account_id": aid})
                     for aid in (w["insta"].id, w["insta"].id + 1)])
        await env.commit()
        assert await ok(c, at, "community_messages_seen", account=account) == {"ok": True}
        rows = (await env.execute(select(CmNotification.data, CmNotification.read_at)
                                  .where(CmNotification.user_id == toto.id))).all()
        assert sorted((d["account_id"], at_ is not None) for d, at_ in rows) == [(w["insta"].id, True),
                                                                                  (w["insta"].id + 1, False)]

        out = await ok(c, at, "community_sync")
        app_out = await as_app(c, toto, "POST", "/api/cm/inbox/sync", params={"org_id": w["drawer"]})
        assert out == app_out == {"comments": 2, "notices": [], "errors": []}
        assert synced == [("instagram", w["insta"].id)] * 2
    logged = (await env.execute(select(McpAuditLog.object_ref).where(McpAuditLog.tool == "community_send_dm"))).scalar()
    assert logged == f"account:{account}"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_read_only_consent_hides_and_refuses_writes(world, env, sent):
    w, toto = world, world["toto"]
    cid, = await twins(env, w, "lecture", n=1)
    writes = {n for n, s in cm_user_mcp.TOOLS.items() if s.app == "community" and s.level == "write"}
    assert {"community_reply", "community_set_flags", "community_create_keyword_rule"} <= writes
    async with http() as c:
        at = await _token(env, toto, "content:read community:read")
        names = {t["name"] for t in (await rpc(c, at, "tools/list")).json()["result"]["tools"]}
        assert "community_list_comments" in names and not names & writes
        done, text = await tool(c, at, "community_reply", comment_id=cid, text="Merci")
        assert not done and "lecture seule" in text
    assert sent == []
    row = await env.get(CmComment, cid)
    await env.refresh(row)
    assert row.status == "new"
