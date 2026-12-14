"""Rendu d'un clip avec ffmpeg : découpe, recadrage 9:16 (visage, centre ou fond flou), sous-titres brûlés.

Rendu : `clip.mp4` (sous-titres et accroche brûlés, à publier) et son affiche `poster.jpg`. Le projet HyperFrames
(`hyperframes.zip` : la même vidéo sans texte + la composition HTML) n'est fabriqué qu'à la première demande.
Programmation automatique : miniature `cover.jpg` (image du clip + texte court, `cover_frame` puis `cover_image`) et
fichier publié avec la miniature collée à la fin (`with_cover_end`, TikTok ne prend qu'une image de la vidéo).
Clip dérushé (`cuts.py`) : cadrage et calques calculés sur le temps de la source, puis passages coupés retirés de
l'image et du son ensemble ; sous-titres et accroche posés sur le temps du clip final (mots recalés). Sans coupe
active, la commande ffmpeg ne change pas.
"""
from __future__ import annotations

import copy
import json
import subprocess
import uuid
from pathlib import Path
from typing import Callable, Optional

from . import compose, config, cuts, hyperframes, reframe, speaker, subtitles
from .transcribe import words_between


class RenderError(Exception):
    pass


def probe_media(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise RenderError("Fichier vidéo illisible.")
    data = json.loads(out.stdout or "{}")
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1), None)
    if not v:
        raise RenderError("Aucune piste vidéo dans ce fichier.")
    rot = 0
    for sd in v.get("side_data_list") or []:
        if "rotation" in sd:
            rot = abs(int(sd["rotation"])) % 180
    w, h = int(v["width"]), int(v["height"])
    if rot == 90:
        w, h = h, w
    has_audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))
    return {"width": w, "height": h, "duration": float(data.get("format", {}).get("duration") or v.get("duration") or 0),
            "has_audio": has_audio}


def run_ffmpeg(args: list[str], duration: float, progress: Optional[Callable[[float], None]] = None, cwd: Optional[Path] = None) -> None:
    cmd = ["ffmpeg", "-y", "-nostdin", "-v", "error", "-progress", "pipe:1", *args]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=cwd)
    assert proc.stdout
    for line in proc.stdout:
        if progress and line.startswith("out_time_us=") and duration:
            try:
                progress(min(int(line.split("=")[1]) / 1e6 / duration, 1.0))
            except ValueError:
                pass
    err = proc.stderr.read() if proc.stderr else ""
    if proc.wait() != 0:
        raise RenderError("ffmpeg : " + (err.strip().splitlines() or ["erreur inconnue"])[-1][:300])


def make_proxy(src: Path, dest: Path, media: dict) -> None:
    """Copie légère de la vidéo pour l'éditeur (640 px de large, une image clé par seconde : on s'y déplace vite)."""
    if dest.exists():
        return
    tmp = dest.with_suffix(".tmp.mp4")
    aud = ["-map", "0:a:0", "-c:a", "aac", "-b:a", "64k", "-ac", "1"] if media.get("has_audio") else []
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(src), "-map", "0:v:0", "-vf", "scale=640:-2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-g", "30", "-pix_fmt", "yuv420p", *aud,
                    "-movflags", "+faststart", str(tmp)], check=False)
    if tmp.exists() and tmp.stat().st_size > 0:
        tmp.replace(dest)


FRAME_SETTINGS = ("start", "end", "layout", "crop_x", "target", "composition", "derush", "cuts")


def frame_kind(layout: str, w: int, h: int, clip: Optional[dict] = None) -> str:
    """Cadrage effectif du rendu : « compose » (calques), « whole » (vidéo entière sur fond flou), « crop »."""
    if layout == "compose" and (clip or {}).get("composition"):
        return "compose"
    return "whole" if layout == "blur" or w / h < 0.75 else "crop"   # source déjà verticale ou presque : fond flou


