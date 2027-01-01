"""Routeurs, modèles et tâches de fond de l'app Ghost Hands, branchés par src/main.py et src/services/schedulers.py."""
from src.ghosthands.admin import router as admin
from src.ghosthands.ads import models as ads_models  # noqa: F401
from src.ghosthands.ads import router as ads
from src.ghosthands.backdrops import router as backdrops
from src.ghosthands.beta import models as beta_models  # noqa: F401
from src.ghosthands.beta import router as beta, service as beta_service
from src.ghosthands.catalog import router as catalog
from src.ghosthands.favorites import models as favorite_models  # noqa: F401
from src.ghosthands.favorites import router as favorites
from src.ghosthands.feed import models as feed_models  # noqa: F401
from src.ghosthands.feed import router as feed
from src.ghosthands.feedback import models as feedback_models  # noqa: F401
from src.ghosthands.feedback import reader as feedback_reader, router as feedback
from src.ghosthands.game import models as game_models  # noqa: F401
from src.ghosthands.game import router as game
from src.ghosthands.images import router as images
from src.ghosthands.imports import models as import_models  # noqa: F401
from src.ghosthands.imports import router as imports, service as imports_service
from src.ghosthands.insights import router as insights
from src.ghosthands.library import router as library
from src.ghosthands.members import models as member_models  # noqa: F401
from src.ghosthands.members import router as members
from src.ghosthands.notify import models as notify_models  # noqa: F401
from src.ghosthands.notify import reminders, router as notify
from src.ghosthands.progress import models as progress_models  # noqa: F401
from src.ghosthands.progress import router as progress
from src.ghosthands.referral import models as referral_models  # noqa: F401
from src.ghosthands.quotas import models as quota_models  # noqa: F401
from src.ghosthands.release import models as release_models  # noqa: F401
from src.ghosthands.release import router as release
from src.ghosthands.referral import router as referral
from src.ghosthands.rewards import models as rewards_models  # noqa: F401
from src.ghosthands.rewards import router as rewards
from src.ghosthands.social import models  # noqa: F401
from src.ghosthands.social.comments import router as comments
from src.ghosthands.social.daily import admin_router as daily_admin, router as daily, service as daily_service
from src.ghosthands.social.friends import router as friends
from src.ghosthands.social.messages import router as messages
from src.ghosthands.social.moderation import admin_router as moderation_admin, router as moderation
from src.ghosthands.social.posts import router as posts
from src.ghosthands.social.profiles import router as profiles
from src.ghosthands.telemetry import models as telemetry_models  # noqa: F401
from src.ghosthands.web import sitemap
from src.ghosthands.widget import router as widget
from src.ghosthands.telemetry import router as telemetry, service as telemetry_service

ROUTERS = tuple(m.router for m in (posts, profiles, comments, friends, messages, moderation, moderation_admin, daily,
                                   daily_admin, imports, notify, game, favorites, catalog, images, telemetry, progress, sitemap,
                                   referral, feed, release, rewards, admin, library, backdrops, insights, ads,
                                   widget, feedback, feedback_reader, members)) + (
                                                       telemetry.admin_router,
                                                       feed.admin_router,
                                                       release.admin_router, beta.admin_router,
                                                       feedback.admin_router)
MODEL_MODULES = ("src.ghosthands.social.models", "src.ghosthands.imports.models", "src.ghosthands.notify.models",
                 "src.ghosthands.game.models", "src.ghosthands.favorites.models",
                 "src.ghosthands.telemetry.models", "src.ghosthands.progress.models",
                 "src.ghosthands.referral.models", "src.ghosthands.release.models", "src.ghosthands.feed.models",
                 "src.ghosthands.rewards.models", "src.ghosthands.quotas.models", "src.ghosthands.catalog.today",
                 "src.ghosthands.ads.models", "src.ghosthands.beta.models",
                 "src.ghosthands.feedback.models", "src.ghosthands.members.models")


def start_jobs() -> None:
    daily_service.start_scheduler()
    imports_service.start_worker()
    telemetry_service.start_scheduler()
    reminders.start_scheduler()
    beta_service.start_scheduler()


async def stop_jobs() -> None:
    await daily_service.stop_scheduler()
    await imports_service.stop_worker()
    await telemetry_service.stop_scheduler()
    await reminders.stop_scheduler()
    await beta_service.stop_scheduler()
