"""Garde-fou CI : l'historique Alembic ne doit avoir QU'UNE seule head.

Plusieurs heads => `alembic upgrade head` échoue au démarrage (« Multiple head
revisions »). Piège déjà rencontré (merges démo/prospecting/2FA) ; ce test casse
la CI si une nouvelle migration oublie de chaîner sur la head courante ou crée une
branche non mergée."""
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from alembic.config import Config
from alembic.script import ScriptDirectory

# Avant cette date, l'historique n'est pas trié par date.
RULE_START = date(2026, 12, 1)


def test_alembic_single_head():
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    heads = ScriptDirectory.from_config(cfg).get_heads()
    assert len(heads) == 1, f"Plusieurs heads Alembic présentes : {heads}"


def _dated_scripts():
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    for script in ScriptDirectory.from_config(cfg).walk_revisions():
        name = Path(script.path).name
        yield script, date(int(name[:4]), int(name[5:7]), int(name[8:10]))


def test_migration_dates_are_real_and_follow_the_chain():
    scripts = dict((s.revision, (s, d)) for s, d in _dated_scripts())
    # Le nom de fichier porte le jour de Paris ; la CI tourne en UTC, en retard d'un jour entre minuit et 1 h.
    today = datetime.now(ZoneInfo("Europe/Paris")).date()
    for script, day in scripts.values():
        assert day <= today, f"{Path(script.path).name} : date dans le futur, prendre le jour de création"
        for parent in script._all_down_revisions:
            parent_day = scripts[parent][1]
            if parent_day >= RULE_START:
                assert day >= parent_day, f"{Path(script.path).name} : date avant celle de sa migration parente"
