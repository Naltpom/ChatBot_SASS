"""Adaptateur YouTube (Shorts) : ce qui distingue YouTube des autres plateformes de Chapote CM.

Code repris tel quel (mêmes appels, mêmes messages, même ordre des contrôles et des effets) depuis :
- cm_service : branches youtube de account_name, account_slug (ancienne branche « sinon »), account_avatar,
  stats_available (« sinon » : True), can_publish, account_view, account_status, normalize_options,
  check_video_for ; `_sync_youtube` ; `LANG` ;
- cm_jobs : `_dispatch_youtube`, branche youtube de `follow_target` ;
- cm_inbox : branches youtube de `capabilities`, `_is_own`, `_yt_item`, `_sync_video` (ancien défaut),
  `_token` (ancien défaut), `sync_account` (filtre par nombre de commentaires), `act`, `unhide` ;
- routeurs et autres services : `revoke_remote` (routers/youtube.disconnect_account, cm_provisional._revoke_accounts),
  `_embed` (routers/cm), `rights_refused` (services/cm_posts._plan_targets / routers/cm.update_post), `own_ids` et
  `discussion_limits` (cm_discussion), `assistant_draft_options` (cm_assistant_drafts._clean_options),
  `manual_link_re` / `video_id_from_url` (routers/cm_manual).

Client appelé par attribut de module (`yt.comment_threads(...)`, monkeypatch des tests : yt._transport,
yt.comment_threads, yt.comment_counts, yt.reply_comment, yt.hold_comment). `youtube_jobs.launch`,
`cm_jobs.MAX_ACTIVE_POSTS` et `src.routers.youtube.post_limiter` sont relus au moment de l'appel. cm_service,
cm_jobs, cm_inbox et les routeurs sont importés dans les fonctions (cycles d'import). Aucun jeton n'est journalisé.
"""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from src.core.config import settings
from src.core.time import utcnow
from src.models import youtube as yt_models
from src.models.cm import T_PUBLISHED, T_PUBLISHING
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import crypto
from src.services import youtube_jobs
from src.services import youtube_playlists
from src.services import youtube_service as yt
from src.services.platforms import options as opt
from src.services.platforms.base import Fail, Later, PlatformAdapter, _bool, _slugify, active_count, bad

# Langue par défaut d'une vidéo (ancien cm_service.LANG, ré-exporté là-bas).
LANG = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
# Saisie manuelle d'un lien publié (ancien routers/cm_manual.LINKS["youtube"] et YT_ID).
MANUAL_LINK_RE = re.compile(r"^https://(?:(?:www\.|m\.)?youtube\.com/(?:shorts/|watch\?v=|live/)|youtu\.be/)[\w-]{6,}\S*$")
YT_ID = re.compile(r"(?:shorts/|watch\?v=|live/|youtu\.be/)([\w-]{6,})")
DATE_FROZEN = "La vidéo est déjà sortie : sa date ne peut plus changer."
NOTIFY_FROZEN = "YouTube : “Prévenir les abonnés” ne se change plus après l'envoi."
RECONNECT_TO_EDIT = "YouTube : reconnectez la chaîne pour modifier une vidéo publiée."
NOT_SENT_BY_CM = "Cette publication est déjà partie : elle ne peut plus être modifiée."
BAD_RECORDING_DATE = "YouTube : date d'enregistrement invalide (AAAA-MM-JJ)."
BAD_PUBLISH_AT = "YouTube : date de sortie invalide."
BAD_PLAYLIST = "YouTube : playlist invalide (son id ou son titre)."
PLAYLIST_TITLE_TOO_LONG = "YouTube : titre de playlist trop long (150 caractères au plus)."
TOO_MANY_PLAYLISTS = "YouTube : 5 playlists au plus."
FIRST_COMMENT_TOO_LONG = "YouTube : premier commentaire trop long (10 000 caractères au plus)."
FIRST_COMMENT_FROZEN = "YouTube : le premier commentaire part à la sortie de la vidéo, il ne se change plus ensuite."
PLAYLIST_ID = re.compile(r"^[\w-]{2,64}$")
# Catégories que YouTube laisse choisir pour une vidéo (videoCategories assignables), libellés de YouTube Studio.
CATEGORIES = (
    ("1", "Film et animation", "Film & Animation"), ("2", "Auto et véhicules", "Autos & Vehicles"),
    ("10", "Musique", "Music"), ("15", "Animaux", "Pets & Animals"), ("17", "Sports", "Sports"),
    ("19", "Voyages et événements", "Travel & Events"), ("20", "Jeux vidéo", "Gaming"),
    ("22", "Personnes et blogs", "People & Blogs"), ("23", "Humour", "Comedy"),
    ("24", "Divertissement", "Entertainment"), ("25", "Actualités et politique", "News & Politics"),
    ("26", "Vie pratique et style", "Howto & Style"), ("27", "Éducation", "Education"),
    ("28", "Science et technologie", "Science & Technology"),
    ("29", "Associations et militantisme", "Nonprofits & Activism"),
)


