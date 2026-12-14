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
