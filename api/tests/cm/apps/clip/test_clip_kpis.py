"""Proto Cut : note du moment (grille de Claude ou estimée), auto-critique du montage, note du montage, plateformes, vues
estimées et médianes des comptes connectés (docs/PROTO_CUT_KPIS.md). Sans base, sans réseau (Claude simulé)."""
import json
from types import SimpleNamespace

import pytest

@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Proto Cut pointé sur un dossier jetable (réglages vides)."""
    from src.cm.apps.clip import config
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(config, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(config, "MODELS", tmp_path / "models")
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    return tmp_path


GRID = {"hook": 80, "flow": 70, "payoff": 75, "emotion": 60, "share": 50, "trend": 50, "why": "Chute nette, partage moyen."}


def _segments(n=60):
    texts = ["Pourquoi personne ne parle de ça ?", "Parce que vous avez peur !", "On a testé 3 fois.",
             "Résultat : incroyable.", "Donc voilà la réponse."]
    return [{"s": i * 5.0, "e": i * 5.0 + 4.8, "t": texts[i % len(texts)]} for i in range(n)]


def _walk(schema, path="$"):
    """Toutes les sous-parties d'un schéma (pour vérifier les contraintes des sorties structurées)."""
    yield path, schema
    for k, v in (schema.get("properties") or {}).items():
        yield from _walk(v, f"{path}.{k}")
    if isinstance(schema.get("items"), dict):
        yield from _walk(schema["items"], f"{path}[]")


# --------------------------------------------------------------------------- note du moment

def test_schemas_fit_structured_outputs():
    """Objets fermés, tous les champs requis, pas de contrainte numérique (refusée par les sorties structurées)."""
    from src.cm.apps.clip import analyze, montage
    for schema in (analyze.CLIP_SCHEMA, montage.SCHEMA):
        for path, node in _walk(schema):
            assert not {"minimum", "maximum", "minLength", "maxLength"} & set(node), path
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False, path
                assert set(node["required"]) == set(node["properties"]), path
    clip = analyze.CLIP_SCHEMA["properties"]["clips"]["items"]
    assert "score" not in clip["properties"]                    # la note globale n'est jamais demandée à Claude
    assert {"scores", "advice", "platforms"} <= set(clip["required"])
    assert set(clip["properties"]["scores"]["required"]) == {"hook", "flow", "payoff", "emotion", "share", "trend", "why"}
    assert clip["properties"]["platforms"]["items"]["properties"]["id"]["enum"] == ["tiktok", "reels", "shorts"]
    assert {"score", "advice"} <= set(montage.SCHEMA["required"])
    assert "Ne donne pas de note globale" in analyze.SYSTEM and "1re seconde" in montage.SYSTEM


def test_score_is_weighted_and_hook_gated():
    from src.cm.apps.clip.analyze import WEIGHTS, score_from
    assert abs(sum(WEIGHTS.values()) - 1) < 1e-9
    assert score_from({k: 50 for k in WEIGHTS}) == 50
    assert score_from(GRID) == round(.25 * 80 + .2 * 70 + .2 * 75 + .15 * 60 + .15 * 50 + .05 * 50)   # 68
    weak_hook = {**GRID, "hook": 20}
    # Accroche à 20 : pondération (−15) et pénalité (40 − 20) × 0,5 = −10.
    assert score_from(weak_hook) == round(.25 * 20 + .2 * 70 + .2 * 75 + .15 * 60 + .15 * 50 + .05 * 50 - 10)
    assert score_from({k: 500 for k in WEIGHTS}) == 100 and score_from({k: "x" for k in WEIGHTS}) == 0


