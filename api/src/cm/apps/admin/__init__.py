from src.cm.apps.define import CmApp

APP = CmApp(
    id="admin", kind="zone",
    routers=(
        "src.cm.apps.admin.debug.router:router", "src.cm.apps.admin.admin.router:router",
        "src.cm.apps.admin.changelog.router:router", "src.cm.apps.admin.chain.router:router",
        "src.cm.apps.admin.admin_public.router:router",
        "src.cm.apps.admin.storage.router:router", "src.cm.apps.admin.analytics.router:router",
        "src.cm.apps.admin.vision.router:router", "src.routers.cm_journeys:router",
        "src.routers.cm_journeys_discussion:router",
    ),
    model_modules=("src.models.cm_launch",),
)
