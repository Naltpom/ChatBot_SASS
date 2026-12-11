"""Adaptateur LinkedIn : ce qui distingue LinkedIn des autres plateformes de Chapote CM.

Profil personnel (auteur `author_urn` du compte) : textes, une image, plusieurs images (kind « carousel », 2 à 20,
images seulement), vidéos et documents PDF (titre = celui de la publication), publiés tout de suite par la Posts API ;
les fichiers sont envoyés par cm (Images API, Videos API, Documents API), LinkedIn ne les télécharge pas. Ni chiffres
ni commentaires : `w_member_social` ne donne pas la lecture des publications. Le relevé relit le profil
(/v2/userinfo) et repère ainsi un accès retiré.

Client `linkedin_service` appelé par attribut de module : les tests remplacent `li._transport` (et peuvent remplacer
n'importe quel `li.*`). cm_service et cm_jobs sont importés dans les fonctions (cycles d'import). Journalisation :
logger `src.services.cm_jobs`, jamais de jeton (seulement `e.code`).
"""
import asyncio
import logging
from typing import Any, Optional

from sqlalchemy import select, update

from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_CAROUSEL,
    POST_KIND_DOCUMENT,
    POST_KIND_IMAGE,
    POST_KIND_VIDEO,
    T_DISPATCHING,
    T_PUBLISHING,
    CmTarget,
    LinkedInAccount,
)
from src.services import linkedin_service as li
from src.services.platforms import options as opt
from src.services.platforms.base import Fail, PlatformAdapter, Retry, _slugify, _with_hashtags, bad

# Même logger que l'envoi des autres plateformes (cm_jobs) : mêmes lignes de journal, même filtrage.
_jobs_logger = logging.getLogger("src.services.cm_jobs")

ALT_TEXT_MAX = 1000
DISCONNECTED = "Ce profil LinkedIn a été déconnecté."
INTERRUPTED = "L'envoi à LinkedIn a été interrompu. Réessayez."
UNCERTAIN = "LinkedIn n'a pas confirmé la publication : vérifiez votre profil avant de relancer."


def _fail(acc_id: int, e: li.LinkedInError) -> Exception:
    """Erreur LinkedIn à l'envoi : à reconnecter, à réessayer plus tard, ou échec."""
    if e.code == "invalid_token":
        return Fail(e.code, e.describe(), reconnect=("linkedin", acc_id))
    if e.transient:
        return Retry(e.code, e.describe())
    return Fail(e.code, e.describe())


async def _start_publishing(db, t) -> bool:
    """Cible passée PUBLISHING (commitée) seulement si elle est toujours dans l'envoi qui l'a prise : un envoi trop
    long, remis en file par le suivi et repris ailleurs (`attempts` augmenté), ne publie pas une 2ᵉ fois."""
    now = utcnow()
    res = await db.execute(update(CmTarget).where(CmTarget.id == t.id, CmTarget.status == T_DISPATCHING,
                                                  CmTarget.attempts == t.attempts)
                           .values(status=T_PUBLISHING, ig_container_id=t.ig_container_id, updated_at=now)
                           .execution_options(synchronize_session=False))
    if res.rowcount != 1:
        await db.rollback()
        return False
    t.status, t.updated_at = T_PUBLISHING, now
    await db.commit()
    return True


async def _content(t, post, token: str, author: str) -> Optional[dict]:
    """Contenu du post : fichiers envoyés à LinkedIn d'abord ; la vidéo est lue sans copie (`cm_jobs.open_media`).
    Une vidéo déjà envoyée (cible remise à plus tard pendant que LinkedIn la traite) est réutilisée par son URN gardé
    dans `ig_container_id`."""
    from src.services import cm_jobs
    from src.services import cm_service as cm
    o = t.options or {}
    if post.kind == POST_KIND_IMAGE:
        async with cm.local_file(post.media_path) as path:
            urn = await li.upload_image(token, author, path)
        return li.media_content(urn, alt_text=o.get("alt_text"))
    if post.kind == POST_KIND_CAROUSEL:
        urns = []
        for it in post.items or []:
            async with cm.local_file(it.get("path")) as path:
                urns.append(await li.upload_image(token, author, path))
        return li.multi_image_content(urns)
    if post.kind == POST_KIND_VIDEO:
        if not t.ig_container_id:
            with await asyncio.to_thread(cm_jobs.open_media, post.media_path) as f:
                t.ig_container_id = await li.upload_video(token, author, f)
        return li.media_content(t.ig_container_id)
    if post.kind == POST_KIND_DOCUMENT:
        async with cm.local_file(post.media_path) as path:
            urn = await li.upload_document(token, author, path)
        return li.media_content(urn, title=post.title)
    return None


