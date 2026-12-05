"""Textes par plateforme et miniature d'un clip à programmer (programmation automatique, option `auto_schedule`).

- **Textes** (`clip.texts`, outil de coût « textes », modèle `model_suggest`) : écrits par Claude dans la langue de la
  vidéo d'après la transcription du clip, puis bornés aux règles des plateformes : TikTok légende sans hashtag + 5
  hashtags au plus en tout ; YouTube titre de 100 caractères au plus, description avec #Shorts, mots-clés ; Instagram
  légende avec ses hashtags ; Facebook description. Appel raté : textes tirés du titre, de la légende et des hashtags
  de la sélection.
- **Miniature** (`cover.jpg` du clip, `clip.cover = {t, text, position}`, outil « miniature », modèle `model_review`) :
  Claude choisit une image du clip, un texte court et sa place (haut, milieu, bas) ; le serveur déplace le texte s'il
  recouvre un visage détecté, puis compose l'image (render.cover_image). Appel raté : l'image où les visages sont les
  plus grands et l'accroche.
"""
from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Optional

from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import tiktok_service as tt
from src.services import youtube_service as yt

from . import costs, montage, render, store
from .analyze import claude_json
from .transcribe import words_between

TIKTOK_HASHTAGS = 5
INSTAGRAM_HASHTAGS = 10
SHORTS = "#Shorts"
YOUTUBE_TAGS_CHARS = 400
COVER_TEXT_MAX = 40
COVER_FRAMES = 6
# Bandes du texte de la miniature (parts de la hauteur depuis le haut), hors de l'en-tête et de la légende des applis.
BANDS = {"top": (0.09, 0.27), "middle": (0.41, 0.59), "bottom": (0.60, 0.78)}
HASHTAG = re.compile(r"#[^\s#]+")


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_STR = {"type": "string"}
_LIST = {"type": "array", "items": {"type": "string"}}
TEXTS_SCHEMA = _obj({
    "tiktok": _obj({"caption": _STR, "hashtags": _LIST}),
    "youtube": _obj({"title": _STR, "description": _STR, "tags": _LIST}),
    "instagram": _obj({"caption": _STR, "hashtags": _LIST}),
    "facebook": _obj({"description": _STR}),
})

TEXTS_SYSTEM = f"""Tu écris les textes de publication d'un clip vertical, pour chaque réseau, dans la langue indiquée (celle de
la vidéo). Tu reçois le titre et la chaîne de la vidéo d'origine, le titre, l'accroche et la légende proposés pour le clip,
et ce qui est dit dans le clip.
- tiktok : caption = 1 à 3 phrases qui donnent envie de regarder (question ou promesse), sans hashtag ; hashtags = 3 à
  {TIKTOK_HASHTAGS} hashtags précis, jamais plus de {TIKTOK_HASHTAGS} ;
- youtube : title = titre accrocheur de {yt.TITLE_MAX} caractères au plus ; description = 2 à 4 phrases, crédit de la
  vidéo d'origine, puis {SHORTS} et 2 ou 3 hashtags ; tags = 5 à 10 mots-clés sans # ;
- instagram : caption = 2 à 4 phrases, ton direct, sans hashtag ; hashtags = 3 à 8 hashtags ;
- facebook : description = 1 à 3 phrases, sans hashtag.
N'invente rien qui ne soit pas dans le clip. Pas de lien, pas d'emoji en excès."""

COVER_SCHEMA = _obj({
    "frame": {"type": "integer", "description": "Numéro de l'image choisie (1 = la première)."},
    "text": {"type": "string", "description": f"Texte de la miniature, {COVER_TEXT_MAX} caractères au plus."},
    "position": {"type": "string", "enum": list(BANDS)},
    "reason": {"type": "string"},
})

COVER_SYSTEM = f"""Tu construis la miniature d'un clip vertical (1080×1920) pour TikTok et Instagram. Tu reçois des images du
clip, numérotées, avec les visages détectés (boîtes x, y, largeur, hauteur en parts de l'image). Choisis l'image la plus
forte (visage expressif, action lisible, image nette, sans transition), un texte court de 2 à 6 mots dans la langue
indiquée qui donne envie de regarder sans répéter l'accroche mot pour mot ({COVER_TEXT_MAX} caractères au plus), et sa
place : « top » (9 à 27 % de la hauteur), « middle » (41 à 59 %) ou « bottom » (60 à 78 %). Le texte ne doit recouvrir
aucun visage ni l'élément important de l'image."""


# --------------------------------------------------------------------------- textes

def _plain(text) -> str:
    """Texte sans hashtag ni balise, espaces resserrés."""
    text = HASHTAG.sub("", str(text or "")).replace("<", "").replace(">", "")
    return "\n".join(" ".join(line.split()) for line in text.splitlines()).strip()


