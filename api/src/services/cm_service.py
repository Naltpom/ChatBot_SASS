"""Gestion des réseaux sociaux (cm.chapote.fr) : règles et outils communs.

- Comptes : lecture uniforme des comptes TikTok, YouTube, Instagram, Threads et Pages Facebook d'un tenant.
- Options d'une cible : validées et normalisées par plateforme (mêmes règles que
  les modules TikTok et YouTube de l'Espace client).
- Vidéos : stockées dans CM_MEDIA_DIR jusqu'à la fin de leurs publications ;
  Instagram les télécharge par un lien signé et temporaire.
- Statistiques : relevé d'un compte (abonnés, vues, j'aime, vidéos récentes).
"""
import asyncio
import hashlib
import hmac
import logging
import os
import re
import shutil
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (
    T_CANCELLED,
    T_PUBLISHED,
    IG_MODE_API,
    IG_MODE_ROUTINE,
    STATS_EXPORT,
    CmAccountStat,
    CmPost,
    CmTarget,
    CmVideo,
    FacebookPage,
    InstagramAccount,
    ThreadsAccount,
)
from src.models.tiktok import TikTokAccount
from src.models.youtube import YouTubeAccount
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services import tiktok_service as tt
from src.services import youtube_service as yt

logger = logging.getLogger(__name__)

PART_SIZE = 8 * 1024 * 1024
DISK_MARGIN = 2 * 1024 * 1024 * 1024
MAX_SCHEDULE_AHEAD = timedelta(days=180)
MEDIA_LINK_TTL = timedelta(hours=2)

MODELS = {"tiktok": TikTokAccount, "youtube": YouTubeAccount, "instagram": InstagramAccount,
          "threads": ThreadsAccount, "facebook": FacebookPage}
ACCOUNT_LABEL = {"tiktok": "Compte TikTok", "youtube": "Chaîne YouTube", "instagram": "Compte Instagram",
                 "threads": "Profil Threads", "facebook": "Page Facebook"}
PLATFORM_NAME = {"tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram", "threads": "Threads",
                 "facebook": "Facebook"}
# Service de chaque plateforme (clear_tokens, ReconnectRequired…).
SERVICES = {"tiktok": tt, "youtube": yt, "instagram": ig, "threads": th, "facebook": fb}


def service(platform: str):
    return SERVICES[platform]


def bad(msg: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(code, msg)


def to_utc_naive(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


# --------------------------------------------------------------------------
# Comptes
# --------------------------------------------------------------------------

def account_name(platform: str, acc) -> Optional[str]:
    if acc is None:
        return None
    if platform == "tiktok":
        return acc.display_name
    if platform == "youtube":
        return acc.title or acc.handle
    if platform == "facebook":
        return acc.name or (f"@{acc.username}" if acc.username else None)
    return f"@{acc.username}" if acc.username else acc.name


def _slugify(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9._-]+", "-", t).strip("-") or "compte"


def account_slug(platform: str, acc) -> str:
    """Nom lisible et stable d'un compte : « instagram:@ghosthands.music », « tiktok:@pseudo »,
    « youtube:@chaine ». À défaut de pseudo connu : le nom, simplifié."""
    if platform in ("instagram", "threads"):
        handle = acc.username or _slugify(acc.name or "")
    elif platform == "facebook":
        handle = acc.username or _slugify(acc.name or "") or acc.page_id
    elif platform == "tiktok":
        handle = acc.username or _slugify(acc.display_name or "")
    else:
        handle = (acc.handle or "").lstrip("@") or _slugify(acc.title or "")
    return f"{platform}:@{handle.lower()}"


def same_slug(slug: str, platform: str, acc) -> bool:
    p, _, h = (slug or "").strip().lower().partition(":")
    return p == platform and h.lstrip("@") == account_slug(platform, acc).split(":@", 1)[1]


def account_avatar(platform: str, acc) -> Optional[str]:
    if platform == "tiktok":
        return acc.avatar_url
    if platform == "youtube":
        return acc.thumbnail_url
    if platform == "facebook":
        return acc.picture_url
    return acc.profile_picture_url


def stats_available(platform: str, acc) -> bool:
    if platform == "tiktok":
        return tt.has_scope(acc, tt.SCOPE_STATS) or tt.has_scope(acc, tt.SCOPE_VIDEO_LIST)
    if platform == "instagram":
        return acc.mode == IG_MODE_ROUTINE or ig.SCOPE_INSIGHTS in (acc.scopes or "").split(",") \
            or ig.SCOPE_BASIC in (acc.scopes or "").split(",")
    if platform == "threads":
        return th.has_scope(acc, th.SCOPE_BASIC)
    if platform == "facebook":
        return fb.has_scope(acc, fb.SCOPE_ENGAGEMENT)
    return True


def can_publish(platform: str, acc) -> bool:
    if acc is None or acc.revoked_at is not None or acc.needs_reconnect:
        return False
    if platform == "tiktok":
        return tt.is_enabled() and ("video.publish" in (acc.scopes or "").split(",")
                                    or "video.upload" in (acc.scopes or "").split(","))
    if platform == "youtube":
        return yt.is_enabled() and yt.can_upload(acc)
    if platform == "threads":
        return th.is_enabled() and th.can_publish(acc)
    if platform == "facebook":
        return fb.is_enabled() and fb.can_publish(acc)
    if acc.mode == IG_MODE_API:
        return ig.is_enabled() and ig.can_publish(acc)
    return True


def account_view(platform: str, acc, stat: Optional[CmAccountStat] = None,
                 previous: Optional[CmAccountStat] = None) -> dict:
    out: dict[str, Any] = {
        "platform": platform,
        "id": acc.id,
        "name": account_name(platform, acc), "slug": account_slug(platform, acc),
        "avatar_url": account_avatar(platform, acc),
        "needs_reconnect": bool(acc.needs_reconnect),
        # connected | update_permissions | expired | disconnected (services/cm_account_data.py).
        "status": account_status(platform, acc),
        "disconnected_at": iso(acc.revoked_at),
        "can_publish": can_publish(platform, acc) and acc.revoked_at is None,
        # Chiffres d'un export TikTok Studio : affichés tant que l'API ne les donne pas.
        "stats_available": stats_available(platform, acc) or (stat is not None and stat.source == STATS_EXPORT),
        "connected_at": iso(acc.created_at),
        "mode": getattr(acc, "mode", "api"),
    }
    if platform == "tiktok":
        out["can_direct"] = "video.publish" in (acc.scopes or "").split(",")
        out["can_draft"] = "video.upload" in (acc.scopes or "").split(",")
    if platform == "youtube":
        out["handle"] = acc.handle
        # Nouvelles permissions (commentaires) une fois YOUTUBE_SCOPE_MODE=force_ssl : une reconnexion suffit.
        out["missing_scopes"] = yt.missing_scopes(acc)
        out["public_domain_only"] = bool(getattr(acc, "public_domain_only", False))
    if platform == "instagram":
        out["username"] = acc.username
        # Nouvelles permissions (commentaires, messages) : une reconnexion suffit à les donner.
        out["missing_scopes"] = ig.missing_scopes(acc)
    if platform == "threads":
        out["username"] = acc.username
        out["missing_scopes"] = th.missing_scopes(acc)
    if platform == "facebook":
        out["username"] = acc.username
        out["page_id"] = acc.page_id
        out["category"] = acc.category
        out["missing_scopes"] = fb.missing_scopes(acc)
    stats = None
    if stat is not None:
        stats = {"followers": stat.followers, "views": stat.views, "likes": stat.likes, "videos": stat.videos,
                 "updated_at": iso(stat.updated_at), "error": stat.error,
                 "source": "export" if stat.source == STATS_EXPORT else "api"}
        if previous is not None:
            stats["delta_followers"] = _delta(stat.followers, previous.followers)
            stats["delta_views"] = _delta(stat.views, previous.views)
    out["stats"] = stats
    return out


def account_status(platform: str, acc) -> str:
    """État affiché d'un compte : déconnecté (jetons supprimés, gardé jusqu'à « Supprimer les données »), expiré
    (autorisation retirée ou périmée chez la plateforme), permissions à mettre à jour, ou connecté."""
    if acc.revoked_at is not None:
        return "disconnected"
    if acc.needs_reconnect:
        return "expired"
    if platform == "instagram" and getattr(acc, "mode", "api") == "api" and ig.missing_scopes(acc):
        return "update_permissions"
    if platform == "youtube" and yt.missing_scopes(acc):
        return "update_permissions"
    if platform in ("threads", "facebook") and SERVICES[platform].missing_scopes(acc):
        return "update_permissions"
    return "connected"


def _delta(a, b):
    return a - b if a is not None and b is not None else None


async def tenant_accounts(db: AsyncSession, tenant) -> list[tuple[str, Any]]:
    """(plateforme, compte) actifs du tenant (non déconnectés)."""
    out = []
    for platform, model in MODELS.items():
        rows = (await db.execute(
            select(model).where(tenant.where(model), model.revoked_at.is_(None)).order_by(model.created_at)
        )).scalars().all()
        allowed = getattr(tenant, "allowed", None)     # membre limité à des groupes de comptes
        out += [(platform, r) for r in rows if allowed is None or (platform, r.id) in allowed]
    return out


async def get_account(db: AsyncSession, tenant, platform: str, account_id: int):
    model = MODELS.get(platform)
    if model is None:
        raise bad("Plateforme inconnue.")
    acc = await db.get(model, account_id)
    allowed = getattr(tenant, "allowed", None)
    if acc is None or acc.revoked_at is not None or not _same_tenant(acc, tenant) \
            or (allowed is not None and (platform, acc.id) not in allowed):
        raise bad(f"{ACCOUNT_LABEL[platform]} introuvable.", status.HTTP_404_NOT_FOUND)
    return acc


def _same_tenant(row, tenant) -> bool:
    if tenant.org_id:
        return row.organization_id == tenant.org_id
    return row.owner_user_id == tenant.owner_user_id


# --------------------------------------------------------------------------
# Options d'une cible
# --------------------------------------------------------------------------

def _utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _bool(v, default=False) -> bool:
    return bool(v) if v is not None else default


IG_USERNAME = re.compile(r"^[A-Za-z0-9._]{1,30}$")
IG_MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9._]{1,30})")
LANG = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$")


