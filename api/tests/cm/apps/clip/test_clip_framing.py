"""Proto Cut, cadrage d'un écran avec facecam (framing.py) : repérage de la facecam sur les visages des images d'un clip,
signal gardé sur le clip, garde-fou du cadrage décidé par l'IA, cadrage sûr après un montage raté. Fonctions pures."""
import pytest

from src.cm.apps.clip import analyze, framing

FACECAM = [0.82, 0.05, 0.08, 0.12, 0.86, 0.1]       # petit visage en haut à droite (x, y, w, h, nez)
WIDE = [0.45, 0.3, 0.12, 0.2, 0.51, 0.4]            # visage moyen au centre : plan large
BIG = [0.35, 0.15, 0.3, 0.5, 0.5, 0.4]              # personne face caméra
THIRD = [0.27, 0.22, 0.12, 0.21]                    # personne seule au tiers, plan moyen
THIRD_FAR = [0.215, 0.2825, 0.09, 0.135]            # personne au tiers, visage de 1,2 % centré en (0,26, 0,35)
DUO = [[0.25, 0.25, 0.1, 0.15], [0.65, 0.25, 0.1, 0.15]]   # podcast, deux visages symétriques
BIG_TOP = [0.83, 0.145, 0.1, 0.18]                  # facecam en haut à droite, visage de 18 % de la hauteur, centre (0,88, 0,235)
BIG_BOTTOM = [0.07, 0.67, 0.1, 0.18]                # facecam en bas à gauche, visage de 18 % de la hauteur, centre (0,12, 0,76)
DUO_WIDE = [[0.13, 0.22, 0.08, 0.14], [0.79, 0.22, 0.08, 0.14]]   # podcast en plan large, centres (0,17, 0,29) et (0,83, 0,29)
TRIO = [DUO_WIDE[0], [0.46, 0.22, 0.08, 0.14], DUO_WIDE[1]]       # trois personnes, centres x = 0,17 / 0,50 / 0,83, y = 0,29
GAME = [[0.3, 0.5, 0.08, 0.12], [0.45, 0.6, 0.08, 0.12], [0.6, 0.4, 0.08, 0.12]]  # personnage de jeu qui se déplace
GUEST = [0.745, 0.05, 0.08, 0.12]                   # 2e personne dans la facecam, centre (0,785, 0,11) : 0,075 de FACECAM
POSTER = [0.91, 0.12, 0.05, 0.08]                   # poster derrière le streamer, centre (0,935, 0,16) : 0,075 et 0,05
NPC = [0.46, 0.45, 0.08, 0.12]                      # personnage fixe au centre de l'écran, centre (0,5, 0,51)


def _images(*per_image):
    return [(float(i), list(boxes)) for i, boxes in enumerate(per_image)]


# --------------------------------------------------------------------------- repérage (CA1)

def test_small_corner_face_on_two_images_of_three_is_a_facecam():
    moved = [FACECAM[0] + 0.01, FACECAM[1] + 0.01, *FACECAM[2:]]
    found = framing.detect(_images([FACECAM], [moved], []))
    assert found == {"boxes": [FACECAM[:4], [round(v, 3) for v in moved[:4]]], "seen": 2, "images": 3}


@pytest.mark.parametrize("box", [BIG_TOP, BIG_BOTTOM], ids=["grande-haut-droite", "grande-bas-gauche"])
def test_large_facecam_in_a_corner_is_a_facecam(box):
    found = framing.detect(_images([box], [box], [box]))
    assert found is not None and found["boxes"] == [box] * 3


def test_facecam_with_a_moving_game_face_is_a_facecam():
    found = framing.detect(_images(*([FACECAM, game] for game in GAME)))
    assert found == {"boxes": [FACECAM[:4]] * 3, "seen": 3, "images": 3}


@pytest.mark.parametrize("near", [GUEST, POSTER], ids=["deux-personnes", "poster"])
def test_other_stable_face_inside_the_facecam_is_still_a_facecam(near):
    found = framing.detect(_images([FACECAM, near], [FACECAM, near], [FACECAM, near]))
    assert found == {"boxes": [FACECAM[:4]] * 3, "seen": 3, "images": 3}


def test_stable_face_far_from_the_facecam_refuses_it():
    assert framing.detect(_images([FACECAM, NPC], [FACECAM, NPC], [FACECAM, NPC])) is None


@pytest.mark.parametrize("per_image", [
    ([WIDE], [WIDE], [WIDE]),                 # plan large centré
    ([THIRD], [THIRD], [THIRD]),              # personne seule au tiers
    ([THIRD_FAR], [THIRD_FAR], [THIRD_FAR]),  # personne au tiers, petit visage
    (DUO, DUO, DUO),                          # podcast à deux
    (DUO_WIDE, DUO_WIDE, DUO_WIDE),           # podcast à deux en plan large, visages près des bords
    (TRIO, TRIO, TRIO),                       # trois personnes en plan large
    ([FACECAM], [], []),                      # coin sur une seule image
    ([FACECAM], [BIG], [FACECAM]),            # un grand visage à l'image
    ([FACECAM], [[0.1, 0.8, 0.08, 0.12]], []),  # deux coins différents, chacun sur une image
    ([], [], []),                             # aucun visage
    (),                                       # aucune image
], ids=["plan-large", "tiers", "tiers-petit-visage", "podcast-duo", "podcast-duo-large", "trio", "une-image", "grand-visage", "coins-differents",
        "aucun-visage", "aucune-image"])