def _recording_date(value: Any) -> Optional[str]:
    """Date d'enregistrement AAAA-MM-JJ (une date et heure ISO est ramenée à son jour) ; vide : aucune."""
    if not value:
        return None
    text, day = str(value), str(value)[:10]
    if len(day) != 10 or text[10:11] not in ("", "T", " "):
        raise bad(BAD_RECORDING_DATE)
    try:
        date.fromisoformat(day)
    except ValueError:
        raise bad(BAD_RECORDING_DATE) from None
    return day


def _publish_at(value: Any, privacy: str) -> Optional[str]:
    """Choix « Planifiée » du composeur (publique à sa date), gardé et ramené en UTC. cm ne le lit pas : la vidéo
    sort à l'heure de la cible. Sans objet pour une vidéo qui n'est pas publique."""
    if not value:
        return None
    try:
        when = datetime.fromisoformat(str(value))
    except ValueError:
        raise bad(BAD_PUBLISH_AT) from None
    if privacy != "public":
        return None
    if when.tzinfo is not None:
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    return when.isoformat(timespec="seconds") + "Z"


def _playlists(value: Any) -> list[dict]:
    """Playlists de la vidéo : [{id}] ou [{title}], sans doublon, `yt.PLAYLISTS_MAX` au plus."""
    if not value:
        return []
    if not isinstance(value, list):
        raise bad(BAD_PLAYLIST)
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for ref in value:
        if not isinstance(ref, dict):
            raise bad(BAD_PLAYLIST)
        playlist_id, title = str(ref.get("id") or "").strip(), str(ref.get("title") or "").strip()
        if playlist_id:
            if not PLAYLIST_ID.match(playlist_id):
                raise bad(BAD_PLAYLIST)
            item, key = {"id": playlist_id}, ("id", playlist_id)
        elif title:
            if len(title) > yt.PLAYLIST_TITLE_MAX:
                raise bad(PLAYLIST_TITLE_TOO_LONG)
            item, key = {"title": title}, ("title", title.casefold())
        else:
            raise bad(BAD_PLAYLIST)
        if key not in seen:
            seen.add(key)
            out.append(item)
    if len(out) > yt.PLAYLISTS_MAX:
        raise bad(TOO_MANY_PLAYLISTS)
    return out


