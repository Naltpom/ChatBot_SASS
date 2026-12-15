"""Chain Maker : paramètres d'un bloc et variables `{{…}}` (cm/apps/chain/vars.py), heures et dates des briques
`chain` vérifiées à l'enregistrement. Aucune base."""
import asyncio
import dataclasses
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

from src.services import cm_bricks
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain.vars import check_params, iso, parse_iso, render, variables

TRIGGER = cm_bricks.Brick(
    key="test.video.age", kind="trigger", version=1, provider="test", label="Vidéo", label_en="Video",
    summary="quand une vidéo a {hours} h", summary_en="when a video is {hours} h old",
    params={"type": "object", "properties": {"hours": {"type": "integer", "minimum": 1}}},
    outputs={"video.views": "number", "video.account": "account", "video.title": "text"},
    source=cm_bricks.Outbox())
ACTION = cm_bricks.Brick(
    key="test.post.add", kind="action", version=1, provider="test", label="Ajouter", label_en="Add",
    summary="ajouter sur {account}", summary_en="add on {account}",
    params={"type": "object", "required": ["account"], "properties": {
        "account": {"type": "integer", "x-source": "accounts"},
        "platform": {"type": "string", "enum": ["tiktok", "youtube"],
                     "x-kinds": {"tiktok": ["video"], "youtube": ["video", "short"]}},
        "kind": {"type": "string", "enum": ["video", "short"]},
        "caption": {"type": "string", "maxLength": 40},
        "delay": {"type": "integer", "format": "duration", "x-show-if": {"mode": "delay"}},
        "mode": {"type": "string", "enum": ["next_slot", "delay"]},
    }},
    outputs={"post.id": "post"}, run=lambda ctx, params: None, effect="write", dry_run=lambda ctx, params: None)
KNOWN = variables(TRIGGER, [ACTION])


def _refused(params: dict, *, activating: bool = False) -> dict:
    with pytest.raises(HTTPException) as e:
        check_params(ACTION, params, KNOWN, activating=activating, path="steps.1.params")
    assert e.value.status_code == 422
    return e.value.detail


def test_variables_of_trigger_and_previous_steps():
    assert KNOWN == {"trigger.video.views": "number", "trigger.video.account": "account",
                     "trigger.video.title": "text", "steps.1.post.id": "post"}
    assert variables(None, [], {"body.titre": "text"}) == {"hook.body.titre": "text"}


def test_number_variable_refused_in_account_param():
    detail = _refused({"account": "{{trigger.video.views}}"})
    assert detail == {"code": "variable_type", "path": "steps.1.params.account",
                      "message": "La variable {{trigger.video.views}} (nombre) ne convient pas au champ account."}


def test_unknown_variable_refused():
    detail = _refused({"account": 3, "caption": "Vu {{trigger.video.likes}} fois"})
    assert detail["code"] == "unknown_variable"
    assert detail["message"] == "Variable inconnue dans caption : {{trigger.video.likes}}."


def test_compatible_variables_accepted():
    check_params(ACTION, {"account": "{{trigger.video.account}}", "caption": "{{ trigger.video.title }} : "
                          "{{trigger.video.views}} vues"}, KNOWN, activating=True, path="p")


def test_template_inside_text_refused_in_number_field():
    detail = _refused({"account": "compte {{trigger.video.account}}"})
    assert detail["code"] == "type"


@pytest.mark.parametrize("params, code", [
    ({"account": 1, "other": 2}, "unknown_param"),
    ({}, "required"),
    ({"account": True}, "type"),
    ({"account": 1, "platform": "instagram"}, "enum"),
    ({"account": 1, "platform": "tiktok", "kind": "short"}, "enum"),
    ({"account": 1, "caption": "x" * 41}, "max_length"),
    ({"account": 1, "mode": "delay", "delay": -60}, "type"),
])
def test_schema_subset(params, code):
    assert _refused(params)["code"] == code


