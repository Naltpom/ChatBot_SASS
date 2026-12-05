"""Registre des briques (services/cm_bricks.py) : découverte des modules de services/bricks/ et contrôle des briques."""
import dataclasses
import sys
from datetime import timedelta

import pytest

from src.services import bricks as bricks_pkg
from src.services import cm_bricks

TEST_MODULE = "chain_test_bricks"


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


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(cm_bricks, "_BRICKS", [])
    monkeypatch.setattr(cm_bricks, "_TEMPLATES", [])
    monkeypatch.setattr(cm_bricks, "_ANNOUNCED", {})
    monkeypatch.setattr(cm_bricks, "_discovered", True)


@pytest.fixture
def extra_module(monkeypatch, tmp_path):
    """Ajoute au paquet services/bricks/ un module écrit par le test (contenu passé à la fonction rendue)."""
    name = f"{bricks_pkg.__name__}.{TEST_MODULE}"
    monkeypatch.setattr(bricks_pkg, "__path__", [*bricks_pkg.__path__, str(tmp_path)])

    def write(source: str) -> None:
        (tmp_path / f"{TEST_MODULE}.py").write_text(source, encoding="utf-8")

    yield write
    sys.modules.pop(name, None)


def test_every_discovered_brick_passes_check():
    cm_bricks.discover()
    for brick in cm_bricks.catalog():
        assert cm_bricks.check(brick) == [], brick.key


def test_base_brick_is_valid(registry):
    assert cm_bricks.check(BASE) == []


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
    keys = [b.key for b in cm_bricks.catalog()]
    assert keys == ["test.video.added"]
    assert cm_bricks.check(cm_bricks.catalog()[0]) == []


def test_broken_module_does_not_stop_discovery(registry, extra_module, caplog):
    extra_module("raise RuntimeError('cassé')\n")
    cm_bricks.discover()
    assert cm_bricks.catalog() == []
    assert TEST_MODULE in caplog.text


def test_catalog_discovers_lazily(monkeypatch, extra_module):
    monkeypatch.setattr(cm_bricks, "_BRICKS", [])
    monkeypatch.setattr(cm_bricks, "_TEMPLATES", [])
    monkeypatch.setattr(cm_bricks, "_ANNOUNCED", {})
    monkeypatch.setattr(cm_bricks, "_discovered", False)
    extra_module(
        "from src.services import cm_bricks as b\n"
        "b.condition('test.video.long', version=1, provider='test',\n"
        "    label='Vidéo longue', label_en='Long video', summary='si longue', summary_en='if long',\n"
        "    params={'type': 'object', 'properties': {}}, outputs={}, evaluate=lambda *a: True)\n"
    )
    assert [b.key for b in cm_bricks.catalog()] == ["test.video.long"]


def test_duplicate_key_is_reported(registry):
    fields = {f.name: getattr(BASE, f.name) for f in dataclasses.fields(BASE) if f.name not in ("key", "kind")}
    cm_bricks.trigger(BASE.key, **fields)
    assert "clé en double" in cm_bricks.check(dataclasses.replace(BASE))


def test_choices_extend_x_source(registry):
    params = _params(channels={"type": "array", "items": {"type": "integer"}, "x-source": "twitch.channels"})
    brick = dataclasses.replace(BASE, params=params, summary="quand {channels}", summary_en="when {channels}")
    assert any("x-source" in e for e in cm_bricks.check(brick))
    assert cm_bricks.check(dataclasses.replace(brick, choices={"twitch.channels": lambda *a: []})) == []


def test_unavailable_action_may_lack_run(registry):
    brick = dataclasses.replace(BASE, key="test.stream.start", kind="action", source=None,
                                available=lambda: False)
    assert cm_bricks.check(brick) == []


