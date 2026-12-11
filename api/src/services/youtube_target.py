"""Options d'une cible YouTube écrites par les tâches du planificateur (youtube_ahead, youtube_sync,
youtube_captions, youtube_playlists, suivi de l'adaptateur YouTube).

Ces tâches lisent la cible, appellent YouTube, puis écrivent ce qu'elles tiennent : l'avancement
`options.youtube_upload` et les champs repris de YouTube Studio. Une modification de la cible commitée pendant leurs
appels (PATCH /targets) serait écrasée par les options lues avant : `keep_options`, juste avant leur commit, relit
les options dans la base, ligne verrouillée jusqu'au commit, et n'y reprend que les clés tenues par la tâche.

Ordre des verrous : la cible, puis son `YouTubePost` (PATCH /targets verrouille la cible, puis note le report à faire
sur le `YouTubePost`). Une tâche qui écrit le `YouTubePost` d'une cible publiée puis lit la base avant `keep_options`
le fait dans `target_first` : ses écritures n'en partent qu'au flush de `keep_options`, après le verrou de la cible,
ou à un commit.
"""
from contextlib import contextmanager
from typing import Iterable, Iterator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.cm import CmTarget
from src.services import youtube_service as yt

OWN = (yt.UPLOAD_OPTION,)


async def keep_options(db: AsyncSession, t: CmTarget, keys: Iterable[str] = OWN) -> None:
    """Options de `t` = celles de la base, plus `keys` telles que la tâche les a laissées dans `t.options` (absente :
    retirée). Écrites par un flush, sans commit ; la ligne reste verrouillée jusqu'au commit de l'appelant."""
    with db.no_autoflush:      # un flush écrirait d'abord les options lues avant les appels
        row = (await db.execute(select(CmTarget.options).where(CmTarget.id == t.id).with_for_update())).first()
    if row is None:
        return
    mine = t.options or {}
    out = dict(row[0] or {})
    for key in keys:
        if key in mine:
            out[key] = mine[key]
        else:
            out.pop(key, None)
    if out != mine:
        t.options = out
    await db.flush()      # ligne verrouillée : un second appel avant le commit relit ces options


@contextmanager
def target_first(db: AsyncSession) -> Iterator[None]:
    """Aucun flush automatique : une requête de la tâche n'écrit pas le `YouTubePost` avant le verrou de la cible."""
    with db.no_autoflush:
        yield
