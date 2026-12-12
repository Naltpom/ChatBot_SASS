"""Adaptateur Threads : ce qui distingue Threads des autres plateformes de Chapote CM.

Textes, images, vidéos, carrousels (2 à 20 éléments), sondages (texte et 2 à 4 choix), textes longs (texte et
jusqu'à 10 000 caractères joints) et fils (premier post et 1 à 10 suites publiées en réponse) ; réponses sous les
publications (lire, répondre, masquer) ; rappels Meta (désautorisation, suppression des données) vérifiés avec la clé
de l'app Threads.

Client Meta (`threads_service`, sur meta_graph) appelé par attribut de module : les tests remplacent
meta_graph._transport (et peuvent remplacer n'importe quel `th.*`). cm_service, cm_jobs et cm_inbox sont importés
dans les fonctions (cycles d'import) et leurs valeurs (CONTAINER_TIMEOUT, DISPATCHING_TIMEOUT, fail_target…) relues
au moment de l'appel. Journalisation : logger `src.services.cm_jobs` ; jamais de jeton (seulement `e.log_ref()`).
"""
import logging
import re
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import select, update
from sqlalchemy.orm.attributes import set_committed_value

from src.core.time import utcnow
from src.models.cm import (POST_KIND_CAROUSEL, POST_KIND_IMAGE, POST_KIND_LONG_TEXT, POST_KIND_POLL, POST_KIND_TEXT,
                           POST_KIND_THREAD, POST_KIND_VIDEO, T_PUBLISHING, CmTarget, ThreadsAccount)
from src.services import threads_service as th
from src.services.platforms import options as opt
from src.services.platforms.base import Fail, PlatformAdapter, _bool, _link, _slugify, _with_hashtags, bad, meta_fail

# Même logger que l'ancien code d'envoi et de suivi (cm_jobs) : mêmes lignes de journal, même filtrage.
_jobs_logger = logging.getLogger("src.services.cm_jobs")


def threads_len(text: str) -> int:
    """Longueur comptée par Threads : un emoji compte pour sa longueur en UTF-8."""
    return sum(len(c.encode("utf-8")) if ord(c) > 0xFFFF or 0x2600 <= ord(c) <= 0x27BF else 1 for c in text or "")


def _poll_choices_schema() -> dict:
    schema = opt.texts("Choix du sondage", "Poll choices", th.POLL_CHOICE_MAX)
    schema["items"] |= {"title": f"Choix ({th.POLL_CHOICE_MAX} octets UTF-8 au plus)",
                        "title_en": f"Choice ({th.POLL_CHOICE_MAX} UTF-8 bytes at most)"}
    return schema


def _too_many_links(text: str) -> bool:
    return len(set(re.findall(r"https?://\S+", text))) > th.LINKS_MAX


def _th_item(c: dict) -> dict:
    """Réponse de l'API Threads -> élément de cm_inbox.upsert (ancien cm_inbox._th_item)."""
    return {"id": c.get("id"), "text": c.get("text"), "username": c.get("username"), "timestamp": c.get("timestamp")}


def _share_to_ig(acc: ThreadsAccount, o: dict) -> bool:
    """Story Instagram demandée et permise (sinon publication Threads seule, signalée après coup)."""
    return bool(o.get("crossreshare_to_ig")) and th.can_share_to_instagram(acc)


def _share_to_ig_notice(t, acc: ThreadsAccount, status: Optional[str]) -> None:
    """Remarque non bloquante sur la story Instagram ; le statut de Threads est gardé dans les options."""
    o = t.options or {}
    if not o.get("crossreshare_to_ig"):
        return
    if not th.can_share_to_instagram(acc):
        t.notice = th.ERROR_MESSAGES["share_ig_scope"]
        return
    if status:
        t.options = {**o, "crossreshare_to_ig_status": status}
    if status and status != "SUCCESS":
        t.notice = th.ERROR_MESSAGES["share_ig_failed"]