def test_hidden_param_and_allowed_kind_pass():
    check_params(ACTION, {"account": 1, "platform": "youtube", "kind": "short", "mode": "next_slot", "delay": "x"},
                 KNOWN, activating=True, path="p")


def test_to_fill_refused_only_when_activating():
    params = {"account": cm_bricks.to_fill()}
    check_params(ACTION, params, KNOWN, activating=False, path="p")
    assert _refused(params, activating=True)["code"] == "to_fill"


def test_render_without_evaluation():
    values = {"trigger.video.views": 120, "trigger.video.title": "{{steps.1.post.id}} __import__('os')"}
    assert render("{{trigger.video.views}}", values) == 120
    assert render("{{ trigger.video.title }} !", values) == "{{steps.1.post.id}} __import__('os') !"
    assert render(["{{1+1}}", "{{trigger.video.views.__class__}}", {"a": "{{absent}}x"}], values) == \
        ["{{1+1}}", None, {"a": "x"}]


CHAIN = {b.key: b for b in cm_bricks.catalog() if b.provider == "chain"}
GROUPED = dataclasses.replace(TRIGGER, outputs={**TRIGGER.outputs, "video.group": "group"})
BRICKS = {**CHAIN, GROUPED.key: GROUPED, ACTION.key: ACTION}


def _definition(trigger, conditions=()):
    return {"trigger": trigger, "conditions": list(conditions),
            "steps": [{"key": "chain.flow.stop", "version": 1, "params": {}}]}


def _chain_block(key, **params):
    return {"key": key, "version": 1, "params": params}


def test_value_in_accepts_account_and_group_variables():
    conditions = [
        _chain_block("chain.value.in", of="account", account="{{trigger.video.account}}",
                     accounts=["instagram:7", "tiktok:8"]),
        _chain_block("chain.value.in", of="group", group="{{trigger.video.group}}", groups=[3]),
        _chain_block("chain.value.in", of="platform", platform="tiktok", platforms=["tiktok", "youtube"]),
    ]
    cm_chain.check_definition(_definition(_chain_block("test.video.age"), conditions), BRICKS, activating=True)
    evaluate = CHAIN["chain.value.in"].evaluate
    assert asyncio.run(evaluate(None, {"of": "account", "account": "instagram:7", "accounts": ["instagram:7"]}))
    assert asyncio.run(evaluate(None, {"of": "group", "group": 3, "groups": [3, 4]}))
    assert not asyncio.run(evaluate(None, {"of": "group", "group": 3, "groups": [7], "account": 3, "accounts": [3]}))
    assert not asyncio.run(evaluate(None, {"of": "platform", "platforms": ["tiktok"]}))


def test_value_in_refuses_a_variable_of_another_type():
    block = _chain_block("chain.value.in", of="group", group="{{trigger.video.account}}", groups=[3])
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition(_definition(_chain_block("test.video.age"), [block]), BRICKS, activating=True)
    assert e.value.detail["code"] == "variable_type" and e.value.detail["path"] == "conditions.0.params.group"


def test_catalog_schema_is_localized_without_english_variants():
    schema = {"type": "object", "properties": {
        "same": {"type": "string", "enum": ["a", "b"], "title": "Sur quoi", "title_en": "On what",
                 "x-labels": ["un", "deux"], "x-labels_en": ["one", "two"]},
        "days": {"type": "array", "items": {"type": "string", "enum": ["mon"], "x-labels": ["lundi"],
                                            "x-labels_en": ["Monday"]}},
        "title_en": {"type": "string"}}}
    fr, en = cm_chain.localized(schema, False), cm_chain.localized(schema, True)
    assert fr["properties"]["same"] == {"type": "string", "enum": ["a", "b"], "title": "Sur quoi",
                                        "x-labels": ["un", "deux"]}
    assert (en["properties"]["same"]["title"], en["properties"]["same"]["x-labels"]) == ("On what", ["one", "two"])
    assert en["properties"]["days"]["items"] == {"type": "string", "enum": ["mon"], "x-labels": ["Monday"]}
    assert "title_en" in fr["properties"] and "title_en" not in fr["properties"]["same"]
    assert schema["properties"]["same"]["title_en"] == "On what"