def _hashtags(*groups, limit: int) -> list[str]:
    """Hashtags (« #mot ») sans doublon (casse ignorée), dans l'ordre, `limit` au plus."""
    out: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for t in group or []:
            tag = "#" + re.sub(r"[\s#,<>]+", "", str(t))
            if len(tag) > 1 and tag.lower() not in seen:
                seen.add(tag.lower())
                out.append(tag)
    return out[:limit]


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = text[:limit + 1].rsplit(" ", 1)[0] if " " in text[:limit + 1] else text[:limit]
    return head[:limit].rstrip(" ,;:-")


def _with_tags(text: str, tags: list[str]) -> str:
    return f"{text}\n\n{' '.join(tags)}".strip() if tags else text


def clean_texts(raw: Optional[dict], clip: dict) -> dict:
    """Textes bornés aux règles des plateformes ; un champ vide reprend le titre, la légende ou les hashtags du clip."""
    raw = raw or {}
    title = _plain(clip.get("title")) or "Clip"
    base = _plain(clip.get("caption")) or title
    clip_tags = clip.get("hashtags") or []

    tk = raw.get("tiktok") or {}
    tk_text = _plain(tk.get("caption")) or base
    tiktok = {"caption": _cut(tk_text, tt.TITLE_MAX - 200),
              "hashtags": _hashtags(HASHTAG.findall(str(tk.get("caption") or "")), tk.get("hashtags") or clip_tags,
                                    limit=TIKTOK_HASHTAGS)}

    ytr = raw.get("youtube") or {}
    yt_title = _cut(" ".join(_plain(ytr.get("title")).split()) or title, yt.TITLE_MAX) or "Clip"
    desc = str(ytr.get("description") or base).replace("<", "").replace(">", "").strip()
    if SHORTS.lower() not in desc.lower():
        desc = f"{desc}\n\n{SHORTS}".strip()
    while len(desc.encode("utf-8")) > yt.DESCRIPTION_MAX_BYTES - 100:
        desc = _cut(desc, len(desc) - 100)
        if SHORTS.lower() not in desc.lower():
            desc = f"{desc}\n\n{SHORTS}"
    tags: list[str] = []
    used = 0
    for t in ytr.get("tags") or [x.lstrip("#") for x in clip_tags]:
        t = " ".join(re.sub(r"[#,<>]", "", str(t)).split())
        cost = len(t) + (2 if " " in t else 0) + (1 if tags else 0)
        if t and t.lower() not in {x.lower() for x in tags} and used + cost <= YOUTUBE_TAGS_CHARS:
            tags.append(t)
            used += cost
    youtube = {"title": yt_title, "description": desc, "tags": tags}

    igr = raw.get("instagram") or {}
    ig_tags = _hashtags(HASHTAG.findall(str(igr.get("caption") or "")), igr.get("hashtags") or clip_tags,
                        limit=INSTAGRAM_HASHTAGS)
    ig_room = ig.CAPTION_MAX - len(" ".join(ig_tags)) - 2
    instagram = {"caption": _with_tags(_cut(_plain(igr.get("caption")) or base, ig_room), ig_tags)}

    fbr = raw.get("facebook") or {}
    facebook = {"description": _cut(_plain(fbr.get("description")) or base, fb.DESCRIPTION_MAX)}
    return {"tiktok": tiktok, "youtube": youtube, "instagram": instagram, "facebook": facebook}


def _transcript(job_id: str, clip: dict) -> str:
    words = (store.read_json(job_id, "transcript.json", {}) or {}).get("words") or []
    text = " ".join(w["w"] for w in words_between(words, float(clip["start"]), float(clip["end"])))
    return text[:4000]


def ask_texts(api_key: str, model: str, job: dict, clip: dict) -> tuple[dict, dict]:
    src = job.get("source") or {}
    lang = job.get("language") or src.get("language") or "fr"
    lines = [f"Langue : {lang}.", f"Vidéo d'origine : « {src.get('title') or ''} »" + (f", chaîne {src['channel']}" if src.get("channel") else "")
             + (f", licence {src['license']}" if src.get("license") else "") + ".",
             f"Titre du clip : {clip.get('title') or ''}", f"Accroche : {clip.get('hook') or ''}",
             f"Légende proposée : {clip.get('caption') or ''}", f"Hashtags proposés : {' '.join(clip.get('hashtags') or [])}",
             f"Ce qui est dit dans le clip : {_transcript(job['id'], clip)}"]
    raw, usage = claude_json(api_key, model, "low", TEXTS_SYSTEM, [{"type": "text", "text": "\n".join(lines)}],
                             TEXTS_SCHEMA, 3000, "textes du clip")
    return clean_texts(raw, clip), usage