async def _threads_carousel(db, t, acc: ThreadsAccount, now) -> None:
    """Carrousel : quand tous les éléments sont prêts, création du conteneur CAROUSEL (suivi ensuite comme les autres)."""
    from src.services import cm_jobs
    o = t.options or {}
    token = await th.valid_token(db, acc)
    states = [(await th.container_status(token, c)) for c in o.get("children") or []]
    if any(st.get("status") in ("ERROR", "EXPIRED") for st in states):
        bad_state = next(st for st in states if st.get("status") in ("ERROR", "EXPIRED"))
        cm_jobs.fail_target(t, "container_error", th.ERROR_MESSAGES["container_error"]
                            + (f" ({bad_state.get('error_message')})" if bad_state.get("error_message") else ""))
        return
    if not all(st.get("status") == "FINISHED" for st in states):
        if now - t.updated_at > cm_jobs.CONTAINER_TIMEOUT:
            cm_jobs.fail_target(t, "container_timeout", th.ERROR_MESSAGES["container_timeout"])
        return
    t.ig_container_id = await th.create_container(
        token, acc.threads_user_id, media_type="CAROUSEL", children=list(o["children"]), text=o.get("text") or "",
        reply_control=o.get("reply_control"), topic_tag=o.get("topic_tag"), crossreshare_to_ig=_share_to_ig(acc, o))


async def _claim_container(db, t, container: str) -> bool:
    """Prend la publication du conteneur `container` en avançant updated_at (commité aussitôt), seulement si la
    cible est encore celle lue : de deux suivis concurrents du même fil, un seul publie chaque post ; l'autre, à
    l'état périmé, n'y touche pas. Le conteneur reste en base jusqu'à l'enregistrement du post publié : après une
    coupure, Meta le dit PUBLISHED et le fil s'arrête là sans republier. updated_at est l'instant du dernier
    changement du fil (prise d'un conteneur, post publié) : CONTAINER_TIMEOUT mesure l'attente depuis ce
    changement."""
    now = utcnow()
    res = await db.execute(update(CmTarget).where(CmTarget.id == t.id, CmTarget.ig_container_id == container,
                                                  CmTarget.status == T_PUBLISHING,
                                                  CmTarget.updated_at == t.updated_at)
                           .values(updated_at=now)
                           .execution_options(synchronize_session=False))
    if res.rowcount != 1:
        return False
    set_committed_value(t, "updated_at", now)
    await db.commit()
    return True


async def _attach_container(db, t, container: str) -> None:
    """Rattache la suite créée seulement si la cible n'a toujours pas de conteneur et n'a pas changé depuis sa
    lecture : un suivi périmé n'attache pas une suite en double. updated_at reste tel quel : il mesure l'attente de
    la suite en cours (CONTAINER_TIMEOUT)."""
    res = await db.execute(update(CmTarget).where(CmTarget.id == t.id, CmTarget.ig_container_id.is_(None),
                                                  CmTarget.status == T_PUBLISHING,
                                                  CmTarget.updated_at == t.updated_at)
                           .values(ig_container_id=container, updated_at=CmTarget.updated_at)
                           .execution_options(synchronize_session=False))
    if res.rowcount == 1:
        set_committed_value(t, "ig_container_id", container)
        await db.commit()


async def _thread_next(db, t, acc: ThreadsAccount, token: str) -> None:
    """Conteneur de la suite suivante du fil, en réponse au dernier post publié (publié par un prochain suivi)."""
    o = t.options or {}
    done = o["thread_published"]
    container = await th.create_container(token, acc.threads_user_id, media_type="TEXT",
                                          text=o["thread"][len(done) - 1], reply_to_id=done[-1],
                                          reply_control=o.get("reply_control"))
    await _attach_container(db, t, container)


async def _thread_incomplete(db, t, post, published: int, reason: str) -> None:
    """Fil arrêté après au moins un post en ligne : publié avec une remarque, sans nouvel essai qui republierait le
    début."""
    from src.services import cm_jobs
    total = 1 + len((t.options or {}).get("thread") or [])
    message = (f"Threads : fil incomplet ({published} sur {total}) : les suites restantes n'ont pas été publiées. "
               f"{reason}")
    t.notice = f"{t.notice} {message}" if t.notice else message
    t.ig_container_id = None
    await cm_jobs._record_published(db, t, post)


