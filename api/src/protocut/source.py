"""Sources : recherche YouTube, fiche d'une vidéo (vues, licence, moments les plus revus) et téléchargement (yt-dlp).

yt-dlp lit YouTube et ~1 800 autres sites (archive.org, Vimeo, Dailymotion, PeerTube…). Depuis un serveur, YouTube
demande souvent de « confirmer que vous n'êtes pas un robot » : les réglages de la page acceptent alors un fichier
cookies.txt (compte YouTube dédié) et/ou un proxy, sinon on importe le fichier depuis le téléphone.
"""
from __future__ import annotations

import base64
import os
import tempfile
import time
import urllib.parse
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Optional

from . import store


class SourceError(Exception):
    """Erreur lisible par une personne (affichée telle quelle sur la page)."""


BLOCKED_HINT = ("YouTube refuse ce serveur (« confirmez que vous n'êtes pas un robot »). Branchez le relais par votre PC, "
                "ou ajoutez des cookies YouTube ou un proxy dans les réglages de Proto Cut, ou importez le fichier depuis le téléphone.")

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


# Lien d'une personne limitée : sans l'extracteur générique, qui lirait n'importe quelle page et suivrait ses
# redirections (vers le réseau du serveur ou les métadonnées du cloud) ; seuls les sites connus de yt-dlp restent.
LIMITED_EXTRACTORS = {"allowed_extractors": ["default", "-generic"]}


def _probe_local(url: str, limited: bool = False) -> dict:
    with _ydl({"skip_download": True, "noplaylist": True, **(LIMITED_EXTRACTORS if limited else {})}) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise SourceError("Vidéo introuvable.")
    if info.get("_type") == "playlist":
        raise SourceError("C'est une liste de lecture : collez le lien d'une seule vidéo.")
    return normalize(info, url)


def normalize(info: dict, url: str) -> dict:
    """Fiche commune (yt-dlp local ou relais du PC, qui rend déjà ces champs)."""
    hm = heatmap_of(info) if info.get("heatmap") and isinstance(info["heatmap"][0], dict) else (info.get("heatmap") or [])
    return {
        "kind": "url", "url": info.get("webpage_url") or info.get("url") or url, "id": info.get("id"),
        "extractor": info.get("extractor_key") or info.get("extractor"),
        "title": info.get("title"), "channel": info.get("channel") or info.get("uploader"),
        "duration": info.get("duration"), "views": info.get("view_count", info.get("views")),
        "likes": info.get("like_count", info.get("likes")), "comments": info.get("comment_count", info.get("comments")),
        "upload_date": info.get("upload_date"),
        "license": _license(info), "language": info.get("language"), "thumbnail": _thumb(info),
        "heatmap": hm, "peaks": peaks(hm),
        "chapters": [{"start": c.get("start_time", c.get("start")), "end": c.get("end_time", c.get("end")), "title": c.get("title")}
                     for c in (info.get("chapters") or [])][:60],
        "description": (info.get("description") or "")[:1500],
        "tags": (info.get("tags") or [])[:20],
    }


def _too_long(seconds: float, max_seconds: float) -> str:
    return f"Vidéo trop longue ({seconds / 60:.0f} min) : {max_seconds / 60:.0f} min au plus."


def _download_local(url: str, dest: Path, progress: Callable[[float, str], None],
                    max_seconds: Optional[float] = None, limited: bool = False,
                    section: Optional[tuple[float, float]] = None, max_bytes: Optional[int] = None) -> Path:
    """`section` : (début, fin) en secondes ; yt-dlp ne lit alors que les morceaux de ce passage. `max_bytes` : fichier
    plus lourd refusé (`max_filesize` de yt-dlp)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    refused: list[str] = []

    def match_filter(info: dict, *, incomplete: bool = False) -> Optional[str]:
        """Durée lue par yt-dlp avant tout octet de vidéo : au-delà de `max_seconds`, rien n'est téléchargé."""
        d = info.get("duration")
        if max_seconds is not None and isinstance(d, (int, float)) and d > max_seconds:
            refused.append(_too_long(d, max_seconds))
            return refused[-1]
        return None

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
        "concurrent_fragment_downloads": 4, "retries": 3, "match_filter": match_filter,
        **(LIMITED_EXTRACTORS if limited else {}),
    }
    if section is not None:
        start, end = section
        opts["download_ranges"] = lambda info, ydl: [{"start_time": start, "end_time": end}]
    if max_bytes is not None:
        opts["max_filesize"] = max_bytes
    with _ydl(opts) as ydl:
        ydl.extract_info(url, download=True)
    if refused:
        raise SourceError(refused[0])
    if dest.exists():
        return dest
    for p in dest.parent.glob(dest.stem + ".*"):   # autre conteneur que mp4 (webm/mkv)
        if p.suffix in (".mp4", ".mkv", ".webm", ".mov") and not p.name.endswith(".part"):
            return p
    raise SourceError("Téléchargement terminé mais fichier introuvable.")


TWITCH_REFUSED = "Twitch refuse le téléchargement de ce stream (réservé aux abonnés ?)."


