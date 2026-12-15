"""Corps des requêtes de publication de cm : publication, cible, éléments, archive."""
from datetime import datetime
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, Field

from src.models.cm import (
    T_EDITABLE,
    T_FAILED,
    T_INBOX,
    T_MANUAL,
)
from src.cm.apps.content.posts import receive as cm_post_receive
from src.cm.apps.content.posts.service import MAX_TARGETS
from src.services.platforms import PlatformName


class TargetIn(BaseModel):
    platform: PlatformName
    account_id: Optional[int] = None
    account: Optional[str] = Field(None, max_length=120)   # nom lisible : « tiktok:@pseudo » (au lieu de l'id)
    scheduled_at: Optional[datetime] = None      # vide = dès que la vidéo est reçue
    options: dict[str, Any] = Field(default_factory=dict)


CANCELLABLE = (*T_EDITABLE, T_INBOX, T_FAILED, T_MANUAL)   # pas encore partie, brouillon TikTok, échec, à la main

Rights = Literal["public_domain", "protected", "unknown"]
# Accord de rotation d'un dépôt : false, ou identifiants des publications acceptées (`candidate_ids` d'un 409).
RotationConsent = Union[bool, Annotated[list[int], Field(max_length=10_000)]]
RIGHTS_WARNING = ("⚠️ Œuvre protégée : risque de réclamation de droits d'auteur (Content ID, son coupé, "
                  "vidéo bloquée).")


class ArchiveIn(BaseModel):
    """Conte (compte « contes ») : dossier contes/<dossier>/ et partie (« 1 », « 2 »…, « longue »)."""
    dossier: Optional[str] = Field(None, max_length=150)      # ex. « KHM-040 — Le Voleur »
    partie: Optional[str] = Field(None, max_length=20)
    id: Optional[str] = Field(None, max_length=100)           # id du conte (infos.json → id)
    titre: Optional[str] = Field(None, max_length=200)        # titre du conte


class ItemIn(BaseModel):
    """Élément d'un carrousel (image ou vidéo), envoyé ensuite par PUT /posts/{id}/items/{i}/parts/{n}."""
    file_name: str = Field(default="", max_length=255)
    size: int = Field(gt=0)


class PostIn(BaseModel):
    org_id: Optional[int] = None
    title: str = Field(min_length=1, max_length=200)
    caption: str = Field(default="", max_length=5000)
    file_name: str = Field(default="", max_length=255)
    # video (défaut) | image (Instagram, Threads, Facebook) | text (Threads, Facebook : sans fichier) | carousel
    # (Instagram : 2 à 10, Threads : 2 à 20 éléments) | story (Instagram : une photo, ou une vidéo de 3 à 60 s) |
    # audio (podcast : un MP3 ou un M4A) | poll, long_text, thread (Threads, sans fichier : sondage en
    # options.poll_choices, texte long en options.long_text, suites du fil en options.thread) | document (LinkedIn :
    # un PDF, publié avec `title` comme titre du document).
    kind: Literal["video", "image", "text", "carousel", "story", "audio", "poll", "long_text", "thread",
                  "document"] = "video"
    items: list[ItemIn] = Field(default_factory=list, max_length=20)
    # Vidéo envoyée depuis l'appareil (video_size) OU vidéo de la bibliothèque Drive (asset_id) OU fichier téléchargé
    # par cm depuis une adresse https publique (media_url : vidéo, image ou story).
    video_size: int = Field(default=0, ge=0)
    asset_id: Optional[int] = None
    media_url: Optional[str] = Field(None, max_length=cm_post_receive.URL_MAX)
    # Référence de l'outil qui publie (« compte/id », ex. claude-cloud) : relie la publication à sa vidéo
    # du Drive (infos.json) et refuse un doublon tant qu'une publication active porte la même référence.
    ref: Optional[str] = Field(None, max_length=200)
    archive: Optional[ArchiveIn] = None
    # Droits d'auteur de l'œuvre : public_domain | protected | unknown, et note libre (ex. « reprise — Wicked »).
    rights: Optional[Rights] = None
    rights_note: Optional[str] = Field(None, max_length=300)
    # Version d'essai Instagram d'une publication de l'espace (Reels d'essai comparés) : une seule cible Instagram,
    # en Reel d'essai, sur un compte où la publication principale part aussi en essai.
    variant_of: Optional[int] = None
    # Références de la publication ({clé: valeur} : clés du tiroir, GET /references), citées par les mots-clés.
    references: Optional[dict[str, Optional[str]]] = Field(None, max_length=30)
    # Brouillon (page Brouillons) : rien ne part ; les cibles restent DRAFT jusqu'à POST /posts/{id}/schedule.
    draft: bool = False
    # Fichier qui ne tient qu'en retirant le média de publications déjà publiées : `false` d'abord, puis les
    # `candidate_ids` du 409 rotation_required une fois l'accord donné. Absent : rotation automatique.
    confirm_rotation: RotationConsent = False
    targets: list[TargetIn] = Field(min_length=1, max_length=MAX_TARGETS)


class PublishedIn(BaseModel):
    url: Optional[str] = Field(default=None, max_length=500)
    published_at: Optional[datetime] = None
