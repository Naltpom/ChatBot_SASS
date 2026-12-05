"""Registre des briques (services/cm_bricks.py, contrôle dans services/cm_bricks_check.py) : découverte des modules de
services/bricks/, contrôle des briques, des annonces et des modèles, contrat d'exécution et sources de choix."""
import dataclasses
import sys
from datetime import timedelta

import pytest

from src.services import bricks as bricks_pkg
from src.models.cm_admin import CmFeatureDefault
from src.models.cm_events import CmEvent
from src.services import cm_bricks, cm_features, platforms
from src.services.cm_bricks_check import KEY_MAX, check, check_announcement, check_template
from src.services.platforms import base

TEST_MODULE = "chain_test_bricks"

# Un module de briques n'est importé qu'une fois : découvert ici, il garnit le vrai registre et non celui qu'un test
# remplace par monkeypatch.
cm_bricks.discover()


def _params(**props) -> dict:
    return {"type": "object", "properties": props}


BASE = cm_bricks.Brick(
    key="test.stream.online", kind="trigger", version=1, provider="test",
    label="Mon live démarre", label_en="My stream goes live",
    summary="quand {channels} passe en live", summary_en="when {channels} goes live",
    params={"type": "object", "required": ["channels"], "properties": {
        "channels": {"type": "array", "items": {"type": "integer"}, "x-source": "platforms"}}},
    outputs={"stream.url": "url", "started_at": "datetime"},
    source=cm_bricks.Outbox(),
)


def _reset(monkeypatch, discovered: bool) -> None:
    monkeypatch.setattr(cm_bricks, "_BRICKS", [])
    monkeypatch.setattr(cm_bricks, "_TEMPLATES", [])
    monkeypatch.setattr(cm_bricks, "_ANNOUNCED", {})
    monkeypatch.setattr(cm_bricks, "_SOURCES", {})
    monkeypatch.setattr(cm_bricks, "_FAILED", set())
    monkeypatch.setattr(cm_bricks, "_PRODUCERS", [cm_bricks._declared])
    monkeypatch.setattr(cm_bricks, "_discovered", discovered)
    monkeypatch.setattr(cm_bricks, "_feature_index", ((), {}))


def _test_keys(items) -> list[str]:
    return [i.key for i in items if i.key.startswith("test.")]


def _no_choices(db, tenant) -> list[dict]:
    return []


@pytest.fixture
def registry(monkeypatch):
    _reset(monkeypatch, True)
    cm_bricks.source("platforms", _no_choices)


@pytest.fixture
def extra_module(monkeypatch, tmp_path):
    """Ajoute au paquet services/bricks/ un module écrit par le test (contenu passé à la fonction rendue)."""
    name = f"{bricks_pkg.__name__}.{TEST_MODULE}"
    monkeypatch.setattr(bricks_pkg, "__path__", [*bricks_pkg.__path__, str(tmp_path)])

    def write(source: str) -> None:
        (tmp_path / f"{TEST_MODULE}.py").write_text(source, encoding="utf-8")

    yield write
    sys.modules.pop(name, None)


def test_every_discovered_brick_and_announcement_passes_check():
    cm_bricks.discover()
    for brick in cm_bricks.catalog():
        assert check(brick) == [], brick.key
    for a in cm_bricks.announced().values():
        assert check_announcement(a) == [], a.key


def test_base_brick_is_valid(registry):
    assert check(BASE) == []
    assert check(dataclasses.replace(BASE, cost=cm_bricks.Cost({"reply": 1, "claude_eur": 0.02}))) == []


def test_module_added_to_package_appears_in_catalog(registry, extra_module):
    extra_module(
        "from src.services import cm_bricks as b\n"
        "b.trigger('test.video.added', version=1, provider='test',\n"
        "    label='Nouvelle vidéo', label_en='New video',\n"
        "    summary='quand une vidéo arrive', summary_en='when a video arrives',\n"
        "    params={'type': 'object', 'properties': {}}, outputs={'video.id': 'video'},\n"
        "    source=b.Outbox())\n"
    )
    cm_bricks.discover()
    cm_bricks.discover()
    assert _test_keys(cm_bricks.catalog()) == ["test.video.added"]
    added = next(b for b in cm_bricks.catalog() if b.key == "test.video.added")
    assert check(added) == []


