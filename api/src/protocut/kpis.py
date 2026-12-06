"""Indicateurs d'un clip Proto Cut : note du montage, plateformes, vues estimées, conseils (docs/PROTO_CUT_KPIS.md).

Tout est calculé ici, sans réseau ni appel à Claude (sauf `baselines`, qui lit la base de cm) : `attach(job)` est le seul
point d'entrée pour le reste de Proto Cut ; il remplit `clip["montage_kpi"]` puis `clip["kpis"]` de chaque clip.

Champs d'un clip (tous les textes en français) :
    clip["score"]       int 0-100 : note du MOMENT, calculée par analyze.score_from à partir de la grille
    clip["scores"]      {"hook", "flow", "payoff", "emotion", "share", "trend": int 0-100,
                         "why": str, "estimated": bool}       # estimated : grille estimée sans IA (analyze.heuristic)
    clip["advice"]      [str]                                 # 2-4 conseils sur le moment
    clip["platforms"]   [{"id": "tiktok"|"reels"|"shorts", "fit": int, "why": str}]   # avis de Claude, facultatif
    clip["montage_kpi"] = montage_score(...) :
        {"score": int 0-100,
         "details": {<contrôle>: {"ok": bool, "points": int, "max": int, "note": str}, …,
                     "ia": {"score": int|None, "advice": [str]}},          # auto-critique de Claude, si montage IA
         "advice": [str]}                                                  # du plus coûteux au moins coûteux
    clip["kpis"] = for_clip(...) :
        {"platforms": [{"id", "fit": int 0-100, "why": str}],              # de la meilleure à la moins bonne
         # confidence : celle des plateformes calées sur le compte ; chaque plateforme a la sienne dans model
         "views": {"tiktok"|"reels"|"shorts": {"low": int, "mid": int, "high": int}},
         "basis": str, "confidence": "faible"|"moyenne"|"bonne",
         "advice": [str],
         "duration_ok": {<plateforme>: {"ok": bool, "ideal": [s, s], "max": s, "note": str}},
         "score": {"moment": int, "montage": int, "combined": int},
         "model": {<plateforme>: {"median": int, "source": "compte"|"repère", "sigma": float,
                                  "multiplier": float, "posts": int, "followers": int|None,
                                  "confidence": "faible"|"moyenne"|"bonne"}}}

Vues estimées (fourchette 10e-90e centile, jamais une promesse) :
    S     = 0,75 × note du moment + 0,25 × note du montage
    z     = (S − 50) / 25, borné à [−2, 2]
    mid   = médiane × exp(σ × ρ × z) × (0,75 + 0,5 × adéquation / 100) × facteur de durée
            (facteur de durée : idéale 1, acceptable 0,85, trop longue 0,7, au-delà de la limite 0)
    low   = mid × exp(−1,2816 × σ × √(1 − ρ²)),  high = mid × exp(+1,2816 × σ × √(1 − ρ²))
    médiane : celle des dernières vidéos du compte (`baselines`), sinon un repère public par palier d'abonnés
    (moyenne Socialinsider 2025 ramenée à une médiane : × exp(−σ²/2)) ; σ = dispersion des vues du compte
    (log-normale, mesurée sur ses vidéos), 1,0 par défaut ; ρ = 0,5 : corrélation supposée entre une note avant
    publication et les vues (honnête : une note prédit une tendance, pas un chiffre).
"""
from __future__ import annotations

import math
from typing import Optional

from . import cuts

PLATFORMS = ("tiktok", "reels", "shorts")
NAMES = {"tiktok": "TikTok", "reels": "Reels", "shorts": "Shorts"}
ALIASES = {"tiktok": "tiktok", "reels": "reels", "instagram": "reels", "shorts": "shorts", "youtube": "shorts"}

# Durées (s) : idéal, acceptable, limite de la plateforme. TikTok : portée croissante avec la durée (Buffer 2025) mais
# tiers viral plus court (médiane 41 s, OpusClip 2026) ; Reels et Shorts : 3 min au plus (Instagram, janv. 2025 ;
# YouTube, oct. 2024).
DURATIONS = {
    "tiktok": {"ideal": (21, 60), "ok": (10, 180), "max": 600},
    "reels": {"ideal": (15, 45), "ok": (7, 90), "max": 180},
    "shorts": {"ideal": (20, 60), "ok": (10, 120), "max": 180},
}
DURATION_FACTOR = {"ideal": 1.0, "ok": 0.85, "long": 0.7, "over": 0.0}

