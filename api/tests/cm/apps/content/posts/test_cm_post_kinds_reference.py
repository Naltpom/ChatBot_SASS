"""Référentiel des types de publication (shared/cm-core/apps/content/composer/post-kinds.ts) comparé à l'API : types que POST /posts accepte,
plateformes de chaque type (`platforms.kind_platforms()`) et chaque limite chiffrée, constante par constante. Un écart
fait échouer ce test en nommant le type, la plateforme et la limite. Sans base de données."""
import json
import re
import sys
import typing
from pathlib import Path

import pytest

from src.core.config import Settings, settings
from src.cm.apps.content.posts.schemas import PostIn
from src.services import cm_podcast as pod
from src.cm.apps.content.posts import service as cm_posts
from src.services import cm_service as cm
from src.cm.apps.content.post_uploads import limits as upload_limits
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import linkedin_service as li
from src.cm import platforms
from src.services import threads_service as th
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.cm.platforms import podcast as pod_adapter
from helpers.paths import ROOT

ROOT = ROOT
REFERENCE_TS = ROOT / "shared/cm-core/apps/content/composer/post-kinds.ts"
REFERENCE = REFERENCE_TS.relative_to(ROOT)
GLOBAL = ("*", "*")
FIX = f"corrigez la ligne de {REFERENCE}, puis `node shared/sync.mjs`"

# Noms de formats affichés par le référentiel → type MIME contrôlé par l'API.
FORMAT_MIME = {
    "MP4": "video/mp4", "MOV": "video/quicktime", "WebM": "video/webm",
    "JPEG": "image/jpeg", "PNG": "image/png", "WebP": "image/webp", "GIF": "image/gif",
    "PDF": "application/pdf", "MP3": "audio/mpeg", "M4A": "audio/x-m4a",
}


def _block(name: str, text: str | None = None) -> list[dict]:
    """Bloc JSON `name` du référentiel : une ligne par entrée, entre `// <name>:debut` et `// <name>:fin`."""
    text = REFERENCE_TS.read_text() if text is None else text
    start, end = f"// {name}:debut", f"// {name}:fin"
    assert start in text and end in text, f"marqueurs {start} / {end} introuvables dans {REFERENCE}"
    block = text.split(start, 1)[1].split(end, 1)[0]
    rows = []
    for n, line in enumerate((x.strip() for x in block.splitlines()), 1):
        if not line:
            continue
        try:
            rows.append(json.loads(line.rstrip(",")))
        except json.JSONDecodeError as e:
            pytest.fail(f"{REFERENCE}, bloc {name}, ligne {n} : JSON invalide ({e}) : {line[:80]}")
    return rows


def _limit_keys() -> list[str]:
    text = REFERENCE_TS.read_text()
    m = re.search(r"export const LIMIT_KEYS = \[(.*?)\] as const", text, re.S)
    assert m, f"LIMIT_KEYS introuvable dans {REFERENCE}"
    return re.findall(r"'(\w+)'", m.group(1))


def _accepted_kinds() -> tuple[str, ...]:
    return typing.get_args(PostIn.model_fields["kind"].annotation)


def _thread_suites_min() -> int:
    """Plus petit nombre de suites accepté par l'adaptateur Threads (borne écrite dans `_thread_refused`)."""
    adapter = platforms.get("threads")
    return next(n for n in range(th.THREAD_MAX + 1)
                if adapter._thread_refused({"thread": ["suite"] * n, "text": "premier post"}) is None)


def _mimes(*sets) -> tuple[set, str]:
    return set().union(*sets), "types MIME de l'API"


def _carousel(name: str, image_mime: set, video_mime: set) -> dict:
    a = platforms.get(name)
    return {"formats": _mimes(image_mime, video_mime if a.carousel_videos else set()),
            "items": ([cm_posts.CAROUSEL_MIN, a.carousel_max], f"cm_posts.CAROUSEL_MIN, {name} carousel_max"),
            "items_videos": (a.carousel_videos, f"{name} carousel_videos"),
            "image_max_bytes": (a.image_max_bytes(), f"{name} image_max_bytes()")}


def _image(name: str, image_mime: set) -> dict:
    return {"formats": _mimes(image_mime),
            "image_max_bytes": (platforms.get(name).image_max_bytes(), f"{name} image_max_bytes()")}


