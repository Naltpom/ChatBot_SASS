"""Registre des briques et code commun du site et de l'app (shared/cm-core) : marqueurs de schéma `x-var` et
`x-filter` lus par le formulaire et contrôlés par `cm_bricks_check.check`, texte de chaque raison de `cm_bricks.Reason`
dans `REASON_TEXT` (shared/cm-core/apps/chain/rules/chain.ts)."""
import dataclasses
import re
from pathlib import Path

import pytest

from src.services import cm_bricks
from src.services.cm_bricks_check import check

CHAIN_TS = Path(__file__).resolve().parents[2] / "shared" / "cm-core" / "apps" / "chain" / "rules" / "chain.ts"
ACCOUNT = {"type": "string", "x-source": "accounts", "x-filter": "platform"}
BRICK = cm_bricks.Brick(
    key="test.marks.check", kind="trigger", version=1, provider="test", label="Marqueurs", label_en="Marks",
    summary="marqueurs", summary_en="marks", params={"type": "object", "properties": {}}, outputs={},
    source=cm_bricks.Outbox())


def _marked(**props) -> cm_bricks.Brick:
    return dataclasses.replace(BRICK, params={"type": "object", "properties": {"platform": {"type": "string"}, **props}})


def test_x_var_and_x_filter_are_accepted():
    assert check(_marked(post={"type": "integer", "x-var": "post"}, asset={"type": "integer", "x-var": "file"},
                         account=ACCOUNT, accounts={"type": "array", "items": ACCOUNT})) == []


@pytest.mark.parametrize("props, expected", [
    ({"post": {"type": "integer", "x-var": "publication"}}, "params.post : x-var doit être un type de variable"),
    ({"post": {"type": "string", "x-var": "post"}}, "params.post : x-var doit être un type de variable"),
    ({"posts": {"type": "array", "items": {"type": "integer", "x-var": "post"}}}, "params.posts[] : x-var réservé"),
    ({"account": {**ACCOUNT, "x-filter": "zz"}}, "params.account : x-filter vise un paramètre absent"),
    ({"account": {**ACCOUNT, "x-filter": "account"}}, "params.account : x-filter vise un paramètre absent"),
    ({"account": {**ACCOUNT, "x-filter": ["platform"]}}, "params.account : x-filter vise un paramètre absent"),
    ({"accounts": {"type": "array", "items": {**ACCOUNT, "x-filter": "zz"}}},
     "params.accounts : x-filter vise un paramètre absent"),
    ({"account": {"type": "string", "x-filter": "platform"}}, "params.account : x-filter réservé à un choix de comptes"),
    ({"group": {"type": "string", "x-source": "platforms", "x-filter": "platform"}},
     "params.group : x-filter réservé à un choix de comptes"),
])
def test_invalid_x_var_or_x_filter_is_reported(props, expected):
    errors = check(_marked(**props))
    assert any(e.startswith(expected) for e in errors), errors


def test_every_reason_has_a_text_on_the_site_and_the_app():
    src = CHAIN_TS.read_text(encoding="utf-8")
    block = re.search(r"^(?:export )?const REASON_TEXT: (?:Readonly<)?Record<ReasonCode, string>>? = \{(.*?)\n\}",
                      src, re.S | re.M)
    assert block, "REASON_TEXT introuvable dans shared/cm-core/apps/chain/rules/chain.ts"
    texts = set(re.findall(r"^\s+(\w+): '", block.group(1), re.M))
    assert {r.value for r in cm_bricks.Reason} - texts == set()