def test_not_a_facecam(per_image):
    assert framing.detect(_images(*per_image)) is None


def test_single_image_is_never_enough():
    assert framing.detect(_images([FACECAM])) is None


# --------------------------------------------------------------------------- signal et garde-fou (CA2, CA3)

def test_signal_from_detection_or_claude():
    found = framing.detect(_images([FACECAM], [FACECAM], [FACECAM]))
    sig = framing.signal({"value": False, "reason": "pas de facecam"}, found)
    assert sig["value"] is True and sig["boxes"] == [FACECAM[:4]] * 3 and "3 images sur 3" in sig["reason"]
    assert framing.signal({"value": True, "reason": "webcam en haut à droite"}, None) == \
        {"value": True, "reason": "webcam en haut à droite"}
    assert framing.signal(None, None)["value"] is False


@pytest.mark.parametrize("asked", ["auto", "center", "left", "right"])
def test_guard_turns_a_crop_into_layers_on_a_facecam_clip(asked):
    decided = {"style": {"value": "pop", "reason": "r"}, "framing": {"value": asked, "reason": "une personne parle"}}
    out = framing.guard(decided, {"value": True, "reason": "facecam"})
    assert out["framing"]["value"] == "compose" and out["framing"]["asked"] == asked
    assert out["framing"]["reason"] == (framing.AUTO_REASON if asked == "auto" else framing.FIXED_REASON)
    assert asked not in out["framing"]["reason"]
    assert out["style"] == decided["style"] and decided["framing"]["value"] == asked


@pytest.mark.parametrize("kept", ["blur", "compose"])
def test_guard_keeps_blur_and_compose(kept):
    decided = {"framing": {"value": kept, "reason": "r"}}
    assert framing.guard(decided, {"value": True, "reason": "facecam"}) == decided


def test_guard_leaves_a_clip_without_facecam_alone():
    decided = {"framing": {"value": "auto", "reason": "une personne parle"}}
    assert framing.guard(decided, {"value": False, "reason": "aucune"}) == decided
    assert framing.guard({}, {"value": True, "reason": "facecam"}) == {}


def test_checked_adds_the_signal_and_reads_answers_without_facecam():
    decided = {"framing": {"value": "auto", "reason": "r"}}
    out = framing.checked(decided, _images([FACECAM], [FACECAM], [WIDE]))
    assert out["framing"]["value"] == "compose" and out["facecam"]["value"] is True
    out = framing.checked(decided, [])
    assert out["framing"] == decided["framing"] and out["facecam"] == {"value": False, "reason": "Aucune facecam repérée."}


# --------------------------------------------------------------------------- réponse de Claude, cadrage provisoire (CA3, CA5)

def test_clean_decisions_reads_facecam_when_present():
    raw = {"screen": "", "clips": [{"id": "c1", "facecam": {"value": True, "reason": "webcam"}},
                                   {"id": "c2", "facecam": {"value": "oui", "reason": "?"}},
                                   {"id": "c3", "style": {"value": "pop", "reason": "r"}}]}
    clips = analyze.clean_decisions(raw, ["c1", "c2", "c3"])["clips"]
    assert clips["c1"]["facecam"] == {"value": True, "reason": "webcam"}
    assert "facecam" not in clips["c2"] and "facecam" not in clips["c3"]
    assert "facecam" in analyze.SETTINGS_SCHEMA["properties"]["clips"]["items"]["required"]


@pytest.mark.parametrize("decided,layout", [("compose", "blur"), ("auto", "auto"), ("blur", "blur")])
def test_apply_settings_provisional_layout(decided, layout):
    clip = analyze.apply_settings({"id": "c1", "layout": "auto"}, {"framing": {"value": decided, "reason": "r"}})
    assert clip["layout"] == layout and clip["ai_settings"]["framing"]["value"] == decided


# --------------------------------------------------------------------------- cadrage sûr (CA4)

@pytest.mark.parametrize("box", [FACECAM[:4], [0.04, 0.8, 0.08, 0.12]], ids=["haut-droite", "bas-gauche"])
def test_safe_framing_puts_the_head_on_the_facecam(box):
    patch = framing.safe_framing({"value": True, "reason": "r", "boxes": [box]}, 16 / 9)
    assert patch["layout"] == "compose" and patch["composition"]["template"] == "facecam_haut"
    head = next(lay for lay in patch["composition"]["layers"] if lay["name"] == "Tête")["src"]
    cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
    assert head["x"] <= cx <= head["x"] + head["w"] and head["y"] <= cy <= head["y"] + head["h"]


