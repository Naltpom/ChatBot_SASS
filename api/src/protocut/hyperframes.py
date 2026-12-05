"""Projet HyperFrames d'un clip (https://github.com/heygen-com/hyperframes, Apache-2.0) : la vidéo recadrée sans
texte, les sous-titres mot à mot et l'accroche en HTML + GSAP. À ouvrir avec `npx hyperframes preview`, à retoucher
(ou à faire retoucher par Claude avec le skill HyperFrames), puis `npx hyperframes render` pour un MP4.

Le rendu de cm (ffmpeg, `render.py`) donne déjà le même clip : ce projet sert à aller plus loin (animations,
polices, habillage) sans repartir de zéro.
"""
from __future__ import annotations

import html
import json
import zipfile
from pathlib import Path

from . import config
from .subtitles import STYLES, groups, margins

COLORS = {"karaoke": "#FFD400", "pop": "#7CFF6B", "sobre": "#FFFFFF"}


def composition(words: list[dict], clip: dict, style: str, place: dict | None = None) -> str:
    st = STYLES.get(style, STYLES["karaoke"])
    bottom, side, top = margins(place, st)
    W, H = config.OUT_W, config.OUT_H
    start, end = clip["start"], clip["end"]
    dur = round(end - start, 3)
    gs = groups(words, st["words"], st["chars"])
    blocks, tweens = [], []
    for gi, g in enumerate(gs):
        g_start = max(0.0, g[0]["s"] - start)
        nxt = gs[gi + 1][0]["s"] - start if gi + 1 < len(gs) else dur
        g_end = min(g[-1]["e"] - start + 0.12, nxt, dur)
        if g_end <= g_start:
            continue
        spans = []
        for wi, w in enumerate(g):
            text = w["w"].upper() if st["upper"] else w["w"]
            spans.append(f'<span id="g{gi}-w{wi}" class="w">{html.escape(text)}</span>')
            if st["active"]:
                ws = max(g_start, w["s"] - start)
                we = min(g_end, (g[wi + 1]["s"] - start) if wi + 1 < len(g) else g_end)
                tweens.append(f'tl.fromTo("#g{gi}-w{wi}", {{color: "#FFFFFF", scale: 1}}, '
                              f'{{color: "{COLORS[style]}", scale: {st["scale"] / 100:.2f}, duration: 0.08, ease: "power2.out"}}, {ws:.3f});')
                tweens.append(f'tl.to("#g{gi}-w{wi}", {{color: "#FFFFFF", scale: 1, duration: 0.06}}, {max(ws + 0.08, we - 0.06):.3f});')
        blocks.append(f'      <div id="g{gi}" class="clip cap" data-start="{g_start:.3f}" data-duration="{g_end - g_start:.3f}" '
                      f'data-track-index="2"><div class="cap-in">{" ".join(spans)}</div></div>')
    hook = (clip.get("hook") or "").strip()
    hook_html = (f'      <div id="hook" class="clip" data-start="0.15" data-duration="{min(3.05, dur - 0.15):.3f}" '
                 f'data-track-index="1"><div id="hook-in">{html.escape(hook)}</div></div>\n') if hook else ""
    hook_tween = ('tl.fromTo("#hook-in", {opacity: 0, y: -30}, {opacity: 1, y: 0, duration: 0.25, ease: "power3.out"}, 0.15);\n'
                  if hook else "")
    box = "background: rgba(0,0,0,.55); padding: 10px 22px; border-radius: 14px;" if st["box"] else ""
    shadow = "" if st["box"] else "-webkit-text-stroke: 7px #000; paint-order: stroke fill; text-shadow: 0 6px 18px rgba(0,0,0,.45);"
    return f"""<!doctype html>
<html lang="fr">
  <head>
    <meta charset="UTF-8" />
    <title>{html.escape(clip.get('title') or 'Clip')}</title>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.2/gsap.min.js"></script>
    <style>
      html, body {{ margin: 0; width: {W}px; height: {H}px; background: #000; overflow: hidden; }}
      #root {{ position: relative; width: {W}px; height: {H}px; font-family: Montserrat, sans-serif; font-weight: 900; }}
      #clip-video {{ position: absolute; left: 0; top: 0; width: {W}px; height: {H}px; object-fit: cover; z-index: 1; }}
      #hook {{ position: absolute; left: 0; right: 0; top: {top}px; z-index: 3; text-align: center; }}
      #hook-in {{ display: inline-block; max-width: 900px; background: #fff; color: #111; font-size: 60px; line-height: 1.15;
                 padding: 18px 28px; border-radius: 18px; }}
      .cap {{ position: absolute; left: {side}px; right: {side}px; bottom: {bottom}px; z-index: 2; text-align: center; overflow: visible; }}
      .cap-in {{ display: inline-block; max-width: 940px; color: #fff; font-size: {st['size']}px; line-height: 1.1; {box} {shadow} }}
      .w {{ display: inline-block; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{dur}" data-width="{W}" data-height="{H}">
      <video id="clip-video" class="clip" data-start="0" data-duration="{dur}" data-track-index="0"
             src="assets/video.mp4" playsinline data-has-audio="true"></video>
{hook_html}{chr(10).join(blocks)}
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      const tl = gsap.timeline({{ paused: true }});
      {hook_tween}      {chr(10).join('      ' + t for t in tweens).lstrip()}
      window.__timelines["main"] = tl;
    </script>
  </body>
</html>
"""


README = """# {title}

Projet HyperFrames exporté par Proto Cut (cm.chapote.fr).

- `index.html` : la composition (vidéo recadrée 9:16, accroche, sous-titres mot à mot animés par GSAP) ;
- `assets/video.mp4` : le clip recadré, sans texte ;
- `clip.json` : début et fin dans la vidéo d'origine, mots horodatés (temps du clip), passages gardés si le clip est
  dérushé (`kept`).

Aperçu : `npx hyperframes preview` — rendu MP4 : `npx hyperframes render` (Node 22+, FFmpeg, Chrome).
"""


def export_zip(dest: Path, base_video: Path, words: list[dict], clip: dict, style: str, source: dict,
               place: dict | None = None, kept: list | None = None) -> Path:
    """`kept` : passages gardés (s de la source) d'un clip dérushé ; `words` est alors en temps du clip final et la
    composition dure la somme des passages."""
    timeline = clip if kept is None else {**clip, "start": 0.0, "end": round(sum(b - a for a, b in kept), 3)}
    html_doc = composition(words, timeline, style, place)
    meta = {"source": {k: source.get(k) for k in ("url", "title", "channel", "license")},
            "clip": {k: clip.get(k) for k in ("start", "end", "title", "hook", "caption", "hashtags")},
            "style": style, "words": [{"text": w["w"], "start": round(w["s"] - timeline["start"], 3),
                                       "end": round(w["e"] - timeline["start"], 3)} for w in words]}
    if kept is not None:
        meta["kept"] = [[round(a, 3), round(b, 3)] for a, b in kept]
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("index.html", html_doc)
        z.writestr("clip.json", json.dumps(meta, ensure_ascii=False, indent=1))
        z.writestr("README.md", README.format(title=clip.get("title") or "Clip"))
        z.write(base_video, "assets/video.mp4", compress_type=zipfile.ZIP_STORED)
    return dest