def _first_comment(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if len(text) > yt.FIRST_COMMENT_MAX:
        raise bad(FIRST_COMMENT_TOO_LONG)
    return text or None


def _yt_item(c: dict) -> dict:
    """Commentaire de l'API YouTube -> élément de cm_inbox.upsert (ancien cm_inbox._yt_item)."""
    sn = c.get("snippet") or {}
    return {"id": c.get("id"), "text": sn.get("textDisplay") or sn.get("textOriginal"),
            "username": sn.get("authorDisplayName"), "user_id": (sn.get("authorChannelId") or {}).get("value"),
            "like_count": sn.get("likeCount"), "timestamp": sn.get("publishedAt")}


_SELF: Any = object()     # sync_video_comments : `as_platform` absent -> self.name


class Adapter(PlatformAdapter):
    name = "youtube"
    label = "YouTube"
    account_label = "Chaîne YouTube"
    access_label = "Cette chaîne YouTube"
    ext_key = "channel_id"
    name_cols = ("title", "handle", "channel_id")
    model = YouTubeAccount
    service = yt
    kinds = ("video",)
    reusable_options = ("privacy_status", "made_for_kids", "category_id", "default_language",
                        "notify_subscribers", "default_audio_language", "license", "embeddable",
                        "public_stats_viewable")
    error_name = "YouTubeError"

    oauth_state_scope = "youtube_oauth"
    connect_explicit_only = True
    purges_data_on_disconnect = True
    stats_metrics = ("followers", "views", "likes", "comments")
    has_rights_policy = True          # rights_refused redéfini (chaîne « domaine public seulement »)
    inbox_rank = 1
    inbox_sync_every = timedelta(minutes=5)
    oauth_unavailable_message = "Le module YouTube n'est pas disponible pour le moment."
    oauth_too_many_message = "Trop de tentatives de connexion YouTube. Réessayez dans une heure."
    oauth_bad_state_message = ("Lien de connexion YouTube invalide ou expiré : relancez « Se connecter avec Google » "
                               "depuis l'Espace client.")
    oauth_incomplete_message = "Réponse Google incomplète : réessayez."
    manual_link_example = "https://youtube.com/shorts/…"
    editable_online = True

    # ---- Affichage ---------------------------------------------------------------------------------------
    def account_name(self, acc) -> Optional[str]:
        return acc.title or acc.handle

    def slug_handle(self, acc) -> str:
        return (acc.handle or "").lstrip("@") or _slugify(acc.title or "")

    def avatar(self, acc) -> Optional[str]:
        return acc.thumbnail_url

    def embed_url(self, video) -> Optional[str]:
        return f"https://www.youtube-nocookie.com/embed/{video.external_id}?rel=0"

    # ---- État du compte ----------------------------------------------------------------------------------
    def stats_available(self, acc) -> bool:
        return True

    def can_publish(self, acc) -> bool:
        return yt.is_enabled() and yt.can_upload(acc)

    def missing_scopes(self, acc) -> list[str]:
        return yt.missing_scopes(acc)

    def view_extras(self, acc) -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["handle"] = acc.handle
        # Nouvelles permissions (commentaires) une fois YOUTUBE_SCOPE_MODE=force_ssl : une reconnexion suffit.
        out["missing_scopes"] = yt.missing_scopes(acc)
        out["public_domain_only"] = bool(getattr(acc, "public_domain_only", False))
        out["long_uploads"] = getattr(acc, "long_uploads", None)
        return out

    # ---- Publication -------------------------------------------------------------------------------------
    def normalize_options(self, acc, options: dict, post_title: str, post_caption: str) -> dict:
        o = options or {}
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
        for key in ("default_language", "default_audio_language"):
            if o.get(key) and not LANG.match(str(o[key])):
                raise bad("YouTube : langue invalide (code comme « fr », « en » ou « pt-BR »).")
        license_ = o.get("license") or yt.DEFAULT_LICENSE
        if license_ not in yt.LICENSES:
            raise bad("YouTube : licence inconnue.")
        out = {"title": title, "description": desc, "tags": tags, "category_id": cat,
               "privacy_status": privacy, "made_for_kids": bool(o.get("made_for_kids")),
               "synthetic_media": _bool(o.get("synthetic_media")),
               "notify_subscribers": _bool(o.get("notify_subscribers"), True),
               "default_language": o.get("default_language") or None,
               "default_audio_language": o.get("default_audio_language") or None, "license": license_,
               "embeddable": _bool(o.get("embeddable"), True),
               "public_stats_viewable": _bool(o.get("public_stats_viewable"), True),
               "recording_date": _recording_date(o.get("recording_date")),
               "paid_product_placement": _bool(o.get("paid_product_placement")),
               "playlists": _playlists(o.get("playlists")), "first_comment": _first_comment(o.get("first_comment"))}
        publish_at = _publish_at(o.get("publish_at"), privacy)
        if publish_at:
            out["publish_at"] = publish_at
        if isinstance(o.get(yt.UPLOAD_OPTION), dict):      # avancement d'un envoi anticipé, tenu par cm
            out[yt.UPLOAD_OPTION] = o[yt.UPLOAD_OPTION]
        return out

    def options_schema(self, kind: str) -> dict:
        return opt.assemble(kind, self.kinds, {
            "title": opt.text("Titre YouTube", "YouTube title", yt.TITLE_MAX),
            "description": opt.text("Description YouTube", "YouTube description", yt.DESCRIPTION_MAX_BYTES),
            "tags": opt.texts("Mots-clés", "Tags", yt.TAGS_MAX),
            "privacy_status": opt.choice("Visibilité", "Visibility", (
                ("public", "Publique", "Public"), ("unlisted", "Non répertoriée", "Unlisted"),
                ("private", "Privée", "Private")), "public"),
            "made_for_kids": opt.flag("Conçue pour les enfants", "Made for kids"),
            "category_id": opt.choice("Catégorie", "Category", CATEGORIES, yt.DEFAULT_CATEGORY),
            "default_language": opt.text("Langue de la vidéo", "Video language"),
            "default_audio_language": opt.text("Langue de l'audio", "Audio language"),
            "license": opt.choice("Licence", "License", (
                ("youtube", "Licence YouTube standard", "Standard YouTube License"),
                ("creativeCommon", "Creative Commons – Attribution", "Creative Commons – Attribution")),
                yt.DEFAULT_LICENSE),
            "embeddable": opt.flag("Autoriser l'intégration", "Allow embedding", True),
            "public_stats_viewable": opt.flag("Statistiques publiques", "Public statistics", True),
            "recording_date": opt.text("Date d'enregistrement (AAAA-MM-JJ)", "Recording date (YYYY-MM-DD)"),
            "paid_product_placement": opt.flag("Placement de produit payant", "Paid product placement", False),
            "synthetic_media": opt.flag("Contenu modifié ou synthétique réaliste",
                                        "Altered or realistic synthetic content", False),
            "notify_subscribers": opt.flag("Prévenir les abonnés", "Notify followers", True),
            "playlists": {**opt.texts("Playlists (5 au plus)", "Playlists (5 max)"), "items": {
                "type": "object", "properties": {
                    "id": opt.text("Id de la playlist", "Playlist ID"),
                    "title": opt.text("Titre de la playlist (créée si absente)",
                                      "Playlist title (created if missing)", yt.PLAYLIST_TITLE_MAX)}}},
            "first_comment": opt.text("Premier commentaire (posté à la sortie)", "First comment (posted at release)",
                                      yt.FIRST_COMMENT_MAX),
        }, required=("made_for_kids",))

    def check_video(self, acc, mime: str, duration: float, size: int) -> Optional[str]:
        """Au-delà de yt.MAX_DURATION_SEC, la vidéo part en vidéo longue. Chaîne sans relevé (`long_uploads` null)
        ou compte absent : la limite des chaînes non vérifiées ne s'applique pas, YouTube tranchera à l'envoi."""
        if mime not in yt.ALLOWED_MIME:
            return "YouTube : format non pris en charge (MP4, MOV ou WebM)."
        if duration > yt.LONG_MAX_DURATION_SEC:
            return (f"YouTube : vidéo trop longue ({int(duration)} s pour "
                    f"{yt.LONG_MAX_DURATION_SEC // 3600} h maximum).")
        if duration > yt.UNVERIFIED_MAX_SEC and getattr(acc, "long_uploads", None) in yt.LONG_UPLOADS_LIMITED:
            return "YouTube : chaîne non vérifiée, 15 min au plus."
        if size > yt.max_upload_bytes():
            return "YouTube : vidéo trop volumineuse."
        return None

    def online_edit_refused(self, acc, t, changes: dict) -> Optional[str]:
        """« Prévenir les abonnés » est un paramètre de videos.insert seulement ; `publishAt` ne se pose que sur une
        vidéo jamais publiée ; le premier commentaire part à la sortie ; videos.update, playlistItems.insert et
        commentThreads.insert exigent youtube.force-ssl. Une vidéo publiée sans cm (lien saisi à la main) n'est pas
        modifiable."""
        notify = changes.get("notify_subscribers")
        sent = t.youtube_post_id is not None or t.status == T_PUBLISHED
        if sent and notify is not None and notify != _bool((t.options or {}).get("notify_subscribers"), True):
            raise bad(NOTIFY_FROZEN)
        if (changes.get("playlists") or changes.get("first_comment")) and not yt.has_scope(acc, yt.SCOPE_FORCE_SSL):
            return youtube_playlists.RECONNECT
        if t.status != T_PUBLISHED:
            return None
        if "scheduled_at" in changes or changes.get("publish_at"):
            return DATE_FROZEN
        if "first_comment" in changes:
            return FIRST_COMMENT_FROZEN
        if t.youtube_post_id is None:
            return NOT_SENT_BY_CM
        if not yt.has_scope(acc, yt.SCOPE_FORCE_SSL):
            return RECONNECT_TO_EDIT
        return None

    def rights_refused(self, acc, rights: Optional[str]) -> bool:
        """Chaîne « domaine public seulement » visée par une œuvre protégée ou de droits inconnus."""
        return bool(getattr(acc, "public_domain_only", False) and rights != "public_domain")

    async def create_upload(self, db, t, post, publish_at=None) -> YouTubePost:
        """Contrôles de l'envoi, copie de la vidéo et publication du module YouTube rattachée à la cible, sans commit
        ni lancement. `is_enabled` est contrôlé AVANT le compte. `publish_at` : sortie programmée chez YouTube, la
        vidéo reste privée jusque-là."""
        from src.routers import youtube as youtube_router
        from src.services import cm_jobs
        if not yt.is_enabled():
            raise Fail("disabled", "Le module YouTube n'est pas disponible pour le moment.")
        acc = await db.get(YouTubeAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            raise Fail("account_removed", "Cette chaîne YouTube a été déconnectée.")
        if acc.needs_reconnect:
            raise Fail("reconnect_required", yt.ERROR_MESSAGES["invalid_grant"])
        tenant = cm_jobs._tenant_of_post(post)
        if await active_count(db, YouTubePost, yt_models.POST_ACTIVE, tenant) >= cm_jobs.MAX_ACTIVE_POSTS:
            raise Later()
        if not await youtube_router.post_limiter.check(tenant.key):
            raise Fail("daily_limit", f"Limite de {settings.YOUTUBE_DAILY_POSTS} vidéos YouTube par 24 h atteinte pour vos comptes : réessayez plus tard.")
        path = await cm_jobs._copy_media(post, youtube_jobs.tmp_dir())
        yp = YouTubePost(
            organization_id=post.organization_id, owner_user_id=post.owner_user_id,
            youtube_account_id=acc.id, user_id=post.user_id, publish_at=publish_at,
            **yt.upload_fields(t.options or {}, post.title),
            file_name=post.file_name, mime_type=post.mime_type, video_size=post.video_size,
            received_bytes=post.video_size, duration_sec=post.duration_sec, tmp_path=path,
            status=yt_models.POST_QUEUED,
        )
        db.add(yp)
        await db.flush()
        t.youtube_post_id = yp.id
        return yp

    async def dispatch(self, db, t, post) -> None:
        """Crée la publication du module YouTube et la lance (envoi repris par morceaux par youtube_jobs). Vidéo
        envoyée avant l'heure et pas en échec : rien n'est renvoyé ; sortie avancée (« Publier maintenant ») ou
        visibilité non publique, elle sort tout de suite, sinon le suivi attend que YouTube la rende publique."""
        from src.services import youtube_ahead
        sent = await db.get(YouTubePost, t.youtube_post_id) if t.youtube_post_id else None
        if sent is not None and sent.status != yt_models.POST_FAILED:
            t.status = T_PUBLISHING
            await db.commit()
            await youtube_ahead.follow_release(db, t, post, sent, utcnow())
            await db.commit()
            return
        yp = await self.create_upload(db, t, post)
        youtube_ahead.forget(t)
        t.status = T_PUBLISHING
        await db.commit()
        youtube_jobs.launch(yp.id)

    async def upload_ahead(self, db, now) -> None:
        """Réglages de Studio des vidéos envoyées à l'avance (youtube_sync.push_studio : avant youtube_ahead, qui
        reporte une langue de la vidéo changée sur la langue de l'audio), envoi à l'avance des vidéos longues
        (youtube_ahead), puis relecture de YouTube Studio, changements faits dans cm après la sortie et sous-titres
        (youtube_sync)."""
        from src.services import youtube_ahead, youtube_sync
        await youtube_sync.push_studio(db)
        await youtube_ahead.upload_ahead(db, now, self)
        await youtube_sync.sync(db, now)

    async def follow(self, db, t, post, now) -> None:
        """Suivi de la publication du module YouTube (follow_target commite après) : miniature d'une vidéo longue
        dès son id connu (youtube_ahead.thumbnail) ; vidéo envoyée avant l'heure : youtube_ahead.follow_release."""
        from src.services import cm_jobs, youtube_ahead
        if t.youtube_post_id:
            yp = await db.get(YouTubePost, t.youtube_post_id)
            if yp is not None:
                await youtube_ahead.thumbnail(db, t, post, yp)
            if yp is None:
                cm_jobs.fail_target(t, "lost", "Publication YouTube introuvable.")
            elif yp.publish_at is not None:
                await youtube_ahead.follow_release(db, t, post, yp, now)
            elif yp.status == yt_models.POST_PUBLISHED:
                t.external_id = yp.video_id
                t.url = yt.video_url(yp.video_id, yp.duration_sec) if yp.video_id else None
                if yp.fail_reason == "locked_private":
                    t.notice = yp.error_message
                await cm_jobs._record_published(db, t, post)
            elif yp.status == yt_models.POST_FAILED:
                cm_jobs.fail_target(t, yp.fail_reason or "failed", yp.error_message or "Vidéo refusée par YouTube.")
        else:
            cm_jobs.fail_target(t, "lost", "Publication YouTube introuvable.")

    # ---- Statistiques ------------------------------------------------------------------------------------
    async def sync_stats(self, db, acc, full: bool = False):
        """Relevé de la chaîne et de ses vidéos récentes (`full` sans effet : tout est relu à chaque relevé)."""
        from src.services import cm_service as cm
        token = await yt.valid_access_token(db, acc)
        ch = await yt.channel_stats(token)
        acc.title = ch.get("title") or acc.title
        acc.handle = ch.get("handle") or acc.handle
        acc.thumbnail_url = ch.get("thumbnail_url") or acc.thumbnail_url
        acc.long_uploads = ch.get("long_uploads")
        videos = await yt.recent_videos(token, ch["uploads_playlist"])
        for v in videos:
            if v.get("id"):
                await cm.upsert_video(db, "youtube", acc.id, v["id"], title=v["title"], url=v["url"],
                                      thumbnail_url=v["thumbnail_url"], published_at=cm._parse_time(v["published_at"]),
                                      duration_sec=v["duration_sec"], views=v["views"], likes=v["likes"],
                                      comments=v["comments"])
        row = await cm.save_snapshot(db, "youtube", acc.id, followers=ch["subscribers"], views=ch["views"],
                                     likes=cm._sum(v["likes"] for v in videos), videos=ch["videos"])
        await db.commit()
        return row

    # ---- Jetons ------------------------------------------------------------------------------------------
    async def valid_token(self, db, acc) -> str:
        return await yt.valid_access_token(db, acc)

    async def revoke_remote(self, db, acc) -> bool:
        """Révoquer le refresh token retire toute l'autorisation chez Google. Les erreurs (yt.YouTubeError,
        clé de chiffrement…) remontent à l'appelant : avertissement (routers/youtube) ou silence (cm_provisional)."""
        if yt.is_enabled() and acc.refresh_token_enc:
            await yt.revoke(crypto.decrypt_secret(acc.refresh_token_enc))
            return True
        return False

    # ---- Boîte de réception ------------------------------------------------------------------------------
    def inbox_capabilities(self, acc) -> dict[str, Any]:
        from src.services.cm_inbox import PENDING
        # Lire comme répondre demande youtube.force-ssl (en attente de validation Google).
        ok = bool(settings.YOUTUBE_COMMENTS_ENABLED) and yt.has_scope(acc, yt.SCOPE_FORCE_SSL)
        upgrade = not ok and bool(yt.missing_scopes(acc))      # permission validée : il suffit de reconnecter
        return {"read": ok, "reply": ok, "hide": ok, "private_reply": False, "messages": False, "reconnect": upgrade,
                "source": "api", "notice": None if ok else PENDING["reconnect_yt" if upgrade else "read_yt"]}

    def is_own_comment(self, acc, row) -> bool:
        return bool(row.author_id) and row.author_id == (getattr(acc, "channel_id", None) or "")

    def inbox_pending_code(self, kind: Optional[str]) -> str:
        return "reply_yt"

    async def sync_video_comments(self, db, acc, video, token: str, as_platform: Any = _SELF,
                                  deep: bool = False) -> int:
        """Commentaires (et réponses) d'UNE vidéo (ancien défaut de cm_inbox._sync_video). Pas de commit.
        `as_platform` : nom sous lequel les lignes sont écrites, tel quel (plateforme inconnue de cm_inbox, ancienne
        branche « sinon » qui écrivait sous le nom reçu) ; par défaut « youtube ». Première page et 5 réponses par fil
        au plus ; `deep` : toutes les pages, et toutes les réponses (comments.list parentId) d'un fil qui en a plus,
        puis le nombre de commentaires du relevé retenu (cm_inbox._seen_count : la vidéo n'est pas relue de nouveau
        au passage suivant des vidéos récentes si ce nombre n'a pas changé)."""
        from src.services import cm_inbox
        v = video
        platform = self.name if as_platform is _SELF else as_platform
        n = 0
        threads = await (yt.comment_threads(token, v.external_id, max_items=yt.THREADS_MAX) if deep
                         else yt.comment_threads(token, v.external_id))
        for thread in threads:
            top = (thread.get("snippet") or {}).get("topLevelComment") or {}
            if await cm_inbox.upsert(db, acc, platform, _yt_item(top), media_id=v.external_id, title=v.title,
                                     url=v.url):
                n += 1
            replies = (thread.get("replies") or {}).get("comments") or []
            try:
                total = int((thread.get("snippet") or {}).get("totalReplyCount") or 0)
            except (TypeError, ValueError):
                total = 0
            if deep and top.get("id") and total and total > len(replies):    # 5 réponses incluses au plus
                tid = str(top["id"])
                replies = await cm_inbox.all_replies(platform, yt.comment_replies(token, tid), replies, tid)
            for r in replies:                                                  # réponses du fil
                if await cm_inbox.upsert(db, acc, platform, _yt_item(r), media_id=v.external_id, title=v.title,
                                         url=v.url, parent=top.get("id")):
                    n += 1
        if deep and platform == self.name and v.comments is not None:
            await cm_inbox._seen_count(f"{acc.id}:{v.external_id}", int(v.comments))
        return n

    async def sync_inbox_videos(self, db, acc, videos: list, token: str, force: bool = False) -> int:
        """YouTube n'a pas de webhook de commentaires : sans `force`, seules les vidéos dont le nombre de
        commentaires a changé sont relues (1 unité de quota pour toutes ; mémoire cm_inbox._seen_count)."""
        from src.services import cm_inbox
        n = 0
        counts = await yt.comment_counts(token, [v.external_id for v in videos])
        for v in videos:
            key = f"{acc.id}:{v.external_id}"
            count = counts.get(v.external_id)
            if not force and count is not None and await cm_inbox._seen_count(key) == count:
                continue                                   # rien de nouveau sur cette vidéo
            n += await self.sync_video_comments(db, acc, v, token)
            if count is not None:
                await cm_inbox._seen_count(key, count)
        return n

    async def reply_comment(self, db, acc, c, text: str) -> None:
        token = await yt.valid_access_token(db, acc)
        await yt.reply_comment(token, c.parent_external_id or c.external_id, text or "")

    async def hide_comment(self, db, acc, c, hidden: bool) -> None:
        """Masquer (cm_inbox.act) : `yt.hold_comment(token, id)` ; réafficher (cm_inbox.unhide) : `hidden=False`."""
        if hidden:
            token = await yt.valid_access_token(db, acc)
            await yt.hold_comment(token, c.external_id)
        else:
            await yt.hold_comment(await yt.valid_access_token(db, acc), c.external_id, hidden=False)

    # ---- Divers (assistant, parcours, saisie manuelle) ----------------------------------------------------
    def discussion_limits(self, upload_max: int) -> Optional[dict]:
        return {"max_bytes": min(yt.max_upload_bytes(), upload_max), "max_duration_sec": yt.MAX_DURATION_SEC,
                "min_duration_sec": 0}

    def own_ids(self, acc) -> tuple[set, set]:
        if acc is None:
            return set(), set()
        return {str(acc.channel_id)}, {(acc.title or "").lower()} - {""}

    def assistant_draft_options(self, o: dict, kids: Optional[bool], ai: Optional[bool]) -> dict:
        out = {"privacy_status": o.get("privacy_status") or "public", "category_id": str(o.get("category_id") or "10")}
        for k in ("title", "description", "tags"):
            if k in o:
                out[k] = o[k]
        if kids is not None:
            out["made_for_kids"] = bool(kids)
        if ai is not None:
            out["synthetic_media"] = bool(ai)
        return out

    def manual_link_re(self) -> Optional[re.Pattern]:
        return MANUAL_LINK_RE

    def video_id_from_url(self, url: str) -> Optional[str]:
        if not url:
            return None
        m = YT_ID.search(url)
        return m.group(1) if m else None
