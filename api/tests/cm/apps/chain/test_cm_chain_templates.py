"""Modèles d'automatisation déclarés par les modules (services/bricks/*_templates.py, webhook.py) : contrôle,
enregistrement tel quel, activation refusée seulement pour un champ à compléter, et catalogue d'un admin de CM sur une
vraie base (étiquettes des commentaires ouvertes, sauf mention)."""
import pytest
from fastapi import HTTPException

from app_admins import make_admin

from src.models.user import User
from src.services import cm_bricks
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain.hooks import service as cm_chain_hooks
from src.cm.core import features as cm_features
from src.cm.core import tenant as cm_tenant
from src.cm import platforms
from src.services.cm_bricks_check import check_template
from src.cm.apps.chain.vars import is_to_fill

cm_bricks.discover()

KEYS = {"content.catch_up", "content.cross_post", "content.retry_then_notify", "content.views_alert",
        "content.low_alert", "account.milestone", "account.reconnect_me", "account.reconnect_member",
        "account.storage_full", "content.library_autopost", "webhook.notify_on_publish",
        "webhook.publish_from_url", "community.unanswered_question", "community.keyword_reply",
        "community.spam_hide", "community.dm_autoreply", "content.call_comment", "clip.clipper"}
PROVIDERS = ("content", "account", "webhook", "community", "clip")
COMMUNITY = {"community.unanswered_question", "community.keyword_reply", "community.spam_hide",
             "community.dm_autoreply"}


def _declared() -> list[cm_bricks.Template]:
    return [t for t in cm_bricks.templates() if t.provider in PROVIDERS]


def _usable() -> dict[str, cm_bricks.Brick]:
    return {b.key: b for b in cm_bricks.catalog() if cm_bricks.usable(b)}


def _sample(schema: dict) -> object:
    many = schema.get("type") == "array"
    one = schema.get("items", {}) if many else schema
    if "enum" in one:
        value = one["enum"][0]
    elif (schema.get("x-source") or one.get("x-source")) == "accounts":
        value = "tiktok:1"
    elif one.get("type") == "string":
        value = "youtube"
    else:
        value = 1
    return [value] if many else value


def _template(key: str) -> cm_bricks.Template:
    return next(t for t in _declared() if t.key == key)


def _filled(node: object, bricks: dict[str, cm_bricks.Brick]) -> object:
    """Définition où chaque champ à compléter reçoit une valeur valable pour le schéma de sa brique."""
    if isinstance(node, list):
        return [_filled(x, bricks) for x in node]
    if not isinstance(node, dict):
        return node
    out = {k: _filled(v, bricks) for k, v in node.items() if k != "params"}
    if "params" in node:
        props = bricks[node["key"]].params.get("properties", {})
        params = {k: _sample(props[k]) if is_to_fill(v) else v for k, v in node["params"].items()}
        platform = params.get("platform")
        # Un compte seul est contrôlé contre la plateforme du bloc.
        out["params"] = {k: f"{platform}:1" if is_to_fill(node["params"][k]) and isinstance(platform, str)
                         and props[k].get("type") == "string" and props[k].get("x-source") == "accounts" else v
                         for k, v in params.items()}
    return out


def _has_to_fill(node: object) -> bool:
    if is_to_fill(node):
        return True
    if isinstance(node, dict):
        return any(_has_to_fill(v) for v in node.values())
    return isinstance(node, list) and any(_has_to_fill(v) for v in node)


def test_the_templates_are_declared_and_pass_check():
    templates = _declared()
    assert {t.key for t in templates} == KEYS and len(templates) == len(KEYS)
    for t in templates:
        assert check_template(t) == [], t.key
        assert t.jobs and set(t.jobs) <= set(cm_bricks.JOBS), t.key


def test_templates_only_use_declared_usable_bricks():
    usable = _usable()
    for t in _declared():
        assert cm_bricks.template_missing(t, usable) == [], t.key
        assert not set(cm_bricks.template_bricks(t)) & set(cm_bricks.announced()), t.key


def test_templates_are_saved_as_they_are():
    bricks = _usable()
    for t in _declared():
        cm_chain.check_definition(t.definition, bricks, activating=False)


def test_activation_refuses_only_the_fields_to_fill():
    bricks = _usable()
    with_fill = [t for t in _declared() if _has_to_fill(t.definition)]
    without = [t for t in _declared() if not _has_to_fill(t.definition)]
    assert with_fill and without
    for t in with_fill:
        with pytest.raises(HTTPException) as e:
            cm_chain.check_definition(t.definition, bricks, activating=True)
        assert e.value.detail["code"] == "to_fill", t.key
        cm_chain.check_definition(_filled(t.definition, bricks), bricks, activating=True)
    for t in without:
        cm_chain.check_definition(t.definition, bricks, activating=True)