@pytest.mark.parametrize("brick", [b for b in cm_bricks.catalog()
                                   if b.provider in ("chain", "content", "account", "storage")], ids=lambda b: b.key)
def test_every_param_has_a_label_and_every_choice_a_text(brick):
    for name, schema in brick.params.get("properties", {}).items():
        assert schema.get("title") and schema.get("title_en"), name
        one = schema["items"] if schema.get("type") == "array" else schema
        if "enum" in one:
            assert len(one.get("x-labels", [])) == len(one["enum"]) == len(one.get("x-labels_en", [])), name


@pytest.mark.parametrize("block, path", [
    (_chain_block("chain.clock.daily", time="25:00"), "trigger.params.time"),
    (_chain_block("chain.clock.weekly", days=["mon"], time="7h30"), "trigger.params.time"),
    (_chain_block("chain.clock.at", at="2026-13-01T10:00"), "trigger.params.at"),
])
def test_malformed_clock_is_refused(block, path):
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition(_definition(block), BRICKS, activating=False)
    assert e.value.status_code == 422 and e.value.detail["code"] == "type" and e.value.detail["path"] == path


def test_malformed_window_is_refused_and_good_times_pass():
    window = _chain_block("chain.time.window", start="22:00", end="24:30")
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition(_definition(_chain_block("test.video.age"), [window]), BRICKS, activating=False)
    assert e.value.detail["path"] == "conditions.0.params.end"
    good = _chain_block("chain.time.window", start="22:00", end="06:30")
    cm_chain.check_definition(_definition(_chain_block("chain.clock.daily", time="07:30"), [good]), BRICKS,
                              activating=True)
    cm_chain.check_definition(_definition(_chain_block("chain.clock.at", at="2026-07-14T22:00")), BRICKS,
                              activating=True)


def test_dates_are_utc_iso_with_z():
    assert iso(datetime(2026, 7, 14, 20, 0, 5)) == "2026-07-14T20:00:05Z"
    assert iso(datetime(2026, 7, 14, 22, tzinfo=timezone.utc)) == "2026-07-14T22:00:00Z"
    assert iso(None) is None
    assert parse_iso("2026-07-14T20:00:05Z") == datetime(2026, 7, 14, 20, 0, 5)


CALL = next(b for b in cm_bricks.catalog() if b.key == "webhook.url.call")
HOOK_DEFINITION_BRICKS = {b.key: b for b in cm_bricks.catalog() if b.key in ("chain.hook.received", CALL.key)}
HOOK_KNOWN = {"hook.titre": "text", "hook.vues": "number", "trigger.hook.id": "integer"}


def _call_refused(params: dict) -> dict:
    with pytest.raises(HTTPException) as e:
        check_params(CALL, params, HOOK_KNOWN, activating=False, path="steps.1.params")
    return e.value.detail


@pytest.mark.parametrize("fields", ["texte", 12, ["{{hook.titre}}"], "Titre : {{hook.titre}}"])
def test_object_param_must_be_an_object(fields):
    detail = _call_refused({"url": "https://a.example.test/x", "fields": fields})
    assert (detail["code"], detail["path"]) == ("type", "steps.1.params.fields")


def test_object_param_leaves_cite_known_variables_of_any_type():
    fields = {"titre": "{{hook.titre}}", "n": "{{hook.vues}}", "liste": [{"id": "n° {{trigger.hook.id}}"}], "x": 3}
    check_params(CALL, {"url": "https://a.example.test/x", "fields": fields}, HOOK_KNOWN, activating=True,
                 path="steps.1.params")
    check_params(CALL, {"url": "https://a.example.test/x", "fields": "{{hook.titre}}"}, HOOK_KNOWN, activating=True,
                 path="steps.1.params")
    detail = _call_refused({"url": "https://a.example.test/x", "fields": {"a": {"b": ["{{hook.absent}}"]}}})
    assert (detail["code"], detail["path"]) == ("unknown_variable", "steps.1.params.fields")
    assert detail["message"] == "Variable inconnue dans fields : {{hook.absent}}."


