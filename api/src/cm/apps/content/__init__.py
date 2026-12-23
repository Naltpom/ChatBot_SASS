from src.cm.apps.define import CmApp
from src.cm.core.feature import ACCESS, Feature, everyone

APP = CmApp(
    id="content", kind="app",
    routers=(
        "src.cm.apps.content.calendar.router:router", "src.routers.cm_instagram:router",
        "src.cm.apps.content.posts.router:router", "src.cm.apps.content.post_uploads.router:router",
        "src.cm.apps.content.post_files.router:router", "src.cm.apps.content.drafts.router:router",
        "src.cm.apps.content.targets.router:router", "src.routers.cm_routine:router",
        "src.routers.cm_routine_stories:router", "src.cm.apps.content.library.router:router",
        "src.cm.apps.content.stats.router:router", "src.cm.apps.content.manual.router:router",
        "src.cm.apps.content.exports.router:router", "src.routers.cm_podcast:router",
        "src.routers.cm_podcast:public_router", "src.routers.cm_twitch:router", "src.routers.cm_linkedin:router",
        "src.cm.apps.content.widgets.router:router",
    ),
    features=(
        Feature(key="app_content", label="App Content", description="Planning, publication et statistiques des vidéos.",
                auto_text="Tout le monde", auto=everyone, app="content", kind=ACCESS),
    ),
    model_modules=("src.models.cm",),
)