def test_finalize_recomputes_score_from_grid():
    """Une note globale donnée par le modèle n'est jamais recopiée ; grille, conseils et plateformes nettoyés."""
    from src.cm.apps.clip.analyze import finalize
    segs = _segments()
    raw = {"clips": [
        {"start": 10, "end": 40, "title": "a", "hook": "h", "score": 99, "hashtags": [],
         "scores": {**GRID, "hook": 10, "flow": 20}, "advice": ["Coupe le début."], "platforms": []},
        {"start": 100, "end": 130, "title": "b", "hook": "h", "hashtags": [], "scores": {**GRID, "share": 140},
         "advice": ["  ", "Mets la chute en accroche.", "a", "b", "c", "d"],
         "platforms": [{"id": "reels", "fit": 60, "why": "r"}, {"id": "tiktok", "fit": 90, "why": "t"},
                       {"id": "tiktok", "fit": 10, "why": "doublon"}, {"id": "facebook", "fit": 99, "why": "?"}]},
    ]}
    clips = finalize(raw, segs, {"clips": 5, "min_sec": 20, "max_sec": 40}, 300)
    assert [c["title"] for c in clips] == ["b", "a"]                       # classés par la note recalculée
    b = clips[0]
    assert b["scores"]["share"] == 100 and b["scores"]["estimated"] is False and b["scores"]["why"]
    assert b["score"] == round(.25 * 80 + .2 * 70 + .2 * 75 + .15 * 60 + .15 * 100 + .05 * 50)
    assert clips[1]["score"] < 50                                          # 99 ignoré
    assert b["advice"] == ["Mets la chute en accroche.", "a", "b", "c"]      # 4 au plus, vides retirés
    assert [p["id"] for p in b["platforms"]] == ["tiktok", "reels"] and b["platforms"][0]["fit"] == 90
    # Ancien format (score seul, pas de grille) : toujours accepté.
    old = finalize({"clips": [{"start": 10, "end": 40, "score": 64, "title": "x", "hook": "", "hashtags": []}]},
                   segs, {"clips": 1, "min_sec": 20, "max_sec": 40}, 300)
    assert old[0]["score"] == 64 and "scores" not in old[0]


def test_with_claude_returns_grid(monkeypatch):
    import anthropic
    from src.cm.apps.clip import analyze
    seen = {}
    data = {"summary": "S", "clips": [{"start": 20, "end": 45, "title": "T", "hook": "H", "reason": "R", "scores": GRID,
                                       "advice": ["Coupe les 2 premières secondes."], "caption": "C", "hashtags": ["#a"],
                                       "platforms": [{"id": "shorts", "fit": 70, "why": "savoir"}]}]}

    class FakeMessages:
        def create(self, **kw):
            seen.update(kw)
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(data))],
                                   model=kw["model"], usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                                                                           cache_read_input_tokens=0, cache_creation_input_tokens=0))

    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages())))
    raw, usage = analyze.with_claude("k", "claude-opus-5-5", "medium", {"title": "V"}, _segments(), {"clips": 3, "min_sec": 20, "max_sec": 40})
    assert seen["output_config"]["format"]["schema"] is analyze.CLIP_SCHEMA and usage["output_tokens"] == 200
    clips = analyze.finalize(raw, _segments(), {"clips": 3, "min_sec": 20, "max_sec": 40}, 300)
    assert clips[0]["score"] == 68 and clips[0]["advice"] == ["Coupe les 2 premières secondes."]
    assert clips[0]["platforms"] == [{"id": "shorts", "fit": 70, "why": "savoir"}]


def test_heuristic_fills_the_same_grid_marked_estimated():
    from src.cm.apps.clip import analyze
    raw = analyze.heuristic({"duration": 300, "peaks": [{"t": 150, "value": 0.8}]}, _segments(), {"clips": 3, "min_sec": 20, "max_sec": 40})
    c = raw["clips"][0]
    assert c["start"] == 135.0 and c["scores"]["estimated"] is True and "sans IA" in c["scores"]["why"]
    assert set(analyze.WEIGHTS) <= set(c["scores"]) and all(0 <= c["scores"][k] <= 100 for k in analyze.WEIGHTS)
    assert c["score"] == analyze.score_from(c["scores"]) and 1 <= len(c["advice"]) <= 3
    flat = analyze.heuristic_scores([{"s": 0, "e": 30, "t": "euh bon alors"}], 0, 30)
    lively = analyze.heuristic_scores(_segments(), 0, 30, peak=1.0)
    assert analyze.score_from(lively) > analyze.score_from(flat)        # questions, chiffres, débit, pic d'audience
    clips = analyze.finalize(raw, _segments(), {"clips": 3, "min_sec": 20, "max_sec": 40}, 300)
    assert clips and all(x["scores"]["estimated"] for x in clips)


