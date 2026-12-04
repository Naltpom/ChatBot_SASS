"""Flux RSS d'une émission (GET /podcast/<slug>.xml) : RSS 2.0 + itunes (Apple), podcast (Podcasting 2.0), content
et atom (lien vers soi-même, demandé par les validateurs).

Seulement les épisodes publiés (audio prêt, date passée), du plus récent au plus ancien. Champs obligatoires d'Apple
et de Spotify : titre, description, langue, image carrée en https, catégorie, explicite, auteur, propriétaire avec
e-mail (code de vérification), et pour chaque épisode titre, enclosure (url, length, type), guid, pubDate (RFC 2822).
`missing()` liste ce qui manque pour qu'une plateforme accepte le flux (aperçu dans cm). Validation par
tests/test_cm_podcast.py.
"""
from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import format_datetime
from typing import Optional

from src.models.cm_podcast import CmPodcastEpisode, CmPodcastShow
from src.services import cm_podcast as pod

NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "podcast": "https://podcastindex.org/namespace/1.0",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "atom": "http://www.w3.org/2005/Atom",
}
for _p, _u in NS.items():
    ET.register_namespace(_p, _u)

GENERATOR = "Chapote CM (https://cm.chapote.fr)"


def _q(prefix: str, tag: str) -> str:
    return f"{{{NS[prefix]}}}{tag}"


def rfc2822(dt: datetime) -> str:
    return format_datetime(dt.replace(tzinfo=timezone.utc), usegmt=True)


def _sub(parent: ET.Element, tag: str, text: Optional[str] = None, **attrs) -> ET.Element:
    e = ET.SubElement(parent, tag, {k: v for k, v in attrs.items() if v is not None})
    if text is not None:
        e.text = text
    return e


def last_build(show: CmPodcastShow, episodes: list[CmPodcastEpisode]) -> datetime:
    """Date du dernier changement visible : émission, ou épisode publié (sortie ou modification)."""
    dates = [show.updated_at or show.created_at]
    for ep in episodes:
        dates += [ep.publish_at, ep.updated_at]
    return max(d for d in dates if d is not None).replace(microsecond=0)


def build(show: CmPodcastShow, episodes: list[CmPodcastEpisode], now: datetime) -> tuple[bytes, datetime]:
    """(XML du flux, date du dernier changement) ; `episodes` : tous ceux de l'émission, triés ou non."""
    items = sorted((e for e in episodes if pod.in_feed(e, now)), key=lambda e: (e.publish_at, e.id), reverse=True)
    built = last_build(show, items)
    rss = ET.Element("rss", {"version": "2.0"})
    ch = _sub(rss, "channel")
    url = pod.feed_url(show.slug)
    _sub(ch, _q("atom", "link"), href=url, rel="self", type="application/rss+xml")
    _sub(ch, "title", show.title)
    _sub(ch, "link", show.website or url)
    _sub(ch, "description", show.description)
    _sub(ch, "language", show.language)
    if show.copyright:
        _sub(ch, "copyright", show.copyright)
    _sub(ch, "lastBuildDate", rfc2822(built))
    _sub(ch, "generator", GENERATOR)
    _sub(ch, _q("itunes", "author"), show.author)
    if show.subtitle:
        _sub(ch, _q("itunes", "subtitle"), show.subtitle)
    _sub(ch, _q("itunes", "summary"), show.description)
    _sub(ch, _q("itunes", "type"), show.show_type)
    owner = _sub(ch, _q("itunes", "owner"))
    _sub(owner, _q("itunes", "name"), show.owner_name or show.author)
    _sub(owner, _q("itunes", "email"), show.owner_email)
    image = pod.show_image_url(show)
    if image:
        _sub(ch, _q("itunes", "image"), href=image)
        img = _sub(ch, "image")
        _sub(img, "url", image)
        _sub(img, "title", show.title)
        _sub(img, "link", show.website or url)
    for main, sub in show.categories or []:
        c = ET.SubElement(ch, _q("itunes", "category"), {"text": main})     # attribut « text » (règle Apple)
        if sub:
            ET.SubElement(c, _q("itunes", "category"), {"text": sub})
    _sub(ch, _q("itunes", "explicit"), "true" if show.explicit else "false")
    _sub(ch, _q("podcast", "guid"), show.guid)
    _sub(ch, _q("podcast", "locked"), "yes" if show.locked else "no", owner=show.owner_email)
    for ep in items:
        it = _sub(ch, "item")
        _sub(it, "title", ep.title)
        _sub(it, _q("itunes", "title"), ep.title)
        _sub(it, "description", ep.description)
        _sub(it, _q("content", "encoded"), ep.description_html or pod.html.escape(ep.description).replace("\n", "<br>"))
        _sub(it, "guid", ep.guid, isPermaLink="false")
        _sub(it, "pubDate", rfc2822(ep.publish_at))
        _sub(it, "enclosure", url=pod.episode_audio_url(show, ep), length=str(ep.audio_size or 0),
             type=ep.audio_mime or "audio/mpeg")
        _sub(it, _q("itunes", "duration"), str(int(round(ep.duration_sec or 0))))
        _sub(it, _q("itunes", "episodeType"), ep.episode_type)
        if ep.season_number:
            _sub(it, _q("itunes", "season"), str(ep.season_number))
        if ep.episode_number:
            _sub(it, _q("itunes", "episode"), str(ep.episode_number))
        explicit = show.explicit if ep.explicit is None else ep.explicit
        _sub(it, _q("itunes", "explicit"), "true" if explicit else "false")
        ep_image = pod.episode_image_url(show, ep)
        if ep_image:
            _sub(it, _q("itunes", "image"), href=ep_image)
        transcript = pod.episode_transcript_url(show, ep)
        if transcript:
            _sub(it, _q("podcast", "transcript"), url=transcript, type=ep.transcript_mime,
                 **({"rel": "captions"} if ep.transcript_mime in ("text/vtt", "application/x-subrip") else {}))
    ET.indent(rss, space="  ")
    body = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="utf-8", xml_declaration=False) + b"\n"
    return body, built


def etag(body: bytes) -> str:
    return '"' + hashlib.sha256(body).hexdigest()[:32] + '"'


def missing(show: CmPodcastShow, episodes: list[CmPodcastEpisode], now: datetime) -> list[str]:
    """Ce qui empêche encore l'inscription sur les plateformes (aperçu du flux dans cm)."""
    out = []
    if not show.image_path:
        out.append("Image de l'émission : carré de 1 400 à 3 000 px, JPEG ou PNG (Apple et Spotify la demandent).")
    if not any(pod.in_feed(e, now) for e in episodes):
        out.append("Aucun épisode publié : les plateformes refusent un flux vide. Publiez au moins un épisode.")
    return out