def texts(job: dict, clip: dict) -> dict:
    """Textes du clip : ceux déjà écrits, sinon ceux de Claude (coût relevé), sinon ceux de la sélection."""
    if isinstance(clip.get("texts"), dict):
        return clip["texts"]
    key = store.secret("anthropic_key")
    if key:
        model = store.raw_settings().get("model_suggest") or "claude-haiku-5-5"
        try:
            out, usage = ask_texts(key, model, job, clip)
            costs.record("textes", usage, job["id"])
            return out
        except Exception as e:  # noqa: BLE001  les textes de la sélection suffisent pour publier
            print(f"[textes] {clip['id']} : {e}", flush=True)
    return clean_texts(None, clip)


# --------------------------------------------------------------------------- miniature

def _overlap(band: tuple[float, float], faces: list[list[float]]) -> float:
    total = 0.0
    for f in faces:
        x, y, w, h = f[:4]
        dy = min(y + h, band[1]) - max(y, band[0])
        dx = min(x + w, 0.93) - max(x, 0.07)
        if dy > 0 and dx > 0:
            total += dx * dy
    return total


def safe_band(position: str, faces: list[list[float]]) -> str:
    """Place du texte : celle demandée si elle ne recouvre aucun visage, sinon la première libre (haut, bas, milieu),
    sinon celle qui en recouvre le moins."""
    order = [position if position in BANDS else "top"] + [b for b in ("top", "bottom", "middle") if b != position]
    for b in order:
        if _overlap(BANDS[b], faces) == 0:
            return b
    return min(order, key=lambda b: _overlap(BANDS[b], faces))


def ask_cover(api_key: str, model: str, job: dict, clip: dict, images: list[tuple[float, bytes]],
              faces: list[list[list[float]]]) -> tuple[dict, dict]:
    lang = job.get("language") or (job.get("source") or {}).get("language") or "fr"
    content: list = []
    for n, ((t, jpg), boxes) in enumerate(zip(images, faces), 1):
        seen = "; ".join(f"[{b[0]:.2f}, {b[1]:.2f}, {b[2]:.2f}, {b[3]:.2f}]" for b in boxes) or "aucun"
        content.append({"type": "text", "text": f"Image {n} (à {t:.1f} s), visages : {seen}"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(jpg).decode()}})
    content.append({"type": "text", "text": f"Langue : {lang}. Titre du clip : {clip.get('title') or ''}. "
                                            f"Accroche : {clip.get('hook') or ''}. Construis la miniature."})
    return claude_json(api_key, model, "low", COVER_SYSTEM, content, COVER_SCHEMA, 1500, "miniature du clip")


def _face_area(boxes: list[list[float]]) -> float:
    return sum(b[2] * b[3] for b in boxes)


def cover(job: dict, clip: dict, src: Optional[Path]) -> Optional[dict]:
    """Construit `cover.jpg` dans le dossier du clip ; rend `{t, text, position}` (t : instant dans le clip, en s), ou
    None si aucune image du clip n'est lisible."""
    clip_dir = store.job_dir(job["id"]) / "clips" / clip["id"]
    dur = float(clip["end"]) - float(clip["start"])
    images = montage.frames(clip_dir / "clip.mp4", 0.0, dur, COVER_FRAMES)
    if not images:
        return None
    by_t = dict(montage.faces(images))
    faces = [by_t.get(t, []) for t, _ in images]
    pick = max(range(len(images)), key=lambda i: _face_area(faces[i]))
    text, position = clip.get("hook") or clip.get("title") or "", "top"
    key = store.secret("anthropic_key")
    if key:
        model = store.raw_settings().get("model_review") or "claude-sonnet-5-5"
        try:
            raw, usage = ask_cover(key, model, job, clip, images, faces)
            costs.record("miniature", usage, job["id"])
            if 1 <= int(raw.get("frame") or 0) <= len(images):
                pick = int(raw["frame"]) - 1
            text = str(raw.get("text") or "").strip() or text
            position = raw.get("position") or position
        except Exception as e:  # noqa: BLE001  miniature construite quand même, sur le choix par défaut
            print(f"[miniature] {clip['id']} : {e}", flush=True)
    text = _cut(" ".join(text.split()), COVER_TEXT_MAX)
    band = safe_band(position, faces[pick])
    t = images[pick][0]
    frame = clip_dir / "cover-frame.png"
    try:
        render.cover_frame(clip_dir, clip, src, t, frame)
        render.cover_image(frame, text, BANDS[band], clip_dir / "cover.jpg")
    finally:
        frame.unlink(missing_ok=True)
    return {"t": round(t, 2), "text": text, "position": band}