def _tiktok_limits() -> dict:
    return {("video", "tiktok"): {"formats": _mimes(tt.ALLOWED_MIME),
                                  "duration_sec": (tt.MAX_DURATION_SEC, "tiktok_service.MAX_DURATION_SEC"),
                                  "max_bytes": (upload_limits.network_max_bytes("tiktok"),
                                                "cm_upload_limits.network_max_bytes('tiktok')")},
            ("image", "tiktok"): _image("tiktok", tt.PHOTO_MIME),
            ("carousel", "tiktok"): _carousel("tiktok", tt.PHOTO_MIME, tt.ALLOWED_MIME)}


def _youtube_limits() -> dict:
    return {("video", "youtube"): {"formats": _mimes(yt.ALLOWED_MIME),
                                   "short_max_sec": (yt.MAX_DURATION_SEC, "youtube_service.MAX_DURATION_SEC"),
                                   "duration_sec": (yt.LONG_MAX_DURATION_SEC, "youtube_service.LONG_MAX_DURATION_SEC"),
                                   "unverified_max_sec": (yt.UNVERIFIED_MAX_SEC, "youtube_service.UNVERIFIED_MAX_SEC"),
                                   "max_bytes": (upload_limits.network_max_bytes("youtube"),
                                                 "cm_upload_limits.network_max_bytes('youtube')")}}


def _instagram_limits() -> dict:
    return {
        ("video", "instagram"): {"formats": _mimes(ig.ALLOWED_MIME),
                                 "duration_sec": ([ig.MIN_DURATION_SEC, ig.MAX_DURATION_SEC],
                                                  "instagram_service.MIN_DURATION_SEC, MAX_DURATION_SEC"),
                                 "max_bytes": (ig.MAX_VIDEO_SIZE, "instagram_service.MAX_VIDEO_SIZE")},
        ("image", "instagram"): _image("instagram", ig.IMAGE_MIME),
        ("carousel", "instagram"): _carousel("instagram", ig.IMAGE_MIME, ig.ALLOWED_MIME),
        ("story", "instagram"): {"formats": _mimes(ig.IMAGE_MIME, ig.ALLOWED_MIME),
                                 "duration_sec": ([ig.STORY_MIN_SEC, ig.STORY_MAX_SEC],
                                                  "instagram_service.STORY_MIN_SEC, STORY_MAX_SEC"),
                                 "max_bytes": (ig.STORY_MAX_VIDEO_SIZE, "instagram_service.STORY_MAX_VIDEO_SIZE"),
                                 "image_max_bytes": (platforms.get("instagram").image_max_bytes(),
                                                     "instagram image_max_bytes()")},
    }


def _threads_limits() -> dict:
    return {
        ("video", "threads"): {"formats": _mimes(th.ALLOWED_MIME),
                               "duration_sec": (th.MAX_DURATION_SEC, "threads_service.MAX_DURATION_SEC"),
                               "max_bytes": (th.MAX_VIDEO_SIZE, "threads_service.MAX_VIDEO_SIZE")},
        ("image", "threads"): _image("threads", th.IMAGE_MIME),
        ("text", "threads"): {"chars": (th.TEXT_MAX, "threads_service.TEXT_MAX")},
        ("carousel", "threads"): _carousel("threads", th.IMAGE_MIME, th.ALLOWED_MIME),
        ("poll", "threads"): {"chars": (th.TEXT_MAX, "threads_service.TEXT_MAX"),
                              "choices": ([th.POLL_CHOICES_MIN, th.POLL_CHOICES_MAX],
                                          "threads_service.POLL_CHOICES_MIN, POLL_CHOICES_MAX"),
                              "choice_bytes": (th.POLL_CHOICE_MAX, "threads_service.POLL_CHOICE_MAX")},
        ("long_text", "threads"): {"chars": (th.LONG_TEXT_MAX, "threads_service.LONG_TEXT_MAX")},
        ("thread", "threads"): {"chars": (th.TEXT_MAX, "threads_service.TEXT_MAX"),
                                "suites": ([_thread_suites_min(), th.THREAD_MAX],
                                           "minimum de Threads._thread_refused, threads_service.THREAD_MAX")},
    }


