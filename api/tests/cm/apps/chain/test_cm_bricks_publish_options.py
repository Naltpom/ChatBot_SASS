"""Options de publication de chaque plateforme à plat dans la brique `content.post.publish`
(services/bricks/_platform_made.py) : repli d'un adaptateur sans schéma, conditions `x-show-if`, options requises,
`options_from_params` et contrôle des paramètres d'un bloc. Aucune base."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.core.config import settings
from src.models.cm import IG_MODE_API
from src.services import cm_bricks
from src.cm import platforms
from src.services.bricks._platform_made import COMMON_PARAMS, options_from_params, publish_kinds
from src.services.cm_bricks_check import check
from src.cm.apps.chain.vars import check_params, variables
from src.cm.platforms import base

ACC = SimpleNamespace(scopes="video.publish,video.upload", mode=IG_MODE_API, public_domain_only=False)
POST_TITLE, POST_CAPTION = "Titre de la publication", "Légende de la publication"
NAMES = ("tiktok", "youtube", "instagram", "threads", "facebook", "linkedin")
CASES = [(name, kind) for name in NAMES for kind in publish_kinds(platforms.get(name))]
IDS = [f"{name}-{kind}" for name, kind in CASES]
PATH = "steps.0.params"

# Options obligatoires sans défaut : fournies pour que normalize_options accepte la cible.
WITHOUT_DEFAULT = {"youtube": {"youtube_made_for_kids": "no"}}
# Paramètres communs requis d'un bloc texte, posés par chaque contrôle de ce fichier.
COMMON = {"source": "text", "title": "Titre", "when": "draft"}
# Mises à plat autrement que dans le schéma de l'adaptateur : Non/Oui, valeurs d'une exécution automatique.
RESHAPED = {"youtube_made_for_kids", "tiktok_mode"}


class _PublishFakeAdapter(base.PlatformAdapter):
    name = "publishfake"
    label = "Publishfake"
    kinds = ("video", "text")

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
        return {}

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


def _publish() -> cm_bricks.Brick:
    return next(b for b in cm_bricks.catalog() if b.key == "content.post.publish")


def _known() -> dict[str, str]:
    trigger = next(b for b in cm_bricks.catalog() if b.key == "content.target.published")
    return variables(trigger, [])


def _check(params: dict) -> None:
    common = {**COMMON, "account": f"{params['platform']}:1"}
    check_params(_publish(), {**common, **params}, _known(), activating=True, path=PATH)


def _refused(params: dict) -> dict:
    with pytest.raises(HTTPException) as e:
        _check(params)
    assert e.value.status_code == 422
    return e.value.detail


def _visible(schema: dict, params: dict) -> bool:
    return all(params.get(k) in want if isinstance(want, list) else params.get(k) == want
               for k, want in schema.get("x-show-if", {}).items())


def _defaults(name: str, kind: str) -> dict:
    """Paramètres d'un bloc tels que l'éditeur les pose : plateforme, nature, défauts des options montrées."""
    params = {"platform": name, "kind": kind}
    for key, schema in _publish().params["properties"].items():
        if key.startswith(f"{name}_") and "default" in schema and _visible(schema, params):
            params[key] = schema["default"]
    return params


# --------------------------------------------------------------------------
# Repli d'un adaptateur sans schéma
# --------------------------------------------------------------------------

def test_adapter_without_schema_adds_no_option():
    fake = _PublishFakeAdapter()
    with platforms.registered(fake):
        for kind in fake.kinds:
            assert fake.options_schema(kind) == {"type": "object", "properties": {}, "required": []}
        publish = _publish()
        assert check(publish) == []
        assert "publishfake" in publish.params["properties"]["platform"]["enum"]
        assert not [k for k in publish.params["properties"] if k.startswith("publishfake_")]
        assert options_from_params("publishfake", {"platform": "publishfake", "kind": "video",
                                                   "publishfake_title": "x"}) == {}
    assert "publishfake" not in _publish().params["properties"]["platform"]["enum"]


# --------------------------------------------------------------------------
# Brique du catalogue
# --------------------------------------------------------------------------

def test_publish_brick_carries_flat_options():
    publish = _publish()
    props = publish.params["properties"]
    assert check(publish) == []
    assert publish.version == 1 and publish.run is not None
    assert "tiktok_privacy_level" not in props
    assert props["tiktok_mode"]["x-show-if"] == {"platform": "tiktok"}
    assert (props["tiktok_mode"]["enum"], props["tiktok_mode"]["default"]) == (["draft"], "draft")
    assert props["youtube_made_for_kids"]["x-show-if"] == {"platform": "youtube"}
    assert props["instagram_share_to_feed"]["x-show-if"] == {"platform": "instagram", "kind": ["video"]}
    assert props["instagram_caption"]["x-show-if"] == {"platform": "instagram", "kind": ["video", "image", "carousel"]}
    assert props["facebook_title"]["x-show-if"] == {"platform": "facebook", "kind": ["video"],
                                                    "facebook_format": ["auto", "video"]}
    assert props["youtube_category_id"]["default"] == "22"
    assert set(publish.params["required"]) == {"platform", "kind", "account", "source", "asset", "post", "media_url",
                                               "title", "when", "scheduled_at", "tiktok_mode",
                                               "youtube_made_for_kids", "facebook_format"}


def _direct_only(name: str, kind: str) -> set[str]:
    """Options qu'une exécution automatique ne peut pas montrer : une condition vise une valeur que
    `unattended_options` interdit, ou une option déjà retirée."""
    adapter = platforms.get(name)
    allowed = adapter.unattended_options
    props = adapter.options_schema(kind)["properties"]
    gone: set[str] = set()

    def impossible(pilot: str, want) -> bool:
        return pilot in gone or (pilot in allowed and not set(want if isinstance(want, list) else [want]) & set(
            allowed[pilot]))

    while more := {key for key, schema in props.items() if key not in gone and any(
            impossible(pilot, want) for pilot, want in schema.get("x-show-if", {}).items())}:
        gone |= more
    return gone


def test_every_option_of_every_adapter_is_flat():
    props = _publish().params["properties"]
    for name, kind in CASES:
        for key, schema in platforms.get(name).options_schema(kind)["properties"].items():
            if key in _direct_only(name, kind):
                assert f"{name}_{key}" not in props
                continue
            flat = props[f"{name}_{key}"]
            if f"{name}_{key}" in RESHAPED:
                assert flat["title"] == schema["title"] and flat["x-show-if"] == {"platform": name}
                continue
            assert {k: v for k, v in flat.items() if k != "x-show-if"} == \
                {k: v for k, v in schema.items() if k != "x-show-if"}, (name, key)
            assert flat["x-show-if"]["platform"] == name
            assert kind in flat["x-show-if"].get("kind", [kind]), (name, key)
    assert {k for k in props if k not in COMMON_PARAMS} == {
        f"{name}_{key}" for name, kind in CASES for key in platforms.get(name).options_schema(kind)["properties"]
        if key not in _direct_only(name, kind)}


def test_publish_brick_usable():
    publish = _publish()
    assert cm_bricks.usable(publish)
    assert publish.key in {b.key for b in cm_bricks.catalog() if cm_bricks.usable(b)}


# --------------------------------------------------------------------------
# options_from_params
# --------------------------------------------------------------------------

def test_options_from_params_keeps_own_platform_only():
    params = {"platform": "tiktok", "kind": "video", "tiktok_mode": "draft", "tiktok_title": "Bonjour",
              "youtube_title": "x"}
    assert options_from_params("tiktok", params) == {"mode": "draft", "title": "Bonjour"}


def test_options_from_params_drops_options_of_other_kinds():
    params = {"platform": "instagram", "kind": "image", "instagram_caption": "Bonjour", "instagram_trial": "auto"}
    assert options_from_params("instagram", params) == {"caption": "Bonjour"}


def test_options_from_params_unknown_platform():
    with pytest.raises(ValueError):
        options_from_params("inconnue", {"platform": "inconnue", "kind": "video"})


def test_options_from_params_kind_outside_kinds():
    with pytest.raises(ValueError):
        options_from_params("youtube", {"platform": "youtube", "kind": "image"})


@pytest.mark.parametrize("name,kind", CASES, ids=IDS)
def test_defaults_round_trip_through_normalize_options(name, kind, monkeypatch):
    monkeypatch.setattr(settings, "TIKTOK_PHOTOS", True)
    params = {**_defaults(name, kind), **WITHOUT_DEFAULT.get(name, {})}
    _check(params)
    adapter = platforms.get(name)
    options = options_from_params(name, params)
    normalized = adapter.normalize_options(ACC, options, POST_TITLE, POST_CAPTION)
    assert adapter.kind_refused(ACC, kind, normalized) is None


# --------------------------------------------------------------------------
# Contrôle des paramètres d'un bloc
# --------------------------------------------------------------------------

def test_direct_tiktok_is_refused():
    detail = _refused({"platform": "tiktok", "kind": "video", "tiktok_mode": "direct"})
    assert detail["code"] == "enum" and detail["path"] == f"{PATH}.tiktok_mode"


def test_draft_tiktok_needs_no_privacy():
    _check({"platform": "tiktok", "kind": "video", "tiktok_mode": "draft"})


def test_tiktok_without_mode_is_refused():
    detail = _refused({"platform": "tiktok", "kind": "video", "tiktok_title": "Bonjour"})
    assert detail["code"] == "required" and detail["path"] == f"{PATH}.tiktok_mode"


def test_facebook_video_without_format_is_refused():
    detail = _refused({"platform": "facebook", "kind": "video"})
    assert detail["code"] == "required" and detail["path"] == f"{PATH}.facebook_format"
    _check({"platform": "facebook", "kind": "text"})


def test_youtube_privacy_out_of_enum_is_refused():
    detail = _refused({"platform": "youtube", "kind": "video", "youtube_made_for_kids": False,
                       "youtube_privacy_status": "secret"})
    assert detail["code"] == "enum" and detail["path"] == f"{PATH}.youtube_privacy_status"


def test_instagram_caption_accepts_a_variable():
    _check({"platform": "instagram", "kind": "video", "instagram_caption": "{{trigger.post.title}}"})


def test_options_of_another_platform_are_not_checked():
    _check({"platform": "tiktok", "kind": "video", "tiktok_mode": "draft", "tiktok_title": "Bonjour",
            "youtube_privacy_status": "secret", "youtube_title": 42})