def test_broken_module_does_not_stop_discovery(registry, extra_module, caplog):
    extra_module("raise RuntimeError('cassé')\n")
    cm_bricks.discover()
    assert _test_keys(cm_bricks.catalog()) == []
    assert TEST_MODULE in caplog.text


def test_module_that_declares_then_raises_keeps_nothing(registry, extra_module, caplog):
    cm_bricks.announce("test.dm.send", "action", "test", "avant le module")
    extra_module(
        "from src.services import cm_bricks as b\n"
        "b.trigger('test.video.added', version=1, provider='test',\n"
        "    label='Nouvelle vidéo', label_en='New video', summary='quand', summary_en='when',\n"
        "    params={'type': 'object', 'properties': {}}, outputs={}, source=b.Outbox())\n"
        "b.announce('test.dm.send', 'action', 'test', 'écrasée par le module')\n"
        "b.announce('test.video.aged', 'trigger', 'test', 'à venir')\n"
        "b.template('test.catch_up', provider='test', jobs=('clipper',), title='t', title_en='t',\n"
        "    description='d', description_en='d', gain='g', gain_en='g',\n"
        "    definition={'trigger': {'key': 'test.video.aged', 'version': 1}})\n"
        "b.producer(lambda: [b.Brick(key='test.made.up', kind='condition', version=1, provider='test',\n"
        "    label='x', label_en='x', summary='x', summary_en='x', params={}, outputs={})])\n"
        "raise RuntimeError('cassé')\n"
    )
    cm_bricks.discover()
    cm_bricks.discover()
    assert _test_keys(cm_bricks.catalog()) == []
    assert _test_keys(cm_bricks.templates()) == []
    assert cm_bricks.announced()["test.dm.send"].reason == "avant le module"
    assert "test.video.aged" not in cm_bricks.announced()
    assert f"{bricks_pkg.__name__}.{TEST_MODULE}" in cm_bricks._FAILED
    assert len([r for r in caplog.records if TEST_MODULE in r.getMessage()]) == 1


def test_producer_adds_its_bricks_to_catalog(registry):
    cm_bricks.producer(lambda: [BASE])
    assert _test_keys(cm_bricks.catalog()) == [BASE.key]


def test_failing_producer_is_logged_and_skipped(registry, caplog):
    def broken():
        raise RuntimeError("registre externe injoignable")

    cm_bricks.producer(broken)
    cm_bricks.producer(lambda: [BASE])
    assert _test_keys(cm_bricks.catalog()) == [BASE.key]
    assert "broken" in caplog.text and "registre externe injoignable" in caplog.text


def test_private_module_is_not_discovered(registry, monkeypatch, tmp_path):
    name = "_chain_test_shared"
    (tmp_path / f"{name}.py").write_text("raise RuntimeError('importé à tort')\n", encoding="utf-8")
    monkeypatch.setattr(bricks_pkg, "__path__", [*bricks_pkg.__path__, str(tmp_path)])
    cm_bricks.discover()
    assert f"{bricks_pkg.__name__}.{name}" not in sys.modules
    assert not cm_bricks._FAILED


def test_brick_features_are_rebuilt_only_when_catalog_changes(registry):
    cm_bricks.producer(lambda: [BASE])
    first = cm_bricks._features()
    assert cm_bricks._features() is first
    assert cm_features.get(f"brick.{BASE.key}") is first[f"brick.{BASE.key}"]
    assert first[f"brick.{BASE.key}"].description == "Quand … passe en live"
    cm_bricks.producer(lambda: [dataclasses.replace(BASE, key="test.stream.offline")])
    assert set(cm_bricks._features()) == {f"brick.{BASE.key}", "brick.test.stream.offline"}


