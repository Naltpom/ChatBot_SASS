"""Liste des outils de la page publique /connecteur-mcp (shared/cm-core/apps/accueil/landing/mcp-tools.ts) comparée au registre réel du MCP
utilisateur (`TOOLS` de src.services.cm_user_mcp) : même noms, même app, même niveau. Un outil ajouté au registre sans
sa ligne dans l'instantané fait échouer ce test. Sans base de données."""
import json
from pathlib import Path

from src.services import cm_user_mcp

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT_TS = ROOT / "shared/cm-core/apps/accueil/landing/mcp-tools.ts"
START, END = "// MCP_TOOLS:debut", "// MCP_TOOLS:fin"


def _snapshot() -> list[dict]:
    """Bloc JSON MCP_TOOLS de shared/cm-core/apps/accueil/landing/mcp-tools.ts (une ligne par outil, entre les deux marqueurs)."""
    text = SNAPSHOT_TS.read_text()
    assert START in text and END in text, f"marqueurs {START} / {END} introuvables dans {SNAPSHOT_TS}"
    block = text.split(START, 1)[1].split(END, 1)[0]
    return [json.loads(line.strip().rstrip(",")) for line in block.splitlines() if line.strip()]


def _line(name: str, app, level: str) -> str:
    return json.dumps({"name": name, "app": app, "level": level, "label": "<libellé court en français>"},
                      ensure_ascii=False)


def test_snapshot_lines_are_well_formed():
    rows = _snapshot()
    names = [r["name"] for r in rows]
    assert len(names) == len(set(names)), "outil en double dans shared/cm-core/apps/accueil/landing/mcp-tools.ts"
    for r in rows:
        assert set(r) == {"name", "app", "level", "label"}, f"{r.get('name')} : champs attendus name, app, level, label"
        assert r["label"].strip(), f"{r['name']} : libellé vide"


def test_snapshot_matches_tool_registry():
    rows = {r["name"]: r for r in _snapshot()}
    registry = cm_user_mcp.TOOLS
    assert registry, "registre des outils vide : TOOL_MODULES non importés ?"

    missing = [n for n in registry if n not in rows]
    gone = [n for n in rows if n not in registry]
    changed = [n for n in registry if n in rows
               and (rows[n]["app"], rows[n]["level"]) != (registry[n].app, registry[n].level)]

    problems = []
    if missing:
        problems.append("Outils du registre absents de la page /connecteur-mcp ; ajoutez ces lignes entre les "
                        f"marqueurs de {SNAPSHOT_TS.relative_to(ROOT)}, puis `node shared/sync.mjs` et leur "
                        "traduction dans cm/src/lib/i18n/en/mcp-connector.ts :\n"
                        + "\n".join(f"  {_line(n, registry[n].app, registry[n].level)}," for n in missing))
    if gone:
        problems.append("Outils de la page qui n'existent plus dans le registre ; retirez leur ligne : "
                        + ", ".join(gone))
    if changed:
        problems.append("App ou niveau à corriger dans la page :\n" + "\n".join(
            f"  {n} : page {rows[n]['app']}/{rows[n]['level']}, registre {registry[n].app}/{registry[n].level}"
            for n in changed))
    assert not problems, "\n\n".join(problems)