@pytest.mark.parametrize("param", ["sign_secret", "auth_secret"])
def test_secret_names_never_take_a_variable(param):
    detail = _call_refused({"url": "https://a.example.test/x", param: "{{hook.titre}}"})
    assert (detail["code"], detail["path"]) == ("variable_type", f"steps.1.params.{param}")


def _hook_definition(url):
    return {"trigger": {"key": "chain.hook.received", "version": 1, "params": {"text_vars": ["chemin", "hote"]}},
            "steps": [{"key": CALL.key, "version": 1, "params": {"url": url}}]}


@pytest.mark.parametrize("url", ["{{hook.hote}}", "https://{{hook.hote}}/x", "https://a{{hook.hote}}.test/x",
                                 "https://a.example.test:{{hook.hote}}/x", "{{hook.hote}}://a.example.test/x",
                                 "https:/{{hook.hote}}", "https://user@{{hook.hote}}/x"])
def test_templated_scheme_host_or_port_is_refused_even_as_draft(url):
    with pytest.raises(HTTPException) as e:
        cm_chain.check_definition(_hook_definition(url), HOOK_DEFINITION_BRICKS, activating=False)
    assert (e.value.status_code, e.value.detail["code"], e.value.detail["path"]) == (422, "type", "steps.1.params.url")


@pytest.mark.parametrize("url", ["https://a.example.test/{{hook.chemin}}", "https://a.example.test?q={{hook.chemin}}",
                                 "HTTPS://a.example.test#{{hook.chemin}}", "https://a.example.test:443/x"])
def test_templated_path_or_query_is_accepted(url):
    cm_chain.check_definition(_hook_definition(url), HOOK_DEFINITION_BRICKS, activating=True)


PUBLISH = next(b for b in cm_bricks.catalog() if b.key == "content.post.publish")
ADD_PLATFORMS = next(b for b in cm_bricks.catalog() if b.key == "content.post.add_platforms")
SOURCED = cm_bricks.Brick(
    key="test.post.make", kind="action", version=1, provider="test", label="Créer", label_en="Make",
    summary="créer", summary_en="make",
    params={"type": "object", "properties": {
        "source": {"type": "string", "enum": ["asset", "text"]},
        "asset": {"type": "integer", "x-var": "file", "x-show-if": {"source": "asset"}},
        "post": {"type": "integer", "x-var": "post"},
        "caption": {"type": "string", "x-show-if": {"source": "text"}}}},
    outputs={"post.id": "post"}, run=lambda ctx, params: None, effect="write", dry_run=lambda ctx, params: None)
# Paramètres communs requis de `content.post.publish` pour un bloc texte ; le compte suit la plateforme du cas.
COMMON = {"source": "text", "title": "Titre", "when": "draft"}
PILOT_KNOWN = {"trigger.post.title": "text", "trigger.target.platform": "platform", "trigger.asset.id": "file",
               "trigger.hook.id": "integer", "steps.1.post.id": "post"}
VALUE_IN = CHAIN["chain.value.in"]
PILOT_CASES = [
    (PUBLISH, {"platform": "{{trigger.target.platform}}", "kind": "video"}, "platform"),
    (PUBLISH, {"platform": "tiktok", "kind": "{{trigger.post.title}}"}, "kind"),
    (PUBLISH, {**COMMON, "account": "tiktok:1", "platform": "tiktok", "kind": "video",
               "tiktok_mode": "{{trigger.post.title}}"}, "tiktok_mode"),
    (PUBLISH, {**COMMON, "account": "facebook:1", "platform": "facebook", "kind": "video",
               "facebook_format": "{{trigger.post.title}}"}, "facebook_format"),
    (ADD_PLATFORMS, {"accounts": ["tiktok:1"], "when": "{{trigger.post.title}}"}, "when"),
    (VALUE_IN, {"of": "{{trigger.post.title}}", "platform": "tiktok", "platforms": ["tiktok"]}, "of"),
    (SOURCED, {"source": "{{trigger.post.title}}", "post": 3}, "source"),
]


