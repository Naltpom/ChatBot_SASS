"""Assistant Chapote CM : menu des visiteurs non connectés, séparé du menu des membres."""
import re

from scripts import create_cm_assistant as m
from src.services.tree_engine import AI_NODE, get_node, validate_tree

MEMBER_NODES = {"root", "planifier", "modifier", "stats", "stockage", "avis"}
# Routes de cm/src/main.tsx servies sans connexion.
PUBLIC_PATHS = {"/", "/connexion", "/inscription", "/mot-de-passe-oublie", "/privacy", "/terms", "/cgv",
                "/avis", "/politique-ia", "/mentions-legales", "/fonctionnalites", "/vision",
                "/connecteur-mcp", "/types-de-publication"}
LINK = re.compile(r"\]\((https?://[^)\s]+)\)")


def _guest_nodes(tree: dict) -> set[str]:
    seen, todo = set(), [tree["starts"]["guest"]]
    while todo:
        node_id = todo.pop()
        if node_id in seen or node_id == AI_NODE:
            continue
        seen.add(node_id)
        todo.extend(o["next"] for o in tree["nodes"][node_id].get("options", []))
    return seen


def test_tree_is_valid_with_guest_start():
    tree = m._tree()
    validate_tree(tree)
    assert tree["start"] == "root"
    assert tree["starts"] == {"guest": "visiteur"}


def test_guest_menu_options():
    node = m._tree()["nodes"]["visiteur"]
    assert [o["label"] for o in node["options"]] == [
        "🔎 Découvrir Chapote CM", "💶 C'est combien ?", "🚀 Créer mon compte ou me connecter",
        "💬 Une question sur Chapote CM", "🗣️ Donner mon avis"]
    assert [o["next"] for o in node["options"]] == [
        "visiteur_decouvrir", "visiteur_prix", "visiteur_compte", AI_NODE, "visiteur_avis"]


def test_guest_subtree_never_reaches_member_nodes():
    tree = m._tree()
    reached = _guest_nodes(tree)
    assert reached == {"visiteur", "visiteur_decouvrir", "visiteur_prix", "visiteur_compte", "visiteur_avis"}
    assert not reached & MEMBER_NODES
    for node_id in reached - {"visiteur"}:
        backs = [o["next"] for o in tree["nodes"][node_id]["options"] if o["label"] == "↩ Retour"]
        assert backs == ["visiteur"], node_id


def test_guest_links_are_public_cm_pages():
    tree = m._tree()
    links = [url for n in _guest_nodes(tree) for url in LINK.findall(tree["nodes"][n]["message"])]
    assert links
    for url in links:
        assert url.startswith("https://cm.chapote.fr/"), url
        path = url.removeprefix("https://cm.chapote.fr").split("?")[0].split("#")[0]
        assert path in PUBLIC_PATHS, url


def test_guest_subtree_has_no_email_address():
    tree = m._tree()
    for node_id in _guest_nodes(tree):
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", tree["nodes"][node_id]["message"]), node_id


def test_guest_feedback_is_the_member_feedback_form():
    nodes = m._tree()["nodes"]
    guest, member = nodes["visiteur_avis"], nodes["avis"]
    assert {k: v for k, v in guest.items() if k != "options"} == {k: v for k, v in member.items() if k != "options"}
    assert guest["type"] == "lead"


def test_member_menu_keeps_its_six_options():
    root = m._tree()["nodes"]["root"]
    assert [o["next"] for o in root["options"]] == ["planifier", "modifier", "stats", AI_NODE, "stockage", "avis"]


def test_start_node_depends_on_audience():
    tree = m._tree()
    assert get_node(tree, audience="guest")[0] == "visiteur"
    assert get_node(tree)[0] == "root"
    assert get_node(tree, "__root__", audience="guest")[0] == "visiteur"
