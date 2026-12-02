"""Sous-titres mot à mot (format ASS, brûlés par ffmpeg/libass) et leurs groupes de mots.

Trois styles :
- « karaoke » : MAJUSCULES, 3 mots à la fois, le mot prononcé en jaune et un peu plus gros ;
- « pop »     : 1 ou 2 mots énormes au centre bas, le mot prononcé en vert qui « saute » ;
- « sobre »   : phrase courte en casse normale sur un bandeau sombre, sans surlignage.
L'accroche (hook) s'affiche en haut les 3 premières secondes, sur un bandeau.
"""
from __future__ import annotations

from . import config

STYLES = {
    "karaoke": {"words": 3, "chars": 20, "upper": True, "size": 84, "active": "&H0000D4FF&", "scale": 112, "margin": 560, "box": False},
    "pop": {"words": 2, "chars": 14, "upper": True, "size": 108, "active": "&H006BFF7C&", "scale": 125, "margin": 600, "box": False},
    "sobre": {"words": 6, "chars": 34, "upper": False, "size": 60, "active": None, "scale": 100, "margin": 520, "box": True},
}
GAP_BREAK = 0.45   # silence qui coupe un groupe


def groups(words: list[dict], max_words: int, max_chars: int) -> list[list[dict]]:
    """Groupes de mots affichés ensemble : coupés à la limite de mots/caractères, à une pause, ou après une
    ponctuation forte."""
    out: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        text = w["w"]
        too_long = cur and (len(cur) >= max_words or sum(len(x["w"]) + 1 for x in cur) + len(text) > max_chars)
        pause = cur and w["s"] - cur[-1]["e"] > GAP_BREAK
        if too_long or pause:
            out.append(cur)
            cur = []
        cur.append(w)
        if text[-1:] in ".!?…":
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def ts(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def esc(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


DEFAULT_PLACE = {"sub_bottom": 0.71, "sub_side": 0.14, "hook_top": 0.13}


def margins(place: dict | None, style: dict) -> tuple[int, int, int]:
    """(marge basse des sous-titres, marge gauche/droite, marge haute de l'accroche) en pixels de la vidéo 1080×1920."""
    p = {**DEFAULT_PLACE, **{k: v for k, v in (place or {}).items() if v is not None}}
    W, H = config.OUT_W, config.OUT_H
    bottom = round((1 - min(max(p["sub_bottom"], 0.2), 0.98)) * H)
    side = round(min(max(p["sub_side"], 0.0), 0.3) * W)
    top = round(min(max(p["hook_top"], 0.0), 0.6) * H)
    return bottom, side, top


def build_ass(words: list[dict], clip_start: float, clip_end: float, style: str = "karaoke", hook: str = "",
              place: dict | None = None) -> str:
    st = STYLES.get(style, STYLES["karaoke"])
    W, H = config.OUT_W, config.OUT_H
    mv, ml, ht = margins(place, st)
    font = config.FONT_NAME
    border = "3" if st["box"] else "1"
    back = "&H64000000" if st["box"] else "&H00000000"
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{st['size']},&H00FFFFFF,&H00FFFFFF,&H00000000,{back},0,0,0,0,100,100,0,0,{border},{7 if not st['box'] else 14},{3 if not st['box'] else 0},2,{ml},{ml},{mv},1
Style: Hook,{font},64,&H00111111,&H00FFFFFF,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,0,0,3,18,0,8,{max(ml, 80)},{max(ml, 80)},{ht},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    dur = clip_end - clip_start
    if hook.strip():
        lines.append(f"Dialogue: 1,{ts(0.15)},{ts(min(3.2, dur))},Hook,,0,0,0,,{{\\fad(120,180)}}{esc(hook.strip())}")
    gs = groups(words, st["words"], st["chars"])
    for gi, g in enumerate(gs):
        g_start = g[0]["s"] - clip_start
        g_end = g[-1]["e"] - clip_start
        nxt = gs[gi + 1][0]["s"] - clip_start if gi + 1 < len(gs) else dur
        g_end = min(max(g_end + 0.12, g_end), nxt, dur)
        if g_end <= 0 or g_start >= dur:
            continue
        texts = [esc(w["w"].upper() if st["upper"] else w["w"]) for w in g]
        if not st["active"]:
            lines.append(f"Dialogue: 0,{ts(max(0, g_start))},{ts(g_end)},Cap,,0,0,0,,{' '.join(texts)}")
            continue
        for i, w in enumerate(g):
            s = max(0.0, (w["s"] - clip_start) if i else g_start)
            e = (g[i + 1]["s"] - clip_start) if i + 1 < len(g) else g_end
            if e <= s:
                continue
            parts = []
            for j, tx in enumerate(texts):
                if j == i:
                    parts.append(f"{{\\c{st['active']}\\fscx{st['scale']}\\fscy{st['scale']}}}{tx}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}")
                else:
                    parts.append(tx)
            lines.append(f"Dialogue: 0,{ts(s)},{ts(min(e, dur))},Cap,,0,0,0,,{' '.join(parts)}")
    return head + "\n".join(lines) + "\n"