def _link(v, label: str) -> Optional[str]:
    v = str(v or "").strip()
    if not v:
        return None
    if len(v) > 2000 or not re.match(r"^https?://[^\s/$.?#][^\s]*$", v):
        raise bad(f"{label} : lien invalide (adresse complète, commençant par https://).")
    return v


def threads_len(text: str) -> int:
    """Longueur comptée par Threads : un emoji compte pour sa longueur en UTF-8."""
    return sum(len(c.encode("utf-8")) if ord(c) > 0xFFFF or 0x2600 <= ord(c) <= 0x27BF else 1 for c in text or "")


def _with_hashtags(text: str, tags) -> str:
    """Ajoute les hashtags (liste, avec ou sans #) absents du texte, à la fin."""
    if not tags:
        return text
    if not isinstance(tags, list):
        raise bad("hashtags : une liste est attendue.")
    have = {w.lower() for w in re.findall(r"#[^\s#]+", text or "")}
    add = []
    for t in tags:
        t = "#" + str(t).strip().lstrip("#").replace(" ", "")
        if len(t) > 1 and t.lower() not in have:
            have.add(t.lower())
            add.append(t)
    return f"{text.rstrip()}\n\n{' '.join(add)}".strip() if add else text


def _cover_ms(v, label: str) -> Optional[int]:
    """Instant de la miniature dans la vidéo, en millisecondes (None : choix de la plateforme)."""
    if v is None or v == "":
        return None
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        raise bad(f"{label} : position de la miniature invalide.")