def test_catalog_discovers_lazily(monkeypatch, extra_module):
    _reset(monkeypatch, False)
    extra_module(
        "from src.services import cm_bricks as b\n"
        "b.condition('test.video.long', version=1, provider='test',\n"
        "    label='Vidéo longue', label_en='Long video', summary='si longue', summary_en='if long',\n"
        "    params={'type': 'object', 'properties': {}}, outputs={}, evaluate=lambda *a: True)\n"
    )
    assert _test_keys(cm_bricks.catalog()) == ["test.video.long"]


def test_duplicate_key_is_reported(registry):
    fields = {f.name: getattr(BASE, f.name) for f in dataclasses.fields(BASE) if f.name not in ("key", "kind")}
    cm_bricks.trigger(BASE.key, **fields)
    assert "clé en double" in check(dataclasses.replace(BASE))


def test_choices_extend_x_source(registry):
    params = _params(channels={"type": "array", "items": {"type": "integer"}, "x-source": "twitch.channels"})
    brick = dataclasses.replace(BASE, params=params, summary="quand {channels}", summary_en="when {channels}")
    assert any("x-source" in e for e in check(brick))
    assert check(dataclasses.replace(brick, choices={"twitch.channels": lambda *a: []})) == []


def test_check_ignores_available_and_usable_needs_run(registry):
    def never_called() -> bool:
        raise AssertionError("check ne doit pas appeler available()")

    action = dataclasses.replace(BASE, key="test.stream.start", kind="action", source=None, available=never_called)
    assert check(action) == []
    action = dataclasses.replace(action, available=lambda: True)
    assert not cm_bricks.usable(action)
    assert cm_bricks.usable(dataclasses.replace(action, run=lambda *a: None))
    assert not cm_bricks.usable(dataclasses.replace(action, run=lambda *a: None, available=lambda: False))
    assert cm_bricks.usable(BASE)


def test_key_too_long_for_feature_column_is_reported(registry):
    assert KEY_MAX == CmFeatureDefault.key.type.length - len(cm_bricks.FEATURE_PREFIX)
    fits = "test.stream." + "a" * (KEY_MAX - len("test.stream."))
    assert check(dataclasses.replace(BASE, key=fits)) == []
    errors = check(dataclasses.replace(BASE, key=fits + "a"))
    assert errors == [f"clé de {KEY_MAX + 1} caractères, {KEY_MAX} au plus (brick.<clé> doit tenir dans la colonne "
                      "key des fonctionnalités)"]
    a = cm_bricks.Announcement(key=fits + "a", kind="action", provider="test", reason="à venir")
    assert errors[0] in check_announcement(a)


def test_version_above_one_with_migrate_is_valid(registry):
    assert check(dataclasses.replace(BASE, version=2, migrate=lambda p, v: p)) == []


