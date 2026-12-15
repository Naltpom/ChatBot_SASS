"""Taille maximale d'un fichier publié par cm : limite de chaque réseau, la plus petite pour plusieurs comptes, sous
le plafond du mode d'envoi, et refus 413 qui nomme le réseau."""
from typing import Optional

from src.models.cm import POST_KIND_STORY, POST_KIND_VIDEO
from src.services import cm_media_direct
from src.services import cm_service as cm
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import linkedin_service as li
from src.services import platforms
from src.services import threads_service as th
from src.services import tiktok_service as tt
from src.services.platforms import youtube_options as yt_options

UPLOAD_API = "api"
UPLOAD_DIRECT = "direct"


def network_max_bytes(platform: str, kind: str = POST_KIND_VIDEO) -> Optional[int]:
    """Taille maximale d'une vidéo ou d'une story publiée sur `platform`, ou None si le réseau n'en fixe pas."""
    if kind == POST_KIND_STORY:
        return {"instagram": ig.STORY_MAX_VIDEO_SIZE, "facebook": fb.MAX_VIDEO_SIZE}.get(platform)
    if kind != POST_KIND_VIDEO:
        return None
    return {"youtube": yt_options.video_max_bytes(), "tiktok": tt.MAX_VIDEO_SIZE, "instagram": ig.MAX_VIDEO_SIZE,
            "threads": th.MAX_VIDEO_SIZE, "facebook": fb.MAX_VIDEO_SIZE, "linkedin": li.MAX_VIDEO_SIZE}.get(platform)


def upload_max_bytes(platform_names, kind: str = POST_KIND_VIDEO,
                     upload: str = UPLOAD_API) -> tuple[int, Optional[str]]:
    """(limite, réseau qui la fixe) : la plus petite des réseaux, sous le plafond du mode d'envoi (par l'API,
    assemblé sur le disque : CM_MAX_UPLOAD_MB) ; à égalité, le réseau est nommé."""
    if kind not in (POST_KIND_VIDEO, POST_KIND_STORY):
        return cm.max_upload_bytes(), None
    best = cm_media_direct.direct_max_bytes() if upload == UPLOAD_DIRECT else cm.max_upload_bytes()
    network = None
    for name in dict.fromkeys(platform_names):
        own = network_max_bytes(name, kind)
        limit, who = (cm.max_upload_bytes(), None) if own is None else (own, name)
        if limit < best or (limit == best and network is None and who is not None):
            best, network = limit, who
    return best, network


def readable_size(size: int) -> str:
    """Même écriture que readableSize du référentiel partagé : unité de 1024, une décimale au plus."""
    for unit, factor in (("Go", 1024 ** 3), ("Mo", 1024 ** 2), ("Ko", 1024)):
        if size >= factor:
            n = round(size / factor, 1)
            return f"{n:g} {unit}".replace(".", ",")
    return f"{size} o"


def too_large_message(limit: int, network: Optional[str]) -> str:
    """Refus 413 d'une vidéo au-delà de `upload_max_bytes` : nomme le réseau et sa limite s'il la fixe."""
    if network is None:
        return f"Vidéo trop volumineuse ({limit // (1024 * 1024)} Mo maximum)."
    return f"Vidéo trop volumineuse pour {platforms.get(network).label} ({readable_size(limit)} maximum)."