# Poids de la grille du moment par plateforme (adéquation « contenu ») : TikTok pousse l'accroche, la tendance et
# le débat ; Instagram classe sur temps regardé, j'aime et envois par personne touchée (Mosseri, janv. 2025) ;
# YouTube Shorts sur « vu / balayé » puis rétention et chute.
PLATFORM_WEIGHTS = {
    "tiktok": {"hook": 0.30, "flow": 0.20, "payoff": 0.10, "emotion": 0.15, "share": 0.10, "trend": 0.15},
    "reels": {"hook": 0.20, "flow": 0.20, "payoff": 0.10, "emotion": 0.15, "share": 0.30, "trend": 0.05},
    "shorts": {"hook": 0.30, "flow": 0.25, "payoff": 0.25, "emotion": 0.05, "share": 0.10, "trend": 0.05},
}
PLATFORM_WHY = {
    "tiktok": "accroche et tendance comptent le plus",
    "reels": "les envois en message privé et le temps regardé comptent le plus",
    "shorts": "« vu / balayé » puis la rétention jusqu'à la fin comptent le plus",
}

# Repères publics : vues MOYENNES par publication selon le nombre d'abonnés (Socialinsider 2025 : TikTok et Reels de
# marques de 1 k à 1 M d'abonnés). Shorts : pas de tableau public par palier ; valeurs interpolées entre la moyenne de
# Metricool 2026 (647 vues par Short) et 5 700 au-delà de 50 k abonnés. Palier < 1 k (nouveau compte) : ordre de
# grandeur sans source chiffrée.
TIERS = [  # (abonnés au plus, {plateforme: vues moyennes}, libellé)
    (1_000, {"tiktok": 250, "reels": 300, "shorts": 300}, "moins de 1 000 abonnés"),
    (5_000, {"tiktok": 350, "reels": 580, "shorts": 450}, "1 000 à 5 000 abonnés"),
    (10_000, {"tiktok": 945, "reels": 1_000, "shorts": 650}, "5 000 à 10 000 abonnés"),
    (50_000, {"tiktok": 3_240, "reels": 2_460, "shorts": 1_800}, "10 000 à 50 000 abonnés"),
    (100_000, {"tiktok": 9_900, "reels": 6_095, "shorts": 5_700}, "50 000 à 100 000 abonnés"),
    (10 ** 12, {"tiktok": 34_900, "reels": 16_035, "shorts": 15_000}, "plus de 100 000 abonnés"),
]
SIGMA_DEFAULT = 1.0       # dispersion log-normale des vues d'un compte (10e-90e centile ≈ ×0,28 à ×3,6 de la médiane)
RHO = 0.5                 # corrélation supposée note → vues
Z90 = 1.2816

# Zones des applis sur l'image 9:16 (parts de la largeur / hauteur ; approximations, voir docs/PROTO_CUT_KPIS.md).
BUTTONS_X = 0.87          # boutons à droite (TikTok, Reels, Shorts) au-delà de 87 % de la largeur…
BUTTONS_Y = (0.35, 0.90)  # … entre 35 % et 90 % de la hauteur
CAPTION_Y = 0.80          # légende et pseudo sous 80 % de la hauteur (TikTok, Reels)
TOP_UI_Y = 0.07           # en-tête (onglets, recherche) au-dessus de 7 %
SUB_BAND = 0.12           # hauteur de la bande des sous-titres (2 lignes) au-dessus de sub_bottom
DEFAULT_PLACE = {"sub_bottom": 0.71, "sub_side": 0.14, "hook_top": 0.13}
FACE_WORDS = ("tête", "tete", "visage", "face", "cam", "personne", "streamer", "speaker", "invité", "invite")


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _int(v, default: int = 0) -> int:
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return default


def _round_views(v: float) -> int:
    """Arrondi à 2 chiffres significatifs (une estimation n'a pas plus de précision)."""
    if v <= 0:
        return 0
    k = 10 ** max(int(math.floor(math.log10(v))) - 1, 0)
    return int(round(v / k) * k)


def _sentence(parts: list[str]) -> str:
    t = " ; ".join(parts)
    return (t[:1].upper() + t[1:] + ".") if t else ""


def _pct(v: float) -> str:
    return f"{100 * v:.0f} %"


def _fr(n: float) -> str:
    return f"{int(round(n)):,}".replace(",", " ")


