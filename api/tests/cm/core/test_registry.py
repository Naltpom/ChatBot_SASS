import re
from pathlib import Path

from src.cm.apps import registry
from src.cm.core import feature, features
from src.cm.core import notif_catalog as cm_notif_catalog

SHARED_APPS = Path(__file__).resolve().parents[4] / "shared" / "cm-core" / "apps"


def _shared_ids(kind: str) -> set[str]:
    ids = set()
    for f in SHARED_APPS.glob("*/app.ts"):
        src = f.read_text(encoding="utf-8")
        if re.search(rf"kind: '{kind}'", src):
            ids.add(re.search(r"id: '(\w+)'", src).group(1))
    return ids


def test_apps_du_registre_identiques_a_shared_et_aux_features():
    ids = {a.id for a in registry.launcher_apps()}
    assert ids == _shared_ids("app") == set(feature.APPS)


def test_chaque_app_a_sa_fonctionnalite_d_acces():
    for a in registry.launcher_apps():
        f = features.BY_KEY[a.access_feature]
        assert (f.kind, f.app) == (feature.ACCESS, a.id)
    assert all(a.access_feature is None for a in registry.APPS if a.kind == "zone")


def test_fonctionnalites_des_apps_dans_le_registre_des_fonctionnalites():
    assert set(registry.features()) <= set(features.REGISTRY)


def test_routeurs_resolus_sans_doublon():
    refs = [r for a in registry.APPS for r in a.routers]
    assert len(refs) == len(set(refs))
    assert len({id(r) for r in registry.routers()}) == len(refs)


def test_notifications_et_taches_connues():
    assert set(registry.notif_kinds()) <= set(cm_notif_catalog.TYPES)
    assert all(callable(j) for j in registry.jobs())
