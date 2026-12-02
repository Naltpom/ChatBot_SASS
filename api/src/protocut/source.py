"""Sources : recherche YouTube, fiche d'une vidéo (vues, licence, moments les plus revus) et téléchargement (yt-dlp).

yt-dlp lit YouTube et ~1 800 autres sites (archive.org, Vimeo, Dailymotion, PeerTube…). Depuis un serveur, YouTube
demande souvent de « confirmer que vous n'êtes pas un robot » : les réglages de la page acceptent alors un fichier
cookies.txt (compte YouTube dédié) et/ou un proxy, sinon on importe le fichier depuis le téléphone.
"""
from __future__ import annotations

import base64
import os
import tempfile
import urllib.parse
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Optional

from . import store


class SourceError(Exception):
    """Erreur lisible par une personne (affichée telle quelle sur la page)."""


BLOCKED_HINT = ("YouTube refuse ce serveur (« confirmez que vous n'êtes pas un robot »). Ajoutez des cookies YouTube "
                "ou un proxy dans les réglages de Proto Cut, ou importez le fichier vidéo depuis votre téléphone.")

SORTS = {"relevance": 0, "date": 2, "views": 3}
DURATIONS = {"any": 0, "short": 1, "long": 2, "medium": 3}
UPLOAD_DATES = {"any": 0, "hour": 1, "today": 2, "week": 3, "month": 4, "year": 5}


def search_filter(sort: str = "views", cc: bool = True, duration: str = "any", upload: str = "any") -> str:
    """Paramètre `sp` des résultats de recherche YouTube (protobuf : tri, puis filtres date/durée/licence)."""
    filters = b""
    if UPLOAD_DATES.get(upload):
        filters += bytes([0x08, UPLOAD_DATES[upload]])
    if DURATIONS.get(duration):
        filters += bytes([0x18, DURATIONS[duration]])
    if cc:
        filters += bytes([0x30, 0x01])
    raw = (bytes([0x08, SORTS[sort]]) if SORTS.get(sort) else b"") + (bytes([0x12, len(filters)]) + filters if filters else b"")
    return base64.b64encode(raw).decode()


@contextmanager
def _ydl(extra: Optional[dict] = None):
    import yt_dlp  # import tardif : l'API démarre même sans yt-dlp
    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "socket_timeout": 30}
    cookies = store.secret("cookies")
    proxy = store.secret("proxy")
    tmp = None
    if cookies:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        tmp.write(cookies if cookies.endswith("\n") else cookies + "\n")
        tmp.close()
        opts["cookiefile"] = tmp.name
    if proxy:
        opts["proxy"] = proxy
    opts.update(extra or {})
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            yield ydl
    except Exception as e:  # yt_dlp.utils.DownloadError & co
        msg = str(e)
        if "not a bot" in msg or "Sign in to confirm" in msg or "HTTP Error 403" in msg:
            raise SourceError(BLOCKED_HINT) from e
        if "Unsupported URL" in msg:
            raise SourceError("Lien non reconnu : collez l'adresse d'une vidéo (YouTube, archive.org, Vimeo…).") from e
        if "Private video" in msg or "unavailable" in msg.lower():
            raise SourceError("Vidéo privée ou indisponible.") from e
        raise SourceError(msg.replace("ERROR: ", "")[:400]) from e
    finally:
        if tmp:
            os.unlink(tmp.name)


def _thumb(e: dict) -> Optional[str]:
    if e.get("thumbnail"):
        return e["thumbnail"]
    th = e.get("thumbnails") or []
    return th[-1]["url"] if th else (f"https://i.ytimg.com/vi/{e['id']}/hqdefault.jpg" if e.get("id") else None)