@pytest.mark.parametrize("changes,expected", [
    ({"key": "online"}, "clé hors du format"),
    ({"key": "other.stream.online"}, "clé hors du format"),
    ({"kind": "hook"}, "type 'hook' inconnu"),
    ({"version": 0}, "version invalide"),
    ({"version": 2}, "migrate manquant"),
    ({"effect": "boom"}, "effet 'boom' inconnu"),
    ({"label": " "}, "label vide"),
    ({"label_en": ""}, "label_en vide"),
    ({"summary": ""}, "summary vide"),
    ({"summary_en": "when {nope} goes live"}, "summary_en : variable {nope} absente"),
    ({"summary": "quand {nope}"}, "summary : variable {nope} absente"),
    ({"params": {"type": "array", "items": {"type": "string"}}}, "params : objet attendu"),
    ({"params": _params(channels={"type": "string", "pattern": "x"})}, "mot-clé pattern hors du sous-ensemble"),
    ({"params": _params(channels={"type": "date"})}, "params.channels : type 'date' inconnu"),
    ({"params": _params(channels={"type": "string", "enum": []})}, "enum vide"),
    ({"params": _params(channels={"type": "integer", "minimum": "1"})}, "minimum non numérique"),
    ({"params": _params(channels={"type": "integer", "minimum": 5, "maximum": 1})}, "minimum au-delà de maximum"),
    ({"params": _params(Channels={"type": "string"})}, "nom de paramètre 'Channels' invalide"),
    ({"params": _params(**{"my-param": {"type": "string"}})}, "nom de paramètre 'my-param' invalide"),
    ({"params": _params(channels={"type": "string", "maxLength": -1})}, "maxLength invalide"),
    ({"params": _params(channels={"type": "array"})}, "params.channels[] : schéma attendu"),
    ({"params": _params(channels={"type": "string", "items": {"type": "string"}})}, "items hors d'un tableau"),
    ({"params": _params(channels={"type": "string", "properties": {}})}, "properties ou required hors d'un objet"),
    ({"params": {**_params(channels={"type": "string"}), "required": ["zz"]}}, "required vise un paramètre absent"),
    ({"params": _params(channels={"type": "string", "x-source": "nope"})}, "x-source 'nope' inconnue"),
    ({"params": _params(channels={"type": "string", "x-show-if": {"zz": 1}})}, "x-show-if vise un paramètre absent"),
    ({"params": _params(channels={"type": "string", "x-kinds": {"tiktok": "video"}})}, "x-kinds invalide"),
    ({"outputs": {"stream.url": "date"}}, "sortie 'stream.url'"),
    ({"outputs": {"Stream URL": "url"}}, "sortie 'Stream URL'"),
    ({"cost": cm_bricks.Cost({"reply": -1})}, "coût négatif"),
    ({"cost": cm_bricks.Cost({"reply": "1"})}, "coût négatif ou non numérique"),
    ({"cost": {"reply": 1}}, "cost : Cost attendu"),
    ({"cost": cm_bricks.Cost({"tweet": 1})}, "ressource 'tweet' inconnue"),
    ({"source": None}, "source manquante pour un déclencheur"),
    ({"source": cm_bricks.Poll(every=timedelta(0), fn=lambda: None)}, "source Poll invalide"),
    ({"kind": "condition", "evaluate": lambda *a: True}, "source réservée aux déclencheurs"),
    ({"kind": "condition", "source": None}, "evaluate manquant pour une condition"),
])
def test_each_rule_reports_its_error(registry, changes, expected):
    errors = check(dataclasses.replace(BASE, **changes))
    assert any(expected in e for e in errors), errors


def _template(*block_keys: str, **changes) -> cm_bricks.Template:
    base = cm_bricks.Template(
        key="test.catch_up", provider="test", jobs=("video_creator", "agency"),
        title="Rattrapage", title_en="Catch-up",
        description="Ajoute TikTok aux vidéos qui marchent.", description_en="Adds TikTok to videos that do well.",
        gain="Plus de vues sans effort.", gain_en="More views with no effort.",
        definition={"trigger": {"key": block_keys[0], "version": 1, "params": {"channels": [1]}},
                    "steps": [{"key": k, "version": 1, "params": {"channels": cm_bricks.to_fill()}}
                              for k in block_keys[1:]]},
    )
    return dataclasses.replace(base, **changes)


def _declare(key: str, kind: str = "condition", **changes) -> None:
    fields = {f.name: getattr(BASE, f.name) for f in dataclasses.fields(BASE) if f.name not in ("key", "kind")}
    fields.update(provider=key.split(".")[0], source=None, evaluate=lambda *a: True, run=lambda *a: None)
    fields.update(changes)
    getattr(cm_bricks, kind)(key, **fields)


def test_every_discovered_template_passes_check():
    cm_bricks.discover()
    for t in cm_bricks.templates():
        assert check_template(t) == [], t.key


