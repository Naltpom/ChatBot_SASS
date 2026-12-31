from src.ghosthands.catalog import access
from src.models.music import MusicSheet


def _sheet(**kw):
    return MusicSheet(**{"has_notes": True, "published": True, "public_domain": False, "ride_decor": None, **kw})


def test_case_publie_decide_seule():
    assert access.is_listed(_sheet())
    assert not access.is_listed(_sheet(published=False))
    assert not access.is_listed(_sheet(published=False, ride_decor="neige"))
    assert not access.is_listed(_sheet(has_notes=False))


def test_parcours_reste_ouvert_a_tous():
    assert access.is_free(_sheet(ride_decor="neige"))
    assert access.is_free(_sheet(public_domain=True))
    assert not access.is_free(_sheet())


def test_requete_filtre_sur_publie():
    sql = str(access.listed().compile(compile_kwargs={"literal_binds": True}))
    assert "published IS true" in sql and "ride_decor" not in sql