def normalize_options(platform: str, acc, options: dict, post_title: str, post_caption: str) -> dict:
    """Options validées d'une cible (lève HTTPException 400 en français). Champ propre absent : la
    légende commune du post (`caption`), sinon son titre."""
    o = options or {}
    if platform == "tiktok":
        mode = o.get("mode") or "direct"
        if mode not in ("direct", "draft"):
            raise bad("TikTok : mode de publication inconnu.")
        scopes = (acc.scopes or "").split(",")
        if (mode == "direct" and "video.publish" not in scopes) or (mode == "draft" and "video.upload" not in scopes):
            raise bad(tt.ERROR_MESSAGES["scope_not_authorized"])
        title = o.get("title") if o.get("title") is not None else o.get("caption")
        title = (post_caption or post_title or "") if title is None else str(title)
        title = _with_hashtags(title, o.get("hashtags"))
        # Brouillon : TikTok n'accepte pas de légende, elle est gardée pour être copiée dans l'app.
        out = {"mode": mode, "title": title,
               "privacy_level": o.get("privacy_level") if mode == "direct" else None,
               "allow_comment": _bool(o.get("allow_comment")), "allow_duet": _bool(o.get("allow_duet")),
               "allow_stitch": _bool(o.get("allow_stitch")),
               "brand_organic": mode == "direct" and _bool(o.get("brand_organic")),
               "brand_content": mode == "direct" and _bool(o.get("brand_content")),
               "fallback_draft": mode == "direct" and _bool(o.get("fallback_draft")),
               # Miniature : instant de la vidéo (ms) dont l'image sert de couverture (publication directe seulement).
               "cover_timestamp_ms": _cover_ms(o.get("cover_timestamp_ms"), "TikTok") if mode == "direct" else None,
               # Contenu généré par IA (étiquette TikTok « Généré par IA »), publication directe seulement.
               "is_aigc": mode == "direct" and _bool(o.get("is_aigc"))}
        if mode == "direct":
            if not out["privacy_level"]:
                raise bad("TikTok : choisissez qui peut voir cette vidéo.")
            if out["brand_content"] and out["privacy_level"] == "SELF_ONLY":
                raise bad("TikTok : la visibilité d'un contenu de marque ne peut pas être privée.")
            if _utf16_len(title) > tt.TITLE_MAX:
                raise bad(f"TikTok : légende trop longue ({tt.TITLE_MAX} caractères maximum).")
        return out

    if platform == "youtube":
        title = str(o.get("title") if o.get("title") is not None else post_title).strip()
        if not title or len(title) > yt.TITLE_MAX or "<" in title or ">" in title:
            raise bad(yt.ERROR_MESSAGES["invalidTitle"])
        desc = str(o.get("description") if o.get("description") is not None else (post_caption or ""))
        if len(desc.encode("utf-8")) > yt.DESCRIPTION_MAX_BYTES or "<" in desc or ">" in desc:
            raise bad(yt.ERROR_MESSAGES["invalidDescription"])
        tags = [str(t).strip().lstrip("#") for t in (o.get("tags") or []) if str(t).strip().lstrip("#")]
        tlen = sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)
        if tlen > yt.TAGS_MAX or any("<" in t or ">" in t or "," in t for t in tags):
            raise bad(yt.ERROR_MESSAGES["invalidTags"])
        privacy = o.get("privacy_status") or "public"
        if privacy not in ("public", "unlisted", "private"):
            raise bad("YouTube : visibilité inconnue.")
        if o.get("made_for_kids") is None:
            raise bad("YouTube : indiquez si la vidéo est conçue pour les enfants.")
        cat = str(o.get("category_id") or yt.DEFAULT_CATEGORY)
        if not cat.isdigit() or len(cat) > 3:
            raise bad(yt.ERROR_MESSAGES["invalidCategoryId"])
        lang = o.get("default_language") or None
        if lang is not None and not LANG.match(str(lang)):
            raise bad("YouTube : langue invalide (code comme « fr », « en » ou « pt-BR »).")
        return {"title": title, "description": desc, "tags": tags, "category_id": cat,
                "privacy_status": privacy, "made_for_kids": bool(o.get("made_for_kids")),
                "synthetic_media": _bool(o.get("synthetic_media")),
                "notify_subscribers": _bool(o.get("notify_subscribers"), True),
                "default_language": o.get("default_language") or None}

    if platform == "threads":
        text = str(o.get("text") if o.get("text") is not None else
                   (o.get("caption") if o.get("caption") is not None else (post_caption or post_title or "")))
        text = _with_hashtags(text, o.get("hashtags"))
        if threads_len(text) > th.TEXT_MAX:
            raise bad(f"Threads : texte trop long ({th.TEXT_MAX} caractères maximum, un emoji compte pour plusieurs).")
        reply_control = o.get("reply_control") or "everyone"
        if reply_control not in th.REPLY_CONTROL:
            raise bad("Threads : choix inconnu pour « qui peut répondre ».")
        topic = str(o.get("topic_tag") or "").strip().lstrip("#")
        if topic and (len(topic) > 50 or any(c in topic for c in ".&")):
            raise bad("Threads : sujet invalide (50 caractères au plus, sans point ni « & »).")
        link = _link(o.get("link"), "Threads")
        if len(set(re.findall(r"https?://\S+", text)) | ({link} if link else set())) > th.LINKS_MAX:
            raise bad(f"Threads : {th.LINKS_MAX} liens au plus par publication.")
        alt = str(o.get("alt_text") or "").strip()[:1000] or None
        return {"text": text, "reply_control": reply_control, "topic_tag": topic or None, "link": link, "alt_text": alt,
                "crossreshare_to_ig": _bool(o.get("crossreshare_to_ig"))}

    if platform == "facebook":
        desc = str(o.get("description") if o.get("description") is not None else
                   (o.get("caption") if o.get("caption") is not None else (post_caption or "")))
        desc = _with_hashtags(desc, o.get("hashtags"))
        if len(desc) > fb.DESCRIPTION_MAX:
            raise bad(f"Facebook : description trop longue ({fb.DESCRIPTION_MAX} caractères maximum).")
        fmt = o.get("format") or "auto"
        if fmt not in fb.FORMATS:
            raise bad("Facebook : format inconnu (« reel » ou « video »).")
        title = str(o.get("title") if o.get("title") is not None else (post_title or "")).strip()
        if len(title) > fb.TITLE_MAX:
            raise bad(f"Facebook : titre trop long ({fb.TITLE_MAX} caractères maximum).")
        return {"description": desc, "format": fmt, "title": title or None, "link": _link(o.get("link"), "Facebook")}

    # Instagram (Reel)
    caption = str(o.get("caption") if o.get("caption") is not None else (post_caption or ""))
    caption = _with_hashtags(caption, o.get("hashtags"))
    collab = [str(u).strip().lstrip("@") for u in (o.get("collaborators") or []) if str(u).strip()]
    if len(collab) > 3 or any(not IG_USERNAME.match(u) for u in collab):
        raise bad("Instagram : 3 collaborateurs au plus, nom d'utilisateur Instagram sans espace.")
    if len(caption) > ig.CAPTION_MAX:
        raise bad(f"Instagram : légende trop longue ({ig.CAPTION_MAX} caractères maximum).")
    if caption.count("#") > ig.HASHTAGS_MAX:
        raise bad(f"Instagram : {ig.HASHTAGS_MAX} hashtags au plus.")
    if len(set(m.lower() for m in IG_MENTION.findall(caption))) > ig.MENTIONS_MAX:
        raise bad(f"Instagram : {ig.MENTIONS_MAX} mentions (@compte) au plus dans la légende.")
    thumb = _cover_ms(o.get("thumb_offset_ms"), "Instagram")
    out = {"caption": caption, "share_to_feed": _bool(o.get("share_to_feed"), True), "thumb_offset_ms": thumb,
           "collaborators": collab}
    # Reel d'essai : montré d'abord aux non-abonnés ; « auto » = partagé aux abonnés par Instagram s'il marche,
    # « manual » = partagé depuis l'app Instagram. Connexion officielle seulement (pas la routine).
    trial = o.get("trial")
    if trial not in (None, "", False):
        if trial not in ("auto", "manual"):
            raise bad("Instagram : Reel d'essai « auto » ou « manual ».")
        if getattr(acc, "mode", None) != IG_MODE_API:
            raise bad("Instagram : les Reels d'essai demandent un compte connecté officiellement (pas la routine).")
        out["trial"] = trial
    return out