def _facebook_limits() -> dict:
    return {
        ("video", "facebook"): {"formats": _mimes(fb.ALLOWED_MIME),
                                "reel_max_sec": (fb.REEL_MAX_SEC, "facebook_service.REEL_MAX_SEC"),
                                "duration_sec": (fb.MAX_DURATION_SEC, "facebook_service.MAX_DURATION_SEC"),
                                "max_bytes": (fb.MAX_VIDEO_SIZE, "facebook_service.MAX_VIDEO_SIZE")},
        ("image", "facebook"): _image("facebook", fb.IMAGE_MIME),
        ("text", "facebook"): {"chars": (fb.DESCRIPTION_MAX, "facebook_service.DESCRIPTION_MAX")},
        ("carousel", "facebook"): _carousel("facebook", fb.IMAGE_MIME, fb.ALLOWED_MIME),
        ("story", "facebook"): {"formats": _mimes(fb.IMAGE_MIME, fb.ALLOWED_MIME),
                                "duration_sec": ([fb.STORY_MIN_SEC, fb.STORY_MAX_SEC],
                                                 "facebook_service.STORY_MIN_SEC, STORY_MAX_SEC"),
                                "max_bytes": (fb.MAX_VIDEO_SIZE, "facebook_service.MAX_VIDEO_SIZE"),
                                "image_max_bytes": (platforms.get("facebook").image_max_bytes(),
                                                    "facebook image_max_bytes()")},
    }


def _podcast_limits() -> dict:
    min_duration = ([pod_adapter.MIN_DURATION_SEC, None], "platforms/podcast.MIN_DURATION_SEC")
    return {("video", "podcast"): {"formats": _mimes(set(pod_adapter.VIDEO_MIME)), "duration_sec": min_duration},
            ("audio", "podcast"): {"formats": _mimes(set(pod.AUDIO_EXT)), "duration_sec": min_duration}}


def _linkedin_limits() -> dict:
    return {
        ("video", "linkedin"): {"formats": _mimes(li.VIDEO_MIME),
                                "duration_sec": ([li.MIN_VIDEO_SEC, li.MAX_VIDEO_SEC],
                                                 "linkedin_service.MIN_VIDEO_SEC, MAX_VIDEO_SEC"),
                                "max_bytes": ([li.MIN_VIDEO_SIZE, li.MAX_VIDEO_SIZE],
                                              "linkedin_service.MIN_VIDEO_SIZE, MAX_VIDEO_SIZE")},
        ("image", "linkedin"): _image("linkedin", li.IMAGE_MIME),
        ("text", "linkedin"): {"chars": (li.TEXT_MAX, "linkedin_service.TEXT_MAX")},
        ("carousel", "linkedin"): _carousel("linkedin", li.IMAGE_MIME, li.VIDEO_MIME),
        ("poll", "linkedin"): {"chars": (li.POLL_QUESTION_MAX, "linkedin_service.POLL_QUESTION_MAX"),
                               "choices": ([li.POLL_CHOICES_MIN, li.POLL_CHOICES_MAX],
                                           "linkedin_service.POLL_CHOICES_MIN, POLL_CHOICES_MAX")},
        ("document", "linkedin"): {"formats": _mimes(li.DOCUMENT_MIME),
                                   "max_bytes": (li.MAX_DOCUMENT_SIZE, "linkedin_service.MAX_DOCUMENT_SIZE"),
                                   "pages": (li.MAX_DOCUMENT_PAGES, "linkedin_service.MAX_DOCUMENT_PAGES")},
    }


def _expected() -> dict[tuple[str, str], dict[str, tuple[object, str]]]:
    """Limites de l'API par couple (type, plateforme) : {clé : (valeur, constante d'où elle vient)}. Lu à chaque appel,
    pour qu'une constante modifiée (monkeypatch) se voie."""
    return {GLOBAL: {"max_bytes": (cm.max_upload_bytes(), "Settings.CM_MAX_UPLOAD_MB")},
            **_tiktok_limits(), **_youtube_limits(), **_instagram_limits(), **_threads_limits(),
            **_facebook_limits(), **_podcast_limits(), **_linkedin_limits()}


def _kind_problems(rows: list[dict], accepted: tuple[str, ...], kind_platforms: dict) -> list[str]:
    """Une ligne POST_KINDS, avec libellé et description, par type que POST /posts accepte et qu'une plateforme ouvre."""
    wanted = [k for k in accepted if kind_platforms.get(k)]
    by_kind = {r.get("kind"): r for r in rows}
    problems = [f"{k} : type accepté par POST /posts sur {', '.join(kind_platforms[k])}, sans ligne dans le bloc "
                f"POST_KINDS de {REFERENCE} ; ajoutez-la avec libellé et description (et leur anglais dans "
                "cm/src/lib/i18n/en/post-kinds.ts, mobile/src/lib/i18n/en/post-kinds.ts)" for k in wanted if k not in by_kind]
    problems += [f"{k} : ligne du bloc POST_KINDS sans type correspondant dans l'API ; retirez-la" for k in by_kind
                 if k not in wanted]
    for k, r in by_kind.items():
        for field in ("label", "description"):
            if not str(r.get(field) or "").strip():
                problems.append(f"{k} : {field} vide dans le bloc POST_KINDS de {REFERENCE}")
    return problems


