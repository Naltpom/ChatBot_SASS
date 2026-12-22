import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.ghosthands.ads import service, ssv
from src.ghosthands.core.auth import require_app_user
from src.models.user import User

router = APIRouter(prefix="/api/music/app/ads", tags=["ghosthands-ads"])


class TestRewardIn(BaseModel):
    custom_data: str = Field(..., max_length=40)


@router.get("/ssv", include_in_schema=False)
async def server_side_verification(request: Request, db: AsyncSession = Depends(get_db)):
    """Appelé par Google à chaque pub récompensée vue. Un rappel signé mais sans compte (test d'AdMob) ou d'un
    bloc étranger à l'app répond 200 sans rien donner."""
    params = await ssv.verify(request.url.query)
    if params is None:
        raise HTTPException(403, "bad_signature")
    if params.get("ad_unit") in settings.GHOSTHANDS_REWARD_AD_UNITS:
        await service.grant(db, params)
    return Response(status_code=200)


@router.get("")
async def ads_state(user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    return await service.state(db, user.id)


@router.post("/test-reward", status_code=204)
async def test_reward(body: TestRewardIn, user: User = Depends(require_app_user), db: AsyncSession = Depends(get_db)):
    """Bêta seulement : une pub de test vue jusqu'au bout, déclarée par le téléphone."""
    if settings.GHOSTHANDS_ADS_LIVE:
        raise HTTPException(404, "not_found")
    await service.grant(db, {"custom_data": body.custom_data, "user_id": str(user.id),
                             "transaction_id": f"test-{uuid.uuid4().hex}"})
    return Response(status_code=204)