# --------------------------------------------------------------------------- montage

def test_montage_critique_kept_in_composition():
    from src.cm.apps.clip import montage
    raw = {"template": "plein", "reason": "r", "background": "blur", "score": 140, "advice": ["Agrandis la tête.", " ", "b", "c", "d"],
           "layers": [{"name": "Tête", "src": {"x": 0.3, "y": 0, "w": 0.3, "h": 1}, "dst": {"x": 0, "y": 0, "w": 1, "h": 1},
                       "shape": "rect", "border": False, "track": False, "track_t": 0, "start": -1, "end": -1,
                       "enter": "cut", "exit": "cut"}]}
    comp = montage.to_composition(raw, {"start": 10, "end": 40}, [], 16 / 9)
    assert comp["score"] == 100 and comp["advice"] == ["Agrandis la tête.", "b", "c"]
    assert montage.to_composition({**raw, "score": None, "advice": None}, {"start": 10, "end": 40}, [], 16 / 9)["score"] is None


def _clip(**kw):
    base = {"id": "c1", "start": 10.0, "end": 45.0, "hook": "Le secret que personne ne dit", "score": 70, "style": "karaoke",
            "layout": "auto", "scores": {**GRID, "estimated": False}}
    base.update(kw)
    return base


TOP_BOTTOM = {"layers": [
    {"id": "l1", "name": "Jeu", "src": {}, "dst": {"x": 0, "y": 0.35, "w": 1, "h": 0.65}, "track": None, "start": None, "end": None},
    {"id": "l2", "name": "Tête", "src": {}, "dst": {"x": 0, "y": 0, "w": 1, "h": 0.35}, "track": None, "start": None, "end": None}]}


def test_montage_score_good_and_bad(pc):
    from src.cm.apps.clip.kpis import montage_score
    good = montage_score(_clip(layout="compose", composition=TOP_BOTTOM), TOP_BOTTOM, {})
    assert good["score"] >= 90 and good["advice"] == [] and all(d["ok"] for d in good["details"].values())
    # Sous-titres sous la légende et sous les boutons, accroche longue, tête minuscule posée dans la bande des sous-titres,
    # trop de calques, apparition tardive, suivi raté, 2 min 30, sous-titres statiques.
    tiny_face = {"id": "l2", "name": "Visage", "dst": {"x": 0.4, "y": 0.8, "w": 0.15, "h": 0.1}, "start": None, "end": None}
    late = [{"id": f"l{i}", "name": f"Zone {i}", "dst": {"x": 0, "y": 0, "w": 1, "h": 0.3}, "start": 2.0, "end": None,
             "track": {"t": 12, "points": []}} for i in range(3, 7)]
    comp = {"layers": [tiny_face, *late], "score": 30, "advice": ["Recommence."]}
    bad_clip = _clip(layout="compose", composition=comp, sub_bottom=0.9, sub_side=0.05, hook_top=0.02, end=160.0,
                     hook="Voici une accroche bien trop longue pour un téléphone, vraiment…", style="sobre")
    bad = montage_score(bad_clip, comp, {})
    d = bad["details"]
    assert bad["score"] < 50
    for key in ("safe_zone", "hook", "first_second", "face", "layers", "overlap", "tracking", "duration", "subtitles"):
        assert d[key]["ok"] is False, key
    assert d["ia"] == {"score": 30, "advice": ["Recommence."]}
    assert len(bad["advice"]) == 5 and bad["advice"][0].startswith(("Remonte", "Garde", "Place"))
    assert "Visage" in d["overlap"]["note"]                          # majuscules des noms gardées