def test_catch_up_is_the_ca7_rule():
    t = next(x for x in _declared() if x.key == "content.catch_up")
    fill = cm_bricks.to_fill()
    assert t.definition == {
        "trigger": {"key": "content.video.age", "version": 1, "params": {
            "hours": 48, "platforms": ["instagram"], "accounts": fill}},
        "conditions": [
            {"key": "content.video.metric", "version": 1, "params": {"metric": "likes", "value": 100}},
            {"key": "content.post.on_platform", "version": 1, "params": {"platform": "tiktok", "present": False}},
            {"key": "chain.runs.daily_max", "version": 1, "params": {"max": 2}},
        ],
        "steps": [{"key": "content.post.add_platforms", "version": 1, "params": {
            "accounts": fill, "when": "next_slot"}}],
    }


def test_publish_from_url_drafts_the_hooked_video_on_three_platforms():
    t = next(x for x in _declared() if x.key == "webhook.publish_from_url")
    fill = cm_bricks.to_fill()
    assert t.title == "Vidéo reçue par webhook → Instagram, TikTok, YouTube"
    assert t.definition["trigger"] == {"key": "chain.hook.received", "version": 1, "params": {
        "url_vars": ["video_url"], "text_vars": ["title", "caption"]}}
    first, tiktok, youtube = (s["params"] for s in t.definition["steps"])
    assert all(s["key"] == "content.post.publish" for s in t.definition["steps"])
    assert first == {"platform": "instagram", "kind": "video", "account": fill, "source": "url",
                     "media_url": "{{hook.video_url}}", "title": "{{hook.title}}", "caption": "{{hook.caption}}",
                     "when": "draft"}
    assert (tiktok["platform"], tiktok["source"], tiktok["post"], tiktok["tiktok_mode"], tiktok["account"]) == (
        "tiktok", "post", "{{steps.1.post.id}}", "draft", fill)
    assert (youtube["platform"], youtube["source"], youtube["post"], youtube["youtube_made_for_kids"]) == (
        "youtube", "post", "{{steps.1.post.id}}", fill)
    assert tiktok["when"] == youtube["when"] == "draft"


def test_community_templates_are_for_community_managers():
    for key in COMMUNITY:
        assert _template(key).jobs == ("community_manager",), key
    question = _template("community.unanswered_question").definition
    assert question["trigger"]["params"] == {"hours": 2}
    assert question["conditions"][0]["params"] == {"flags": ["question"]}
    keyword = _template("community.keyword_reply").definition
    assert keyword["conditions"][0]["params"]["words"] == cm_bricks.to_fill()
    assert keyword["steps"][0]["params"]["text"] == cm_bricks.to_fill()
    spam = _template("community.spam_hide").definition
    assert spam["trigger"]["params"] == {"flags": ["spam"]}
    assert [s["key"] for s in spam["steps"]] == ["community.comment.hide", "chain.notify.me"]
    assert spam["steps"][1]["params"]["text"].endswith(
        "Réaffichez-le depuis la boîte de réception si c'est une erreur.")
    assert "par vous ou par l'IA" in _template("community.spam_hide").description


def test_keyword_reply_activates_only_with_its_words_and_text():
    bricks = _usable()
    definition = _template("community.keyword_reply").definition
    words_only = {**definition, "conditions": [{**definition["conditions"][0], "params": {
        "words": ["prix"], "match": "word"}}]}
    text_only = {**definition, "steps": [{**definition["steps"][0], "params": {
        "text": "Nos prix sont en description."}}]}
    for incomplete, field in ((definition, ".words"), (words_only, ".text"), (text_only, ".words")):
        with pytest.raises(HTTPException) as e:
            cm_chain.check_definition(incomplete, bricks, activating=True)
        assert e.value.detail["code"] == "to_fill" and e.value.detail["path"].endswith(field)
    both = {**words_only, "steps": text_only["steps"]}
    cm_chain.check_definition(both, bricks, activating=True)


def test_dm_autoreply_answers_a_direct_message_with_the_text_to_fill():
    t = _template("community.dm_autoreply")
    assert t.title == "Réponse automatique aux messages privés"
    assert t.definition["trigger"]["key"] == "community.dm.received"
    assert [s["key"] for s in t.definition["steps"]] == ["community.dm.send"]
    assert t.definition["steps"][0]["params"]["text"] == cm_bricks.to_fill()


def test_call_comment_comments_the_chosen_instagram_accounts_without_pinning():
    t = _template("content.call_comment")
    assert t.title == "Commentaire d'appel"
    assert t.jobs == ("community_manager", "social_media_manager")
    trigger, (step,) = t.definition["trigger"], t.definition["steps"]
    assert trigger["key"] == "content.target.published"
    assert trigger["params"] == {"platforms": ["instagram"], "accounts": cm_bricks.to_fill()}
    assert step["key"] == "community.media.comment"
    assert step["params"] == {"text": cm_bricks.to_fill(), "pin": False}
    assert "comptes choisis" in t.description and "chosen accounts" in t.description_en


def test_dm_autoreply_activates_only_once_its_text_is_chosen():
    bricks = _usable()
    definition = _template("community.dm_autoreply").definition
    cm_chain.check_definition(definition, bricks, activating=False)
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition(definition, bricks, activating=True)
    assert e.value.detail["code"] == "to_fill" and e.value.detail["path"].endswith(".text")
    step = definition["steps"][0]
    chosen = {**definition, "steps": [{**step, "params": {**step["params"], "text": "Merci, je reviens vers vous"}}]}
    cm_chain.check_definition(chosen, bricks, activating=True)