def _duration(clip: dict) -> float:
    """Durée du clip publié : bornes moins les coupes actives du dérush."""
    return cuts.final_duration(clip)


# --------------------------------------------------------------------------- durée

def duration_band(platform: str, dur: float) -> str:
    d = DURATIONS[platform]
    if dur > d["max"]:
        return "over"
    if d["ideal"][0] <= dur <= d["ideal"][1]:
        return "ideal"
    if d["ok"][0] <= dur <= d["ok"][1]:
        return "ok"
    return "long" if dur > d["ok"][1] else "ok"


def duration_ok(dur: float) -> dict:
    out = {}
    for p in PLATFORMS:
        d, band = DURATIONS[p], duration_band(p, dur)
        lo, hi = d["ideal"]
        if band == "ideal":
            note = f"{dur:.0f} s : dans la durée idéale ({lo}-{hi} s)."
        elif band == "over":
            note = f"{dur:.0f} s : au-delà de la limite de {NAMES[p]} ({d['max']} s), refusé ou publié comme vidéo longue."
        elif dur > hi:
            note = f"{dur:.0f} s : plus long que l'idéal ({lo}-{hi} s) ; coupez ~{dur - hi:.0f} s."
        else:
            note = f"{dur:.0f} s : court ; l'idéal est {lo}-{hi} s."
        out[p] = {"ok": band in ("ideal", "ok"), "ideal": [lo, hi], "max": d["max"], "note": note}
    return out


# --------------------------------------------------------------------------- note du montage

def _placement(clip: dict, job: dict) -> dict:
    """Emplacement des sous-titres : celui du clip, sinon des options du projet, sinon des réglages, sinon par défaut."""
    settings: dict = {}
    try:
        from . import store
        settings = store.raw_settings() or {}
    except Exception:  # noqa: BLE001 — jamais d'erreur pour un indicateur
        settings = {}
    opts = (job or {}).get("options") or {}
    out = {}
    for k, v in DEFAULT_PLACE.items():
        for src in (clip, opts, settings):
            if src.get(k) is not None:
                try:
                    v = float(src[k])
                    break
                except (TypeError, ValueError):
                    continue
        out[k] = v
    return out


def _is_face(layer: dict) -> bool:
    name = str(layer.get("name") or "").lower()
    return any(w in name for w in FACE_WORDS)


def _overlap_y(box: dict, top: float, bottom: float) -> float:
    """Part de la hauteur de la boîte comprise entre top et bottom."""
    y0, y1 = float(box.get("y", 0)), float(box.get("y", 0)) + float(box.get("h", 0))
    inter = max(0.0, min(y1, bottom) - max(y0, top))
    return inter / max(y1 - y0, 1e-6)


def _check(ok: bool, points: float, mx: int, note: str) -> dict:
    return {"ok": bool(ok), "points": int(round(_clamp(points, 0, mx))), "max": mx, "note": note}


