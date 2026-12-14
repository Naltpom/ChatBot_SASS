from src.cm.apps.define import CmApp

APP = CmApp(
    id="espace", kind="zone",
    routers=(
        "src.routers.cm_accounts:router", "src.routers.cm_groups:router", "src.routers.cm_team:router",
        "src.routers.cm_mobile:router", "src.routers.cm_notifications:router", "src.routers.cm_assistant:router",
        "src.routers.cm_invite_links:router", "src.routers.cm_sharing:router", "src.routers.cm_account_requests:router",
        "src.routers.cm_passkey:router", "src.routers.cm_biometric:router",
    ),
    model_modules=("src.models.cm_mobile", "src.models.cm_notifications"),
)
