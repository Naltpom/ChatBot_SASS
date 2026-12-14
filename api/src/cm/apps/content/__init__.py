from src.cm.apps.define import CmApp
from src.cm.core.feature import ACCESS, Feature, everyone

APP = CmApp(
    id="content", kind="app",
    routers=(
        "src.routers.cm_stats:router", "src.routers.cm_instagram:router", "src.routers.cm_posts:router",
        "src.routers.cm_post_uploads:router", "src.routers.cm_post_files:router", "src.routers.cm_drafts:router",
        "src.routers.cm_targets:router", "src.routers.cm_routine:router", "src.routers.cm_routine_stories:router",
        "src.routers.cm_library:router", "src.routers.cm_predictions:router", "src.routers.cm_manual:router",
        "src.routers.cm_exports:router", "src.routers.cm_podcast:router", "src.routers.cm_podcast:public_router",
        "src.routers.cm_twitch:router", "src.routers.cm_linkedin:router",
    ),
    features=(
        Feature(key="app_content", label="App Content", description="Planning, publication et statistiques des vidéos.",
                auto_text="Tout le monde", auto=everyone, app="content", kind=ACCESS),
    ),
    model_modules=("src.models.cm",),
)
