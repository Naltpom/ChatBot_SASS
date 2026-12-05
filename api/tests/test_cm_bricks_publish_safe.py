"""Options de publication sûres dans `content.post.publish` (services/bricks/_platform_made.py) : booléens requis sans
défaut en Non/Oui, filtre des options masquées dans `options_from_params`, unicité des noms à plat,
`unattended_options` ; crochet `Brick.validate` à l'enregistrement d'une règle (cm_chain.check_definition). Aucune
base."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.models.cm import IG_MODE_API
from src.services import cm_bricks, platforms
from src.services.bricks._platform_made import COMMON_PARAMS, options_from_params, platform_options
from src.services.cm_bricks_check import check
from src.services.cm_chain import check_definition
from src.services.platforms import base
from src.services.platforms import options as opt

ACC = SimpleNamespace(scopes="video.publish,video.upload", mode=IG_MODE_API, public_domain_only=False)


class _Fake(base.PlatformAdapter):
    kinds = ("video",)

    def account_name(self, acc):
        return None

    def slug_handle(self, acc):
        return ""

    def avatar(self, acc):
        return None

    def stats_available(self, acc):
        return False

    def can_publish(self, acc):
        return False

    def view_extras(self, acc):
        return {}

    def normalize_options(self, acc, options, post_title, post_caption):
        o = options or {}
        if not isinstance(o.get("confirm"), bool):
            raise base.bad("Safefake : confirmez.")
        return dict(o)

    def check_video(self, acc, mime, duration, size):
        return None

    async def dispatch(self, db, t, post):
        return None

    async def follow(self, db, t, post, now):
        return None

    async def sync_stats(self, db, acc, full=False):
        return None

    async def valid_token(self, db, acc):
        return ""

    def inbox_capabilities(self, acc):
        return {}


class _Safe(_Fake):
    name = "safefake"
    label = "Safefake"
    unattended_options = {"mode": ("b", "c")}

    def options_schema(self, kind):
        return opt.assemble(kind, self.kinds, {
            "confirm": opt.flag("Confirmer", "Confirm"),
            "notify": opt.flag("Prévenir", "Notify", True),
            "mode": opt.choice("Mode", "Mode", (("a", "A", "A"), ("b", "B", "B"), ("c", "C", "C")), "a"),
            **opt.when({"mode": "a"}, only_a=opt.flag("Seulement A", "Only A", False)),
            **opt.when({"only_a": True}, after_a=opt.text("Après A", "After A")),
            **opt.when({"mode": ["a", "b"]}, a_or_b=opt.text("A ou B", "A or B")),
        }, required=("confirm",))


class _You(_Fake):
    name = "you"
    label = "You"

    def options_schema(self, kind):
        return opt.assemble(kind, self.kinds, {"tube_title": opt.text("Titre", "Title")})


class _Media(_Fake):
    name = "media"
    label = "Media"

    def options_schema(self, kind):
        return opt.assemble(kind, self.kinds, {"url": opt.text("Lien", "Link")})


class _Empty(_Fake):
    name = "emptyfake"
    label = "Emptyfake"
    unattended_options = {"mode": ("z",)}

    def options_schema(self, kind):
        return opt.assemble(kind, self.kinds, {"mode": opt.choice("Mode", "Mode", (("a", "A", "A"),), "a")})


def _publish() -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == "content.post.publish")


# --------------------------------------------------------------------------
# Booléen requis sans défaut : Non/Oui
# --------------------------------------------------------------------------

def test_youtube_made_for_kids_is_a_required_yes_no_list():
    publish = _publish()
    flat = publish.params["properties"]["youtube_made_for_kids"]
    assert check(publish) == []
    assert flat["type"] == "string" and flat["enum"] == ["no", "yes"]
    assert (flat["x-labels"], flat["x-labels_en"]) == (["Non", "Oui"], ["No", "Yes"])
    assert "default" not in flat and "youtube_made_for_kids" in publish.params["required"]
    assert platforms.get("youtube").options_schema("video")["properties"]["made_for_kids"]["type"] == "boolean"


@pytest.mark.parametrize("answer,expected", [("yes", True), ("no", False), (True, True), ("peut-être", None)])
def test_yes_no_back_to_boolean(answer, expected):
    params = {"platform": "youtube", "kind": "video", "youtube_made_for_kids": answer}
    assert options_from_params("youtube", params) == {"made_for_kids": expected}


def test_junk_answer_refused_by_normalize_options():
    options = options_from_params("youtube", {"platform": "youtube", "kind": "video",
                                              "youtube_made_for_kids": "peut-être"})
    with pytest.raises(HTTPException):
        platforms.get("youtube").normalize_options(ACC, options, "Titre", "Légende")


def test_any_required_boolean_without_default_becomes_yes_no():
    with platforms.registered(_Safe()):
        publish = _publish()
        props = publish.params["properties"]
        assert check(publish) == []
        assert props["safefake_confirm"]["enum"] == ["no", "yes"] and "safefake_confirm" in publish.params["required"]
        assert props["safefake_notify"]["type"] == "boolean" and props["safefake_notify"]["default"] is True
        assert "safefake_notify" not in publish.params["required"]


def test_yes_no_round_trip_through_normalize_options():
    adapter = _Safe()
    with platforms.registered(adapter):
        props = _publish().params["properties"]
        params = {"platform": "safefake", "kind": "video", "safefake_confirm": "yes"}
        params.update({k: s["default"] for k, s in props.items() if k.startswith("safefake_") and "default" in s})
        options = options_from_params("safefake", params)
        assert adapter.normalize_options(ACC, options, "Titre", "Légende") == {
            "confirm": True, "notify": True, "mode": "b"}


# --------------------------------------------------------------------------
# options_from_params : options masquées retirées
# --------------------------------------------------------------------------

def test_tiktok_draft_drops_direct_options():
    params = {"platform": "tiktok", "kind": "video", "tiktok_mode": "draft",
              "tiktok_privacy_level": "PUBLIC_TO_EVERYONE", "tiktok_allow_comment": True}
    assert options_from_params("tiktok", params) == {"mode": "draft"}


def test_facebook_reel_drops_title():
    params = {"platform": "facebook", "kind": "video", "facebook_format": "reel", "facebook_title": "Titre"}
    assert options_from_params("facebook", params) == {"format": "reel"}
    params["facebook_format"] = "video"
    assert options_from_params("facebook", params) == {"format": "video", "title": "Titre"}


# --------------------------------------------------------------------------
# Unicité des noms à plat
# --------------------------------------------------------------------------

def test_real_registry_names_are_unique():
    props, _ = platform_options(platforms.ALL)
    squeezed = [k.replace("_", "") for k in (*props, *COMMON_PARAMS)]
    assert len(squeezed) == len(set(squeezed))


def test_platform_option_confused_with_another_platform():
    with pytest.raises(ValueError, match="you_tube_title.*youtube_title"):
        platform_options((platforms.get("youtube"), _You()))


def test_platform_option_confused_with_a_common_param():
    with pytest.raises(ValueError, match="media_url.*paramètre commun"):
        platform_options((_Media(),))


def test_confused_names_drop_the_publish_brick():
    with platforms.registered(_You()):
        assert "content.post.publish" not in {b.key for b in cm_bricks.catalog()}
    assert _publish() is not None


# --------------------------------------------------------------------------
# unattended_options
# --------------------------------------------------------------------------

def test_tiktok_mode_offers_draft_only():
    props = _publish().params["properties"]
    mode = props["tiktok_mode"]
    assert (mode["enum"], mode["default"]) == (["draft"], "draft")
    assert (mode["x-labels"], mode["x-labels_en"]) == (["Brouillon dans l'app TikTok"], ["Draft in the TikTok app"])
    assert {k for k in props if k.startswith("tiktok_")} == {"tiktok_mode", "tiktok_title"}


def test_composer_schema_and_normalize_unchanged():
    tiktok = platforms.get("tiktok")
    schema = tiktok.options_schema("video")
    assert schema["properties"]["mode"]["enum"] == ["direct", "draft"]
    assert schema["properties"]["mode"]["default"] == "direct"
    assert "privacy_level" in schema["properties"] and schema["required"] == ["privacy_level"]
    assert tiktok.normalize_options(ACC, {"privacy_level": "SELF_ONLY"}, "Titre", "Légende")["mode"] == "direct"


def test_options_from_params_refuses_direct_and_fills_draft():
    with pytest.raises(ValueError, match="mode"):
        options_from_params("tiktok", {"platform": "tiktok", "kind": "video", "tiktok_mode": "direct",
                                       "tiktok_privacy_level": "SELF_ONLY"})
    assert options_from_params("tiktok", {"platform": "tiktok", "kind": "video"}) == {"mode": "draft"}


def test_unattended_prunes_impossible_options():
    with platforms.registered(_Safe()):
        publish = _publish()
        props = publish.params["properties"]
        assert check(publish) == []
        assert (props["safefake_mode"]["enum"], props["safefake_mode"]["default"]) == (["b", "c"], "b")
        assert props["safefake_mode"]["x-labels"] == ["B", "C"]
        assert "safefake_only_a" not in props and "safefake_after_a" not in props
        assert props["safefake_a_or_b"]["x-show-if"] == {"platform": "safefake", "safefake_mode": ["a", "b"]}
        assert "safefake_mode" in publish.params["required"]
        params = {"platform": "safefake", "kind": "video", "safefake_mode": "c", "safefake_a_or_b": "x",
                  "safefake_only_a": True}
        assert options_from_params("safefake", params) == {"mode": "c"}


def test_unattended_without_any_allowed_value_raises():
    with pytest.raises(ValueError, match="emptyfake"):
        platform_options((_Empty(),))


def test_adapter_without_unattended_options():
    assert base.PlatformAdapter.unattended_options == {}
    assert platforms.get("youtube").unattended_options == {}


# --------------------------------------------------------------------------
# Crochet Brick.validate à l'enregistrement
# --------------------------------------------------------------------------

def _brick(validate=None) -> cm_bricks.Brick:
    return cm_bricks.Brick(
        key="safefake.thing.do", kind="action", version=1, provider="safefake", label="Faire", label_en="Do",
        summary="faire", summary_en="do", outputs={}, validate=validate,
        params={"type": "object", "required": ["low"], "properties": {
            "low": {"type": "integer", "title": "Bas", "title_en": "Low"},
            "high": {"type": "integer", "title": "Haut", "title_en": "High"}}})


def _definition(params: dict) -> dict:
    return {"steps": [{"key": "safefake.thing.do", "version": 1, "params": params}]}


def _ordered(params: dict):
    if params.get("high") is not None and params["high"] < params["low"]:
        return "high", "Le haut doit dépasser le bas."
    return None


def test_validate_refusal_is_a_422_on_the_field():
    brick = _brick(_ordered)
    with pytest.raises(HTTPException) as e:
        check_definition(_definition({"low": 5, "high": 1}), {brick.key: brick}, activating=False)
    assert e.value.status_code == 422
    assert e.value.detail == {"code": "invalid", "message": "Le haut doit dépasser le bas.",
                              "path": "steps.1.params.high"}
    saved = check_definition(_definition({"low": 1, "high": 5}), {brick.key: brick}, activating=False)
    assert saved["steps"][0]["params"] == {"low": 1, "high": 5}


def test_validate_runs_after_check_params():
    calls = []
    brick = _brick(lambda params: calls.append(params))
    with pytest.raises(HTTPException) as e:
        check_definition(_definition({"low": "bas"}), {brick.key: brick}, activating=False)
    assert e.value.detail["code"] == "type" and calls == []
    check_definition(_definition({"low": 1}), {brick.key: brick}, activating=False)
    assert calls == [{"low": 1}]


def test_brick_without_validate_unchanged():
    brick = _brick()
    assert check(brick) == []
    saved = check_definition(_definition({"low": 5, "high": 1}), {brick.key: brick}, activating=False)
    assert saved["steps"][0]["params"] == {"low": 5, "high": 1}
