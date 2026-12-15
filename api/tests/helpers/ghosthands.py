"""Publications et profils du réseau social de l'app Ghost Hands, pour les tests."""
from src.models.music import MusicComposition, MusicCompositionSubmission
from src.services import music_compositions as mc

from helpers.music_app import _bearer

APP = "/api/music/app"
GRID = {"title": "Groove", "instrument": "batterie", "bpm": 100, "beats_per_bar": 4, "steps_per_beat": 4, "bars": 1,
        "notes": [[0, 1, 90], [4, 3, 90]]}


async def _post(db, user, title="Groove"):
    comp = MusicComposition(owner_id=user.id, version=1, **{**GRID, "title": title})
    db.add(comp)
    await db.flush()
    s = MusicCompositionSubmission(composition_id=comp.id, user_id=user.id, snapshot=mc.snapshot(comp),
                                   credit_name=user.name, consent_terms=mc.CONSENT_TERMS)
    db.add(s)
    await db.flush()
    return s


async def _profile(c, tokens, handle, **kw):
    r = await c.http.put(f"{APP}/profile", headers=_bearer(tokens), json={"handle": handle, **kw})
    assert r.status_code == 200, r.text
    return r.json()["profile"]
