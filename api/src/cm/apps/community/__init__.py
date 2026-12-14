from src.cm.apps.define import CmApp
from src.cm.core.feature import ACCESS, Feature, everyone

APP = CmApp(
    id="community", kind="app",
    # flags en premier : POST /api/cm/comments/{id}/{action} d'inbox capturerait des chemins d'étiquettes (docs/CM_FLAGS.md).
    routers=(
        "src.routers.cm_flags:router", "src.routers.cm_inbox:router", "src.routers.cm_references:router",
        "src.routers.cm_meta:router", "src.routers.cm_meta:public_router",
    ),
    features=(
        Feature(key="app_community", label="App Community", description="Commentaires, messages privés et mots-clés.",
                auto_text="Tout le monde", auto=everyone, app="community", kind=ACCESS),
    ),
)
