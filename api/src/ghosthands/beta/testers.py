"""Testeurs Android de la bêta : chaque inscrit est ajouté au groupe Google mis comme liste de testeurs dans la Play
Console, par l'API Cloud Identity et le compte de service Google Play. La Play Console n'a pas d'API des testeurs."""
import logging
from typing import Optional
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.music import BETA_INVITED, MusicBetaSignup
from src.services import google_play

logger = logging.getLogger(__name__)
API = "https://cloudidentity.googleapis.com/v1"
SCOPE = "https://www.googleapis.com/auth/cloud-identity.groups"
_group: dict[str, str] = {}


def enabled() -> bool:
    return bool(settings.GH_BETA_TESTERS_GROUP and settings.GOOGLE_PLAY_SERVICE_ACCOUNT_JSON)


async def _group_name(client: httpx.AsyncClient, headers: dict) -> str:
    email = settings.GH_BETA_TESTERS_GROUP
    if email not in _group:
        r = await client.get(f"{API}/groups:lookup?groupKey.id={quote(email)}", headers=headers)
        r.raise_for_status()
        _group[email] = r.json()["name"]
    return _group[email]


async def add(email: str) -> bool:
    """Ajoute `email` au groupe ; déjà membre compte comme ajouté."""
    async with httpx.AsyncClient(timeout=15) as client:
        headers = {"Authorization": f"Bearer {await google_play.token_for(client, SCOPE)}"}
        group = await _group_name(client, headers)
        r = await client.post(f"{API}/{group}/memberships", headers=headers,
                              json={"preferredMemberKey": {"id": email}, "roles": [{"name": "MEMBER"}]})
        if r.status_code == 409:
            return True
        r.raise_for_status()
        return True


async def sync(db: AsyncSession, only: Optional[MusicBetaSignup] = None) -> int:
    """Ajoute au groupe les inscrits Android pas encore ajoutés, et les marque invités. Erreur Google : réessayé au
    passage suivant du planificateur de la bêta."""
    if not enabled():
        return 0
    rows = [only] if only is not None else (await db.execute(select(MusicBetaSignup).where(
        MusicBetaSignup.platform == "android", MusicBetaSignup.play_email.is_not(None),
        MusicBetaSignup.tester_added_at.is_(None)).limit(200))).scalars().all()
    done = 0
    for b in rows:
        if b.platform != "android" or not b.play_email or b.tester_added_at is not None:
            continue
        try:
            await add(b.play_email)
        except (httpx.HTTPError, google_play.PlayError, KeyError) as e:
            logger.warning("Ajout au groupe des testeurs refusé : %s", e)
            break
        b.tester_added_at = utcnow()
        b.status = BETA_INVITED
        done += 1
    await db.commit()
    return done