def check_schedule(when: Optional[datetime]) -> datetime:
    now = utcnow()
    when = to_utc_naive(when) or now
    if when < now - timedelta(minutes=1):
        raise bad("L'heure de publication est déjà passée.")
    if when > now + MAX_SCHEDULE_AHEAD:
        raise bad("La publication ne peut pas être programmée plus de 6 mois à l'avance.")
    return max(when, now)


def check_video_for(platform: str, acc, mime: str, duration: float, size: int) -> Optional[str]:
    """Message d'erreur si la vidéo ne convient pas à la plateforme, sinon None."""
    if platform == "tiktok":
        if mime not in tt.ALLOWED_MIME:
            return "TikTok : format non pris en charge (MP4, MOV ou WebM)."
        if duration > tt.MAX_DURATION_SEC:
            return f"TikTok : vidéo trop longue ({int(duration)} s pour {tt.MAX_DURATION_SEC} s maximum)."
        if size > tt.max_upload_bytes():
            return "TikTok : vidéo trop volumineuse."
    elif platform == "youtube":
        if mime not in yt.ALLOWED_MIME:
            return "YouTube : format non pris en charge (MP4, MOV ou WebM)."
        if duration > yt.MAX_DURATION_SEC:
            return f"YouTube : vidéo trop longue pour un Short ({int(duration)} s pour {yt.MAX_DURATION_SEC} s maximum)."
        if size > yt.max_upload_bytes():
            return "YouTube : vidéo trop volumineuse."
    elif platform == "threads":
        if mime not in th.ALLOWED_MIME:
            return "Threads : format non pris en charge (MP4 ou MOV)."
        if duration > th.MAX_DURATION_SEC:
            return f"Threads : vidéo trop longue ({int(duration)} s pour {th.MAX_DURATION_SEC // 60} min maximum)."
        if size > th.MAX_VIDEO_SIZE:
            return "Threads : vidéo trop volumineuse (1 Go maximum)."
    elif platform == "facebook":
        if mime not in fb.ALLOWED_MIME:
            return "Facebook : format non pris en charge (MP4 ou MOV)."
        if duration > fb.MAX_DURATION_SEC:
            return "Facebook : vidéo trop longue."
        if size > fb.MAX_VIDEO_SIZE:
            return "Facebook : vidéo trop volumineuse (1 Go maximum)."
    else:
        if mime not in ig.ALLOWED_MIME:
            return "Instagram : format non pris en charge (MP4 ou MOV)."
        if duration < ig.MIN_DURATION_SEC or duration > ig.MAX_DURATION_SEC:
            return f"Instagram : un Reel dure de {ig.MIN_DURATION_SEC} s à {ig.MAX_DURATION_SEC // 60} min."
        if size > ig.MAX_VIDEO_SIZE:
            return "Instagram : vidéo trop volumineuse (300 Mo maximum)."
    return None


# --------------------------------------------------------------------------
# Fichiers
# --------------------------------------------------------------------------

def media_dir() -> Path:
    p = Path(settings.CM_MEDIA_DIR)
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def max_upload_bytes() -> int:
    return settings.CM_MAX_UPLOAD_MB * 1024 * 1024


def media_usage() -> int:
    total = 0
    for f in media_dir().iterdir():
        try:
            total += f.stat().st_size
        except OSError:
            pass
    return total


def check_space(size: int) -> None:
    folder = media_dir()
    if media_usage() + size > settings.CM_MEDIA_MAX_GB * 1024 ** 3:
        raise bad("L'espace réservé aux vidéos programmées est plein : attendez que des publications partent "
                  "ou annulez-en.", status.HTTP_507_INSUFFICIENT_STORAGE)
    if shutil.disk_usage(folder).free < size + DISK_MARGIN:
        logger.error("cm : espace disque insuffisant pour une vidéo de %s octets", size)
        raise bad("Envoi impossible pour le moment (capacité temporairement atteinte). Réessayez plus tard.",
                  status.HTTP_503_SERVICE_UNAVAILABLE)


def remove_cover(post: CmPost) -> None:
    if post.cover_path:
        try:
            os.unlink(post.cover_path)
        except OSError:
            pass
        post.cover_path = None


def unlink_quiet(path: Optional[str]) -> None:
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass


def item_paths(post: CmPost) -> list[str]:
    return [str(it["path"]) for it in (post.items or []) if isinstance(it, dict) and it.get("path")]


def remove_media(post: CmPost) -> None:
    remove_cover(post)
    if post.items:
        for path in item_paths(post):
            unlink_quiet(path)
        post.items = [{**it, "path": None} for it in post.items if isinstance(it, dict)]
    if post.media_path:
        try:
            os.unlink(post.media_path)
        except FileNotFoundError:
            pass
        except OSError as e:
            logger.warning("cm : suppression de la vidéo %s impossible (%s)", post.id, e)
        post.media_path = None


def _sign(target_id: int, exp: int, item: Optional[int] = None) -> str:
    msg = (f"cm-media:{target_id}:{exp}" if item is None else f"cm-media:{target_id}:{item}:{exp}").encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:40]


MEDIA_EXT = {"video/quicktime": "mov", "image/jpeg": "jpg", "image/png": "png"}


def media_url(target: CmTarget, mime: Optional[str], item: Optional[int] = None) -> str:
    """Lien public et temporaire du fichier (vidéo, image, ou élément `item` d'un carrousel), que Meta télécharge."""
    exp = int((utcnow() + MEDIA_LINK_TTL).replace(tzinfo=timezone.utc).timestamp())
    ext = MEDIA_EXT.get(mime or "", "mp4")
    base = f"{settings.CM_URL.rstrip('/')}/api/cm/media/{target.id}"
    if item is not None:
        return f"{base}/i{item}/{exp}/{_sign(target.id, exp, item)}.{ext}"
    return f"{base}/{exp}/{_sign(target.id, exp)}.{ext}"


