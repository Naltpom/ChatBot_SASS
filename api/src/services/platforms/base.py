"""Interface commune des plateformes branchées sur Chapote CM (TikTok, YouTube, Instagram, Threads, Pages Facebook,
Podcast).

Chaque plateforme fournit UN adaptateur (sous-classe de `PlatformAdapter`, un module par plateforme dans ce paquet).
Le code générique (cm_service, cm_jobs, cm_inbox, routeurs…) ne teste plus `platform == "…"` : il demande à
l'adaptateur (`platforms.get(name)`) ce qui diffère d'une plateforme à l'autre.

Règles (voir aussi le document de conception de la Phase 1) :

- Les clients HTTP (`tiktok_service`, `youtube_service`, `instagram_service`, `threads_service`,
  `facebook_service`, `meta_graph`) restent tels quels. Un adaptateur les importe en ALIAS DE MODULE
  (`from src.services import instagram_service as ig`) et les appelle par attribut (`ig.profile(...)`), jamais
  `from ...instagram_service import profile` : les tests remplacent ces attributs (monkeypatch) et doivent
  continuer d'agir.
- Ce paquet n'importe PAS cm_service, cm_jobs, cm_inbox, cm_access, cm_account_data ni les routeurs au niveau
  module (cycles d'import) : import paresseux dans la fonction qui en a besoin. Les valeurs que les tests
  remplacent (`cm_jobs.MAX_ACTIVE_POSTS`, `tiktok_jobs.launch`, `youtube_router.post_limiter`…) sont relues
  par attribut de module au moment de l'appel.
- Messages : français, octet pour octet identiques à l'existant (les traductions anglaises sont indexées par
  le texte français).
- Jetons : jamais dans un log (seulement `e.code`, `e.log_ref()`, `type(e).__name__`).

Ce module contient aussi les utilitaires génériques partagés par les adaptateurs (déplacés depuis cm_service et
cm_jobs, qui les ré-exportent sous leur ancien nom) : `bad`, `_bool`, `_utf16_len`, `_slugify`, `_link`,
`_with_hashtags`, `_cover_ms`, `active_count`, et les exceptions d'envoi `Fail` / `Retry` / `Later` (+ `meta_fail`).
cm_jobs DOIT lier `_Fail = base.Fail`, `_Retry = base.Retry`, `_Later = base.Later`, `_meta_fail = base.meta_fail`
(mêmes objets) : sinon dispatch_target n'attrape pas les exceptions levées par les adaptateurs.
"""
from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from types import ModuleType
from typing import Any, ClassVar, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select

from src.core.time import utcnow

# --------------------------------------------------------------------------
# Utilitaires génériques (ré-exportés par cm_service sous les mêmes noms)
# --------------------------------------------------------------------------