def test_template_from_added_module_appears(registry, extra_module):
    extra_module(
        "from src.services import cm_bricks as b\n"
        "b.announce('test.video.aged', 'trigger', 'test', 'relevé horaire à brancher')\n"
        "b.template('test.catch_up', provider='test', jobs=('clipper',),\n"
        "    title='Rattrapage', title_en='Catch-up', description='Ajoute TikTok.', description_en='Adds TikTok.',\n"
        "    gain='Plus de vues.', gain_en='More views.',\n"
        "    definition={'trigger': {'key': 'test.video.aged', 'version': 1, 'params': {}}})\n"
    )
    cm_bricks.discover()
    assert _test_keys(cm_bricks.templates()) == ["test.catch_up"]
    added = next(t for t in cm_bricks.templates() if t.key == "test.catch_up")
    assert check_template(added) == []


def test_template_bricks_skip_params():
    t = _template("test.video.aged", "test.post.add")
    t = dataclasses.replace(t, definition={**t.definition, "extra": [{"params": {"key": "x.y.z", "version": 1}}]})
    assert cm_bricks.template_bricks(t) == ["test.video.aged", "test.post.add"]


def test_template_missing_reasons(registry):
    _declare("test.video.aged", "trigger", source=cm_bricks.Outbox(), evaluate=None)
    _declare("test.likes.above")
    _declare("test.post.add", "action", evaluate=None)
    _declare("test.post.gone", "action", evaluate=None, available=lambda: False)
    _declare("test.post.norun", "action", evaluate=None, run=None)
    cm_bricks.announce("test.dm.send", "action", "test", "messages privés à extraire")
    t = _template("test.video.aged", "test.likes.above", "test.post.add", "test.dm.send", "test.nope.none",
                  "test.post.gone", "test.post.norun")

    assert cm_bricks.template_missing(t, {"test.video.aged", "test.likes.above"}) == [
        ("test.post.add", "cut"),
        ("test.dm.send", "announced"),
        ("test.nope.none", "absent"),
        ("test.post.gone", "absent"),
        ("test.post.norun", "absent"),
    ]
    assert cm_bricks.template_missing(t, cm_bricks.template_bricks(t)) == []


def test_template_check_accepts_declared_and_announced(registry):
    _declare("test.video.aged", "trigger", source=cm_bricks.Outbox(), evaluate=None)
    _declare("test.likes.above")
    cm_bricks.announce("test.dm.send", "action", "test", "messages privés à extraire")
    t = _template("test.video.aged", "test.likes.above", "test.dm.send")
    t = dataclasses.replace(t, definition={**t.definition, "conditions": [{"not": {
        "key": "test.likes.above", "version": 1, "params": {"channels": [{"key": "x", "version": 0}]}}}]})
    assert check_template(t) == []


def test_template_duplicate_key_is_reported(registry):
    cm_bricks.announce("test.video.aged", "trigger", "test", "à venir")
    t = _template("test.video.aged")
    cm_bricks.template(t.key, **{f.name: getattr(t, f.name) for f in dataclasses.fields(t) if f.name != "key"})
    assert "clé en double" in check_template(t)


def _steps(*blocks: dict) -> dict:
    return {"trigger": {"key": "test.video.aged", "version": 1, "params": {"channels": [1]}}, "steps": list(blocks)}