def montage_score(clip: dict, composition: Optional[dict], job: Optional[dict]) -> dict:
    """Note 0-100 du montage d'un clip, sans IA : zones sûres des sous-titres, accroche, visage, calques, suivi, durée,
    image pleine dès la 1re seconde, style des sous-titres. L'auto-critique de Claude (composition["score"]), s'il y
    en a une, compte pour 20 %. Rend {"score", "details", "advice"}."""
    job = job or {}
    clip = clip or {}
    details: dict = {}
    advice: list[tuple[int, str]] = []   # (points perdus, conseil)
    place = _placement(clip, job)
    sb, side, top = place["sub_bottom"], place["sub_side"], place["hook_top"]
    layout = clip.get("layout") or (job.get("options") or {}).get("layout") or "auto"
    comp = composition if isinstance(composition, dict) else None
    if comp is None and layout == "compose" and isinstance(clip.get("composition"), dict):
        comp = clip["composition"]
    layers = [l for l in (comp or {}).get("layers") or [] if isinstance(l, dict)]
    dur = _duration(clip)

    def add(key: str, res: dict, tip: str = "") -> None:
        details[key] = res
        if tip and res["points"] < res["max"]:
            advice.append((res["max"] - res["points"], tip))

    # 1. Sous-titres dans les zones sûres (bas : légende des applis ; côtés : boutons ; haut : en-tête).
    pts, notes, tips = 0, [], []
    if sb <= CAPTION_Y:
        pts += 8
    else:
        notes.append(f"bas des sous-titres à {_pct(sb)} : sous la légende des applis (au-delà de {_pct(CAPTION_Y)})")
        tips.append(f"remonte le bas des sous-titres à {_pct(0.75)} au plus")
    if 1 - side <= BUTTONS_X:
        pts += 8
    else:
        notes.append(f"marge de {_pct(side)} : les sous-titres passent sous les boutons à droite")
        tips.append(f"garde au moins {_pct(1 - BUTTONS_X)} de marge sur les côtés")
    if TOP_UI_Y <= top <= 0.3:
        pts += 4
    else:
        notes.append(f"accroche à {_pct(top)} du haut : " + ("sous l'en-tête des applis" if top < TOP_UI_Y else "trop bas, elle chevauche l'image"))
        tips.append(f"place le haut de l'accroche entre {_pct(0.1)} et {_pct(0.2)}")
    add("safe_zone", _check(not notes, pts, 20, _sentence(notes) or "Sous-titres et accroche dans les zones sûres."),
        _sentence(tips)[:-1] + " : la légende et les boutons des applis les cachent sinon." if tips else "")

    # 2. Accroche écrite : présente, courte (8 mots au plus), pas générique.
    hook = str(clip.get("hook") or "").strip()
    words = len(hook.split())
    generic = hook.lower().rstrip(".…! ") in ("", "à regarder jusqu'au bout", "moment fort", "regardez ça")
    pts = (7 if hook else 0) + (5 if hook and words <= 8 else (2 if hook and words <= 12 else 0)) + (3 if hook and not generic and not hook.endswith("…") else 0)
    add("hook", _check(pts >= 12, pts, 15,
                       "Aucune accroche écrite." if not hook else f"Accroche de {words} mot(s)" + (" (trop longue)" if words > 8 else "") + (" ; générique ou coupée." if generic or hook.endswith("…") else ".")),
        "Écris une accroche de 8 mots au plus qui promet la chute (question, chiffre, tension), pas la 1re phrase coupée.")

    # 3. Image pleine dès la 1re seconde (pas d'écran vide avant l'apparition d'un calque).
    if layers:
        at0 = [l for l in layers if not l.get("start")]
        area0 = sum(float((l.get("dst") or {}).get("w", 0)) * float((l.get("dst") or {}).get("h", 0)) for l in at0)
        ok = area0 >= 0.35
        add("first_second", _check(ok, 10 if ok else (5 if at0 else 0), 10,
                                   f"{_pct(area0)} de l'image occupée par la vidéo à 0 s." if at0 else "Aucun calque visible à 0 s."),
            "Montre l'essentiel dès la 1re seconde : un calque principal visible à 0 s, au moins un tiers de l'image.")
    else:
        add("first_second", _check(True, 10, 10, "Recadrage plein écran dès la 1re seconde."))

    # 4. Visage visible et assez grand.
    faces = [l for l in layers if _is_face(l)]
    if layout == "compose":
        if faces:
            big = max(float(l["dst"].get("w", 0)) * float(l["dst"].get("h", 0)) for l in faces if isinstance(l.get("dst"), dict))
            wide = max(float(l["dst"].get("w", 0)) for l in faces if isinstance(l.get("dst"), dict))
            pts = 15 if big >= 0.06 and wide >= 0.25 else (9 if big >= 0.03 else 4)
            note = f"Visage sur {_pct(big)} de l'image." + ("" if pts == 15 else " Trop petit pour lire les expressions sur un téléphone.")
        elif len(layers) == 1:
            pts, note = 11, "Un seul calque : visage supposé dans le cadre (non vérifié)."
        else:
            pts, note = 5, "Aucun calque « Tête / visage » : la personne qui parle n'est peut-être pas visible."
        add("face", _check(pts >= 11, pts, 15, note),
            "Donne au visage au moins un quart de la largeur (incrustation ou moitié haute) : les expressions font rester.")
    elif layout in ("auto", "speaker", "track"):
        ok = layout != "track" or bool(clip.get("target"))
        add("face", _check(ok, 15 if ok else 8, 15, "Cadrage qui suit le visage au rendu." if layout == "auto" else
                           "Cadrage qui montre la personne qui parle au rendu." if layout == "speaker" else
                           ("Cible suivie au rendu." if ok else "Cadrage « cible » sans cible choisie.")),
            "Choisis la personne à suivre (touche-la dans l'aperçu).")
    elif layout == "blur":
        add("face", _check(False, 6, 15, "Vidéo entière sur fond flou : visage petit."),
            "Passe en cadrage « visage » ou en calques : sur fond flou, le visage est trop petit sur un téléphone.")
    else:
        add("face", _check(True, 11, 15, "Cadre fixe : vérifiez que le visage reste dedans."),
            "Vérifie que le visage reste dans le cadre fixe pendant tout le moment, sinon passe en cadrage « visage ».")

    # 5. Nombre de calques.
    if layout == "compose":
        n = len(layers)
        pts = 10 if 1 <= n <= 4 else (5 if n >= 5 else 0)
        add("layers", _check(pts == 10, pts, 10, f"{n} calque(s)." + (" Trop chargé." if n >= 5 else "")),
            "Garde 1 à 4 calques : au-delà, l'œil ne sait plus où regarder sur un petit écran." if n else "Ajoute au moins un calque.")
        # 6. Rien d'important sous les sous-titres, la légende ou les boutons.
        hits = []
        for l in layers:
            dst = l.get("dst") if isinstance(l.get("dst"), dict) else None
            if not dst:
                continue
            important = _is_face(l) or len(layers) > 1 and l is not layers[0]
            if not important:
                continue
            if _overlap_y(dst, sb - SUB_BAND, sb) > 0.35 or _overlap_y(dst, CAPTION_Y, 1.0) > 0.35:
                hits.append(f"« {l.get('name') or l.get('id')} » sous les sous-titres ou la légende")
            elif float(dst.get("x", 0)) + float(dst.get("w", 0)) > BUTTONS_X + 0.02 and _overlap_y(dst, *BUTTONS_Y) > 0.5 and _is_face(l):
                hits.append(f"« {l.get('name') or l.get('id')} » sous les boutons à droite")
        pts = 15 - 7 * len(hits)
        add("overlap", _check(not hits, pts, 15, "Aucun élément important sous le texte ni sous les boutons." if not hits else _sentence(hits)),
            "Déplace les calques importants (visage, objet montré) hors de la bande des sous-titres et loin des boutons à droite.")
        # 7. Suivi des éléments qui bougent.
        tracked = [l for l in layers if isinstance(l.get("track"), dict)]
        if tracked:
            scores = []
            for l in tracked:
                tr = l["track"]
                q = tr.get("quality")
                if isinstance(q, (int, float)):
                    scores.append(_clamp(float(q), 0, 1))
                else:
                    pts_n = len(tr.get("points") or [])
                    win = (l.get("end") if l.get("end") is not None else dur) - (l.get("start") or 0)
                    scores.append(0.0 if pts_n == 0 else _clamp(pts_n / max(win * 2, 3), 0.3, 1.0))
            q = min(scores)
            add("tracking", _check(q >= 0.6, 10 * q, 10, f"Suivi : qualité {_pct(q)} (le moins bon des {len(tracked)} calque(s) suivi(s))."),
                "Le suivi décroche : refais-le à un instant où l'élément est net, ou fixe le calque sur son passage.")

    # 8. Durée adaptée aux plateformes.
    bands = [duration_band(p, dur) for p in PLATFORMS]
    ideal = sum(b == "ideal" for b in bands)
    okish = sum(b in ("ideal", "ok") for b in bands)
    pts = 15 if ideal >= 2 else (11 if ideal == 1 else (7 if okish >= 2 else 3))
    add("duration", _check(ideal >= 2, pts, 15, f"{dur:.0f} s : idéal pour {ideal} plateforme(s) sur 3."),
        f"Ramène le clip vers 21-45 s ({dur:.0f} s aujourd'hui) : c'est la durée idéale commune à TikTok, Reels et Shorts."
        if dur > 45 else "Allonge le clip jusqu'à la chute (au moins 15-20 s) : trop court, il ne porte pas d'idée complète.")

    # 9. Sous-titres animés (78,6 % des clips du tiers viral, OpusClip 2026).
    style = clip.get("style") or (job.get("options") or {}).get("style") or "karaoke"
    animated = style in ("karaoke", "pop")
    add("subtitles", _check(animated, 5 if animated else 2, 5, f"Sous-titres « {style} »" + (" animés." if animated else " statiques.")),
        "Passe aux sous-titres animés (Karaoké ou Pop) : la plupart des clips qui percent en ont, beaucoup regardent sans le son.")

    total = sum(d["points"] for d in details.values())
    mx = sum(d["max"] for d in details.values())
    score = 100 * total / max(mx, 1)
    ia_score = comp.get("score") if comp else None
    ia_advice = [str(a) for a in (comp.get("advice") or [])][:3] if comp else []
    if isinstance(ia_score, (int, float)):
        score = 0.8 * score + 0.2 * _clamp(float(ia_score), 0, 100)
    if comp and (ia_score is not None or ia_advice):
        details["ia"] = {"score": None if ia_score is None else _int(ia_score), "advice": ia_advice}
    tips = [t for _, t in sorted(advice, key=lambda a: -a[0])]
    for a in ia_advice:
        if a not in tips:
            tips.append(a)
    return {"score": int(round(_clamp(score, 0, 100))), "details": details, "advice": tips[:5]}