class Adapter(PlatformAdapter):
    name = "threads"
    text_option = "text"
    label = "Threads"
    account_label = "Profil Threads"
    access_label = "Ce profil Threads"
    ext_key = "threads_user_id"
    name_cols = ("username", "name", "threads_user_id")
    model = ThreadsAccount
    service = th
    kinds = ("video", "image", "text", "carousel", "poll", "long_text", "thread")
    reusable_options = ("reply_control", "crossreshare_to_ig")
    carousel_max = th.CAROUSEL_MAX
    error_name = "ThreadsError"

    oauth_state_scope = "threads_oauth"
    pulls_media = True
    clears_token_on_invalid = True
    # Par vidéo (scope insights) : comments = réponses ; shares = reposts + citations + partages ; pas de saves.
    stats_metrics = ("followers", "views", "likes", "comments", "shares")
    meta_user_attr = "threads_user_id"
    deletion_subject = "profil Threads"
    inbox_rank = 2
    inbox_sync_every = timedelta(minutes=10)
    inbox_reconnect_conflict = True
    reply_max = th.TEXT_MAX
    oauth_unavailable_message = "La connexion Threads n'est pas encore disponible (configuration Meta en cours)."
    oauth_too_many_message = "Trop de tentatives de connexion Threads. Réessayez dans une heure."
    oauth_bad_state_message = "Lien de connexion Threads invalide ou expiré : relancez « Connecter Threads »."
    oauth_incomplete_message = "Réponse Threads incomplète : réessayez."

    # ---- Affichage ---------------------------------------------------------------------------------------
    def account_name(self, acc) -> Optional[str]:
        # Ancienne branche « sinon » de cm_service.account_name (commune à Instagram et Threads).
        return f"@{acc.username}" if acc.username else acc.name

    def slug_handle(self, acc) -> str:
        return acc.username or _slugify(acc.name or "")

    def avatar(self, acc) -> Optional[str]:
        return acc.profile_picture_url

    def profile_url(self, author: Optional[str]) -> Optional[str]:
        return f"https://www.threads.com/@{author}" if author else None

    # ---- État du compte ----------------------------------------------------------------------------------
    def stats_available(self, acc) -> bool:
        return th.has_scope(acc, th.SCOPE_BASIC)

    def can_publish(self, acc) -> bool:
        return th.is_enabled() and th.can_publish(acc)

    def missing_scopes(self, acc) -> list[str]:
        return th.missing_scopes(acc)

    def view_extras(self, acc) -> dict[str, Any]:
        return {"username": acc.username, "missing_scopes": th.missing_scopes(acc)}

    # ---- Publication -------------------------------------------------------------------------------------
    def normalize_options(self, acc, options: dict, post_title: str, post_caption: str) -> dict:
        o = options or {}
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
        alt = str(o.get("alt_text") or "").strip()[:1000] or None
        choices = o.get("poll_choices")
        if choices is not None:
            if not isinstance(choices, list) or not all(isinstance(c, str) for c in choices):
                raise bad("Threads : les choix du sondage sont une liste de textes.")
            choices = [c.strip() for c in choices]
        long_text = o.get("long_text")
        if long_text is not None:
            if not isinstance(long_text, str):
                raise bad("Threads : le texte long doit être un texte.")
            long_text = long_text.strip()
        suites = o.get("thread")
        if suites is not None:
            if not isinstance(suites, list) or not all(isinstance(s, str) for s in suites):
                raise bad("Threads : les suites du fil sont une liste de textes.")
            suites = [s.strip() for s in suites]
            # Chaque suite est un post distinct : la limite de liens s'applique à chacune, pas au fil entier.
            if any(_too_many_links(s) for s in suites):
                raise bad(f"Threads : {th.LINKS_MAX} liens au plus dans chaque suite du fil.")
        # Limite Meta lue comme commune au texte et au texte long : on compte leurs liens ensemble, par prudence.
        urls = set(re.findall(r"https?://\S+", text + "\n" + (long_text or "")))
        if len(urls | ({link} if link else set())) > th.LINKS_MAX:
            raise bad(f"Threads : {th.LINKS_MAX} liens au plus par publication.")
        return {"text": text, "reply_control": reply_control, "topic_tag": topic or None, "link": link, "alt_text": alt,
                "crossreshare_to_ig": _bool(o.get("crossreshare_to_ig")),
                **({"poll_choices": choices} if choices is not None else {}),
                **({"long_text": long_text} if long_text is not None else {}),
                **({"thread": suites} if suites is not None else {})}

    def kind_refused(self, acc, kind: str, options: dict) -> Optional[str]:
        """Sondage : 2 à 4 choix de 1 à 25 octets UTF-8 et un texte ; texte long : 1 à 10 000 caractères joints et un
        texte ; fil : un premier post et 1 à 10 suites de 500 caractères ; ni lien ni texte alternatif sur l'un ou
        l'autre. Choix de sondage, texte long et suites refusés sur les autres natures."""
        o = options or {}
        if kind != POST_KIND_POLL and o.get("poll_choices") is not None:
            return "Threads : les choix de sondage ne vont que sur un sondage."
        if kind != POST_KIND_LONG_TEXT and o.get("long_text") is not None:
            return "Threads : le texte long ne va que sur une publication « texte long »."
        if kind != POST_KIND_THREAD and o.get("thread") is not None:
            return "Threads : les suites ne vont que sur un fil."
        if kind == POST_KIND_POLL:
            return self._poll_refused(o)
        if kind == POST_KIND_LONG_TEXT:
            return self._long_text_refused(o)
        if kind == POST_KIND_THREAD:
            return self._thread_refused(o)
        return None

    def _poll_refused(self, o: dict) -> Optional[str]:
        choices = o.get("poll_choices") or []
        if not th.POLL_CHOICES_MIN <= len(choices) <= th.POLL_CHOICES_MAX:
            return f"Threads : un sondage compte de {th.POLL_CHOICES_MIN} à {th.POLL_CHOICES_MAX} choix."
        if any(not c for c in choices):
            return "Threads : un choix du sondage est vide."
        # Threads compte les choix en octets UTF-8, pas en caractères comme le texte ; surrogatepass : un demi-emoji
        # isolé reçu en JSON compte 3, comme dans shared/cm-core, au lieu de lever une erreur.
        if any(len(c.encode("utf-8", "surrogatepass")) > th.POLL_CHOICE_MAX for c in choices):
            return (f"Threads : choix du sondage trop long ({th.POLL_CHOICE_MAX} octets maximum : é, à comptent 2, "
                    "’ 3, un emoji 4 ou plus).")
        if not o.get("text"):
            return "Threads : écrivez la question du sondage."
        if o.get("link"):
            return "Threads : pas de lien joint à un sondage."
        if o.get("alt_text"):
            return "Threads : pas de texte alternatif sur un sondage."
        return None

    def _long_text_refused(self, o: dict) -> Optional[str]:
        long_text = o.get("long_text") or ""
        if not long_text:
            return "Threads : écrivez le texte long."
        if threads_len(long_text) > th.LONG_TEXT_MAX:
            return (f"Threads : texte long trop long ({th.LONG_TEXT_MAX} caractères maximum, un emoji compte pour "
                    "plusieurs).")
        if not o.get("text"):
            return "Threads : écrivez le texte affiché au-dessus du texte long."
        if o.get("link"):
            return "Threads : pas de lien joint à un texte long."
        if o.get("alt_text"):
            return "Threads : pas de texte alternatif sur un texte long."
        return None

    def _thread_refused(self, o: dict) -> Optional[str]:
        suites = o.get("thread") or []
        if not 1 <= len(suites) <= th.THREAD_MAX:
            return f"Threads : un fil compte de 1 à {th.THREAD_MAX} suites."
        if any(not s for s in suites):
            return "Threads : une suite du fil est vide."
        if any(threads_len(s) > th.TEXT_MAX for s in suites):
            return (f"Threads : suite du fil trop longue ({th.TEXT_MAX} caractères maximum, un emoji compte pour "
                    "plusieurs).")
        if any(_too_many_links(s) for s in suites):
            return f"Threads : {th.LINKS_MAX} liens au plus dans chaque suite du fil."
        if not o.get("text"):
            return "Threads : écrivez le premier post du fil."
        if o.get("link"):
            return "Threads : pas de lien joint à un fil."
        if o.get("alt_text"):
            return "Threads : pas de texte alternatif sur un fil."
        return None

    def options_schema(self, kind: str) -> dict:
        return opt.assemble(kind, self.kinds, {
            "text": opt.text("Texte Threads", "Threads text", th.TEXT_MAX),
            "reply_control": opt.choice("Qui peut répondre", "Who can reply", (
                ("everyone", "Tout le monde", "Everyone"), ("followers_only", "Vos abonnés", "Your followers"),
                ("accounts_you_follow", "Les profils que vous suivez", "Profiles you follow"),
                ("mentioned_only", "Les profils mentionnés", "Mentioned profiles"),
                ("parent_post_author_only", "Personne (vous seul)", "Nobody (only you)")), "everyone"),
            # Un « # » de tête en plus des 50 caractères : normalize_options le retire avant de compter.
            "topic_tag": opt.text("Sujet", "Topic", 51),
            "link": opt.text("Lien", "Link"),
            "alt_text": opt.text("Texte alternatif", "Alt text", 1000),
            "crossreshare_to_ig": opt.flag("Partager aussi en story Instagram", "Also share as an Instagram story",
                                           False),
            # maxLength compte des caractères (JSON Schema) ; le titre de chaque choix donne la limite de Threads, en octets.
            "poll_choices": _poll_choices_schema(),
            "long_text": opt.text("Texte long", "Long text", th.LONG_TEXT_MAX),
            "thread": opt.texts("Suites du fil", "Thread replies", th.TEXT_MAX),
        }, required=("poll_choices", "long_text", "thread"), only={
            "link": (POST_KIND_TEXT,), "alt_text": (POST_KIND_IMAGE, POST_KIND_VIDEO),
            "poll_choices": (POST_KIND_POLL,), "long_text": (POST_KIND_LONG_TEXT,), "thread": (POST_KIND_THREAD,)})

    def check_video(self, acc, mime: str, duration: float, size: int) -> Optional[str]:
        if mime not in th.ALLOWED_MIME:
            return "Threads : format non pris en charge (MP4 ou MOV)."
        if duration > th.MAX_DURATION_SEC:
            return f"Threads : vidéo trop longue ({int(duration)} s pour {th.MAX_DURATION_SEC // 60} min maximum)."
        if size > th.MAX_VIDEO_SIZE:
            return "Threads : vidéo trop volumineuse (1 Go maximum)."
        return None

    def check_image(self, mime: Optional[str], size: int) -> Optional[str]:
        if mime not in th.IMAGE_MIME:
            return "Threads : image au format JPEG ou PNG seulement."
        if size > th.MAX_IMAGE_SIZE:
            return "Threads : image trop lourde (8 Mo maximum)."
        return None

    def image_max_bytes(self) -> Optional[int]:
        return th.MAX_IMAGE_SIZE

    def check_text_post(self, options: dict) -> Optional[str]:
        # Publication sans fichier (natures de TEXT_POST_KINDS) : options déjà normalisées.
        if not options.get("text"):
            return "Threads : écrivez le texte de la publication."
        return None

    async def dispatch(self, db, t, post) -> None:
        """Conteneur TEXT / IMAGE / VIDEO avec le lien signé (publié par le suivi quand il est prêt) ; sondage :
        conteneur TEXT avec poll_attachment ; texte long : conteneur TEXT avec text_attachment ; fil : conteneur TEXT
        du premier post (les suites sont créées par le suivi) ; carrousel : conteneurs des éléments d'abord (CAROUSEL
        créé par le suivi)."""
        from src.services import cm_service as cm
        acc = await db.get(ThreadsAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            raise Fail("account_removed", "Ce profil Threads a été déconnecté.")
        if not th.is_enabled():
            raise Fail("disabled", "La connexion Threads n'est pas disponible pour le moment.")
        if not th.can_publish(acc):
            raise Fail("scope_missing", th.ERROR_MESSAGES["scope_missing"])
        o = t.options or {}
        if post.kind in (POST_KIND_POLL, POST_KIND_LONG_TEXT, POST_KIND_THREAD) and \
                (err := self.kind_refused(acc, post.kind, o)):
            raise Fail(f"{post.kind}_invalid", err)
        try:
            token = await th.valid_token(db, acc)
            try:
                quota = await th.publishing_quota(token, acc.threads_user_id)
            except th.ThreadsError as e:
                if e.code == "invalid_token":
                    raise
                quota = None
            if quota and quota[0] >= quota[1]:
                raise Fail("publish_limit", th.ERROR_MESSAGES["publish_limit"])
            t.status = T_PUBLISHING
            await db.commit()
            common = {"text": o.get("text") or "", "reply_control": o.get("reply_control"),
                      "topic_tag": o.get("topic_tag"), "crossreshare_to_ig": _share_to_ig(acc, o)}
            if post.kind == POST_KIND_TEXT:
                container = await th.create_container(token, acc.threads_user_id, media_type="TEXT",
                                                      link_attachment=o.get("link"), **common)
            elif post.kind == POST_KIND_POLL:
                container = await th.create_container(token, acc.threads_user_id, media_type="TEXT",
                                                      poll_attachment=o.get("poll_choices"), **common)
            elif post.kind == POST_KIND_LONG_TEXT:
                container = await th.create_container(token, acc.threads_user_id, media_type="TEXT",
                                                      text_attachment=o.get("long_text"), **common)
            elif post.kind == POST_KIND_THREAD:
                t.options = {k: v for k, v in o.items() if k != "thread_published"}
                container = await th.create_container(token, acc.threads_user_id, media_type="TEXT", **common)
            elif post.kind == POST_KIND_IMAGE:
                container = await th.create_container(token, acc.threads_user_id, media_type="IMAGE",
                                                      image_url=cm.media_url(t, post.mime_type, path=post.media_path),
                                                      alt_text=o.get("alt_text"), **common)
            elif post.kind == POST_KIND_CAROUSEL:
                # Éléments d'abord (2 à 20) ; le conteneur CAROUSEL est créé par le suivi quand ils sont tous prêts.
                children = []
                for i, it in enumerate(post.items or []):
                    image = (it.get("mime") or "").startswith("image/")
                    children.append(await th.create_container(
                        token, acc.threads_user_id, media_type="IMAGE" if image else "VIDEO", carousel_item=True,
                        image_url=cm.media_url(t, it.get("mime"), i, path=it.get("path")) if image else None,
                        video_url=None if image else cm.media_url(t, it.get("mime"), i, path=it.get("path"))))
                t.options = {**o, "children": children}
                if t.notice and "Nouvel essai automatique" in t.notice:
                    t.notice = None
                await db.commit()
                return
            else:
                container = await th.create_container(token, acc.threads_user_id, media_type="VIDEO",
                                                      video_url=cm.media_url(t, post.mime_type, path=post.media_path),
                                                      alt_text=o.get("alt_text"), **common)
        except th.ReconnectRequired:
            raise Fail("reconnect_required", th.ERROR_MESSAGES["invalid_token"])
        except th.ThreadsError as e:
            _jobs_logger.info("cm : envoi Threads de la cible %s refusé (%s)", t.id, e.log_ref())
            raise meta_fail("threads", acc.id, e)
        t.ig_container_id = container
        if t.notice and "Nouvel essai automatique" in t.notice:
            t.notice = None
        await db.commit()

    async def follow(self, db, t, post, now) -> None:
        """Statut du conteneur puis publication (follow_target commite après). Fil : chaque post publié est commité
        aussitôt, la suivante part en réponse et la cible reste PUBLISHING jusqu'à la dernière ; un échec après le
        premier post publie la cible avec une remarque, jamais d'échec qui ferait republier le début du fil."""
        from src.services import cm_jobs
        o = t.options or {}
        if not t.ig_container_id and o.get("children"):
            acc = await db.get(ThreadsAccount, t.account_id)
            if acc is None or acc.revoked_at is not None:
                cm_jobs.fail_target(t, "account_removed", "Ce profil Threads a été déconnecté.")
                return
            try:
                await _threads_carousel(db, t, acc, now)
            except th.ReconnectRequired:
                cm_jobs.fail_target(t, "reconnect_required", th.ERROR_MESSAGES["invalid_token"])
            except th.ThreadsError as e:
                if e.code == "invalid_token":
                    acc.needs_reconnect = True
                    cm_jobs.fail_target(t, e.code, e.describe())
                elif not e.transient:
                    cm_jobs.fail_target(t, e.code, e.describe())
            return
        thread = post is not None and post.kind == POST_KIND_THREAD
        done = list(o.get("thread_published") or []) if thread else []

        async def stop(code: str, message: str, reason: Optional[str] = None) -> None:
            if done:
                await _thread_incomplete(db, t, post, len(done), reason or message)
            else:
                cm_jobs.fail_target(t, code, message)

        if not t.ig_container_id and not done:
            if now - t.updated_at > cm_jobs.DISPATCHING_TIMEOUT:
                cm_jobs.fail_target(t, "container_missing", "L'envoi à Threads a été interrompu. Réessayez.")
            return
        acc = await db.get(ThreadsAccount, t.account_id)
        if acc is None or acc.revoked_at is not None:
            await stop("account_removed", "Ce profil Threads a été déconnecté.")
            return
        try:
            token = await th.valid_token(db, acc)
            if not t.ig_container_id:
                if len(done) > len(o.get("thread") or []):
                    await cm_jobs._record_published(db, t, post)
                elif now - t.updated_at > cm_jobs.CONTAINER_TIMEOUT:
                    await stop("container_timeout", th.ERROR_MESSAGES["container_timeout"],
                               "Threads n'a pas accepté la suite suivante dans l'heure.")
                else:
                    await _thread_next(db, t, acc, token)
                return
            st = await th.container_status(token, t.ig_container_id)
            code = st.get("status")
            container = t.ig_container_id
            if thread and code in ("FINISHED", "PUBLISHED") and not await _claim_container(db, t, container):
                return
            if code == "FINISHED":
                res = await th.publish(token, acc.threads_user_id, container)
                media_id = res["id"]
                if not done:
                    t.external_id = media_id
                    _share_to_ig_notice(t, acc, res.get("crossreshare_to_ig_status"))
                    try:
                        t.url = (await th.media_info(token, media_id)).get("permalink")
                    except th.ThreadsError:
                        pass
                if thread:
                    done.append(media_id)
                    t.options = {**(t.options or {}), "thread_published": list(done)}
                    t.ig_container_id = None
                    # Le post est en ligne : on le garde avant tout autre appel, pour ne jamais le republier.
                    await db.commit()
                    if len(done) <= len(o.get("thread") or []):
                        await _thread_next(db, t, acc, token)
                        return
                await cm_jobs._record_published(db, t, post)
            elif code == "PUBLISHED":
                # Post publié sans identifiant connu : impossible d'y répondre, le fil s'arrête là.
                if thread and len(done) < len(o.get("thread") or []):
                    await _thread_incomplete(db, t, post, len(done) + 1,
                                             "Threads n'a pas rendu l'identifiant du dernier post publié.")
                else:
                    await cm_jobs._record_published(db, t, post)
            elif code == "ERROR":
                detail = f" ({st.get('error_message')})" if st.get("error_message") else ""
                await stop("container_error", th.ERROR_MESSAGES["container_error"] + detail,
                           f"Threads a refusé la suite suivante{detail}.")
            elif code == "EXPIRED":
                await stop("container_expired", th.ERROR_MESSAGES["container_expired"],
                           "Threads a abandonné la suite suivante.")
            elif now - t.updated_at > cm_jobs.CONTAINER_TIMEOUT:
                await stop("container_timeout", th.ERROR_MESSAGES["container_timeout"],
                           "Threads n'a pas traité la suite suivante dans l'heure.")
        except th.ReconnectRequired:
            await stop("reconnect_required", th.ERROR_MESSAGES["invalid_token"])
        except th.ThreadsError as e:
            if e.code == "invalid_token":
                acc.needs_reconnect = True
                await stop(e.code, e.describe())
            elif not e.transient and e.code != "network":
                await stop(e.code, e.describe())
            else:
                _jobs_logger.info("cm : suivi Threads de la cible %s en attente (%s)", t.id, e.log_ref())

    # ---- Statistiques ------------------------------------------------------------------------------------
    async def sync_stats(self, db, acc, full: bool = False):
        """Ancien cm_service._sync_threads : profil, publications récentes (sans les reposts), chiffres détaillés
        par tournées (cm_service._insight_pick), abonnés ; rend le relevé du jour (commité)."""
        from src.services import cm_service as cm
        token = await th.valid_token(db, acc)
        prof = await th.profile(token)
        acc.username = prof.get("username") or acc.username
        acc.name = prof.get("name") or acc.name
        acc.profile_picture_url = prof.get("threads_profile_picture_url") or acc.profile_picture_url
        media = [m for m in await th.recent_media(token, acc.threads_user_id, limit=100)
                 if m.get("id") and m.get("media_type") != "REPOST_FACADE"]
        known = await cm._known_videos(db, "threads", acc.id)
        pick = cm._insight_pick(media, known, full) if th.has_scope(acc, th.SCOPE_INSIGHTS) else set()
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
            v, lk = cm._num(ins.get("views")), cm._num(ins.get("likes"))
            views_total.append(v if v is not None else (old.views if old else None))
            likes_total.append(lk if lk is not None else (old.likes if old else None))
            await cm.upsert_video(db, "threads", acc.id, str(m["id"]), title=m.get("text"), url=m.get("permalink"),
                                  thumbnail_url=m.get("thumbnail_url"), published_at=cm._parse_time(m.get("timestamp")),
                                  views=v, likes=lk, comments=cm._num(ins.get("replies")),
                                  shares=cm._sum([cm._num(ins.get("reposts")), cm._num(ins.get("quotes")),
                                                  cm._num(ins.get("shares"))])
                                  if ins else None)
        followers = None
        if th.has_scope(acc, th.SCOPE_INSIGHTS):
            try:
                followers = await th.followers(token, acc.threads_user_id)
            except th.ThreadsError as e:
                if e.code == "invalid_token":
                    raise
        row = await cm.save_snapshot(db, "threads", acc.id, followers=followers, views=cm._sum(views_total),
                                     likes=cm._sum(likes_total), videos=len(media))
        await db.commit()
        return row

    # ---- Jetons ------------------------------------------------------------------------------------------
    async def valid_token(self, db, acc) -> str:
        return await th.valid_token(db, acc)

    async def refresh_tokens_due(self, db) -> None:
        """Partie Threads de cm_jobs.refresh_instagram_tokens : même règle qu'Instagram (jeton de 60 jours)."""
        threads = (await db.execute(
            select(ThreadsAccount).where(ThreadsAccount.revoked_at.is_(None), ThreadsAccount.needs_reconnect.is_(False))
        )).scalars().all()
        for acc in threads:
            await th.refresh_if_due(db, acc)

    # ---- Divers (assistant, parcours) ---------------------------------------------------------------------
    def own_ids(self, acc) -> tuple[set, set]:
        # cm_discussion._own_ids : les réponses Threads n'ont que le pseudo (comme is_own_comment).
        if acc is None:
            return set(), set()
        return {str(acc.threads_user_id)} - {"None", ""}, {(acc.username or "").lower().lstrip("@")} - {""}

    def assistant_draft_options(self, o: dict, kids: Optional[bool], ai: Optional[bool]) -> dict:
        # cm_assistant_drafts._clean_options : clés connues du composer et de normalize_options (validées au
        # lancement). kids / ai : sans équivalent sur Threads.
        return {k: o[k] for k in ("text", "caption", "reply_control", "topic_tag", "crossreshare_to_ig") if k in o}

    # ---- Boîte de réception ------------------------------------------------------------------------------
    def inbox_capabilities(self, acc) -> dict[str, Any]:
        from src.services import cm_inbox
        r, m = th.has_scope(acc, th.SCOPE_READ_REPLIES), th.has_scope(acc, th.SCOPE_MANAGE_REPLIES)
        return {"read": r, "reply": m, "hide": m, "private_reply": False, "messages": False, "source": "api",
                "reconnect": not (r and m), "notice": None if r and m else cm_inbox.PENDING["reconnect_th"]}

    def is_own_comment(self, acc, row) -> bool:
        mine = (getattr(acc, "username", None) or "").lower()
        return bool(mine) and (row.author or "").lstrip("@").lower() == mine

    def inbox_pending_code(self, kind: Optional[str]) -> str:
        return "reconnect_th"

    async def sync_video_comments(self, db, acc, video, token: str, deep: bool = False) -> int:
        """Ancienne branche threads de cm_inbox._sync_video : réponses (et réponses aux réponses) d'une publication,
        première page ; `deep` : toutes les pages. Pas de commit."""
        from src.services import cm_inbox
        n = 0
        conv = await (th.conversation(token, video.external_id, max_items=th.CONVERSATION_MAX) if deep
                      else th.conversation(token, video.external_id))
        for c in conv:
            parent = str((c.get("replied_to") or {}).get("id") or "")
            row = await cm_inbox.upsert(db, acc, "threads", _th_item(c), media_id=video.external_id, title=video.title,
                                        url=video.url, parent=parent if parent and parent != video.external_id else None)
            if row is not None:
                if c.get("hide_status") == "HIDDEN" and row.status == "new":
                    row.status = "hidden"
                n += 1
        return n

    def reply_len(self, text: str) -> int:
        return threads_len(text)

    async def reply_comment(self, db, acc, c, text: str) -> None:
        token = await th.valid_token(db, acc)
        await th.reply(token, acc.threads_user_id, c.external_id, text or "")

    async def hide_comment(self, db, acc, c, hidden: bool) -> None:
        # act : jeton lu puis masquage (True) ; unhide : `th.hide_reply(await th.valid_token(...), …, False)`.
        token = await th.valid_token(db, acc)
        await th.hide_reply(token, c.external_id, hidden)

    # ---- Conformité Meta ---------------------------------------------------------------------------------
    def parse_signed_request(self, signed_request: str) -> Optional[dict]:
        # Vérifié avec la clé de l'app Threads (THREADS_APP_SECRET), jamais celle de l'app Facebook.
        return th.parse_signed_request(signed_request)

    def erase_profile(self, acc) -> None:
        acc.name = None
        acc.profile_picture_url = None

    def disconnect_warning(self, acc) -> Optional[str]:
        return ("Jetons supprimés de Chapote. Pour retirer aussi l'accès côté Threads : Paramètres "
                "> Compte > Autorisations de sites web, dans l'app Threads.")