def video_filter(layout: str, src: Path, start: float, end: float, w: int, h: int, clip: Optional[dict] = None,
                 words: Optional[list[dict]] = None, kept: Optional[list[tuple[float, float]]] = None,
                 plan_out: Optional[dict] = None) -> tuple[str, list]:
    """Graphe ffmpeg de [0:v] vers [v0] (1080×1920) ; rend aussi les plans de cadrage retenus.
    Cadrages : auto (suit le visage), center/left/right, fixed (`crop_x` 0-1 choisi dans l'éditeur), track (suit la cible
    `target` {t, x, y, w, h} touchée dans l'éditeur), speaker (montre la personne qui parle : `words` du clip en temps
    de la source, `kept` passages gardés, sinon ceux du clip ; plan écrit dans `plan_out["speaker_plan"]`), blur (vidéo
    entière sur fond flou)."""
    W, H = config.OUT_W, config.OUT_H
    clip = clip or {}
    if frame_kind(layout, w, h) == "whole":
        return (f"[0:v]split=2[bg][fg];[bg]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                f"boxblur=28:2,eq=brightness=-0.07[bgb];[fg]scale={W}:-2:flags=lanczos[fgs];"
                f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1[v0]"), []
    crop_frac = min(1.0, (h * W / H) / w)
    if layout == "speaker":
        kept = kept or cuts.kept_ranges({**clip, "start": start, "end": end})
        shots, sp = speaker.layout(src, start, end, words or [], kept, crop_frac)
        if plan_out is not None:
            plan_out["speaker_plan"] = sp
        if not shots:   # moins de deux personnes ou aucune phrase : comme « auto »
            shots = reframe.plan(reframe.face_centers(src, start, end), crop_frac)
    elif layout == "auto":
        shots = reframe.plan(reframe.face_centers(src, start, end), crop_frac)
    elif layout == "track" and clip.get("target"):
        shots = reframe.plan(reframe.track_centers(src, start, end, clip["target"]), crop_frac, hold=0.8)
    elif layout == "fixed":
        half = crop_frac / 2
        shots = [(0.0, min(max(float(clip.get("crop_x", 0.5)), half), 1 - half))]
    else:
        half, x = crop_frac / 2, {"left": 0.3, "right": 0.7}.get(layout, 0.5)
        shots = [(0.0, min(max(x, half), 1 - half))]
    return f"[0:v]{reframe.crop_filter(shots, w, h, W, H)}[v0]", shots


def placement(clip: dict) -> dict:
    """Emplacement des sous-titres et de l'accroche : celui du clip (éditeur), sinon celui des réglages."""
    from . import store
    s = store.raw_settings()
    return {k: float(clip.get(k) if clip.get(k) is not None else s.get(k)) for k in ("sub_bottom", "sub_side", "hook_top")}


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p"]


def _audio(media: dict) -> list[str]:
    return ["-map", "0:a:0", "-c:a", "aac", "-b:a", "160k"] if media.get("has_audio") else []


def frame_graph(layout: str, src: Path, start: float, end: float, media: dict, clip: dict, out_dir: Path,
                words: Optional[list[dict]] = None, kept: Optional[list[tuple[float, float]]] = None,
                plan_out: Optional[dict] = None) -> tuple[str, list, list[str], str]:
    """(graphe [0:v] → [v0], plans, entrées ffmpeg en plus, frame_kind) ; graphe et entrées gardés dans frame.txt et
    frame_inputs.json pour refaire la même image sans texte (HyperFrames). Mise en page par calques (`layout`
    « compose » + `clip.composition`) : compose.build, les masques et bords PNG sont écrits dans out_dir. `words`,
    `kept` et `plan_out` : video_filter."""
    kind = frame_kind(layout, media["width"], media["height"], clip)
    if kind == "compose":
        extra, vf = compose.build(clip["composition"], media["width"], media["height"], start, end - start, out_dir)
        shots: list = []
    else:
        vf, shots = video_filter(layout, src, start, end, media["width"], media["height"], clip, words, kept, plan_out)
        extra = []
    (out_dir / "frame.txt").write_text(vf, "utf-8")
    (out_dir / "frame_inputs.json").write_text(json.dumps(extra), "utf-8")
    return vf, shots, extra, kind


def render_clip(src: Path, out_dir: Path, clip: dict, words: list[dict], media: dict, source: dict,
                style: str, layout: str, progress: Optional[Callable[[float, str], None]] = None) -> dict:
    """clip.mp4 (sous-titres et accroche brûlés) + poster.jpg. Le cadrage choisi est gardé (frame.txt) pour refaire
    à l'identique la version sans texte du projet HyperFrames, fabriquée seulement si on la demande. Cadrage
    « speaker » : le plan de coupe est rendu dans `speaker_plan` (speaker.layout). Plan de cadrage réel dans
    `frame_plan` (frame_plan)."""
    progress = progress or (lambda *_: None)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "hyperframes.zip").unlink(missing_ok=True)
    (out_dir / "cover.jpg").unlink(missing_ok=True)
    start, end = float(clip["start"]), float(clip["end"])
    dur = end - start
    cw = words_between(words, start, end)
    source_words = cw
    timeline = cut_timeline(clip, src, media)
    if timeline:
        cw = cuts.remap_words(cw, timeline["kept"])
        ass = subtitles.build_ass(cw, 0.0, timeline["duration"], style, clip.get("hook") or "", placement(clip))
    else:
        ass = subtitles.build_ass(cw, start, end, style, clip.get("hook") or "", placement(clip))
    (out_dir / "sub.ass").write_text(ass, "utf-8")
    progress(0.05, "Cadrage")
    plan: dict = {}

    def attempt(c: dict) -> tuple[list, str]:
        vf, shots, extra, kind = frame_graph(layout, src, start, end, media, c, out_dir, source_words,
                                             timeline["kept"] if timeline else None, plan)
        out_v, audio, final = "[v0]", _audio(media), dur
        if timeline:
            vf, outs = f"{vf};{timeline['graph']}", timeline["outs"]
            out_v, final = outs[0], timeline["duration"]
            audio = ["-map", outs[1], "-c:a", "aac", "-b:a", "160k"] if len(outs) > 1 else []
        graph = f"{vf};{out_v}subtitles=filename=sub.ass:fontsdir={config.FONTS_DIR}[vs]"
        # -ss et -t avant -i : lecture rapide jusqu'au début, et seulement la durée du clip.
        args = ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src), *extra, "-filter_complex", graph,
                "-map", "[vs]", *audio, *ENC, "-movflags", "+faststart", "clip.mp4"]
        run_ffmpeg(args, final, lambda p: progress(0.15 + 0.8 * p, "Rendu"), cwd=out_dir)
        return shots, kind

    fixed_size = False
    try:
        shots, kind = attempt(clip)
    except RenderError:
        # Suivi de taille (zoompan) refusé par cet ffmpeg : même montage, zone de taille fixe, plutôt qu'un clip raté.
        layers = (clip.get("composition") or {}).get("layers") or []
        if layout != "compose" or not any(l.get("follow_size") for l in layers):
            raise
        comp = {**clip["composition"], "layers": [{**l, "follow_size": False} for l in layers]}
        shots, kind = attempt({**clip, "composition": comp})
        fixed_size = True
    progress(0.96, "Affiche")
    if timeline:
        dur = timeline["duration"]
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-ss", f"{min(1.2, dur / 2):.2f}", "-i", "clip.mp4",
                    "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", "poster.jpg"], cwd=out_dir, check=False)
    size = (out_dir / "clip.mp4").stat().st_size
    res = {"file": "clip.mp4", "size": size, "shots": len(shots) or None, "words": len(cw),
           "frame_plan": frame_plan(clip, media, kind, shots, fixed_size, timeline["kept"] if timeline else None)}
    if layout == "speaker":
        res["speaker_plan"] = plan.get("speaker_plan") or {"persons": 0, "shots": []}
    return res