def search(q: str, sort: str = "views", cc: bool = True, duration: str = "any", upload: str = "any", limit: int = 20) -> list[dict]:
    url = "https://www.youtube.com/results?" + urllib.parse.urlencode(
        {"search_query": q, "sp": search_filter(sort, cc, duration, upload)})
    with _ydl({"extract_flat": True, "playlistend": max(1, min(limit, 40)), "skip_download": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    out = []
    for e in (info or {}).get("entries") or []:
        if not e or e.get("ie_key") not in (None, "Youtube") or not e.get("id"):
            continue
        out.append({
            "id": e["id"], "url": e.get("url") or f"https://www.youtube.com/watch?v={e['id']}",
            "title": e.get("title"), "channel": e.get("channel") or e.get("uploader"),
            "duration": e.get("duration"), "views": e.get("view_count"),
            "thumbnail": f"https://i.ytimg.com/vi/{e['id']}/hqdefault.jpg", "license": "Creative Commons" if cc else None,
        })
    return out


def heatmap_of(info: dict) -> list[list[float]]:
    """Courbe « moments les plus revus » : [[début_s, fin_s, valeur 0-1], …] (vide si YouTube ne la donne pas)."""
    out = []
    for h in info.get("heatmap") or []:
        try:
            out.append([round(float(h["start_time"]), 2), round(float(h["end_time"]), 2), round(float(h["value"]), 4)])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def peaks(heatmap: list[list[float]], n: int = 8, skip_intro: float = 0.04) -> list[dict]:
    """Pics de la courbe : maxima locaux au-dessus de la moyenne, du plus fort au plus faible (hors toute première
    tranche, où les relectures du début gonflent souvent la courbe)."""
    if len(heatmap) < 3:
        return []
    total = heatmap[-1][1] or 1
    vals = [h[2] for h in heatmap]
    mean = sum(vals) / len(vals)
    cands = []
    for i, (s, e, v) in enumerate(heatmap):
        if s < total * skip_intro:
            continue
        left = vals[i - 1] if i > 0 else -1
        right = vals[i + 1] if i + 1 < len(vals) else -1
        if v >= left and v >= right and v > mean:
            cands.append({"t": round((s + e) / 2, 1), "value": v})
    cands.sort(key=lambda c: c["value"], reverse=True)
    picked: list[dict] = []
    for c in cands:   # pics distincts (au moins 3 % de la durée entre deux)
        if all(abs(c["t"] - p["t"]) > total * 0.03 for p in picked):
            picked.append(c)
        if len(picked) >= n:
            break
    return picked


def _license(info: dict) -> Optional[str]:
    lic = info.get("license")
    if lic:
        return str(lic)
    return None


def probe(url: str) -> dict:
    """Fiche d'une vidéo, sans la télécharger."""
    if not url.startswith(("http://", "https://")):
        raise SourceError("Collez une adresse qui commence par https://")
    with _ydl({"skip_download": True, "noplaylist": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise SourceError("Vidéo introuvable.")
    if info.get("_type") == "playlist":
        raise SourceError("C'est une liste de lecture : collez le lien d'une seule vidéo.")
    hm = heatmap_of(info)
    return {
        "kind": "url", "url": info.get("webpage_url") or url, "id": info.get("id"),
        "extractor": info.get("extractor_key") or info.get("extractor"),
        "title": info.get("title"), "channel": info.get("channel") or info.get("uploader"),
        "duration": info.get("duration"), "views": info.get("view_count"), "likes": info.get("like_count"),
        "comments": info.get("comment_count"), "upload_date": info.get("upload_date"),
        "license": _license(info), "language": info.get("language"), "thumbnail": _thumb(info),
        "heatmap": hm, "peaks": peaks(hm),
        "chapters": [{"start": c.get("start_time"), "end": c.get("end_time"), "title": c.get("title")}
                     for c in (info.get("chapters") or [])][:60],
        "description": (info.get("description") or "")[:1500],
        "tags": (info.get("tags") or [])[:20],
    }


def download(url: str, dest: Path, progress: Callable[[float, str], None]) -> Path:
    """Télécharge la vidéo (1080p au plus, mp4) en `dest` ; progress(0-1, texte)."""
    dest.parent.mkdir(parents=True, exist_ok=True)

    def hook(d: dict) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            if total:
                progress(min(done / total, 0.99), f"{done / 1e6:.0f} / {total / 1e6:.0f} Mo")
        elif d.get("status") == "finished":
            progress(0.99, "Assemblage")

    opts = {
        "outtmpl": str(dest.with_suffix(".%(ext)s")),
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
        "merge_output_format": "mp4", "noplaylist": True, "progress_hooks": [hook],
        "concurrent_fragment_downloads": 4, "retries": 3,
    }
    with _ydl(opts) as ydl:
        ydl.extract_info(url, download=True)
    if dest.exists():
        return dest
    for p in dest.parent.glob(dest.stem + ".*"):   # autre conteneur que mp4 (webm/mkv)
        if p.suffix in (".mp4", ".mkv", ".webm", ".mov") and not p.name.endswith(".part"):
            return p
    raise SourceError("Téléchargement terminé mais fichier introuvable.")