class Adapter(PlatformAdapter):
    name = "linkedin"
    label = "LinkedIn"
    account_label = "Profil LinkedIn"
    access_label = "Ce profil LinkedIn"
    ext_key = "author_urn"
    name_cols = ("name", "author_urn", "member_sub")
    model = LinkedInAccount
    service = li
    kinds = ("video", "image", "text", "carousel", "document")
    reusable_options = ("visibility",)
    carousel_max = li.CAROUSEL_MAX
    carousel_videos = False
    error_name = "LinkedInError"

    oauth_state_scope = "linkedin_oauth"
    clears_token_on_invalid = True
    stats_metrics = ()
    oauth_unavailable_message = "La connexion LinkedIn n'est pas disponible pour le moment."
    oauth_too_many_message = "Trop de tentatives de connexion LinkedIn. Réessayez dans une heure."
    oauth_bad_state_message = "Lien de connexion LinkedIn invalide ou expiré : relancez « Connecter LinkedIn »."
    oauth_incomplete_message = "Réponse LinkedIn incomplète : réessayez."

    # ---- Affichage ---------------------------------------------------------------------------------------
    def account_name(self, acc) -> Optional[str]:
        return acc.name

    def slug_handle(self, acc) -> str:
        return _slugify(acc.name or "")

    def avatar(self, acc) -> Optional[str]:
        return acc.profile_picture_url

    def embed_url(self, video) -> Optional[str]:
        return None

    # ---- État du compte ----------------------------------------------------------------------------------
    def stats_available(self, acc) -> bool:
        return False

    def can_publish(self, acc) -> bool:
        return li.is_enabled() and li.can_publish(acc)

    def missing_scopes(self, acc) -> list[str]:
        return li.missing_scopes(acc)

    def view_extras(self, acc) -> dict[str, Any]:
        return {"author_type": acc.author_type, "missing_scopes": li.missing_scopes(acc)}

    # ---- Publication -------------------------------------------------------------------------------------
    def normalize_options(self, acc, options: dict, post_title: str, post_caption: str) -> dict:
        o = options or {}
        text = str(o.get("text") if o.get("text") is not None else
                   (o.get("caption") if o.get("caption") is not None else (post_caption or post_title or "")))
        text = _with_hashtags(text, o.get("hashtags"))
        if len(text) > li.TEXT_MAX:
            raise bad(f"LinkedIn : texte trop long ({li.TEXT_MAX} caractères maximum).")
        visibility = o.get("visibility") or "PUBLIC"
        if visibility not in li.VISIBILITIES:
            raise bad("LinkedIn : visibilité inconnue (PUBLIC ou CONNECTIONS).")
        alt = str(o.get("alt_text") or "").strip()[:ALT_TEXT_MAX] or None
        out = {"text": text, "visibility": visibility, "alt_text": alt}
        # Hashtags donnés à part : rendus cliquables à l'envoi (li.commentary), le texte libre restant tel quel.
        tags = [str(h).strip().lstrip("#").replace(" ", "") for h in o.get("hashtags") or o.get("hashtag_links") or []]
        if any(tags):
            out["hashtag_links"] = [h for h in tags if h]
        return out

    def options_schema(self, kind: str) -> dict:
        return opt.assemble(kind, self.kinds, {
            "text": opt.text("Texte LinkedIn", "LinkedIn text", li.TEXT_MAX),
            "visibility": opt.choice("Visible par", "Visible to", (
                ("PUBLIC", "Tout le monde", "Anyone"), ("CONNECTIONS", "Vos relations", "Your connections")),
                "PUBLIC"),
            "alt_text": opt.text("Texte alternatif", "Alt text", ALT_TEXT_MAX),
        }, only={"alt_text": (POST_KIND_IMAGE,)})

    def check_video(self, acc, mime: str, duration: float, size: int) -> Optional[str]:
        if mime not in li.VIDEO_MIME:
            return "LinkedIn : format non pris en charge (MP4 seulement)."
        if duration < li.MIN_VIDEO_SEC:
            return f"LinkedIn : vidéo trop courte ({li.MIN_VIDEO_SEC} s minimum)."
        if duration > li.MAX_VIDEO_SEC:
            return f"LinkedIn : vidéo trop longue ({int(duration)} s pour {li.MAX_VIDEO_SEC // 60} min maximum)."
        if size < li.MIN_VIDEO_SIZE:
            return "LinkedIn : vidéo trop légère (75 Ko minimum)."
        if size > li.MAX_VIDEO_SIZE:
            return "LinkedIn : vidéo trop volumineuse (500 Mo maximum)."
        return None

    def check_image(self, mime: Optional[str], size: int) -> Optional[str]:
        if mime not in li.IMAGE_MIME:
            return "LinkedIn : image au format JPEG, PNG ou GIF seulement."
        if size > li.MAX_IMAGE_SIZE:
            return "LinkedIn : image trop lourde (10 Mo maximum)."
        return None

    def image_max_bytes(self) -> Optional[int]:
        return li.MAX_IMAGE_SIZE

    def check_document(self, mime: Optional[str], size: int, pages: Optional[int] = None) -> Optional[str]:
        if mime not in li.DOCUMENT_MIME:
            return "LinkedIn : document au format PDF seulement."
        if size > li.MAX_DOCUMENT_SIZE:
            return "LinkedIn : document trop lourd (100 Mo maximum)."
        if pages is not None and pages > li.MAX_DOCUMENT_PAGES:
            return f"LinkedIn : document trop long ({pages} pages pour {li.MAX_DOCUMENT_PAGES} maximum)."
        return None

    def check_text_post(self, options: dict) -> Optional[str]:
        if not options.get("text"):
            return "LinkedIn : écrivez le texte de la publication."
        return None

    async def dispatch(self, db, t, post) -> None:
        """Fichiers envoyés à LinkedIn, puis post publié tout de suite. La cible passe PUBLISHING (commitée) juste
        avant la création du post : un envoi interrompu à ce moment n'est jamais refait, il échoue au suivi. Création
        sans réponse sûre (délai, réseau, 5xx) : échec `publish_uncertain`, sans nouvel essai ; seule une limite de
        débit (429) ou une vidéo encore en traitement réessaie plus tard, sans renvoyer la vidéo."""
        from src.services import cm_jobs
        acc = await db.get(LinkedInAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            raise Fail("account_removed", DISCONNECTED)
        if not li.is_enabled():
            raise Fail("disabled", "La connexion LinkedIn n'est pas disponible pour le moment.")
        if not li.can_publish(acc):
            raise Fail("scope_missing", li.ERROR_MESSAGES["scope_missing"])
        o = t.options or {}
        try:
            token = await li.valid_token(db, acc)
            content = await _content(t, post, token, acc.author_urn)
        except li.ReconnectRequired:
            raise Fail("reconnect_required", li.ERROR_MESSAGES["invalid_token"])
        except li.LinkedInError as e:
            _jobs_logger.info("cm : envoi LinkedIn de la cible %s refusé (%s)", t.id, e.code)
            raise await self._refused(db, acc, e)
        except ValueError as e:
            raise Fail("invalid_post", f"LinkedIn : publication refusée ({e}).")
        if not await _start_publishing(db, t):
            _jobs_logger.info("cm : cible LinkedIn %s reprise par un autre envoi, rien publié ici", t.id)
            return
        try:
            urn = await li.create_post(token, acc.author_urn, o.get("text") or "",
                                       visibility=o.get("visibility") or "PUBLIC", content=content,
                                       hashtags=o.get("hashtag_links"))
        except li.LinkedInError as e:
            _jobs_logger.info("cm : publication LinkedIn de la cible %s refusée (%s)", t.id, e.code)
            if e.code == "network":
                # Délai, coupure ou 5xx après l'envoi : le post est peut-être en ligne, jamais republié seul.
                raise Fail("publish_uncertain", UNCERTAIN)
            raise await self._refused(db, acc, e)
        except ValueError as e:
            raise Fail("invalid_post", f"LinkedIn : publication refusée ({e}).")
        t.external_id = urn
        t.url = li.post_url(urn)
        t.ig_container_id = None
        if t.notice and "Nouvel essai automatique" in t.notice:
            t.notice = None
        await cm_jobs._record_published(db, t, post)
        await db.commit()

    async def _refused(self, db, acc, e: li.LinkedInError) -> Exception:
        """Erreur à renvoyer à cm_jobs. Jeton refusé (401) : jetons effacés tout de suite (commités : cm_jobs annule
        la transaction avant de marquer le profil « à reconnecter »)."""
        if e.code == "invalid_token":
            self.clear_tokens(acc)
            acc.needs_reconnect = True
            await db.commit()
        return _fail(acc.id, e)

    async def follow(self, db, t, post, now) -> None:
        """Le post est créé pendant l'envoi : une cible restée PUBLISHING a été interrompue juste avant ou pendant la
        création du post. Elle échoue après DISPATCHING_TIMEOUT, sans republier (le post est peut-être en ligne)."""
        from src.services import cm_jobs
        if now - t.updated_at > cm_jobs.DISPATCHING_TIMEOUT:
            cm_jobs.fail_target(t, "dispatch_interrupted", INTERRUPTED)

    # ---- Statistiques ------------------------------------------------------------------------------------
    async def sync_stats(self, db, acc, full: bool = False):
        """Profil relu (nom, photo) ; relevé du jour sans chiffre. Jeton refusé : erreur du client, que
        cm_service.sync_account traite (compte à reconnecter, jetons effacés)."""
        from src.services import cm_service as cm
        token = await li.valid_token(db, acc)
        me = await li.userinfo(token)
        acc.name = me.get("name") or acc.name
        acc.profile_picture_url = me.get("picture") or acc.profile_picture_url
        row = await cm.save_snapshot(db, self.name, acc.id)
        await db.commit()
        return row

    # ---- Jetons ------------------------------------------------------------------------------------------
    async def valid_token(self, db, acc) -> str:
        return await li.valid_token(db, acc)

    async def refresh_tokens_due(self, db) -> None:
        """Jetons proches de l'expiration : rafraîchis s'il existe un refresh token, sinon le profil passe « à
        reconnecter » dès que son jeton a expiré (notification `reconnect` sans attendre une publication)."""
        due = (await db.execute(select(LinkedInAccount).where(
            LinkedInAccount.revoked_at.is_(None), LinkedInAccount.needs_reconnect.is_(False),
            LinkedInAccount.access_token_expires_at <= utcnow() + li.REFRESH_MARGIN))).scalars().all()
        for acc in due:
            try:
                await li.valid_token(db, acc)
            except li.ReconnectRequired:
                _jobs_logger.info("cm : profil LinkedIn %s à reconnecter", acc.id)
            except li.LinkedInError as e:
                _jobs_logger.info("cm : rafraîchissement du profil LinkedIn %s reporté (%s)", acc.id, e.code)

    def disconnect_warning(self, acc) -> Optional[str]:
        return ("Jetons supprimés de Chapote. Pour retirer aussi l'accès côté LinkedIn : Préférences > Confidentialité "
                "des données > Autres applications > Services autorisés, dans LinkedIn.")

    # ---- Boîte de réception ------------------------------------------------------------------------------
    def inbox_capabilities(self, acc) -> dict[str, Any]:
        return {"read": False, "reply": False, "hide": False, "private_reply": False, "messages": False,
                "source": None, "notice": "Les commentaires LinkedIn ne sont pas lisibles par Chapote."}

    # ---- Divers (assistant, parcours) ---------------------------------------------------------------------
    def own_ids(self, acc) -> tuple[set, set]:
        if acc is None:
            return set(), set()
        return {str(acc.author_urn)} - {"None", ""}, set()

    def assistant_draft_options(self, o: dict, kids: Optional[bool], ai: Optional[bool]) -> dict:
        return {k: o[k] for k in ("text", "caption", "visibility", "alt_text") if k in o}
