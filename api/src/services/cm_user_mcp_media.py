"""Outils d'envoi du MCP utilisateur : publication vidéo, image, story ou carrousel dont le fichier part de l'assistant
(liens d'envoi signés, morceaux posés par PUT) ou d'une adresse https publique que cm télécharge ; liens renouvelés ;
couverture depuis une adresse ; validation du fichier envoyé. Chaque outil appelle la route de l'app par le pont, qui
garde ses contrôles et ses messages (contrat : docs/CM_MCP_UTILISATEUR.md, « Outils d'envoi »).

Le stockage plein ne retire jamais rien sans accord : `confirm_rotation` part toujours, à false tant que l'assistant
ne donne pas les `candidate_ids` acceptés par la personne (sans ce champ, la route ferait la rotation seule). Aucune
adresse, signature ni texte ne va au journal : seulement `post:<id>`."""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, Field

from src.i18n import tr
from src.models.cm import POST_CANCELLED
from src.services import cm_post_download, cm_user_mcp_bridge, safe_fetch
from src.services import cm_service as cm
from src.services.cm_user_mcp import bridge, caller, note, tool
from src.services.cm_user_mcp_content import (MAX_TARGETS, PostId, References, Rights, RightsNote, TargetSpec,
                                              _drawer_of_accounts, _refuse, _targets_body)
from src.services.cm_user_mcp_read import pick
from src.services.cm_user_mcp_read_content import _post

CREATE = ("POST", "/api/cm/posts")
POST = ("GET", "/api/cm/posts/{post_id}")
LINKS = ("POST", "/api/cm/posts/{post_id}/upload-links")
COVER = ("PUT", "/api/cm/posts/{post_id}/cover")
SUBMIT = ("POST", "/api/cm/posts/{post_id}/submit")

CAROUSEL_MAX = 20
URL_MAX = 2000
COVER_TYPES = ("image/jpeg", "image/png")
# Un appel d'outil attend la fin du téléchargement : la couverture (8 Mo au plus) est bornée plus court qu'un fichier.
COVER_FETCH_S = 60
LINK_FIELDS = ("post_id", "part_size", "part_count", "parts_url", "items", "cover_url", "expires_at")
ROTATION_FIELDS = ("message", "needed_bytes", "free_bytes", "freed_bytes", "candidates", "candidates_count",
                   "candidate_ids")
PROGRESS_FIELDS = ("video_size", "received_bytes", "download")

ONE_SOURCE = "Donnez une seule source du fichier : `file`, `items` (carrousel) ou `media_url`."
CAROUSEL_ITEMS = "Un carrousel se décrit par `items` : un élément par image ou vidéo, dans l'ordre."
ITEMS_CAROUSEL_ONLY = "`items` sert au carrousel seulement : pour une vidéo, une image ou une story, donnez `file`."
ROTATION_NEXT = ("Rien n'a été créé. Montrez ces publications à la personne : avec son accord explicite, refaites le "
                 "même appel avec `confirm_rotation` = `candidate_ids` ; sinon, un fichier plus petit ou de la place "
                 "libérée dans l'app.")
COVER_REFUSED = "Image de couverture refusée ({})."
COVER_FAILED = "Image de couverture non récupérée ({})."
SUBMIT_CANCELLED = "{} La publication est annulée : créez-en une nouvelle avec un fichier accepté."

PostKind = Literal["video", "image", "story", "carousel"]


class FileSpec(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=255, description="Nom du fichier, extension comprise.")]
    size: Annotated[int, Field(ge=1, description="Taille exacte en octets.")]


def _links(data: Any) -> dict:
    return pick(data or {}, *LINK_FIELDS)


async def _issue_links(post_id: int) -> dict:
    r = await bridge("POST", f"/api/cm/posts/{post_id}/upload-links", allow=[LINKS])
    return _links(r.data)


async def _read_post(post_id: int) -> dict:
    r = await bridge("GET", f"/api/cm/posts/{post_id}", allow=[POST])
    data = r.data or {}
    return {**_post(data, full=True), **pick(data, *PROGRESS_FIELDS)}


async def _duplicate(post_id: int) -> dict:
    note(f"post:{post_id}")
    try:
        return {"duplicate": True, "post_id": post_id, "post": await _read_post(post_id)}
    except cm_user_mcp_bridge.BridgeError:
        return {"duplicate": True, "post_id": post_id}


def _rotation(detail: dict) -> dict:
    return {"post_id": None, "rotation_required": True, **pick(detail, *ROTATION_FIELDS),
            "next_step": tr(ROTATION_NEXT, caller().lang)}