# --------------------------------------------------------------------------- plateformes et vues

def platform_fit(clip: dict) -> list[dict]:
    """Adéquation 0-100 par plateforme : 60 % contenu (grille du moment pondérée pour la plateforme, ou avis de Claude
    s'il y en a un, moyenné avec la grille), 40 % durée. Hors limite de durée : 0."""
    scores = clip.get("scores") if isinstance(clip.get("scores"), dict) else None
    claude = {p.get("id"): p for p in clip.get("platforms") or [] if isinstance(p, dict) and p.get("id") in PLATFORMS}
    dur = _duration(clip)
    base = _int(clip.get("score"), 50)
    out = []
    for p in PLATFORMS:
        if scores:
            content = sum(w * _int(scores.get(k), 50) for k, w in PLATFORM_WEIGHTS[p].items())
        else:
            content = base
        if p in claude:
            content = 0.5 * content + 0.5 * _clamp(_int(claude[p].get("fit"), 50), 0, 100)
        band = duration_band(p, dur)
        dfit = {"ideal": 100, "ok": 70, "long": 40, "over": 0}[band]
        fit = 0 if band == "over" else 0.6 * content + 0.4 * dfit
        why = (claude.get(p) or {}).get("why") or ""
        if band == "over":
            why = f"{dur:.0f} s : au-delà des {DURATIONS[p]['max']} s de {NAMES[p]}."
        elif not why:
            why = f"Sur {NAMES[p]}, {PLATFORM_WHY[p]} ; durée {'idéale' if band == 'ideal' else 'acceptable' if band == 'ok' else 'trop longue'}."
        out.append({"id": p, "fit": int(round(_clamp(fit, 0, 100))), "why": str(why)[:200]})
    return sorted(out, key=lambda x: -x["fit"])


