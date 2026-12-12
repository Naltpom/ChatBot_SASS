"""Départ par audience de l'arbre (`starts`) : validation, résolution du départ, élagage.

Fonctions pures de services/tree_engine.py, sans base de données.
"""
import pytest

from src.core.constants import MODULE_ACTIONS
from src.services.tree_engine import (
    TreeError,
    get_node,
    prune_tree_with_removed,
    start_node,
    validate_tree,
)


def _tree(**extra):
    tree = {
        "start": "root",
        "nodes": {
            "root": {"message": "Menu membre", "options": [{"label": "Mes posts", "next": "posts"}]},
            "posts": {"message": "Vos posts", "options": [{"label": "Menu", "next": "root"}]},
            "guest_root": {"message": "Menu visiteur", "options": [{"label": "Offres", "next": "offers"}]},
            "offers": {"message": "Nos offres", "options": [{"label": "Menu", "next": "guest_root"}]},
        },
    }
    tree.update(extra)
    return tree


def test_validate_accepts_guest_start():
    validate_tree(_tree(starts={"guest": "guest_root"}))


def test_validate_accepts_tree_without_starts():
    validate_tree(_tree())
    validate_tree(_tree(starts=None))


def test_validate_rejects_unknown_audience():
    with pytest.raises(TreeError, match="Audience inconnue 'admin'"):
        validate_tree(_tree(starts={"admin": "guest_root"}))


def test_validate_rejects_missing_node():
    with pytest.raises(TreeError, match="nœud inconnu 'nope'"):
        validate_tree(_tree(starts={"guest": "nope"}))


def test_validate_rejects_start_without_option():
    tree = _tree(starts={"guest": "guest_root"})
    tree["nodes"]["guest_root"]["options"] = []
    with pytest.raises(TreeError, match="au moins un choix"):
        validate_tree(tree)


def test_validate_rejects_starts_not_object():
    with pytest.raises(TreeError, match="'starts' doit être un objet"):
        validate_tree(_tree(starts=["guest_root"]))


def test_get_node_guest_uses_guest_start():
    tree = _tree(starts={"guest": "guest_root"})
    assert get_node(tree, audience="guest")[0] == "guest_root"
    assert start_node(tree, "guest") == "guest_root"


def test_get_node_default_and_unknown_audiences_use_start():
    tree = _tree(starts={"guest": "guest_root"})
    for audience in (None, "member", "admin", 42, ["guest"]):
        assert get_node(tree, audience=audience)[0] == "root"


def test_get_node_guest_without_starts_uses_start():
    assert get_node(_tree(), audience="guest")[0] == "root"


def test_get_node_guest_start_pointing_to_missing_node_uses_start():
    tree = _tree(starts={"guest": "nope"})
    assert get_node(tree, audience="guest")[0] == "root"


def test_get_node_unknown_node_falls_back_to_audience_start():
    tree = _tree(starts={"guest": "guest_root"})
    assert get_node(tree, "__root__", audience="guest")[0] == "guest_root"
    assert get_node(tree, "__root__")[0] == "root"
    assert get_node(tree, "offers", audience="guest")[0] == "offers"


def test_get_node_neutralizes_terminal_type_on_guest_start():
    tree = _tree(starts={"guest": "guest_root"})
    tree["nodes"]["guest_root"].update({"type": "lead", "fields": ["email"]})
    nid, node = get_node(tree, audience="guest")
    assert nid == "guest_root"
    assert "type" not in node and "fields" not in node
    assert node["options"]
    assert tree["nodes"]["guest_root"]["type"] == "lead"


def test_prune_keeps_guest_start_and_its_subtree():
    tree = _tree(starts={"guest": "guest_root"})
    pruned, removed = prune_tree_with_removed(tree, set())
    assert "guest_root" in pruned["nodes"] and "offers" in pruned["nodes"]
    assert pruned["starts"] == {"guest": "guest_root"}
    assert removed == []


def test_prune_neutralizes_guest_start_type_instead_of_removing_it():
    tree = _tree(starts={"guest": "guest_root"})
    tree["nodes"]["guest_root"].update({"type": "lead", "fields": ["email"]})
    pruned, removed = prune_tree_with_removed(tree, set())
    assert "guest_root" not in removed
    assert "type" not in pruned["nodes"]["guest_root"]
    assert pruned["starts"] == {"guest": "guest_root"}
    kept, _ = prune_tree_with_removed(tree, {MODULE_ACTIONS})
    assert "type" not in kept["nodes"]["guest_root"]


def test_prune_rebranches_guest_subtree_to_guest_start():
    tree = _tree(starts={"guest": "guest_root"})
    tree["nodes"]["offers"]["options"].append({"label": "Contact", "next": "contact"})
    tree["nodes"]["posts"]["options"].append({"label": "Contact", "next": "contact"})
    tree["nodes"]["contact"] = {"type": "lead", "fields": ["email"], "message": "Vos coordonnées",
                                "options": [{"label": "Menu", "next": "root"}]}
    pruned, removed = prune_tree_with_removed(tree, set())
    assert removed == ["contact"]
    assert {"label": "Contact", "next": "guest_root"} in pruned["nodes"]["offers"]["options"]
    assert {"label": "Contact", "next": "root"} in pruned["nodes"]["posts"]["options"]


def test_prune_rebranches_node_shared_by_both_starts_to_start():
    tree = _tree(starts={"guest": "guest_root"})
    tree["nodes"]["guest_root"]["options"].append({"label": "Aide", "next": "help"})
    tree["nodes"]["root"]["options"].append({"label": "Aide", "next": "help"})
    tree["nodes"]["help"] = {"message": "Aide", "options": [{"label": "IA", "next": "__ai__"}]}
    pruned, _ = prune_tree_with_removed(tree, set())
    assert pruned["nodes"]["help"]["options"] == [{"label": "IA", "next": "root"}]


def test_prune_node_reached_from_start_only_through_guest_start_goes_back_to_guest_start():
    tree = _tree(starts={"guest": "guest_root"})
    tree["nodes"]["root"]["options"].append({"label": "Espace visiteur", "next": "guest_root"})
    tree["nodes"]["offers"]["options"].append({"label": "Contact", "next": "contact"})
    tree["nodes"]["contact"] = {"type": "lead", "fields": ["email"], "message": "Vos coordonnées",
                                "options": [{"label": "Menu", "next": "root"}]}
    pruned, removed = prune_tree_with_removed(tree, set())
    assert removed == ["contact"]
    assert {"label": "Contact", "next": "guest_root"} in pruned["nodes"]["offers"]["options"]


def test_prune_with_starts_is_idempotent():
    tree = _tree(starts={"guest": "guest_root"})
    tree["nodes"]["offers"]["options"].append({"label": "Contact", "next": "contact"})
    tree["nodes"]["posts"]["options"].append({"label": "IA", "next": "__ai__"})
    tree["nodes"]["contact"] = {"type": "lead", "fields": ["email"], "message": "Vos coordonnées",
                                "options": [{"label": "Menu", "next": "root"}]}
    once, _ = prune_tree_with_removed(tree, set())
    twice, removed_again = prune_tree_with_removed(once, set())
    assert twice == once
    assert removed_again == []
