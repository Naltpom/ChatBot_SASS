"""Chain Maker : paramètres d'un bloc et variables `{{…}}` (services/cm_chain_vars.py). Aucune base."""
import pytest
from fastapi import HTTPException

from src.services import cm_bricks
from src.services.cm_chain_vars import check_params, render, variables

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