def _tier(followers: Optional[int]) -> tuple[dict, str]:
    f = followers or 0
    for mx, views, label in TIERS:
        if f < mx:
            return views, label
    return TIERS[-1][1], TIERS[-1][2]


def _baseline_for(baselines: Optional[dict], platform: str) -> dict:
    for k, v in (baselines or {}).items():
        if ALIASES.get(str(k).lower()) == platform and isinstance(v, dict):
            return v
    return {}


def _confidence(posts: int) -> str:
    return "bonne" if posts >= 15 else ("moyenne" if posts >= 5 else "faible")


def for_clip(clip: dict, job: Optional[dict] = None, baselines: Optional[dict] = None) -> dict:
    """Plateformes, vues estimées (fourchette), base de l'estimation, confiance, conseils et durées d'un clip.
    `baselines` : {"tiktok"|"reels"|"shorts": {"median_views", "followers", "posts", "sigma"?}} (voir `baselines`)."""
    clip = clip or {}
    mk = clip.get("montage_kpi") if isinstance(clip.get("montage_kpi"), dict) else None
    if mk is None:
        mk = montage_score(clip, clip.get("composition") if clip.get("layout") == "compose" else None, job or {})
    moment = _clamp(_int(clip.get("score"), 50), 0, 100)
    montage = _clamp(_int(mk.get("score"), 50), 0, 100)
    combined = 0.75 * moment + 0.25 * montage
    z = _clamp((combined - 50) / 25, -2, 2)
    fits = platform_fit(clip)
    fit_of = {f["id"]: f["fit"] for f in fits}
    dur = _duration(clip)
    estimated = bool((clip.get("scores") or {}).get("estimated")) or not clip.get("scores")
    views, model, confs, parts = {}, {}, [], []
    for p in PLATFORMS:
        b = _baseline_for(baselines, p)
        posts = _int(b.get("posts"), 0)
        followers = b.get("followers")
        followers = _int(followers) if followers is not None else None
        sigma = _clamp(float(b.get("sigma") or SIGMA_DEFAULT), 0.5, 1.6) if posts >= 5 else SIGMA_DEFAULT
        if posts >= 3 and _int(b.get("median_views"), 0) > 0:
            median, source = float(_int(b["median_views"])), "compte"
            conf = _confidence(posts)
            parts.append(f"{NAMES[p]} : médiane de vos {posts} dernières vidéos ({_fr(median)} vues)")
        else:
            tier_views, label = _tier(followers)
            median, source = tier_views[p] * math.exp(-sigma ** 2 / 2), "repère"
            conf = "faible"
            parts.append(f"{NAMES[p]} : repère public pour {label if followers is not None else 'un nouveau compte'} "
                         f"(médiane estimée ~{_fr(median)} vues)")
        band = duration_band(p, dur)
        fit = fit_of[p]
        mult = math.exp(sigma * RHO * z) * (0.75 + 0.5 * fit / 100) * DURATION_FACTOR[band]
        mid = median * mult
        spread = math.exp(Z90 * sigma * math.sqrt(1 - RHO ** 2))
        views[p] = {"low": _round_views(mid / spread), "mid": _round_views(mid), "high": _round_views(mid * spread)}
        model[p] = {"median": int(round(median)), "source": source, "sigma": round(sigma, 2), "multiplier": round(mult, 2),
                    "posts": posts, "followers": followers, "confidence": conf}
        if source == "compte":
            confs.append(conf)
    order = {"faible": 0, "moyenne": 1, "bonne": 2}
    # Confiance : celle des plateformes calées sur les vues du compte (la moins bonne) ; repères seuls : faible.
    confidence = min(confs, key=lambda c: order[c]) if confs else "faible"
    if estimated and confidence == "bonne":
        confidence = "moyenne"
    basis = (f"Estimation, pas une promesse : note combinée {combined:.0f}/100 (moment {moment:.0f}, montage {montage:.0f}) "
             f"appliquée à une médiane de vues. " + " ; ".join(parts) + ". "
             "Fourchette = 10e-90e centile d'un compte dont les vues varient beaucoup d'une vidéo à l'autre ; "
             "une bonne note déplace la médiane, elle ne garantit rien."
             + (" Note du moment estimée sans IA." if estimated else ""))

    best = fits[0]
    advice = [f"Publie d'abord sur {NAMES[best['id']]} (adéquation {best['fit']}/100), puis décline sur les autres."]
    dok = duration_ok(dur)
    long_for = [f"{NAMES[p]} ({dok[p]['ideal'][0]}-{dok[p]['ideal'][1]} s)" for p in PLATFORMS
                if not dok[p]["ok"] or dur > dok[p]["ideal"][1] + 10]
    if long_for:
        advice.append(f"Fais une version plus courte pour {', '.join(long_for)} : la durée limite la diffusion.")
    s = clip.get("scores") or {}
    if s and _int(s.get("share"), 50) < 55:
        advice.append("Donne une raison d'envoyer le clip (conseil utile, avis tranché, « identifie quelqu'un ») : "
                      "les envois en message privé pèsent lourd sur Instagram.")
    if s and _int(s.get("hook"), 50) < 60:
        advice.append("Renforce les 2 premières secondes : TikTok et Shorts jugent d'abord qui reste et qui fait défiler.")
    if not any(m["source"] == "compte" for m in model.values()):
        advice.append("Connecte tes comptes dans cm : les estimations se caleront sur tes propres vues.")
    return {"platforms": fits, "views": views, "basis": basis, "confidence": confidence, "advice": advice[:4],
            "duration_ok": dok, "score": {"moment": int(moment), "montage": int(montage), "combined": int(round(combined))},
            "model": model}