def frame_plan(clip: dict, media: dict, kind: str, shots: list, fixed_size: bool,
               kept: Optional[list[tuple[float, float]]]) -> dict:
    """Cadrage réellement rendu, pour que l'éditeur montre sur la source ce que le clip garde (contrat :
    docs/PROTO_CUT.md, « Plan de cadrage gardé sur le clip »). `settings` : réglages du clip reçu, avant le repli
    taille fixe, comparés à ceux du clip en cours pour savoir si le plan vaut encore."""
    plan: dict = {"source": {"w": int(media["width"]), "h": int(media["height"])}, "kind": kind}
    if kind == "crop":
        plan["shots"] = [[float(t), float(x)] for t, x in shots]
    if kind == "compose" and fixed_size:
        plan["fixed_size"] = True
    if kept:
        plan["kept"] = [[float(a), float(b)] for a, b in kept]
    plan["settings"] = {k: copy.deepcopy(clip.get(k)) for k in FRAME_SETTINGS}
    return plan


def cut_timeline(clip: dict, src: Path, media: dict) -> Optional[dict]:
    """Coupes actives d'un clip : {kept (s de la source, bords calés sur les images), duration (clip final), graph
    et outs (cuts.concat_graph depuis [v0])} ; None sans coupe active."""
    if not cuts.active_spans(clip):
        return None
    start, end = float(clip["start"]), float(clip["end"])
    fps = fps_of(src)
    kept = cuts.kept_ranges(clip, fps)
    graph, outs = cuts.concat_graph([(a - start, b - start) for a, b in kept], end - start, fps,
                                    bool(media.get("has_audio")))
    return {"kept": kept, "duration": sum(b - a for a, b in kept), "graph": graph, "outs": outs}


