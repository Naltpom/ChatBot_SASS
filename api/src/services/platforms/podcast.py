"""Adaptateur Podcast : le compte est une émission (CmPodcastShow) dont cm sert lui-même le flux RSS.

Connexion par formulaire (POST /api/cm/podcasts), sans OAuth ni jeton ; déconnexion et reconnexion par
routers/cm_podcast.py. Une cible « podcast » d'une publication vidéo ou audio devient, à son heure, un épisode de
l'émission : son tiré de la vidéo du post, ou son MP3 / M4A gardé tel quel, textes des options de la cible (repli :
titre et légende du post). L'épisode entre dans le flux dès que son son est prêt (services/cm_podcast.py) ; le suivi
passe alors la cible en PUBLISHED. Chiffres : écoutes comptées par cm (services/cm_podcast_stats.py), rangées dans
`views`. Ni boîte de réception, ni messages privés, ni mots-clés.

cm_jobs et cm_service sont importés dans les fonctions (cycles d'import).
"""
from typing import Any, Optional

from sqlalchemy import delete, func, select

from src.core.time import utcnow
from src.models.cm import T_FAILED, T_PUBLISHED, T_PUBLISHING, T_SCHEDULED, CmVideo
from src.models.cm_podcast import CmPodcastEpisode, CmPodcastShow
from src.services import cm_podcast as pod
from src.services import cm_podcast_stats as listens
from src.services.platforms.base import Fail, PlatformAdapter, bad

VIDEO_MIME = ("video/mp4", "video/quicktime", "video/webm")
MIN_DURATION_SEC = 1
NUMBER_MAX = 100_000
NO_COMMENTS = "Un podcast n'a pas de commentaires : rien à lire ni à répondre dans Chapote."


def public_url(show: CmPodcastShow) -> str:
    """Lien « voir » d'un épisode publié : l'émission sur la première plateforme où elle est inscrite, sinon son flux.
    Jamais le fichier audio : l'ouvrir compterait une écoute."""
    listings = show.listings or {}
    return next((listings[d] for d in pod.DIRECTORIES if listings.get(d)), None) or pod.feed_url(show.slug)


def _number(value, message: str) -> Optional[int]:
    if value is None or value == "":
        return None
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= NUMBER_MAX:
        raise bad(message)
    return value


def _text(value, fallback: str, maximum: int, too_long: str, not_text: str) -> str:
    if value is not None and not isinstance(value, str):
        raise bad(not_text)
    text = (value or "").strip()
    if not text:
        return fallback.strip()[:maximum].strip()
    if len(text) > maximum:
        raise bad(too_long)
    return text


async def check_audio_file(path: str) -> tuple[Optional[str], Optional[float], Optional[str]]:
    """(type MIME gardé, durée, None) d'un son reçu, sinon (None, None, message du refus)."""
    try:
        info = await pod.probe_audio(path)
    except pod.PodcastError as e:
        return None, None, e.message
    mime = pod.kept_mime(info)
    if mime is None:
        return None, None, "Son refusé : MP3 ou M4A attendu."
    if info["duration"] < MIN_DURATION_SEC:
        return None, None, "Podcast : son trop court pour un épisode."
    return mime, info["duration"], None


