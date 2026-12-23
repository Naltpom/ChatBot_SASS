"""Contenu d'une nouveauté : blocs de l'article, emplacements des médias, champs reçus par l'administration."""
import re
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_TITLE = 160
MAX_BODY = 4000
MAX_LEAD = 300
MAX_BLOCKS = 40

Color = Literal["violet", "pink", "red", "orange", "green", "teal", "blue"]
_HREF = re.compile(r"^(/(?![/\\])|https://)\S*$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Slots(_Strict):
    """Un média par format (site, app) et par langue : identifiants de cm_changelog_media."""
    web: Optional[int] = None
    web_en: Optional[int] = None
    app: Optional[int] = None
    app_en: Optional[int] = None


class HeadingBlock(_Strict):
    type: Literal["heading"]
    text: str = Field(max_length=MAX_TITLE)
    text_en: Optional[str] = Field(None, max_length=MAX_TITLE)
    color: Optional[Color] = None


class TextBlock(_Strict):
    type: Literal["text"]
    text: str = Field(max_length=MAX_BODY)
    text_en: Optional[str] = Field(None, max_length=MAX_BODY)


class StepsBlock(_Strict):
    """Étapes numérotées, une par ligne."""
    type: Literal["steps"]
    text: str = Field(max_length=MAX_BODY)
    text_en: Optional[str] = Field(None, max_length=MAX_BODY)


class CalloutBlock(_Strict):
    type: Literal["callout"]
    tone: Literal["info", "success", "warning"] = "info"
    title: Optional[str] = Field(None, max_length=MAX_TITLE)
    title_en: Optional[str] = Field(None, max_length=MAX_TITLE)
    text: str = Field(max_length=MAX_BODY)
    text_en: Optional[str] = Field(None, max_length=MAX_BODY)


class MediaBlock(_Strict):
    """`playback` d'une vidéo : « loop » (muette, en boucle, comme un GIF) ou « player » (lecteur avec le son)."""
    type: Literal["media"]
    media: Slots
    size: Literal["full", "center"] = "full"
    playback: Literal["loop", "player"] = "loop"
    alt: Optional[str] = Field(None, max_length=MAX_LEAD)
    alt_en: Optional[str] = Field(None, max_length=MAX_LEAD)
    caption: Optional[str] = Field(None, max_length=MAX_LEAD)
    caption_en: Optional[str] = Field(None, max_length=MAX_LEAD)


class ButtonBlock(_Strict):
    type: Literal["button"]
    label: str = Field(max_length=60)
    label_en: Optional[str] = Field(None, max_length=60)
    href: str = Field(max_length=500)

    @field_validator("href")
    @classmethod
    def _internal_or_https(cls, value: str) -> str:
        if not _HREF.match(value.strip()):
            raise ValueError("lien attendu : /page ou https://…")
        return value.strip()


Block = Annotated[Union[HeadingBlock, TextBlock, StepsBlock, CalloutBlock, MediaBlock, ButtonBlock],
                  Field(discriminator="type")]


class EntryIn(BaseModel):
    """`blocks` donnés : `body` et `body_en` sont calculés. `date` ISO ; vide : maintenant."""
    title: Optional[str] = Field(None, max_length=MAX_TITLE)
    title_en: Optional[str] = Field(None, max_length=MAX_TITLE)
    body: Optional[str] = None
    body_en: Optional[str] = None
    lead: Optional[str] = Field(None, max_length=MAX_LEAD)
    lead_en: Optional[str] = Field(None, max_length=MAX_LEAD)
    accent: Optional[Color] = None
    cover: Optional[Slots] = None
    blocks: Optional[list[Block]] = Field(None, max_length=MAX_BLOCKS)
    platform: Optional[Literal["all", "web", "app"]] = None
    published: Optional[bool] = None
    date: Optional[str] = Field(None, max_length=40)


class MediaStartIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)
