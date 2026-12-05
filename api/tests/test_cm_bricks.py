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
