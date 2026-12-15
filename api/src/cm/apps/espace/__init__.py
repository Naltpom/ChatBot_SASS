from src.cm.apps.define import CmApp

APP = CmApp(
    id="espace", kind="zone",
    routers=(
        "src.cm.apps.espace.accounts.router:router", "src.cm.apps.espace.groups.router:router",
        "src.cm.apps.espace.team.router:router", "src.cm.apps.espace.mobile.router:router",
        "src.cm.apps.espace.notifications.router:router", "src.cm.apps.espace.assistant.router:router",
        "src.cm.apps.espace.invite_links.router:router", "src.cm.apps.espace.sharing.router:router",
        "src.cm.apps.espace.account_requests.router:router", "src.cm.apps.espace.passkey.router:router",
        "src.cm.apps.espace.biometric.router:router",
    ),
    model_modules=("src.models.cm_mobile", "src.models.cm_notifications"),
)