def _sign_cover(target_id: int, exp: int) -> str:
    msg = f"cm-cover:{target_id}:{exp}".encode()
    return hmac.new(settings.JWT_SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()[:40]


def cover_url(target: CmTarget) -> str:
    """Lien public et temporaire de la couverture, que Meta télécharge."""
    exp = int((utcnow() + MEDIA_LINK_TTL).replace(tzinfo=timezone.utc).timestamp())
    return f"{settings.CM_URL.rstrip('/')}/api/cm/cover/{target.id}/{exp}/{_sign_cover(target.id, exp)}.jpg"


def check_cover_link(target_id: int, exp: int, sig: str) -> bool:
    if exp < utcnow().replace(tzinfo=timezone.utc).timestamp():
        return False
    return hmac.compare_digest(sig, _sign_cover(target_id, exp))


COVER_MAX_BYTES = 8 * 1024 * 1024


def _png_to_jpeg(src: str, dest: str) -> None:
    from PIL import Image
    with Image.open(src) as im:
        im.load()
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))     # transparence -> fond blanc
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        im.save(dest, "JPEG", quality=90, optimize=True)


async def ensure_jpeg_cover(db, post: CmPost) -> None:
    """Couverture PNG convertie en JPEG (format exigé par Instagram pour cover_url). Sans effet si la
    couverture est déjà en JPEG ; une image illisible est retirée (Instagram prend alors une image de la vidéo)."""
    path = post.cover_path
    if not path or not os.path.exists(path):
        return
    with open(path, "rb") as f:
        if image_kind(f.read(16)) == "jpeg":
            return
    dest = str(media_dir() / f"{uuid.uuid4().hex}.jpg")
    try:
        await asyncio.to_thread(_png_to_jpeg, path, dest)
        if os.path.getsize(dest) > COVER_MAX_BYTES:
            raise ValueError("couverture trop lourde")
    except Exception as e:      # la couverture ne doit jamais bloquer la publication
        unlink_quiet(dest)
        logger.info("cm : couverture de la publication %s non convertie (%s)", post.id, e)
        remove_cover(post)
        await db.commit()
        return
    os.chmod(dest, 0o600)
    unlink_quiet(path)
    post.cover_path = dest
    await db.commit()


def image_kind(data: bytes) -> Optional[str]:
    """jpeg | png d'après les premiers octets (Instagram n'accepte que le JPEG : PNG converti avant l'envoi)."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    return None


def check_media_link(target_id: int, exp: int, sig: str, item: Optional[int] = None) -> bool:
    if exp < utcnow().replace(tzinfo=timezone.utc).timestamp():
        return False
    return hmac.compare_digest(sig, _sign(target_id, exp, item))


def check_image_for(platform: str, mime: Optional[str], size: int) -> Optional[str]:
    """Message d'erreur si l'image ne convient pas à la plateforme, sinon None."""
    if platform == "threads":
        if mime not in th.IMAGE_MIME:
            return "Threads : image au format JPEG ou PNG seulement."
        if size > th.MAX_IMAGE_SIZE:
            return "Threads : image trop lourde (8 Mo maximum)."
    elif platform == "facebook":
        if mime not in fb.IMAGE_MIME:
            return "Facebook : image au format JPEG ou PNG seulement."
        if size > fb.MAX_IMAGE_SIZE:
            return "Facebook : image trop lourde (10 Mo maximum)."
    else:
        return f"{PLATFORM_NAME.get(platform, platform)} : publication d'images non prise en charge (vidéo seulement)."
    return None


def check_kind(platform: str, kind: str) -> Optional[str]:
    from src.models.cm import KIND_PLATFORMS
    if platform in KIND_PLATFORMS.get(kind, ()):
        return None
    what = {"image": "une image", "text": "un texte seul", "carousel": "un carrousel"}.get(kind, kind)
    return f"{PLATFORM_NAME.get(platform, platform)} : impossible de publier {what} (vidéo seulement)."


# --------------------------------------------------------------------------
# Statistiques
# --------------------------------------------------------------------------

def _parse_time(v) -> Optional[datetime]:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, tz=timezone.utc).replace(tzinfo=None)
    try:
        s = str(v).replace("Z", "+00:00")
        if len(s) >= 5 and s[-5] in "+-" and s[-3] != ":":   # +0000 (Instagram)
            s = s[:-2] + ":" + s[-2:]
        return to_utc_naive(datetime.fromisoformat(s))
    except ValueError:
        return None


def _num(v) -> Optional[int]:
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


async def upsert_video(db: AsyncSession, platform: str, account_id: int, external_id: str, **fields) -> CmVideo:
    row = (await db.execute(select(CmVideo).where(
        CmVideo.platform == platform, CmVideo.account_id == account_id, CmVideo.external_id == external_id)
    )).scalar_one_or_none()
    if row is None:
        row = CmVideo(platform=platform, account_id=account_id, external_id=external_id)
        db.add(row)
    for k, v in fields.items():
        if v is not None:
            setattr(row, k, v)
    if any(k in fields for k in ("views", "likes", "comments", "shares", "saves")):
        row.stats_updated_at = utcnow()
        row.stats_source = None          # chiffres de l'API : ils remplacent ceux d'un export
    if row.target_id is None:
        target = (await db.execute(select(CmTarget.id).where(
            CmTarget.platform == platform, CmTarget.account_id == account_id,
            CmTarget.external_id == external_id).limit(1))).scalar_one_or_none()
        row.target_id = target
    return row


async def save_snapshot(db: AsyncSession, platform: str, account_id: int, *, followers=None, views=None,
                        likes=None, videos=None, error: Optional[str] = None, day: Optional[date] = None) -> CmAccountStat:
    day = day or utcnow().date()
    row = (await db.execute(select(CmAccountStat).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == account_id, CmAccountStat.day == day)
    )).scalar_one_or_none()
    if row is None:
        row = CmAccountStat(platform=platform, account_id=account_id, day=day)
        db.add(row)
    given = {"followers": followers, "views": views, "likes": likes, "videos": videos}
    if error is None:
        if row.source == STATS_EXPORT:
            # Chiffres d'un export TikTok Studio : l'API remplace ceux qu'elle donne, les autres restent.
            for k, v in given.items():
                if v is not None:
                    setattr(row, k, v)
            if all(given[f] is not None for f in EXPORT_FIELDS):
                row.source = None
        else:
            row.followers, row.views, row.likes, row.videos = followers, views, likes, videos
    elif row.followers is None and row.views is None:
        row.followers, row.views, row.likes, row.videos = followers, views, likes, videos
    await _carry_export(db, row)
    row.error = error
    row.updated_at = utcnow()
    return row


EXPORT_FIELDS = ("followers", "views", "likes")
EXPORT_CARRY = timedelta(days=30)   # reprise d'un chiffre importé : depuis un relevé de moins de 30 jours


async def _carry_export(db: AsyncSession, row: CmAccountStat) -> None:
    """Chiffre que l'API ne donne pas (statistiques TikTok pas encore autorisées, relevé en échec) : on reprend le
    dernier chiffre importé d'un export TikTok Studio, s'il y en a un. Le relevé reste marqué « export » tant qu'il
    garde un chiffre de l'export ; dès que l'API donne les trois, il redevient un relevé de l'API."""
    missing = [f for f in EXPORT_FIELDS if getattr(row, f) is None]
    if missing:
        last = (await db.execute(select(CmAccountStat).where(
            CmAccountStat.platform == row.platform, CmAccountStat.account_id == row.account_id,
            CmAccountStat.day < row.day, CmAccountStat.day >= row.day - EXPORT_CARRY,
            CmAccountStat.source == STATS_EXPORT)
            .order_by(CmAccountStat.day.desc()).limit(1))).scalar_one_or_none()
        if last is not None:
            for f in missing:
                if getattr(last, f) is not None:
                    setattr(row, f, getattr(last, f))
                    row.source = STATS_EXPORT