class Adapter(PlatformAdapter):
    name = "podcast"
    text_option = "description"
    title_option = "title"
    label = "Podcast"
    account_label = "Émission"
    access_label = "Cette émission"
    ext_key = "slug"
    name_cols = ("title", "slug")
    model = CmPodcastShow
    service = pod
    kinds = ("video", "audio")
    error_name = "PodcastError"
    stats_metrics = ("views",)
    manual_switch = False

    # ---- Affichage ---------------------------------------------------------------------------------------
    def account_name(self, acc) -> Optional[str]:
        return acc.title

    def slug_handle(self, acc) -> str:
        return acc.slug

    def avatar(self, acc) -> Optional[str]:
        return pod.show_image_url(acc)

    def embed_url(self, video) -> Optional[str]:
        return None

    # ---- État du compte ----------------------------------------------------------------------------------
    def stats_available(self, acc) -> bool:
        return True

    def can_publish(self, acc) -> bool:
        return True

    def view_extras(self, acc) -> dict[str, Any]:
        return {"feed_url": pod.feed_url(acc.slug)}

    # ---- Publication -------------------------------------------------------------------------------------
    def normalize_options(self, acc, options: dict, post_title: str, post_caption: str) -> dict:
        o = options or {}
        episode_type = o.get("episode_type") or "full"
        if episode_type not in pod.EPISODE_TYPES:
            raise bad("Podcast : type d'épisode inconnu (full, trailer ou bonus).")
        explicit = o.get("explicit")
        if explicit is not None and not isinstance(explicit, bool):
            raise bad("Podcast : « explicit » vaut true, false ou null.")
        too_long = f"Podcast : description de l'épisode trop longue ({pod.DESCRIPTION_MAX} caractères au plus)."
        return {
            "title": _text(o.get("title"), post_title or "", pod.TITLE_MAX,
                           f"Podcast : titre de l'épisode trop long ({pod.TITLE_MAX} caractères au plus).",
                           "Podcast : le titre de l'épisode est un texte."),
            "description": _text(o.get("description"), post_caption or post_title or "", pod.DESCRIPTION_MAX, too_long,
                                 "Podcast : la description de l'épisode est un texte."),
            "episode_number": _number(o.get("episode_number"),
                                      "Podcast : le numéro d'épisode est un nombre entier de 1 à 100 000."),
            "season_number": _number(o.get("season_number"),
                                     "Podcast : le numéro de saison est un nombre entier de 1 à 100 000."),
            "episode_type": episode_type,
            "explicit": explicit,
        }

    def check_video(self, acc, mime: str, duration: float, size: int) -> Optional[str]:
        # La piste son n'est connue qu'à la préparation : une vidéo muette fait échouer la cible avec son message.
        if mime not in VIDEO_MIME:
            return "Podcast : format non pris en charge (MP4, MOV ou WebM)."
        if duration < MIN_DURATION_SEC:
            return "Podcast : vidéo trop courte pour un épisode."
        return None

    async def dispatch(self, db, t, post) -> None:
        """Épisode de la cible (créé une seule fois, re-préparé par une relance), puis préparation du son en tâche de
        fond ; la cible reste PUBLISHING jusqu'à ce que le son soit prêt."""
        show = await db.get(CmPodcastShow, t.account_id)
        if show is None or show.revoked_at is not None:
            raise Fail("account_removed", "Cette émission a été déconnectée.")
        ep, start = await pod.episode_for_target(db, t, post, show)
        if ep.deleted_at is not None:
            raise Fail("episode_removed", "L'épisode a été retiré du flux.")
        t.status = T_PUBLISHING
        await db.commit()
        if start:
            pod.start_processing(ep.id)

    async def follow(self, db, t, post, now) -> None:
        """Son prêt : PUBLISHED. Préparation interrompue (redémarrage) : la cible repart à l'envoi, qui re-prépare le
        même épisode, tant qu'il reste des essais ; ensuite, ou sur une autre erreur : FAILED avec son message."""
        from src.services import cm_jobs
        ep = await pod.episode_of_target(db, t.id)
        status, code, message = pod.target_state(ep, now)
        if code == pod.INTERRUPTED and (t.attempts or 0) < cm_jobs.MAX_ATTEMPTS:
            t.status = T_SCHEDULED
        elif status == T_FAILED:
            cm_jobs.fail_target(t, code, message)
        elif status == T_PUBLISHED:
            show = await db.get(CmPodcastShow, ep.show_id)
            t.external_id = ep.guid
            t.url = public_url(show)
            t.published_at = t.published_at or ep.publish_at
            await cm_jobs._record_published(db, t, post)

    # ---- Statistiques ------------------------------------------------------------------------------------
    async def sync_stats(self, db, acc, full: bool = False):
        """Écoutes comptées : `views` de chaque épisode du flux et total de l'émission (`full` sans effet). Un épisode
        retiré du flux perd sa ligne, comme une vidéo supprimée ; un épisode dépublié garde la sienne et son
        historique, sans compter dans le total."""
        from src.services import cm_service as cm
        counted = await listens.listens_by_episode(db, acc.id)
        now = utcnow()
        episodes = (await db.execute(select(CmPodcastEpisode).where(CmPodcastEpisode.show_id == acc.id))).scalars().all()
        published = [ep for ep in episodes if ep.deleted_at is None and pod.in_feed(ep, now)]
        withdrawn = [ep.guid for ep in episodes if ep.deleted_at is not None]
        url = public_url(acc)
        if withdrawn:
            await db.execute(delete(CmVideo).where(CmVideo.platform == self.name, CmVideo.account_id == acc.id,
                                                   CmVideo.external_id.in_(withdrawn)))
        for ep in published:
            await cm.upsert_video(db, self.name, acc.id, ep.guid, title=ep.title, url=url,
                                  thumbnail_url=pod.episode_image_url(acc, ep) or pod.show_image_url(acc),
                                  published_at=ep.publish_at, duration_sec=ep.duration_sec, views=counted.get(ep.id, 0))
        row = await cm.save_snapshot(db, self.name, acc.id, views=sum(counted.get(ep.id, 0) for ep in published),
                                     videos=len(published))
        await db.commit()
        return row

    # ---- Jetons ------------------------------------------------------------------------------------------
    async def valid_token(self, db, acc) -> str:
        return ""

    # ---- Boîte de réception ------------------------------------------------------------------------------
    def inbox_capabilities(self, acc) -> dict[str, Any]:
        return {"read": False, "reply": False, "hide": False, "private_reply": False, "messages": False,
                "source": None, "notice": NO_COMMENTS}

    # ---- Divers ------------------------------------------------------------------------------------------
    def own_ids(self, acc) -> tuple[set, set]:
        return set(), set()

    async def hosted_files(self, db, acc) -> list[str]:
        return await pod.show_files(db, acc)

    def remove_hosted(self, acc_id: int, paths: list[str]) -> None:
        pod.remove_files(acc_id, paths)

    async def hosted_counts(self, db, acc) -> dict[str, int]:
        episodes = (await db.execute(select(func.count()).select_from(CmPodcastEpisode).where(
            CmPodcastEpisode.show_id == acc.id, CmPodcastEpisode.deleted_at.is_(None)))).scalar() or 0
        return {"episodes": episodes, "files": len(await pod.show_files(db, acc))}

    def assistant_draft_options(self, o: dict, kids: Optional[bool], ai: Optional[bool]) -> dict:
        return {k: o[k] for k in ("title", "description", "episode_number", "season_number", "episode_type") if k in o}