@pytest.mark.parametrize("brick, params, name", PILOT_CASES, ids=[name for _, _, name in PILOT_CASES])
def test_variable_in_a_pilot_is_refused(brick, params, name):
    with pytest.raises(HTTPException) as e:
        check_params(brick, params, PILOT_KNOWN, activating=False, path="steps.1.params")
    assert (e.value.status_code, e.value.detail["code"], e.value.detail["path"]) == \
        (422, "variable_type", f"steps.1.params.{name}")


@pytest.mark.parametrize("brick, params", [
    (PUBLISH, {**COMMON, "account": "tiktok:1", "platform": "tiktok", "kind": "video", "tiktok_mode": "draft"}),
    (PUBLISH, {**COMMON, "account": "facebook:1", "platform": "facebook", "kind": "video",
               "facebook_format": "reel"}),
    (ADD_PLATFORMS, {"accounts": ["tiktok:1"], "when": "delay", "delay_minutes": 30}),
    (VALUE_IN, {"of": "platform", "platform": "{{trigger.target.platform}}", "platforms": ["tiktok"]}),
    (SOURCED, {"source": "text", "caption": "{{trigger.post.title}}", "post": 3}),
])
def test_literal_pilot_passes(brick, params):
    check_params(brick, params, PILOT_KNOWN, activating=False, path="steps.1.params")


@pytest.mark.parametrize("asset", ["{{trigger.asset.id}}", 12])
def test_x_var_accepts_its_type_and_a_typed_integer(asset):
    check_params(SOURCED, {"source": "asset", "asset": asset, "post": "{{steps.1.post.id}}"}, PILOT_KNOWN,
                 activating=True, path="steps.1.params")


@pytest.mark.parametrize("asset, code", [("{{steps.1.post.id}}", "variable_type"),
                                         ("{{trigger.hook.id}}", "variable_type"), ("douze", "type")])
def test_x_var_refuses_another_type(asset, code):
    with pytest.raises(HTTPException) as e:
        check_params(SOURCED, {"source": "asset", "asset": asset, "post": 3}, PILOT_KNOWN, activating=False,
                     path="steps.1.params")
    assert (e.value.detail["code"], e.value.detail["path"]) == (code, "steps.1.params.asset")


@pytest.mark.parametrize("params, code", [
    ({"source": "{{inconnue}}", "post": 3}, "unknown_variable"),
    ({"source": "a {{trigger.post.title}}", "post": 3}, "type"),
])
def test_unknown_or_embedded_variable_in_a_pilot_is_refused(params, code):
    with pytest.raises(HTTPException) as e:
        check_params(SOURCED, params, PILOT_KNOWN, activating=False, path="steps.1.params")
    assert (e.value.detail["code"], e.value.detail["path"]) == (code, "steps.1.params.source")


UNMARKED = dataclasses.replace(SOURCED, params={"type": "object", "properties": {
    "post": {"type": "integer", "x-var": "publication"}}})


def test_x_var_outside_var_types_falls_back_to_the_field_kind():
    check_params(UNMARKED, {"post": "{{trigger.hook.id}}"}, PILOT_KNOWN, activating=False, path="steps.1.params")
    with pytest.raises(HTTPException) as e:
        check_params(UNMARKED, {"post": "{{steps.1.post.id}}"}, PILOT_KNOWN, activating=False, path="steps.1.params")
    assert (e.value.detail["code"], e.value.detail["path"]) == ("variable_type", "steps.1.params.post")