async def backfill_history(db: AsyncSession, platform: str, account_id: int, days: list[dict]) -> int:
    """Jours d'avant le premier relevé de Chapote, reconstitués à rebours depuis ce premier relevé avec les chiffres
    jour par jour de la plateforme (`views` = vues du jour, `followers_gained` = nouveaux abonnés du jour).
    Abonnés(J) = abonnés(1er relevé) − nouveaux abonnés après J ; vues cumulées(J) = vues(1er relevé) − vues après J.
    Un jour déjà relevé n'est jamais modifié. Renvoie le nombre de jours ajoutés."""
    first = (await db.execute(select(CmAccountStat).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == account_id,
        or_(CmAccountStat.followers.is_not(None), CmAccountStat.views.is_not(None)))
        .order_by(CmAccountStat.day).limit(1))).scalar_one_or_none()
    if first is None:
        return 0
    by_day: dict[date, dict] = {}
    for d in days:
        try:
            day = date.fromisoformat(str(d.get("day")))
        except ValueError:
            continue
        by_day[day] = d
    followers, views, added = first.followers, first.views, 0
    day = first.day
    existing = {r for r in (await db.execute(select(CmAccountStat.day).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == account_id))).scalars()}
    # On recule jour par jour : enlever les chiffres du jour J donne le total à la fin du jour J-1.
    while day in by_day:
        d = by_day[day]
        if followers is not None and d.get("followers_gained") is not None:
            followers = max(0, followers - int(d["followers_gained"]))
        if views is not None and d.get("views") is not None:
            views = max(0, views - int(d["views"]))
        day = day - timedelta(days=1)
        if day not in existing:
            db.add(CmAccountStat(platform=platform, account_id=account_id, day=day, followers=followers, views=views))
            added += 1
    await db.commit()
    return added


def _sum(values) -> Optional[int]:
    vals = [v for v in values if v is not None]
    return sum(vals) if vals else None


async def sync_account(db: AsyncSession, platform: str, acc, full: bool = False) -> CmAccountStat:
    """Relève les chiffres d'un compte et ses vidéos récentes. Ne lève pas :
    l'échec est noté sur le relevé du jour. `full` (bouton Actualiser) : Instagram relit les vues de
    TOUS les Reels d'un coup (sinon par tournées de INSIGHTS_PER_SYNC)."""
    try:
        if platform == "youtube":
            return await _sync_youtube(db, acc)
        if platform == "tiktok":
            return await _sync_tiktok(db, acc)
        if platform == "threads":
            return await _sync_threads(db, acc, full)
        if platform == "facebook":
            return await _sync_facebook(db, acc, full)
        return await _sync_instagram(db, acc, full)
    except (tt.ReconnectRequired, yt.ReconnectRequired, ig.ReconnectRequired, th.ReconnectRequired,
            fb.ReconnectRequired):
        error = "Compte à reconnecter."
        dead = False
    except (tt.TikTokError, yt.YouTubeError, ig.InstagramError, th.ThreadsError, fb.FacebookError) as e:
        logger.info("cm : relevé %s du compte %s en échec (%s)", platform, acc.id, e.code)
        error = e.describe()
        # Jeton refusé par Meta (mot de passe changé, session invalidée…) : à reconnecter, et jeton
        # effacé (inutilisable ; confidentialité, section 7), comme au rafraîchissement planifié.
        dead = platform in ("instagram", "threads", "facebook") and e.code == "invalid_token"
    except httpx.HTTPError as e:
        logger.info("cm : relevé %s du compte %s en échec (réseau : %s)", platform, acc.id, type(e).__name__)
        error = "La plateforme ne répond pas pour le moment : réessayez dans quelques minutes."
        dead = False
    # Le rollback expire `acc` (et `needs_reconnect` a pu être enregistré entre-temps) : on le relit
    # tout de suite, sinon l'appelant qui le lit ensuite (account_view) échouerait hors greenlet (500).
    account_id = acc.id
    await db.rollback()
    row = await save_snapshot(db, platform, account_id, error=error)
    await db.commit()
    await db.refresh(acc)
    if dead:
        SERVICES[platform].clear_tokens(acc)
        acc.needs_reconnect = True
        row.error = "Compte à reconnecter."
        await db.commit()
    return row


async def _sync_youtube(db: AsyncSession, acc: YouTubeAccount) -> CmAccountStat:
    token = await yt.valid_access_token(db, acc)
    ch = await yt.channel_stats(token)
    acc.title = ch.get("title") or acc.title
    acc.handle = ch.get("handle") or acc.handle
    acc.thumbnail_url = ch.get("thumbnail_url") or acc.thumbnail_url
    videos = await yt.recent_videos(token, ch["uploads_playlist"])
    for v in videos:
        if v.get("id"):
            await upsert_video(db, "youtube", acc.id, v["id"], title=v["title"], url=v["url"],
                               thumbnail_url=v["thumbnail_url"], published_at=_parse_time(v["published_at"]),
                               duration_sec=v["duration_sec"], views=v["views"], likes=v["likes"],
                               comments=v["comments"])
    row = await save_snapshot(db, "youtube", acc.id, followers=ch["subscribers"], views=ch["views"],
                              likes=_sum(v["likes"] for v in videos), videos=ch["videos"])
    await db.commit()
    return row


