"""Article d'une nouveauté : version texte pour les apps sans rendu des blocs, choix des médias et des textes selon la
langue."""
import re
from typing import Optional

SLOTS = ("web", "web_en", "app", "app_en")
# Même format dans l'autre langue, puis l'autre format : une vidéo verticale traduite vaut moins, sur le site, que
# l'horizontale en français.
_ORDER = {("web", False): ("web", "app", "web_en", "app_en"), ("web", True): ("web_en", "web", "app_en", "app"),
          ("app", False): ("app", "web", "app_en", "web_en"), ("app", True): ("app_en", "app", "web_en", "web")}
_COLORED = re.compile(r"\[([^\]]+)\]\(#[a-z]+\)")
_BULLET = re.compile(r"^(?:[-*•]|\d+[.)])\s+")


def step_lines(text: str) -> list[str]:
    return [_BULLET.sub("", line.strip()) for line in text.split("\n") if line.strip()]


def pick(slots: Optional[dict], platform: str, en: bool) -> Optional[int]:
    return next((slots[s] for s in _ORDER[platform, en] if slots.get(s)), None) if slots else None


def media_ids(cover: Optional[dict], blocks: Optional[list]) -> set[int]:
    slots = [cover or {}] + [b["media"] for b in blocks or [] if b["type"] == "media"]
    return {s[name] for s in slots for name in SLOTS if s.get(name)}


def tr(block: dict, field: str, en: bool) -> str:
    return ((en and block.get(f"{field}_en")) or block.get(field) or "").strip()


def translated(blocks: list) -> bool:
    return any(key.endswith("_en") and value for b in blocks for key, value in b.items())


def plain_body(blocks: list, en: bool) -> str:
    """Markdown simple (paragraphes, listes, gras, liens) : tout ce que sait afficher une app sans rendu des blocs."""
    parts: list[str] = []
    for b in blocks:
        kind = b["type"]
        if kind == "heading" and tr(b, "text", en):
            parts.append(f"**{tr(b, 'text', en)}**")
        elif kind == "text":
            parts.append(tr(b, "text", en))
        elif kind == "steps":
            parts.append("\n".join(f"- {line}" for line in step_lines(tr(b, "text", en))))
        elif kind == "callout":
            title = tr(b, "title", en)
            parts += [f"**{title}**" if title else "", tr(b, "text", en)]
        elif kind == "button" and tr(b, "label", en):
            parts.append(f"[{tr(b, 'label', en)}]({b['href']})")
    return _COLORED.sub(r"\1", "\n\n".join(p for p in parts if p))


def public_blocks(blocks: list, en: bool, files: dict[int, dict]) -> list[dict]:
    """Blocs dans une seule langue ; un bloc sans texte dans cette langue, ou sans fichier lisible, disparaît."""
    out = []
    for b in blocks:
        kind = b["type"]
        if kind != "media" and not any(tr(b, field, en) for field in ("text", "title", "label")):
            continue
        if kind == "media":
            media = public_media(b["media"], en, files)
            if media:
                out.append({"type": kind, "size": b["size"], "playback": b["playback"], **media,
                            "alt": tr(b, "alt", en), "caption": tr(b, "caption", en)})
        elif kind == "button":
            out.append({"type": kind, "label": tr(b, "label", en), "href": b["href"]})
        elif kind == "steps":
            out.append({"type": kind, "steps": step_lines(tr(b, "text", en))})
        elif kind == "callout":
            out.append({"type": kind, "tone": b["tone"], "title": tr(b, "title", en), "text": tr(b, "text", en)})
        elif kind == "heading":
            out.append({"type": kind, "text": tr(b, "text", en), "color": b.get("color")})
        else:
            out.append({"type": kind, "text": tr(b, "text", en)})
    return out


def public_media(slots: Optional[dict], en: bool, files: dict[int, dict]) -> Optional[dict]:
    web, app = files.get(pick(slots, "web", en)), files.get(pick(slots, "app", en))
    return {"web": web or app, "app": app or web} if web or app else None