def attach(job: dict, baselines: Optional[dict] = None) -> None:
    """Remplit clip["montage_kpi"] et clip["kpis"] de chaque clip du projet (sur place, sans réseau). Un clip en erreur
    garde ses champs précédents : un indicateur ne casse jamais un projet."""
    for clip in (job or {}).get("clips") or []:
        try:
            comp = clip.get("composition") if clip.get("layout") == "compose" else None
            clip["montage_kpi"] = montage_score(clip, comp, job)
            clip["kpis"] = for_clip(clip, job, baselines)
        except Exception as e:  # noqa: BLE001
            print(f"[kpis] {clip.get('id')} : {e}", flush=True)


# --------------------------------------------------------------------------- vues des comptes connectés (cm)

CM_PLATFORM = {"tiktok": "tiktok", "instagram": "reels", "youtube": "shorts"}


def summarize_views(views: list[int]) -> dict:
    """Médiane et dispersion log-normale (σ = écart interquartile des log-vues / 1,349) d'une liste de vues."""
    v = sorted(int(x) for x in views if x is not None and x >= 0)
    if not v:
        return {}
    n = len(v)
    med = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
    out = {"median_views": int(round(med)), "posts": n}
    if n >= 5:
        logs = [math.log(x + 1) for x in v]
        q1, q3 = logs[int(0.25 * (n - 1))], logs[int(math.ceil(0.75 * (n - 1)))]
        out["sigma"] = round(_clamp((q3 - q1) / 1.349, 0.3, 2.5), 2)
    return out


