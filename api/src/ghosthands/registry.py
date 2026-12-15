"""Routeurs, modèles et tâches de fond de l'app Ghost Hands, branchés par src/main.py et src/services/schedulers.py."""
from src.ghosthands.social import models  # noqa: F401
from src.ghosthands.social.comments import router as comments
from src.ghosthands.social.daily import admin_router as daily_admin, router as daily, service as daily_service
from src.ghosthands.social.friends import router as friends
from src.ghosthands.social.messages import router as messages
from src.ghosthands.social.moderation import admin_router as moderation_admin, router as moderation
from src.ghosthands.social.posts import router as posts
from src.ghosthands.social.profiles import router as profiles

ROUTERS = tuple(m.router for m in (posts, profiles, comments, friends, messages, moderation, moderation_admin, daily,
                                   daily_admin))
MODEL_MODULES = ("src.ghosthands.social.models",)


def start_jobs() -> None:
    daily_service.start_scheduler()


async def stop_jobs() -> None:
    await daily_service.stop_scheduler()