def test_montage_score_layouts_and_placement(pc):
    from src.cm.apps.clip import store
    from src.cm.apps.clip.kpis import montage_score
    assert montage_score(_clip(layout="blur"), None, {})["details"]["face"]["ok"] is False
    assert montage_score(_clip(layout="track"), None, {})["details"]["face"]["ok"] is False      # cible pas choisie
    assert montage_score(_clip(layout="track", target={"t": 12}), None, {})["details"]["face"]["ok"] is True
    # Emplacement : clip > options du projet > réglages.
    store.save_settings({"sub_bottom": 0.9})
    assert montage_score(_clip(), None, {})["details"]["safe_zone"]["ok"] is False
    assert montage_score(_clip(), None, {"options": {"sub_bottom": 0.7}})["details"]["safe_zone"]["ok"] is True
    assert montage_score(_clip(sub_bottom=0.72), None, {})["details"]["safe_zone"]["ok"] is True
    # Suivi : qualité donnée par le traqueur, sinon densité des points.
    tracked = {"layers": [{**TOP_BOTTOM["layers"][0], "track": {"t": 12, "points": [], "quality": 0.9}}, TOP_BOTTOM["layers"][1]]}
    assert montage_score(_clip(layout="compose"), tracked, {})["details"]["tracking"]["points"] == 9


# --------------------------------------------------------------------------- plateformes et vues

def test_views_from_own_baseline_scale_with_score(pc):
    from src.cm.apps.clip import kpis
    base = {"tiktok": {"median_views": 4000, "followers": 12000, "posts": 20, "sigma": 1.0},
            "instagram": {"median_views": 900, "followers": 3000, "posts": 6},
            "youtube": {"median_views": 500, "posts": 2}}
    k = kpis.for_clip(_clip(), {}, base)
    v = k["views"]
    assert set(v) == {"tiktok", "reels", "shorts"} and all(v[p]["low"] < v[p]["mid"] < v[p]["high"] for p in v)
    assert k["model"]["tiktok"]["source"] == "compte" and k["model"]["reels"]["source"] == "compte"
    assert k["model"]["shorts"]["source"] == "repère"                     # 2 vidéos : pas assez pour une médiane
    assert k["model"]["tiktok"]["confidence"] == "bonne" and k["confidence"] == "moyenne"   # Reels : 6 vidéos
    # Médiane × exp(σ ρ z) × (0,75 + 0,5 × adéquation) ; fourchette 10e-90e centile.
    import math
    s = 0.75 * 70 + 0.25 * k["score"]["montage"]
    fit = next(p["fit"] for p in k["platforms"] if p["id"] == "tiktok")
    mid = 4000 * math.exp(0.5 * (s - 50) / 25) * (0.75 + 0.5 * fit / 100)
    assert abs(v["tiktok"]["mid"] - mid) / mid < 0.06
    assert abs(v["tiktok"]["high"] / v["tiktok"]["mid"] - math.exp(1.2816 * math.sqrt(0.75))) < 0.15
    low = kpis.for_clip(_clip(score=20, scores={k2: 20 for k2 in GRID if k2 != "why"}), {}, base)
    assert low["views"]["tiktok"]["mid"] < kpis.for_clip(_clip(score=90), {}, base)["views"]["tiktok"]["mid"]
    assert low["views"]["tiktok"]["mid"] < 4000 < v["tiktok"]["mid"]
    assert "Estimation, pas une promesse" in k["basis"] and "4 000" in k["basis"]


def test_views_without_baseline_use_public_tiers(pc):
    from src.cm.apps.clip import kpis
    k = kpis.for_clip(_clip(), {}, None)
    assert k["confidence"] == "faible" and all(m["source"] == "repère" for m in k["model"].values())
    assert "nouveau compte" in k["basis"] and any("Connecte" in a for a in k["advice"])
    big = kpis.for_clip(_clip(), {}, {"tiktok": {"followers": 75_000}})
    assert big["views"]["tiktok"]["mid"] > k["views"]["tiktok"]["mid"] and "50 000 à 100 000" in big["basis"]
    # Repère public = moyenne ramenée à une médiane (× exp(−σ²/2)).
    assert big["model"]["tiktok"]["median"] == round(9_900 * 0.6065306597)