def _source_body(kind: str, file: Optional[FileSpec], items: Optional[list[FileSpec]],
                 media_url: Optional[str]) -> dict:
    if sum(x is not None for x in (file, items, media_url)) != 1:
        raise _refuse(ONE_SOURCE)
    if kind == "carousel" and items is None:
        raise _refuse(CAROUSEL_ITEMS)
    if kind != "carousel" and items is not None:
        raise _refuse(ITEMS_CAROUSEL_ONLY)
    if media_url is not None:
        return {"media_url": media_url}
    if items is not None:
        return {"items": [{"file_name": i.name, "size": i.size} for i in items]}
    return {"file_name": file.name, "video_size": file.size}


@tool(app="content", level="write", destructive=True, open_world=True, description=(
    "Crée une publication avec un fichier (vidéo, image, story ou carrousel) sur un ou plusieurs comptes d'un même "
    "propriétaire, chacun avec son heure. Une seule source du fichier :\n"
    "- `file` {name, size} (carrousel : `items`, un par élément, dans l'ordre ; Instagram 2 à 10, Threads 2 à 20) : "
    "pour un agent qui a le fichier sur son disque et un shell. Rend `parts_url` (carrousel : un par élément dans "
    "`items`), `part_size` (8388608), `part_count`, `cover_url`, `expires_at` (2 h). Envoyez les morceaux dans "
    "l'ordre, corps brut, en remplaçant seulement `{index}` (0, 1, 2…) dans l'adresse : "
    "`split -b 8388608 -d -a 4 clip.mp4 part_` puis, pour chaque `part_NNNN` dans l'ordre, "
    "`curl -sf -X PUT -H 'Content-Type: application/octet-stream' --data-binary @part_NNNN "
    "\"<parts_url, {index} = N>\"`. Couverture facultative : même PUT d'un JPEG ou PNG "
    "(8 Mo) sur `cover_url`. Puis content_submit_post : rien n'est programmé avant. Liens expirés : "
    "content_upload_links.\n"
    "- `media_url` : adresse https publique du fichier (vidéo, image ou story ; sans redirection ni page HTML), "
    "pour une IA sans shell. cm le télécharge et programme seul en 15 min au plus ; suivez avec content_get_post "
    "(`download`, cibles). Pas de content_submit_post.\n"
    "Textes par réseau dans `targets[].options` : Instagram `caption`, `hashtags`, `collaborators` ; TikTok `title` "
    "(légende), `mode` (direct ou draft), `privacy_level`, `allow_comment`, `allow_duet`, `allow_stitch` ; YouTube "
    "`title`, `description`, `tags`, `privacy_status`, `made_for_kids` ; Threads `text` ; Facebook `description`. "
    "`ref` : votre référence unique ; un 2e appel avec la même rend `duplicate: true` et la première publication, sans "
    "rien recréer. Stockage plein : `rotation_required` avec les publications publiées dont le média serait retiré ; "
    "rien n'est retiré sans `confirm_rotation`. Sans heure, la publication part dès le fichier validé : confirmez "
    "avec la personne. Natures et réseaux permis : content_post_kinds."))
async def content_create_media_post(
        title: Annotated[str, Field(min_length=1, max_length=200, description="Titre (repère dans le planning).")],
        targets: Annotated[list[TargetSpec], Field(min_length=1, max_length=MAX_TARGETS,
                                                   description="Comptes visés, chacun avec son heure et ses textes.")],
        kind: Annotated[PostKind, Field(description="Nature de la publication.")] = "video",
        caption: Annotated[str, Field(max_length=5000, description="Texte commun (repli des réseaux).")] = "",
        file: Annotated[Optional[FileSpec], Field(
            description="Fichier envoyé par l'assistant (liens d'envoi).")] = None,
        items: Annotated[Optional[list[FileSpec]], Field(
            min_length=2, max_length=CAROUSEL_MAX, description="Éléments d'un carrousel, dans l'ordre.")] = None,
        media_url: Annotated[Optional[str], Field(
            max_length=URL_MAX, description="Adresse https publique du fichier, téléchargé par cm.")] = None,
        ref: Annotated[Optional[str], Field(max_length=200, description="Votre référence unique (doublon refusé).")]
        = None,
        draft: Annotated[bool, Field(description="Brouillon : rien ne part avant content_schedule_post.")] = False,
        rights: Rights = None, rights_note: RightsNote = None, references: References = None,
        confirm_rotation: Annotated[Optional[list[Annotated[int, Field(ge=1)]]], Field(
            max_length=10_000, description=(
                "Seulement après un `rotation_required` et avec l'accord explicite de la personne : les "
                "`candidate_ids` rendus. Absent : rien n'est retiré."))] = None,
) -> dict:
    source = _source_body(kind, file, items, media_url)
    org_id = await _drawer_of_accounts([t.account for t in targets])
    body: dict[str, Any] = {"org_id": org_id, "title": title, "caption": caption, "kind": kind, "draft": draft,
                            "targets": _targets_body(targets, {}), "confirm_rotation": confirm_rotation or False,
                            **source}
    body.update({k: v for k, v in (("ref", ref), ("rights", rights), ("rights_note", rights_note),
                                   ("references", references)) if v is not None})
    try:
        r = await bridge(*CREATE, allow=[CREATE], json=body)
    except cm_user_mcp_bridge.BridgeError as e:
        detail = e.detail if isinstance(e.detail, dict) else {}
        if e.code == "duplicate_ref" and isinstance(detail.get("post_id"), int):
            return await _duplicate(detail["post_id"])
        if e.code == "rotation_required":
            return _rotation(detail)
        raise
    data = r.data or {}
    post_id = data["post_id"]
    note(f"post:{post_id}")
    links = await _issue_links(post_id)
    if media_url is not None:
        return {"post_id": post_id, "download": data.get("download"),
                **pick(links, "cover_url", "expires_at")}
    return links