@pytest.mark.parametrize("changes,expected", [
    ({"key": "catch_up"}, "clé hors du format"),
    ({"key": "other.catch_up"}, "clé hors du format"),
    ({"jobs": ()}, "métiers"),
    ({"jobs": ("video_creator", "plumber")}, "métiers"),
    ({"title_en": ""}, "title_en vide"),
    ({"gain": " "}, "gain vide"),
    ({"definition": {"steps": []}}, "définition sans brique"),
    ({"definition": {"trigger": {"key": "test.nope.none", "version": 1}}}, "brique test.nope.none ni déclarée"),
    ({"definition": _steps({"key": "test.dm.send"})}, "bloc 'test.dm.send' : version entière ≥ 1 attendue"),
    ({"definition": _steps({"key": "test.dm.send", "version": 0})}, "version entière ≥ 1 attendue"),
    ({"definition": _steps({"key": "test.dm.send", "version": True})}, "version entière ≥ 1 attendue"),
    ({"definition": _steps({"key": "test.dm.send", "version": "1"})}, "version entière ≥ 1 attendue"),
    ({"definition": _steps({"key": 3, "version": 1})}, "bloc 3 : clé texte attendue"),
    ({"definition": _steps({"key": "test.likes.above", "version": 2})}, "test.likes.above : version 2 au-delà de 1"),
    ({"definition": _steps({"key": "test.likes.above", "version": 1, "params": {"nope": 1}})},
     "test.likes.above : paramètre 'nope' absent de la brique"),
    ({"definition": _steps({"key": "test.likes.above", "version": 1, "params": [1]})},
     "test.likes.above : params dictionnaire attendu"),
    ({"definition": {"steps": [{"key": "test.dm.send", "version": 1}]}}, "trigger : bloc attendu"),
    ({"definition": {"trigger": {"key": "test.dm.send", "version": 1}}},
     "trigger : test.dm.send n'est pas un déclencheur"),
    ({"definition": {"trigger": {"key": "test.likes.above", "version": 1}}},
     "trigger : test.likes.above n'est pas un déclencheur"),
])
def test_each_template_rule_reports_its_error(registry, changes, expected):
    _declare("test.likes.above")
    cm_bricks.announce("test.video.aged", "trigger", "test", "à venir")
    cm_bricks.announce("test.dm.send", "action", "test", "à venir")
    errors = check_template(_template("test.video.aged", "test.dm.send", **changes))
    assert any(expected in e for e in errors), errors


def test_valid_announcement(registry):
    assert check_announcement(cm_bricks.announce("test.dm.send", "action", "test", "à venir")) == []


@pytest.mark.parametrize("fields,expected", [
    ({"key": "dm.send"}, "clé hors du format"),
    ({"key": "other.dm.send"}, "clé hors du format"),
    ({"kind": "hook"}, "type 'hook' inconnu"),
    ({"reason": " "}, "reason vide"),
    ({"key": BASE.key}, "annonce déjà déclarée"),
])
def test_each_announcement_rule_reports_its_error(registry, fields, expected):
    cm_bricks.trigger(BASE.key, **{f.name: getattr(BASE, f.name) for f in dataclasses.fields(BASE)
                                   if f.name not in ("key", "kind")})
    a = cm_bricks.Announcement(**{"key": "test.dm.send", "kind": "action", "provider": "test", "reason": "à venir",
                                  **fields})
    assert any(expected in e for e in check_announcement(a)), check_announcement(a)


class _ChainFakeAdapter(base.PlatformAdapter):
    name = "chainfake"
    label = "Chainfake"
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


PLATFORM_KEYS = ("content.post.publish", "community.comment.reply", "community.comment.hide",
                 "community.comment.unhide", "community.comment.private_reply", "community.dm.send")


def _platform_enum(key: str) -> list[str]:
    brick = next(b for b in cm_bricks.catalog() if b.key == key)
    return brick.params["properties"]["platform"]["enum"]


def test_platform_bricks_follow_registry():
    by_key = {b.key: b for b in cm_bricks.catalog()}
    assert set(PLATFORM_KEYS) <= set(by_key)
    for key in PLATFORM_KEYS:
        assert check(by_key[key]) == [], key
        assert not cm_bricks.usable(by_key[key]) and by_key[key].run is None
    assert _platform_enum("community.comment.private_reply") == [
        a.name for a in platforms.ALL if a.supports_private_reply]

    with platforms.registered(_ChainFakeAdapter()):
        publish = next(b for b in cm_bricks.catalog() if b.key == "content.post.publish")
        platform = publish.params["properties"]["platform"]
        assert "chainfake" in platform["enum"] and platform["x-kinds"]["chainfake"] == ["video", "text"]
        assert check(publish) == []
        for key in PLATFORM_KEYS[1:]:
            assert "chainfake" not in _platform_enum(key), key
    assert "chainfake" not in _platform_enum("content.post.publish")