def hyperframes_project(src: Path, out_dir: Path, clip: dict, words: list[dict], media: dict, source: dict) -> Path:
    """hyperframes.zip du clip (fabriqué à la première demande, puis gardé jusqu'au prochain rendu du clip)."""
    zpath = out_dir / "hyperframes.zip"
    if zpath.exists():
        return zpath
    vf_file = out_dir / "frame.txt"
    if not vf_file.exists():
        raise RenderError("Rendez d'abord le clip.")
    start, end = float(clip["start"]), float(clip["end"])
    tag = uuid.uuid4().hex[:8]   # deux demandes en même temps ne se marchent pas dessus
    base = out_dir / f"base-{tag}.mp4"
    try:
        extra = json.loads((out_dir / "frame_inputs.json").read_text("utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        extra = []
    graph, out_v, audio, final = vf_file.read_text("utf-8"), "[v0]", _audio(media), end - start
    cw = words_between(words, start, end)
    timeline = cut_timeline(clip, src, media)
    if timeline:
        graph, out_v, final = f"{graph};{timeline['graph']}", timeline["outs"][0], timeline["duration"]
        audio = ["-map", timeline["outs"][1], "-c:a", "aac", "-b:a", "160k"] if len(timeline["outs"]) > 1 else []
        cw = cuts.remap_words(cw, timeline["kept"])
    run_ffmpeg(["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(src), *extra,
                "-filter_complex", graph,
                "-map", out_v, *audio, *ENC, "-movflags", "+faststart", base.name], final, cwd=out_dir)
    tmp = out_dir / f"hyperframes-{tag}.zip.tmp"
    hyperframes.export_zip(tmp, base, cw, clip, clip.get("style") or "karaoke", source, placement(clip),
                           timeline["kept"] if timeline else None)
    tmp.replace(zpath)
    base.unlink(missing_ok=True)
    return zpath


def cover_frame(clip_dir: Path, clip: dict, src: Optional[Path], t: float, dest: Path) -> None:
    """Image à `t` s du clip en 1080×1920, sans sous-titres ni accroche quand le cadrage du rendu est gardé (frame.txt),
    sinon prise dans clip.mp4."""
    W, H = config.OUT_W, config.OUT_H
    graph = clip_dir / "frame.txt"
    if src and graph.exists():
        start, end = float(clip["start"]), float(clip["end"])
        try:
            extra = json.loads((clip_dir / "frame_inputs.json").read_text("utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            extra = []
        at = t
        if cuts.active_spans(clip):   # t est un instant du clip coupé : celui de la source pour le cadrage
            at = cuts.to_source(t, cuts.kept_ranges(clip, fps_of(src))) - start
        # -ss après -map : les expressions du cadrage comptent le temps depuis le début du clip, comme au rendu.
        r = subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
                            "-i", str(src), *extra, "-filter_complex", graph.read_text("utf-8"), "-map", "[v0]",
                            "-ss", f"{at:.3f}", "-frames:v", "1", str(dest)], cwd=clip_dir, capture_output=True)
        if r.returncode == 0 and dest.exists() and dest.stat().st_size:
            return
    r = subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-ss", f"{t:.3f}", "-i", "clip.mp4", "-frames:v", "1",
                        "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}", str(dest)],
                       cwd=clip_dir, capture_output=True)
    if r.returncode != 0 or not dest.exists() or not dest.stat().st_size:
        raise RenderError("Image de la miniature illisible.")


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        if lines and draw.textlength(f"{lines[-1]} {word}", font=font) <= width:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(word)
    return lines