def bad(msg: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(code, msg)


def _utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _bool(v, default=False) -> bool:
    return bool(v) if v is not None else default


def _slugify(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9._-]+", "-", t).strip("-") or "compte"


def _link(v, label: str) -> Optional[str]:
    v = str(v or "").strip()
    if not v:
        return None
    if len(v) > 2000 or not re.match(r"^https?://[^\s/$.?#][^\s]*$", v):
        raise bad(f"{label} : lien invalide (adresse complète, commençant par https://).")
    return v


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


def _cap_hashtags(text: str, maxi: int) -> str:
    """Garde les `maxi` premiers hashtags du texte (TikTok : 5 au plus, il refuse au-delà) ; retire les suivants et les
    lignes qu'ils laissent vides."""
    seen = [0]

    def keep(m):
        seen[0] += 1
        return m.group(0) if seen[0] <= maxi else ""
    out = re.sub(r"#[^\s#]+", keep, text or "")
    if seen[0] <= maxi:
        return text
    lines = []
    for new, old in zip(out.splitlines(), (text or "").splitlines()):
        new = re.sub(r"[ \t]{2,}", " ", new).rstrip()
        if new.strip() or not old.strip():
            lines.append(new)
    return "\n".join(lines).strip()


def _cover_ms(v, label: str) -> Optional[int]:
    """Instant de la miniature dans la vidéo, en millisecondes (None : choix de la plateforme)."""
    if v is None or v == "":
        return None
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        raise bad(f"{label} : position de la miniature invalide.")


async def active_count(db, model, statuses, tenant) -> int:
    """Publications du module de la plateforme (TikTokPost, YouTubePost…) encore en cours pour le tenant (limite
    cm_jobs.MAX_ACTIVE_POSTS). Même requête que l'ancien cm_jobs._active_count(db, model, tenant), sans le choix
    des statuts par `model is TikTokPost` : chaque adaptateur passe les siens (tk_models / yt_models.POST_ACTIVE)."""
    return (await db.execute(
        select(func.count()).select_from(model).where(tenant.where(model), model.status.in_(statuses))
    )).scalar() or 0


# --------------------------------------------------------------------------
# Exceptions d'envoi (ré-exportées par cm_jobs : _Fail, _Retry, _Later, _meta_fail)
# --------------------------------------------------------------------------


# `withdraw_for_replace` : la publication est déjà sortie, elle ne peut plus être remplacée.
RELEASED = "released"


class Fail(Exception):
    """Échec définitif de l'envoi d'une cible (cm_jobs.dispatch_target la passe en échec)."""

    def __init__(self, code: str, message: str, reconnect_ig: Optional[int] = None,
                 reconnect: Optional[tuple] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        # Compte (plateforme, id) à marquer « à reconnecter » APRÈS le rollback (sinon le marquage est perdu).
        self.reconnect = reconnect or (("instagram", reconnect_ig) if reconnect_ig else None)


class Retry(Exception):
    """Erreur passagère de la plateforme : la cible est remise à plus tard (backoff)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class Later(Exception):
    """Cible remise à plus tard (limite d'envois simultanés atteinte)."""


def meta_fail(platform: str, acc_id: int, e) -> Exception:
    """Erreur Threads / Facebook à l'envoi : à reconnecter, à réessayer plus tard, ou échec."""
    if e.code == "invalid_token":
        return Fail(e.code, e.describe(), reconnect=(platform, acc_id))
    if e.transient:
        return Retry(e.code, e.describe())
    return Fail(e.code, e.describe())


# --------------------------------------------------------------------------
# Interface
# --------------------------------------------------------------------------

# Natures de publication connues (= models.cm.POST_KINDS, répété ici pour ne pas importer les modèles).
KNOWN_KINDS = ("video", "image", "text", "carousel", "story", "audio", "poll", "long_text", "thread", "document")

INBOX_SYNC_EVERY = timedelta(minutes=15)   # = cm_inbox.SYNC_EVERY
# Fenêtres de réponse de Meta (Instagram, Facebook) : messages privés (= cm_inbox.DM_WINDOW) et réponse privée à
# un commentaire (= cm_inbox.PRIVATE_REPLY_DAYS), répétées ici pour ne pas importer cm_inbox.
META_DM_WINDOW = timedelta(hours=24)
META_PRIVATE_REPLY_WINDOW = timedelta(days=7)


class PlatformAdapter(ABC):
    """Ce qu'une plateforme doit fournir à Chapote CM.

    Méthodes abstraites : obligatoires pour toute plateforme. Méthodes concrètes : comportement par défaut
    documenté (capacité absente : messages privés, réponse privée, rappels Meta…), à redéfinir si la plateforme
    a la capacité. Un adaptateur est sans état : une instance unique par plateforme, dans le registre
    (`platforms.ALL`).
    """

    # ---- Identité (attributs de classe, tous obligatoires) ----------------------------------------------
    name: ClassVar[str] = ""                 # "tiktok" : valeur stockée en base (CmTarget.platform…) et dans les URL
    label: ClassVar[str] = ""                # « TikTok » (cm_service.PLATFORM_NAME, cm_push/cm_assistant PLATFORM_LABEL,
                                             # cm_meta.NAME, cm_account_requests.LABEL)
    account_label: ClassVar[str] = ""        # « Compte TikTok » (cm_service.ACCOUNT_LABEL : « … introuvable. »)
    access_label: ClassVar[str] = ""         # « Ce compte TikTok » (cm_access.LABEL : « … est déjà connecté… »)
    ext_key: ClassVar[str] = ""              # colonne de l'identifiant externe (cm_access.EXT_KEY) : "open_id"…
    name_cols: ClassVar[tuple[str, ...]] = ()  # colonnes cherchées par la recherche RGPD (routers/cm_admin.NAME_COLS)
    model: ClassVar[type] = None             # classe SQLAlchemy du compte (cm_service.MODELS)
    service: ClassVar[ModuleType] = None     # module client (cm_service.SERVICES) : alias de module, appelé par attribut
    kinds: ClassVar[tuple[str, ...]] = ("video",)  # natures acceptées (models.cm.KIND_PLATFORMS), parmi KNOWN_KINDS
    # Carrousel (kind « carousel ») : nombre d'éléments au plus (None : pas de carrousel), et vidéos acceptées parmi
    # les éléments (False : photos seulement).
    carousel_max: ClassVar[Optional[int]] = None
    carousel_videos: ClassVar[bool] = True
    error_name: ClassVar[str] = ""           # nom de l'exception de base du client : "TikTokError", "InstagramError"…

    # ---- Drapeaux et textes (valeurs par défaut = cas le plus courant) ------------------------------------
    health_key: ClassVar[Optional[str]] = None      # clé de GET /health et /config (None : `name`) ; Instagram : "instagram_api"
    # "tiktok_oauth", "instagram_oauth"… (scope du state signé) ; vide : connexion sans OAuth (podcast : formulaire).
    oauth_state_scope: ClassVar[str] = ""
    connect_explicit_only: ClassVar[bool] = False   # cm_access.connect_group(explicit_only=True) : TikTok, YouTube
    pulls_media: ClassVar[bool] = False             # télécharge la vidéo par lien signé (routers/cm.PULL_PLATFORMS)
    serves_cover: ClassVar[bool] = False            # route /cover (Instagram seulement)
    supports_full_sync: ClassVar[bool] = False      # bouton Actualiser : relevé complet (Instagram)
    clears_token_on_invalid: ClassVar[bool] = False  # sync_account : invalid_token -> jetons effacés (3 Meta)
    # Chiffres, vidéos et commentaires d'un compte déconnecté effacés au ménage horaire (YouTube : 7 jours au plus
    # après la révocation, règles des API) ; sinon gardés jusqu'à « Supprimer les données ».
    purges_data_on_disconnect: ClassVar[bool] = False
    # routers/cm.METRICS : chiffres réellement relevés par vidéo. Chaque adaptateur DOIT le déclarer (GET /stats
    # en a besoin pour chaque compte du périmètre ; test_cm_platform_fixes le vérifie).
    stats_metrics: ClassVar[Optional[tuple[str, ...]]] = None
    thumbnail_option: ClassVar[Optional[str]] = None  # option « instant de la miniature » (routers/cm._chosen_ms)
    meta_user_attr: ClassVar[Optional[str]] = None    # colonne de l'id utilisateur Meta des rappels (Threads, Facebook)
    deletion_subject: ClassVar[Optional[str]] = None  # page de statut de suppression Meta (« profil Threads »…)
    # Boîte de réception : rang dans cm_inbox.INBOX_MODELS (None : pas de boîte, TikTok). L'ordre de cm_inbox
    # (instagram, youtube, threads, facebook) diffère de celui du registre : il est porté par ce rang.
    inbox_rank: ClassVar[Optional[int]] = None
    inbox_sync_every: ClassVar[timedelta] = INBOX_SYNC_EVERY   # cm_inbox.SYNC_EVERY_BY
    inbox_reconnect_conflict: ClassVar[bool] = False  # cm_inbox.act : ReconnectRequired -> 409 (Threads, Facebook)
    inbox_routine_fallback: ClassVar[bool] = False    # cm_inbox.act : permission manquante -> routine (Instagram)
    supports_private_reply: ClassVar[bool] = False    # réponse privée à un commentaire (Instagram, Facebook)
    # Longueur au plus d'une réponse à un commentaire, mesurée par `reply_len` (None : pas de limite propre, seule
    # cm_inbox_actions.MAX_TEXT s'applique ; Threads : 500).
    reply_max: ClassVar[Optional[int]] = None
    supports_dm: ClassVar[bool] = False               # messages privés (Instagram, Facebook)
    dm_read_receipts: ClassVar[bool] = False          # « vu » des messages (Instagram)
    dm_pending_code: ClassVar[Optional[str]] = None   # code PENDING si la permission messages manque
    supports_keywords: ClassVar[bool] = False         # réponses par mot-clé (Instagram)
    # La plateforme prévient de chaque message privé reçu (webhook) : sans cela, pas de mot-clé dans les messages,
    # cm ne les relit pas.
    pushes_dm: ClassVar[bool] = False
    # Délai, après le commentaire, pendant lequel la plateforme accepte une réponse privée (None : pas de réponse
    # privée).
    private_reply_window: ClassVar[Optional[timedelta]] = None
    # Délai, après le dernier message de la personne, pendant lequel la plateforme accepte une réponse (None : pas de
    # réponse aux messages privés).
    dm_reply_window: ClassVar[Optional[timedelta]] = None
    # Envois par mot-clé au plus par tour du planificateur pour cette plateforme (None : seul le budget commun du tour
    # s'applique).
    keyword_sends_per_tick: ClassVar[Optional[int]] = None
    supports_dm_by_id: ClassVar[bool] = False         # message privé par id de la personne (Instagram)
    supports_media_comment: ClassVar[bool] = False    # commentaire du compte sous sa publication (Instagram)
    # Identification secondaire d'un compte (Instagram : pseudo pour la routine, id de l'app Instagram) :
    # cm_access.taken_elsewhere (username sans ext_id) et cm_account_data.disconnected_elsewhere (app_id, username).
    match_by_username: ClassVar[bool] = False
    app_user_attr: ClassVar[Optional[str]] = None     # Instagram : "ig_app_user_id"
    # Textes OAuth et déconnexion (routeurs ; helper partagé cm_oauth). Gardés mot pour mot.
    oauth_unavailable_message: ClassVar[Optional[str]] = None
    oauth_too_many_message: ClassVar[Optional[str]] = None
    oauth_bad_state_message: ClassVar[Optional[str]] = None
    oauth_incomplete_message: ClassVar[Optional[str]] = None
    # Rappels Meta, signature invalide (cm_oauth.signed_user) : 403 pour toutes les plateformes ; aucun adaptateur
    # ne le redéfinit aujourd'hui (point d'extension gardé, lu aussi par test_platforms_registry).
    signed_request_bad_status: ClassVar[int] = status.HTTP_403_FORBIDDEN
    # La plateforme a une politique de droits (`rights_refused` redéfini : YouTube). routers/cm.update_post ne relit
    # le compte d'une cible que pour ces plateformes (comme avant : seules les cibles YouTube étaient relues).
    has_rights_policy: ClassVar[bool] = False
    # Administration → Diffusion peut couper la publication programmée (cible « à publier à la main », MANUAL :
    # services/cm_diffusion.py). Faux : toujours programmée (podcast : cm publie lui-même dans son flux).
    manual_switch: ClassVar[bool] = True
    # Une publication en ligne se modifie encore chez la plateforme : PATCH /targets/{id} accepté sur une cible
    # PUBLISHED, sauf refus de `online_edit_refused`.
    editable_online: ClassVar[bool] = False
    # Clés d'options tenues par cm, jamais reçues du client : retirées par `normalize_options`, reprises de la cible
    # par PATCH /targets/{id} (YouTube : avancement de l'envoi).
    server_options: ClassVar[tuple[str, ...]] = ()
    # Notice d'une cible dont le départ est arrêté trop tard (`departure_too_late`).
    released_despite_stop: ClassVar[Optional[str]] = None

    # Clés de `normalize_options` reprises par Chain d'une cible à la suivante du même compte : des réglages, jamais
    # les textes, la miniature ni ce qui ne vaut que pour une publication (lien, collaborateurs, marque, IA).
    reusable_options: ClassVar[tuple[str, ...]] = ()
    # Valeurs permises à une option `options_schema` quand une automatisation publie sans personne devant l'écran.
    unattended_options: ClassVar[dict[str, tuple[str, ...]]] = {}

    # ---- Accès dérivés -----------------------------------------------------------------------------------
    @property
    def error_class(self) -> type:
        """Exception de base du client (relue sur le module : un test peut la remplacer)."""
        return getattr(self.service, self.error_name)

    @property
    def reconnect_class(self) -> type:
        """`ReconnectRequired` du client (autorisation expirée ou révoquée)."""
        return self.service.ReconnectRequired

    @property
    def has_inbox(self) -> bool:
        return self.inbox_rank is not None

    def _overrides(self, method: str) -> bool:
        return getattr(type(self), method) is not getattr(PlatformAdapter, method)

    @property
    def supports_comment_reply(self) -> bool:
        """Réponse publique à un commentaire : `reply_comment` redéfini."""
        return self._overrides("reply_comment")

    @property
    def supports_dm_reply(self) -> bool:
        """Réponse à un message privé reçu : `dm_reply` redéfini."""
        return self._overrides("dm_reply")

    @property
    def keyword_triggers(self) -> tuple[str, ...]:
        """Ce qui déclenche une règle de mot-clé, d'après les méthodes redéfinies : "comment" (boîte de
        réception et réponse publique ou privée à un commentaire), "dm" (réponse aux messages privés que la
        plateforme signale)."""
        out = []
        if self.has_inbox and (self.supports_comment_reply or self._overrides("private_reply")):
            out.append("comment")
        if self.supports_dm_reply and self.pushes_dm:
            out.append("dm")
        return tuple(out)

    @property
    def keyword_replies(self) -> dict[str, tuple[str, ...]]:
        """Canaux de réponse par déclencheur, dans l'ordre d'essai : message privé d'abord, puis réponse
        publique."""
        out: dict[str, tuple[str, ...]] = {}
        for trigger in self.keyword_triggers:
            if trigger == "comment":
                out[trigger] = tuple(k for k, m in (("private_reply", "private_reply"), ("reply", "reply_comment"))
                                     if self._overrides(m))
            else:
                out[trigger] = ("dm",)
        return out

    def keyword_daily_max(self) -> Optional[int]:
        """Envois par mot-clé au plus par 24 h pour cette plateforme (None : pas de plafond propre)."""
        return None

    def dm_window_open(self, received_at: Optional[datetime], now: Optional[datetime] = None) -> bool:
        """Le message reçu à `received_at` (UTC) peut encore recevoir une réponse (`dm_reply_window`). Heure inconnue
        ou plateforme sans fenêtre déclarée : fermée."""
        if received_at is None or self.dm_reply_window is None:
            return False
        if received_at.tzinfo is not None:
            received_at = received_at.astimezone(timezone.utc).replace(tzinfo=None)
        return (now or utcnow()) - received_at < self.dm_reply_window

    def is_enabled(self) -> bool:
        return bool(self.service.is_enabled())

    def __repr__(self) -> str:
        return f"<PlatformAdapter {self.name}>"

    # ---- Affichage ---------------------------------------------------------------------------------------
    @abstractmethod
    def account_name(self, acc) -> Optional[str]:
        """Nom lisible d'un compte non nul (cm_service.account_name, qui garde le test `acc is None`)."""

    @abstractmethod
    def slug_handle(self, acc) -> str:
        """Pseudo du slug, avant `.lower()` (cm_service.account_slug construit f"{name}:@{handle.lower()}")."""

    @abstractmethod
    def avatar(self, acc) -> Optional[str]:
        """Image du compte (cm_service.account_avatar)."""

    def profile_url(self, author: Optional[str]) -> Optional[str]:
        """Profil public de l'auteur d'un commentaire (cm_inbox.comment_out). Défaut : aucun."""
        return None

    def dm_url(self, author: Optional[str]) -> Optional[str]:
        """Lien « écrire à » l'auteur d'un commentaire (cm_inbox.comment_out). Défaut : aucun."""
        return None

    def embed_url(self, video) -> Optional[str]:
        """Lecteur intégré d'une vidéo relevée (routers/cm._embed). Défaut = l'ancienne branche « sinon » :
        lien Instagram reconnu dans `video.url` (s'applique aussi à Threads et Facebook, comme aujourd'hui)."""
        m = re.search(r"instagram\.com/(?:reel|reels|p)/([A-Za-z0-9_-]+)", video.url or "")
        return f"https://www.instagram.com/reel/{m.group(1)}/embed" if m else None

    def notif_mode(self, acc) -> Optional[str]:
        """Mode passé au catalogue des notifications (`ig_mode`, routers/cm_notifications). Défaut : None."""
        return None

    # ---- État du compte ----------------------------------------------------------------------------------
    @abstractmethod
    def stats_available(self, acc) -> bool:
        """Chiffres lisibles par l'API (cm_service.stats_available)."""

    @abstractmethod
    def can_publish(self, acc) -> bool:
        """Publication possible, APRÈS le garde générique (compte absent, déconnecté ou à reconnecter -> False,
        resté dans cm_service.can_publish)."""

    def missing_scopes(self, acc) -> list[str]:
        """Permissions proposées par l'app mais pas encore accordées. Défaut : aucune (TikTok)."""
        return []

    def needs_permission_update(self, acc) -> bool:
        """« update_permissions » dans cm_service.account_status (après déconnecté / expiré). Défaut :
        permissions manquantes. TikTok : jamais (missing_scopes vide) ; Instagram : mode API seulement."""
        return bool(self.missing_scopes(acc))

    @abstractmethod
    def view_extras(self, acc) -> dict[str, Any]:
        """Clés propres à la plateforme dans cm_service.account_view, insérées entre "mode" et "stats", dans
        l'ordre actuel (ordre des clés JSON)."""

    # ---- Publication -------------------------------------------------------------------------------------
    @abstractmethod
    def normalize_options(self, acc, options: dict, post_title: str, post_caption: str) -> dict:
        """Options validées d'une cible ; lève HTTPException 400 (messages français actuels, même ordre de
        contrôle). `options` peut être None."""

    def options_schema(self, kind: str) -> dict:
        if kind not in self.kinds:
            raise ValueError(f"{self.name} : nature {kind!r} hors de {self.kinds}")
        return {"type": "object", "properties": {}, "required": []}

    @abstractmethod
    def check_video(self, acc, mime: str, duration: float, size: int) -> Optional[str]:
        """Message d'erreur pour une vidéo refusée, sinon None (contrôles : format, durée, taille)."""

    def video_refused(self, acc, options: Optional[dict], duration: Optional[float]) -> Optional[str]:
        """Message d'erreur quand les options de la cible ne conviennent pas à la durée de la vidéo (YouTube : Short
        de plus de 3 min), sinon None. Appelé à côté de chaque `check_video` et au PATCH d'une cible. Défaut : None."""
        return None

    def check_image(self, mime: Optional[str], size: int) -> Optional[str]:
        """Message d'erreur pour une image refusée, sinon None. Défaut : images non prises en charge."""
        return f"{self.label} : publication d'images non prise en charge (vidéo seulement)."

    def image_max_bytes(self) -> Optional[int]:
        """Taille maximale d'une image (services/cm_posts._plan_targets). Défaut : None (pas d'image ; ce contrôle
        n'est jamais atteint car check_kind refuse l'image avant). Le garde `kind == POST_KIND_IMAGE and size`
        est dans _plan_targets ; au-delà, le message est celui de `check_image("image/jpeg", size)`."""
        return None

    def check_document(self, mime: Optional[str], size: int, pages: Optional[int] = None) -> Optional[str]:
        """Message d'erreur pour un document refusé (type, octets, pages ; `pages` None : pas encore compté), sinon
        None. Défaut : documents non pris en charge (check_kind les refuse avant)."""
        return f"{self.label} : publication de documents non prise en charge."

    def check_story(self, acc, mime: Optional[str], duration: Optional[float], size: int) -> Optional[str]:
        """Message d'erreur pour le fichier d'une story (image si `mime` commence par « image/ », sinon vidéo de
        `duration` secondes), sinon None. Défaut : stories non prises en charge (check_kind les refuse avant)."""
        return f"{self.label} : publication de stories non prise en charge."

    def kind_refused(self, acc, kind: str, options: dict) -> Optional[str]:
        """Message d'erreur quand ce compte ne peut pas publier cette nature avec ces options (déjà normalisées),
        sinon None (services/cm_posts._plan_targets, après check_kind). Défaut : rien de plus que `kinds`."""
        return None

    def check_text_post(self, options: dict) -> Optional[str]:
        """Message d'erreur quand une publication sans fichier (natures de `TEXT_POST_KINDS`) n'a pas le texte
        qu'exige la plateforme, sinon None ; `options` déjà normalisées. Défaut : None."""
        return None

    def rights_refused(self, acc, rights: Optional[str]) -> bool:
        """Droits de la publication incompatibles avec le compte (YouTube « domaine public seulement »).
        Défaut : jamais. Le message 422 est dans services/cm_posts._rights_refused."""
        return False

    def online_edit_refused(self, acc, t, changes: dict) -> Optional[str]:
        """Message du refus (409) d'une modification de la cible `t` (PATCH /targets/{id}), sinon None ; lève
        HTTPException 400 pour un réglage que la plateforme ne laisse plus changer. `changes` : options normalisées
        qui changent, et `scheduled_at` s'il bouge. Défaut : rien de plus que les statuts modifiables."""
        return None

    @abstractmethod
    async def dispatch(self, db, t, post) -> None:
        """Envoi d'une cible arrivée à son heure (ancien cm_jobs._dispatch_<p>). Lève `Fail`, `Retry` ou `Later`
        (ce module) ; dispatch_target (cm_jobs) garde rollback, compteurs, marquage reconnect et internal_error."""

    @abstractmethod
    async def follow(self, db, t, post, now: datetime) -> None:
        """Suivi d'une cible en cours de publication. Peut commiter quand un effet chez la plateforme doit être gardé
        avant l'appel suivant ; follow_target commite après."""

    async def upload_ahead(self, db, now: datetime) -> None:
        """Envois faits avant l'heure de sortie, à chaque passage du planificateur (cm_jobs.upload_ahead). La cible
        reste programmée ; `dispatch` la reprend à son heure. Commite lui-même. Défaut : rien."""
        return None

    async def before_retry(self, db, t) -> Optional[str]:
        """Avant le nouvel essai d'une cible en échec (POST /targets/{id}/retry) : ce que la plateforme garde du premier
        envoi et qui sortirait en plus est retiré, sans commit. Rend le message du refus (409), sinon None. Défaut :
        rien à retirer."""
        return None

    async def withdraw_for_replace(self, db, t) -> Optional[str]:
        """Vidéo du post remplacée (PUT /posts/{id}/video avec `replace`) : ce qui a été envoyé pour la cible `t`
        avant sa sortie est retiré, sans commit. Rend None (rien à retirer, ou retiré), `RELEASED` (déjà sortie) ou
        le message du refus. Défaut : rien à retirer."""
        return None

    async def sent_ahead(self, db, t) -> bool:
        """La plateforme a reçu la publication de la cible avant son heure, ou la reçoit encore, et la sortira
        elle-même : à l'heure, rien n'est renvoyé et le fichier du post n'est plus nécessaire. Défaut : False."""
        return False

    async def departure_too_late(self, db, t) -> Optional[str]:
        """Cible arrivée à son heure que les règles de départ arrêteraient (Diffusion coupée, droit retiré, compte
        provisoire), alors que la plateforme a déjà la publication (`sent_ahead`) et la sortira quand même : rend la
        notice de la cible (`released_despite_stop`), qui part et suit cette sortie au lieu d'être arrêtée, sinon
        None."""
        return self.released_despite_stop if await self.sent_ahead(db, t) else None

    async def target_changed(self, db, t) -> None:
        """Cible publiée modifiée dans cm (PATCH /targets/{id}, couverture du post) : la plateforme qui reporte ces
        changements après la sortie le note, sans commit. Défaut : rien."""
        return None

    # ---- Statistiques ------------------------------------------------------------------------------------
    @abstractmethod
    async def sync_stats(self, db, acc, full: bool = False):
        """Relevé des chiffres et des vidéos récentes (ancien cm_service._sync_<p>) ; rend le CmAccountStat.
        Peut lever les erreurs du client : cm_service.sync_account les attrape (mêmes clauses qu'aujourd'hui)."""

    def stats_sync_eligible(self, acc) -> bool:
        """Compte relevé par le planificateur (cm_jobs.sync_due). Défaut : oui."""
        return True

    # ---- Jetons ------------------------------------------------------------------------------------------
    @abstractmethod
    async def valid_token(self, db, acc) -> str:
        """Jeton d'accès valide (rafraîchi au besoin) : `valid_access_token` (TikTok, YouTube) ou `valid_token`
        (Meta), appelé par attribut du module client."""

    def clear_tokens(self, acc) -> None:
        """Efface les jetons chiffrés du compte (déconnexion, RGPD)."""
        self.service.clear_tokens(acc)

    async def refresh_tokens_due(self, db) -> None:
        """Rafraîchit les jetons longue durée arrivant à échéance (cm_jobs.refresh_instagram_tokens, appelé dans
        l'ordre du registre : Instagram puis Threads). Défaut : rien (jetons rafraîchis à l'usage, ou sans
        expiration)."""
        return None

    async def revoke_remote(self, db, acc) -> bool:
        """Retire l'accès chez la plateforme (déconnexion, comptes provisoires). Rend True si une révocation a
        été tentée. Laisse passer les erreurs du client : l'appelant les traite (avertissement ou silence).
        Défaut : rien (Meta : l'accès se retire dans l'app)."""
        return False

    async def before_disconnect(self, db, acc) -> Optional[str]:
        """Déconnexion, avant que les jetons soient effacés (cm_oauth.revoke_local) : ce que la plateforme doit encore
        faire avec eux, sans commit. Rend un avertissement pour la réponse de la déconnexion, sinon None. Défaut :
        rien."""
        return None

    # ---- Boîte de réception ------------------------------------------------------------------------------
    @abstractmethod
    def inbox_capabilities(self, acc) -> dict[str, Any]:
        """cm_inbox.capabilities : dict dans l'ordre de clés actuel (exposé en JSON par GET /inbox/accounts).
        TikTok et Instagram « routine » n'ont pas de clé "reconnect"."""

    def is_own_comment(self, acc, row) -> bool:
        """Commentaire écrit par le compte lui-même (ignoré à l'arrivée). Défaut : non."""
        return False

    def inbox_pending_code(self, kind: Optional[str]) -> str:
        """Code PENDING quand la permission manque pour `kind` (reply, hide, private_reply ; None depuis une
        erreur de la plateforme). Défaut : celui d'Instagram (ancienne branche « sinon » de cm_inbox.act)."""
        return "messages_ig" if kind == "private_reply" else "comments_ig"

    async def sync_video_comments(self, db, acc, video, token: str, deep: bool = False) -> int:
        """Commentaires d'une vidéo relus et enregistrés via cm_inbox.upsert (import paresseux) ; rend le nombre
        d'éléments vus. Pas de commit. `deep` False (vidéos récentes, webhook) : la première page seulement, 1 appel ;
        True (vidéos en retard, relecture complète : cm_inbox._read_videos) : toutes les pages et toutes les réponses
        (cm_inbox.all_replies). Défaut : plateforme sans boîte."""
        raise NotImplementedError(f"{self.name} : pas de boîte de réception")

    async def sync_inbox_videos(self, db, acc, videos: list, token: str, force: bool = False) -> int:
        """Relit les commentaires d'une liste de vidéos (cm_inbox.sync_account). Défaut : toutes ;
        YouTube filtre par nombre de commentaires (cache cm_inbox._seen_count)."""
        n = 0
        for v in videos:
            n += await self.sync_video_comments(db, acc, v, token)
        return n

    def reply_len(self, text: str) -> int:
        """Longueur d'une réponse comptée par la plateforme, comparée à `reply_max`. Défaut : caractères."""
        return len(text)

    async def reply_comment(self, db, acc, c, text: str) -> None:
        """Répond à un commentaire (cm_inbox.act, kind "reply"). Lève les erreurs du client."""
        raise NotImplementedError(f"{self.name} : réponse aux commentaires non prise en charge")

    async def hide_comment(self, db, acc, c, hidden: bool) -> None:
        """Masque (True, cm_inbox.act) ou réaffiche (False, cm_inbox.unhide) un commentaire."""
        raise NotImplementedError(f"{self.name} : masquage des commentaires non pris en charge")

    async def private_reply(self, db, acc, c, text: str) -> None:
        """Réponse privée à un commentaire (Instagram, Facebook)."""
        raise NotImplementedError(f"{self.name} : réponse privée non prise en charge")

    # ---- Messages privés (Instagram, Facebook) ------------------------------------------------------------
    # Contrat commun (routers/cm_inbox) : services/cm_inbox_messages fait les gardes (404 « Compte introuvable » sur
    # `adapter.model`, `cm_access.require*`, limite de débit `reply_limiter` AVANT dm_send) ; le routeur garde le jeton
    # des lectures (`_dm_token` : valid_token, ReconnectRequired des plateformes DM -> 409), la conversion des erreurs
    # de lecture (scope_missing -> pending(dm_pending_code), autres -> 502), `ig_live.seen_at` si `dm_read_receipts`, et
    # la forme JSON des réponses. dm_send prend SON jeton lui-même : le routeur n'appelle pas `_dm_token` avant (sinon
    # valid_token tourne deux fois et peut marquer/commiter needs_reconnect).

    def dm_check(self, acc) -> None:
        """Lève cm_inbox.pending(...) si les messages ne sont pas lisibles pour ce compte."""
        raise NotImplementedError(f"{self.name} : messages privés non pris en charge")

    def dm_self_id(self, acc) -> str:
        """Identifiant du compte dans les conversations (routers/cm_inbox._me)."""
        raise NotImplementedError(f"{self.name} : messages privés non pris en charge")

    def dm_live_ids(self, acc) -> list[str]:
        """Identifiants suivis par ig_live (routers/cm_inbox._live_ids)."""
        raise NotImplementedError(f"{self.name} : messages privés non pris en charge")

    async def dm_conversations(self, token: str, me: str) -> list[dict]:
        raise NotImplementedError(f"{self.name} : messages privés non pris en charge")

    async def dm_messages(self, token: str, conversation_id: str) -> list[dict]:
        raise NotImplementedError(f"{self.name} : messages privés non pris en charge")

    async def dm_subscribe(self, db, acc) -> None:
        """Abonnement au webhook des messages (GET /inbox/wait). Lève : l'appelant journalise."""
        raise NotImplementedError(f"{self.name} : messages privés non pris en charge")

    async def dm_send(self, db, acc, conversation_id: str, recipient_id: str, text: str) -> str:
        """Envoie un message ; rend son id (le routeur répond {"ok": True, "message_id": id}). Fait tout ce qui
        suit la limite de débit : jeton, fenêtre de 24 h (409), envoi (502 selon la plateforme), puis
        `ig_live.mark(dm_live_ids(acc))` (le routeur ne marque pas). `text` est passé brut, `strip()` ici.
        Les deux convertissent ReconnectRequired en 409 « Compte à reconnecter (page Comptes). ». Asymétrie :
        Instagram laisse passer les erreurs de la lecture ; Facebook convertit toute FacebookError en 502."""
        raise NotImplementedError(f"{self.name} : messages privés non pris en charge")

    async def dm_reply(self, db, acc, sender_id: str, text: str, received_at: Optional[datetime]) -> str:
        """Répond à la personne `sender_id` qui a écrit au compte à `received_at` (UTC) ; rend l'id du message.
        Fenêtre fermée (`dm_window_open`) : 409 `dm_window_closed`, sans aucun appel à la plateforme. Les erreurs du
        client passent telles quelles. Redéfinie : déclencheur "dm" possible (avec `pushes_dm`)."""
        raise NotImplementedError(f"{self.name} : réponse aux messages privés non prise en charge")

    async def dm_first_contact(self, db, acc, author_id: Optional[str]) -> Optional[bool]:
        """True : la personne n'a jamais écrit au compte (le message privé arrivera dans ses demandes de messages) ;
        False : elle lui a déjà écrit ; None : on ne sait pas. Défaut : None."""
        return None

    # ---- Conformité Meta ---------------------------------------------------------------------------------
    def parse_signed_request(self, signed_request: str) -> Optional[dict]:
        """signed_request d'un rappel Meta vérifié avec la clé de L'APP CONCERNÉE (via le module client), sinon
        None. Défaut : plateforme sans rappel signé."""
        return None

    def webhook_verify_token(self) -> Optional[str]:
        """Jeton de vérification du webhook (lu dans settings à l'appel). Défaut : pas de webhook."""
        return None

    def erase_profile(self, acc) -> None:
        """Champs de profil effacés par une demande de suppression des données Meta. Défaut : rien."""
        return None

    def disconnect_warning(self, acc) -> Optional[str]:
        """Avertissement renvoyé par la déconnexion quand l'accès reste ouvert côté plateforme. Défaut : aucun."""
        return None

    async def hosted_files(self, db, acc) -> list[str]:
        """Fichiers que cm sert lui-même pour ce compte (podcast : image, sons, transcriptions), relevés avant que
        « Supprimer les données » efface le compte (cm_account_data.erase). Défaut : aucun."""
        return []

    def remove_hosted(self, acc_id: int, paths: list[str]) -> None:
        """Efface ces fichiers, après le commit de l'effacement du compte. Défaut : rien."""
        return None

    async def hosted_counts(self, db, acc) -> dict[str, int]:
        """Ce que « Supprimer les données » effacerait en plus chez cm (aperçu, cm_account_data.preview) ; podcast :
        {episodes, files}. Défaut : rien."""
        return {}

    # ---- Divers (assistant, parcours, saisie manuelle) ----------------------------------------------------
    def discussion_limits(self, upload_max: int) -> Optional[dict]:
        """Limites vidéo du parcours de découverte (cm_discussion.platform_limits). Défaut : absente."""
        return None

    def own_ids(self, acc) -> tuple[set, set]:
        """(ids, noms) du compte pour reconnaître ses propres commentaires (cm_discussion._own_ids). Défaut =
        ancienne branche « sinon » (lit ig_user_id / username : Instagram) ; YouTube, Threads, Facebook
        redéfinissent."""
        if acc is None:
            return set(), set()
        return {str(acc.ig_user_id)} - {"None", ""}, {(acc.username or "").lower().lstrip("@")} - {""}

    def assistant_draft_options(self, o: dict, kids: Optional[bool], ai: Optional[bool]) -> dict:
        """Options d'une cible créée par l'assistant (cm_assistant_drafts._clean_options). Défaut = ancienne
        branche « sinon » (forme Instagram) ; TikTok, YouTube, Threads, Facebook redéfinissent."""
        out: dict[str, Any] = {"share_to_feed": bool(o.get("share_to_feed", True))}
        for k in ("caption", "thumb_offset_ms"):
            if k in o:
                out[k] = o[k]
        return out

    def manual_link_re(self) -> Optional[re.Pattern]:
        """Lien de publication accepté par la saisie manuelle (routers/cm_manual.LINKS). Défaut : pas de contrôle."""
        return None

    manual_link_example: ClassVar[Optional[str]] = None

    def video_id_from_url(self, url: str) -> Optional[str]:
        """Identifiant de la vidéo dans un lien (routers/cm_manual.video_id). Défaut : None."""
        return None