def test_version_above_one_with_migrate_is_valid(registry):
    assert cm_bricks.check(dataclasses.replace(BASE, version=2, migrate=lambda p, v: p)) == []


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
    ({"source": None}, "source manquante pour un déclencheur"),
    ({"source": cm_bricks.Poll(every=timedelta(0), fn=lambda: None)}, "source Poll invalide"),
    ({"kind": "condition", "evaluate": lambda *a: True}, "source réservée aux déclencheurs"),
    ({"kind": "condition", "source": None}, "evaluate manquant pour une condition"),
    ({"kind": "action", "source": None}, "run manquant pour une action disponible"),
])
def test_each_rule_reports_its_error(registry, changes, expected):
    errors = cm_bricks.check(dataclasses.replace(BASE, **changes))
    assert any(expected in e for e in errors), errors


def _template(*block_keys: str, **changes) -> cm_bricks.Template:
    base = cm_bricks.Template(
        key="test.catch_up", provider="test", jobs=("video_creator", "agency"),
        title="Rattrapage", title_en="Catch-up",
        description="Ajoute TikTok aux vidéos qui marchent.", description_en="Adds TikTok to videos that do well.",
        gain="Plus de vues sans effort.", gain_en="More views with no effort.",
        definition={"trigger": {"key": block_keys[0], "version": 1, "params": {"hours": 48}},
                    "steps": [{"key": k, "version": 1, "params": {"account": cm_bricks.to_fill()}}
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
        assert cm_bricks.check_template(t) == [], t.key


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
    assert [t.key for t in cm_bricks.templates()] == ["test.catch_up"]
    assert cm_bricks.check_template(cm_bricks.templates()[0]) == []


def test_template_bricks_skip_params():
    t = _template("test.video.aged", "test.post.add")
    t = dataclasses.replace(t, definition={**t.definition, "extra": [{"params": {"key": "x.y.z", "version": 1}}]})
    assert cm_bricks.template_bricks(t) == ["test.video.aged", "test.post.add"]


def test_template_missing_reasons(registry):
    _declare("test.video.aged", "trigger", source=cm_bricks.Outbox(), evaluate=None)
    _declare("test.likes.above")
    _declare("test.post.add", "action", evaluate=None)
    _declare("test.post.gone", "action", evaluate=None, available=lambda: False)
    cm_bricks.announce("test.dm.send", "action", "test", "messages privés à extraire")
    t = _template("test.video.aged", "test.likes.above", "test.post.add", "test.dm.send", "test.nope.none",
                  "test.post.gone")

    assert cm_bricks.template_missing(t, {"test.video.aged", "test.likes.above"}) == [
        ("test.post.add", "cut"),
        ("test.dm.send", "announced"),
        ("test.nope.none", "absent"),
        ("test.post.gone", "absent"),
    ]
    assert cm_bricks.template_missing(t, cm_bricks.template_bricks(t)) == []


def test_template_check_accepts_declared_and_announced(registry):
    _declare("test.likes.above")
    cm_bricks.announce("test.dm.send", "action", "test", "messages privés à extraire")
    assert cm_bricks.check_template(_template("test.likes.above", "test.dm.send")) == []


def test_template_duplicate_key_is_reported(registry):
    cm_bricks.announce("test.dm.send", "action", "test", "à venir")
    t = _template("test.dm.send")
    cm_bricks.template(t.key, **{f.name: getattr(t, f.name) for f in dataclasses.fields(t) if f.name != "key"})
    assert "clé en double" in cm_bricks.check_template(t)


@pytest.mark.parametrize("changes,expected", [
    ({"key": "catch_up"}, "clé hors du format"),
    ({"key": "other.catch_up"}, "clé hors du format"),
    ({"jobs": ()}, "métiers"),
    ({"jobs": ("video_creator", "plumber")}, "métiers"),
    ({"title_en": ""}, "title_en vide"),
    ({"gain": " "}, "gain vide"),
    ({"definition": {"steps": []}}, "définition sans brique"),
    ({"definition": {"trigger": {"key": "test.nope.none", "version": 1}}}, "brique test.nope.none ni déclarée"),
])
def test_each_template_rule_reports_its_error(registry, changes, expected):
    cm_bricks.announce("test.dm.send", "action", "test", "à venir")
    errors = cm_bricks.check_template(_template("test.dm.send", **changes))
    assert any(expected in e for e in errors), errors