def cover_image(frame: Path, text: str, band: tuple[float, float], dest: Path) -> None:
    """Miniature 1080×1920 JPEG : l'image et le texte, en blanc cerné de noir, le plus grand possible dans la bande
    `band` (parts de la hauteur depuis le haut) et dans 86 % de la largeur, 3 lignes au plus."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    W, H = config.OUT_W, config.OUT_H
    with Image.open(frame) as im:
        img = ImageOps.fit(im.convert("RGB"), (W, H))
    text = " ".join((text or "").split())
    if text:
        draw = ImageDraw.Draw(img)
        top, bottom = int(band[0] * H), int(band[1] * H)
        font_path = str(config.FONTS_DIR / "Montserrat-ExtraBold.ttf")
        for size in range(132, 47, -6):
            font = ImageFont.truetype(font_path, size)
            lines = _wrap(draw, text, font, int(W * 0.86))
            line_h = int(size * 1.15)
            if len(lines) <= 3 and len(lines) * line_h <= bottom - top \
                    and all(draw.textlength(line, font=font) <= W * 0.86 for line in lines):
                break
        lines = lines[:3]
        y = top + (bottom - top - len(lines) * line_h) // 2
        stroke = max(4, size // 11)
        for line in lines:
            draw.text((W / 2, y), line, font=font, fill="white", anchor="ma", stroke_width=stroke, stroke_fill="black")
            y += line_h
    img.save(dest, "JPEG", quality=90)


def _fps(path: Path) -> str:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    rate = (out.stdout or "").strip()
    try:
        num, _, den = rate.partition("/")
        if float(num) / float(den or 1) > 0:
            return rate
    except (ValueError, ZeroDivisionError):
        pass
    return "30"


def fps_of(path: Path) -> float:
    num, _, den = _fps(path).partition("/")
    return float(num) / float(den or 1)


COVER_TAIL = 0.2   # s de miniature collées à la fin du fichier publié


def with_cover_end(clip_file: Path, cover: Path, dest: Path) -> float:
    """`dest` = le clip suivi de la miniature pendant COVER_TAIL s (son prolongé par du silence) ; rend l'instant (s)
    où la miniature commence."""
    media = probe_media(clip_file)
    w, h, dur, fps = media["width"], media["height"], media["duration"], _fps(clip_file)
    total = dur + COVER_TAIL
    graph = (f"[1:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={fps},format=yuv420p[c];"
             f"[0:v]setsar=1,fps={fps},format=yuv420p[m];[m][c]concat=n=2:v=1:a=0[v]")
    audio: list[str] = []
    if media.get("has_audio"):
        graph += f";[0:a]apad=whole_dur={total:.3f}[a]"
        audio = ["-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    run_ffmpeg(["-i", str(clip_file), "-loop", "1", "-framerate", fps, "-t", f"{COVER_TAIL}", "-i", str(cover),
                "-filter_complex", graph, "-map", "[v]", *audio, *ENC, "-t", f"{total:.3f}", "-movflags", "+faststart",
                str(dest)], total)
    return dur