def _pair_problems(rules: list[dict], kind_platforms: dict) -> list[str]:
    """Une ligne POST_KIND_RULES par couple (type, plateforme) de `platforms.kind_platforms()`, et rien d'autre."""
    api = {(k, p) for k, ps in kind_platforms.items() for p in ps}
    ref = {(r["kind"], r["platform"]) for r in rules} - {GLOBAL}
    problems = [f"{k}/{p} : plateforme qui accepte ce type dans l'API (kinds de l'adaptateur), sans ligne dans le "
                f"bloc POST_KIND_RULES ; ajoutez-la avec ses limites et leur correspondance dans _expected"
                for k, p in sorted(api - ref)]
    problems += [f"{k}/{p} : ligne du bloc POST_KIND_RULES, mais l'API n'accepte pas ce type sur cette plateforme ; "
                 "retirez-la" for k, p in sorted(ref - api)]
    if GLOBAL not in {(r["kind"], r["platform"]) for r in rules}:
        problems.append("ligne globale « * » absente du bloc POST_KIND_RULES (taille d'un fichier envoyé à cm)")
    return problems


def _same(key: str, ref, api) -> bool:
    if key == "formats":
        return isinstance(ref, list) and {FORMAT_MIME.get(f, f"?{f}") for f in ref} == set(api)
    return ref == api


def _limit_problems(rules: list[dict], expected: dict) -> list[str]:
    """Chaque limite du référentiel égale à sa constante de l'API ; aucune clé sans correspondance dans `_expected`."""
    problems = []
    for r in rules:
        pair = (r["kind"], r["platform"])
        name = "ligne globale" if pair == GLOBAL else f"{pair[0]}/{pair[1]}"
        limits = r.get("limits") or {}
        want = expected.get(pair)
        if want is None:
            if limits:
                problems.append(f"{name} : couple sans correspondance dans _expected de {Path(__file__).name} ; "
                                "ajoutez ses constantes de l'API")
            continue
        for key, value in limits.items():
            if key not in want:
                problems.append(f"{name} : limite {key} sans correspondance dans ce test ; ajoutez sa constante de "
                                f"l'API à _expected de {Path(__file__).name}")
            elif not _same(key, value, want[key][0]):
                api, source = want[key]
                shown = sorted(api) if key == "formats" else api
                problems.append(f"{name} : {key} vaut {value} dans {REFERENCE}, {shown} dans l'API ({source}) ; {FIX}")
        for key in want:
            if key not in limits:
                problems.append(f"{name} : limite {key} de l'API ({want[key][1]}) absente du référentiel ; {FIX}")
        problems += [f"{name} : format {f} sans type MIME dans FORMAT_MIME de {Path(__file__).name}"
                     for f in limits.get("formats") or [] if f not in FORMAT_MIME]
    return problems


def _key_problems(limit_keys: list[str], expected: dict) -> list[str]:
    handled = {k for limits in expected.values() for k in limits}
    return [f"clé de limite {k} (LIMIT_KEYS de {REFERENCE}) sans correspondance dans ce test ; ajoutez sa constante "
            f"de l'API à _expected de {Path(__file__).name}" for k in limit_keys if k not in handled]


@pytest.fixture(autouse=True)
def default_upload_settings(monkeypatch):
    """Tailles d'envoi des réglages par défaut : le référentiel décrit la production, pas un .env local."""
    for name in ("CM_MAX_UPLOAD_MB", "CM_DIRECT_MAX_UPLOAD_MB"):
        monkeypatch.setattr(settings, name, Settings.model_fields[name].default)


def _all_problems() -> list[str]:
    kinds, rules, expected = _block("POST_KINDS"), _block("POST_KIND_RULES"), _expected()
    kp = platforms.kind_platforms()
    return (_kind_problems(kinds, _accepted_kinds(), kp) + _pair_problems(rules, kp)
            + _limit_problems(rules, expected) + _key_problems(_limit_keys(), expected))


