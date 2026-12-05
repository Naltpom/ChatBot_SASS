"""Schéma des options d'une cible par plateforme et par nature (`PlatformAdapter.options_schema`) : contrôle du
sous-ensemble des paramètres de brique, natures refusées, cohérence avec `normalize_options`, contenu attendu."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.models.cm import IG_MODE_API
from src.services import cm_bricks, platforms
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.services.cm_bricks_check import check
from src.services.platforms import base

ACC = SimpleNamespace(scopes="video.publish,video.upload", mode=IG_MODE_API, public_domain_only=False)
POST_TITLE, POST_CAPTION = "Titre de la publication", "Légende de la publication"
NAMES = ("tiktok", "youtube", "instagram", "threads", "facebook")
CASES = [(name, kind) for name in NAMES for kind in platforms.get(name).kinds]
IDS = [f"{name}-{kind}" for name, kind in CASES]

# Options obligatoires sans défaut : fournies pour que normalize_options accepte la cible.
BASE_OPTIONS = {
    "tiktok": {"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE"},
    "youtube": {"made_for_kids": False},
    "instagram": {}, "threads": {}, "facebook": {},
}

# Valeur d'essai valide pour les options texte dont le format est contraint.
SAMPLES = {("youtube", "default_language"): "pt-BR", ("threads", "link"): "https://example.com/a",
           ("facebook", "link"): "https://example.com/a", ("instagram", "collaborators"): ["compte.ami"]}

TOO_LONG = {
    ("tiktok", "title"): f"TikTok : légende trop longue ({tt.TITLE_MAX} caractères maximum).",
    ("youtube", "title"): yt.ERROR_MESSAGES["invalidTitle"],
    ("youtube", "description"): yt.ERROR_MESSAGES["invalidDescription"],
    ("youtube", "tags"): yt.ERROR_MESSAGES["invalidTags"],
    ("instagram", "caption"): f"Instagram : légende trop longue ({ig.CAPTION_MAX} caractères maximum).",
    ("threads", "text"): f"Threads : texte trop long ({th.TEXT_MAX} caractères maximum, un emoji compte pour plusieurs).",
    ("threads", "topic_tag"): "Threads : sujet invalide (50 caractères au plus, sans point ni « & »).",
    ("facebook", "description"): f"Facebook : description trop longue ({fb.DESCRIPTION_MAX} caractères maximum).",
    ("facebook", "title"): f"Facebook : titre trop long ({fb.TITLE_MAX} caractères maximum).",
}
OUT_OF_ENUM = {
    ("tiktok", "mode"): "TikTok : mode de publication inconnu.",
    ("youtube", "privacy_status"): "YouTube : visibilité inconnue.",
    ("youtube", "category_id"): yt.ERROR_MESSAGES["invalidCategoryId"],
    ("instagram", "trial"): "Instagram : Reel d'essai « auto » ou « manual ».",
    ("threads", "reply_control"): "Threads : choix inconnu pour « qui peut répondre ».",
    ("facebook", "format"): "Facebook : format inconnu (« reel » ou « video »).",
}

# Écarts acceptés : le schéma ne sait pas exprimer la règle exacte de normalize_options ; chacun a son test plus bas.
EXCEPTIONS = {
    ("tiktok", "privacy_level"): "pas de contrôle d'enum : TikTok refuse à l'envoi une visibilité hors creator_info",
    ("tiktok", "title"): "longueur en UTF-16, contrôlée en publication directe seulement",
    ("youtube", "category_id"): "tout code de 1 à 3 chiffres est accepté",
    ("youtube", "description"): "longueur en octets UTF-8",
    ("youtube", "tags"): "longueur cumulée des mots-clés",
    ("youtube", "default_language"): "expression régulière de code de langue",
    ("instagram", "collaborators"): "3 au plus",
    ("threads", "text"): "longueur comptée par threads_len (un emoji compte pour plusieurs)",
    ("threads", "alt_text"): "tronqué à 1000 caractères, jamais refusé",
    ("tiktok", "cover_timestamp_ms"): "négatif ramené à 0",
    ("instagram", "thumb_offset_ms"): "négatif ramené à 0",
}


def _normalize(name: str, options: dict) -> dict:
    return platforms.get(name).normalize_options(ACC, options, POST_TITLE, POST_CAPTION)


def _refused(name: str, options: dict) -> str:
    with pytest.raises(HTTPException) as e:
        _normalize(name, options)
    assert e.value.status_code == 400
    return e.value.detail


def _props(name: str, kind: str) -> dict:
    return platforms.get(name).options_schema(kind)["properties"]


def _options(name: str) -> list[tuple[str, dict]]:
    """Options de toutes les natures de la plateforme, une fois chacune."""
    seen: dict[str, dict] = {}
    for kind in platforms.get(name).kinds:
        for key, s in _props(name, kind).items():
            seen.setdefault(key, s)
    return list(seen.items())


def _with(name: str, s: dict, **extra) -> dict:
    """Options de base, plus ce qu'il faut pour que l'option soit montrée (`x-show-if`), plus `extra`."""
    return {**BASE_OPTIONS[name], **s.get("x-show-if", {}), **extra}


def _sample(name: str, key: str, s: dict):
    if (name, key) in SAMPLES:
        return SAMPLES[(name, key)]
    if "enum" in s:
        return next((v for v in reversed(s["enum"]) if v != s.get("default")), s["enum"][0])
    return {"boolean": not s.get("default", False), "integer": 1234, "array": ["essai"]}.get(s["type"], "Essai")


OPTION_CASES = [(name, key) for name in NAMES for key, _ in _options(name)]
OPTION_IDS = [f"{name}-{key}" for name, key in OPTION_CASES]


def _schema_of(name: str, key: str) -> dict:
    return dict(_options(name))[key]


# --------------------------------------------------------------------------
# Sous-ensemble des paramètres de brique
# --------------------------------------------------------------------------

@pytest.mark.parametrize("name,kind", CASES, ids=IDS)
def test_schema_passes_brick_check(name, kind):
    schema = platforms.get(name).options_schema(kind)
    assert schema["type"] == "object" and isinstance(schema["required"], list)
    brick = cm_bricks.Brick(
        key="test.options.schema", kind="action", version=1, provider="test",
        label="Options", label_en="Options", summary="options", summary_en="options",
        params=schema, outputs={})
    assert check(brick) == []
    for key, s in schema["properties"].items():
        assert s.get("title", "").strip() and s.get("title_en", "").strip(), key
        if "enum" in s:
            assert len(s["x-labels"]) == len(s["x-labels_en"]) == len(s["enum"]), key
            assert s.get("default", s["enum"][0]) in s["enum"], key


def test_fallback_is_empty():
    for adapter in platforms.ALL:
        assert base.PlatformAdapter.options_schema(adapter, adapter.kinds[0]) == {"type": "object", "properties": {}}
        with pytest.raises(ValueError):
            base.PlatformAdapter.options_schema(adapter, "audio")


# --------------------------------------------------------------------------
# Natures hors de kinds
# --------------------------------------------------------------------------

def test_tiktok_audio_refused():
    with pytest.raises(ValueError):
        platforms.get("tiktok").options_schema("audio")


@pytest.mark.parametrize("name", NAMES)
def test_kind_outside_kinds_refused(name):
    adapter = platforms.get(name)
    others = [k for k in (*base.KNOWN_KINDS, "audio") if k not in adapter.kinds]
    assert others
    for kind in others:
        with pytest.raises(ValueError):
            adapter.options_schema(kind)


# --------------------------------------------------------------------------
# Cohérence avec normalize_options
# --------------------------------------------------------------------------

@pytest.mark.parametrize("name,key", OPTION_CASES, ids=OPTION_IDS)
def test_option_is_read(name, key):
    s = _schema_of(name, key)
    value = _sample(name, key, s)
    assert _normalize(name, _with(name, s, **{key: value}))[key] == value


@pytest.mark.parametrize("name,key", OPTION_CASES, ids=OPTION_IDS)
def test_default_matches_normalize(name, key):
    s = _schema_of(name, key)
    if "default" not in s:
        return
    options = _with(name, s)
    options.pop(key, None)
    assert _normalize(name, options)[key] == s["default"]


@pytest.mark.parametrize("name,key", OPTION_CASES, ids=OPTION_IDS)
def test_every_enum_value_accepted(name, key):
    s = _schema_of(name, key)
    for value in s.get("enum", []):
        assert _normalize(name, _with(name, s, **{key: value}))[key] == value


@pytest.mark.parametrize("name,key", OPTION_CASES, ids=OPTION_IDS)
def test_constraints_refused_with_current_message(name, key):
    s = _schema_of(name, key)
    if "maxLength" in s and (name, key) != ("threads", "alt_text"):
        assert _refused(name, _with(name, s, **{key: "a" * (s["maxLength"] + 1)})) == TOO_LONG[(name, key)]
    item_max = s.get("items", {}).get("maxLength")
    if item_max is not None:
        assert _refused(name, _with(name, s, **{key: ["a" * (item_max + 1)]})) == TOO_LONG[(name, key)]
    if "enum" in s and (name, key) != ("tiktok", "privacy_level"):
        assert _refused(name, _with(name, s, **{key: "hors_liste"})) == OUT_OF_ENUM[(name, key)]
    if "minimum" in s:
        assert (name, key) in EXCEPTIONS
        assert _normalize(name, _with(name, s, **{key: s["minimum"] - 1}))[key] == s["minimum"]


def test_constraint_tables_cover_schema():
    too_long = {(n, k) for n, k in OPTION_CASES
                if "maxLength" in (s := _schema_of(n, k)) or "maxLength" in s.get("items", {})}
    assert too_long - {("threads", "alt_text")} == set(TOO_LONG)
    assert {(n, k) for n, k in OPTION_CASES if "enum" in _schema_of(n, k)} - {("tiktok", "privacy_level")} \
        == set(OUT_OF_ENUM)
    assert set(EXCEPTIONS) <= set(OPTION_CASES)


@pytest.mark.parametrize("name", NAMES)
def test_reusable_options_in_schema(name):
    assert set(platforms.get(name).reusable_options) <= {key for key, _ in _options(name)}


# Écarts acceptés, un par un.

def test_exception_tiktok_privacy_level_not_checked():
    assert _normalize("tiktok", {"mode": "direct", "privacy_level": "HORS"})["privacy_level"] == "HORS"


def test_exception_tiktok_title_utf16_direct_only():
    emoji = "😀" * (tt.TITLE_MAX // 2 + 1)
    assert len(emoji) <= tt.TITLE_MAX
    assert _refused("tiktok", {**BASE_OPTIONS["tiktok"], "title": emoji}) == TOO_LONG[("tiktok", "title")]
    long_title = "a" * (tt.TITLE_MAX + 1)
    assert _normalize("tiktok", {"mode": "draft", "title": long_title})["title"] == long_title


def test_exception_youtube_category_any_code():
    assert _normalize("youtube", {"made_for_kids": False, "category_id": "999"})["category_id"] == "999"


def test_exception_youtube_description_bytes():
    desc = "é" * (yt.DESCRIPTION_MAX_BYTES // 2 + 1)
    assert len(desc) <= yt.DESCRIPTION_MAX_BYTES
    assert _refused("youtube", {"made_for_kids": False, "description": desc}) == TOO_LONG[("youtube", "description")]


def test_exception_youtube_tags_total_length():
    half = "a" * (yt.TAGS_MAX // 2)
    assert _refused("youtube", {"made_for_kids": False, "tags": [half, half]}) == TOO_LONG[("youtube", "tags")]


def test_exception_youtube_language_pattern():
    assert _refused("youtube", {"made_for_kids": False, "default_language": "français"}) == \
        "YouTube : langue invalide (code comme « fr », « en » ou « pt-BR »)."


def test_exception_instagram_three_collaborators():
    assert _refused("instagram", {"collaborators": ["a1", "a2", "a3", "a4"]}) == \
        "Instagram : 3 collaborateurs au plus, nom d'utilisateur Instagram sans espace."


def test_exception_threads_text_emoji_length():
    emoji = "😀" * (th.TEXT_MAX // 4 + 1)
    assert len(emoji) <= th.TEXT_MAX
    assert _refused("threads", {"text": emoji}) == TOO_LONG[("threads", "text")]


def test_exception_threads_alt_text_truncated():
    max_len = _schema_of("threads", "alt_text")["maxLength"]
    assert _normalize("threads", {"alt_text": "a" * (max_len + 1)})["alt_text"] == "a" * max_len


def test_exception_negative_cover_is_zero():
    assert _normalize("tiktok", {**BASE_OPTIONS["tiktok"], "cover_timestamp_ms": -5})["cover_timestamp_ms"] == 0
    assert _normalize("instagram", {"thumb_offset_ms": -5})["thumb_offset_ms"] == 0


# --------------------------------------------------------------------------
# Contenu attendu
# --------------------------------------------------------------------------

def test_tiktok_privacy_level():
    schema = platforms.get("tiktok").options_schema("video")
    s = schema["properties"]["privacy_level"]
    assert s["enum"] == ["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY"]
    assert "default" not in s and "privacy_level" in schema["required"]
    assert s["x-show-if"] == {"mode": "direct"}


def test_youtube_made_for_kids_required():
    schema = platforms.get("youtube").options_schema("video")
    assert "default" not in schema["properties"]["made_for_kids"] and "made_for_kids" in schema["required"]


def test_instagram_trial_and_collaborators_by_kind():
    ig_adapter = platforms.get("instagram")
    for kind in ig_adapter.kinds:
        props = _props("instagram", kind)
        assert ("trial" in props) == (kind == "video")
        assert ("collaborators" in props) == (kind != "story")


@pytest.mark.parametrize("name,kind", CASES, ids=IDS)
def test_no_alias_keys(name, kind):
    props = _props(name, kind)
    assert "hashtags" not in props
    if name in ("tiktok", "threads", "facebook"):
        assert "caption" not in props
