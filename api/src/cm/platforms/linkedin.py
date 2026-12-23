import asyncio
import logging
from typing import Any, Optional

from sqlalchemy import select, update

from src.core.time import utcnow
from src.models.cm import (
    POST_KIND_CAROUSEL,
    POST_KIND_DOCUMENT,
    POST_KIND_IMAGE,
    POST_KIND_POLL,
    POST_KIND_TEXT,
    POST_KIND_VIDEO,
    T_DISPATCHING,
    T_PUBLISHING,
    CmTarget,
    LinkedInAccount,
)
from src.services import cm_media_direct
from src.services import linkedin_service as li
from src.cm.platforms import options as opt
from urllib.parse import urlsplit

from src.cm.platforms.base import (Fail, PlatformAdapter, Retry, _link, _slugify, _with_hashtags, bad,
                                   release_connection)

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
    """Contenu du post : fichiers envoyés à LinkedIn d'abord. Une vidéo déjà envoyée (cible remise à plus tard
    pendant que LinkedIn la traite) est réutilisée par son URN gardé dans `ig_container_id`."""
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
            with await asyncio.to_thread(cm_media_direct.open_media, post.media_path) as f:
                t.ig_container_id = await li.upload_video(token, author, f)
        return li.media_content(t.ig_container_id)
    if post.kind == POST_KIND_DOCUMENT:
        async with cm.local_file(post.media_path) as path:
            urn = await li.upload_document(token, author, path)
        return li.media_content(urn, title=post.title)
    if post.kind == POST_KIND_POLL:
        return li.poll_content(o.get("poll_question") or "", o.get("poll_choices") or [],
                               o.get("poll_duration") or "THREE_DAYS")
    if post.kind == POST_KIND_TEXT and o.get("link"):
        return li.article_content(o["link"], o.get("link_title") or o["link"], o.get("link_description"))
    return None


def _strings(v, what: str) -> list[str]:
    if not isinstance(v, list) or not all(isinstance(c, str) for c in v):
        raise bad(f"LinkedIn : {what} sont une liste de textes.")
    return [c.strip() for c in v]


class Adapter(PlatformAdapter):
    name = "linkedin"
    text_option = "text"
    label = "LinkedIn"
    account_label = "Profil LinkedIn"
    access_label = "Ce profil LinkedIn"
    ext_key = "author_urn"
    name_cols = ("name", "author_urn", "member_sub")
    model = LinkedInAccount
    service = li
    kinds = ("video", "image", "text", "carousel", "document", "poll")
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
        if o.get("poll_choices") is not None:
            question = str(o.get("poll_question") if o.get("poll_question") is not None else
                           (post_title or text)).strip()
            if not question:
                raise bad("LinkedIn : écrivez la question du sondage.")
            if len(question) > li.POLL_QUESTION_MAX:
                raise bad(f"LinkedIn : question du sondage trop longue ({li.POLL_QUESTION_MAX} caractères maximum).")
            duration = o.get("poll_duration") or "THREE_DAYS"
            if duration not in li.POLL_DURATIONS:
                raise bad("LinkedIn : durée du sondage inconnue (1, 3, 7 ou 14 jours).")
            out.update(poll_question=question, poll_choices=_strings(o["poll_choices"], "les choix du sondage"),
                       poll_duration=duration)
        link = _link(o.get("link"), "LinkedIn")
        if link:
            title = str(o.get("link_title") or post_title or urlsplit(link).hostname or link).strip()
            out.update(link=link, link_title=title[:li.ARTICLE_TITLE_MAX],
                       link_description=str(o.get("link_description") or "").strip()[:li.ARTICLE_DESCRIPTION_MAX]
                       or None)
        # Hashtags donnés à part : rendus cliquables à l'envoi (li.commentary), le texte libre restant tel quel.
        tags = [str(h).strip().lstrip("#").replace(" ", "") for h in o.get("hashtags") or o.get("hashtag_links") or []]
        if any(tags):
            out["hashtag_links"] = [h for h in tags if h]
        return out

    def kind_refused(self, acc, kind: str, options: dict) -> Optional[str]:
        """Sondage : une question, 2 à 4 choix de 30 caractères ; lien avec aperçu : texte seul."""
        o = options or {}
        if kind != POST_KIND_POLL and o.get("poll_choices") is not None:
            return "LinkedIn : les choix de sondage ne vont que sur un sondage."
        if kind != POST_KIND_TEXT and o.get("link"):
            return "LinkedIn : le lien avec aperçu ne va que sur une publication texte."
        if kind == POST_KIND_POLL:
            choices = o.get("poll_choices") or []
            if not li.POLL_CHOICES_MIN <= len(choices) <= li.POLL_CHOICES_MAX:
                return f"LinkedIn : un sondage compte de {li.POLL_CHOICES_MIN} à {li.POLL_CHOICES_MAX} choix."
            if any(not c for c in choices):
                return "LinkedIn : un choix du sondage est vide."
            if any(len(c) > li.POLL_CHOICE_MAX for c in choices):
                return f"LinkedIn : un choix du sondage dépasse {li.POLL_CHOICE_MAX} caractères."
        return None

    def options_schema(self, kind: str) -> dict:
        return opt.assemble(kind, self.kinds, {
            "text": opt.text("Texte LinkedIn", "LinkedIn text", li.TEXT_MAX),
            "visibility": opt.choice("Visible par", "Visible to", (
                ("PUBLIC", "Tout le monde", "Anyone"), ("CONNECTIONS", "Vos relations", "Your connections")),
                "PUBLIC"),
            "alt_text": opt.text("Texte alternatif", "Alt text", ALT_TEXT_MAX),
            "poll_question": opt.text("Question du sondage", "Poll question", li.POLL_QUESTION_MAX),
            "poll_choices": opt.texts("Choix du sondage", "Poll choices", li.POLL_CHOICE_MAX),
            "poll_duration": opt.choice("Durée du sondage", "Poll duration", (
                ("ONE_DAY", "1 jour", "1 day"), ("THREE_DAYS", "3 jours", "3 days"),
                ("SEVEN_DAYS", "1 semaine", "1 week"), ("FOURTEEN_DAYS", "2 semaines", "2 weeks")), "THREE_DAYS"),
            "link": opt.text("Lien avec aperçu", "Link with preview"),
            "link_title": opt.text("Titre de l'aperçu", "Preview title", li.ARTICLE_TITLE_MAX),
            "link_description": opt.text("Description de l'aperçu", "Preview description", li.ARTICLE_DESCRIPTION_MAX),
        }, required=("poll_choices",), only={
            "alt_text": (POST_KIND_IMAGE,), "poll_question": (POST_KIND_POLL,), "poll_choices": (POST_KIND_POLL,),
            "poll_duration": (POST_KIND_POLL,), "link": (POST_KIND_TEXT,), "link_title": (POST_KIND_TEXT,),
            "link_description": (POST_KIND_TEXT,)})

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
        from src.services import cm_jobs
        acc = await db.get(LinkedInAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            raise Fail("account_removed", DISCONNECTED)
        if not li.is_enabled():
            raise Fail("disabled", "La connexion LinkedIn n'est pas disponible pour le moment.")
        if not li.can_publish(acc):
            raise Fail("scope_missing", li.ERROR_MESSAGES["scope_missing"])
        o = t.options or {}
        await release_connection(db)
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