def test_reference_matches_api():
    problems = _all_problems()
    assert not problems, f"{REFERENCE} ne suit plus l'API :\n" + "\n".join(f"  - {p}" for p in problems)


def test_reference_rules_are_well_formed():
    rules = _block("POST_KIND_RULES")
    pairs = [(r.get("kind"), r.get("platform")) for r in rules]
    assert len(pairs) == len(set(pairs)), f"couple en double dans le bloc POST_KIND_RULES de {REFERENCE}"
    for r in rules:
        assert set(r) <= {"kind", "platform", "limits", "by_account", "notes"}, f"{r.get('kind')}/{r.get('platform')}"
        assert isinstance(r.get("limits"), dict), f"{r.get('kind')}/{r.get('platform')} : limits attendu"


def test_thread_suites_minimum_read_from_adapter():
    assert _thread_suites_min() == 1


def test_changed_youtube_short_limit_is_reported(monkeypatch):
    monkeypatch.setattr(yt, "MAX_DURATION_SEC", yt.MAX_DURATION_SEC + 60)
    problems = _all_problems()
    assert any("video/youtube" in p and "short_max_sec" in p and "youtube_service.MAX_DURATION_SEC" in p
               for p in problems), problems


def test_empty_description_is_reported():
    rows = [dict(r, description="") if r["kind"] == "poll" else r for r in _block("POST_KINDS")]
    problems = _kind_problems(rows, _accepted_kinds(), platforms.kind_platforms())
    assert any(p.startswith("poll : description vide") for p in problems), problems


def test_kind_added_to_an_adapter_is_reported(monkeypatch):
    youtube = type(platforms.get("youtube"))
    monkeypatch.setattr(youtube, "kinds", (*youtube.kinds, "image"))
    problems = _all_problems()
    assert any(p.startswith("image/youtube :") and "POST_KIND_RULES" in p for p in problems), problems


def test_pair_without_expected_limits_is_reported(monkeypatch):
    youtube = type(platforms.get("youtube"))
    monkeypatch.setattr(youtube, "kinds", (*youtube.kinds, "image"))
    block = _block

    def with_line(name: str, text: str | None = None) -> list[dict]:
        rows = block(name, text)
        if name == "POST_KIND_RULES":
            rows.append({"kind": "image", "platform": "youtube", "limits": {"formats": ["JPEG"]}})
        return rows

    monkeypatch.setattr(sys.modules[__name__], "_block", with_line)
    problems = _all_problems()
    assert not any("POST_KIND_RULES" in p for p in problems if p.startswith("image/youtube")), problems
    assert any(p.startswith("image/youtube : couple sans correspondance dans _expected") for p in problems), problems


def test_new_accepted_kind_without_line_is_reported():
    kp = {**platforms.kind_platforms(), "reel": ("instagram",)}
    problems = _kind_problems(_block("POST_KINDS"), (*_accepted_kinds(), "reel"), kp)
    assert any(p.startswith("reel :") and "POST_KINDS" in p for p in problems), problems


def test_limit_key_without_match_is_reported():
    rules = [dict(r, limits={**r["limits"], "fps": 30}) if (r["kind"], r["platform"]) == ("video", "tiktok") else r
             for r in _block("POST_KIND_RULES")]
    problems = _limit_problems(rules, _expected())
    assert any(p.startswith("video/tiktok : limite fps sans correspondance") for p in problems), problems
    keys = _key_problems([*_limit_keys(), "fps"], _expected())
    assert len(keys) == 1 and keys[0].startswith("clé de limite fps"), keys


def test_changed_format_is_reported(monkeypatch):
    monkeypatch.setattr(th, "IMAGE_MIME", {*th.IMAGE_MIME, "image/webp"})
    problems = _all_problems()
    assert any(p.startswith("image/threads : formats") for p in problems), problems


def test_changed_tiktok_size_limit_is_reported(monkeypatch):
    monkeypatch.setattr(tt, "MAX_VIDEO_SIZE", tt.MAX_VIDEO_SIZE - 1)
    problems = _all_problems()
    assert any(p.startswith("video/tiktok : max_bytes") and "network_max_bytes('tiktok')" in p
               for p in problems), problems


def test_youtube_size_follows_direct_guard(monkeypatch):
    monkeypatch.setattr(settings, "CM_DIRECT_MAX_UPLOAD_MB", 2048)
    problems = _all_problems()
    assert any(p.startswith("video/youtube : max_bytes") and "2147483648 dans l'API" in p for p in problems), problems