def download_direct(url: str, dest: Path, progress: Callable[[float, str], None],
                    section: Optional[tuple[float, float]] = None, max_bytes: Optional[int] = None) -> Path:
    """yt-dlp du serveur seulement, jamais le relais du PC : streams Twitch, trop lourds pour passer par le PC.
    `section` : seulement ce passage (début, fin) en secondes. Refus de Twitch : TWITCH_REFUSED, pas le conseil
    écrit pour YouTube."""
    try:
        return _download_local(url, dest, progress, section=section, max_bytes=max_bytes)
    except SourceError as e:
        host = urllib.parse.urlsplit(url).hostname or ""
        if _blocked(e) and (host == "twitch.tv" or host.endswith(".twitch.tv")):
            raise SourceError(TWITCH_REFUSED) from None
        raise


# --------------------------------------------------------------------------- relais par le PC

def pc_config() -> Optional[tuple[str, str]]:
    url = (store.raw_settings().get("pc_url") or "").rstrip("/")
    token = store.secret("pc_token")
    return (url, token) if url and token else None


def _pc(method: str, path: str, *, json_body: Optional[dict] = None, timeout: float = 60):
    import httpx
    cfg = pc_config()
    if not cfg:
        raise SourceError("Relais par le PC non configuré (Réglages de Proto Cut).")
    url, token = cfg
    try:
        r = httpx.request(method, f"{url}{path}", headers={"Authorization": f"Bearer {token}"}, json=json_body, timeout=timeout)
    except httpx.HTTPError as e:
        raise SourceError("PC injoignable : vérifiez qu'il est allumé et que le serveur de voix tourne.") from e
    if r.status_code == 401:
        raise SourceError("Jeton du relais refusé par le PC (Réglages de Proto Cut).")
    if r.status_code == 404 and path == "/relais/ping":
        raise SourceError("Le serveur du PC n'a pas encore le relais : relancez le serveur de voix (mise à jour du dépôt).")
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = None
        raise SourceError(f"PC : {detail or f'erreur {r.status_code}'}")
    return r


def pc_ping() -> dict:
    return _pc("GET", "/relais/ping", timeout=20).json()


def _probe_pc(url: str) -> dict:
    return normalize(_pc("POST", "/relais/fiche", json_body={"url": url}, timeout=120).json(), url)


def _download_pc(url: str, dest: Path, progress: Callable[[float, str], None]) -> Path:
    """Le PC télécharge (sa connexion n'est pas bloquée), puis on rapatrie le fichier."""
    import httpx
    job = _pc("POST", "/relais/telechargements", json_body={"url": url}).json()
    jid = job["id"]
    while True:
        st = _pc("GET", f"/relais/telechargements/{jid}").json()
        if st["etat"] == "fini":
            break
        if st["etat"] == "erreur":
            raise SourceError(f"PC : {st.get('erreur') or 'téléchargement raté'}")
        progress(0.6 * (st.get("progres") or 0), "Téléchargement par le PC" + (" (en attente)" if st["etat"] == "attente" else ""))
        time.sleep(2)
    total = st.get("taille") or 0
    base, token = pc_config()
    dest.parent.mkdir(parents=True, exist_ok=True)
    got = 0
    with httpx.stream("GET", f"{base}/relais/telechargements/{jid}/video", headers={"Authorization": f"Bearer {token}"},
                      timeout=httpx.Timeout(60, read=300)) as r:
        if r.status_code != 200:
            raise SourceError(f"PC : fichier indisponible (erreur {r.status_code}).")
        with open(dest, "wb") as fh:
            for chunk in r.iter_bytes(1024 * 1024):
                fh.write(chunk)
                got += len(chunk)
                if total:
                    progress(0.6 + 0.39 * got / total, f"Rapatriement depuis le PC : {got / 1e6:.0f} / {total / 1e6:.0f} Mo")
    try:
        _pc("DELETE", f"/relais/telechargements/{jid}", timeout=20)
    except SourceError:
        pass
    return dest


def _blocked(e: SourceError) -> bool:
    return str(e) == BLOCKED_HINT


def probe(url: str, limited: bool = False) -> dict:
    """Fiche d'une vidéo, sans la télécharger : depuis le serveur, sinon par le PC quand YouTube refuse le serveur.
    `limited` : lien d'une personne qui n'est pas admin de CM (LIMITED_EXTRACTORS)."""
    if not url.startswith(("http://", "https://")):
        raise SourceError("Collez une adresse qui commence par https://")
    if pc_config() and store.raw_settings().get("pc_always"):
        return _probe_pc(url)
    try:
        return _probe_local(url, limited)
    except SourceError as e:
        if _blocked(e) and pc_config():
            return _probe_pc(url)
        raise


def download(url: str, dest: Path, progress: Callable[[float, str], None], max_seconds: Optional[float] = None,
             limited: bool = False) -> Path:
    """Télécharge la vidéo (1080p au plus, mp4) en `dest` ; progress(0-1, texte). Par le PC si c'est réglé ainsi, ou si
    YouTube refuse le serveur et que le relais est configuré. `max_seconds` : vidéo plus longue refusée avant le
    téléchargement par yt-dlp du serveur ; le relais du PC ne la connaît pas (durée revérifiée sur le fichier).
    `limited` : comme `probe`."""
    if pc_config() and store.raw_settings().get("pc_always"):
        return _download_pc(url, dest, progress)
    try:
        return _download_local(url, dest, progress, max_seconds, limited)
    except SourceError as e:
        if _blocked(e) and pc_config():
            for p in dest.parent.glob(dest.stem + ".*"):   # restes du premier essai
                p.unlink(missing_ok=True)
            progress(0.0, "YouTube refuse le serveur : téléchargement par le PC")
            return _download_pc(url, dest, progress)
        raise
