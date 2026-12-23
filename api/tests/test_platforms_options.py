"""Schéma des options d'une cible par plateforme et par nature (`PlatformAdapter.options_schema`) : contrôle du
sous-ensemble des paramètres de brique, natures refusées, cohérence avec `normalize_options`, contenu attendu."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.i18n import tr
from src.models.cm import IG_MODE_API
from src.services import cm_bricks
from src.cm import platforms
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.services.cm_bricks_check import check
from src.cm.platforms import base
from src.cm.platforms import youtube_options as yt_options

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
SAMPLES = {("youtube", "default_language"): "pt-BR", ("youtube", "default_audio_language"): "en",
           ("youtube", "recording_date"): "2026-11-30", ("threads", "link"): "https://example.com/a",
           ("youtube", "playlists"): [{"title": "Contes d'automne — contes en entier"}],
           ("facebook", "link"): "https://example.com/a", ("instagram", "collaborators"): ["compte.ami"]}

TOO_LONG = {
    ("tiktok", "title"): f"TikTok : légende trop longue ({tt.TITLE_MAX} caractères maximum).",
    ("youtube", "title"): yt.ERROR_MESSAGES["invalidTitle"],
    ("youtube", "description"): yt.ERROR_MESSAGES["invalidDescription"],
    ("youtube", "tags"): yt.ERROR_MESSAGES["invalidTags"],
    ("youtube", "first_comment"): "YouTube : premier commentaire trop long (10 000 caractères au plus).",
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
    ("youtube", "license"): "YouTube : licence inconnue.",
    ("instagram", "trial"): "Instagram : Reel d'essai « auto » ou « manual ».",
    ("threads", "reply_control"): "Threads : choix inconnu pour « qui peut répondre ».",
    ("facebook", "format"): "Facebook : format inconnu (« reel » ou « video »).",
    ("youtube", "format"): "YouTube : format inconnu (« short » ou « long »).",
}

# Écarts acceptés : le schéma ne sait pas exprimer la règle exacte de normalize_options ; chacun a son test plus bas.
EXCEPTIONS = {
    ("tiktok", "privacy_level"): "pas de contrôle d'enum : TikTok refuse à l'envoi une visibilité hors creator_info",
    ("tiktok", "title"): "longueur en UTF-16, contrôlée en publication directe seulement",
    ("youtube", "category_id"): "tout code de 1 à 3 chiffres est accepté",
    ("youtube", "description"): "longueur en octets UTF-8",
    ("youtube", "tags"): "longueur cumulée des mots-clés",
    ("youtube", "default_language"): "expression régulière de code de langue",
    ("youtube", "default_audio_language"): "expression régulière de code de langue",
    ("youtube", "recording_date"): "date AAAA-MM-JJ",
    ("youtube", "playlists"): "5 au plus, chacune par son id ou son titre",
    ("instagram", "collaborators"): "3 au plus",
    ("threads", "text"): "longueur comptée par threads_len (un emoji compte pour plusieurs)",
    ("threads", "alt_text"): "tronqué à 1000 caractères, jamais refusé",
    ("threads", "poll_choices"): "longueur comptée par threads_len, refusée par kind_refused",
    ("threads", "long_text"): "longueur comptée par threads_len, refusée par kind_refused",
    ("threads", "thread"): "longueur de chaque suite comptée par threads_len, refusée par kind_refused",
    ("tiktok", "cover_timestamp_ms"): "négatif ramené à 0",
    ("instagram", "thumb_offset_ms"): "négatif ramené à 0",
    ("threads", "topic_tag"): "50 caractères comptés après le retrait du « # » de tête",
}

EXPECTED_KEYS = {
    ("tiktok", "video"): {"mode", "title", "privacy_level", "allow_comment", "allow_duet", "allow_stitch",
                          "brand_organic", "brand_content", "fallback_draft", "is_aigc", "cover_timestamp_ms",
                          "cover_image"},
    ("tiktok", "image"): {"mode", "title", "privacy_level", "allow_comment", "brand_organic", "brand_content",
                          "fallback_draft", "is_aigc", "auto_add_music"},
    ("tiktok", "carousel"): {"mode", "title", "privacy_level", "allow_comment", "brand_organic", "brand_content",
                             "fallback_draft", "is_aigc", "auto_add_music"},
    ("youtube", "video"): {"title", "description", "tags", "privacy_status", "made_for_kids", "category_id",
                           "default_language", "default_audio_language", "license", "embeddable",
                           "public_stats_viewable", "recording_date", "paid_product_placement", "synthetic_media",
                           "notify_subscribers", "playlists", "first_comment", "format"},
    ("instagram", "video"): {"caption", "share_to_feed", "thumb_offset_ms", "collaborators", "trial"},
    ("instagram", "image"): {"caption", "collaborators"},
    ("instagram", "carousel"): {"caption", "collaborators"},
    ("instagram", "story"): set(),
    ("threads", "video"): {"text", "reply_control", "topic_tag", "crossreshare_to_ig", "alt_text"},
    ("threads", "image"): {"text", "reply_control", "topic_tag", "crossreshare_to_ig", "alt_text"},
    ("threads", "text"): {"text", "reply_control", "topic_tag", "crossreshare_to_ig", "link"},
    ("threads", "carousel"): {"text", "reply_control", "topic_tag", "crossreshare_to_ig"},
    ("threads", "poll"): {"text", "reply_control", "topic_tag", "crossreshare_to_ig", "poll_choices"},
    ("threads", "long_text"): {"text", "reply_control", "topic_tag", "crossreshare_to_ig", "long_text"},
    ("threads", "thread"): {"text", "reply_control", "topic_tag", "crossreshare_to_ig", "thread"},
    ("facebook", "video"): {"description", "format", "title"},
    ("facebook", "image"): {"description"},
    ("facebook", "text"): {"description", "link"},
    ("facebook", "carousel"): {"description"},
    ("facebook", "story"): set(),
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
    shown = {k: v[0] if isinstance(v, list) else v for k, v in s.get("x-show-if", {}).items()}
    return {**BASE_OPTIONS[name], **shown, **extra}


def _absent_kind(adapter) -> str:
    return next(k for k in (*base.KNOWN_KINDS, "audio", "inconnue") if k not in adapter.kinds)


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
        assert base.PlatformAdapter.options_schema(adapter, adapter.kinds[0]) == \
            {"type": "object", "properties": {}, "required": []}
        with pytest.raises(ValueError):
            base.PlatformAdapter.options_schema(adapter, _absent_kind(adapter))


def test_keys_by_platform_and_kind():
    assert set(EXPECTED_KEYS) == set(CASES)
    for name, kind in CASES:
        assert set(_props(name, kind)) == EXPECTED_KEYS[(name, kind)], (name, kind)


# --------------------------------------------------------------------------
# Natures hors de kinds
# --------------------------------------------------------------------------

def test_tiktok_audio_refused():
    with pytest.raises(ValueError):
        platforms.get("tiktok").options_schema("audio")


@pytest.mark.parametrize("name", NAMES)
def test_kind_outside_kinds_refused(name):
    adapter = platforms.get(name)
    others = [k for k in (*base.KNOWN_KINDS, "audio", "inconnue") if k not in adapter.kinds]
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
    if "maxLength" in s and (name, key) not in (("threads", "alt_text"), ("threads", "long_text")):
        assert _refused(name, _with(name, s, **{key: "a" * (s["maxLength"] + 1)})) == TOO_LONG[(name, key)]
    item_max = s.get("items", {}).get("maxLength")
    if item_max is not None and (name, key) not in (("threads", "poll_choices"), ("threads", "thread")):
        assert _refused(name, _with(name, s, **{key: ["a" * (item_max + 1)]})) == TOO_LONG[(name, key)]
    if "enum" in s and (name, key) != ("tiktok", "privacy_level"):
        assert _refused(name, _with(name, s, **{key: "hors_liste"})) == OUT_OF_ENUM[(name, key)]
    if "minimum" in s:
        assert (name, key) in EXCEPTIONS
        assert _normalize(name, _with(name, s, **{key: s["minimum"] - 1}))[key] == s["minimum"]


def test_constraint_tables_cover_schema():
    too_long = {(n, k) for n, k in OPTION_CASES
                if "maxLength" in (s := _schema_of(n, k)) or "maxLength" in s.get("items", {})}
    assert too_long - {("threads", "alt_text"), ("threads", "poll_choices"), ("threads", "long_text"),
                       ("threads", "thread")} == set(TOO_LONG)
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
    for key in ("default_language", "default_audio_language"):
        assert _refused("youtube", {"made_for_kids": False, key: "français"}) == \
            "YouTube : langue invalide (code comme « fr », « en » ou « pt-BR »)."


@pytest.mark.parametrize("value", ["30/11/2026", "2026-02-30", "20261130", "2026-11-30x"])
def test_exception_youtube_recording_date_format(value):
    assert _refused("youtube", {"made_for_kids": False, "recording_date": value}) == \
        "YouTube : date d'enregistrement invalide (AAAA-MM-JJ)."


def test_exception_youtube_recording_date_keeps_the_day():
    assert _normalize("youtube", {"made_for_kids": False, "recording_date": "2026-11-30T08:00:00Z"})[
        "recording_date"] == "2026-11-30"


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


def test_exception_threads_poll_choices_refused_by_kind_refused():
    item_max = _schema_of("threads", "poll_choices")["items"]["maxLength"]
    options = _normalize("threads", {"text": "Question ?", "poll_choices": ["a" * (item_max + 1), "b"]})
    assert platforms.get("threads").kind_refused(ACC, "poll", options) == \
        (f"Threads : choix du sondage trop long ({th.POLL_CHOICE_MAX} octets maximum : é, à comptent 2, ’ 3, "
         "un emoji 4 ou plus).")


def test_exception_threads_long_text_refused_by_kind_refused():
    max_len = _schema_of("threads", "long_text")["maxLength"]
    options = _normalize("threads", {"text": "Résumé", "long_text": "a" * (max_len + 1)})
    assert platforms.get("threads").kind_refused(ACC, "long_text", options) == \
        f"Threads : texte long trop long ({th.LONG_TEXT_MAX} caractères maximum, un emoji compte pour plusieurs)."


def test_exception_threads_thread_refused_by_kind_refused():
    item_max = _schema_of("threads", "thread")["items"]["maxLength"]
    options = _normalize("threads", {"text": "Premier post", "thread": ["a" * (item_max + 1)]})
    assert platforms.get("threads").kind_refused(ACC, "thread", options) == \
        f"Threads : suite du fil trop longue ({th.TEXT_MAX} caractères maximum, un emoji compte pour plusieurs)."


def test_exception_threads_topic_hash_not_counted():
    max_len = _schema_of("threads", "topic_tag")["maxLength"]
    assert _normalize("threads", {"topic_tag": "#" + "a" * (max_len - 1)})["topic_tag"] == "a" * (max_len - 1)
    assert _refused("threads", {"topic_tag": "a" * max_len}) == TOO_LONG[("threads", "topic_tag")]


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


def test_tiktok_no_precheck_and_direct_only():
    props = _props("tiktok", "video")
    assert not [k for k, s in props.items() if s["type"] == "boolean" and s.get("default") is True]
    for key in ("privacy_level", "brand_organic", "brand_content", "is_aigc", "fallback_draft", "cover_timestamp_ms",
                "cover_image",
                "allow_comment", "allow_duet", "allow_stitch"):
        assert props[key]["x-show-if"] == {"mode": "direct"}, key


def test_facebook_title_shown_for_classic_video():
    props = _props("facebook", "video")
    assert props["title"]["x-show-if"] == {"format": ["auto", "video"]}
    assert set(props["title"]["x-show-if"]["format"]) <= set(props["format"]["enum"])


def test_threads_reply_control_composer_order():
    s = _props("threads", "text")["reply_control"]
    assert s["enum"] == ["everyone", "followers_only", "accounts_you_follow", "mentioned_only",
                         "parent_post_author_only"]
    assert set(s["enum"]) == set(th.REPLY_CONTROL)


def test_youtube_made_for_kids_required():
    schema = platforms.get("youtube").options_schema("video")
    assert "default" not in schema["properties"]["made_for_kids"] and "made_for_kids" in schema["required"]


def test_youtube_schema_has_only_what_the_api_can_write():
    props = _props("youtube", "video")
    assert not {"age_restricted", "age_restriction", "comments", "comment_order", "premiere", "location",
                "recording_location", "localizations"} & set(props)
    assert props["category_id"]["enum"] == ["1", "2", "10", "15", "17", "19", "20", "22", "23", "24", "25", "26",
                                            "27", "28", "29"]
    assert props["license"]["enum"] == list(yt.LICENSES)


def test_youtube_empty_fields_from_the_client_fall_back():
    empty = {"title": None, "description": None, "default_language": None, "default_audio_language": None,
             "license": None, "embeddable": None, "public_stats_viewable": None, "recording_date": None,
             "paid_product_placement": None, "synthetic_media": None, "notify_subscribers": None,
             "privacy_status": None, "category_id": None, "made_for_kids": False}
    out = _normalize("youtube", empty)
    assert out["title"] == POST_TITLE and out["description"] == POST_CAPTION
    assert {k: out[k] for k in ("default_language", "default_audio_language", "license", "embeddable",
                                "public_stats_viewable", "recording_date", "paid_product_placement",
                                "synthetic_media", "notify_subscribers", "privacy_status", "category_id")} == {
        "default_language": None, "default_audio_language": None, "license": "youtube", "embeddable": True,
        "public_stats_viewable": True, "recording_date": None, "paid_product_placement": False,
        "synthetic_media": False, "notify_subscribers": True, "privacy_status": "public",
        "category_id": yt.DEFAULT_CATEGORY}
    assert _refused("youtube", {**empty, "made_for_kids": None}) == \
        "YouTube : indiquez si la vidéo est conçue pour les enfants."


def test_exception_youtube_playlists_by_id_or_title():
    out = _normalize("youtube", {"made_for_kids": False, "playlists": [
        {"id": " PLabcdefghijklmnop12 "}, {"title": " Contes "}, {"title": "contes"}, {"id": "PLabcdefghijklmnop12"}]})
    assert out["playlists"] == [{"id": "PLabcdefghijklmnop12"}, {"title": "Contes"}]
    assert _normalize("youtube", {"made_for_kids": False, "playlists": None})["playlists"] == []
    six = [{"title": f"Liste {i}"} for i in range(6)]
    assert _refused("youtube", {"made_for_kids": False, "playlists": six}) == "YouTube : 5 playlists au plus."
    for bad in (["Contes"], [{}], [{"id": "PL x"}], "Contes"):
        assert _refused("youtube", {"made_for_kids": False, "playlists": bad}) == \
            "YouTube : playlist invalide (son id ou son titre)."
    assert _refused("youtube", {"made_for_kids": False, "playlists": [{"title": "a" * 151}]}) == \
        "YouTube : titre de playlist trop long (150 caractères au plus)."


def test_youtube_first_comment_empty_is_none():
    assert _normalize("youtube", {"made_for_kids": False, "first_comment": "  "})["first_comment"] is None
    assert _normalize("youtube", {"made_for_kids": False, "first_comment": " Merci ! "})["first_comment"] == "Merci !"


@pytest.mark.parametrize("value,privacy,expected", [
    ("2027-03-01T20:30:00.000Z", "public", "2027-03-01T20:30:00Z"),
    ("2027-03-01T21:30:00+01:00", "public", "2027-03-01T20:30:00Z"),
    ("2027-03-01T20:30:00Z", "unlisted", None), (None, "public", None), ("", "public", None)])
def test_youtube_publish_at_kept_as_the_scheduled_choice(value, privacy, expected):
    out = _normalize("youtube", {"made_for_kids": False, "privacy_status": privacy, "publish_at": value})
    assert out.get("publish_at") == expected


@pytest.mark.parametrize("value,expected", [(None, None), ("", None), ("short", "short"), ("long", "long")])
def test_youtube_format_absent_means_by_duration(value, expected):
    assert _normalize("youtube", {"made_for_kids": False, "format": value})["format"] == expected
    assert "format" not in platforms.get("youtube").reusable_options


@pytest.mark.parametrize("fmt,duration,refusal", [
    ("short", 600, "YouTube : un Short dure 3 min au plus."), ("short", 180, None), (None, 600, None),
    ("long", 120, None)])
def test_youtube_short_over_three_minutes_refused(fmt, duration, refusal):
    assert platforms.get("youtube").video_refused(None, {"format": fmt}, duration) == refusal


def test_youtube_format_messages_are_translated():
    assert tr(yt_options.SHORT_TOO_LONG, "en") == "YouTube: a Short lasts 3 min max."
    assert tr(yt_options.BAD_FORMAT, "en") == "YouTube: unknown format (“short” or “long”)."


def test_youtube_publish_at_invalid():
    assert _refused("youtube", {"made_for_kids": False, "publish_at": "demain"}) == "YouTube : date de sortie invalide."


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


def test_tiktok_cover_image_only_in_direct_mode():
    assert _normalize("tiktok", {**BASE_OPTIONS["tiktok"], "cover_image": True})["cover_image"] is True
    assert _normalize("tiktok", {**BASE_OPTIONS["tiktok"]})["cover_image"] is False
    assert _normalize("tiktok", {"mode": "draft", "cover_image": True})["cover_image"] is False