def test_call_comment_activates_only_with_its_accounts_and_text():
    bricks = _usable()
    definition = _template("content.call_comment").definition
    trigger, step = definition["trigger"], definition["steps"][0]
    accounts_only = {**definition, "trigger": {**trigger, "params": {
        **trigger["params"], "accounts": ["instagram:1"]}}}
    text_only = {**definition, "steps": [{**step, "params": {
        **step["params"], "text": "Commentez SHEET pour recevoir la partition"}}]}
    cm_chain.check_definition(definition, bricks, activating=False)
    for incomplete, field in ((definition, ".accounts"), (accounts_only, ".text"), (text_only, ".accounts")):
        with pytest.raises(HTTPException) as e:
            cm_chain.check_definition(incomplete, bricks, activating=True)
        assert e.value.detail["code"] == "to_fill" and e.value.detail["path"].endswith(field)
    both = {**accounts_only, "steps": text_only["steps"]}
    cm_chain.check_definition(both, bricks, activating=True)


@pytest.mark.parametrize("key, capability, missing", [
    ("community.dm_autoreply", "supports_dm_by_id",
     [("community.dm.received", "absent"), ("community.dm.send", "absent")]),
    ("content.call_comment", "supports_media_comment", [("community.media.comment", "absent")]),
])
def test_message_templates_miss_their_bricks_without_a_capable_platform(monkeypatch, key, capability, missing):
    monkeypatch.setattr(platforms, "ALL", tuple(a for a in platforms.ALL if not getattr(a, capability)))
    usable = _usable()
    assert cm_bricks.template_missing(_template(key), usable) == missing


async def _admin(db, flags: bool = True) -> tuple[User, object]:
    await cm_features.set_default(db, "flags", flags, None)
    u = User(email="admin@example.test", hashed_password="x", name="Test", is_active=True)
    db.add(u)
    await db.flush()
    await make_admin(db, u, ("cm",))
    return u, await cm_tenant.tenant(db, u, None)


def _by_key(catalog: dict) -> dict[str, dict]:
    return {t["key"]: t for t in catalog["templates"] if t["key"] in KEYS}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_cm_admin_gets_the_templates_available(pg_session):
    u, tenant = await _admin(pg_session)
    templates = _by_key(await cm_chain.catalog_for(pg_session, u, tenant, "en"))
    assert set(templates) == KEYS and all(t["missing"] == [] for t in templates.values())
    assert templates["content.catch_up"]["title"] == "Catch-up"
    assert templates["webhook.publish_from_url"]["title"] == "Video received by webhook → Instagram, TikTok, YouTube"
    assert templates["community.spam_hide"]["title"] == "Hide spam"
    assert templates["community.dm_autoreply"]["title"] == "Automatic reply to direct messages"
    assert templates["content.call_comment"]["title"] == "Call-to-action comment"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_without_flags_the_label_templates_report_their_cut_bricks(pg_session):
    u, tenant = await _admin(pg_session, flags=False)
    templates = _by_key(await cm_chain.catalog_for(pg_session, u, tenant))
    assert templates["community.unanswered_question"]["missing"] == [
        {"key": "community.comment.has_flag", "reason": "cut"}]
    assert templates["community.spam_hide"]["missing"] == [{"key": "community.comment.flagged", "reason": "cut"}]
    assert templates["community.keyword_reply"]["missing"] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_rule_from_publish_from_url_only_takes_a_signed_webhook(pg_session):
    u, tenant = await _admin(pg_session)
    t = next(x for x in _declared() if x.key == "webhook.publish_from_url")
    rule = await cm_chain.create_rule(pg_session, u, tenant, title=t.title, definition=t.definition)
    with pytest.raises(HTTPException) as e:
        await cm_chain_hooks.create(pg_session, tenant, rule.id, "token")
    assert (e.value.status_code, e.value.detail["code"]) == (422, "signed_required")
    hook, shown = await cm_chain_hooks.create(pg_session, tenant, rule.id, "signed")
    assert hook.mode == "signed" and shown["secret"]
    with pytest.raises(HTTPException) as e:
        await cm_chain_hooks.update(pg_session, tenant, rule.id, mode="token")
    assert (e.value.status_code, e.value.detail["code"]) == (422, "signed_required")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_cut_brick_is_reported_as_cut(pg_session):
    u, tenant = await _admin(pg_session)
    await cm_features.set_default(pg_session, "brick.content.post.add_platforms", False, None)
    templates = _by_key(await cm_chain.catalog_for(pg_session, u, tenant))
    assert templates["content.catch_up"]["missing"] == [{"key": "content.post.add_platforms", "reason": "cut"}]
    assert templates["content.retry_then_notify"]["missing"] == []
    await cm_features.set_default(pg_session, "brick.content.post.add_platforms", None, None)
    templates = _by_key(await cm_chain.catalog_for(pg_session, u, tenant))
    assert templates["content.catch_up"]["missing"] == []
