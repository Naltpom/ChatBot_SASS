from src.cm.apps.define import CmApp
from src.cm.core.feature import ACCESS, Feature, cm_admin

APP = CmApp(
    id="chain", kind="app", access="cm_admins",
    routers=("src.routers.cm_chain:router", "src.routers.cm_chain_hooks:router"),
    features=(
        Feature(key="app_chain", label="App Chain",
                description="Automatisations « Quand / Et si / Alors faire ». Réservée aux admins de CM : la donner à "
                            "une autre personne ne l'ouvre pas.",
                auto_text="Admins de CM", auto=cm_admin, app="chain", kind=ACCESS),
    ),
    jobs=("src.services.cm_chain_engine:tick",),
    notif_kinds=("chain",),
)
