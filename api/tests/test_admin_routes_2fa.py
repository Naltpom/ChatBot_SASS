"""Toute route d'administration passe par une dépendance d'admin qui impose le second facteur."""
import inspect

from fastapi.routing import APIRoute, iter_route_contexts

from src.main import app
from src.cm.apps.clip.router import admin_person
from src.cm.apps.admin.analytics.router import require_lecteur_analytics
from src.routers.cm_auth import get_cm_admin_or_service
from src.services import memberships

# music garde ses routes d'admin par _admin_ok (second facteur compris) ; Clip Maker (proto-cut) est une app ouverte
# aux personnes qui l'ont, ses réglages d'admin passent par admin_person.
OWN_GUARDS = ("/api/music", "/api/cm/admin/proto-cut")


def _calls(dependant) -> set:
    out = {dependant.call}
    for sub in dependant.dependencies:
        out |= _calls(sub)
    return out


def test_admin_routes_require_second_factor():
    guards = {memberships.require_admin("cm"), *memberships._DEPS.values(), get_cm_admin_or_service,
              require_lecteur_analytics, admin_person}
    routes = [c for c in iter_route_contexts(app.routes) if isinstance(c.route, APIRoute)]
    assert sum(c.path.startswith("/api/cm/admin") for c in routes) > 20
    missing = []
    for c in routes:
        if c.path.startswith(OWN_GUARDS):
            continue
        admin_path = c.path.startswith("/api/cm/admin")
        checks_admin = "memberships.is_admin(" in inspect.getsource(c.endpoint)
        if (admin_path or checks_admin) and not _calls(c.route.dependant) & guards:
            missing.append(f"{sorted(c.methods or [])} {c.path}")
    assert missing == []
