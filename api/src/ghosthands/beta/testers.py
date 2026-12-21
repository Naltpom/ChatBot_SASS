"""Testeurs Android de la bêta : chaque inscrit est ajouté au groupe Google mis comme liste de testeurs dans la Play
Console, par l'API Cloud Identity et le compte de service Google Play. La Play Console n'a pas d'API des testeurs."""
import logging
from typing import Optional
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.core.time import utcnow
from src.models.music import BETA_INVITED, MusicBetaSignup
from src.services import google_play

logger = logging.getLogger(__name__)
API = "https://cloudidentity.googleapis.com/v1"
SCOPE = "https://www.googleapis.com/auth/cloud-identity.groups"
_group: dict[str, str] = {}


def enabled() -> bool:
    """Seulement une fois le test fermé ouvert : le groupe ne donne accès qu'à lui, un inscrit marqué invité avant
    recevrait un lien qui ne l'accepte pas."""
    return bool(settings.GH_PLAY_TRACK == "alpha" and settings.GH_BETA_TESTERS_GROUP
                and settings.GOOGLE_PLAY_SERVICE_ACCOUNT_JSON)


async def _group_name(client: httpx.AsyncClient, headers: dict) -> str:
    email = settings.GH_BETA_TESTERS_GROUP
    if email not in _group:
        r = await client.get(f"{API}/groups:lookup?groupKey.id={quote(email)}", headers=headers)
        r.raise_for_status()
        _group[email] = r.json()["name"]
    return _group[email]


class Refused(Exception):
    """Google refuse cette adresse précise ; les suivantes peuvent passer."""


async def add(client: httpx.AsyncClient, email: str) -> None:
    """Ajoute `email` au groupe ; déjà membre compte comme ajouté."""
    headers = {"Authorization": f"Bearer {await google_play.token_for(client, SCOPE)}"}
    group = await _group_name(client, headers)
    r = await client.post(f"{API}/{group}/memberships", headers=headers,
                          json={"preferredMemberKey": {"id": email}, "roles": [{"name": "MEMBER"}]})
    if r.status_code in (400, 404):
        raise Refused(r.text[:200])
    if r.status_code != 409:
        r.raise_for_status()


async def sync(db: AsyncSession, only: Optional[MusicBetaSignup] = None) -> int:
    """Ajoute au groupe les inscrits Android pas encore ajoutés, et les marque invités. Une adresse refusée est sautée ;
    toute autre erreur (droits, groupe absent, réseau) arrête le passage, réessayé par le planificateur de la bêta."""
    if not enabled():
        return 0
    if only is not None:
        rows = [only] if only.platform == "android" and only.play_email and only.tester_added_at is None else []
    else:
        rows = (await db.execute(select(MusicBetaSignup).where(
            MusicBetaSignup.platform == "android", MusicBetaSignup.play_email.is_not(None),
            MusicBetaSignup.tester_added_at.is_(None)).order_by(MusicBetaSignup.id).limit(200))).scalars().all()
    done = 0
    async with httpx.AsyncClient(timeout=10) as client:
        for b in rows:
            try:
                await add(client, b.play_email)
            except Refused as e:
                logger.warning("Testeur refusé par Google (inscription %s) : %s", b.id, e)
                continue
            except Exception as e:
                logger.warning("Ajout au groupe des testeurs impossible : %s", e)
                break
            b.tester_added_at = utcnow()
            b.status = BETA_INVITED
            done += 1
    await db.commit()
    return done


async def add_soon(signup_id: int) -> None:
    """Hors de la requête d'inscription : les appels à Google ne la ralentissent pas."""
    if not enabled():
        return
    try:
        async with AsyncSessionLocal() as db:
            b = await db.get(MusicBetaSignup, signup_id)
            if b is not None:
                await sync(db, b)
    except Exception:
        logger.exception("Ajout au groupe des testeurs en échec")
