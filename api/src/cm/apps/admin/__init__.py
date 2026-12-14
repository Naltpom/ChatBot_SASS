from src.cm.apps.define import CmApp

APP = CmApp(
    id="admin", kind="zone",
    routers=(
        "src.routers.cm_debug:router", "src.routers.cm_admin:router", "src.routers.cm_admin_chain:router",
        "src.routers.cm_admin_public:router", "src.routers.cm_admin_storage:router", "src.routers.cm_analytics:router",
        "src.routers.cm_vision:router", "src.routers.cm_journeys:router", "src.routers.cm_journeys_discussion:router",
    ),
    model_modules=("src.models.cm_launch",),
)
