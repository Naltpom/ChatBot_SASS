"""Contrat d'exécution des briques (services/cm_bricks.py) : dry_run exigé, résolveurs des sources x-source,
Outcome, choices_for, Emitted."""
import dataclasses
import sys

import pytest

from src.models.cm_events import CmEvent
from src.services import bricks as bricks_pkg
from src.services import cm_bricks
from src.services.cm_bricks_check import check

TEST_MODULE = "chain_test_bricks_run"

cm_bricks.discover()

BASE = cm_bricks.Brick(
    key="test.stream.online", kind="trigger", version=1, provider="test",
    label="Mon live démarre", label_en="My stream goes live",
    summary="quand {channels} passe en live", summary_en="when {channels} goes live",
    params={"type": "object", "required": ["channels"], "properties": {
        "channels": {"type": "array", "items": {"type": "integer"}, "x-source": "platforms"}}},
    outputs={"stream.url": "url", "started_at": "datetime"},
    source=cm_bricks.Outbox(),
)


def _no_choices(db, tenant) -> list[dict]:
    return []


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(cm_bricks, "_BRICKS", [])
    monkeypatch.setattr(cm_bricks, "_TEMPLATES", [])
    monkeypatch.setattr(cm_bricks, "_ANNOUNCED", {})
    monkeypatch.setattr(cm_bricks, "_SOURCES", {})
    monkeypatch.setattr(cm_bricks, "_FAILED", set())
    monkeypatch.setattr(cm_bricks, "_PRODUCERS", [cm_bricks._declared])
    monkeypatch.setattr(cm_bricks, "_discovered", True)
    monkeypatch.setattr(cm_bricks, "_feature_index", ((), {}))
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


def test_labels_and_known_formats_are_accepted(registry):
    params = {"type": "object", "required": ["channels"], "properties": {
        **BASE.params["properties"],
        "at": {"type": "string", "format": "date-time", "title": "Heure", "title_en": "Time"},
        "wait": {"type": "integer", "format": "duration", "title": "Attente", "title_en": "Wait"},
        "mode": {"type": "string", "enum": ["a", "b"], "x-labels": ["un", "deux"], "x-labels_en": ["one", "two"]}}}
    assert check(dataclasses.replace(BASE, params=params)) == []
    params["properties"]["at"]["format"] = "email"
    assert check(dataclasses.replace(BASE, params=params)) == [
        "params.at : format email inconnu (date-time, duration)"]


def test_module_imported_by_a_broken_module_is_imported_again(registry, monkeypatch, tmp_path):
    package = bricks_pkg.__name__
    monkeypatch.setattr(bricks_pkg, "__path__", [*bricks_pkg.__path__, str(tmp_path)])
    (tmp_path / "chain_test_a_broken.py").write_text(
        f"import {package}.chain_test_b_shared\nraise RuntimeError('cassé')\n", encoding="utf-8")
    (tmp_path / "chain_test_b_shared.py").write_text(
        "from src.services import cm_bricks as b\nb.source('test.shared', lambda db, tenant: [])\n", encoding="utf-8")
    try:
        cm_bricks.discover()
        assert "test.shared" in cm_bricks.sources()
        assert f"{package}.chain_test_a_broken" in cm_bricks._FAILED
    finally:
        for name in ("chain_test_a_broken", "chain_test_b_shared"):
            sys.modules.pop(f"{package}.{name}", None)


@pytest.mark.parametrize("drawer, tenant, expected", [
    ((None, 4), (None, 4), True), ((None, 4), (None, 5), False), ((9, 4), (None, 4), False),
    ((9, 4), (9, None), True), ((8, 4), (9, None), False)])
def test_in_drawer(drawer, tenant, expected):
    from src.services.cm_tenant import Tenant
    event = cm_bricks.Emitted(key="content.target.failed", drawer=drawer)
    assert cm_bricks.in_drawer(Tenant(*tenant, None), event) is expected