async def _sync_tiktok(db: AsyncSession, acc: TikTokAccount) -> CmAccountStat:
    # Nom et photo relus à chaque relevé (le lien de la photo TikTok expire, et le compte a pu changer).
    token = await tt.valid_access_token(db, acc)
    info = await tt.user_info(token)
    acc.display_name = info.get("display_name") or acc.display_name
    acc.avatar_url = info.get("avatar_url") or acc.avatar_url
    if not stats_available("tiktok", acc):
        row = await save_snapshot(db, "tiktok", acc.id, error=(
            "Statistiques TikTok pas encore autorisées : elles arriveront quand TikTok aura validé "
            "l'accès aux chiffres et que le compte aura été reconnecté."))
        await db.commit()
        return row
    followers = likes = count = views = None
    if tt.has_scope(acc, tt.SCOPE_STATS):
        u = await tt.user_stats(token)
        followers, likes, count = _num(u.get("follower_count")), _num(u.get("likes_count")), _num(u.get("video_count"))
    if tt.has_scope(acc, tt.SCOPE_VIDEO_LIST):
        videos = await tt.list_videos(token)
        for v in videos:
            if v.get("id"):
                await upsert_video(db, "tiktok", acc.id, str(v["id"]),
                                   title=v.get("title") or v.get("video_description"), url=v.get("share_url"),
                                   thumbnail_url=v.get("cover_image_url"),
                                   published_at=_parse_time(v.get("create_time")),
                                   duration_sec=v.get("duration"), views=_num(v.get("view_count")),
                                   likes=_num(v.get("like_count")), comments=_num(v.get("comment_count")),
                                   shares=_num(v.get("share_count")))
        views = _sum(_num(v.get("view_count")) for v in videos)
    row = await save_snapshot(db, "tiktok", acc.id, followers=followers, views=views, likes=likes, videos=count)
    await db.commit()
    return row


INSIGHTS_PER_SYNC = 60


IG_MEDIA_MAX = 500   # publications Instagram lues par relevé (au-delà, la liste n'est pas complète)


async def _sync_instagram(db: AsyncSession, acc: InstagramAccount, full: bool = False) -> CmAccountStat:
    if acc.mode != IG_MODE_API:     # chiffres envoyés par la routine
        row = (await db.execute(select(CmAccountStat).where(
            CmAccountStat.platform == "instagram", CmAccountStat.account_id == acc.id)
            .order_by(CmAccountStat.day.desc()).limit(1))).scalar_one_or_none()
        return row or await save_snapshot(db, "instagram", acc.id, error="En attente des chiffres de la routine.")
    token = await ig.valid_token(db, acc)
    prof = await ig.profile(token)
    if prof.get("id") and not acc.ig_app_user_id:     # comptes connectés avant le stockage de l'ID des rappels Meta
        acc.ig_app_user_id = str(prof["id"])
    media = await ig.all_media(token, acc.ig_user_id, max_items=IG_MEDIA_MAX)
    # Liste complète (moins que la limite lue) : les Reels supprimés sur Instagram sortent du calendrier et des stats.
    if len(media) < IG_MEDIA_MAX:
        live = [str(m["id"]) for m in media if m.get("id")]
        await db.execute(delete(CmVideo).where(CmVideo.platform == "instagram", CmVideo.account_id == acc.id,
                                               CmVideo.external_id.not_in(live)))
        # Publications de Chapote supprimées depuis Instagram : retirées du calendrier (historique gardé).
        await db.execute(update(CmTarget).where(
            CmTarget.platform == "instagram", CmTarget.account_id == acc.id, CmTarget.status == T_PUBLISHED,
            CmTarget.external_id.is_not(None), CmTarget.external_id.not_in(live))
            .values(status=T_CANCELLED, notice="Supprimée sur Instagram."))
    # Vues (insights) : une requête par Reel, donc par tournées. D'abord ceux qui n'ont encore aucun
    # chiffre, puis les 15 plus récents, puis ceux dont le relevé est le plus ancien.
    reels = [m for m in media if m.get("media_type") == "VIDEO" or m.get("media_product_type") == "REELS"]
    known = {v.external_id: v for v in (await db.execute(select(CmVideo).where(
        CmVideo.platform == "instagram", CmVideo.account_id == acc.id))).scalars()}
    never = [m["id"] for m in reels if not known.get(str(m["id"])) or known[str(m["id"])].views is None]
    newest = [m["id"] for m in reels[:15]]
    stale = sorted((m["id"] for m in reels), key=lambda i: (known[str(i)].stats_updated_at or datetime.min) if str(i) in known else datetime.min)
    pick: list = []
    for i in never + newest + stale:
        if i not in pick:
            pick.append(i)
    pick = set(pick if full else pick[:INSIGHTS_PER_SYNC])
    views_total = []
    for m in reels:
        insights = {}
        if m["id"] in pick:
            try:
                insights = await ig.media_insights(token, m["id"])
            except ig.InstagramError as e:
                if e.code == "invalid_token":
                    raise
        v = _num(insights.get("views"))
        views_total.append(v if v is not None else (known[str(m["id"])].views if str(m["id"]) in known else None))
        await upsert_video(db, "instagram", acc.id, str(m["id"]), title=m.get("caption"), url=m.get("permalink"),
                           thumbnail_url=m.get("thumbnail_url"), published_at=_parse_time(m.get("timestamp")),
                           views=v, likes=_num(m.get("like_count")), comments=_num(m.get("comments_count")),
                           shares=_num(insights.get("shares")), saves=_num(insights.get("saved")))
    acc.username = prof.get("username") or acc.username
    acc.name = prof.get("name") or acc.name
    acc.profile_picture_url = prof.get("profile_picture_url") or acc.profile_picture_url
    row = await save_snapshot(db, "instagram", acc.id, followers=_num(prof.get("followers_count")),
                              views=_sum(views_total), likes=_sum(_num(m.get("like_count")) for m in media),
                              videos=_num(prof.get("media_count")))
    await db.commit()
    if not acc.history_done:
        try:
            await _instagram_history(db, acc, token, media)
        except ig.InstagramError as e:
            logger.info("cm : historique Instagram %s non récupéré (%s)", acc.id, e.code)
    return row


def _insight_pick(media: list[dict], known: dict, full: bool) -> set:
    """Publications dont on relit les chiffres détaillés (une requête chacune) : d'abord celles sans chiffre,
    puis les 15 plus récentes, puis les plus anciennement relevées ; INSIGHTS_PER_SYNC par relevé (sauf `full`)."""
    never = [m["id"] for m in media if not known.get(str(m["id"])) or known[str(m["id"])].views is None]
    newest = [m["id"] for m in media[:15]]
    stale = sorted((m["id"] for m in media),
                   key=lambda i: (known[str(i)].stats_updated_at or datetime.min) if str(i) in known else datetime.min)
    pick: list = []
    for i in never + newest + stale:
        if i not in pick:
            pick.append(i)
    return set(pick if full else pick[:INSIGHTS_PER_SYNC])


async def _known_videos(db: AsyncSession, platform: str, acc_id: int) -> dict:
    return {v.external_id: v for v in (await db.execute(select(CmVideo).where(
        CmVideo.platform == platform, CmVideo.account_id == acc_id))).scalars()}


