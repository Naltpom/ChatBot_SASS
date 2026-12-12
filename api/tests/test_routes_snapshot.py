"""Liste ordonnée des routes de l'app (méthodes, chemin) : un déplacement de routeur ne doit changer ni les routes ni
leur ordre, qui décide laquelle répond quand deux chemins se recouvrent (cm_flags avant cm_inbox).

Après un ajout ou un retrait de route voulu : `python tests/test_routes_snapshot.py > tests/routes_snapshot.txt`.
"""
import sys
from pathlib import Path

SNAPSHOT = Path(__file__).resolve().parent / "routes_snapshot.txt"


def _flatten(routes, prefix: str = ""):
    for route in routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            yield from _flatten(included.routes, prefix + route.include_context.prefix)
            continue
        methods = ",".join(sorted(getattr(route, "methods", None) or [])) or "MOUNT"
        yield f"{methods} {prefix}{route.path}"


def current_routes() -> list[str]:
    from src.main import app

    return list(_flatten(app.routes))


def test_routes_inchangees():
    expected = SNAPSHOT.read_text(encoding="utf-8").splitlines()
    assert current_routes() == expected, (
        "Routes ou ordre des routes changés ; si c'est voulu, régénère tests/routes_snapshot.txt"
    )


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    print("\n".join(current_routes()))