def test_duration_limits_and_platform_fit(pc):
    from src.cm.apps.clip import kpis
    long = kpis.for_clip(_clip(end=10 + 200.0), {}, None)          # 3 min 20 : plus un Short ni un Reel
    fits = {p["id"]: p for p in long["platforms"]}
    assert fits["shorts"]["fit"] == 0 and fits["reels"]["fit"] == 0 and long["views"]["shorts"] == {"low": 0, "mid": 0, "high": 0}
    assert long["duration_ok"]["shorts"]["ok"] is False and "180 s" in fits["shorts"]["why"]
    assert long["platforms"][0]["id"] == "tiktok" and long["advice"][0].startswith("Publie d'abord sur TikTok")
    # Grille : une forte envie de partager favorise Reels, une forte chute et rétention favorisent Shorts.
    share = kpis.platform_fit(_clip(scores={"hook": 50, "flow": 50, "payoff": 50, "emotion": 50, "share": 100, "trend": 50}))
    payoff = kpis.platform_fit(_clip(scores={"hook": 50, "flow": 100, "payoff": 100, "emotion": 50, "share": 50, "trend": 50}))
    assert share[0]["id"] == "reels" and payoff[0]["id"] == "shorts"
    # Avis de Claude moyenné avec la grille.
    claude = kpis.platform_fit(_clip(platforms=[{"id": "tiktok", "fit": 0, "why": "hors sujet"}]))
    assert next(p for p in claude if p["id"] == "tiktok")["why"] == "hors sujet"


def test_attach_fills_every_clip_and_never_raises(pc):
    from src.cm.apps.clip import kpis
    job = {"options": {"layout": "auto"}, "clips": [
        _clip(), _clip(id="c2", layout="compose", composition=TOP_BOTTOM),
        {"id": "c3", "start": 0, "end": 30, "score": None, "title": "à la main"},            # clip « à la main »
        {"id": "c4", "start": "x", "end": None, "composition": "pas un dict", "layout": "compose"}]}
    kpis.attach(job)
    for c in job["clips"]:
        assert isinstance(c["montage_kpi"]["score"], int) and isinstance(c["kpis"]["views"]["tiktok"]["mid"], int), c["id"]
        assert c["kpis"]["confidence"] == "faible"
    assert job["clips"][2]["kpis"]["score"]["moment"] == 50
    json.dumps(job, ensure_ascii=False)                                   # tout se sérialise (job.json)


# --------------------------------------------------------------------------- comptes connectés

def test_summarize_views_median_and_spread():
    from src.cm.apps.clip.kpis import summarize_views
    assert summarize_views([]) == {}
    assert summarize_views([100, 300, 200]) == {"median_views": 200, "posts": 3}
    s = summarize_views([100, 200, 400, 800, 1600, 3200, 6400, 12800])
    assert s["median_views"] == 1200 and s["posts"] == 8 and 1.0 < s["sigma"] <= 2.5


@pytest.mark.asyncio
async def test_baselines_never_raise():
    from src.cm.apps.clip.kpis import baselines

    class Broken:
        async def execute(self, *a, **kw):
            raise RuntimeError("base injoignable")
    assert await baselines(None, user_id=1) == {}
    assert await baselines(Broken()) == {}                                # sans personne : rien
    assert await baselines(Broken(), user_id=1) == {}


@pytest.mark.asyncio
async def test_baselines_reads_accounts_videos_and_followers():
    """Requêtes simulées : comptes de la personne, vues des vidéos récentes, dernier relevé d'abonnés."""
    from src.cm.apps.clip.kpis import baselines

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def scalars(self):
            return iter(self.rows)

    class FakeDb:
        def __init__(self):
            self.video_sql = []

        async def execute(self, stmt):
            sql = str(stmt)
            if "memberships" in sql:
                return Result([7])
            if "FROM instagram_accounts" in sql:
                return Result([])
            if "FROM tiktok_accounts" in sql or "FROM youtube_accounts" in sql:
                return Result([3])
            if "cm_videos" in sql:
                self.video_sql.append(sql)
                return Result([1000, 2000, 3000, 4000, 5000, None])
            if "cm_account_stats" in sql:
                return Result([15000, 9000])
            return Result([])

    db = FakeDb()
    out = await baselines(db, user_id=1)
    assert len(db.video_sql) == 2 and all("published_at" in q and "LIMIT" in q for q in db.video_sql)
    assert "duration_sec <=" in db.video_sql[1]                          # YouTube : Shorts seulement (3 min au plus)
    assert set(out) == {"tiktok", "shorts"}
    assert out["tiktok"]["median_views"] == 3000 and out["tiktok"]["posts"] == 5 and out["tiktok"]["followers"] == 15000
    assert out["tiktok"]["accounts"] == 1 and "sigma" in out["tiktok"]
