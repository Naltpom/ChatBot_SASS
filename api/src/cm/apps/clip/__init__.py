from src.cm.apps.define import CmApp
from src.cm.core.feature import ACCESS, Feature, cm_admin

APP = CmApp(
    id="clip", kind="app",
    routers=("src.cm.apps.clip.router:router",),
    # app_clip et clip_relay sont aussi exigés par l'API de Proto Cut (src/cm/apps/clip/router.py).
    features=(
        Feature(key="app_clip", label="App Clip",
                description="Découpe de vidéos, import d'un fichier. La recherche et les liens demandent aussi "
                            "“Clip Maker : recherche et liens”.",
                auto_text="Admins de CM", auto=cm_admin, app="clip", kind=ACCESS),
        Feature(key="clip_relay", label="Clip Maker : recherche et liens",
                description="Recherche YouTube, tendances, fiche et téléchargement d'une vidéo par son lien (relais du "
                            "PC). Seulement avec l'app Clip.",
                auto_text="Admins de CM", auto=cm_admin, app="clip"),
    ),
    notif_kinds=("protocut",),
)