async def _sync_threads(db: AsyncSession, acc: ThreadsAccount, full: bool = False) -> CmAccountStat:
    token = await th.valid_token(db, acc)
    prof = await th.profile(token)
    acc.username = prof.get("username") or acc.username
    acc.name = prof.get("name") or acc.name
    acc.profile_picture_url = prof.get("threads_profile_picture_url") or acc.profile_picture_url
    media = [m for m in await th.recent_media(token, acc.threads_user_id, limit=100)
             if m.get("id") and m.get("media_type") != "REPOST_FACADE"]
    known = await _known_videos(db, "threads", acc.id)
    pick = _insight_pick(media, known, full) if th.has_scope(acc, th.SCOPE_INSIGHTS) else set()
    views_total, likes_total = [], []
    for m in media:
        ins: dict = {}
        if m["id"] in pick:
            try:
                ins = await th.media_insights(token, m["id"])
            except th.ThreadsError as e:
                if e.code == "invalid_token":
                    raise
        old = known.get(str(m["id"]))
        v, lk = _num(ins.get("views")), _num(ins.get("likes"))
        views_total.append(v if v is not None else (old.views if old else None))
        likes_total.append(lk if lk is not None else (old.likes if old else None))
        await upsert_video(db, "threads", acc.id, str(m["id"]), title=m.get("text"), url=m.get("permalink"),
                           thumbnail_url=m.get("thumbnail_url"), published_at=_parse_time(m.get("timestamp")),
                           views=v, likes=lk, comments=_num(ins.get("replies")),
                           shares=_sum([_num(ins.get("reposts")), _num(ins.get("quotes")), _num(ins.get("shares"))])
                           if ins else None)
    followers = None
    if th.has_scope(acc, th.SCOPE_INSIGHTS):
        try:
            followers = await th.followers(token, acc.threads_user_id)
        except th.ThreadsError as e:
            if e.code == "invalid_token":
                raise
    row = await save_snapshot(db, "threads", acc.id, followers=followers, views=_sum(views_total),
                              likes=_sum(likes_total), videos=len(media))
    await db.commit()
    return row


async def _sync_facebook(db: AsyncSession, acc: FacebookPage, full: bool = False) -> CmAccountStat:
    token = await fb.valid_token(db, acc)
    info = await fb.page_info(token, acc.page_id)
    acc.name = info.get("name") or acc.name
    acc.username = info.get("username") or acc.username
    acc.picture_url = fb.page_picture(info) or acc.picture_url
    videos = await fb.recent_videos(token, acc.page_id, limit=50)
    known = await _known_videos(db, "facebook", acc.id)
    pick = _insight_pick(videos, known, full) if fb.has_scope(acc, fb.SCOPE_INSIGHTS) else set()
    views_total = []
    for v in videos:
        views = None
        if v["id"] in pick:
            views = await fb.video_views(token, v["id"], bool(v.get("_reel")))
        old = known.get(str(v["id"]))
        views_total.append(views if views is not None else (old.views if old else None))
        await upsert_video(db, "facebook", acc.id, str(v["id"]), title=v.get("description") or v.get("title"),
                           url=fb.permalink(v.get("permalink_url")), thumbnail_url=v.get("picture"),
                           published_at=_parse_time(v.get("created_time")), duration_sec=v.get("length"),
                           views=views, likes=fb.summary_count(v, "reactions"), comments=fb.summary_count(v, "comments"))
    row = await save_snapshot(db, "facebook", acc.id,
                              followers=_num(info.get("followers_count")) if info.get("followers_count") is not None
                              else _num(info.get("fan_count")),
                              views=_sum(views_total), likes=_sum(fb.summary_count(v, "reactions") for v in videos),
                              videos=len(videos))
    await db.commit()
    return row


HISTORY_CHUNK_DAYS = 60       # jours d'historique récupérés par relevé (une requête par jour)
HISTORY_MAX_DAYS = 365


async def _instagram_history(db: AsyncSession, acc: InstagramAccount, token: str, media: list[dict]) -> None:
    """Remonte l'historique du compte avant le 1er relevé de Chapote, 60 jours par relevé, jusqu'à la création du
    compte (1re publication) ou un an : les courbes de la page Stats couvrent alors les périodes choisies."""
    earliest = (await db.execute(select(CmAccountStat).where(
        CmAccountStat.platform == "instagram", CmAccountStat.account_id == acc.id,
        or_(CmAccountStat.followers.is_not(None), CmAccountStat.views.is_not(None)))
        .order_by(CmAccountStat.day).limit(1))).scalar_one_or_none()
    if earliest is None:
        return
    starts = [_parse_time(m.get("timestamp")) for m in media]
    born = min((d.date() for d in starts if d), default=None)
    floor = utcnow().date() - timedelta(days=HISTORY_MAX_DAYS)
    if born:
        floor = max(floor, born - timedelta(days=1))
    if earliest.day <= floor:
        acc.history_done = True
        await db.commit()
        return
    first = max(floor + timedelta(days=1), earliest.day - timedelta(days=HISTORY_CHUNK_DAYS))
    days = [d for d in await ig.daily_history(token, acc.ig_user_id, first, earliest.day)
            if d.get("views") is not None or d.get("followers_gained") is not None]   # jour sans chiffre : on s'arrête
    added = await backfill_history(db, "instagram", acc.id, days)
    if added == 0 or first <= floor + timedelta(days=1):
        acc.history_done = True
    await db.commit()


async def ingest_routine_stats(db: AsyncSession, acc: InstagramAccount, payload: dict) -> CmAccountStat:
    """Chiffres envoyés par la routine pour un compte Instagram."""
    videos = payload.get("videos") or []
    for v in videos:
        ext = str(v.get("external_id") or v.get("url") or "").strip()[:255]
        if not ext:
            continue
        await upsert_video(db, "instagram", acc.id, ext, title=v.get("caption"), url=v.get("url"),
                           thumbnail_url=v.get("thumbnail_url"), published_at=_parse_time(v.get("published_at")),
                           duration_sec=v.get("duration_sec"), views=_num(v.get("views")),
                           likes=_num(v.get("likes")), comments=_num(v.get("comments")),
                           shares=_num(v.get("shares")), saves=_num(v.get("saves")))
    await db.flush()
    views = _num(payload.get("views"))
    if views is None:
        views = _sum(_num(v.get("views")) for v in videos)
    likes = _num(payload.get("likes"))
    if likes is None:
        likes = _sum(_num(v.get("likes")) for v in videos)
    row = await save_snapshot(db, "instagram", acc.id, followers=_num(payload.get("followers")), views=views,
                              likes=likes, videos=_num(payload.get("media_count")))
    await db.commit()
    return row