@tool(app="content", level="write", idempotent=True, description=(
    "Nouveaux liens d'envoi (2 h) d'une publication : `parts_url` (carrousel : `items`) tant que son fichier est "
    "attendu (status RECEIVING), `cover_url` tant qu'elle n'est pas annulée, programmée ou publiée comprise. Pour des "
    "liens expirés (403 upload_link_invalid) ou pour changer la couverture d'une publication existante. Un morceau "
    "déjà reçu est ignoré : reprenez au premier manquant (`received_bytes` / `part_size`, content_get_post)."))
async def content_upload_links(post_id: PostId) -> dict:
    links = await _issue_links(post_id)
    note(f"post:{post_id}")
    return links


async def _fetch_cover(url: str) -> tuple[bytes, str]:
    """Image téléchargée par safe_fetch (https, IP publiques, sans redirection, JPEG ou PNG de 8 Mo au plus) ; refus
    rendu avec la raison stable des imports d'adresse, jamais avec l'adresse."""
    reason = safe_fetch.check_download_url(url)
    if reason:
        raise _refuse(COVER_REFUSED.format(f"url_refused:{reason}"))
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "cover"
        try:
            got = await safe_fetch.download(url, dest, cm.COVER_MAX_BYTES, COVER_TYPES, timeout=COVER_FETCH_S)
        except safe_fetch.FetchError as e:
            code = cm_post_download.reason_code(e)
            raise _refuse((COVER_REFUSED if code.startswith("url_refused:") else COVER_FAILED).format(code))
        return dest.read_bytes(), got.content_type


@tool(app="content", level="write", idempotent=True, open_world=True, description=(
    "Pose la couverture d'une publication (Instagram : image du Reel) depuis l'adresse https publique d'une image "
    "JPEG ou PNG de 8 Mo au plus, téléchargée par cm sans suivre de redirection ; remplace la couverture existante. "
    "Un agent qui a l'image sur son disque la pose plutôt par PUT sur le `cover_url` des liens d'envoi."))
async def content_set_cover(
        post_id: PostId,
        cover_url: Annotated[str, Field(max_length=URL_MAX, description="Adresse https publique de l'image.")],
) -> dict:
    data, content_type = await _fetch_cover(cover_url)
    r = await bridge("PUT", f"/api/cm/posts/{post_id}/cover", allow=[COVER], content=data, content_type=content_type)
    note(f"post:{post_id}")
    return {"post_id": post_id, "has_cover": True, "size": (r.data or {}).get("size")}


@tool(app="content", level="write", open_world=True, description=(
    "Valide une publication dont le fichier a été entièrement envoyé par les liens d'envoi (`file` ou `items` de "
    "content_create_media_post) : cm vérifie le fichier pour chaque réseau (type, durée, taille), le range, puis "
    "programme chaque cible à son heure (brouillon : rien ne part avant content_schedule_post ; sans heure : tout de "
    "suite). Fichier refusé : la publication est annulée et ses cibles passent en échec avec la raison. Inutile pour "
    "une publication `media_url`, que cm valide seul."))
async def content_submit_post(post_id: PostId) -> dict:
    note(f"post:{post_id}")
    try:
        r = await bridge("POST", f"/api/cm/posts/{post_id}/submit", allow=[SUBMIT])
    except cm_user_mcp_bridge.BridgeError as e:
        if e.status == 400 and await _cancelled(post_id):
            raise _refuse(SUBMIT_CANCELLED.format(e.message))
        raise
    return _post(r.data or {}, full=True)


async def _cancelled(post_id: int) -> bool:
    try:
        return (await _read_post(post_id)).get("status") == POST_CANCELLED
    except cm_user_mcp_bridge.BridgeError:
        return False