@pytest.mark.parametrize("facecam", [None, {"value": False, "reason": "aucune"}])
def test_safe_framing_without_facecam_is_blur(facecam):
    assert framing.safe_framing(facecam, 16 / 9) == {"layout": "blur"}


def test_fallback_notes_layout_template_and_error():
    clip = {"id": "c1", "ai_settings": {"facecam": {"value": True, "reason": "r"}}}
    patch = framing.fallback(clip, 16 / 9, "x" * 400)
    assert patch["layout"] == "compose" and patch["composition"]["template"] == "facecam_haut"
    assert patch["montage_fallback"] == {"layout": "compose", "template": "facecam_haut", "error": "x" * 300}
    assert framing.fallback({"id": "c2"}, 16 / 9, "raté")["montage_fallback"] == \
        {"layout": "blur", "template": None, "error": "raté"}


# --------------------------------------------------------------------------- correction de topic_offscreen (CA7)

TOPIC = [{"kind": "topic_offscreen", "detail": "On parle du jeu, seule la facecam est à l'image."}]
SAFE = {"layout": "compose", "composition": {"template": "facecam_haut", "layers": [{"id": "l1"}, {"id": "l2"}]}}


@pytest.mark.parametrize("layout", ["auto", "center", "left", "right"])
def test_topic_offscreen_on_a_crop_takes_the_safe_framing(layout):
    assert framing.topic_fix({"layout": layout}, {}, TOPIC, SAFE) == SAFE
    assert framing.topic_fix({"layout": layout}, {"sub_bottom": 0.6}, TOPIC, {"layout": "blur"}) == \
        {"sub_bottom": 0.6, "layout": "blur"}


def test_topic_offscreen_on_a_crop_uses_the_clip_layers_first():
    clip = {"layout": "auto", "composition": {"layers": [{"id": "l1"}]}}
    assert framing.topic_fix(clip, {}, TOPIC, SAFE) == {"layout": "compose"}


LOST = [{"kind": "subject_lost", "detail": "Suivi perdu.", "layer": lid} for lid in ("l1", "l2")]


@pytest.mark.parametrize("framing_asked, problems", [("auto", TOPIC), ("keep", TOPIC + LOST)],
                         ids=["claude-auto", "suivi-perdu"])
def test_topic_offscreen_on_a_clip_leaving_its_layers_takes_the_safe_framing(framing_asked, problems):
    """Clip sans facecam déjà en calques que la correction ramène en recadrage (demandé par Claude, ou suivi perdu de
    tous ses calques) : cadrage sûr, jamais `{"layout": "compose"}` qui le remettrait au même rendu."""
    from src.cm.apps.clip import review
    clip = {"layout": "compose", "composition": {"layers": [{"id": "l1"}, {"id": "l2"}]}}
    fix = {"style": "keep", "sub_bottom": -1, "hook_top": -1, "framing": framing_asked, "remove_layers": []}
    blur = framing.safe_framing(None, 16 / 9)
    fixed = review.fix_patch(clip, fix, problems, blur)
    assert fixed == {"layout": "auto"}
    assert framing.topic_fix(clip, fixed, problems, blur) == {"layout": "blur"}


def test_topic_fix_leaves_out_the_framing_the_clip_already_has():
    """Clip sans facecam déjà en « blur » que Claude veut remettre en « auto » : le cadrage sûr est celui qu'il a, le
    patch est vide et aucun nouveau rendu identique n'est lancé."""
    blur = framing.safe_framing(None, 16 / 9)
    assert framing.topic_fix({"layout": "blur"}, {"layout": "auto"}, TOPIC, blur) == {}
    assert framing.topic_fix({"layout": "blur"}, {"layout": "auto", "style": "sobre"}, TOPIC, blur) == {"style": "sobre"}
    assert framing.topic_fix(SAFE, {"layout": "auto"}, TOPIC, SAFE) == {}
    on_template = {"layout": "compose", "composition": {"template": "facecam_haut", "layers": [{"id": "l1"}]}}
    assert framing.topic_fix(on_template, {"layout": "auto"}, TOPIC, SAFE) == {"composition": SAFE["composition"]}


@pytest.mark.parametrize("clip, patch, problems", [
    ({"layout": "blur"}, {}, TOPIC),                                 # vidéo entière déjà
    ({"layout": "compose", "composition": {"layers": [{"id": "l1"}]}}, {}, TOPIC),
    ({"layout": "auto"}, {"layout": "blur"}, TOPIC),                   # la correction de Claude quitte le recadrage
    ({"layout": "auto"}, {}, [{"kind": "face_cut", "detail": "Visage coupé."}]),
], ids=["blur", "calques", "fix-blur", "autre-probleme"])
def test_topic_fix_leaves_other_cases_alone(clip, patch, problems):
    assert framing.topic_fix(clip, patch, problems, SAFE) == patch