async def baselines(db, user_id: Optional[int] = None, org_ids: Optional[list[int]] = None,
                    days: int = 120, max_posts: int = 30) -> dict:
    """Médianes de vues des comptes connectés à cm de la personne : {"tiktok"|"reels"|"shorts": {"median_views",
    "followers", "posts", "accounts", "sigma"?}}. Vidéos publiées depuis `days` jours (sauf les 2 derniers jours :
    vues pas encore stables), les `max_posts` plus récentes par plateforme ; YouTube : vidéos de 3 min au plus
    (Shorts). Abonnés : dernier relevé de chaque compte (le plus grand si plusieurs comptes). Comptes de `user_id` et
    de ses organisations (`org_ids`, sinon lues dans memberships). Sans personne : {}. Jamais d'erreur ({})."""
    if db is None or (user_id is None and not org_ids):
        return {}
    try:
        from datetime import timedelta

        from sqlalchemy import func, or_, select

        from src.core.time import utcnow
        from src.models.cm import CmAccountStat, CmVideo, InstagramAccount
        from src.models.tiktok import TikTokAccount
        from src.models.youtube import YouTubeAccount
        if org_ids is None and user_id is not None:
            try:
                from src.models.user import Membership
                org_ids = list((await db.execute(select(Membership.organization_id).where(Membership.user_id == user_id))).scalars())
            except Exception:  # noqa: BLE001
                org_ids = []
        tables = {"instagram": InstagramAccount, "tiktok": TikTokAccount, "youtube": YouTubeAccount}
        now = utcnow()
        out: dict = {}
        for platform, model in tables.items():
            cond = []
            if user_id is not None:
                cond.append(model.owner_user_id == user_id)
            if org_ids:
                cond.append(model.organization_id.in_(org_ids))
            ids = list((await db.execute(select(model.id).where(or_(*cond), model.revoked_at.is_(None)))).scalars())
            if not ids:
                continue
            q = (select(CmVideo.views).where(CmVideo.platform == platform, CmVideo.account_id.in_(ids),
                                             CmVideo.views.isnot(None), CmVideo.published_at.isnot(None),
                                             CmVideo.published_at >= now - timedelta(days=days),
                                             CmVideo.published_at <= now - timedelta(days=2))
                 .order_by(CmVideo.published_at.desc()).limit(max_posts))
            if platform == "youtube":
                q = q.where(or_(CmVideo.duration_sec.is_(None), CmVideo.duration_sec <= 180))
            elif platform == "instagram":
                q = q.where(CmVideo.duration_sec.isnot(None))   # Reels (une image n'a pas de durée)
            views = [int(v) for v in (await db.execute(q)).scalars() if v is not None]
            stats = summarize_views(views)
            if not stats:
                continue
            last = (select(CmAccountStat.account_id, func.max(CmAccountStat.day).label("d"))
                    .where(CmAccountStat.platform == platform, CmAccountStat.account_id.in_(ids),
                           CmAccountStat.followers.isnot(None))
                    .group_by(CmAccountStat.account_id).subquery())
            fol = list((await db.execute(select(CmAccountStat.followers).join(
                last, (CmAccountStat.account_id == last.c.account_id) & (CmAccountStat.day == last.c.d))
                .where(CmAccountStat.platform == platform))).scalars())
            stats["followers"] = max((int(f) for f in fol if f is not None), default=None)
            stats["accounts"] = len(ids)
            out[CM_PLATFORM[platform]] = stats
        return out
    except Exception as e:  # noqa: BLE001
        print(f"[kpis] baselines : {e}", flush=True)
        return {}