def test_brick_offered_by_no_platform_is_not_produced(monkeypatch):
    monkeypatch.setattr(platforms, "ALL", tuple(
        a for a in platforms.ALL if not (a.supports_dm or a.supports_private_reply)))
    keys = {b.key for b in cm_bricks.catalog()}
    assert "community.dm.send" not in keys and "community.comment.private_reply" not in keys
    assert "community.comment.reply" in keys


def _action(**changes) -> cm_bricks.Brick:
    return dataclasses.replace(BASE, key="test.post.publish", kind="action", source=None, **changes)


async def _run(ctx, params) -> cm_bricks.Outcome:
    return cm_bricks.Outcome("ok")


def test_action_with_effect_needs_dry_run(registry):
    assert "dry_run manquant pour une action d'effet publish" in check(_action(effect="publish", run=_run))
    assert check(_action(effect="publish", run=_run, dry_run=_run)) == []
    assert check(_action(effect="none", run=_run)) == []
    assert check(_action(effect="publish")) == []


def test_x_source_needs_a_resolver(registry, monkeypatch):
    monkeypatch.setattr(cm_bricks, "_SOURCES", {})
    assert "params.channels : x-source 'platforms' inconnue" in check(BASE)
    cm_bricks.source("platforms", _no_choices)
    assert check(BASE) == []


def test_resolver_declared_twice_is_refused(registry):
    with pytest.raises(ValueError, match="déjà enregistrée"):
        cm_bricks.source("platforms", _no_choices)
    brick = dataclasses.replace(BASE, choices={"platforms": _no_choices})
    assert "choices : source 'platforms' déjà enregistrée" in check(brick)


def test_module_that_registers_a_source_then_raises_keeps_none(registry, extra_module):
    extra_module(
        "from src.services import cm_bricks as b\n"
        "b.source('test.channels', lambda db, tenant: [])\n"
        "raise RuntimeError('cassé')\n"
    )
    cm_bricks.discover()
    assert "test.channels" not in cm_bricks.sources()


@pytest.mark.parametrize("status", cm_bricks.STATUSES)
def test_outcome_accepts_each_status(status):
    assert cm_bricks.Outcome(status, cm_bricks.Reason.QUOTA).reason == "quota"


def test_outcome_outside_statuses_is_refused():
    with pytest.raises(ValueError, match="done"):
        cm_bricks.Outcome("done")


@pytest.mark.asyncio
async def test_choices_for_reads_registered_then_brick_choices(registry):
    async def channels(db, tenant):
        return [{"value": 7, "label": "chaîne"}]

    cm_bricks.source("test.groups", lambda db, tenant: ({"value": tenant, "label": "groupe"},))
    cm_bricks.producer(lambda: [dataclasses.replace(BASE, choices={"test.channels": channels})])
    assert await cm_bricks.choices_for("test.groups", None, 3) == [{"value": 3, "label": "groupe"}]
    assert await cm_bricks.choices_for("test.channels", None, 3) == [{"value": 7, "label": "chaîne"}]
    with pytest.raises(KeyError):
        await cm_bricks.choices_for("test.nope", None, 3)


def test_emitted_from_cm_events_row():
    row = CmEvent(key="content.target.failed", organization_id=None, owner_user_id=4, subject_kind="target",
                  subject_id=12, data={"platform": "tiktok"}, dedup=None)
    assert cm_bricks.Emitted.from_row(row) == cm_bricks.Emitted(
        key="content.target.failed", drawer=(None, 4), subject=("target", 12), data={"platform": "tiktok"})
